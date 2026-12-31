# -*- coding: utf-8 -*-
"""V2 服务：全球资产雷达（标准化评分/方向语义/缺失与样本不足）与宏观与风险（低频统计期/发布状态诚实表达）。"""
from __future__ import annotations

import math
import statistics

from .. import config, db, indicators
from ..providers import eastmoney
from ..utils import to_float
from . import market_service

_CACHE: dict = {}
RADAR_EXCLUDED = {"risk_vixy"}
SPECIAL_INSTRUMENTS = {"risk_vixy": "市场风险代理（VIX 短期期货 ETF），仅用于宏观与风险页与关联网络，不进入资产雷达默认展示"}
CLASS_LABELS = {"price": "价格", "yield": "收益率", "volatility": "波动率代理"}
POLARITY_LABELS = {"positive": "正向（数值上行偏强）", "negative": "反向（数值上行偏弱/风险升温）",
                   "context_dependent": "上下文相关（按方向规则处理）"}
RULE_LABELS = {"price_up_positive": "价格上行=走强（原始涨跌幅%）",
               "yield_up_negative": "收益率上行=偏紧/偏弱（原始变化 bp，评分反向）",
               "vol_up_negative": "波动率上行=偏弱/风险升温（原始涨跌幅%，评分反向）"}
FREQ_LABELS = {"daily": "日度", "weekly": "周度", "monthly": "月度", "quarterly": "季度"}
TYPE_LABELS = {"price": "价格序列", "macro_yoy": "同比（%）", "diffusion": "扩散指数（50=荣枯线）",
               "spread": "利差（bp）", "macro_spread": "差值（百分点）"}


def clear_caches() -> None:
    _CACHE.clear()


def _now_stamp() -> str:
    row = db.query_one("SELECT MAX(date) AS m FROM instrument_observation") or {}
    row2 = db.query_one("SELECT MAX(report_date) AS m FROM macro_observation") or {}
    return f"{row.get('m') or ''}|{row2.get('m') or ''}"


def _score_from_z(z: float | None, invert: bool = False) -> float | None:
    if z is None:
        return None
    s = math.tanh(z / 2.0) * 100.0
    if invert:
        s = -s
    return round(s, 1)


def _z_of(hist: list[float], cur: float) -> float | None:
    if len(hist) < 20:
        return None
    try:
        mu = statistics.fmean(hist)
        sd = statistics.pstdev(hist)
    except Exception:  # noqa: BLE001
        return None
    if not sd or sd < 1e-9:
        return None
    return (cur - mu) / sd


def _status_of_score(score: float | None) -> str:
    if score is None:
        return "数据不足"
    if score >= 50:
        return "显著走强"
    if score >= 20:
        return "偏强"
    if score > -20:
        return "震荡"
    if score > -50:
        return "偏弱"
    return "显著走弱"


def _asset_status(score: float | None, indicator_type: str | None) -> str:
    """原始指标类型语义化标签：收益率/波动率不直接说“走强/走弱”，避免把利率上行误解为利好。"""
    if score is None:
        return "数据不足"
    if indicator_type == "yield":
        if score >= 50:
            return "利率显著下行（偏松）"
        if score >= 20:
            return "利率偏下行"
        if score > -20:
            return "利率窄幅波动"
        if score > -50:
            return "利率偏上行"
        return "利率显著上行（偏紧）"
    if indicator_type == "volatility":
        if score >= 50:
            return "风险显著缓和"
        if score >= 20:
            return "风险缓和"
        if score > -20:
            return "中性"
        if score > -50:
            return "风险升温"
        return "风险显著升温"
    return _status_of_score(score)


def _direction_meta(inst: dict, raw_change, score) -> str:
    if raw_change is None:
        return ""
    it = inst.get("indicator_type")
    if it == "yield":
        arrow = "上行" if raw_change > 0.5 else ("下行" if raw_change < -0.5 else "持平")
        sem = ("利率环境偏紧（评分偏弱）" if raw_change > 0.5 else
               ("利率环境偏松（评分偏强）" if raw_change < -0.5 else "基本持平"))
        return f"{arrow} → {sem}"
    if it == "volatility":
        arrow = "上行" if raw_change > 0.5 else ("下行" if raw_change < -0.5 else "持平")
        return f"{arrow} → " + ("风险厌恶升温（评分偏弱）" if raw_change > 0.5 else
                               ("风险厌恶缓和（评分偏强）" if raw_change < -0.5 else "变化有限"))
    arrow = "上涨" if raw_change > 0.05 else ("下跌" if raw_change < -0.05 else "持平")
    return f"{arrow} → " + ("走强" if raw_change > 0.05 else ("走弱" if raw_change < -0.05 else "中性"))


def all_instruments() -> list[dict]:
    return db.query("SELECT * FROM asset_instrument WHERE active=1 ORDER BY display_order, instrument_id")


