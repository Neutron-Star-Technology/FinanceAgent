# -*- coding: utf-8 -*-
"""全球总览与背离检测服务：状态卡片、强弱榜、背离（触发条件+证据）、事件与资金流可用性说明。"""
from __future__ import annotations

from .. import config, db
from ..utils import exchange_region_name
from . import market_service, network_service, v2_service


def _theme_views(period: str, as_of: str | None = None, market: str = "cn") -> tuple[list[dict], list[dict], dict]:
    """返回 (theme_views, product_anomalies, theme_map)。产业观察默认中国市场，不再使用全球综合口径。"""
    products, ind_map, theme_map, mode = market_service.get_maps(as_of)
    rules = market_service.indicator_service.load_rules()
    weights = market_service.indicator_service.get_weights_by_theme()
    abn = float(rules.get("abnormal_abs_z", 2.5))
    themes = db.query("SELECT * FROM theme WHERE theme_level=1 AND enabled=1 ORDER BY display_order")
    tname = {t["theme_id"]: t["theme_name"] for t in themes}
    views = []
    for t in themes:
        tid = t["theme_id"]
        core_all = [p for p in products if p["theme_id"] == tid
                    and p.get("product_tier", "core_default") == "core_default"]
        core = market_service.filter_market(core_all, market)
        agg = market_service.indicator_service.aggregate_products(
            core, weights.get(tid, {}), ind_map, rules).get(period, {})
        val = (agg.get("metrics") or {}).get("return_rate")
        cov = (agg.get("coverage") or {}).get("return_rate", 0.0)
        rets = []
        for p in core:
            r = (ind_map.get((p["product_id"], period)) or {}).get("return_rate")
            if r is not None:
                rets.append({"product_id": p["product_id"], "product_name": p["product_name"], "return_rate": r})
        views.append({
            "type": "theme", "id": tid, "name": t["theme_name"], "value": val,
            "value_text": (f"{val:+.2f}%" if val is not None else "数据不足"),
            "status": agg.get("status") or "数据不足",
            "status_reason": agg.get("status_reason") or "",
            "trend_score": agg.get("trend_score"), "coverage": round(float(cov or 0.0), 4),
            "product_count": agg.get("product_count", len(core)), "core_returns": rets,
            "detail_url": f"/themes/{tid}",
        })
    anomalies = []
    for p in products:
        if exchange_region_name(p.get("exchange")) not in ("cn", "us"):
            continue
        pid = p["product_id"]
        row = ind_map.get((pid, period)) or {}
        z = row.get("z_score")
        if z is not None and abs(z) >= abn:
            anomalies.append({
                "type": "anomaly", "product_id": pid, "product_name": p["product_name"],
                "theme_id": p.get("theme_id"), "theme_name": tname.get(p.get("theme_id"), ""),
                "z_score": round(float(z), 2), "return_rate": row.get("return_rate"),
                "return_text": (f"{row['return_rate']:+.2f}%" if row.get("return_rate") is not None else None),
                "trigger": f"|Z| = {abs(float(z)):.2f} ≥ {abn:.1f}",
                "reason": f"该观察周期{period}收益偏离自身近 250 期同口径波动，属统计异常，不等同于因果事件。",
                "detail_url": f"/products/{pid}",
            })
    anomalies.sort(key=lambda x: abs(x["z_score"]), reverse=True)
    return views, anomalies, theme_map


def _thresholds(period: str) -> dict:
    if period in ("1D", "1W"):
        return {"pair": 0.6, "theme": 0.3, "region": 3.0, "vixy": 2.0, "risk": 0.3, "breadth": 0.67}
    return {"pair": 1.0, "theme": 0.5, "region": 5.0, "vixy": 3.0, "risk": 0.5, "breadth": 0.67}


def _inst(snap: dict, iid: str, period: str) -> dict:
    inst = snap.get(iid) or {}
    p = (inst.get("periods") or {}).get(period) or {}
    return {"inst": inst, "p": p, "raw": p.get("raw_change"), "score": p.get("score"),
            "raw_text": p.get("raw_text"), "last_date": inst.get("last_date")}


