# -*- coding: utf-8 -*-
"""模拟数据模式：用 sim 生成器构造全量日K，并实时计算指标（按天缓存）。"""
from __future__ import annotations

from .. import config, db, indicators
from ..providers.sim import sim_bars
from ..utils import today_str
from . import indicator_service

_cache: dict = {"date": None, "products": None, "bars": None, "ind_map": None, "theme_map": None}


def clear() -> None:
    _cache.update({"date": None, "products": None, "bars": None, "ind_map": None, "theme_map": None})


def get_sim_data() -> dict:
    today = today_str()
    if _cache["date"] == today and _cache["ind_map"] is not None:
        return _cache
    products = db.query("SELECT * FROM product WHERE active=1")
    bars_by_pid: dict[str, list] = {}
    for p in products:
        res = sim_bars(p["product_id"], p.get("asset_type"), config.SYNC_LIMIT)
        bars_by_pid[p["product_id"]] = res.bars
    ind_map: dict = {}
    for p in products:
        ind = indicators.compute_indicators(bars_by_pid.get(p["product_id"], []))
        for period in config.PERIOD_KEYS:
            ind_map[(p["product_id"], period)] = indicator_service.indicator_row(
                p["product_id"], period, ind, "simulated")
    weights = indicator_service.get_weights_by_theme()
    rules = indicator_service.load_rules()
    theme_map = indicator_service.compute_theme_aggregates(products, ind_map, weights, rules)
    _cache.update({"date": today, "products": products, "bars": bars_by_pid,
                   "ind_map": ind_map, "theme_map": theme_map})
    return _cache
