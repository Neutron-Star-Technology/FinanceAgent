# -*- coding: utf-8 -*-
"""新浪系列适配器：国内期货 / 外盘期货 / 美股 / A股 / 外汇 / 加密快照。"""
from __future__ import annotations

import json
import re

from ..utils import to_float
from .base import SINA_HEADERS, BarsResult, ProviderError, http_get


def _jsonp(text: str):
    i = text.find("=(")
    j = text.rfind(")")
    if i < 0 or j < 0:
        raise ProviderError("bad jsonp payload")
    val = json.loads(text[i + 2:j].strip())
    if val is None:
        raise ProviderError("empty jsonp payload (可能被限流)")
    return val


def _tail(bars: list, limit: int) -> list:
    return bars[-limit:] if limit and len(bars) > limit else bars


def fetch_sina_inner(symbol: str, limit: int = 420) -> BarsResult:
    """国内期货主连：InnerFuturesNewService 日K（d/o/h/l/c/v/p，p=持仓量）。"""
    r = http_get(
        "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%%20_%s=/"
        "InnerFuturesNewService.getDailyKLine" % symbol,
        params={"symbol": symbol}, headers=SINA_HEADERS)
    arr = _jsonp(r.text)
    bars = []
    for it in arr:
        oi = to_float(it.get("p"))
        bars.append({
            "date": it["d"], "open": to_float(it.get("o")), "high": to_float(it.get("h")),
            "low": to_float(it.get("l")), "close": to_float(it.get("c")),
            "volume": to_float(it.get("v")),
            "open_interest": oi if (oi is not None and oi > 0) else None,
        })
    return BarsResult(bars=_tail(bars, limit), source_id="sina_inner", code=symbol)


def fetch_sina_hf(symbol: str, limit: int = 420) -> BarsResult:
    """外盘期货：GlobalFuturesService 日K（date/open/high/low/close/volume/position）。"""
    symbol = symbol[3:] if str(symbol).lower().startswith("hf_") else symbol
    r = http_get(
        "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%%20_%s=/"
        "GlobalFuturesService.getGlobalFuturesDailyKLine" % symbol,
        params={"symbol": symbol}, headers=SINA_HEADERS)
    arr = _jsonp(r.text)
    bars = []
    for it in arr:
        oi = to_float(it.get("position"))
        bars.append({
            "date": it["date"], "open": to_float(it.get("open")), "high": to_float(it.get("high")),
            "low": to_float(it.get("low")), "close": to_float(it.get("close")),
            "volume": to_float(it.get("volume")),
            "open_interest": oi if (oi is not None and oi > 0) else None,
        })
    return BarsResult(bars=_tail(bars, limit), source_id="sina_hf", code="hf_" + symbol)


def fetch_sina_us(symbol: str, limit: int = 420) -> BarsResult:
    """美股：US_MinKService 日K（d/o/h/l/c/v）。"""
    r = http_get(
        "https://stock.finance.sina.com.cn/usstock/api/jsonp_v2.php/var%20x=/"
        "US_MinKService.getDailyK", params={"symbol": symbol}, headers=SINA_HEADERS)
    arr = _jsonp(r.text)
    bars = []
    for it in arr:
        bars.append({
            "date": it["d"], "open": to_float(it.get("o")), "high": to_float(it.get("h")),
            "low": to_float(it.get("l")), "close": to_float(it.get("c")),
            "volume": to_float(it.get("v")), "open_interest": None,
        })
    return BarsResult(bars=_tail(bars, limit), source_id="sina_us", code=symbol)


def fetch_sina_cn(symbol: str, limit: int = 420) -> BarsResult:
    """A股/ETF 日K：CN_MarketData.getKLineData（symbol 形如 sz159516 / sh515790）。"""
    r = http_get(
        "https://money.finance.sina.com.cn/quotes_service/api/json_v2.php/"
        "CN_MarketData.getKLineData",
        params={"symbol": symbol, "scale": "240", "ma": "no", "datalen": str(max(limit, 60))},
        headers=SINA_HEADERS)
    arr = r.json() or []
    bars = []
    for it in arr:
        bars.append({
            "date": it["day"], "open": to_float(it.get("open")), "high": to_float(it.get("high")),
            "low": to_float(it.get("low")), "close": to_float(it.get("close")),
            "volume": to_float(it.get("volume")), "open_interest": None,
        })
    return BarsResult(bars=_tail(bars, limit), source_id="sina_cn", code=symbol)


def fetch_sina_fx(symbol: str, limit: int = 420) -> BarsResult:
    """外汇日K：NewForexService.getDayKLine；行格式 date,open,low,high,close。"""
    r = http_get(
        "https://vip.stock.finance.sina.com.cn/forex/api/jsonp.php/var%%20_%s=/"
        "NewForexService.getDayKLine" % symbol,
        params={"symbol": symbol}, headers=SINA_HEADERS)
    text = r.text
    a = text.find('=("')
    b = text.rfind('")')
    if a < 0 or b < 0:
        raise ProviderError("bad fx jsonp payload")
    rows = [x for x in text[a + 3:b].split("|") if x.strip()]
    bars = []
    for row in rows:
        cols = row.split(",")
        if len(cols) < 5:
            continue
        # 列顺序实测为：date, open, low, high, close
        bars.append({
            "date": cols[0], "open": to_float(cols[1]), "low": to_float(cols[2]),
            "high": to_float(cols[3]), "close": to_float(cols[4]),
            "volume": None, "open_interest": None,
        })
    return BarsResult(bars=_tail(bars, limit), source_id="sina_fx", code=symbol.replace("fx_", "").upper())


def fetch_sina_crypto(symbol: str, limit: int = 420) -> BarsResult:
    """加密快照：仅当日快照，无日K；历史由每日入库累积。symbol 形如 btc_btcbtcusd。"""
    r = http_get("https://hq.sinajs.cn/list=%s" % symbol, headers=SINA_HEADERS)
    r.encoding = "gbk"
    m = re.search(r'="([^"]*)"', r.text)
    if not m or not m.group(1):
        raise ProviderError("empty crypto snapshot")
    parts = m.group(1).split(",")
    if len(parts) < 12:
        raise ProviderError("short crypto snapshot")
    price = to_float(parts[8])
    date = parts[11]
    if price is None:
        raise ProviderError("no crypto price")
    vol = to_float(parts[13]) if len(parts) > 13 else None
    bar = {"date": date, "open": price, "high": price, "low": price, "close": price,
           "volume": vol, "open_interest": None}
    return BarsResult(bars=[bar], source_id="sina_crypto", code=symbol.upper(), name=parts[9])