def radar_instruments() -> list[dict]:
    return [i for i in all_instruments() if i["instrument_id"] not in RADAR_EXCLUDED]


def _obs_bars(as_of: str | None = None) -> dict[str, list[dict]]:
    sql = ("SELECT instrument_id, date, open, high, low, close, volume, open_interest, source_id, data_status "
           "FROM instrument_observation ")
    params: tuple = ()
    if as_of:
        sql += "WHERE date<=? "
        params = (as_of,)
    sql += "ORDER BY instrument_id, date ASC"
    out: dict[str, list[dict]] = {}
    for r in db.query(sql, params):
        out.setdefault(r["instrument_id"], []).append(r)
    return out


def _compute_one(inst: dict, bars: list[dict]) -> dict:
    """基于截至最新/回放日的观测序列，计算各观察周期原始变化与标准化评分。"""
    itype = inst.get("indicator_type") or "price"
    closes = [float(b["close"]) for b in bars if b.get("close") is not None]
    dates = [b["date"] for b in bars if b.get("close") is not None]
    n = len(closes)
    periods: dict = {}
    if n == 0:
        return {"periods": {}, "bars_count": 0, "last_date": None, "latest_close": None}
    if itype in ("price", "volatility"):
        ind = indicators.compute_indicators([b for b in bars if b.get("close") is not None])
        invert = itype == "volatility" or inst.get("direction_rule") == "vol_up_negative"
        for pk, look in config.PERIODS:
            raw = ind["returns"].get(pk)
            z = ind["z_scores"].get(pk)
            score = _score_from_z(z, invert=invert)
            periods[pk] = {
                "raw_change": raw, "raw_unit": "%",
                "raw_text": (f"{raw:+.2f}%" if raw is not None else None),
                "score": score, "z_score": z,
                "sample_bars": n, "lookback": look,
                "has_raw": raw is not None, "has_data": score is not None,
                "status": _asset_status(score, itype) if score is not None else
                          ("样本不足（历史波动样本 < 20）" if raw is not None else "数据不足"),
                "direction_text": _direction_meta(inst, raw, score),
            }
    elif itype == "yield":
        invert = True
        for pk, look in config.PERIODS:
            raw = score = z = None
            if n > look:
                raw = round((closes[-1] - closes[-1 - look]) * 100.0, 2)
                start = max(look, n - 250)
                hist = [(closes[i] - closes[i - look]) * 100.0 for i in range(start, n)]
                z = _z_of(hist, raw)
                score = _score_from_z(z, invert=invert)
            periods[pk] = {
                "raw_change": raw, "raw_unit": "bp",
                "raw_text": (f"{raw:+.1f}bp" if raw is not None else None),
                "score": score, "z_score": z,
                "sample_bars": n, "lookback": look,
                "has_raw": raw is not None, "has_data": score is not None,
                "status": _asset_status(score, itype) if score is not None else
                          ("样本不足（历史波动样本 < 20）" if raw is not None else "数据不足"),
                "direction_text": _direction_meta(inst, raw, score),
            }
    else:
        for pk, look in config.PERIODS:
            periods[pk] = {"raw_change": None, "raw_unit": "", "raw_text": None, "score": None,
                           "z_score": None, "sample_bars": n, "lookback": look,
                           "has_raw": False, "has_data": False, "status": "数据不足",
                           "direction_text": ""}
    return {"periods": periods, "bars_count": n, "last_date": dates[-1] if dates else None,
            "first_date": dates[0] if dates else None, "latest_close": closes[-1]}


def instrument_snapshot(as_of: str | None = None) -> dict:
    """返回 {inst_id: {inst字段..., periods: {...}, bars_count, last_date, latest_close}}。"""
    stamp = _now_stamp()
    if as_of:
        row = db.query_one("SELECT MAX(date) AS m FROM instrument_observation WHERE date<=?", (as_of,)) or {}
        if row.get("m"):
            stamp = f"asof:{row['m']}|{stamp}"
    key = ("snap", as_of or "", stamp)
    if key in _CACHE:
        return _CACHE[key]
    insts = all_instruments()
    bars_map = _obs_bars(as_of)
    out = {}
    for inst in insts:
        iid = inst["instrument_id"]
        bars = bars_map.get(iid, [])
        calc = _compute_one(inst, bars)
        out[iid] = {**inst, **calc}
    if len(_CACHE) > 40:
        _CACHE.clear()
    _CACHE[key] = out
    return out


def asset_classes() -> list[dict]:
    return db.query("SELECT * FROM asset_class WHERE enabled=1 ORDER BY level ASC, display_order ASC, asset_class_id ASC")


def asset_regions() -> list[str]:
    rows = db.query("SELECT DISTINCT region FROM asset_instrument WHERE active=1")
    order = ["美国", "中国", "欧洲", "日本", "香港", "印度", "韩国", "台湾", "新兴市场", "全球"]
    present = {r["region"] for r in rows if r.get("region")}
    return [x for x in order if x in present] + sorted(present - set(order))


