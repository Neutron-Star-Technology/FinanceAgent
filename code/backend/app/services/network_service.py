# -*- coding: utf-8 -*-
"""关联网络服务：结构性关系（人工维护的产业知识）+ 统计相关（Pearson r，标注窗口/样本数/更新时间，不宣称因果）。"""
from __future__ import annotations

import math

from .. import config, db
from . import indicator_service, market_service, v2_service

_CACHE: dict = {}
WINDOW_OPTIONS = [60, 120, 250]
REL_TYPE_LABELS = v2_service.REL_TYPE_LABELS
GROUP_LABELS = {"structural": "结构性关系", "statistical": "统计相关", "event": "事件", "flow": "资金流"}


def clear_caches() -> None:
    _CACHE.clear()


def list_entities() -> dict:
    themes = db.query("SELECT theme_id, theme_name FROM theme WHERE theme_level=1 AND enabled=1 ORDER BY display_order")
    insts = v2_service.all_instruments()
    macros = db.query("SELECT indicator_id, name, region, frequency FROM macro_indicator WHERE active=1 "
                      "ORDER BY macro_domain_id, display_order")
    return {
        "themes": [{"type": "theme", "id": t["theme_id"], "name": t["theme_name"],
                    "sub": "产业主题"} for t in themes],
        "instruments": [{"type": "instrument", "id": i["instrument_id"], "name": i["name"],
                         "sub": f"{i.get('symbol') or ''} · {i.get('region') or ''}".strip(" ·")}
                        for i in insts],
        "macros": [{"type": "macro", "id": m["indicator_id"], "name": m["name"],
                    "sub": f"{m.get('region') or ''} · {v2_service.FREQ_LABELS.get(m.get('frequency'), '')}".strip(" ·")}
                   for m in macros],
        "defaults": {"center": "theme:T03", "window": 120},
    }


def _stamp() -> str:
    a = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'") or {}).get("m") or ""
    b = (db.query_one("SELECT MAX(date) AS m FROM instrument_observation") or {}).get("m") or ""
    c = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'") or {}).get("m") or ""
    return f"{a}|{b}|{c}"


def _pct_series(points: list[tuple[str, float]]) -> tuple[list[str], list[float]]:
    dates, vals = [], []
    for i in range(1, len(points)):
        d0, c0 = points[i - 1]
        d1, c1 = points[i]
        if c0 and c1 is not None:
            dates.append(d1)
            vals.append((c1 / c0 - 1.0) * 100.0)
    return dates, vals


