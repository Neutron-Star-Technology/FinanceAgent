# -*- coding: utf-8 -*-
"""统一压缩市场快照：总览结论、DSH 插件、规则引擎共用，避免把全量行情发给模型。"""
from __future__ import annotations

import hashlib
import json

from .. import config, db
from . import liquidity_service, market_service, overview_service

SCHEMA = "gmr.snapshot.v1"


def _theme_rank(period: str, market: str, as_of: str | None = None) -> dict:
    radar = market_service.get_radar(period, "return_rate", "theme", None, market, as_of=as_of)
    items = [x for x in (radar.get("items") or []) if x.get("value") is not None]
    items.sort(key=lambda x: x["value"], reverse=True)
    def slim(x):
        return {
            "id": x["id"], "name": x["name"], "value": x["value"],
            "status": x.get("status"), "coverage": x.get("coverage"),
            "product_count": x.get("product_count"),
        }
    return {
        "market": market,
        "valid": len(items),
        "total": len(radar.get("items") or []),
        "top": [slim(x) for x in items[:3]],
        "bottom": [slim(x) for x in list(reversed(items[-3:]))] if items else [],
    }


def _slim_liquidity(period: str, as_of: str | None = None) -> dict:
    raw = liquidity_service.get_liquidity_radar(period, as_of=as_of)
    out = {}
    for scope in raw["scopes"]:
        metrics = []
        for m in scope["available_metrics"][:4]:
            metrics.append({
                "id": m["id"], "name": m["name"], "display": m.get("display"),
                "change": m.get("change"), "state_label": m.get("state_label"),
                "as_of": m.get("as_of"),
            })
        out[scope["scope"]] = {
            "name": scope["name"], "state": scope["state"], "state_label": scope["state_label"],
            "score": scope["score"], "valid_count": scope["valid_count"], "metrics": metrics,
        }
    return out


def build_snapshot(period: str = "1W", as_of: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    _, anomalies, _ = overview_service._theme_views(period, as_of)
    div = overview_service.get_divergences(period, as_of, limit=3)
    if as_of:
        latest = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d' AND timestamp<=?", (as_of,)) or {}).get("m") or ""
    else:
        latest = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'") or {}).get("m") or ""
    snap = {
        "schema": SCHEMA,
        "period": period,
        "as_of": latest,
        "mode": "simulated" if market_service.is_sim() else "real",
        "disclaimer": [
            "产业观察已取消全球综合口径，当前不能据此判断全球产业趋势",
            "流动性为代理指标，不是真实资金净流入",
            "结论仅供观察，不构成投资建议",
        ],
        "industry": {
            "cn": _theme_rank(period, "cn", as_of),
            "us": _theme_rank(period, "us", as_of),
        },
        "liquidity": _slim_liquidity(period, as_of),
        "replay_as_of": as_of or None,
        "anomalies": [
            {"id": a["product_id"], "name": a["product_name"], "z": a["z_score"],
             "return_text": a.get("return_text"), "theme": a.get("theme_name")}
            for a in anomalies[:5]
        ],
        "divergences": [
            {"title": e.get("title") or e.get("name"), "reason": e.get("reason") or e.get("trigger"),
             "evidence": e.get("evidence")}
            for e in (div.get("events") or [])[:3]
        ],
    }
    blob = json.dumps(snap, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    snap["snapshot_hash"] = hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]
    return snap