def get_asset_tree() -> dict:
    classes = asset_classes()
    insts = radar_instruments()
    l1 = [c for c in classes if c["level"] == 1]
    l2 = [c for c in classes if c["level"] == 2]
    out = []
    for c in l1:
        cid = c["asset_class_id"]
        sub_rows = [s for s in l2 if s["parent_id"] == cid]
        subs = []
        for s in sub_rows:
            cnt = sum(1 for i in insts if i["sub_class_id"] == s["asset_class_id"])
            subs.append({"id": s["asset_class_id"], "name": s["name"], "instrument_count": cnt,
                         "has_instruments": cnt > 0})
        cnt_all = sum(1 for i in insts if i["asset_class_id"] == cid)
        out.append({"id": cid, "name": c["name"], "description": c.get("description") or "",
                    "instrument_count": cnt_all, "subs": subs})
    currencies = sorted({i.get("currency") for i in insts if i.get("currency")})
    markets = sorted({i.get("market") for i in insts if i.get("market")})
    return {"classes": out, "regions": asset_regions(), "periods": config.PERIOD_KEYS,
            "currencies": currencies, "markets": markets,
            "regions_note": "地区划分按标的资产/市场归属近似归类（外汇按报价货币/经济体归类）。"}


METRIC_META_SCORE = {
    "key": "score", "label": "标准化评分", "unit": "分", "fixed_scale": 100,
    "description": "统一评分区间 -100~+100：由观察周期原始变化相对自身近 250 期同口径波动的 Z 分数映射"
                   "（tanh(Z/2)×100）；收益率与波动率代理按方向规则反向。不同资产类别的原始单位不可直接相加/平均，"
                   "标准化评分仅用于跨资产比较与排序，不代表预期收益，也不构成投资建议。",
}


def _agg_scores(inst_list: list[dict], period: str) -> tuple[float | None, float, int, int]:
    scores = []
    for i in inst_list:
        p = (i.get("periods") or {}).get(period) or {}
        if p.get("score") is not None:
            scores.append(float(p["score"]))
    total = len(inst_list)
    if not scores or total == 0:
        return None, 0.0, 0, total
    return round(sum(scores) / len(scores), 1), round(len(scores) / total, 4), len(scores), total


def _dates_span(inst_list: list[dict]) -> list[str]:
    ds = [i.get("last_date") for i in inst_list if i.get("last_date")]
    return [min(ds), max(ds)] if ds else []


