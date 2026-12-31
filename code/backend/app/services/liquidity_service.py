# -*- coding: utf-8 -*-
"""资金流动性观察：全球 / 中国 / 美国。全部为代理指标，不是真实资金净流入。"""
from __future__ import annotations

from statistics import fmean

from .. import config, db
from . import v2_service

DISCLAIMER = "流动性代理，不是真实资金净流入。成交活跃、货币供应、利率和美元变化都不能单独解释为资金流入或流出。"
PERIODS = ("1D", "1W", "1M", "3M")


def _bars(instrument_id: str, as_of: str | None = None) -> list[dict]:
    return v2_service._obs_bars(as_of).get(instrument_id) or []


def _volume_change(instrument_id: str, period: str, as_of: str | None = None) -> dict:
    bars = [b for b in _bars(instrument_id, as_of) if b.get("volume") not in (None, 0)]
    look = config.PERIOD_LOOKBACK.get(period, 5)
    if len(bars) < look + 20:
        return {"value": None, "status": "unavailable", "reason": "成交量样本不足",
                "as_of": bars[-1]["date"] if bars else None, "latest": None}
    recent = [float(b["volume"]) for b in bars[-look:]]
    base = [float(b["volume"]) for b in bars[-(look + 20):-look]]
    if not recent or not base or fmean(base) <= 0:
        return {"value": None, "status": "unavailable", "reason": "成交量基准不足",
                "as_of": bars[-1]["date"], "latest": float(bars[-1]["volume"])}
    chg = (fmean(recent) / fmean(base) - 1.0) * 100.0
    return {
        "value": round(chg, 2), "status": "delayed", "reason": "",
        "as_of": bars[-1]["date"], "latest": float(bars[-1]["volume"]),
        "unit": "%", "display": f"{chg:+.1f}%",
    }


def _price_or_yield_change(instrument_id: str, period: str, kind: str, as_of: str | None = None) -> dict:
    snap = v2_service.instrument_snapshot(as_of).get(instrument_id) or {}
    p = (snap.get("periods") or {}).get(period) or {}
    raw = p.get("raw_change")
    return {
        "value": raw, "status": "delayed" if raw is not None else "unavailable",
        "reason": "" if raw is not None else "样本不足",
        "as_of": snap.get("last_date"), "latest": snap.get("latest_close"),
        "unit": "bp" if kind == "yield" else "%",
        "display": p.get("raw_text"),
    }


def _macro_latest(indicator_id: str, as_of: str | None = None) -> dict:
    rows = v2_service._macro_obs(indicator_id, as_of)
    ind = db.query_one("SELECT unit FROM macro_indicator WHERE indicator_id=?", (indicator_id,)) or {}
    unit = ind.get("unit") or "%"
    if not rows:
        return {"value": None, "change": None, "status": "unavailable", "reason": "宏观数据不足",
                "as_of": None, "reference_period": None, "unit": unit}
    last = rows[-1]
    prev = rows[-2] if len(rows) > 1 else None
    val = last.get("value")
    chg = None
    if val is not None and prev and prev.get("value") is not None:
        chg = round(float(val) - float(prev["value"]), 2)
    display = None
    if val is not None:
        display = f"{float(val):.1f}bp" if unit == "bp" else f"{float(val):.2f}%"
    return {
        "value": None if val is None else float(val),
        "change": chg,
        "status": "delayed" if val is not None else "unavailable",
        "reason": "" if val is not None else "宏观数据不足",
        "as_of": last.get("report_date"),
        "reference_period": last.get("reference_period"),
        "unit": unit,
        "display": display,
    }


def _metric(mid, name, scope, kind, payload, polarity, source, note) -> dict:
    value = payload.get("value")
    change = payload.get("change", value)
    direction = "unavailable"
    state = "数据不足"
    if change is not None:
        if polarity == "up_loose":
            direction = "loose" if change > 0.15 else ("tight" if change < -0.15 else "neutral")
        elif polarity == "up_tight":
            direction = "tight" if change > 0.15 else ("loose" if change < -0.15 else "neutral")
        elif polarity == "up_active":
            direction = "active" if change > 5 else ("cool" if change < -5 else "neutral")
        state = {"loose": "偏松", "tight": "偏紧", "active": "活跃", "cool": "降温", "neutral": "中性"}[direction]
    return {
        "id": mid, "name": name, "scope": scope, "kind": kind,
        "value": payload.get("latest", payload.get("value")),
        "change": change, "unit": payload.get("unit") or "",
        "display": payload.get("display"),
        "direction": direction, "state_label": state,
        "as_of": payload.get("as_of"), "reference_period": payload.get("reference_period"),
        "source": source, "is_proxy": True, "proxy_note": note,
        "status": payload.get("status") or "unavailable",
        "reason": payload.get("reason") or "",
    }


def _scope_state(metrics: list[dict]) -> dict:
    usable = [m for m in metrics if m["direction"] != "unavailable"]
    if len(usable) < 2:
        return {"state": "unknown", "state_label": "数据不足", "score": None, "valid_count": len(usable)}
    score = 0.0
    for m in usable:
        if m["direction"] in ("loose", "active"):
            score += 1
        elif m["direction"] in ("tight", "cool"):
            score -= 1
    score = round(score / len(usable), 3)
    if score >= 0.35:
        label, state = "偏松 / 活跃", "loose"
    elif score <= -0.35:
        label, state = "偏紧 / 降温", "tight"
    else:
        label, state = "中性", "neutral"
    return {"state": state, "state_label": label, "score": score, "valid_count": len(usable)}


