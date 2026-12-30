# -*- coding: utf-8 -*-
"""东方财富 push2his 日K适配器（强制 IPv4、熔断、低并发）与东财数据中心收益率适配器。"""
from __future__ import annotations

import json
import time

from .. import config
from ..utils import to_float
from .base import BarsResult, ProviderError, http_get


def fetch_eastmoney(secid: str, limit: int = 420) -> BarsResult:
    r = http_get(
        "https://push2his.eastmoney.com/api/qt/stock/kline/get",
        params={
            "secid": secid, "klt": "101", "fqt": "1", "lmt": str(limit),
            "end": "20500101", "fields1": "f1,f2,f3,f4,f5,f6",
            "fields2": "f51,f52,f53,f54,f55,f56,f57",
        },
        guarded_source="eastmoney")
    try:
        payload = r.json()
    except Exception as e:  # noqa: BLE001
        raise ProviderError(f"eastmoney bad json: {e}") from e
    data = (payload or {}).get("data") or {}
    klines = data.get("klines") or []
    bars = []
    for line in klines:
        p = line.split(",")
        if len(p) < 6:
            continue
        bars.append({
            "date": p[0], "open": to_float(p[1]), "close": to_float(p[2]),
            "high": to_float(p[3]), "low": to_float(p[4]), "volume": to_float(p[5]),
            "open_interest": None,
        })
    return BarsResult(bars=bars, source_id="eastmoney",
                      code=data.get("code") or secid, name=data.get("name"))


# ---------------- 东财数据中心：国债收益率 ----------------

_TREASURY_CACHE: dict = {"ts": 0.0, "rows": []}
_TREASURY_TTL = 6 * 3600


def _treasury_rows() -> list[dict]:
    now = time.time()
    if _TREASURY_CACHE["rows"] and now - _TREASURY_CACHE["ts"] < _TREASURY_TTL:
        return _TREASURY_CACHE["rows"]
    r = http_get(
        "https://datacenter-web.eastmoney.com/api/data/v1/get",
        params={"reportName": "RPTA_WEB_TREASURYYIELD", "columns": "ALL",
                "pageSize": "400", "sortColumns": "SOLAR_DATE", "sortTypes": "-1"})
    rows = ((r.json() or {}).get("result") or {}).get("data") or []
    _TREASURY_CACHE["rows"] = rows
    _TREASURY_CACHE["ts"] = now
    return rows


def fetch_eastmoney_dc(source_symbol: str, limit: int = 420) -> BarsResult:
    """source_symbol 形如 RPTA_WEB_TREASURYYIELD:EMG00001306。"""
    field = source_symbol.split(":")[-1]
    rows = _treasury_rows()
    series = []
    for row in reversed(rows):
        v = to_float(row.get(field))
        if v is not None:
            series.append((str(row.get("SOLAR_DATE"))[:10], v))
    bars = []
    for d, v in series:
        bars.append({"date": d, "open": v, "high": v, "low": v, "close": v,
                     "volume": None, "open_interest": None})
    if limit and len(bars) > limit:
        bars = bars[-limit:]
    return BarsResult(bars=bars, source_id="eastmoney_dc", code=field, name=field)