def get_asset_radar(period: str = "1W", level: str = "class", class_id: str | None = None,
                    sub_id: str | None = None, region: str | None = None,
                    as_of: str | None = None, currency: str | None = None,
                    market: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        raise ValueError(f"不支持的观察周期: {period}")
    if level not in ("class", "sub", "instrument"):
        raise ValueError(f"不支持的层级: {level}")
    snap = instrument_snapshot(as_of)
    classes = asset_classes()
    l1 = [c for c in classes if c["level"] == 1]
    l2 = [c for c in classes if c["level"] == 2]
    cname = {c["asset_class_id"]: c["name"] for c in classes}

    def region_ok(inst: dict) -> bool:
        if region and region not in ("全部", "all") and inst.get("region") != region:
            return False
        if currency and currency not in ("全部", "all") and inst.get("currency") != currency:
            return False
        if market and market not in ("全部", "all") and inst.get("market") != market:
            return False
        return True

    items: list[dict] = []
    if level == "class":
        for c in l1:
            cid = c["asset_class_id"]
            members = [snap[i["instrument_id"]] for i in radar_instruments()
                       if i["asset_class_id"] == cid and region_ok(i)]
            score, cov, valid, total = _agg_scores(members, period)
            items.append({
                "id": cid, "name": c["name"], "value": score, "has_data": score is not None,
                "status": _status_of_score(score), "trend_label": _status_of_score(score),
                "coverage": cov, "product_count": total, "valid_count": valid,
                "data_dates": _dates_span(members),
                "note": c.get("description") or "",
                "raw_summary": _class_raw_summary(members, period),
                "empty_reason": ("" if members else "该资产类别暂无可用公开数据源（数据源待接入）")
                                or ("" if valid > 0 else "所选地区/周期下缺少可用数据"),
            })
    elif level == "sub":
        if not class_id:
            raise ValueError("level=sub 需要提供 class 参数")
        for s in [x for x in l2 if x["parent_id"] == class_id]:
            sid = s["asset_class_id"]
            members = [snap[i["instrument_id"]] for i in radar_instruments()
                       if i["sub_class_id"] == sid and region_ok(i)]
            score, cov, valid, total = _agg_scores(members, period)
            items.append({
                "id": sid, "name": s["name"], "value": score, "has_data": score is not None,
                "status": _status_of_score(score), "trend_label": _status_of_score(score),
                "coverage": cov, "product_count": total, "valid_count": valid,
                "data_dates": _dates_span(members), "parent_id": class_id,
                "note": "" if members else "暂无可用标的",
                "raw_summary": _class_raw_summary(members, period),
                "empty_reason": "" if valid > 0 else ("暂无可用公开数据源" if not members else "缺少可用数据"),
            })
    else:
        for inst_row in radar_instruments():
            if class_id and class_id != "all" and inst_row["asset_class_id"] != class_id:
                continue
            if sub_id and sub_id != "all" and inst_row["sub_class_id"] != sub_id:
                continue
            if not region_ok(inst_row):
                continue
            inst = snap[inst_row["instrument_id"]]
            p = (inst.get("periods") or {}).get(period) or {}
            items.append({
                "id": inst["instrument_id"], "name": inst["name"], "value": p.get("score"),
                "has_data": p.get("has_data", False), "status": p.get("status") or "数据不足",
                "trend_label": p.get("status") or "数据不足",
                "coverage": 1.0 if p.get("has_data") else 0.0,
                "product_count": 1, "valid_count": 1 if p.get("has_data") else 0,
                "ticker": inst.get("symbol"), "currency": inst.get("currency"),
                "unit": inst.get("unit"), "region": inst.get("region"),
                "market": inst.get("market"), "indicator_type": inst.get("indicator_type"),
                "indicator_type_label": CLASS_LABELS.get(inst.get("indicator_type"), ""),
                "raw_change": p.get("raw_change"), "raw_unit": p.get("raw_unit"),
                "raw_text": p.get("raw_text"), "has_raw": p.get("has_raw", False),
                "direction_text": p.get("direction_text") or "",
                "data_dates": [inst["last_date"]] if inst.get("last_date") else [],
                "last_date": inst.get("last_date"), "bars_count": inst.get("bars_count", 0),
                "notes": inst.get("notes") or "",
                "interpretation_rule": inst.get("interpretation_rule") or "",
                "economic_polarity": inst.get("economic_polarity"),
                "source_id": inst.get("source_id"),
                "class_name": cname.get(inst.get("asset_class_id"), ""),
                "sub_name": cname.get(inst.get("sub_class_id"), ""),
            })
        items.sort(key=lambda x: (x["value"] is None, -(x["value"] or 0)))

    as_of_eff = as_of or ""
    return {
        "level": level, "period": period, "class_id": class_id, "sub_id": sub_id,
        "region": region or "全部", "items": items, "as_of": as_of_eff or None,
        "metric_meta": METRIC_META_SCORE,
        "note": "标准化评分用于跨资产比较；原始单位（%、bp、点）见各标的明细。缺失或样本不足的标的评分留空，不按 0 处理。",
    }


def _class_raw_summary(members: list[dict], period: str) -> list[dict]:
    """按指标类型分组给出原始表现摘要，避免混合单位直接平均。"""
    groups: dict[str, list[tuple[str, float]]] = {}
    for m in members:
        p = (m.get("periods") or {}).get(period) or {}
        if p.get("raw_change") is None:
            continue
        groups.setdefault(m.get("indicator_type") or "price", []).append((m["name"], float(p["raw_change"])))
    out = []
    for itype, vals in groups.items():
        avg = sum(v for _, v in vals) / len(vals)
        up = sum(1 for _, v in vals if v > 0)
        if itype == "yield":
            text = f"平均变动 {avg:+.1f}bp（{up}/{len(vals)} 上行）"
        else:
            text = f"平均涨跌 {avg:+.2f}%（{up}/{len(vals)} 上涨）"
        out.append({"indicator_type": itype, "label": CLASS_LABELS.get(itype, itype),
                    "avg_raw": round(avg, 2), "count": len(vals), "text": text})
    return out


def _resolve_name(etype: str, eid: str) -> str:
    if etype == "theme":
        r = db.query_one("SELECT theme_name AS n FROM theme WHERE theme_id=?", (eid,))
    elif etype == "instrument":
        r = db.query_one("SELECT name AS n FROM asset_instrument WHERE instrument_id=?", (eid,))
    elif etype == "macro":
        r = db.query_one("SELECT name AS n FROM macro_indicator WHERE indicator_id=?", (eid,))
    else:
        r = None
    return (r or {}).get("n") or eid


def entity_relations_for(etype: str, eid: str, period: str | None = None) -> list[dict]:
    rows = db.query(
        "SELECT * FROM entity_relation WHERE (source_type=? AND source_id=?) "
        "OR (target_type=? AND target_id=?) ORDER BY relation_group, relation_id",
        (etype, eid, etype, eid))
    out = []
    for r in rows:
        is_src = r["source_type"] == etype and r["source_id"] == eid
        other_type = r["target_type"] if is_src else r["source_type"]
        other_id = r["target_id"] if is_src else r["source_id"]
        out.append({
            "relation_id": r["relation_id"], "other_type": other_type, "other_id": other_id,
            "other_name": _resolve_name(other_type, other_id),
            "relation_type": r["relation_type"], "relation_group": r["relation_group"],
            "strength": r["strength"], "direction": "→" if is_src else "←",
            "label": r.get("label") or "", "note": r.get("note") or "",
            "evidence_window": r.get("evidence_window") or "", "updated_at": r.get("updated_at") or "",
            "role": "source" if is_src else "target",
        })
    return out


REL_TYPE_LABELS = {
    "supply_chain": "产业链上下游", "input_cost": "成本传导", "demand_drive": "需求驱动",
    "macro_sensitivity": "利率/宏观敏感度", "common_driver": "共同驱动", "statistical": "统计相关",
    "fund_mapping": "资金映射", "compete_substitute": "竞争/替代",
    "fx_impact": "汇率影响", "risk_transmission": "风险传导/信用关联",
}


def get_instrument_detail(instrument_id: str, period: str = "1W", as_of: str | None = None) -> dict | None:
    row = db.query_one("SELECT * FROM asset_instrument WHERE instrument_id=?", (instrument_id,))
    if not row:
        return None
    if period not in config.PERIOD_KEYS:
        period = "1W"
    snap = instrument_snapshot(as_of)
    inst = snap.get(instrument_id)
    if not inst:
        return None
    classes = {c["asset_class_id"]: c["name"] for c in asset_classes()}
    if as_of:
        bars = db.query(
            "SELECT date, open, high, low, close, volume, source_id, data_status FROM instrument_observation "
            "WHERE instrument_id=? AND date<=? ORDER BY date ASC", (instrument_id, as_of))
    else:
        bars = db.query(
            "SELECT date, open, high, low, close, volume, source_id, data_status FROM instrument_observation "
            "WHERE instrument_id=? ORDER BY date ASC", (instrument_id,))
    closes = [{"date": b["date"], "close": b["close"]} for b in bars if b.get("close") is not None]
    p = (inst.get("periods") or {}).get(period) or {}
    periods_list = []
    for pk in config.PERIOD_KEYS:
        pp = (inst.get("periods") or {}).get(pk) or {}
        periods_list.append({
            "period": pk, "raw_change": pp.get("raw_change"), "raw_text": pp.get("raw_text"),
            "raw_unit": pp.get("raw_unit"), "score": pp.get("score"),
            "z_score": pp.get("z_score"), "status": pp.get("status"),
            "direction_text": pp.get("direction_text"),
        })
    values = [b["close"] for b in bars if b.get("close") is not None]
    percentile = None
    if values and len(values) >= 20:
        cur = values[-1]
        percentile = round(100.0 * sum(1 for v in values if v <= cur) / len(values), 1)
    latest = bars[-1] if bars else None
    return {
        "instrument_id": instrument_id, "symbol": row.get("symbol"), "name": row["name"],
        "asset_class_id": row["asset_class_id"], "class_name": classes.get(row["asset_class_id"], ""),
        "sub_class_id": row.get("sub_class_id"), "sub_name": classes.get(row.get("sub_class_id"), ""),
        "indicator_type": row.get("indicator_type"),
        "indicator_type_label": CLASS_LABELS.get(row.get("indicator_type"), ""),
        "currency": row.get("currency"), "unit": row.get("unit"), "region": row.get("region"),
        "market": row.get("market"), "frequency": row.get("frequency"),
        "economic_polarity": row.get("economic_polarity"),
        "polarity_label": POLARITY_LABELS.get(row.get("economic_polarity"), ""),
        "direction_rule": row.get("direction_rule"),
        "direction_rule_label": RULE_LABELS.get(row.get("direction_rule"), ""),
        "interpretation_rule": row.get("interpretation_rule") or "",
        "notes": row.get("notes") or "",
        "source_id": row.get("source_id"), "source_symbol": row.get("source_symbol"),
        "data_status": ("missing" if not bars else (latest or {}).get("data_status", "delayed")),
        "latest": ({"date": latest["date"], "close": latest["close"],
                    "source_id": latest.get("source_id"), "data_status": latest.get("data_status")}
                   if latest else None),
        "bars_count": len(bars), "first_date": bars[0]["date"] if bars else None,
        "percentile": percentile, "period": period,
        "period_data": p, "periods": periods_list,
        "close_series": closes[-320:],
        "relations": entity_relations_for("instrument", instrument_id),
        "relation_type_labels": REL_TYPE_LABELS,
        "is_special": instrument_id in SPECIAL_INSTRUMENTS,
        "special_note": SPECIAL_INSTRUMENTS.get(instrument_id, ""),
    }


def get_assets_admin() -> dict:
    insts = all_instruments()
    classes = {c["asset_class_id"]: c for c in asset_classes()}
    latest_rows = db.query(
        "SELECT o.instrument_id, o.date AS last_date, o.close, o.source_id, o.data_status, c.n "
        "FROM instrument_observation o JOIN (SELECT instrument_id, MAX(date) AS mx "
        "FROM instrument_observation GROUP BY instrument_id) t ON o.instrument_id=t.instrument_id "
        "AND o.date=t.mx JOIN (SELECT instrument_id AS iid, COUNT(*) AS n FROM instrument_observation "
        "GROUP BY instrument_id) c ON c.iid=o.instrument_id")
    latest = {r["instrument_id"]: r for r in latest_rows}
    out = []
    for i in insts:
        iid = i["instrument_id"]
        lr = latest.get(iid) or {}
        out.append({
            "instrument_id": iid, "symbol": i.get("symbol"), "name": i["name"],
            "asset_class_id": i["asset_class_id"],
            "class_name": (classes.get(i["asset_class_id"]) or {}).get("name", ""),
            "sub_class_id": i.get("sub_class_id"),
            "sub_name": (classes.get(i.get("sub_class_id")) or {}).get("name", ""),
            "indicator_type": i.get("indicator_type"),
            "indicator_type_label": CLASS_LABELS.get(i.get("indicator_type"), ""),
            "currency": i.get("currency"), "unit": i.get("unit"), "region": i.get("region"),
            "market": i.get("market"), "frequency": i.get("frequency"),
            "economic_polarity": i.get("economic_polarity"),
            "direction_rule": i.get("direction_rule"),
            "interpretation_rule": i.get("interpretation_rule") or "",
            "source_id": i.get("source_id"), "source_symbol": i.get("source_symbol"),
            "last_date": lr.get("last_date"), "last_close": lr.get("close"),
            "last_source": lr.get("source_id"), "data_status": lr.get("data_status") or "missing",
            "bars_count": lr.get("n") or 0,
            "is_special": iid in SPECIAL_INSTRUMENTS,
            "notes": i.get("notes") or "",
        })
    return {"instruments": out, "total": len(out),
            "with_data": sum(1 for x in out if x["bars_count"] > 0),
            "special_note": SPECIAL_INSTRUMENTS}


# ---------------- 宏观与风险 ----------------

FREQ_TEXT = FREQ_LABELS
TYPE_TEXT = TYPE_LABELS


def _macro_obs(indicator_id: str, as_of: str | None = None) -> list[dict]:
    if as_of:
        return db.query(
            "SELECT * FROM macro_observation WHERE indicator_id=? AND report_date<=? ORDER BY report_date ASC",
            (indicator_id, as_of))
    return db.query(
        "SELECT * FROM macro_observation WHERE indicator_id=? ORDER BY report_date ASC", (indicator_id,))


def _macro_view(ind: dict, obs: list[dict]) -> dict:
    latest = obs[-1] if obs else None
    prev = obs[-2] if len(obs) > 1 else None
    vals = [float(o["value"]) for o in obs if o.get("value") is not None]
    percentile = None
    if latest and vals:
        percentile = round(100.0 * sum(1 for v in vals if v <= float(latest["value"])) / len(vals), 1)
    change = None
    if latest and prev and latest.get("value") is not None and prev.get("value") is not None:
        change = round(float(latest["value"]) - float(prev["value"]), 2)
    unit = ind.get("unit") or ""
    itype = ind.get("indicator_type") or "macro_yoy"

    def fmt(v):
        if v is None:
            return None
        if unit == "%":
            return f"{v:.2f}%"
        if unit == "bp":
            return f"{v:.1f}bp"
        if unit == "pct":
            return f"{v:.2f} 百分点"
        return f"{v:.2f}".rstrip("0").rstrip(".") if abs(v - round(v)) > 1e-9 else f"{round(v)}"

    trend_text = ""
    if latest and latest.get("value") is not None:
        v = float(latest["value"])
        if itype == "diffusion":
            trend_text = f"{'扩张区间（≥50）' if v >= 50 else '收缩区间（<50）'}"
        elif itype == "spread" and ind["indicator_id"] == "us_10y2y":
            trend_text = ("曲线倒挂（10Y<2Y）" if v < 0 else "曲线正常（10Y≥2Y）")
        elif change is not None:
            eps = 0.05 if unit != "bp" else 0.5
            trend_text = "较上期上升" if change > eps else ("较上期回落" if change < -eps else "较上期持平")
        else:
            trend_text = "首期数据（无上期可比）"
    return {
        "indicator_id": ind["indicator_id"], "name": ind["name"],
        "macro_domain_id": ind["macro_domain_id"], "region": ind.get("region") or "",
        "frequency": ind.get("frequency") or "monthly",
        "frequency_label": FREQ_TEXT.get(ind.get("frequency"), ind.get("frequency") or ""),
        "unit": unit, "indicator_type": itype,
        "indicator_type_label": TYPE_TEXT.get(itype, itype),
        "economic_polarity": ind.get("economic_polarity"),
        "polarity_label": POLARITY_LABELS.get(ind.get("economic_polarity"), ""),
        "interpretation_rule": ind.get("interpretation_rule") or "",
        "notes": ind.get("notes") or "",
        "source_id": ind.get("source_id"), "source_symbol": ind.get("source_symbol"),
        "has_data": bool(latest and latest.get("value") is not None),
        "value": float(latest["value"]) if latest and latest.get("value") is not None else None,
        "value_text": fmt(float(latest["value"])) if latest and latest.get("value") is not None else None,
        "prev_value": float(prev["value"]) if prev and prev.get("value") is not None else None,
        "prev_value_text": fmt(float(prev["value"])) if prev and prev.get("value") is not None else None,
        "change": change,
        "trend_text": trend_text,
        "percentile": percentile,
        "report_date": latest.get("report_date") if latest else None,
        "reference_period": latest.get("reference_period") if latest else None,
        "published_at": (latest.get("published_at") or None) if latest else None,
        "publish_date_note": ("数据源未提供发布日期（仅统计期）" if latest and not latest.get("published_at")
                              else ("未发布" if not latest else "")),
        "revision_status": latest.get("revision_status") if latest else "暂无数据",
        "data_status": latest.get("data_status") if latest else "missing",
        "observations_count": len(obs),
        "history": [{"date": o["report_date"], "value": float(o["value"]),
                     "reference_period": o.get("reference_period") or ""}
                    for o in obs if o.get("value") is not None][-40:],
        "sparkline": [{"date": o["report_date"], "value": float(o["value"])}
                      for o in obs if o.get("value") is not None][-24:],
    }


def get_macro_admin() -> dict:
    domains = db.query("SELECT * FROM macro_domain WHERE enabled=1 ORDER BY display_order")
    dom_name = {d["macro_domain_id"]: d["name"] for d in domains}
    inds = db.query("SELECT * FROM macro_indicator WHERE active=1 ORDER BY macro_domain_id, display_order, indicator_id")
    out = []
    for ind in inds:
        obs = _macro_obs(ind["indicator_id"])
        v = _macro_view(ind, obs)
        out.append({**v, "domain_name": dom_name.get(ind["macro_domain_id"], ""),
                    "first_report_date": obs[0]["report_date"] if obs else None,
                    "last_report_date": obs[-1]["report_date"] if obs else None})
    return {"indicators": out, "total": len(out),
            "with_data": sum(1 for x in out if x["observations_count"] > 0), "domains": domains}


def _curve_from_snapshot(snap: dict) -> dict:
    def build(prefix: str, tenors: list[tuple[str, str]]):
        pts = []
        date = None
        for label, iid in tenors:
            inst = snap.get(iid) or {}
            if inst.get("latest_close") is not None:
                pts.append({"tenor": label, "value": round(float(inst["latest_close"]), 3),
                            "date": inst.get("last_date")})
                date = max(date or "", inst.get("last_date") or "")
        return {"points": pts, "date": date or None}

    tenors = [("2Y", "y_us_2"), ("5Y", "y_us_5"), ("10Y", "y_us_10"), ("30Y", "y_us_30")]
    tenors_cn = [("2Y", "y_cn_2"), ("5Y", "y_cn_5"), ("10Y", "y_cn_10"), ("30Y", "y_cn_30")]
    us = build("us", tenors)
    cn = build("cn", tenors_cn)
    spread = None
    if snap.get("y_us_10", {}).get("latest_close") is not None and snap.get("y_us_2", {}).get("latest_close") is not None:
        spread = round((float(snap["y_us_10"]["latest_close"]) - float(snap["y_us_2"]["latest_close"])) * 100.0, 1)
    return {"us": us, "cn": cn, "us_10y2y_bp": spread,
            "note": "收益率曲线来自东财数据中心国债收益率（截至各期限最新交易日）；利率上行不等同于风险偏好变化。"}


def _vixy_percentile(snap: dict) -> tuple[float | None, str]:
    iid = "risk_vixy"
    bars = db.query("SELECT close FROM instrument_observation WHERE instrument_id=? ORDER BY date ASC", (iid,))
    vals = [float(b["close"]) for b in bars if b.get("close") is not None]
    if len(vals) < 20:
        return None, "数据不足"
    cur = vals[-1]
    pct = round(100.0 * sum(1 for v in vals if v <= cur) / len(vals), 1)
    level = "偏低" if pct < 35 else ("偏高" if pct >= 75 else "中性")
    return pct, level


def get_macro_overview(region: str | None = None, period: str = "1W", as_of: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    domains = db.query("SELECT * FROM macro_domain WHERE enabled=1 ORDER BY display_order")
    inds = db.query("SELECT * FROM macro_indicator WHERE active=1 ORDER BY macro_domain_id, display_order, indicator_id")
    region_eff = region if region and region not in ("全部", "all") else None
    regions = sorted({i.get("region") for i in inds if i.get("region")}) or ["中国", "美国"]
    out_domains = []
    events = []
    for d in domains:
        did = d["macro_domain_id"]
        d_inds = [i for i in inds if i["macro_domain_id"] == did and (not region_eff or i.get("region") == region_eff)]
        views = []
        for ind in d_inds:
            obs = _macro_obs(ind["indicator_id"], as_of)
            v = _macro_view(ind, obs)
            views.append(v)
            if v["has_data"] and v["report_date"]:
                events.append({
                    "date": v["report_date"], "reference_period": v["reference_period"],
                    "indicator_id": v["indicator_id"], "indicator_name": v["name"],
                    "domain_name": d["name"], "region": v["region"],
                    "value_text": v["value_text"], "trend_text": v["trend_text"],
                    "published_at": v["published_at"], "publish_date_note": v["publish_date_note"],
                    "revision_status": v["revision_status"],
                    "frequency_label": v["frequency_label"],
                })
        out_domains.append({
            "id": did, "name": d["name"], "description": d.get("description") or "",
            "indicators": views,
            "empty": len(views) == 0,
            "empty_reason": ("数据源暂未接入该地区指标（公开免费源缺失）" if region_eff and not views
                             else ("公开数据源暂未接入该领域指标（不编造、不以代理替代）" if not views else "")),
        })
    events.sort(key=lambda x: (x["date"] or "", x["indicator_id"]), reverse=True)
    snap = instrument_snapshot(as_of)
    proxies = []
    for iid, role in [("risk_vixy", "市场波动代理（VIX 短期期货 ETF）"),
                      ("cr_us_hyg", "高收益信用债代理"), ("cr_us_lqd", "投资级信用债代理"),
                      ("cr_us_emb", "新兴市场美元债代理"), ("eq_us_spy", "风险资产基准（标普500ETF）"),
                      ("y_us_10", "美国10Y国债收益率"), ("y_cn_10", "中国10Y国债收益率"),
                      ("fx_dxy", "美元指数")]:
        inst = snap.get(iid)
        if not inst:
            continue
        p = (inst.get("periods") or {}).get(period) or {}
        proxies.append({
            "instrument_id": iid, "name": inst["name"], "symbol": inst.get("symbol"),
            "role": role, "indicator_type": inst.get("indicator_type"),
            "raw_change": p.get("raw_change"), "raw_text": p.get("raw_text"),
            "raw_unit": p.get("raw_unit"), "score": p.get("score"),
            "direction_text": p.get("direction_text") or "",
            "status": p.get("status"), "last_date": inst.get("last_date"),
            "latest_close": inst.get("latest_close"), "unit": inst.get("unit"),
        })
    vixy_pct, vixy_level = _vixy_percentile(snap)
    curve = _curve_from_snapshot(snap)
    vixy_p = (snap.get("risk_vixy", {}).get("periods") or {}).get(period) or {}
    hyg_p = (snap.get("cr_us_hyg", {}).get("periods") or {}).get(period) or {}
    lqd_p = (snap.get("cr_us_lqd", {}).get("periods") or {}).get(period) or {}
    last_v2 = db.query_one(
        "SELECT * FROM sync_log WHERE source_id='v2_sync' ORDER BY id DESC LIMIT 1")
    return {
        "period": period, "region": region_eff or "全部", "regions": regions,
        "as_of": as_of or None,
        "domains": out_domains, "events": events[:14],
        "yield_curve": curve, "market_proxies": proxies,
        "risk_summary": {
            "vixy_percentile": vixy_pct, "vixy_level": vixy_level,
            "vixy_raw_text": vixy_p.get("raw_text"), "vixy_score": vixy_p.get("score"),
            "hyg_raw_text": hyg_p.get("raw_text"), "lqd_raw_text": lqd_p.get("raw_text"),
            "us_10y2y_bp": curve.get("us_10y2y_bp"),
            "spread_state": ("曲线倒挂" if (curve.get("us_10y2y_bp") or 0) < 0
                             else ("曲线正常" if curve.get("us_10y2y_bp") is not None else "数据不足")),
        },
        "low_frequency_note": "宏观指标为低频数据：每张指标卡均标注统计所属期（reference_period）与数据源最近报告日（report_date）；"
                              "公开数据源未提供发布日期与修订标记时如实标注“数据源未提供”，不伪装为实时数据。",
        "proxy_note": "市场风险/信用风险代理为高频市场价格或 ETF 代理指标（VIXY 非 VIX 现货；HYG/LQD 为价格总回报代理，非直接利差）。",
        "last_v2_sync": last_v2,
    }