def get_divergences(period: str = "1W", as_of: str | None = None, limit: int = 12) -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    th = _thresholds(period)
    snap = v2_service.instrument_snapshot(as_of)
    views, anomalies, _ = _theme_views(period, as_of)
    tv = {v["id"]: v for v in views}
    events: list[dict] = []

    def add(etype: str, title: str, desc: str, evidence: list[dict], hint: str,
            entities: list[dict], severity: str = "medium"):
        events.append({
            "id": f"D{len(events) + 1:02d}", "type": etype, "title": title, "description": desc,
            "evidence": evidence, "trigger": desc, "hint": hint, "entities": entities,
            "severity": severity, "period": period,
        })

    # 1) 产业内部背离：主题加权方向 vs 核心产品广度
    for v in views:
        rets = v["core_returns"]
        if v["value"] is None or len(rets) < 3:
            continue
        n = len(rets)
        neg = sum(1 for r in rets if r["return_rate"] < 0)
        pos = n - neg
        if v["value"] >= th["theme"] and neg / n >= th["breadth"]:
            worst = min(rets, key=lambda r: r["return_rate"])
            add("产业内部背离", f"{v['name']}：主题上涨但多数核心产品下跌",
                f"主题加权收益 {v['value']:+.2f}%，但 {neg}/{n} 只核心产品下跌（下跌占比 {neg / n:.0%}）",
                [{"label": "主题加权收益", "value": f"{v['value']:+.2f}%", "num": round(v["value"], 2), "unit": "%"},
                 {"label": "核心产品下跌数", "value": f"{neg}/{n}", "num": neg, "denom": n, "unit": "只"},
                 {"label": "跌幅最大产品", "value": f"{worst['product_name']} {worst['return_rate']:+.2f}%",
                  "num": round(worst["return_rate"], 2), "unit": "%"}],
                "主题加权受少数高权重产品驱动、内部广度偏弱；建议展开二级分类与核心产品核对。",
                [{"type": "theme", "id": v["id"], "name": v["name"],
                  "detail_url": f"/themes/{v['id']}"}], "high")
        elif v["value"] <= -th["theme"] and pos / n >= th["breadth"]:
            best = max(rets, key=lambda r: r["return_rate"])
            add("产业内部背离", f"{v['name']}：主题下跌但多数核心产品上涨",
                f"主题加权收益 {v['value']:+.2f}%，但 {pos}/{n} 只核心产品上涨（上涨占比 {pos / n:.0%}）",
                [{"label": "主题加权收益", "value": f"{v['value']:+.2f}%", "num": round(v["value"], 2), "unit": "%"},
                 {"label": "核心产品上涨数", "value": f"{pos}/{n}", "num": pos, "denom": n, "unit": "只"},
                 {"label": "涨幅最大产品", "value": f"{best['product_name']} {best['return_rate']:+.2f}%",
                  "num": round(best["return_rate"], 2), "unit": "%"}],
                "主题加权被少数高权重产品拖累、内部多数产品走强；建议核对权重结构与核心产品表现。",
                [{"type": "theme", "id": v["id"], "name": v["name"],
                  "detail_url": f"/themes/{v['id']}"}], "high")

    # 2) 结构性关联背离（主题↔主题、主题↔价格型资产）
    rels = db.query("SELECT * FROM entity_relation WHERE relation_group='structural' ORDER BY relation_id")
    seen_pairs: set = set()
    for r in rels:
        st, si, tt, ti = r["source_type"], r["source_id"], r["target_type"], r["target_id"]
        if not (st == "theme" or tt == "theme"):
            continue
        a = b = None
        if st == "theme":
            a = tv.get(si)
        elif st == "instrument":
            x = _inst(snap, si, period)
            if x["inst"].get("indicator_type") == "price" and x["raw"] is not None:
                a = {"id": si, "name": x["inst"]["name"], "value": x["raw"],
                     "type": "instrument", "detail_url": f"/asset-radar/instruments/{si}"}
        if tt == "theme":
            b = tv.get(ti)
        elif tt == "instrument":
            x = _inst(snap, ti, period)
            if x["inst"].get("indicator_type") == "price" and x["raw"] is not None:
                b = {"id": ti, "name": x["inst"]["name"], "value": x["raw"],
                     "type": "instrument", "detail_url": f"/asset-radar/instruments/{ti}"}
        if not a or not b or a.get("value") is None or b.get("value") is None:
            continue
        av, bv = float(a["value"]), float(b["value"])
        if av * bv >= 0:
            continue
        if abs(av) < th["pair"] or abs(bv) < th["pair"]:
            continue
        pkey = tuple(sorted([f"{a.get('type')}:{a['id']}", f"{b.get('type')}:{b['id']}"]))
        if pkey in seen_pairs:
            continue
        seen_pairs.add(pkey)
        rt_label = v2_service.REL_TYPE_LABELS.get(r["relation_type"], r["relation_type"])
        add("关联背离", f"{a['name']} 与 {b['name']} 走势方向相反",
            f"{a['name']} {av:+.2f}% vs {b['name']} {bv:+.2f}%（结构性关系：{rt_label}｜{r.get('label') or ''}）",
            [{"label": a["name"], "value": f"{av:+.2f}%", "num": round(av, 2), "unit": "%"},
             {"label": b["name"], "value": f"{bv:+.2f}%", "num": round(bv, 2), "unit": "%"},
             {"label": "关联类型", "value": f"{rt_label}：{r.get('label') or ''}"}],
            "结构性关联出现方向背离：可能来自品种自身因素、传导时滞或关系阶段性弱化；仅为统计观察，不构成因果结论。",
            [{"type": a.get("type"), "id": a["id"], "name": a["name"], "detail_url": a.get("detail_url")},
             {"type": b.get("type"), "id": b["id"], "name": b["name"], "detail_url": b.get("detail_url")}])

    # 3) 跨区域股票分化（A01 价格型）
    region_rets: dict[str, list[float]] = {}
    for inst in v2_service.radar_instruments():
        if inst["asset_class_id"] != "A01" or inst.get("indicator_type") != "price":
            continue
        x = _inst(snap, inst["instrument_id"], period)
        if x["raw"] is not None:
            region_rets.setdefault(inst.get("region") or "其他", []).append(float(x["raw"]))
    if len(region_rets) >= 2:
        avgs = {k: (sum(v) / len(v), len(v)) for k, v in region_rets.items()}
        best = max(avgs.items(), key=lambda kv: kv[1][0])
        worst = min(avgs.items(), key=lambda kv: kv[1][0])
        spread = best[1][0] - worst[1][0]
        if spread >= th["region"]:
            dist = sorted(avgs.items(), key=lambda kv: kv[1][0], reverse=True)
            add("跨区域分化", "全球股票市场区域表现分化",
                f"最强 {best[0]} {best[1][0]:+.2f}% vs 最弱 {worst[0]} {worst[1][0]:+.2f}%，区域极差 {spread:.2f} 个百分点",
                [{"label": f"{k}（{v[1]} 只）", "value": f"{v[0]:+.2f}%", "num": round(v[0], 2), "unit": "%"} for k, v in dist],
                "跨市场 ETF 价格涨跌受汇率与交易时段差异影响；用于提示区域分化，不直接给出因果归因。",
                [{"type": "asset_class", "id": "A01", "name": "全球股票", "detail_url": "/dashboard?class=A01"}], "high")

    # 4) 风险-资产背离（VIXY 代理 vs 标普500 ETF）
    vixy = _inst(snap, "risk_vixy", period)
    spy = _inst(snap, "eq_us_spy", period)
    if vixy["raw"] is not None and spy["raw"] is not None:
        vr, sr = float(vixy["raw"]), float(spy["raw"])
        if vr >= th["vixy"] and sr >= th["risk"]:
            add("风险-资产背离", "波动率代理上升但风险资产走强",
                f"VIXY {vr:+.2f}% 上行（风险厌恶升温代理），同期标普500ETF {sr:+.2f}% 上涨",
                [{"label": "VIXY（波动率代理）", "value": f"{vr:+.2f}%", "num": round(vr, 2), "unit": "%"},
                 {"label": "标普500ETF(SPY)", "value": f"{sr:+.2f}%", "num": round(sr, 2), "unit": "%"}],
                "VIXY 为 VIX 短期期货 ETF 代理，存在展期与跟踪偏差；两者同向上升可能反映尾部对冲需求或数据时点差异。",
                [{"type": "instrument", "id": "risk_vixy", "name": "VIXY(VIX短期期货ETF)", "detail_url": "/asset-radar/instruments/risk_vixy"},
                 {"type": "instrument", "id": "eq_us_spy", "name": "标普500ETF-SPDR", "detail_url": "/asset-radar/instruments/eq_us_spy"}])
        elif vr <= -th["vixy"] and sr <= -th["risk"]:
            add("风险-资产背离", "波动率代理回落但风险资产走弱",
                f"VIXY {vr:+.2f}% 回落（风险厌恶缓和代理），同期标普500ETF {sr:+.2f}% 下跌",
                [{"label": "VIXY（波动率代理）", "value": f"{vr:+.2f}%", "num": round(vr, 2), "unit": "%"},
                 {"label": "标普500ETF(SPY)", "value": f"{sr:+.2f}%", "num": round(sr, 2), "unit": "%"}],
                "波动率代理回落但风险资产走弱，可能存在个股/板块拖累或时点差异；VIXY 为代理指标，非 VIX 现货。",
                [{"type": "instrument", "id": "risk_vixy", "name": "VIXY(VIX短期期货ETF)", "detail_url": "/asset-radar/instruments/risk_vixy"},
                 {"type": "instrument", "id": "eq_us_spy", "name": "标普500ETF-SPDR", "detail_url": "/asset-radar/instruments/eq_us_spy"}])

    return {
        "period": period, "generated_from": "基于公开延迟源观测数据的统计规则触发，仅提示待核查的分化/背离，不构成因果判断或投资建议。",
        "thresholds": th, "events": events[:limit], "total": len(events),
        "price_flow_note": "价格-资金流背离：资金流数据不可用，未生成此类事件（不以涨跌或成交额推断资金流）。",
    }