def build_return_series(as_of: str | None = None) -> dict:
    """构建各实体日收益/日变化序列（用于相关系数）；as_of 非空时按 <= as_of 截断。"""
    key = ("series", _stamp(), as_of or "")
    if key in _CACHE:
        return _CACHE[key]
    out: dict = {}
    # 产业主题：核心产品加权日收益
    products = db.query("SELECT * FROM product WHERE active=1")
    prod_by_id = {p["product_id"]: p for p in products}
    weights = indicator_service.get_weights_by_theme()
    if as_of:
        rows = db.query(
            "SELECT product_id, timestamp, close FROM market_data WHERE period='1d' AND timestamp<=? "
            "ORDER BY product_id, timestamp ASC", (as_of,))
    else:
        rows = db.query(
            "SELECT product_id, timestamp, close FROM market_data WHERE period='1d' ORDER BY product_id, timestamp ASC")
    closes_by_pid: dict[str, list[tuple[str, float]]] = {}
    for r in rows:
        if r.get("close") is None:
            continue
        closes_by_pid.setdefault(r["product_id"], []).append((r["timestamp"], float(r["close"])))
    ret_by_pid: dict[str, dict[str, float]] = {}
    for p in products:
        pts = closes_by_pid.get(p["product_id"]) or []
        ds, vs = _pct_series(pts)
        if ds:
            ret_by_pid[p["product_id"]] = dict(zip(ds, vs))
    themes = db.query("SELECT theme_id, theme_name FROM theme WHERE theme_level=1 AND enabled=1")
    for t in themes:
        tid = t["theme_id"]
        wmap = weights.get(tid, {})
        tprods = [p["product_id"] for p in products
                  if p["theme_id"] == tid and p.get("product_tier", "core_default") == "core_default"
                  and wmap.get(p["product_id"], 0.0) > 0 and p["product_id"] in ret_by_pid]
        if not tprods:
            continue
        all_dates = sorted(set().union(*[set(ret_by_pid[pid].keys()) for pid in tprods]))[-320:]
        ds, vs = [], []
        for d in all_dates:
            num = den = 0.0
            for pid in tprods:
                v = ret_by_pid[pid].get(d)
                if v is None:
                    continue
                w = wmap.get(pid, 0.0)
                num += v * w
                den += w
            if den > 0:
                ds.append(d)
                vs.append(num / den)
        if len(ds) >= 20:
            out[f"theme:{tid}"] = {"type": "theme", "id": tid, "name": t["theme_name"],
                                   "dates": ds, "values": vs, "unit": "%", "kind": "区间日收益(%)"}
    # 资产标的：价格/波动率→日涨跌幅(%)；收益率→日变动(bp)
    if as_of:
        obs_rows = db.query(
            "SELECT instrument_id, date, close FROM instrument_observation WHERE date<=? "
            "ORDER BY instrument_id, date ASC", (as_of,))
    else:
        obs_rows = db.query(
            "SELECT instrument_id, date, close FROM instrument_observation ORDER BY instrument_id, date ASC")
    obs_by_iid: dict[str, list[tuple[str, float]]] = {}
    for r in obs_rows:
        if r.get("close") is None:
            continue
        obs_by_iid.setdefault(r["instrument_id"], []).append((r["date"], float(r["close"])))
    for inst in v2_service.all_instruments():
        iid = inst["instrument_id"]
        pts = obs_by_iid.get(iid) or []
        if len(pts) < 21:
            continue
        itype = inst.get("indicator_type") or "price"
        if itype == "yield":
            ds = [pts[i][0] for i in range(1, len(pts))]
            vs = [(pts[i][1] - pts[i - 1][1]) * 100.0 for i in range(1, len(pts))]
            kind = "区间日变动(bp)"
            unit = "bp"
        else:
            ds, vs = _pct_series(pts)
            kind = "区间日涨跌幅(%)"
            unit = "%"
        if len(ds) >= 20:
            out[f"instrument:{iid}"] = {"type": "instrument", "id": iid, "name": inst["name"],
                                         "dates": ds[-320:], "values": vs[-320:],
                                         "unit": unit, "kind": kind, "indicator_type": itype}
    if len(_CACHE) > 12:
        _CACHE.clear()
    _CACHE[key] = out
    return out


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 3:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    syy = sum((y - my) ** 2 for y in ys)
    if sxx <= 1e-12 or syy <= 1e-12:
        return None
    sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    return sxy / math.sqrt(sxx * syy)


def _corr(center: dict, other: dict, window: int) -> dict | None:
    cmap = dict(zip(center["dates"], center["values"]))
    omap = dict(zip(other["dates"], other["values"]))
    c_dates = center["dates"][-window:]
    xs, ys, used = [], [], []
    for d in c_dates:
        if d in omap:
            xs.append(cmap[d])
            ys.append(omap[d])
            used.append(d)
    min_n = max(20, int(window * 0.5))
    if len(xs) < min_n:
        return None
    r = _pearson(xs, ys)
    if r is None:
        return None
    return {"r": round(r, 3), "sample_size": len(xs), "updated_at": used[-1],
            "common_start": used[0], "common_end": used[-1]}


