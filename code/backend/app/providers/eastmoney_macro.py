# -*- coding: utf-8 -*-
"""东财数据中心宏观报表与派生序列（低频，真实发布值；不虚构发布日期/修订标记）。"""
from __future__ import annotations

import time

from ..utils import to_float
from .base import ProviderError, http_get
from .eastmoney import _treasury_rows

_CACHE: dict[str, tuple[float, list]] = {}
_TTL = 6 * 3600
_REPORT_SKIP_FIELDS = {
    "REPORT_DATE", "TIME", "REPORT_DAY", "DEFAULT_RANK", "SECURITY_CODE", "SECURITY_NAME_ABBR",
    "UPDATE_DATE", "TRADE_MARKET", "TRADE_MARKET_CODE", "CITY", "CITY_CODE", "EMM00166466",
}


def _cached(key: str, loader):
    now = time.time()
    hit = _CACHE.get(key)
    if hit and now - hit[0] < _TTL:
        return hit[1]
    rows = loader()
    _CACHE[key] = (now, rows)
    return rows


def _dc_report(report_name: str, pages: int = 1, page_size: int = 500, sort_col: str = "REPORT_DATE") -> list[dict]:
    out: list[dict] = []
    for page in range(1, pages + 1):
        r = http_get(
            "https://datacenter-web.eastmoney.com/api/data/v1/get",
            params={"reportName": report_name, "columns": "ALL", "pageSize": str(page_size),
                    "pageNumber": str(page), "sortColumns": sort_col, "sortTypes": "-1"})
        try:
            payload = r.json() or {}
        except Exception as e:  # noqa: BLE001
            raise ProviderError(f"{report_name} bad json: {e}") from e
        rows = ((payload.get("result") or {}).get("data")) or []
        out.extend(rows)
        if len(rows) < page_size:
            break
    return out


def _date_of(row: dict) -> str:
    for k in ("REPORT_DATE", "REPORT_DAY", "TIME"):
        v = row.get(k)
        if v:
            return str(v)[:10]
    return ""


def _ref_of(row: dict, date: str) -> str:
    t = row.get("TIME")
    if t:
        return str(t)
    return date[:7]


def _report_series(report_name: str, field: str, pages: int = 1, sort_col: str = "REPORT_DATE") -> list[dict]:
    rows = _dc_report(report_name, pages=pages, sort_col=sort_col)
    series = []
    for row in rows:
        d = _date_of(row)
        v = to_float(row.get(field))
        if not d or v is None:
            continue
        series.append({"date": d, "reference_period": _ref_of(row, d), "published_at": "", "value": v})
    series.sort(key=lambda x: x["date"])
    return series


def _spread_series(expr: str) -> list[dict]:
    rows = _treasury_rows()
    series = []
    for row in reversed(rows):
        d = str(row.get("SOLAR_DATE"))[:10]
        if not d:
            continue
        v = None
        if expr == "US10Y-2Y":
            a, b = to_float(row.get("EMG00001310")), to_float(row.get("EMG00001306"))
            if a is not None and b is not None:
                v = (a - b) * 100.0
        elif expr == "CN10Y-US10Y":
            a, b = to_float(row.get("EMM00166466")), to_float(row.get("EMG00001310"))
            if a is not None and b is not None:
                v = (a - b) * 100.0
        if v is not None:
            series.append({"date": d, "reference_period": d[:7], "published_at": "", "value": round(v, 2)})
    series.sort(key=lambda x: x["date"])
    return series


def _m2_m1_gap() -> list[dict]:
    rows = _dc_report("RPT_ECONOMY_CURRENCY_SUPPLY")
    series = []
    for row in rows:
        d = _date_of(row)
        m2, m1 = to_float(row.get("BASIC_CURRENCY_SAME")), to_float(row.get("CURRENCY_SAME"))
        if not d or m2 is None or m1 is None:
            continue
        series.append({"date": d, "reference_period": _ref_of(row, d), "published_at": "",
                       "value": round(m2 - m1, 2)})
    series.sort(key=lambda x: x["date"])
    return series


def _house_price_avg() -> list[dict]:
    rows = _dc_report("RPT_ECONOMY_HOUSE_PRICE", pages=3, page_size=500,
                      sort_col="REPORT_DATE" if True else "REPORT_DATE")
    # 兼容不同字段名：优先 REPORT_DATE，否则 REPORT_DAY
    by_month: dict[str, list[float]] = {}
    for row in rows:
        d = str(row.get("REPORT_DATE") or row.get("REPORT_DAY") or "")[:10]
        v = to_float(row.get("FIRST_COMHOUSE_SAME"))
        if not d or v is None:
            continue
        by_month.setdefault(d[:7] + "-01", []).append(v)
    series = []
    for d in sorted(by_month):
        vals = by_month[d]
        series.append({"date": d, "reference_period": d[:7], "published_at": "",
                       "value": round(sum(vals) / len(vals), 2), "city_count": len(vals)})
    return series


def fetch_macro_series(source_symbol: str) -> list[dict]:
    """返回 [{date, reference_period, published_at, value}]，按 report_date 升序。"""
    sym = (source_symbol or "").strip()
    return _cached(sym, lambda: _load(sym))


def _load(sym: str) -> list[dict]:
    if sym.startswith("DERIVED:"):
        return _spread_series(sym.split(":", 1)[1])
    parts = sym.split("|")
    report = parts[0]
    field = parts[1] if len(parts) > 1 else ""
    if report == "RPT_ECONOMY_HOUSE_PRICE":
        return _house_price_avg()
    if report == "RPT_ECONOMY_CURRENCY_SUPPLY" and field == "M2-M1":
        return _m2_m1_gap()
    pages = 3 if report == "RPT_ECONOMY_HOUSE_PRICE" else 1
    return _report_series(report, field, pages=pages)


def clear_cache() -> None:
    _CACHE.clear()
