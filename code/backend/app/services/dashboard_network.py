# -*- coding: utf-8 -*-
"""市场态势驾驶舱：分层关联网络（宏观驱动层/资产表现层/产业主题层）与异常背离观察中心。"""
from __future__ import annotations

import math

from .. import config, db
from . import indicator_service, market_service, network_service, overview_service, v2_service

MACRO_KEYS = [
    ("macro", "us_10y2y"), ("instrument", "fx_dxy"), ("macro", "cn_m2"),
    ("macro", "cn_cpi"), ("macro", "cn_pmi_mfg"), ("instrument", "risk_vixy"),
]
ASSET_KEYS = [
    ("instrument", "y_us_10"), ("instrument", "y_cn_10"), ("instrument", "eq_us_spy"),
    ("instrument", "eq_cn_300"), ("instrument", "eq_hk_ewh"), ("instrument", "eq_jp_ewj"),
    ("instrument", "cr_us_hyg"), ("instrument", "fx_usdcnh"), ("instrument", "cm_gold"),
    ("instrument", "en_wti"), ("instrument", "im_cu"), ("instrument", "dig_btc"),
]
THEME_KEYS = ["T14", "T13", "T18", "T28", "T11", "T12", "T19", "T03", "T04", "T06", "T24", "T25"]
LAYER_LABELS = {"A": "宏观驱动层", "B": "资产表现层", "C": "产业主题层"}
MAX_CORR_NODES_PER_LAYER = 30


def _key(t, i):
    return f"{t}:{i}"


def _period_threshold(period: str) -> float:
    return 0.5 if period in ("1D", "1W") else 1.0


def _sem_from_raw(itype: str, raw: float | None):
    """返回 (semantic_dir, label, strength)。语义方向：+1 偏强/上涨；-1 偏弱/下跌/风险升温。"""
    if raw is None:
        return None, "数据不足", 0.0
    if itype == "yield":
        if abs(raw) <= 0.5:
            return 0, "收益率持平", 0.0
        return (-1 if raw > 0 else 1), ("收益率上行（债券价格承压方向）" if raw > 0 else "收益率下行（债券价格支撑方向）"), min(1.0, abs(raw) / 10.0)
    if itype == "volatility":
        if abs(raw) <= 0.2:
            return 0, "波动率代理持平", 0.0
        return (-1 if raw > 0 else 1), ("波动率代理上行（风险情绪走弱）" if raw > 0 else "波动率代理下行（风险情绪缓和）"), min(1.0, abs(raw) / 5.0)
    return (1 if raw > 0.05 else -1 if raw < -0.05 else 0), ("上涨" if raw > 0.05 else "下跌" if raw < -0.05 else "持平"), min(1.0, abs(raw) / 2.0)


def _sem_from_macro(v: dict):
    ch = v.get("change")
    if not v.get("has_data") or ch is None:
        return (None if not v.get("has_data") else 0), ("数据不足" if not v.get("has_data") else "较上期持平"), 0.0
    if abs(ch) < 1e-9:
        return 0, "较上期持平", 0.0
    return (1 if ch > 0 else -1), ("较上期上升" if ch > 0 else "较上期回落"), 0.6


def _spark_instruments(snap: dict, ids: list[str], as_of: str | None = None) -> dict:
    if not ids:
        return {}
    marks = ",".join("?" for _ in ids)
    if as_of:
        rows = db.query(
            f"SELECT instrument_id, date, close FROM instrument_observation WHERE instrument_id IN ({marks}) "
            "AND date<=? ORDER BY instrument_id, date ASC", tuple(ids) + (as_of,))
    else:
        rows = db.query(
            f"SELECT instrument_id, date, close FROM instrument_observation WHERE instrument_id IN ({marks}) "
            "ORDER BY instrument_id, date ASC", tuple(ids))
    out: dict[str, list] = {}
    for r in rows:
        if r.get("close") is None:
            continue
        out.setdefault(r["instrument_id"], []).append({"date": r["date"], "value": round(float(r["close"]), 4)})
    return {k: v[-40:] for k, v in out.items()}


