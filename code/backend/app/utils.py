# -*- coding: utf-8 -*-
"""通用工具：IPv4 强制、时间、序列化辅助。"""
from __future__ import annotations

import json
import socket
from datetime import datetime, timedelta, timezone

CN_TZ = timezone(timedelta(hours=8))

_ipv4_patched = False


def force_ipv4() -> None:
    """东财 push2 等域名的 IPv6 路径实测不稳定，进程内全局强制 IPv4。"""
    global _ipv4_patched
    if _ipv4_patched:
        return
    orig = socket.getaddrinfo

    def ipv4_only(host, port, family=0, type=0, proto=0, flags=0):
        return orig(host, port, socket.AF_INET, type, proto, flags)

    socket.getaddrinfo = ipv4_only
    _ipv4_patched = True


def now_cn() -> datetime:
    return datetime.now(CN_TZ)


def now_iso() -> str:
    return now_cn().strftime("%Y-%m-%d %H:%M:%S")


def today_str() -> str:
    return now_cn().strftime("%Y-%m-%d")


def stamp_str() -> str:
    return now_cn().strftime("%Y%m%d_%H%M%S")


def jdumps(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)


def to_float(v):
    try:
        if v is None or v == "":
            return None
        f = float(v)
        return f
    except Exception:  # noqa: BLE001
        return None


def round_or_none(v, nd=4):
    return None if v is None else round(float(v), nd)


def exchange_region_name(exchange: str | None) -> str | None:
    from .config import exchange_region
    return exchange_region(exchange)
