# -*- coding: utf-8 -*-
"""数据源适配器公共：强制 IPv4、节流、重试、熔断、统一 BarsResult。"""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field

import requests

from .. import config
from ..utils import force_ipv4

force_ipv4()

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")
SESSION = requests.Session()
SESSION.headers.update({"User-Agent": UA})
SINA_HEADERS = {"Referer": "https://finance.sina.com.cn"}


class ProviderError(Exception):
    pass


@dataclass
class BarsResult:
    bars: list = field(default_factory=list)
    source_id: str = ""
    name: str | None = None
    code: str | None = None
    data_status: str = "delayed"


_throttle_lock = threading.Lock()
_last_call: dict[str, float] = {}

_circuit_lock = threading.Lock()
_circuit: dict[str, dict] = {}


def throttle(source_id: str, interval: float) -> None:
    if interval <= 0:
        return
    with _throttle_lock:
        now = time.time()
        wait = interval - (now - _last_call.get(source_id, 0.0))
        if wait > 0:
            time.sleep(min(wait, 5.0))
        _last_call[source_id] = time.time()


def circuit_snapshot() -> dict:
    with _circuit_lock:
        now = time.time()
        return {k: {"failures": v.get("failures", 0),
                    "open": v.get("open_until", 0) > now,
                    "open_until_seconds": max(0, int(v.get("open_until", 0) - now))}
                for k, v in _circuit.items()}


def circuit_open(source_id: str) -> bool:
    with _circuit_lock:
        st = _circuit.get(source_id)
        return bool(st and st.get("open_until", 0) > time.time())


def record_success(source_id: str) -> None:
    with _circuit_lock:
        st = _circuit.setdefault(source_id, {})
        st["failures"] = 0
        st["open_until"] = 0


def record_failure(source_id: str, threshold: int = 3, open_seconds: int | None = None) -> None:
    with _circuit_lock:
        st = _circuit.setdefault(source_id, {"failures": 0, "open_until": 0})
        st["failures"] = st.get("failures", 0) + 1
        if st["failures"] >= threshold:
            st["open_until"] = time.time() + (open_seconds or config.EM_CIRCUIT_SECONDS)
            st["failures"] = 0


def http_get(url: str, params=None, headers=None, timeout: int = 15,
             retries: int = 3, guarded_source: str | None = None) -> requests.Response:
    """guarded_source 非空时启用熔断（用于东财 push2 这类易封禁域名）。"""
    if guarded_source and circuit_open(guarded_source):
        raise ProviderError(f"{guarded_source} 熔断中，稍后重试")
    last = None
    for i in range(retries):
        try:
            r = SESSION.get(url, params=params, headers=headers, timeout=timeout)
            r.raise_for_status()
            if not r.text.strip():
                raise ProviderError("empty response body")
            if guarded_source:
                record_success(guarded_source)
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            if i < retries - 1:
                time.sleep(0.8 * (i + 1))
    if guarded_source:
        record_failure(guarded_source)
    raise ProviderError(f"request failed: {url} -> {last}") from last