def _build_nodes(period: str, snap: dict, theme_views: dict, macro_views: dict, maps_cache: dict, spark_inst: dict) -> dict:
    nodes: dict[str, dict] = {}
    # 产业主题层
    products = ind_map = None
    try:
        weights = indicator_service.get_weights_by_theme()
        if "maps" not in maps_cache:
            maps_cache["maps"] = market_service.get_maps()
        products, ind_map, _, _ = maps_cache["maps"]
    except Exception:  # noqa: BLE001
        weights = {}
    for tid in THEME_KEYS:
        v = theme_views.get(tid)
        if not v:
            continue
        spark = []
        if products:
            try:
                tprods = [p for p in products if p["theme_id"] == tid and p.get("product_tier", "core_default") == "core_default"]
                spark = market_service.theme_index_series(tprods, weights.get(tid, {}), 60)[-40:]
            except Exception:  # noqa: BLE001
                spark = []
        ret = v.get("value")
        key = _key("theme", tid)
        nodes[key] = {
            "key": key, "id": tid, "entity_type": "theme", "layer": "C", "layer_label": LAYER_LABELS["C"],
            "name": v["name"], "group_label": "产业主题", "value_text": v.get("value_text") or "数据不足",
            "raw_value": ret, "raw_unit": "%", "score": (round(v["trend_score"] * 100, 1) if v.get("trend_score") is not None else None),
            "status": v.get("status") or "数据不足",
            "semantic_dir": (1 if ret and ret > 0.2 else -1 if ret and ret < -0.2 else 0) if ret is not None else None,
            "semantic_dir_label": ("上涨" if ret and ret > 0.2 else "下跌" if ret and ret < -0.2 else "持平") if ret is not None else "数据不足",
            "semantic_strength": min(1.0, abs(ret) / 2.0) if ret is not None else 0.0,
            "direction_label": "主题加权区间涨跌幅（价格表现）",
            "color_key": ("up" if ret and ret > 0.2 else "down" if ret and ret < -0.2 else "flat") if ret is not None else "flat",
            "observation_date": v.get("observation_date") or (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'") or {}).get("m"),
            "reported_date": None, "data_status": "delayed" if v.get("value") is not None else "partial",
            "is_proxy": False, "proxy_description": "", "period": period,
            "sparkline": spark, "spark_kind": "主题综合指数（加权归一化，起点=100）",
            "detail_url": f"/themes/{tid}", "notes": v.get("status_reason") or "",
            "focus_hit": False,
        }
    # 资产标的（含逻辑层归属：fx_dxy / risk_vixy 归宏观驱动层）
    layer_a_inst = {"fx_dxy", "risk_vixy"}
    inst_all = {i["instrument_id"]: i for i in v2_service.all_instruments()}
    for t, iid in MACRO_KEYS + ASSET_KEYS:
        if t != "instrument" or iid in nodes:
            continue
        inst = inst_all.get(iid)
        s = snap.get(iid)
        if not inst or not s:
            continue
        p = (s.get("periods") or {}).get(period) or {}
        raw = p.get("raw_change")
        itype = inst.get("indicator_type") or "price"
        sem, sem_label, strength = _sem_from_raw(itype, raw)
        if iid == "risk_vixy":
            # 波动率代理：原始涨跌→语义方向（上行=风险情绪走弱）
            sem, sem_label, strength = _sem_from_raw("volatility", raw)
            color_key = "warn" if (raw is not None and raw > 0.2) else "neutral"
        elif itype == "yield":
            color_key = "neutral"
        else:
            color_key = ("up" if raw and raw > 0.05 else "down" if raw and raw < -0.05 else "flat") if raw is not None else "flat"
        layer = "A" if iid in layer_a_inst else "B"
        key = _key("instrument", iid)
        nodes[key] = {
            "key": key, "id": iid, "entity_type": "instrument", "layer": layer, "layer_label": LAYER_LABELS[layer],
            "name": inst["name"], "group_label": "资产标的",
            "value_text": p.get("raw_text") or "数据不足", "raw_value": raw, "raw_unit": p.get("raw_unit"),
            "score": p.get("score"), "status": p.get("status") or "数据不足",
            "semantic_dir": sem, "semantic_dir_label": sem_label, "semantic_strength": round(strength, 3),
            "direction_label": ("收益率变动（bp），语义方向按债券价格方向取反" if itype == "yield"
                                else "波动率代理涨跌（%），语义方向按风险情绪取反" if itype == "volatility"
                                else "价格涨跌（%）"),
            "color_key": color_key, "observation_date": s.get("last_date"), "reported_date": None,
            "data_status": "delayed" if (s.get("bars_count") or 0) > 0 else "pending",
            "is_proxy": ("代理" in (inst.get("notes") or "")) or itype == "volatility" or iid in ("cr_us_hyg", "fx_dxy"),
            "proxy_description": inst.get("notes") or ("VIXY=VIX 短期期货 ETF 代理" if iid == "risk_vixy" else ""),
            "period": period, "sparkline": spark_inst.get(iid, []), "spark_kind": ("收益率(%)" if itype == "yield" else "收盘价/指数"),
            "detail_url": f"/asset-radar/instruments/{iid}", "notes": inst.get("interpretation_rule") or "",
            "asset_class_id": inst.get("asset_class_id"), "region": inst.get("region"),
            "indicator_type": itype, "focus_hit": False,
        }
    # 宏观指标层
    for t, iid in MACRO_KEYS:
        if t != "macro":
            continue
        v = macro_views.get(iid)
        if not v:
            continue
        sem, sem_label, strength = _sem_from_macro(v)
        key = _key("macro", iid)
        nodes[key] = {
            "key": key, "id": iid, "entity_type": "macro", "layer": "A", "layer_label": LAYER_LABELS["A"],
            "name": v["name"], "group_label": "宏观指标",
            "value_text": v.get("value_text") or "数据不足", "raw_value": v.get("value"), "raw_unit": v.get("unit"),
            "score": None, "status": v.get("trend_text") or ("数据充足" if v.get("has_data") else "暂无数据"),
            "semantic_dir": sem, "semantic_dir_label": sem_label, "semantic_strength": round(strength, 3),
            "direction_label": "低频宏观指标：语义方向基于最新报告期较上期变化（不代表实时）",
            "color_key": "neutral" if v.get("has_data") else "flat",
            "observation_date": v.get("reference_period"), "reported_date": v.get("report_date"),
            "data_status": "delayed" if v.get("has_data") else "pending",
            "is_proxy": False, "proxy_description": "", "period": period,
            "sparkline": [{"date": h["reference_period"] or h["date"], "value": h["value"]} for h in (v.get("history") or [])][-30:],
            "spark_kind": f"统计期序列（{v.get('frequency_label')}，{v.get('unit') or '无单位'}）",
            "detail_url": "/asset-radar", "notes": v.get("interpretation_rule") or "",
            "frequency": v.get("frequency"), "frequency_label": v.get("frequency_label"),
            "reference_period": v.get("reference_period"), "reported_date": v.get("report_date"),
            "publish_date_note": v.get("publish_date_note") or "", "revision_status": v.get("revision_status") or "",
            "focus_hit": False,
        }
    return nodes


def _edge_state(a: dict, b: dict, expected_sign: int = 1) -> tuple[str, str]:
    if a.get("semantic_dir") is None or b.get("semantic_dir") is None:
        return "insufficient", "数据不足"
    sa, sb = float(a.get("semantic_strength") or 0), float(b.get("semantic_strength") or 0)
    da, db_ = a.get("semantic_dir") or 0, b.get("semantic_dir") or 0
    if sa < 0.25 or sb < 0.25:
        return "unclear", "关系不明显"
    same = (da == db_) if expected_sign >= 0 else (da == -db_)
    # same=True 表示当前相对方向与关系假设/历史相关系数符号一致
    strong = sa >= 0.8 and sb >= 0.8
    if same:
        return "sync", "同向变化"
    if strong:
        return "check", "待核查"
    return "opposite", "反向变化"


def get_layered_network(period: str = "1W", theme: str | None = None, class_id: str | None = None,
                        region: str | None = None, relation_type: str | None = None,
                        min_strength: float = 0.0, as_of: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    try:
        min_strength = max(0.0, min(1.0, float(min_strength)))
    except Exception:  # noqa: BLE001
        min_strength = 0.0
    snap = v2_service.instrument_snapshot(as_of)
    views, _, _ = overview_service._theme_views(period, as_of)
    theme_views = {v["id"]: v for v in views}
    macro = v2_service.get_macro_overview(None, period, as_of)
    macro_views = {ind["indicator_id"]: ind for d in macro["domains"] for ind in d["indicators"]}
    inst_ids = [iid for t, iid in MACRO_KEYS + ASSET_KEYS if t == "instrument"]
    spark_inst = _spark_instruments(snap, inst_ids, as_of)
    nodes = _build_nodes(period, snap, theme_views, macro_views,
                         {"maps": market_service.get_maps(as_of)}, spark_inst)
    if as_of:
        for _n in nodes.values():
            _sp = _n.get("sparkline") or []
            _n["sparkline"] = [x for x in _sp if not (isinstance(x.get("date"), str) and len(x.get("date")) == 10 and x["date"] > as_of)]
    keys = set(nodes.keys())

    # 聚焦命中：筛选主题/资产大类/地区
    focus_active = False
    focus_reason = []
    seed_rels = db.query("SELECT * FROM entity_relation WHERE relation_group='structural' ORDER BY relation_id")
    theme_name = (theme_views.get(theme) or {}).get("name") if theme else None
    if theme and theme not in ("all", "全部"):
        focus_active = True
        focus_reason.append(f"产业主题：{theme_name or theme}")
        tk = _key("theme", theme)
        if tk in keys:
            nodes[tk]["focus_hit"] = True
        for r in seed_rels:
            a, b = _key(r["source_type"], r["source_id"]), _key(r["target_type"], r["target_id"])
            if a == tk and b in keys:
                nodes[b]["focus_hit"] = True
            if b == tk and a in keys:
                nodes[a]["focus_hit"] = True
    if class_id and class_id not in ("all", "全部"):
        focus_active = True
        cls = next((c for c in v2_service.asset_classes() if c["asset_class_id"] == class_id), None)
        focus_reason.append(f"资产大类：{(cls or {}).get('name') or class_id}")
        for k, n in nodes.items():
            if n["entity_type"] == "instrument" and n.get("asset_class_id") == class_id:
                n["focus_hit"] = True
    if region and region not in ("all", "全部"):
        focus_active = True
        focus_reason.append(f"地区：{region}")
        for k, n in nodes.items():
            if n["entity_type"] == "instrument" and n.get("region") == region:
                n["focus_hit"] = True
    focus_keys = {k for k, n in nodes.items() if n["focus_hit"]}

    series_cache: dict = {}
    try:
        series_cache = network_service.build_return_series(as_of)
    except Exception:  # noqa: BLE001
        series_cache = {}

    def empirical_of(ka: str, kb: str):
        sa, sb = series_cache.get(ka), series_cache.get(kb)
        if not sa or not sb:
            return {"available": False, "note": "至少一端为低频宏观数据或样本不足，不做统计验证（仅结构性关系假设）",
                    "pearson_r": None, "sample_size": None, "window": 120, "updated_at": None, "support": "未验证（结构性假设）"}
        c = network_service._corr(sa, sb, 120)
        if not c:
            return {"available": False, "note": "共同样本不足（< max(20, 窗口×0.5)），不做统计验证",
                    "pearson_r": None, "sample_size": None, "window": 120, "updated_at": None, "support": "样本不足"}
        r = c["r"]
        if r >= 0.25:
            support = f"统计验证：同向相关 r={r:+.2f}（样本 {c['sample_size']}，截至 {c['updated_at']}）"
        elif r <= -0.25:
            support = f"统计验证：反向相关 r={r:+.2f}（样本 {c['sample_size']}，截至 {c['updated_at']}）"
        else:
            support = f"统计验证：弱相关 |r|<0.25（r={r:+.2f}，样本 {c['sample_size']}，截至 {c['updated_at']}）"
        return {"available": True, "pearson_r": r, "sample_size": c["sample_size"], "window": 120,
                "common_start": c["common_start"], "common_end": c["common_end"], "updated_at": c["updated_at"],
                "support": support}

    rel_filter = relation_type if relation_type and relation_type not in ("all", "全部") else None
    edges: list[dict] = []
    for r in seed_rels:
        if rel_filter and rel_filter not in ("structural", r["relation_type"]) and rel_filter != "all":
            continue
        a_key, b_key = _key(r["source_type"], r["source_id"]), _key(r["target_type"], r["target_id"])
        if a_key not in keys or b_key not in keys:
            continue
        strength = float(r.get("strength") or 0)
        if strength < min_strength:
            continue
        if focus_active and focus_keys and a_key not in focus_keys and b_key not in focus_keys:
            continue
        a, b = nodes[a_key], nodes[b_key]
        state_key, state_label = _edge_state(a, b, expected_sign=1)
        emp = empirical_of(a_key, b_key)
        edges.append({
            "id": r["relation_id"], "source": a_key, "target": b_key,
            "source_name": a["name"], "target_name": b["name"],
            "relation_type": r["relation_type"],
            "relation_type_label": v2_service.REL_TYPE_LABELS.get(r["relation_type"], r["relation_type"]),
            "relation_group": "structural",
            "relation_basis": "结构性关系假设（人工维护的产业知识/市场逻辑，未做因果验证）",
            "relation_label": r.get("label") or "",
            "definition": f"{r.get('label') or ''}" + (f"（{r.get('note')}）" if r.get("note") else ""),
            "direction_expected": "未预设符号；按当前各端语义方向比较是否同向/反向",
            "empirical_support": bool(emp.get("available")),
            "empirical": emp,
            "state_key": state_key, "state_label": state_label,
            "observation": f"{a['name']}：{a['value_text']}（{a['semantic_dir_label']}） vs {b['name']}：{b['value_text']}（{b['semantic_dir_label']}）",
            "period": period, "strength": strength,
            "updated_at": r.get("updated_at") or "", "relation_source": "manual_seed",
            "is_divergence_candidate": state_key == "check",
            "detail_links": [{"name": a["name"], "url": a["detail_url"]}, {"name": b["name"], "url": b["detail_url"]}],
            "edge_style": "structural_solid",
        })

    # 默认视图裁剪：仅保留最重要的结构性关系（最多 24 条，待核查优先），避免拥挤
    if not focus_active and not rel_filter and len(edges) > 24:
        edges.sort(key=lambda e: (0 if e["is_divergence_candidate"] else 1, -float(e.get("strength") or 0), e["id"]))
        edges = edges[:24]

    # 统计相关补充边（仅结构性候选节点之间、非结构性关系的强相关，|r|>=0.6）
    if not rel_filter or rel_filter in ("all", "statistical"):
        if rel_filter == "statistical":
            edges = [e for e in edges if e["relation_group"] == "statistical"]
        structural_pairs = {tuple(sorted((e["source"], e["target"]))) for e in edges}
        seed_pairs = {tuple(sorted((_key(r["source_type"], r["source_id"]), _key(r["target_type"], r["target_id"]))))
                      for r in seed_rels}
        node_keys = [k for k in keys if k in series_cache]
        cand = []
        for i in range(len(node_keys)):
            for j in range(i + 1, len(node_keys)):
                ka, kb = node_keys[i], node_keys[j]
                pair = tuple(sorted((ka, kb)))
                if pair in seed_pairs:
                    continue
                if focus_active and focus_keys and ka not in focus_keys and kb not in focus_keys:
                    continue
                c = network_service._corr(series_cache[ka], series_cache[kb], 120)
                if not c or abs(c["r"]) < 0.6 or c["sample_size"] < 40:
                    continue
                cand.append((ka, kb, c))
        cand.sort(key=lambda x: abs(x[2]["r"]), reverse=True)
        for ka, kb, c in cand[:6]:
            a, b = nodes[ka], nodes[kb]
            r = c["r"]
            expected = 1 if r > 0 else -1
            state_key, state_label = _edge_state(a, b, expected_sign=expected)
            emp = {"available": True, "pearson_r": r, "sample_size": c["sample_size"], "window": 120,
                   "common_start": c["common_start"], "common_end": c["common_end"], "updated_at": c["updated_at"],
                   "support": f"统计相关 r={r:+.2f}（样本 {c['sample_size']}，截至 {c['updated_at']}）"}
            edges.append({
                "id": f"stat:{ka}:{kb}", "source": ka, "target": kb,
                "source_name": a["name"], "target_name": b["name"],
                "relation_type": "statistical", "relation_type_label": "统计相关",
                "relation_group": "statistical",
                "relation_basis": "历史统计相关（Pearson 相关系数，仅统计关联，不代表因果关系）",
                "relation_label": f"{'正' if r > 0 else '负'}相关 r={r:+.2f}",
                "definition": f"基于日收益/日变化的 Pearson r={r:+.2f}，窗口近120共同交易日，样本 {c['sample_size']}；统计相关不等于因果。",
                "direction_expected": f"历史统计方向：{'同向' if r > 0 else '反向'}（r={r:+.2f}）",
                "empirical_support": True, "empirical": emp,
                "state_key": state_key, "state_label": state_label,
                "observation": f"{a['name']}：{a['value_text']}（{a['semantic_dir_label']}） vs {b['name']}：{b['value_text']}（{b['semantic_dir_label']}）",
                "period": period, "strength": round(abs(r), 3), "updated_at": c["updated_at"],
                "relation_source": "statistical_computation",
                "is_divergence_candidate": state_key == "check",
                "detail_links": [{"name": a["name"], "url": a["detail_url"]}, {"name": b["name"], "url": b["detail_url"]}],
                "edge_style": "statistical_dashed",
            })
    # 节点关系计数
    deg: dict[str, int] = {}
    for e in edges:
        deg[e["source"]] = deg.get(e["source"], 0) + 1
        deg[e["target"]] = deg.get(e["target"], 0) + 1
    node_list = []
    for k in sorted(nodes.keys(), key=lambda x: (nodes[x]["layer"], nodes[x]["name"])):
        n = nodes[k]
        n = {**n, "relation_count": deg.get(k, 0)}
        if focus_active:
            n["dimmed"] = not n["focus_hit"]
        else:
            n["dimmed"] = False
        node_list.append(n)
    type_counts: dict = {}
    for n in node_list:
        type_counts[n["layer"]] = type_counts.get(n["layer"], 0) + 1
    return {
        "period": period, "as_of": as_of or None, "nodes": node_list, "edges": edges,
        "layer_defs": [
            {"id": "A", "name": LAYER_LABELS["A"], "desc": "利率与收益率曲线、美元、流动性、通胀、增长/PMI、波动率与风险情绪（含低频宏观，标注统计期）"},
            {"id": "B", "name": LAYER_LABELS["B"], "desc": "国债收益率、股票 ETF、信用债、外汇、贵金属、能源、工业金属、加密资产"},
            {"id": "C", "name": LAYER_LABELS["C"], "desc": "重点产业主题（AI 链、新能源、贵金属、能源、工业金属、金融地产等 12 个核心主题）"},
        ],
        "counts": {"nodes": len(node_list), "by_layer": type_counts, "edges": len(edges),
                   "structural": sum(1 for e in edges if e["relation_group"] == "structural"),
                   "statistical": sum(1 for e in edges if e["relation_group"] == "statistical"),
                   "divergence_candidates": sum(1 for e in edges if e["is_divergence_candidate"])},
        "filters": {"theme": theme or None, "class_id": class_id or None, "region": region or None,
                    "relation_type": rel_filter or "all", "min_strength": min_strength},
        "focus": {"active": focus_active, "reasons": focus_reason, "hit_keys": sorted(focus_keys)},
        "legend": {
            "layers": [{"id": "A", "name": "宏观驱动层"}, {"id": "B", "name": "资产表现层"}, {"id": "C", "name": "产业主题层"}],
            "edge_style": "蓝色实线=结构性关系假设（人工维护，按当前语义方向判同向/反向/待核查）；橙色虚线=统计相关（|r|≥0.6，仅统计关联，非因果）",
            "edge_width": "线宽 = 关系强度（结构性 0~1）或 |Pearson r|（统计相关）",
            "node_color": "节点颜色：红=价格上涨（语义偏强）/ 绿=下跌（语义偏弱，限价格类）；橙色=风险升温/待核查；蓝灰=利率、流动性、宏观等非价格方向；灰=数据不足",
            "node_size": "节点大小相同（不暗示规模）；数字角标=关联数量",
        },
        "notes": {
            "structural_vs_statistical": "结构性关系来自人工维护的产业知识/市场逻辑配置，属于“结构性关系假设”，未做因果验证；统计相关来自历史日收益/日变化计算，仅表示统计关联，不代表因果关系。",
            "semantic_conversion": "比较前已做指标语义转换：国债收益率上行→债券价格方向为负；VIXY 上行→风险情绪走弱；宏观低频指标按最新报告期较上期变化判断方向（非实时）。",
            "empirical_note": "结构性边附带的统计验证基于近 120 个共同交易日 Pearson r；宏观低频端点无日线序列时不计算（如实标注未验证）；|r|<0.25 标为弱相关。",
            "state_rules": "同向变化=两端语义方向一致且幅度足够；反向变化=方向相反但未达强阈值；待核查=方向相反且两端强度均≥0.8（或统计相关边与历史符号冲突且较强）；关系不明显=至少一端幅度不足；数据不足=至少一端缺失。",
            "default_scope": "默认展示 6 个宏观核心节点 + 12 个主要资产节点 + 12 个重点产业节点与主要关系，避免全量“毛线球”；顶部筛选（主题/大类/地区）会聚焦相关节点及直接关联边。",
        },
        "method_version": "layered_network_v1",
    }


# ---------------- 模块七：异常与背离观察中心 ----------------

def _cum_series(series_map: dict, key: str, common_dates: list[str]) -> list[float] | None:
    s = series_map.get(key)
    if not s:
        return None
    m = dict(zip(s["dates"], s["values"]))
    cur = 100.0
    out = []
    for d in common_dates:
        if d not in m:
            return None
        cur *= (1.0 + float(m[d]) / 100.0)
        out.append(round(cur, 2))
    return out


def _pair_chart(entities: list[dict], series_cache: dict) -> dict | None:
    if len(entities) != 2:
        return None
    keys = [f"{e.get('type')}:{e.get('id')}" for e in entities]
    sa, sb = series_cache.get(keys[0]), series_cache.get(keys[1])
    if not sa or not sb:
        return None
    if sa.get("unit") != "%" or sb.get("unit") != "%":
        return {"available": False, "note": "含收益率(bp)端点，不做归一化双线图，仅以对照条展示原始单位变化"}
    common = sorted(set(sa["dates"]) & set(sb["dates"]))[-20:]
    if len(common) < 5:
        return {"available": False, "note": "共同交易日不足（<5），不绘制双线小图"}
    ca, cb = _cum_series(series_cache, keys[0], common), _cum_series(series_cache, keys[1], common)
    if not ca or not cb:
        return {"available": False, "note": "序列对齐失败"}
    return {"available": True, "dates": common,
            "a": ca, "b": cb, "a_name": entities[0]["name"], "b_name": entities[1]["name"],
            "note": "近 %d 个共同交易日累计走势（起点=100，按日收益率累乘）；仅展示两端同期相对走势。" % len(common)}


def _short_term_div(entities: list[dict], snap: dict, maps_cache: dict, rules: dict) -> bool:
    if len(entities) != 2:
        return False
    rev = float(rules.get("reversal_min_abs_value", 1.0))
    vals = []
    for e in entities:
        t, eid = e.get("type"), e.get("id")
        if t == "theme":
            if "maps" not in maps_cache:
                maps_cache["maps"] = market_service.get_maps()
            _, _, theme_map, _ = maps_cache["maps"]
            r1 = ((theme_map.get((eid, "1M")) or {}).get("metrics") or {}).get("return_rate")
            r3 = ((theme_map.get((eid, "3M")) or {}).get("metrics") or {}).get("return_rate")
        elif t == "instrument":
            inst = snap.get(eid) or {}
            p1 = (inst.get("periods") or {}).get("1M") or {}
            p3 = (inst.get("periods") or {}).get("3M") or {}
            r1, r3 = p1.get("raw_change"), p3.get("raw_change")
            if inst.get("indicator_type") == "yield":
                r1 = None if r1 is None else -r1
                r3 = None if r3 is None else -r3
        else:
            vals.append(None)
            continue
        vals.append((r1, r3))
    if len(vals) != 2 or any(v is None for v in vals):
        return False
    (a1, a3), (b1, b3) = vals
    if None in (a1, a3, b1, b3):
        return False
    # 任一端 1M/3M 反向且幅度达到阈值（短期背离）
    return ((a1 * a3 < 0 and abs(a1) >= rev and abs(a3) >= rev) or
            (b1 * b3 < 0 and abs(b1) >= rev and abs(b3) >= rev))


def get_divergence_center(period: str = "1W", theme: str | None = None, region: str | None = None,
                          as_of: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    rules = indicator_service.load_rules()
    abn = float(rules.get("abnormal_abs_z", 2.5))
    snap = v2_service.instrument_snapshot(as_of)
    views, anomalies, _ = overview_service._theme_views(period, as_of)
    theme_name = {v["id"]: v["name"] for v in views}
    div = overview_service.get_divergences(period, as_of, limit=24)
    series_cache = {}
    try:
        series_cache = network_service.build_return_series(as_of)
    except Exception:  # noqa: BLE001
        series_cache = {}
    theme_f = theme if theme and theme not in ("all", "全部") else None
    region_f = region if region and region not in ("all", "全部") else None
    maps_cache: dict = {"maps": market_service.get_maps(as_of)}
    if as_of:
        latest_mkt = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d' AND timestamp<=?", (as_of,)) or {}).get("m") or as_of
    else:
        latest_mkt = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'") or {}).get("m") or ""

    def keep(entities: list[dict], text: str = "") -> bool:
        if theme_f:
            hit = any(e.get("type") == "theme" and e.get("id") == theme_f for e in entities)
            if not hit and theme_name.get(theme_f) and theme_name[theme_f] in (text or ""):
                hit = True
            # 主题商品/资产关联事件：若事件涉及该主题关联的资产？简单按主题实体或名称命中
            if not hit:
                return False
        if region_f:
            hit = False
            for e in entities:
                if e.get("type") == "instrument":
                    inst = next((i for i in v2_service.radar_instruments() if i["instrument_id"] == e.get("id")), None)
                    if inst and inst.get("region") == region_f:
                        hit = True
                if e.get("type") == "asset_class" and e.get("id") == "A01":
                    hit = True
            if not hit:
                return False
        return True

    events: list[dict] = []
    for i, e in enumerate(div["events"]):
        ents = [{"type": x.get("type"), "id": x.get("id"), "name": x.get("name"), "detail_url": x.get("detail_url")} for x in e.get("entities", [])]
        if not keep(ents, e.get("title", "")):
            continue
        level = "重要" if e.get("severity") == "high" else "关注"
        level_key = "high" if level == "重要" else "medium"
        pair_chart = _pair_chart(ents, series_cache) if e["type"] == "关联背离" else None
        short = _short_term_div(ents, snap, maps_cache, rules) if e["type"] == "关联背离" else False
        ent_names = "、".join(x["name"] for x in ents)
        proxy_hit = any(("VIXY" in (x["name"] or "")) or ("SPY" in (x["name"] or "")) or (x.get("type") == "instrument") for x in ents)
        ev_nums = [ev for ev in (e.get("evidence") or []) if ev.get("num") is not None]
        pct_nums = [ev for ev in ev_nums if ev.get("unit") == "%" and not ev.get("denom")]
        delta_val = round(abs(float(pct_nums[0]["num"]) - float(pct_nums[1]["num"])), 2) if len(pct_nums) >= 2 else None
        events.append({
            "id": e["id"], "source": "divergence", "type": e["type"], "level": level, "level_key": level_key,
            "title": e["title"], "description": e.get("description") or e.get("trigger") or "",
            "trigger": e.get("trigger") or e.get("description") or "",
            "period": period, "entities": ents, "entity_names": ent_names,
            "evidence": e.get("evidence") or [], "numeric_evidence": ev_nums,
            "numeric_note": "对照条仅绘制单位为 % 的原始变化（同尺度）；计数（如 3/4）与 Z-score 以标签展示，不与 % 混用同一尺度",
            "delta": delta_val,
            "hint": e.get("hint") or "", "short_term_divergence": short,
            "pair_chart": pair_chart,
            "credibility": "公开延迟源 · 统计规则触发" + (" · 含价格/ETF 代理" if proxy_hit else ""),
            "detected_date": latest_mkt,
            "detail_links": [{"name": x["name"], "url": x.get("detail_url") or "/network"} for x in ents],
            "rule_ref": "背离阈值：周期=%s，配对阈值=%s%%，主题广度阈值=%s，区域极差=%s%%，VIXY阈值=%s%%，风险资产阈值=%s%%" % (
                period, div["thresholds"]["pair"], div["thresholds"]["theme"], div["thresholds"]["region"],
                div["thresholds"]["vixy"], div["thresholds"]["risk"]),
        })
    # 异常波动事件
    for a in anomalies[:12]:
        ents = [{"type": "product", "id": a["product_id"], "name": a["product_name"], "detail_url": a["detail_url"]},
                {"type": "theme", "id": a.get("theme_id"), "name": a.get("theme_name"), "detail_url": f"/themes/{a.get('theme_id')}"}]
        if not keep(ents, f"{a['product_name']} {a.get('theme_name')}"):
            continue
        z = abs(float(a["z_score"]))
        level, level_key = ("重要", "high") if z >= 3.0 else ("关注", "medium")
        ev = [{"label": "区间涨跌", "value": a.get("return_text") or "—", "num": a.get("return_rate"), "unit": "%"},
              {"label": "Z-score", "value": f"{a['z_score']:+.2f}", "num": a["z_score"], "unit": "z"}]
        events.append({
            "id": f"A:{a['product_id']}", "source": "anomaly", "type": "异常波动", "level": level, "level_key": level_key,
            "title": f"{a['product_name']} 异常波动（|Z|={z:.2f}）",
            "description": a.get("reason") or f"|Z| ≥ {abn:.1f}", "trigger": a.get("trigger") or f"|Z| ≥ {abn:.1f}",
            "period": period, "entities": ents, "entity_names": a["product_name"] + f"（{a.get('theme_name', '')}）",
            "evidence": ev, "numeric_evidence": [x for x in ev if x.get("num") is not None],
            "numeric_note": "Z-score 为相对自身近 250 期同口径波动的标准分；区间涨跌单位 %",
            "delta": None, "hint": "统计异常仅表示偏离自身历史波动，不等同于因果事件，也不预示后续方向。",
            "short_term_divergence": False, "pair_chart": None,
            "credibility": "公开延迟源 · 统计规则触发", "detected_date": a.get("last_date") or latest_mkt,
            "detail_links": [{"name": a["product_name"], "url": a["detail_url"]}],
            "rule_ref": f"异常阈值：|Z| ≥ {abn:.1f}（Z≥3.0 记“重要”，其余“关注”）",
        })
    rank = {"high": 0, "medium": 1, "info": 2}
    events.sort(key=lambda x: (rank.get(x["level_key"], 9), 0 if x["source"] == "divergence" else 1, x["id"]))
    return {
        "period": period, "as_of": as_of or None, "events": events, "total": len(events),
        "counts": {"high": sum(1 for x in events if x["level_key"] == "high"),
                   "medium": sum(1 for x in events if x["level_key"] == "medium"),
                   "info": sum(1 for x in events if x["level_key"] == "info"),
                   "divergence": sum(1 for x in events if x["source"] == "divergence"),
                   "anomaly": sum(1 for x in events if x["source"] == "anomaly")},
        "levels": [
            {"key": "high", "label": "重要", "rule": "背离严重度=high（产业内部背离/跨区域分化）或 |Z| ≥ 3.0"},
            {"key": "medium", "label": "关注", "rule": "关联背离、风险-资产背离，或 2.5 ≤ |Z| < 3.0"},
            {"key": "info", "label": "提示", "rule": "预留轻量提示等级；当前规则未触发时显示“关注/重要”"},
        ],
        "rules": {
            "method_version": "divergence_center_v1",
            "thresholds": dict(div["thresholds"], abnormal_abs_z=abn, reversal_min_abs_value=float(rules.get("reversal_min_abs_value", 1.0))),
            "generated_from": div["generated_from"],
            "price_flow_note": div["price_flow_note"],
            "level_note": "等级仅表示规则触发强度，不代表事件一定会继续发展；不构成因果判断或投资建议。",
        },
        "filters": {"theme": theme_f, "region": region_f},
    }