def _avg(vals: list[float]) -> float | None:
    return round(sum(vals) / len(vals), 2) if vals else None


def get_overview(period: str = "1W", as_of: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    snap = v2_service.instrument_snapshot(as_of)
    views, anomalies, _ = _theme_views(period, as_of)
    macro = v2_service.get_macro_overview(None, period, as_of)
    macro_ind: dict[str, dict] = {}
    for d in macro["domains"]:
        for ind in d["indicators"]:
            macro_ind[ind["indicator_id"]] = ind

    def raw(iid: str):
        return _inst(snap, iid, period)["raw"]

    def raw_of_members(pred) -> list[tuple[dict, float]]:
        out = []
        for inst in v2_service.radar_instruments():
            if not pred(inst):
                continue
            v = raw(inst["instrument_id"])
            if v is not None:
                out.append((inst, float(v)))
        return out

    cards = []

    # 1) 股票风险偏好
    stock = raw_of_members(lambda i: i["asset_class_id"] == "A01" and i.get("indicator_type") == "price")
    if stock:
        rets = [v for _, v in stock]
        avg = sum(rets) / len(rets)
        up = sum(1 for v in rets if v > 0)
        breadth = up / len(rets)
        if avg >= 0.3 and breadth >= 0.6:
            state, tone = "风险偏好改善", "up"
        elif avg <= -0.3 and breadth <= 0.4:
            state, tone = "风险偏好走弱", "down"
        elif abs(avg) < 0.15:
            state, tone = "区间震荡", "flat"
        else:
            state, tone = "涨跌分化", "mixed"
        cards.append({
            "key": "equity_risk", "title": "股票风险偏好", "state": state, "tone": tone,
            "summary": f"全球股票平均 {avg:+.2f}%，{up}/{len(rets)} 上涨（{breadth:.0%}）",
            "metrics": [{"label": "平均涨跌", "value": f"{avg:+.2f}%"},
                        {"label": "上涨广度", "value": f"{up}/{len(rets)}"}],
            "caveat": "以全球股票 ETF 价格涨跌为代理，区间原始涨跌幅平均；不等同于资金流向。",
            "link": "/dashboard?class=A01", "link_label": "查看驾驶舱 · 全球股票",
        })
    else:
        cards.append({"key": "equity_risk", "title": "股票风险偏好", "state": "数据不足", "tone": "flat",
                      "summary": "全球股票代理标的缺少可用数据", "metrics": [], "caveat": "公开数据源暂不可用。",
                      "link": "/dashboard?class=A01", "link_label": "查看驾驶舱"})

    # 2) 债券与利率环境
    yu, yc = _inst(snap, "y_us_10", period), _inst(snap, "y_cn_10", period)
    if yu["raw"] is not None and yc["raw"] is not None:
        ur, cr = float(yu["raw"]), float(yc["raw"])
        if ur < -1 and cr < -1:
            state, tone = "利率下行（环境偏松）", "flat"
        elif ur > 1 and cr > 1:
            state, tone = "利率上行（环境偏紧）", "flat"
        else:
            state, tone = "中美利率方向分化/窄幅波动", "flat"
        cards.append({
            "key": "bond_rates", "title": "债券与利率环境", "state": state, "tone": tone,
            "summary": f"美债10Y {ur:+.1f}bp，中债10Y {cr:+.1f}bp（{period}）",
            "metrics": [{"label": "美债10Y变动", "value": f"{ur:+.1f}bp"},
                        {"label": "中债10Y变动", "value": f"{cr:+.1f}bp"},
                        {"label": "美债10Y-2Y", "value": (f"{macro['yield_curve'].get('us_10y2y_bp'):+.1f}bp"
                                                         if macro["yield_curve"].get("us_10y2y_bp") is not None else "—")}],
            "caveat": "收益率为市场利率代理（非政策利率）；原始变化单位 bp；利率方向不直接等同经济强弱或风险偏好。",
            "link": "/asset-radar", "link_label": "查看资金流动性",
        })
    else:
        cards.append({"key": "bond_rates", "title": "债券与利率环境", "state": "数据不足", "tone": "flat",
                      "summary": "国债收益率数据不足", "metrics": [], "caveat": "东财数据中心收益率源暂不可用。",
                      "link": "/dashboard?class=A02", "link_label": "查看驾驶舱 · 国债"})

    # 3) 美元与外汇
    dxy = _inst(snap, "fx_dxy", period)
    if dxy["raw"] is not None:
        dr = float(dxy["raw"])
        state, tone = (("美元走强", "up") if dr > 0.3 else (("美元走弱", "down") if dr < -0.3 else ("美元震荡", "flat")))
        mets = [{"label": "美元指数", "value": f"{dr:+.2f}%"}]
        for iid, label in [("fx_eurusd", "欧元/美元"), ("fx_usdjpy", "美元/日元"), ("fx_usdcnh", "美元/离岸人民币")]:
            r = raw(iid)
            if r is not None:
                mets.append({"label": label, "value": f"{float(r):+.2f}%"})
        cards.append({
            "key": "usd_fx", "title": "美元与外汇", "state": state, "tone": tone,
            "summary": f"美元指数 {dr:+.2f}%（{period}）", "metrics": mets,
            "caveat": "美元指数来自东财行情（公开延迟源）；货币对数值上行表示前一货币相对后一货币走强。",
            "link": "/dashboard?class=A04", "link_label": "查看驾驶舱 · 外汇",
        })
    else:
        cards.append({"key": "usd_fx", "title": "美元与外汇", "state": "数据不足", "tone": "flat",
                      "summary": "美元指数数据不足，可查看主要货币对",
                      "metrics": [], "caveat": "东财行情源偶发不可用；保留已有旧数据。",
                      "link": "/dashboard?class=A04", "link_label": "查看驾驶舱 · 外汇"})

    # 4) 大宗商品
    comm = raw_of_members(lambda i: i["asset_class_id"] in ("A06", "A07", "A08", "A09")
                          and i.get("indicator_type") == "price")
    if comm:
        rets = [v for _, v in comm]
        avg = sum(rets) / len(rets)
        up = sum(1 for v in rets if v > 0)
        breadth = up / len(rets)
        if breadth >= 0.65 and avg > 0.2:
            state, tone = "普涨", "up"
        elif breadth <= 0.35 and avg < -0.2:
            state, tone = "普跌", "down"
        elif abs(avg) < 0.15:
            state, tone = "震荡", "flat"
        else:
            state, tone = "涨跌分化", "mixed"
        cards.append({
            "key": "commodities", "title": "大宗商品", "state": state, "tone": tone,
            "summary": f"贵金属/能源/工业金属/农产品平均 {avg:+.2f}%，{up}/{len(rets)} 上涨",
            "metrics": [{"label": "平均涨跌", "value": f"{avg:+.2f}%"},
                        {"label": "上涨广度", "value": f"{up}/{len(rets)}"}],
            "caveat": "各品种以本币/美元计价混合展示原始涨跌幅均值，仅作方向概览；跨币种比较见资产雷达标准化评分。",
            "link": "/dashboard?class=A06", "link_label": "查看驾驶舱 · 大宗商品",
        })
    else:
        cards.append({"key": "commodities", "title": "大宗商品", "state": "数据不足", "tone": "flat",
                      "summary": "大宗商品代理标的缺少可用数据", "metrics": [], "caveat": "公开数据源暂不可用。",
                      "link": "/dashboard?class=A06", "link_label": "查看驾驶舱"})

    # 5) 全球流动性
    m2 = macro_ind.get("cn_m2")
    m1 = macro_ind.get("cn_m1")
    gap = macro_ind.get("cn_m2_m1_gap")
    if m2 and m2.get("has_data"):
        state = f"参考：中国M2同比 {m2['value_text']}（{m2['trend_text']}）"
        cards.append({
            "key": "liquidity", "title": "全球流动性", "state": state, "tone": "flat",
            "summary": "仅展示可用的低频流动性指标；主要央行资产负债表/政策利率数据源待接入",
            "metrics": [{"label": f"M2同比（{m2['reference_period']}）", "value": m2["value_text"]},
                        {"label": "M1同比", "value": m1["value_text"] if m1 and m1.get("has_data") else "—"},
                        {"label": "M2-M1剪刀差", "value": gap["value_text"] if gap and gap.get("has_data") else "—"}],
            "caveat": "低频数据：显示统计所属期与最近报告日；不代表实时流动性变化。",
            "link": "/asset-radar", "link_label": "查看资金流动性 · 流动性",
        })
    else:
        cards.append({"key": "liquidity", "title": "全球流动性", "state": "数据不足", "tone": "flat",
                      "summary": "流动性指标暂未同步或数据源未接入",
                      "metrics": [], "caveat": "公开数据源缺失；不以其他指标替代。",
                      "link": "/asset-radar", "link_label": "查看资金流动性"})

    # 6) 市场波动与信用风险
    vixy = _inst(snap, "risk_vixy", period)
    hyg, lqd = _inst(snap, "cr_us_hyg", period), _inst(snap, "cr_us_lqd", period)
    rs = macro["risk_summary"]
    vixy_pct = rs.get("vixy_percentile")
    level = rs.get("vixy_level") or "数据不足"
    tone = "down" if level == "偏高" else ("up" if level == "偏低" else "flat")
    mets = [{"label": "VIXY 历史分位（代理）", "value": (f"{vixy_pct:.0f}%（{level}）" if vixy_pct is not None else "—")}]
    if vixy["raw_text"]:
        mets.append({"label": "VIXY 区间变化", "value": vixy["raw_text"]})
    if hyg["raw_text"]:
        mets.append({"label": "HYG（高收益债代理）", "value": hyg["raw_text"]})
    if lqd["raw_text"]:
        mets.append({"label": "LQD（投资级债代理）", "value": lqd["raw_text"]})
    if rs.get("us_10y2y_bp") is not None:
        mets.append({"label": "美债10Y-2Y", "value": f"{rs['us_10y2y_bp']:+.1f}bp（{rs['spread_state']}）"})
    cards.append({
        "key": "vol_credit", "title": "市场波动与信用风险", "state": f"波动率代理历史分位：{level}", "tone": tone,
        "summary": f"VIXY 处于自身历史 {vixy_pct:.0f}% 分位；HYG {hyg['raw_text'] or '—'} / LQD {lqd['raw_text'] or '—'}"
                   if vixy_pct is not None else "波动率代理数据不足",
        "metrics": mets,
        "caveat": "VIX 使用 VIXY（VIX 短期期货 ETF）代理，存在展期/跟踪偏差；HYG/LQD 为债券 ETF 价格代理，非直接信用利差。",
        "link": "/asset-radar", "link_label": "查看资金流动性 · 市场风险代理",
    })
    for c in cards:
        c["metrics"] = c["metrics"][:4]

    # 雷达预览
    snap_i = snap
    class_rows = []
    for c in [x for x in v2_service.asset_classes() if x["level"] == 1]:
        members = [snap_i[i["instrument_id"]] for i in v2_service.radar_instruments()
                   if i["asset_class_id"] == c["asset_class_id"]]
        score, cov, valid, total = v2_service._agg_scores(members, period)
        class_rows.append({"id": c["asset_class_id"], "name": c["name"], "value": score,
                           "has_data": score is not None, "status": v2_service._status_of_score(score),
                           "coverage": cov, "valid_count": valid, "product_count": total})
    valid_classes = [x for x in class_rows if x["value"] is not None]
    valid_classes.sort(key=lambda x: x["value"], reverse=True)
    asset_preview = {"top": valid_classes[:3], "bottom": list(reversed(valid_classes[-3:])) if valid_classes else [],
                     "valid_classes": len(valid_classes), "total_classes": len(class_rows),
                     "empty_classes": [x["name"] for x in class_rows if x["value"] is None and x["product_count"] == 0]}

    valid_themes = [v for v in views if v["value"] is not None]
    valid_themes.sort(key=lambda x: x["value"], reverse=True)
    theme_preview = {"top": valid_themes[:3], "bottom": list(reversed(valid_themes[-3:])) if valid_themes else [],
                     "valid_themes": len(valid_themes), "total_themes": len(views)}

    macro_preview = []
    for iid in ("cn_gdp", "cn_cpi", "cn_pmi_mfg", "cn_m2"):
        m = macro_ind.get(iid)
        if m and m.get("has_data"):
            macro_preview.append({"indicator_id": iid, "name": m["name"], "value_text": m["value_text"],
                                  "trend_text": m["trend_text"], "reference_period": m["reference_period"],
                                  "report_date": m["report_date"], "frequency_label": m["frequency_label"]})

    # 强弱榜
    inst_rows = []
    for inst_row in v2_service.radar_instruments():
        inst = snap.get(inst_row["instrument_id"])
        p = (inst.get("periods") or {}).get(period) or {}
        if p.get("score") is None:
            continue
        inst_rows.append({
            "type": "instrument", "id": inst["instrument_id"], "name": inst["name"],
            "symbol": inst.get("symbol"), "raw_text": p.get("raw_text"),
            "score": p.get("score"), "score_text": f"{p['score']:+.0f}",
            "status": p.get("status"), "class_name": "",
            "last_date": inst.get("last_date"),
            "detail_url": f"/asset-radar/instruments/{inst['instrument_id']}",
        })
    inst_rows.sort(key=lambda x: x["score"], reverse=True)
    theme_rows = [{"type": "theme", "id": v["id"], "name": v["name"], "value": v["value"],
                   "value_text": v["value_text"], "status": v["status"],
                   "detail_url": f"/themes/{v['id']}"} for v in valid_themes]

    div = get_divergences(period, as_of, limit=8)
    if as_of:
        latest_mkt = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d' AND timestamp<=?", (as_of,)) or {}).get("m") or ""
        latest_inst = (db.query_one("SELECT MAX(date) AS m FROM instrument_observation WHERE date<=?", (as_of,)) or {}).get("m") or ""
        latest_macro = (db.query_one("SELECT MAX(report_date) AS m FROM macro_observation WHERE report_date<=?", (as_of,)) or {}).get("m") or ""
    else:
        latest_mkt = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'") or {}).get("m") or ""
        latest_inst = (db.query_one("SELECT MAX(date) AS m FROM instrument_observation") or {}).get("m") or ""
        latest_macro = (db.query_one("SELECT MAX(report_date) AS m FROM macro_observation") or {}).get("m") or ""
    return {
        "period": period, "as_of": as_of or None, "replay": bool(as_of),
        "mode": "simulated" if market_service.is_sim() else "real",
        "status_cards": cards,
        "radar_previews": {"assets": asset_preview, "industry": theme_preview, "macro": macro_preview},
        "strong_weak": {
            "assets_top": inst_rows[:10],
            "assets_bottom": list(reversed(inst_rows[-10:])) if inst_rows else [],
            "themes_top": theme_rows[:10],
            "themes_bottom": list(reversed(theme_rows[-10:])) if theme_rows else [],
            "note": "资产强弱按标准化评分排序（原始单位不同，不可直接比较原始涨跌）；产业主题按加权区间涨跌幅排序。",
        },
        "anomalies": anomalies[:10], "anomalies_total": len(anomalies),
        "divergences": div["events"], "divergences_total": div["total"],
        "events": macro["events"][:8],
        "flows": {"available": False, "status": "unavailable", "title": "全球资金流",
                  "message": "资金流数据不可用：公开免费数据源未提供 ETF 申赎、基金持仓、跨境资金流明细。",
                  "note": "不根据价格涨跌或成交额推断资金流向。"},
        "data_status": {
            "latest_data_date": max([d for d in (latest_mkt, latest_inst) if d] or [""]),
            "industry_latest_date": latest_mkt, "asset_latest_date": latest_inst,
            "macro_latest_report_date": latest_macro,
            "last_calc_time": db.get_setting("last_calc_time", ""),
        },
        "notes": {
            "score": v2_service.METRIC_META_SCORE["description"],
            "macro": macro["low_frequency_note"],
            "proxy": macro["proxy_note"],
            "divergence": div["generated_from"],
        },
    }
