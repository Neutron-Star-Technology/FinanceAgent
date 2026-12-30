# -*- coding: utf-8 -*-
"""市场数据服务：统一真实/模拟数据读取、雷达聚合、主题/产品详情、历史走势、数据状态。"""
from __future__ import annotations

import math
from datetime import date

from .. import config, db, indicators
from ..providers import base as provider_base
from ..providers.sim import sim_bars
from ..utils import exchange_region_name, today_str
from . import indicator_service, sim_service, sync_service

RANGE_DAYS = {"1D": 30, "1W": 30, "1M": 21, "3M": 63, "6M": 126, "1Y": 250}


def is_sim() -> bool:
    return db.simulated_mode()


def _products() -> list[dict]:
    return db.query("SELECT * FROM product WHERE active=1")


_ASOF_CACHE: dict = {}
_ASOF_CACHE_MAX = 48


def clear_asof_cache() -> None:
    _ASOF_CACHE.clear()


def _latest_market_date(mode: str) -> str:
    if mode == "simulated":
        d = sim_service.get_sim_data()
        for bars in (d.get("bars") or {}).values():
            if bars:
                return bars[-1]["date"]
        return today_str()
    row = db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'")
    return (row or {}).get("m") or ""


def _ind_map_from_bars(products: list[dict], bars_by_pid: dict, stamp: str) -> dict:
    ind_map: dict = {}
    for p in products:
        bars = bars_by_pid.get(p["product_id"], [])
        ind = indicators.compute_indicators(bars)
        for period in config.PERIOD_KEYS:
            ind_map[(p["product_id"], period)] = indicator_service.indicator_row(
                p["product_id"], period, ind, stamp)
    return ind_map


def get_maps(as_of: str | None = None):
    """返回 (products, ind_map, theme_map, mode)。
    as_of=YYYY-MM-DD 时按“截至该日”的历史日K即时计算指标快照（回放口径）。"""
    mode = "simulated" if is_sim() else "real"
    latest = _latest_market_date(mode)
    if as_of and latest and as_of >= latest:
        as_of = None
    if not as_of:
        if mode == "simulated":
            d = sim_service.get_sim_data()
            return d["products"], d["ind_map"], d["theme_map"], "simulated"
        products = _products()
        rows = db.query(
            "SELECT i.* FROM indicator i WHERE i.calculation_time = "
            "(SELECT value FROM app_setting WHERE key='last_calc_time')")
        ind_map = {(r["product_id"], r["period"]): r for r in rows}
        weights = indicator_service.get_weights_by_theme()
        rules = indicator_service.load_rules()
        theme_map = indicator_service.compute_theme_aggregates(products, ind_map, weights, rules)
        return products, ind_map, theme_map, "real"

    cache_key = (mode, as_of, latest)
    cached = _ASOF_CACHE.get(cache_key)
    if cached:
        return cached[0], cached[1], cached[2], mode
    if mode == "simulated":
        d = sim_service.get_sim_data()
        products = d["products"]
        bars_by_pid = {pid: [b for b in (bars or []) if b["date"] <= as_of]
                       for pid, bars in (d.get("bars") or {}).items()}
    else:
        products = _products()
        rows = db.query(
            "SELECT product_id, timestamp, open, high, low, close, volume, open_interest "
            "FROM market_data WHERE period='1d' AND timestamp<=? ORDER BY product_id, timestamp ASC",
            (as_of,))
        bars_by_pid = {}
        for r in rows:
            bars_by_pid.setdefault(r["product_id"], []).append({
                "date": r["timestamp"], "open": r["open"], "high": r["high"], "low": r["low"],
                "close": r["close"], "volume": r["volume"], "open_interest": r["open_interest"]})
    ind_map = _ind_map_from_bars(products, bars_by_pid, "as_of:" + as_of)
    weights = indicator_service.get_weights_by_theme()
    rules = indicator_service.load_rules()
    theme_map = indicator_service.compute_theme_aggregates(products, ind_map, weights, rules)
    if len(_ASOF_CACHE) >= _ASOF_CACHE_MAX:
        _ASOF_CACHE.clear()
    _ASOF_CACHE[cache_key] = (products, ind_map, theme_map)
    return products, ind_map, theme_map, mode


def bars_of(product: dict, limit: int | None = None, as_of: str | None = None) -> list[dict]:
    if is_sim():
        bars = sim_bars(product["product_id"], product.get("asset_type"), config.SYNC_LIMIT).bars
        if as_of:
            bars = [b for b in bars if b["date"] <= as_of]
    else:
        if as_of:
            bars = db.query(
                "SELECT timestamp AS date, open, high, low, close, volume, open_interest "
                "FROM market_data WHERE product_id=? AND period='1d' AND timestamp<=? ORDER BY timestamp ASC",
                (product["product_id"], as_of))
        else:
            bars = db.query(
                "SELECT timestamp AS date, open, high, low, close, volume, open_interest "
                "FROM market_data WHERE product_id=? AND period='1d' ORDER BY timestamp ASC",
                (product["product_id"],))
    if limit:
        bars = bars[-limit:]
    return bars


def latest_bar(product: dict) -> dict | None:
    bars = bars_of(product, 2)
    return bars[-1] if bars else None


def previous_bar(product: dict) -> dict | None:
    bars = bars_of(product, 2)
    return bars[-2] if len(bars) > 1 else None


def filter_market(prods: list[dict], market: str) -> list[dict]:
    if not market or market == "global":
        market = "cn"
    return [p for p in prods if exchange_region_name(p.get("exchange")) == market]


# ---------------- radar ----------------