def _entity_meta(etype: str, eid: str, period: str, snap: dict, maps_cache: dict,
                 as_of: str | None = None) -> dict | None:
    if etype == "theme":
        t = db.query_one("SELECT * FROM theme WHERE theme_id=? AND theme_level=1", (eid,))
        if not t:
            return None
        if "maps" not in maps_cache:
            maps_cache["maps"] = market_service.get_maps(as_of)
        products, ind_map, theme_map, mode = maps_cache["maps"]
        core = market_service.filter_market(
            [p for p in products if p["theme_id"] == eid and p.get("product_tier", "core_default") == "core_default"],
            "cn")
        weights = market_service.indicator_service.get_weights_by_theme()
        rules = market_service.indicator_service.load_rules()
        agg = market_service.indicator_service.aggregate_products(
            core, weights.get(eid, {}), ind_map, rules).get(period, {})
        ret = (agg.get("metrics") or {}).get("return_rate")
        return {
            "key": f"theme:{eid}", "type": "theme", "id": eid, "name": t["theme_name"],
            "group": "theme", "group_label": "产业主题", "sub": "产业雷达",
            "value": ret, "value_text": (f"{ret:+.2f}%" if ret is not None else "数据不足"),
            "score": (agg.get("trend_score") or 0) * 100 if agg.get("trend_score") is not None else None,
            "score_text": None, "status": agg.get("status") or "数据不足",
            "tone": ("up" if ret and ret > 0.2 else ("down" if ret and ret < -0.2 else "flat")),
            "data_date": ((db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'") or {}).get("m") or None),
            "detail_url": f"/themes/{eid}",
        }
    if etype == "instrument":
        inst = snap.get(eid)
        if not inst:
            return None
        p = (inst.get("periods") or {}).get(period) or {}
        raw, score = p.get("raw_change"), p.get("score")
        if inst.get("indicator_type") == "price":
            tone = "up" if raw and raw > 0.05 else ("down" if raw and raw < -0.05 else "flat")
        else:
            tone = "up" if score and score >= 10 else ("down" if score and score <= -10 else "flat")
        return {
            "key": f"instrument:{eid}", "type": "instrument", "id": eid, "name": inst["name"],
            "group": "asset", "group_label": "资产标的",
            "sub": f"{inst.get('symbol') or ''} · {inst.get('region') or ''}".strip(" ·"),
            "value": raw if raw is not None else score,
            "value_text": p.get("raw_text") or "数据不足",
            "score": score, "score_text": (f"{score:+.0f}" if score is not None else None),
            "status": p.get("status") or "数据不足",
            "tone": tone, "direction_text": p.get("direction_text") or "",
            "data_date": inst.get("last_date"), "detail_url": f"/asset-radar/instruments/{eid}",
            "indicator_type": inst.get("indicator_type"),
        }
    if etype == "macro":
        ind = db.query_one("SELECT * FROM macro_indicator WHERE indicator_id=?", (eid,))
        if not ind:
            return None
        if "macro" not in maps_cache:
            maps_cache["macro"] = {}
        if eid not in maps_cache["macro"]:
            maps_cache["macro"][eid] = v2_service._macro_view(ind, v2_service._macro_obs(eid, as_of))
        v = maps_cache["macro"][eid]
        return {
            "key": f"macro:{eid}", "type": "macro", "id": eid, "name": ind["name"],
            "group": "macro", "group_label": "宏观指标", "sub": f"{v['region']} · {v['frequency_label']}",
            "value": v.get("value"), "value_text": v.get("value_text") or "数据不足",
            "score": None, "score_text": None,
            "status": v.get("trend_text") or ("数据充足" if v.get("has_data") else "暂无数据"),
            "tone": "flat", "data_date": v.get("report_date"), "detail_url": "/asset-radar",
            "reference_period": v.get("reference_period"),
        }
    return None


def get_network(center_type: str = "theme", center_id: str = "T03", window: int = 120,
                group: str = "all", min_strength: float = 0.0, period: str = "1W",
                limit: int = 10, as_of: str | None = None) -> dict:
    if center_type not in ("theme", "instrument", "macro"):
        raise ValueError("不支持的实体类型")
    if period not in config.PERIOD_KEYS:
        period = "1W"
    if window not in WINDOW_OPTIONS:
        window = 120
    if group not in ("all", "structural", "statistical"):
        group = "all"
    try:
        min_strength = max(0.0, min(1.0, float(min_strength)))
    except Exception:  # noqa: BLE001
        min_strength = 0.0
    snap = v2_service.instrument_snapshot(as_of)
    maps_cache: dict = {}
    center = _entity_meta(center_type, center_id, period, snap, maps_cache, as_of)
    if not center:
        raise ValueError("关联网络中心实体不存在")
    nodes: dict[str, dict] = {center["key"]: {**center, "is_center": True}}
    edges: list[dict] = []

    # 结构性关系
    if group in ("all", "structural"):
        rows = db.query(
            "SELECT * FROM entity_relation WHERE (source_type=? AND source_id=?) "
            "OR (target_type=? AND target_id=?) ORDER BY relation_id",
            (center_type, center_id, center_type, center_id))
        for r in rows:
            strength = float(r.get("strength") or 0)
            if strength < min_strength:
                continue
            ckey = f"{center_type}:{center_id}"
            is_src = r["source_type"] == center_type and r["source_id"] == center_id
            otype = r["target_type"] if is_src else r["source_type"]
            oid = r["target_id"] if is_src else r["source_id"]
            if otype == center_type and oid == center_id:
                continue
            ok = f"{otype}:{oid}"
            if ok not in nodes:
                meta = _entity_meta(otype, oid, period, snap, maps_cache, as_of)
                if not meta:
                    continue
                nodes[ok] = {**meta, "is_center": False}
            src_key, tgt_key = (ckey, ok) if is_src else (ok, ckey)
            edges.append({
                "id": r["relation_id"], "source": src_key, "target": tgt_key,
                "relation_type": r["relation_type"],
                "relation_type_label": REL_TYPE_LABELS.get(r["relation_type"], r["relation_type"]),
                "relation_group": "structural", "group_label": GROUP_LABELS["structural"],
                "strength": strength, "window": r.get("evidence_window") or "结构性知识",
                "sample_size": None, "pearson_r": None,
                "updated_at": r.get("updated_at") or "",
                "label": r.get("label") or "", "note": r.get("note") or "",
                "evidence": f"{r.get('evidence_window') or '产业知识/人工维护'}：{r.get('label') or ''}"
                            + (f"（{r['note']}）" if r.get("note") else ""),
                "is_statistical": False,
            })

    # 统计相关（Pearson r）
    stat_excluded = None
    if group in ("all", "statistical") and center_type != "macro":
        series = build_return_series(as_of)
        ckey = f"{center_type}:{center_id}"
        cs = series.get(ckey)
        if not cs:
            stat_excluded = "中心实体样本不足，无法计算统计相关"
        else:
            found = []
            for ok, os_ in series.items():
                if ok == ckey:
                    continue
                c = _corr(cs, os_, window)
                if not c:
                    continue
                if abs(c["r"]) < max(min_strength, 0.25):
                    continue
                found.append((ok, os_, c))
            found.sort(key=lambda x: abs(x[2]["r"]), reverse=True)
            for ok, os_, c in found[:max(1, limit)]:
                if ok not in nodes:
                    meta = _entity_meta(os_["type"], os_["id"], period, snap, maps_cache, as_of)
                    if not meta:
                        continue
                    nodes[ok] = {**meta, "is_center": False}
                r = c["r"]
                sign_txt = "正相关" if r > 0 else "负相关"
                edges.append({
                    "id": f"stat:{ckey}:{ok}:{window}", "source": ckey, "target": ok,
                    "relation_type": "statistical", "relation_type_label": "统计相关",
                    "relation_group": "statistical", "group_label": GROUP_LABELS["statistical"],
                    "strength": round(abs(r), 3), "window": f"近 {window} 个共同交易日",
                    "window_days": window, "common_start": c["common_start"], "common_end": c["common_end"],
                    "sample_size": c["sample_size"], "pearson_r": r,
                    "updated_at": c["updated_at"],
                    "label": f"{sign_txt} r={r:+.2f}",
                    "note": f"基于{cs['kind']}计算的 Pearson 相关系数（窗口 {window}，样本 {c['sample_size']}，"
                            f"截至 {c['updated_at']}）；统计相关不代表因果关系，可能受共同驱动/伪回归影响。",
                    "evidence": f"Pearson r={r:+.2f}；窗口=近{window}共同交易日；样本数={c['sample_size']}；"
                                f"区间 {c['common_start']}~{c['common_end']}；序列口径={cs['kind']}；截至 {c['updated_at']}",
                    "is_statistical": True,
                })

    node_list = sorted(nodes.values(), key=lambda n: (not n.get("is_center"), n.get("type") or "", n["name"]))
    latest_dates = [n.get("data_date") for n in node_list if n.get("data_date")]
    return {
        "center": center, "nodes": node_list, "edges": edges,
        "window": window, "window_options": WINDOW_OPTIONS,
        "group": group, "min_strength": min_strength, "period": period, "as_of": as_of or None,
        "updated_at": max(latest_dates) if latest_dates else "",
        "stats": {"structural": sum(1 for e in edges if not e["is_statistical"]),
                  "statistical": sum(1 for e in edges if e["is_statistical"])},
        "relation_types": [{"key": k, "label": v} for k, v in REL_TYPE_LABELS.items()],
        "group_labels": GROUP_LABELS,
        "statistical_note": stat_excluded or ("统计相关基于历史日收益/日变化的 Pearson 相关系数，标注窗口、样本数与更新时间；"
                                              "不代表因果关系，也不构成投资建议。"),
        "disclaimer": "结构性关系来自人工维护的产业链/宏观敏感度知识；统计相关为历史数据计算结果；二者均不宣称因果。",
    }
