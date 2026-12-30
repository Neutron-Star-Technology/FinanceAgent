# -*- coding: utf-8 -*-
"""指标计算服务：产品指标落库、主题加权聚合、主题状态判定。"""
from __future__ import annotations

import json

from .. import config, db, indicators
from ..utils import now_iso

_RULES_CACHE: dict = {"mtime": None, "rules": None}


def load_rules() -> dict:
    path = config.SEED_DIR / "status_rules.json"
    try:
        mtime = path.stat().st_mtime
    except OSError:
        mtime = None
    if _RULES_CACHE["rules"] is None or _RULES_CACHE["mtime"] != mtime:
        try:
            _RULES_CACHE["rules"] = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _RULES_CACHE["rules"] = {}
        _RULES_CACHE["mtime"] = mtime
    return _RULES_CACHE["rules"]


def get_weights_by_theme() -> dict[str, dict[str, float]]:
    """{theme_id: {product_id: weight}}，同一产品取最新 effective_date 的记录。"""
    rows = db.query(
        "SELECT theme_id, product_id, weight, effective_date FROM product_weight "
        "ORDER BY effective_date ASC")
    latest: dict[tuple, tuple] = {}
    for r in rows:
        latest[(r["theme_id"], r["product_id"])] = (r["effective_date"], float(r["weight"]))
    out: dict[str, dict[str, float]] = {}
    for (tid, pid), (_, w) in latest.items():
        out.setdefault(tid, {})[pid] = w
    return out


def indicator_row(product_id: str, period: str, ind: dict, calc_time: str) -> dict:
    return {
        "product_id": product_id,
        "calculation_time": calc_time,
        "period": period,
        "return_rate": ind["returns"].get(period),
        "volatility": ind.get("volatility"),
        "z_score": ind["z_scores"].get(period),
        "volume_change": ind.get("volume_change"),
        "trend_score": ind.get("trend_score"),
        "momentum_score": ind.get("momentum_score"),
        "trend_label": ind.get("trend_label"),
        "open_interest_change": ind.get("open_interest_change"),
    }


def aggregate_products(tprods: list[dict], wmap: dict[str, float], ind_map: dict,
                       rules: dict) -> dict:
    """对一组产品做加权聚合（主题/二级/市场筛选共用）。返回 {period: {...}}。"""
    total_w = sum(wmap.get(p["product_id"], 0.0) for p in tprods) or 0.0

    def wavg(period: str, field: str):
        num = den = 0.0
        for p in tprods:
            w = wmap.get(p["product_id"], 0.0)
            if w <= 0:
                continue
            row = ind_map.get((p["product_id"], period))
            if not row:
                continue
            v = row.get(field)
            if v is None:
                continue
            num += float(v) * w
            den += w
        return round(num / den, 4) if den > 0 else None

    def wcov(period: str, field: str):
        if total_w <= 0:
            return 0.0
        den = 0.0
        for p in tprods:
            w = wmap.get(p["product_id"], 0.0)
            if w <= 0:
                continue
            row = ind_map.get((p["product_id"], period))
            if not row:
                continue
            if row.get(field) is not None:
                den += w
        return round(den / total_w, 4)

    out: dict = {}
    ret_1m = wavg("1M", "return_rate")
    ret_3m = wavg("3M", "return_rate")
    for period in config.PERIOD_KEYS:
        metrics = {m: wavg(period, m) for m in config.METRIC_KEYS}
        coverage = {m: wcov(period, m) for m in config.METRIC_KEYS}
        trend = wavg(period, "trend_score")
        mom = wavg(period, "momentum_score")
        z = wavg(period, "z_score")
        status, reason = indicators.theme_status(
            trend, mom, z, ret_1m, ret_3m, coverage["return_rate"], rules)
        out[period] = {
            "metrics": metrics, "coverage": coverage,
            "trend_score": trend, "momentum_score": mom, "z_score": z,
            "status": status, "status_reason": reason,
            "ret_1m": ret_1m, "ret_3m": ret_3m,
            "product_count": sum(1 for p in tprods if wmap.get(p["product_id"], 0.0) > 0),
        }
    return out


def compute_theme_aggregates(products: list[dict], ind_map: dict,
                             weights_by_theme: dict, rules: dict) -> dict:
    themes = db.query("SELECT * FROM theme WHERE theme_level=1 AND enabled=1")
    out: dict = {}
    for t in themes:
        tid = t["theme_id"]
        tprods = [p for p in products
                  if p["theme_id"] == tid and p.get("product_tier", "core_default") == "core_default"]
        agg = aggregate_products(tprods, weights_by_theme.get(tid, {}), ind_map, rules)
        for period, data in agg.items():
            out[(tid, period)] = data
    return out


def compute_and_store_all() -> str:
    """读取 DB 全部真实日K -> 计算产品/主题指标 -> 覆盖写入 indicator/theme_indicator。"""
    products = db.query("SELECT * FROM product WHERE active=1")
    bars_rows = db.query(
        "SELECT product_id, timestamp, open, high, low, close, volume, open_interest "
        "FROM market_data WHERE period='1d' ORDER BY product_id, timestamp ASC")
    bars_by_pid: dict[str, list] = {}
    for r in bars_rows:
        bars_by_pid.setdefault(r["product_id"], []).append({
            "date": r["timestamp"], "open": r["open"], "high": r["high"], "low": r["low"],
            "close": r["close"], "volume": r["volume"], "open_interest": r["open_interest"],
        })

    calc_time = now_iso()
    ind_rows = []
    ind_map = {}
    for p in products:
        pid = p["product_id"]
        bars = bars_by_pid.get(pid, [])
        ind = indicators.compute_indicators(bars)
        for period in config.PERIOD_KEYS:
            row = indicator_row(pid, period, ind, calc_time)
            ind_map[(pid, period)] = row
            ind_rows.append(row)

    weights = get_weights_by_theme()
    rules = load_rules()
    theme_map = compute_theme_aggregates(products, ind_map, weights, rules)

    theme_rows = []
    for (tid, period), agg in theme_map.items():
        for metric in config.METRIC_KEYS:
            theme_rows.append((
                tid, calc_time, period, metric, agg["metrics"].get(metric),
                agg["trend_score"], agg["status"], agg["status_reason"],
                agg["coverage"].get(metric, 0.0)))

    with db.connect() as conn:
        conn.execute("DELETE FROM indicator")
        conn.execute("DELETE FROM theme_indicator")
        conn.executemany(
            "INSERT INTO indicator(product_id, calculation_time, period, return_rate, volatility, "
            "z_score, volume_change, trend_score, momentum_score, trend_label, open_interest_change) "
            "VALUES(:product_id, :calculation_time, :period, :return_rate, :volatility, :z_score, "
            ":volume_change, :trend_score, :momentum_score, :trend_label, :open_interest_change)", ind_rows)
        conn.executemany(
            "INSERT INTO theme_indicator(theme_id, calculation_time, period, metric, value, "
            "trend_score, status, status_reason, coverage) VALUES(?,?,?,?,?,?,?,?,?)", theme_rows)
        conn.execute(
            "INSERT INTO app_setting(key, value) VALUES('last_calc_time', ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (calc_time,))
    return calc_time