def get_liquidity_radar(period: str = "1W", as_of: str | None = None) -> dict:
    if period not in PERIODS:
        period = "1W"
    cn_metrics = [
        _metric("cn_m1", "中国 M1 同比", "cn", "money", _macro_latest("cn_m1", as_of),
                "up_loose", "eastmoney_macro", "狭义货币同比，反映企业活期资金活跃度代理"),
        _metric("cn_m2", "中国 M2 同比", "cn", "money", _macro_latest("cn_m2", as_of),
                "up_loose", "eastmoney_macro", "广义货币同比，反映货币环境代理"),
        _metric("cn_m2_m1_gap", "中国 M2-M1 剪刀差", "cn", "money", _macro_latest("cn_m2_m1_gap", as_of),
                "up_tight", "eastmoney_macro", "剪刀差扩大通常表示资金活化不足，属代理观察"),
        _metric("cn_equity_volume", "沪深300ETF 成交量变化", "cn", "volume",
                _volume_change("eq_cn_300", period, as_of), "up_active", "sina_cn",
                "成交活跃度代理，不等于资金净流入"),
        _metric("cn_10y", "中国10年期国债收益率变化", "cn", "yield",
                _price_or_yield_change("y_cn_10", period, "yield", as_of), "up_tight", "eastmoney_dc",
                "收益率上行视为利率环境偏紧"),
        _metric("usdcnh", "美元/离岸人民币变化", "cn", "fx",
                _price_or_yield_change("fx_usdcnh", period, "price", as_of), "up_tight", "sina_fx",
                "美元兑人民币上行视为外部流动性压力代理"),
    ]
    us_metrics = [
        _metric("us_10y", "美国10年期国债收益率变化", "us", "yield",
                _price_or_yield_change("y_us_10", period, "yield", as_of), "up_tight", "eastmoney_dc",
                "收益率上行视为美元利率环境偏紧"),
        _metric("us_10y2y", "美债10Y-2Y期限利差", "us", "spread", _macro_latest("us_10y2y", as_of),
                "up_loose", "eastmoney_dc", "曲线走陡的常见解读需结合增长与通胀，此处仅作流动性环境辅助"),
        _metric("dxy", "美元指数变化", "us", "fx",
                _price_or_yield_change("fx_dxy", period, "price", as_of), "up_tight", "eastmoney",
                "美元走强常对应全球美元流动性偏紧，需结合利率解释"),
        _metric("spy_volume", "美国标普500ETF成交量变化", "us", "volume",
                _volume_change("eq_us_spy", period, as_of), "up_active", "sina_us",
                "美国权益交易活跃度代理，不等于资金净流入"),
        _metric("hyg_volume", "美国高收益债ETF成交量变化", "us", "volume",
                _volume_change("cr_us_hyg", period, as_of), "up_active", "sina_us",
                "美国高收益债交易活跃度代理"),
        _metric("lqd_volume", "美国投资级债ETF成交量变化", "us", "volume",
                _volume_change("cr_us_lqd", period, as_of), "up_active", "sina_us",
                "投资级债交易活跃度代理"),
    ]
    gl_metrics = [
        _metric("dxy_global", "美元指数变化", "global", "fx",
                _price_or_yield_change("fx_dxy", period, "price", as_of), "up_tight", "eastmoney",
                "全球美元流动性代理"),
        _metric("acwi_volume", "全球股票ETF成交量变化", "global", "volume",
                _volume_change("eq_gl_acwi", period, as_of), "up_active", "sina_us",
                "全球风险资产交易活跃度代理（对应全球宽基股票ETF）"),
        _metric("gold_volume", "纽约黄金期货成交量变化", "global", "volume",
                _volume_change("cm_gold", period, as_of), "up_active", "sina_hf",
                "避险资产交易活跃度辅助观察"),
        _metric("us_10y_global", "美国10年期国债收益率变化", "global", "yield",
                _price_or_yield_change("y_us_10", period, "yield", as_of), "up_tight", "eastmoney_dc",
                "全球利率环境的主要定价锚之一"),
    ]
    scopes = []
    for key, name, metrics in (
        ("global", "全球", gl_metrics),
        ("cn", "中国", cn_metrics),
        ("us", "美国", us_metrics),
    ):
        visible = [m for m in metrics if m["status"] != "unavailable" or m["reason"]]
        # 缺失指标保留在明细中，但不画空图；综合状态只用有效样本
        st = _scope_state(metrics)
        scopes.append({
            "scope": key, "name": name, **st,
            "metrics": metrics,
            "available_metrics": [m for m in metrics if m["status"] != "unavailable"],
            "missing_metrics": [m["name"] for m in metrics if m["status"] == "unavailable"],
        })
        _ = visible
    latest_as = ""
    for s in scopes:
        for m in s["metrics"]:
            if m.get("as_of") and m["as_of"] > latest_as:
                latest_as = m["as_of"]
    return {
        "period": period,
        "as_of": latest_as,
        "replay_as_of": as_of or None,
        "disclaimer": DISCLAIMER,
        "scopes": scopes,
        "method_version": "liquidity_proxy_v1",
        "note": "仅展示全球、中国、美国三个口径；样本不足的指标保留在明细并标记数据不足，不填 0。",
    }
