# -*- coding: utf-8 -*-
"""数据源注册表：按 source_id 路由到适配器，统一节流。"""
from __future__ import annotations

import time

from .. import config
from .base import BarsResult, ProviderError, throttle
from . import eastmoney, sim, sina

_THROTTLE = {
    "eastmoney": config.EM_INTERVAL,
    "eastmoney_dc": 0.0,
    "sina_inner": 0.05,
    "sina_hf": 0.05,
    "sina_us": 0.06,
    "sina_cn": 0.05,
    "sina_fx": 0.05,
    "sina_crypto": 0.05,
    "sim": 0.0,
}

_FETCHERS = {
    "sina_inner": sina.fetch_sina_inner,
    "sina_hf": sina.fetch_sina_hf,
    "sina_us": sina.fetch_sina_us,
    "sina_cn": sina.fetch_sina_cn,
    "sina_fx": sina.fetch_sina_fx,
    "sina_crypto": sina.fetch_sina_crypto,
    "eastmoney": eastmoney.fetch_eastmoney,
    "eastmoney_dc": eastmoney.fetch_eastmoney_dc,
}


def fetch_bars(source_id: str, source_symbol: str, limit: int = 420,
               product: dict | None = None) -> BarsResult:
    if source_id == "sim":
        return sim.sim_bars(product["product_id"] if product else source_symbol,
                            (product or {}).get("asset_type"), limit)
    fn = _FETCHERS.get(source_id)
    if fn is None:
        raise ProviderError(f"unsupported source_id: {source_id}")
    last = None
    for attempt in range(3):
        try:
            throttle(source_id, _THROTTLE.get(source_id, 0.05))
            return fn(source_symbol, limit)
        except ProviderError as e:
            last = e
            if attempt < 2:
                time.sleep(0.7 * (attempt + 1))
    raise last  # type: ignore[misc]