def get_radar(period: str = "1W", metric: str = "return_rate", level: str = "theme",
              theme_id: str | None = None, market: str = "cn",
              as_of: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        raise ValueError(f"不支持的周期: {period}")
    if metric not in config.METRIC_KEYS:
        raise ValueError(f"不支持的指标: {metric}")
    if level not in ("theme", "sub", "product"):
        raise ValueError(f"不支持的层级: {level}")
    if market not in config.MARKET_KEYS:
        market = "cn"

    products, ind_map, theme_map, mode = get_maps(as_of)
    weights = indicator_service.get_weights_by_theme()
    rules = indicator_service.load_rules()
    items: list[dict] = []

    if level == "theme":
        themes = db.query(
            "SELECT * FROM theme WHERE theme_level=1 AND enabled=1 ORDER BY display_order")
        for t in themes:
            tid = t["theme_id"]
            tprods = [p for p in products
                      if p["theme_id"] == tid and p.get("product_tier", "core_default") == "core_default"]
            sel = filter_market(tprods, market)
            agg = indicator_service.aggregate_products(
                sel, weights.get(tid, {}), ind_map, rules).get(period, {})
            val = (agg.get("metrics") or {}).get(metric)
            cov = (agg.get("coverage") or {}).get(metric, 0.0)
            trend = agg.get("trend_score")
            items.append({
                "id": tid, "name": t["theme_name"], "value": val,
                "has_data": val is not None,
                "status": agg.get("status") or "数据不足",
                "status_reason": agg.get("status_reason") or "",
                "trend_score": trend,
                "trend_label": indicators.trend_label_of(trend),
                "coverage": round(cov, 4),
                "product_count": agg.get("product_count", len(sel)),
            })
    elif level == "sub":
        if not theme_id:
            raise ValueError("level=sub 需要提供 theme 参数")
        subs = db.query(
            "SELECT * FROM theme WHERE parent_theme_id=? AND enabled=1 ORDER BY display_order",
            (theme_id,))
        for s in subs:
            sid = s["theme_id"]
            sprods = [p for p in products
                      if p["theme_id"] == theme_id and p["sub_theme_id"] == sid
                      and p.get("product_tier", "core_default") == "core_default"]
            sel = filter_market(sprods, market)
            agg = indicator_service.aggregate_products(
                sel, weights.get(theme_id, {}), ind_map, rules).get(period, {})
            val = (agg.get("metrics") or {}).get(metric)
            cov = (agg.get("coverage") or {}).get(metric, 0.0)
            trend = agg.get("trend_score")
            ext_cnt = sum(1 for p in products
                          if p["theme_id"] == theme_id and p["sub_theme_id"] == sid
                          and p.get("product_tier") == "extended")
            items.append({
                "id": sid, "name": s["theme_name"], "value": val,
                "has_data": val is not None,
                "status": agg.get("status") or "数据不足",
                "status_reason": agg.get("status_reason") or "",
                "trend_score": trend,
                "trend_label": indicators.trend_label_of(trend),
                "coverage": round(cov, 4),
                "product_count": len(sprods),
                "extended_count": ext_cnt,
                "note": "" if sprods else "暂无核心产品",
                "parent_id": theme_id,
            })
    else:  # product
        tprods = [p for p in products
                  if (not theme_id or p["theme_id"] == theme_id)
                  and p.get("product_tier", "core_default") == "core_default"]
        tprods = filter_market(tprods, market)
        tprods.sort(key=lambda p: (p.get("theme_id") or "", p.get("sub_theme_id") or "", p["product_id"]))
        abn = float(rules.get("abnormal_abs_z", 2.5))
        for p in tprods:
            pid = p["product_id"]
            row = ind_map.get((pid, period)) or {}
            val = row.get(metric)
            z = row.get("z_score")
            trend = row.get("trend_score")
            trend_label = row.get("trend_label")
            has_row = bool(row) and trend_label is not None
            status = ("数据不足" if not has_row else
                      ("异常波动" if z is not None and abs(z) >= abn else (trend_label or "震荡")))
            items.append({
                "id": pid, "name": p["product_name"], "value": val,
                "has_data": val is not None,
                "has_row": has_row,
                "status": status,
                "trend_score": trend,
                "trend_label": trend_label,
                "coverage": 1.0 if val is not None else 0.0,
                "ticker": p.get("ticker"),
                "is_proxy": p.get("product_role") == "proxy",
                "benchmark_flag": bool(p.get("benchmark_flag")),
                "theme_id": p.get("theme_id"),
                "sub_theme_id": p.get("sub_theme_id"),
                "notes": p.get("notes") or "",
            })

    return {
        "level": level, "period": period, "metric": metric, "theme": theme_id,
        "market": market, "items": items, "as_of": as_of,
        "metric_meta": config.METRIC_MAP.get(metric),
    }


# ---------------- timeline / replay / period changes ----------------

def _calendar_dates() -> list[str]:
    if is_sim():
        d = sim_service.get_sim_data()
        dates = set()
        for bars in (d.get("bars") or {}).values():
            for b in bars or []:
                dates.add(b["date"])
        return sorted(dates)
    rows = db.query("SELECT DISTINCT timestamp AS d FROM market_data WHERE period='1d' ORDER BY timestamp ASC")
    return [r["d"] for r in rows]


def make_timeline_points(dates: list[str], granularity: str = "day", count: int = 5) -> list[dict]:
    """把交易日序列按 日/周/月 分组，取最近 count 期；每期 date = 该期最后交易日。"""
    if not dates:
        return []
    try:
        count = max(1, min(int(count or 5), 36))
    except Exception:  # noqa: BLE001
        count = 5
    groups: list[list[str]] = []
    if granularity == "week":
        prev_key = None
        for d in dates:
            iso = date.fromisoformat(d).isocalendar()
            k = (iso[0], iso[1])
            if k != prev_key:
                groups.append([d])
                prev_key = k
            else:
                groups[-1].append(d)
    elif granularity == "month":
        prev_key = None
        for d in dates:
            k = d[:7]
            if k != prev_key:
                groups.append([d])
                prev_key = k
            else:
                groups[-1].append(d)
    else:
        groups = [[d] for d in dates]
    picked = groups[-count:]
    total = len(picked)
    out = []
    for i, g in enumerate(picked):
        d = g[-1]
        label = d[5:] if granularity in ("day", "week") else d[:7]
        out.append({
            "index": i + 1, "of": total, "date": d, "range": [g[0], g[-1]],
            "label": label, "is_latest": i == total - 1,
            "title": ("%s（%s ~ %s）" % (d, g[0], g[-1])) if len(g) > 1 else d,
        })
    return out


def get_radar_timeline(granularity: str = "day", count: int = 5) -> dict:
    if granularity not in ("day", "week", "month"):
        raise ValueError("granularity 只能是 day/week/month")
    dates = _calendar_dates()
    pts = make_timeline_points(dates, granularity, count)
    return {"granularity": granularity, "count": len(pts), "points": pts,
            "mode": "simulated" if is_sim() else "real"}


def get_period_changes(level: str, ident: str | None, period: str, metric: str = "return_rate",
                       granularity: str = "day", count: int = 5, market: str = "cn") -> dict:
    """近期各期变化：每期 = 截至该期最后交易日的所选周期+指标的雷达值（快照口径）。"""
    if level not in ("theme", "product"):
        raise ValueError("level 只能是 theme 或 product")
    if not ident:
        raise ValueError("缺少 id 参数")
    if period not in config.PERIOD_KEYS:
        raise ValueError("不支持的周期: %s" % period)
    if metric not in config.METRIC_KEYS:
        metric = "return_rate"
    if granularity not in ("day", "week", "month"):
        raise ValueError("granularity 只能是 day/week/month")
    products_all = _products()
    prod_by_id = {x["product_id"]: x for x in products_all}
    if level == "theme":
        if not db.query_one("SELECT 1 AS x FROM theme WHERE theme_id=? AND theme_level=1", (ident,)):
            raise ValueError("主题不存在: %s" % ident)
        if market not in config.MARKET_KEYS:
            market = "cn"
        tprods = filter_market([x for x in products_all
                                if x["theme_id"] == ident and x.get("product_tier", "core_default") == "core_default"],
                               market)
        wmap = indicator_service.get_weights_by_theme().get(ident, {})
        rules = indicator_service.load_rules()
        bars_cache = {x["product_id"]: bars_of(x) for x in tprods}
    else:
        if ident not in prod_by_id:
            raise ValueError("产品不存在: %s" % ident)
        tprods = [prod_by_id[ident]]
        wmap = {}
        rules = {}
        bars_cache = {ident: bars_of(prod_by_id[ident])}

    timeline = get_radar_timeline(granularity, count)
    mode = "simulated" if is_sim() else "real"
    latest = _latest_market_date(mode)
    out_points = []
    for pt in timeline["points"]:
        as_of = None if pt["date"] >= latest else pt["date"]
        ind_map_local = {}
        for x in tprods:
            bars = bars_cache.get(x["product_id"], [])
            if as_of:
                bars = [b for b in bars if b["date"] <= as_of]
            ind = indicators.compute_indicators(bars)
            ind_map_local[(x["product_id"], period)] = indicator_service.indicator_row(
                x["product_id"], period, ind, "as_of:" + (as_of or "latest"))
        val = None
        status = None
        if level == "theme":
            agg = indicator_service.aggregate_products(tprods, wmap, ind_map_local, rules).get(period, {})
            val = (agg.get("metrics") or {}).get(metric)
            status = agg.get("status")
        else:
            row = ind_map_local.get((ident, period)) or {}
            val = row.get(metric)
            status = row.get("trend_label")
        out_points.append({**pt, "value": val, "has_data": val is not None,
                           "status": status, "as_of": as_of})
    return {"level": level, "id": ident, "period": period, "metric": metric,
            "granularity": granularity, "count": len(out_points), "points": out_points}


def resample_ohlc(bars: list[dict], timeframe: str = "day") -> list[dict]:
    """日K重采样为周K/月K（open=首、high=max、low=min、close=末、volume=sum、date=该期最后交易日）。"""
    if not bars or timeframe not in ("week", "month"):
        return bars
    groups: list[list[dict]] = []
    prev_key = None
    for b in bars:
        d = b.get("date") or ""
        if timeframe == "week":
            try:
                iso = date.fromisoformat(d).isocalendar()
                key = (iso[0], iso[1])
            except Exception:  # noqa: BLE001
                key = d
        else:
            key = d[:7]
        if key != prev_key:
            groups.append([b])
            prev_key = key
        else:
            groups[-1].append(b)
    out = []
    for g in groups:
        opens = [x["open"] for x in g if x.get("open") is not None]
        highs = [x["high"] for x in g if x.get("high") is not None]
        lows = [x["low"] for x in g if x.get("low") is not None]
        vols = [x["volume"] for x in g if x.get("volume") is not None]
        last = g[-1]
        out.append({
            "date": last["date"],
            "open": opens[0] if opens else None,
            "high": max(highs) if highs else None,
            "low": min(lows) if lows else None,
            "close": last.get("close"),
            "volume": sum(vols) if vols else None,
            "open_interest": last.get("open_interest"),
        })
    return out


def resample_points(points: list[dict], timeframe: str = "day") -> list[dict]:
    """把日频序列按周/月聚合（取每期最后一个点）。"""
    if not points or timeframe not in ("week", "month"):
        return points
    out: list[dict] = []
    prev_key = None
    for pt in points:
        d = pt.get("date") or ""
        if timeframe == "week":
            try:
                iso = date.fromisoformat(d).isocalendar()
                key = (iso[0], iso[1])
            except Exception:  # noqa: BLE001
                key = d
        else:
            key = d[:7]
        if key != prev_key:
            out.append(dict(pt))
            prev_key = key
        else:
            out[-1] = dict(pt)
    return out


# ---------------- themes ----------------

def get_themes_tree() -> list[dict]:
    themes = db.query("SELECT * FROM theme ORDER BY theme_level ASC, display_order ASC, theme_id ASC")
    products = db.query("SELECT theme_id, sub_theme_id, product_tier, active FROM product")
    l1 = [t for t in themes if t["theme_level"] == 1]
    l2 = [t for t in themes if t["theme_level"] == 2]
    core_cnt: dict = {}
    ext_cnt: dict = {}
    for p in products:
        if not p["active"]:
            continue
        if p["product_tier"] == "core_default":
            core_cnt[p["theme_id"]] = core_cnt.get(p["theme_id"], 0) + 1
        else:
            ext_cnt[p["sub_theme_id"]] = ext_cnt.get(p["sub_theme_id"], 0) + 1
    out = []
    for t in l1:
        subs = []
        for s in l2:
            if s["parent_theme_id"] == t["theme_id"]:
                subs.append({
                    "theme_id": s["theme_id"], "theme_name": s["theme_name"],
                    "display_order": s["display_order"], "enabled": bool(s["enabled"]),
                    "core_count": sum(1 for p in products if p["sub_theme_id"] == s["theme_id"]
                                      and p["product_tier"] == "core_default" and p["active"]),
                    "extended_count": ext_cnt.get(s["theme_id"], 0),
                })
        out.append({
            "theme_id": t["theme_id"], "theme_name": t["theme_name"],
            "description": t["description"], "display_order": t["display_order"],
            "enabled": bool(t["enabled"]), "core_count": core_cnt.get(t["theme_id"], 0),
            "sub_themes": subs,
        })
    return out


def get_theme_detail(theme_id: str, period: str = "1W", timeframe: str = "day",
                    market: str = "cn", as_of: str | None = None) -> dict | None:
    theme = db.query_one("SELECT * FROM theme WHERE theme_id=? AND theme_level=1", (theme_id,))
    if not theme:
        return None
    if market not in config.MARKET_KEYS:
        market = "cn"
    products, ind_map, theme_map, mode = get_maps(as_of)
    weights = indicator_service.get_weights_by_theme()
    wmap = weights.get(theme_id, {})
    rules = indicator_service.load_rules()
    abn = float(rules.get("abnormal_abs_z", 2.5))
    tprods = filter_market([p for p in products
                            if p["theme_id"] == theme_id and p.get("product_tier", "core_default") == "core_default"],
                           market)
    subs = db.query("SELECT * FROM theme WHERE parent_theme_id=? ORDER BY display_order", (theme_id,))
    sub_name = {s["theme_id"]: s["theme_name"] for s in subs}

    plist = []
    for p in tprods:
        pid = p["product_id"]
        row = ind_map.get((pid, period)) or {}
        returns = {pk: (ind_map.get((pid, pk)) or {}).get("return_rate") for pk in config.PERIOD_KEYS}
        lb = (bars_of(p, 2, as_of) or [None])[-1]
        plist.append({
            "product_id": pid, "product_name": p["product_name"], "ticker": p.get("ticker"),
            "exchange": p.get("exchange"), "market_type": p.get("market_type"),
            "product_role": p.get("product_role"),
            "is_proxy": p.get("product_role") == "proxy",
            "benchmark_flag": bool(p.get("benchmark_flag")),
            "sub_theme_id": p.get("sub_theme_id"),
            "sub_theme_name": sub_name.get(p.get("sub_theme_id"), ""),
            "weight": round(wmap.get(pid, 0.0), 2),
            "value": row.get("return_rate"), "z_score": row.get("z_score"),
            "trend_score": row.get("trend_score"), "trend_label": row.get("trend_label"),
            "volatility": row.get("volatility"), "volume_change": row.get("volume_change"),
            "open_interest_change": row.get("open_interest_change"),
            "returns": returns,
            "latest_close": lb.get("close") if lb else None,
            "latest_date": lb.get("date") if lb else None,
        })
    ranking = sorted([x for x in plist if x.get("value") is not None],
                     key=lambda x: x["value"], reverse=True)
    vals = [x["value"] for x in plist if x.get("value") is not None]
    agg_all = indicator_service.aggregate_products(tprods, wmap, ind_map, rules)
    agg = agg_all.get(period) or {}
    period_summary = {}
    for pk in config.PERIOD_KEYS:
        a = agg_all.get(pk) or {}
        period_summary[pk] = {
            "value": (a.get("metrics") or {}).get("return_rate"),
            "status": a.get("status"), "trend_score": a.get("trend_score"),
            "coverage": (a.get("coverage") or {}).get("return_rate"),
        }
    anomalies = [{
        "product_id": x["product_id"], "product_name": x["product_name"],
        "z_score": x["z_score"], "trend_label": x["trend_label"],
        "reason": "|Z|=%.2f ≥ %.1f" % (abs(x["z_score"]), abn),
    } for x in plist if x["z_score"] is not None and abs(x["z_score"]) >= abn]

    rel = db.query(
        "SELECT * FROM relation WHERE source_theme_id=? OR target_theme_id=?", (theme_id, theme_id))
    tid_names = {t["theme_id"]: t["theme_name"]
                 for t in db.query("SELECT theme_id, theme_name FROM theme WHERE theme_level=1")}
    related = []
    for r in rel:
        other = r["target_theme_id"] if r["source_theme_id"] == theme_id else r["source_theme_id"]
        related.append({
            "theme_id": other, "theme_name": tid_names.get(other, other),
            "relation_type": r["relation_type"], "relation_strength": r["relation_strength"],
            "label": r.get("label") or "",
        })

    ext_products = filter_market([p for p in products
                                  if p["theme_id"] == theme_id and p.get("product_tier") == "extended"],
                                 market)

    return {
        "theme_id": theme_id, "theme_name": theme["theme_name"],
        "description": theme["description"], "period": period, "market": market,
        "status": agg.get("status") or "数据不足", "status_reason": agg.get("status_reason") or "",
        "value": (agg.get("metrics") or {}).get("return_rate"),
        "trend_score": agg.get("trend_score"), "momentum_score": agg.get("momentum_score"),
        "trend_label": indicators.trend_label_of(agg.get("trend_score")),
        "coverage": (agg.get("coverage") or {}).get("return_rate", 0.0),
        "volatility": (agg.get("metrics") or {}).get("volatility"),
        "ret_1m": agg.get("ret_1m"), "ret_3m": agg.get("ret_3m"),
        "product_count": len(tprods),
        "extended_products": [{"product_id": p["product_id"], "product_name": p["product_name"],
                               "ticker": p.get("ticker")} for p in ext_products],
        "products": plist, "ranking": ranking,
        "dispersion": round(max(vals) - min(vals), 2) if len(vals) > 1 else None,
        "period_summary": period_summary,
        "anomalies": anomalies,
        "related_themes": related,
        "timeframe": timeframe if timeframe in ("day", "week", "month") else "day",
        "as_of": as_of or None,
        "theme_index": resample_points(theme_index_series(tprods, wmap, 280, as_of=as_of),
                                       timeframe if timeframe in ("day", "week", "month") else "day"),
        "sub_themes": [{"theme_id": s["theme_id"], "theme_name": s["theme_name"]} for s in subs],
    }


def theme_index_series(tprods: list[dict], wmap: dict, points: int = 120,
                       as_of: str | None = None) -> list[dict]:
    series: dict[str, tuple[dict, float]] = {}
    for p in tprods:
        w = wmap.get(p["product_id"], 0.0)
        if w <= 0:
            continue
        bars = bars_of(p, as_of=as_of)
        if len(bars) < 2:
            continue
        base = bars[0].get("close")
        if not base:
            continue
        mapping = {b["date"]: b["close"] / base * 100.0 for b in bars if b.get("close")}
        if len(mapping) >= 2:
            series[p["product_id"]] = (mapping, w)
    if not series:
        return []
    common = set.intersection(*[set(m.keys()) for m, _ in series.values()])
    if len(common) >= 20:
        dates = sorted(common)[-points:]
        out = []
        for d in dates:
            num = sum(m[d] * w for m, w in series.values())
            den = sum(w for _, w in series.values())
            out.append({"date": d, "value": round(num / den, 2)})
        return out
    # 日期不完全对齐时按并集前向填充
    all_dates = sorted(set().union(*[set(m.keys()) for m, _ in series.values()]))[-points:]
    out = []
    for d in all_dates:
        num = den = 0.0
        for m, w in series.values():
            prior = [k for k in m.keys() if k <= d]
            if not prior:
                continue
            num += m[max(prior)] * w
            den += w
        if den > 0:
            out.append({"date": d, "value": round(num / den, 2)})
    return out


# ---------------- product ----------------

def get_product_detail(product_id: str, period: str = "1W") -> dict | None:
    p = db.query_one("SELECT * FROM product WHERE product_id=?", (product_id,))
    if not p:
        return None
    if period not in config.PERIOD_KEYS:
        period = "1W"
    products, ind_map, theme_map, mode = get_maps()
    theme = db.query_one("SELECT theme_name FROM theme WHERE theme_id=?", (p.get("theme_id"),)) or {}
    sub = db.query_one("SELECT theme_name FROM theme WHERE theme_id=?", (p.get("sub_theme_id"),)) or {}
    wmap = indicator_service.get_weights_by_theme().get(p.get("theme_id"), {})
    row = ind_map.get((product_id, period)) or {}
    returns = {pk: (ind_map.get((product_id, pk)) or {}).get("return_rate")
               for pk in config.PERIOD_KEYS}
    z_scores = {pk: (ind_map.get((product_id, pk)) or {}).get("z_score")
                for pk in config.PERIOD_KEYS}
    bars = bars_of(p)
    ind = indicators.compute_indicators(bars)
    lb = bars[-1] if bars else None
    prev = bars[-2] if len(bars) > 1 else None
    pct_chg = None
    if lb and prev and prev.get("close"):
        pct_chg = round((lb["close"] / prev["close"] - 1.0) * 100.0, 2)
    sources = db.query(
        "SELECT source_id, source_symbol, priority FROM product_source WHERE product_id=? "
        "ORDER BY priority ASC", (product_id,))
    related = [{
        "product_id": x["product_id"], "product_name": x["product_name"],
        "product_role": x["product_role"], "ticker": x.get("ticker"),
        "trend_label": (ind_map.get((x["product_id"], period)) or {}).get("trend_label"),
    } for x in products if x["product_id"] != product_id
        and (x.get("sub_theme_id") == p.get("sub_theme_id") or x.get("theme_id") == p.get("theme_id"))][:8]
    links = db.query(
        "SELECT l.sub_theme_id, t.theme_name AS sub_name, t.parent_theme_id, pt.theme_name AS theme_name "
        "FROM product_theme_link l JOIN theme t ON t.theme_id=l.sub_theme_id "
        "LEFT JOIN theme pt ON pt.theme_id=t.parent_theme_id WHERE l.product_id=?", (product_id,))
    rel = db.query(
        "SELECT * FROM relation WHERE source_theme_id=? OR target_theme_id=?",
        (p.get("theme_id"), p.get("theme_id")))
    tid_names = {t["theme_id"]: t["theme_name"]
                 for t in db.query("SELECT theme_id, theme_name FROM theme WHERE theme_level=1")}
    chain = []
    for r in rel:
        other = r["target_theme_id"] if r["source_theme_id"] == p.get("theme_id") else r["source_theme_id"]
        chain.append({"theme_id": other, "theme_name": tid_names.get(other, other),
                      "relation_type": r["relation_type"], "label": r.get("label") or "",
                      "relation_strength": r["relation_strength"]})
    data_status = "simulated" if mode == "simulated" else ("missing" if not bars else "delayed")
    return {
        "product_id": p["product_id"], "product_name": p["product_name"], "ticker": p.get("ticker"),
        "exchange": p.get("exchange"), "market_type": p.get("market_type"),
        "asset_type": p.get("asset_type"), "currency": p.get("currency"),
        "quote_unit": p.get("quote_unit"), "theme_id": p.get("theme_id"),
        "theme_name": theme.get("theme_name", ""), "sub_theme_id": p.get("sub_theme_id"),
        "sub_theme_name": sub.get("theme_name", ""), "product_role": p.get("product_role"),
        "benchmark_flag": bool(p.get("benchmark_flag")), "product_tier": p.get("product_tier"),
        "is_proxy": p.get("product_role") == "proxy", "notes": p.get("notes") or "",
        "weight": round(wmap.get(product_id, 0.0), 2) if p.get("product_tier") == "core_default" else None,
        "sources": sources, "data_status": data_status, "period": period,
        "latest": {
            "date": lb["date"], "close": lb.get("close"), "pct_chg": pct_chg,
            "volume": lb.get("volume"), "open_interest": lb.get("open_interest"),
        } if lb else None,
        "returns": returns, "z_scores": z_scores,
        "return_rate": row.get("return_rate"), "z_score": row.get("z_score"),
        "volatility": row.get("volatility"), "volume_change": row.get("volume_change"),
        "open_interest_change": row.get("open_interest_change"),
        "trend_score": row.get("trend_score"), "momentum_score": row.get("momentum_score"),
        "trend_label": row.get("trend_label"),
        "technical": {
            "ma5": ind.get("ma5"), "ma20": ind.get("ma20"), "ma60": ind.get("ma60"),
            "rsi14": ind.get("rsi14"), "macd": ind.get("macd"),
        },
        "bars_count": len(bars),
        "related_products": related, "cross_theme_links": links, "industry_chain": chain,
    }


def get_product_history(product_id: str, limit: int = 260, timeframe: str = "day") -> dict | None:
    p = db.query_one("SELECT * FROM product WHERE product_id=?", (product_id,))
    if not p:
        return None
    tf = timeframe if timeframe in ("day", "week", "month") else "day"
    bars = bars_of(p, None)
    if tf != "day":
        bars = resample_ohlc(bars, tf)
    if limit:
        bars = bars[-limit:]
    series = indicators.compute_series(bars)
    return {
        "product_id": product_id, "product_name": p["product_name"],
        "ticker": p.get("ticker"), "exchange": p.get("exchange"),
        "timeframe": tf, "bars": bars, "series": series,
        "data_status": "simulated" if is_sim() else ("missing" if not bars else "delayed"),
        "mode": "simulated" if is_sim() else "real",
    }


def get_history_trend(ids: list[str], period: str = "1Y") -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1Y"
    ids = [x for x in ids if x]
    if not ids:
        ids = ["gc_comex", "btc"]
    products, ind_map, theme_map, mode = get_maps()
    pmap = {p["product_id"]: p for p in products}
    days = RANGE_DAYS.get(period, 250)
    items = []
    for pid in ids:
        p = pmap.get(pid)
        if not p:
            continue
        bars = bars_of(p)[-days:]
        series = []
        if bars:
            base = bars[0].get("close") or 1.0
            series = [[b["date"], round((b.get("close") or base) / base * 100.0, 2)] for b in bars]
        items.append({
            "product_id": pid, "name": p["product_name"], "ticker": p.get("ticker"),
            "exchange": p.get("exchange"), "market_type": p.get("market_type"),
            "asset_type": p.get("asset_type"), "currency": p.get("currency"),
            "quote_unit": p.get("quote_unit"),
            "period_return": (ind_map.get((pid, period)) or {}).get("return_rate"),
            "series": series,
            "frequency": "日线（区间内交易日）",
            "sample_count": len(bars),
            "first_date": bars[0]["date"] if bars else None,
            "last_date": bars[-1]["date"] if bars else None,
        })
    return {"period": period, "items": items, "mode": "simulated" if mode == "simulated" else "real",
            "normalization_note": "归一化：以所选区间首个交易日收盘价=100 折算各产品走势；使用原始收盘价（未做复权/汇率/时区调整），"
                                  "不同币种与交易时段的产品仅用于观察相对走势，不可直接当作同口径收益比较。"}


# ---------------- admin helpers ----------------

def get_products_admin(theme_id: str | None = None, tier: str | None = None) -> list[dict]:
    products, ind_map, theme_map, mode = get_maps()
    weights = indicator_service.get_weights_by_theme()
    themes = {t["theme_id"]: t for t in db.query("SELECT * FROM theme")}
    src_rows = db.query("SELECT * FROM product_source ORDER BY priority ASC")
    src_by_pid: dict[str, list] = {}
    for s in src_rows:
        src_by_pid.setdefault(s["product_id"], []).append(s)
    out = []
    for p in products:
        if theme_id and p["theme_id"] != theme_id:
            continue
        if tier and p.get("product_tier") != tier:
            continue
        row = ind_map.get((p["product_id"], "1W")) or {}
        out.append({
            **p,
            "benchmark_flag": bool(p.get("benchmark_flag")),
            "theme_name": (themes.get(p["theme_id"]) or {}).get("theme_name", ""),
            "sub_theme_name": (themes.get(p["sub_theme_id"]) or {}).get("theme_name", ""),
            "weight": round(weights.get(p["theme_id"], {}).get(p["product_id"], 0.0), 2)
            if p.get("product_tier") == "core_default" else None,
            "sources": src_by_pid.get(p["product_id"], []),
            "trend_label": row.get("trend_label"),
            "return_1w": row.get("return_rate"),
        })
    return out


def get_products_all_for_selector() -> list[dict]:
    rows = db.query(
        "SELECT p.product_id, p.product_name, p.ticker, p.exchange, p.market_type, p.asset_type, "
        "p.currency, p.quote_unit, p.theme_id, p.sub_theme_id, "
        "p.product_tier, p.product_role, t.theme_name, s.theme_name AS sub_theme_name "
        "FROM product p LEFT JOIN theme t ON t.theme_id=p.theme_id "
        "LEFT JOIN theme s ON s.theme_id=p.sub_theme_id WHERE p.active=1 "
        "ORDER BY p.theme_id, p.product_tier, p.product_id")
    return rows


def recompute_after_catalog_change() -> None:
    try:
        _ASOF_CACHE.clear()
    except Exception:  # noqa: BLE001
        pass
    try:
        sim_service.clear()
    except Exception:  # noqa: BLE001
        pass
    try:
        indicator_service.compute_and_store_all()
    except Exception:  # noqa: BLE001
        pass


def update_weights(theme_id: str, items: list[dict]) -> None:
    core = db.query(
        "SELECT product_id FROM product WHERE theme_id=? AND product_tier='core_default' AND active=1",
        (theme_id,))
    core_ids = {r["product_id"] for r in core}
    got = {i["product_id"]: float(i["weight"]) for i in items}
    if set(got.keys()) != core_ids:
        raise ValueError("权重清单必须与主题内默认核心产品完全一致")
    if any(w < 0 for w in got.values()):
        raise ValueError("权重不能为负数")
    total = sum(got.values())
    if abs(total - 100.0) > 0.05:
        raise ValueError(f"权重合计必须为 100，目前为 {total:.2f}")
    today = today_str()
    with db.connect() as conn:
        conn.execute("DELETE FROM product_weight WHERE theme_id=?", (theme_id,))
        conn.executemany(
            "INSERT INTO product_weight(theme_id, product_id, weight, weight_method, effective_date) "
            "VALUES(?,?,?,?,?)",
            [(theme_id, pid, round(w, 2), "manual", today) for pid, w in got.items()])
    recompute_after_catalog_change()


# ---------------- data status / trends / relations ----------------

def get_data_status() -> dict:
    products = db.query("SELECT * FROM product WHERE active=1")
    rows = db.query(
        "SELECT m.product_id, m.timestamp AS last_date, m.source_id, m.data_status "
        "FROM market_data m JOIN (SELECT product_id, MAX(timestamp) AS mx FROM market_data "
        "WHERE period='1d' GROUP BY product_id) t ON m.product_id=t.product_id AND m.timestamp=t.mx")
    latest = {r["product_id"]: r for r in rows}
    today = date.fromisoformat(today_str())
    with_data = 0
    missing, stale = [], []
    for p in products:
        r = latest.get(p["product_id"])
        if not r:
            missing.append(p["product_name"])
            continue
        try:
            d = date.fromisoformat(r["last_date"])
            if (today - d).days > 14:
                stale.append(p["product_name"])
                continue
        except Exception:  # noqa: BLE001
            pass
        with_data += 1
    sources = db.query("SELECT * FROM data_source ORDER BY priority, source_id")
    last_sync = db.query_one("SELECT * FROM sync_log WHERE source_id LIKE 'sync_all%' ORDER BY id DESC LIMIT 1")
    snap_logs = db.query(
        "SELECT * FROM sync_log WHERE source_id LIKE 'snapshot%' ORDER BY id DESC LIMIT 5")
    last_calc = db.get_setting("last_calc_time", "")
    latest_row = db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'")
    latest_inst = db.query_one("SELECT MAX(date) AS m FROM instrument_observation")
    latest_macro = db.query_one("SELECT MAX(report_date) AS m FROM macro_observation")
    latest_all = max([(latest_row or {}).get("m") or "", (latest_inst or {}).get("m") or ""])
    exchange_rows = db.query(
        "SELECT p.exchange AS exchange, MAX(m.timestamp) AS last_date FROM market_data m "
        "JOIN product p ON p.product_id=m.product_id WHERE m.period='1d' AND p.active=1 GROUP BY p.exchange")
    market_dates: dict[str, str] = {}
    for r in exchange_rows:
        reg = exchange_region_name(r["exchange"]) or "global"
        if r["last_date"] and r["last_date"] > market_dates.get(reg, ""):
            market_dates[reg] = r["last_date"]
    return {
        "mode": "simulated" if is_sim() else "real",
        "latest_data_date": latest_all,
        "latest_industry_date": (latest_row or {}).get("m") or "",
        "latest_asset_date": (latest_inst or {}).get("m") or "",
        "latest_macro_report_date": (latest_macro or {}).get("m") or "",
        "industry_market_dates": market_dates,
        "simulated_mode": is_sim(),
        "last_calc_time": last_calc,
        "products_total": len(products),
        "products_with_data": with_data,
        "products_missing": missing[:30],
        "products_missing_count": len(missing),
        "products_stale": stale[:30],
        "products_stale_count": len(stale),
        "sources": sources,
        "circuit": provider_base.circuit_snapshot(),
        "sync": sync_service.get_state(),
        "last_sync_log": last_sync,
        "snapshot_logs": snap_logs,
    }


def get_trends(period: str = "1W") -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    products, ind_map, theme_map, mode = get_maps()
    rules = indicator_service.load_rules()
    abn = float(rules.get("abnormal_abs_z", 2.5))
    rev_min = float(rules.get("reversal_min_abs_value", 1.0))
    themes = db.query("SELECT * FROM theme WHERE theme_level=1 AND enabled=1 ORDER BY display_order")
    tname = {t["theme_id"]: t["theme_name"] for t in themes}
    pname = {p["product_id"]: p["product_name"] for p in products}
    theme_items = []
    weights = indicator_service.get_weights_by_theme()
    for t in themes:
        tid = t["theme_id"]
        core = filter_market([p for p in products if p["theme_id"] == tid
                              and p.get("product_tier", "core_default") == "core_default"], "cn")
        a = indicator_service.aggregate_products(core, weights.get(tid, {}), ind_map, rules).get(period, {})
        theme_items.append({
            "theme_id": tid, "theme_name": t["theme_name"],
            "status": a.get("status") or "数据不足",
            "status_reason": a.get("status_reason") or "",
            "trend_score": a.get("trend_score"),
            "value": (a.get("metrics") or {}).get("return_rate"),
            "coverage": (a.get("coverage") or {}).get("return_rate", 0.0),
        })
    anomalies = []
    divergences = []
    for p in products:
        pid = p["product_id"]
        row = ind_map.get((pid, period)) or {}
        z = row.get("z_score")
        if z is not None and abs(z) >= abn:
            anomalies.append({
                "product_id": pid, "product_name": p["product_name"], "theme_id": p["theme_id"],
                "theme_name": tname.get(p["theme_id"], ""), "z_score": z,
                "trend_label": row.get("trend_label"),
                "reason": "|Z|=%.2f ≥ %.1f" % (abs(z), abn),
            })
        r1 = (ind_map.get((pid, "1M")) or {}).get("return_rate")
        r3 = (ind_map.get((pid, "3M")) or {}).get("return_rate")
        if r1 is not None and r3 is not None and r1 * r3 < 0 and abs(r1) >= rev_min and abs(r3) >= rev_min:
            divergences.append({
                "type": "短期与长期趋势背离", "product_id": pid,
                "product_name": p["product_name"], "theme_name": tname.get(p["theme_id"], ""),
                "detail": f"1M {r1:+.2f}% 与 3M {r3:+.2f}% 方向相反",
            })
    for t in themes:
        tid = t["theme_id"]
        tprods = [p for p in products
                  if p["theme_id"] == tid and p.get("product_tier") == "core_default"]
        vals = []
        for p in tprods:
            v = (ind_map.get((p["product_id"], period)) or {}).get("return_rate")
            if v is not None:
                vals.append((p["product_name"], v))
        if len(vals) >= 2:
            mx = max(vals, key=lambda x: x[1])
            mn = min(vals, key=lambda x: x[1])
            if mx[1] - mn[1] >= 5.0:
                divergences.append({
                    "type": "主题内表现分化", "theme_id": tid, "theme_name": t["theme_name"],
                    "detail": f"{mx[0]} {mx[1]:+.2f}% vs {mn[0]} {mn[1]:+.2f}%（极差 {mx[1]-mn[1]:.2f} 个百分点）",
                })
    return {
        "period": period, "mode": "simulated" if mode == "simulated" else "real",
        "themes": theme_items, "anomalies": anomalies, "divergences": divergences,
    }


def get_relations() -> list[dict]:
    return db.query("SELECT * FROM relation ORDER BY relation_id")


def get_meta() -> dict:
    return {
        "periods": [{"key": p, "label": p, "lookback": n} for p, n in config.PERIODS],
        "metrics": config.METRICS,
        "markets": config.MARKETS,
        "levels": [{"key": "theme", "label": "一级主题"}, {"key": "sub", "label": "二级分类"},
                   {"key": "product", "label": "核心产品"}],
        "sign_modes": [{"key": "center_out", "label": "圆心向外"},
                       {"key": "bidirectional", "label": "双向极坐标"}],
        "scale_modes": [{"key": "fixed", "label": "固定刻度"}, {"key": "auto", "label": "自适应刻度"}],
        "color_schemes": [{"key": "red_up", "label": "红涨绿跌"}, {"key": "green_up", "label": "绿涨红跌"}],
        "roles": {"benchmark": "基准观察", "core": "核心产品", "proxy": "代理观察", "macro": "宏观指标"},
        "tiers": {"core_default": "默认核心产品", "extended": "扩展观察产品"},
        "status_rules": indicator_service.load_rules(),
    }
