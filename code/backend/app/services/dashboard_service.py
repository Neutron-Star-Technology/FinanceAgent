# -*- coding: utf-8 -*-
"""市场态势驾驶舱服务：复用 v2_service / overview_service / market_service 的数据，只做规则编排与可视化结构。"""
from __future__ import annotations

from .. import config, db
from . import market_service, overview_service, v2_service

METHOD_VERSION = "score_v1"
REGIME_VERSION = "market_regime_v1"
REGIME_THRESHOLDS = {
    "equity_avg": 0.3, "equity_breadth": 0.6, "credit": 0.3, "vixy": 3.0,
    "vixy_pct_high": 75, "vixy_pct_low": 35, "usd": 0.3, "yield_bp": 5.0,
    "commodity_avg": 0.5, "commodity_breadth": 0.65, "strong": 0.55, "mild": 0.15,
}
STATUS_DEFS = {
    "available": "正常可用", "delayed": "公开延迟数据", "stale": "数据过期",
    "partial": "部分样本可用", "unavailable": "不可用", "pending": "待接入", "error": "获取或计算失败",
}
FLOWS = {
    "available": False, "status": "pending", "name": "全球资金流向",
    "message": "资金流数据尚未接入：当前无真实 ETF 申赎、基金持仓/流量、跨境资金流数据源。",
    "note": "价格上涨、成交额放大或标准化强弱评分都不能单独推断资金净流入；本页不生成模拟资金流图。",
    "categories": [
        {"key": "real_flow", "label": "真实申赎或资金流数据", "state": "pending", "desc": "待接入（ETF 申赎/基金流量）"},
        {"key": "holding_infer", "label": "持仓变化推算", "state": "pending", "desc": "待接入（须有可复核持仓明细）"},
        {"key": "turnover", "label": "成交额", "state": "not_flow", "desc": "非资金流，不展示为净流入"},
        {"key": "price_proxy", "label": "价格表现代理", "state": "not_flow", "desc": "价格涨跌≠资金流，仅作为价格表现展示"},
    ],
}
FREQ_ORDER = {"daily": 0, "weekly": 1, "monthly": 2, "quarterly": 3}


def _item(item_id, name, category, value, display, unit, period, obs_date, direction="neutral",
          status="delayed", source="新浪财经/东方财富（公开延迟源）", is_proxy=False, proxy_desc=None,
          sample_count=None, reported_date=None):
    return {
        "id": item_id, "name": name, "category": category, "value": value, "displayValue": display,
        "unit": unit, "period": period, "observationDate": obs_date, "reportedDate": reported_date,
        "direction": direction, "status": status, "source": source, "isProxy": is_proxy,
        "proxyDescription": proxy_desc, "sampleCount": sample_count, "methodVersion": METHOD_VERSION,
    }


def _avg(vals):
    return round(sum(vals) / len(vals), 2) if vals else None


def _raw(snap, iid, period):
    inst = snap.get(iid) or {}
    p = (inst.get("periods") or {}).get(period) or {}
    return p.get("raw_change")


def _p(snap, iid, period):
    inst = snap.get(iid) or {}
    return (inst.get("periods") or {}).get(period) or {}


def _fmt_pct(v):
    return "—" if v is None else f"{v:+.2f}%"


def _b(txt):
    return bool(txt)


def _sign(v, eps=1e-9):
    if v is None:
        return 0
    return 1 if v > eps else (-1 if v < -eps else 0)


def _latest_dates(as_of: str | None = None):
    if as_of:
        mkt = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d' AND timestamp<=?", (as_of,)) or {}).get("m") or ""
        inst = (db.query_one("SELECT MAX(date) AS m FROM instrument_observation WHERE date<=?", (as_of,)) or {}).get("m") or ""
        macro = (db.query_one("SELECT MAX(report_date) AS m FROM macro_observation WHERE report_date<=?", (as_of,)) or {}).get("m") or ""
        return mkt, inst, macro
    mkt = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'") or {}).get("m") or ""
    inst = (db.query_one("SELECT MAX(date) AS m FROM instrument_observation") or {}).get("m") or ""
    macro = (db.query_one("SELECT MAX(report_date) AS m FROM macro_observation") or {}).get("m") or ""
    return mkt, inst, macro


def _filters_meta() -> dict:
    return {
        "periods": config.PERIOD_KEYS,
        "themes": [{"id": t["theme_id"], "name": t["theme_name"]} for t in
                   db.query("SELECT theme_id, theme_name FROM theme WHERE theme_level=1 AND enabled=1 ORDER BY display_order")],
        "asset_classes": [{"id": c["asset_class_id"], "name": c["name"]}
                          for c in v2_service.asset_classes() if c["level"] == 1],
        "regions": [r for r in v2_service.asset_regions() if r in ("中国", "美国", "全球")],
        "indicator_types": [{"id": "price", "name": "价格"}, {"id": "yield", "name": "收益率"},
                            {"id": "volatility", "name": "波动率代理"}],
        "data_statuses": [{"id": "all", "name": "全部"}, {"id": "available", "name": "有有效数据"},
                          {"id": "missing", "name": "缺失/待接入"}],
        "relation_types": [{"id": k, "name": v} for k, v in v2_service.REL_TYPE_LABELS.items()
                           if k != "fund_mapping"],
    }


# ---------------- 模块一/二：摘要 + 六维状态 ----------------

def _dimensions(period: str, snap: dict, macro: dict) -> dict:
    macro_ind = {i["indicator_id"]: i for d in macro["domains"] for i in d["indicators"]}

    def members(pred):
        out = []
        for inst in v2_service.radar_instruments():
            if not pred(inst):
                continue
            r = _raw(snap, inst["instrument_id"], period)
            if r is not None:
                out.append((inst, float(r)))
        return out

    dims = []
    # 1 全球股票
    stock = members(lambda i: i["asset_class_id"] == "A01" and i.get("indicator_type") == "price")
    if stock:
        rets = [v for _, v in stock]
        avg = sum(rets) / len(rets)
        up = sum(1 for v in rets if v > 0)
        breadth = up / len(rets)
        if avg >= 0.3 and breadth >= 0.6:
            state, key, dirn = "风险偏好改善（普涨）", "up", "up"
        elif avg <= -0.3 and breadth <= 0.4:
            state, key, dirn = "风险偏好走弱（普跌）", "down", "down"
        elif abs(avg) < 0.15:
            state, key, dirn = "区间震荡", "flat", "flat"
        else:
            state, key, dirn = "涨跌分化", "mixed", "mixed"
        metrics = [{"label": "平均涨跌", "value": f"{avg:+.2f}%", "unit": "%", "num": round(avg, 2)},
                   {"label": "上涨广度", "value": f"{up}/{len(rets)}（{breadth:.0%}）", "unit": "ratio", "num": up, "denom": len(rets)}]
        dims.append({
            **_item("equity", "全球股票", "equity", round(avg, 2), f"{avg:+.2f}%", "%", period, snap.get("eq_us_spy", {}).get("last_date"),
                    dirn, "delayed", is_proxy=True, proxy_desc="以全球股票 ETF 价格表现为代理（区域含汇率/时段差异）",
                    sample_count=len(rets)),
            "state": state, "color_key": key,
            "color_meaning": "红色=上涨/改善；绿色=下跌/走弱；灰色=窄幅/分化（仅价格表现）",
            "metrics": metrics, "key_indicator": f"平均 {avg:+.2f}% · 广度 {up}/{len(rets)}",
            "explain": "全球股票 ETF 区间价格涨跌均值与上涨广度。上涨代表风险偏好改善的信号之一；ETF 以美元计价，未做汇率调整，跨市场交易时段不同。",
            "caveat": "价格为市场表现代理，非资金流；不代表经济景气度。",
            "link": "/dashboard?class=A01", "link_label": "查看驾驶舱 · 全球股票",
            "signal": {"dir": 1 if (avg >= 0.3 and breadth >= 0.6) else (-1 if (avg <= -0.3 and breadth <= 0.4) else (0.5 if (avg >= 0.2 or breadth >= 0.6) else (-0.5 if (avg <= -0.2 or breadth <= 0.4) else 0))),
                       "weight": 1.5, "detail": f"平均 {avg:+.2f}%，上涨 {up}/{len(rets)}（{breadth:.0%}）"},
        })
    else:
        dims.append({
            **_item("equity", "全球股票", "equity", None, "数据不足", "%", period, None, "unknown", "unavailable", is_proxy=True),
            "state": "数据不足", "color_key": "flat", "color_meaning": "灰色=数据不足",
            "metrics": [], "key_indicator": "数据不足", "explain": "全球股票代理 ETF 缺少有效数据。",
            "caveat": "缺失不按 0 处理。", "link": "/dashboard?class=A01", "link_label": "查看驾驶舱 · 全球股票",
            "signal": {"dir": 0, "weight": 1.5, "detail": "数据不足"},
        })

    # 2 债券与利率
    yu, yc = _p(snap, "y_us_10", period), _p(snap, "y_cn_10", period)
    if yu.get("raw_change") is not None and yc.get("raw_change") is not None:
        ur, cr = float(yu["raw_change"]), float(yc["raw_change"])
        if ur < -1 and cr < -1:
            state, key = "利率下行（环境偏松）", "neutral"
        elif ur > 1 and cr > 1:
            state, key = "利率上行（环境偏紧）", "neutral"
        else:
            state, key = "中美利率方向分化/窄幅波动", "flat"
        metrics = [{"label": "美债10Y变动", "value": f"{ur:+.1f}bp", "unit": "bp", "num": ur},
                   {"label": "中债10Y变动", "value": f"{cr:+.1f}bp", "unit": "bp", "num": cr},
                   {"label": "美债10Y水平", "value": f"{snap.get('y_us_10', {}).get('latest_close', '—')}%", "unit": "%"},
                   {"label": "中债10Y水平", "value": f"{snap.get('y_cn_10', {}).get('latest_close', '—')}%", "unit": "%"}]
        dims.append({
            **_item("rates", "债券与利率", "rates", round(ur, 1), f"美债10Y {ur:+.1f}bp", "bp", period, snap.get("y_us_10", {}).get("last_date"),
                    "neutral", "delayed", is_proxy=False, sample_count=snap.get("y_us_10", {}).get("bars_count")),
            "state": state, "color_key": key,
            "color_meaning": "中性蓝/灰=利率变化（不沿用股票红绿）；↑=利率上行（通常利空债券价格），↓=利率下行（通常利多债券价格）",
            "metrics": metrics, "key_indicator": f"美债10Y {ur:+.1f}bp · 中债10Y {cr:+.1f}bp",
            "explain": "国债收益率为市场利率代理（非政策利率）。收益率上行意味着债券价格通常承压；不同期限/国家方向可能分化。",
            "caveat": "收益率上行 ≠ 债券资产上涨；利率方向不直接等同经济强弱或风险偏好。",
            "link": "/asset-radar", "link_label": "查看资金流动性 · 利率",
            "signal": {"dir": (0.5 if ur < -1 and cr < -1 else (-0.5 if ur > 1 and cr > 1 else 0)),
                       "weight": 0.5, "detail": f"美债10Y {ur:+.1f}bp，中债10Y {cr:+.1f}bp（利率变动已按语义换算）"},
        })
    else:
        dims.append({
            **_item("rates", "债券与利率", "rates", None, "数据不足", "bp", period, None, "unknown", "unavailable"),
            "state": "数据不足", "color_key": "flat", "color_meaning": "灰色=数据不足",
            "metrics": [], "key_indicator": "数据不足", "explain": "国债收益率观测数据不足。",
            "caveat": "缺失不按 0 处理。", "link": "/asset-radar", "link_label": "查看资金流动性 · 利率",
            "signal": {"dir": 0, "weight": 0.5, "detail": "数据不足"},
        })

    # 3 美元与外汇
    dxy = _raw(snap, "fx_dxy", period)
    if dxy is not None:
        dr = float(dxy)
        if dr > 0.3:
            state, key, dirn = "美元走强", "up", "up"
        elif dr < -0.3:
            state, key, dirn = "美元走弱", "down", "down"
        else:
            state, key, dirn = "美元震荡", "flat", "flat"
        metrics = [{"label": "美元指数", "value": f"{dr:+.2f}%", "unit": "%", "num": round(dr, 2)}]
        for iid, label in [("fx_eurusd", "欧元/美元"), ("fx_usdjpy", "美元/日元"), ("fx_usdcnh", "美元/离岸人民币")]:
            r = _raw(snap, iid, period)
            if r is not None:
                metrics.append({"label": label, "value": f"{float(r):+.2f}%", "unit": "%", "num": round(float(r), 2)})
        dims.append({
            **_item("fx", "美元与外汇", "fx", round(dr, 2), f"美元指数 {dr:+.2f}%", "%", period, snap.get("fx_dxy", {}).get("last_date"),
                    dirn, "delayed", is_proxy=False, sample_count=snap.get("fx_dxy", {}).get("bars_count")),
            "state": state, "color_key": key,
            "color_meaning": "红色=美元指数上涨（价格表现）；绿色=下跌；灰色=震荡（货币对数值上行=前一货币相对后一货币走强）",
            "metrics": metrics, "key_indicator": f"美元指数 {dr:+.2f}%",
            "explain": "美元指数来自东财行情（公开延迟源）。美元走强可能对应避险需求、利差或流动性因素，不能单一归因；对风险偏好的含义需结合其他维度判断。",
            "caveat": "美元走强不等于风险规避，需结合股票/信用/波动率综合判断。",
            "link": "/dashboard?class=A04", "link_label": "查看驾驶舱 · 外汇",
            "signal": {"dir": (-0.5 if dr > 0.3 else (0.5 if dr < -0.3 else 0)), "weight": 0.5,
                       "detail": f"美元指数 {dr:+.2f}%（走强仅作弱避险/利差信号，需结合其他维度）"},
        })
    else:
        dims.append({
            **_item("fx", "美元与外汇", "fx", None, "数据不足", "%", period, None, "unknown", "unavailable"),
            "state": "数据不足", "color_key": "flat", "color_meaning": "灰色=数据不足",
            "metrics": [], "key_indicator": "数据不足", "explain": "美元指数数据不足（东财行情源偶发不可用，保留旧数据）。",
            "caveat": "缺失不按 0 处理。", "link": "/dashboard?class=A04", "link_label": "查看驾驶舱 · 外汇",
            "signal": {"dir": 0, "weight": 0.5, "detail": "数据不足"},
        })

    # 4 大宗商品
    comm = members(lambda i: i["asset_class_id"] in ("A06", "A07", "A08", "A09") and i.get("indicator_type") == "price")
    if comm:
        rets = [v for _, v in comm]
        avg = sum(rets) / len(rets)
        up = sum(1 for v in rets if v > 0)
        breadth = up / len(rets)
        if breadth >= 0.65 and avg > 0.2:
            state, key, dirn = "普涨", "up", "up"
        elif breadth <= 0.35 and avg < -0.2:
            state, key, dirn = "普跌", "down", "down"
        elif abs(avg) < 0.15:
            state, key, dirn = "震荡", "flat", "flat"
        else:
            state, key, dirn = "涨跌分化", "mixed", "mixed"
        dims.append({
            **_item("commodities", "大宗商品", "commodities", round(avg, 2), f"平均 {avg:+.2f}%", "%", period,
                    snap.get("cm_gold", {}).get("last_date"), dirn, "delayed", is_proxy=False, sample_count=len(rets)),
            "state": state, "color_key": key,
            "color_meaning": "红色=商品价格上涨；绿色=下跌；灰色=震荡/不足（各品种本币/美元混合，仅作方向概览）",
            "metrics": [{"label": "平均涨跌", "value": f"{avg:+.2f}%", "unit": "%", "num": round(avg, 2)},
                        {"label": "上涨广度", "value": f"{up}/{len(rets)}（{breadth:.0%}）", "unit": "ratio", "num": up, "denom": len(rets)}],
            "key_indicator": f"平均 {avg:+.2f}% · 广度 {up}/{len(rets)}",
            "explain": "贵金属/能源/工业金属/农产品 4 个大类的价格代理平均涨跌与广度。品种币种不同（美元/人民币），跨币种比较详见资产雷达标准化评分。",
            "caveat": "价格表现受供需与美元/汇率共同影响，不代表真实资金流。",
            "link": "/dashboard?class=A06", "link_label": "查看驾驶舱 · 大宗商品",
            "signal": {"dir": (0.5 if (breadth >= 0.65 and avg > 0.2) else (-0.5 if (breadth <= 0.35 and avg < -0.2) else 0)),
                       "weight": 0.5, "detail": f"平均 {avg:+.2f}%，上涨 {up}/{len(rets)}"},
        })
    else:
        dims.append({
            **_item("commodities", "大宗商品", "commodities", None, "数据不足", "%", period, None, "unknown", "unavailable"),
            "state": "数据不足", "color_key": "flat", "color_meaning": "灰色=数据不足",
            "metrics": [], "key_indicator": "数据不足", "explain": "大宗商品代理标的缺少可用数据。",
            "caveat": "缺失不按 0 处理。", "link": "/dashboard?class=A06", "link_label": "查看驾驶舱 · 大宗商品",
            "signal": {"dir": 0, "weight": 0.5, "detail": "数据不足"},
        })

    # 5 全球流动性（低频）
    m2, m1, gap = macro_ind.get("cn_m2"), macro_ind.get("cn_m1"), macro_ind.get("cn_m2_m1_gap")
    if m2 and m2.get("has_data"):
        state = f"参考：中国M2同比 {m2['value_text']}（{m2['trend_text']}）"
        metrics = [{"label": f"M2同比（{m2['reference_period']}）", "value": m2["value_text"], "unit": "%"},
                   {"label": "M1同比", "value": m1["value_text"] if m1 and m1.get("has_data") else "—", "unit": "%"},
                   {"label": "M2-M1剪刀差", "value": gap["value_text"] if gap and gap.get("has_data") else "—", "unit": "百分点"}]
        dims.append({
            **_item("liquidity", "全球流动性", "liquidity", m2.get("value"), m2["value_text"], "%", period,
                    m2["report_date"], "neutral", "delayed", is_proxy=False, sample_count=m2.get("observations_count"),
                    reported_date=m2["report_date"]),
            "state": state, "color_key": "neutral",
            "color_meaning": "中性蓝/灰=低频流动性指标（不沿用价格红绿）；显示统计所属期与最近报告日",
            "metrics": metrics, "key_indicator": f"中国M2同比 {m2['value_text']}（统计期 {m2['reference_period']}）",
            "explain": "仅展示可用的低频流动性指标（东财货币供应报表）。主要央行资产负债表/政策利率/回购等数据源待接入；低频数据不是实时流动性。",
            "caveat": "宏观低频：统计所属期 %s，最近报告日 %s，发布日期：%s；不代表实时变化。" % (
                m2["reference_period"], m2["report_date"], m2.get("publish_date_note") or "数据源未提供"),
            "link": "/asset-radar", "link_label": "查看资金流动性 · 流动性",
            "signal": {"dir": 0, "weight": 0.0, "detail": f"中国M2同比 {m2['value_text']}（低频，未纳入综合方向打分，仅展示）"},
        })
    else:
        dims.append({
            **_item("liquidity", "全球流动性", "liquidity", None, "待接入", "%", period, None, "unknown", "pending"),
            "state": "数据不足/待接入", "color_key": "flat", "color_meaning": "灰色=数据不足/待接入",
            "metrics": [], "key_indicator": "数据不足", "explain": "流动性指标暂未同步或数据源未接入。",
            "caveat": "不以其他指标替代；缺失不按 0 处理。", "link": "/asset-radar", "link_label": "查看资金流动性 · 流动性",
            "signal": {"dir": 0, "weight": 0.0, "detail": "数据不足"},
        })

    # 6 市场波动与信用风险（代理）
    rs = macro.get("risk_summary") or {}
    vixy_p = _p(snap, "risk_vixy", period)
    hyg_p, lqd_p = _p(snap, "cr_us_hyg", period), _p(snap, "cr_us_lqd", period)
    vixy_pct = rs.get("vixy_percentile")
    level = rs.get("vixy_level") or "数据不足"
    if vixy_pct is not None or vixy_p.get("raw_change") is not None:
        key = "warn" if level == "偏高" else ("neutral" if level != "数据不足" else "flat")
        metrics = [{"label": "VIXY 历史分位（代理）", "value": (f"{vixy_pct:.0f}%（{level}）" if vixy_pct is not None else "—"), "unit": "%"}]
        if vixy_p.get("raw_text"):
            metrics.append({"label": "VIXY 区间变化", "value": vixy_p["raw_text"], "unit": "%", "num": round(vixy_p["raw_change"], 2)})
        if hyg_p.get("raw_text"):
            metrics.append({"label": "HYG 高收益债代理", "value": hyg_p["raw_text"], "unit": "%", "num": round(hyg_p["raw_change"], 2)})
        if lqd_p.get("raw_text"):
            metrics.append({"label": "LQD 投资级债代理", "value": lqd_p["raw_text"], "unit": "%", "num": round(lqd_p["raw_change"], 2)})
        if rs.get("us_10y2y_bp") is not None:
            metrics.append({"label": "美债10Y-2Y", "value": f"{rs['us_10y2y_bp']:+.1f}bp（{rs['spread_state']}）", "unit": "bp"})
        dims.append({
            **_item("vol_credit", "市场波动与信用风险", "volatility_credit", vixy_pct, f"VIXY 分位 {vixy_pct:.0f}%".replace("None", "—") if vixy_pct is not None else "数据不足", "%", period,
                    snap.get("risk_vixy", {}).get("last_date"), "neutral", "delayed", is_proxy=True,
                    proxy_desc="VIXY 为 VIX 短期期货 ETF 代理（存在展期/跟踪偏差）；HYG/LQD 为债 ETF 价格代理，非直接信用利差",
                    sample_count=snap.get("risk_vixy", {}).get("bars_count")),
            "state": f"波动率代理：{level}" if vixy_pct is not None else "数据不足", "color_key": key,
            "color_meaning": "橙色=波动率分位偏高/需核查；中性蓝/灰=正常或数据不足；VIXY 为代理指标，非 VIX 现货",
            "metrics": metrics, "key_indicator": (f"VIXY 分位 {vixy_pct:.0f}%（{level}）· HYG {hyg_p.get('raw_text', '—')}" if vixy_pct is not None else "数据不足"),
            "explain": "市场波动使用 VIXY（VIX 短期期货 ETF）代理，信用风险使用 HYG/LQD 债 ETF 价格代理。VIXY 分位高=风险厌恶升温代理；HYG 下跌=信用条件走弱代理；期限利差倒挂常被视作衰退预警信号之一。",
            "caveat": "代理指标不等于底层真实指标（VIX 现货/信用利差）；不构成交易建议。",
            "link": "/asset-radar", "link_label": "查看资金流动性 · 市场风险代理",
            "signal": {"dir": (_signal_risk(vixy_pct, vixy_p.get("raw_change"), hyg_p.get("raw_change"))), "weight": 1.25,
                       "detail": f"VIXY 分位 {vixy_pct:.0f}%（{level}，代理），区间 {vixy_p.get('raw_text', '—')}；HYG {hyg_p.get('raw_text', '—')}" if vixy_pct is not None else "数据不足"},
        })
    else:
        dims.append({
            **_item("vol_credit", "市场波动与信用风险", "volatility_credit", None, "数据不足", "%", period, None, "unknown", "unavailable", is_proxy=True),
            "state": "数据不足", "color_key": "flat", "color_meaning": "灰色=数据不足",
            "metrics": [], "key_indicator": "数据不足", "explain": "波动率/信用代理数据不足。",
            "caveat": "缺失不按 0 处理。", "link": "/asset-radar", "link_label": "查看资金流动性",
            "signal": {"dir": 0, "weight": 1.25, "detail": "数据不足"},
        })
    return {d["id"]: d for d in dims}


def _signal_risk(vixy_pct, vixy_raw, hyg_raw) -> float:
    s = 0.0
    if vixy_pct is not None:
        if vixy_pct >= 75:
            s -= 0.75
        elif vixy_pct <= 35:
            s += 0.5
    if vixy_raw is not None:
        if vixy_raw >= 3:
            s -= 0.5
        elif vixy_raw <= -3:
            s += 0.5
    if hyg_raw is not None:
        if hyg_raw >= 0.3:
            s += 0.5
        elif hyg_raw <= -0.3:
            s -= 0.5
    return max(-1.0, min(1.0, s))


def _overall_state(dims: dict, period: str) -> dict:
    signals = []
    avail_dirs = []
    for d in dims.values():
        sig = d.get("signal") or {}
        if d.get("status") in ("unavailable", "pending") or sig.get("dir") is None:
            continue
        if sig.get("weight", 0) <= 0:
            continue
        avail_dirs.append(d["id"])
        signals.append({"dim_id": d["id"], "name": d["name"], "dir": float(sig["dir"]), "weight": float(sig["weight"]),
                        "contribution": round(float(sig["dir"]) * float(sig["weight"]), 3), "detail": sig.get("detail", "")})
    signal_count = len(signals)
    total_w = sum(s["weight"] for s in signals) or 1.0
    score = sum(s["contribution"] for s in signals) / total_w
    pos_w = sum(s["weight"] for s in signals if s["dir"] > 0)
    neg_w = sum(s["weight"] for s in signals if s["dir"] < 0)
    conflict = pos_w >= 1.0 and neg_w >= 1.0
    if signal_count < 3:
        label, tone = "信号混合／暂无法判断", "unknown"
        reason = f"可用方向性维度不足（{signal_count}/5），不足以给出整体状态判断。"
    elif conflict:
        label, tone = "市场方向分化", "mixed"
        reason = f"正向信号权重 {pos_w:.1f} 与负向信号权重 {neg_w:.1f} 同时较强，风险偏好方向冲突。"
    elif score >= REGIME_THRESHOLDS["strong"]:
        label, tone = "风险偏好改善", "risk_on"
        reason = f"综合规则加权得分 {score:+.2f} ≥ {REGIME_THRESHOLDS['strong']}：股票/信用/波动率等正向信号占优。"
    elif score >= REGIME_THRESHOLDS["mild"]:
        label, tone = "风险偏好改善", "risk_on"
        reason = f"综合规则加权得分 {score:+.2f} 位于 [{REGIME_THRESHOLDS['mild']}, {REGIME_THRESHOLDS['strong']})：偏改善但强度有限。"
    elif score <= -REGIME_THRESHOLDS["strong"]:
        label, tone = "风险规避增强", "risk_off"
        reason = f"综合规则加权得分 {score:+.2f} ≤ -{REGIME_THRESHOLDS['strong']}：避险/信用/波动率等负向信号占优。"
    elif score <= -REGIME_THRESHOLDS["mild"]:
        label, tone = "风险偏好降温", "cooling"
        reason = f"综合规则加权得分 {score:+.2f} 位于 (-{REGIME_THRESHOLDS['strong']}, -{REGIME_THRESHOLDS['mild']}]：偏降温但强度有限。"
    else:
        label, tone = "窄幅震荡", "flat"
        reason = f"综合规则加权得分 {score:+.2f} 接近 0（|得分| < {REGIME_THRESHOLDS['mild']}），方向性信号整体偏弱。"
    # 摘要高亮：按贡献绝对值取前 3 个方向性信号
    ranked = sorted([s for s in signals if abs(s["dir"]) > 0], key=lambda x: abs(x["contribution"]), reverse=True)[:3]
    highlights = [{"dim_id": s["dim_id"], "name": s["name"], "dir": s["dir"], "detail": s["detail"],
                   "contribution": s["contribution"]} for s in ranked]
    strongest = max(signals, key=lambda x: x["contribution"]) if signals else None
    weakest = min(signals, key=lambda x: x["contribution"]) if signals else None
    return {
        "label": label, "tone": tone, "score": round(score, 3), "score_range": [-1, 1],
        "reason": reason, "rule_version": REGIME_VERSION, "thresholds": REGIME_THRESHOLDS,
        "signals": signals, "available_dimensions": signal_count,
        "highlights": highlights,
        "strongest_dimension": {"id": strongest["dim_id"], "name": strongest["name"], "detail": strongest["detail"]} if strongest else None,
        "weakest_dimension": {"id": weakest["dim_id"], "name": weakest["name"], "detail": weakest["detail"]} if weakest else None,
        "conflict": conflict,
        "note": "规则化加权：各维度先按指标语义转换为方向信号（股票/商品价格=涨为正；利率上行=偏紧为负；美元走强=弱避险信号；VIXY/信用代理按风险偏好换算），再按权重平均；不是把不同指标原始涨跌幅直接相加。",
    }


def get_overview(period: str = "1W", as_of: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    snap = v2_service.instrument_snapshot(as_of)
    macro = v2_service.get_macro_overview(None, period, as_of)
    dims = _dimensions(period, snap, macro)
    overall = _overall_state(dims, period)
    views, anomalies, _ = overview_service._theme_views(period, as_of)
    div = overview_service.get_divergences(period, as_of, limit=20)
    # 数据质量统计
    insts = v2_service.all_instruments()
    with_data = sum(1 for i in insts if (snap.get(i["instrument_id"], {}).get("bars_count") or 0) > 0)
    missing = len(insts) - with_data
    proxies = sum(1 for i in insts if ("代理" in (i.get("notes") or "")) or i.get("indicator_type") == "volatility")
    dims_avail = sum(1 for d in dims.values() if d.get("status") not in ("unavailable", "pending", "error"))
    mkt, inst_d, macro_d = _latest_dates(as_of)
    obs_date = max([d for d in (mkt, inst_d) if d] or [""])
    return {
        "period": period, "as_of": as_of or None, "filters_meta": _filters_meta(),
        "summary": {
            "overall": overall,
            "observation_date": obs_date,
            "industry_latest_date": mkt, "asset_latest_date": inst_d, "macro_latest_report_date": macro_d,
            "abnormal_count": len(anomalies), "divergence_count": div["total"],
            "data_completeness": {
                "instruments_total": len(insts), "instruments_available": with_data, "instruments_missing": missing,
                "proxies_count": proxies, "dimensions_total": len(dims), "dimensions_available": dims_avail,
                "available": with_data, "total": len(insts), "pct": round(with_data / len(insts), 4) if insts else 0.0,
                "note": "完整度=已配置资产标的中已有观测数据的比例；缺失/样本不足不按 0 处理，代理指标数单独列示。",
            },
            "data_type_note": "行情/资产为公开延迟源（delayed）；宏观为低频报告数据（标注统计所属期与最近报告日）；VIXY/HYG/LQD 等为代理指标。",
        },
        "dimensions": list(dims.values()),
        "flows": FLOWS,
        "status_defs": STATUS_DEFS,
        "notes": {
            "method_version": REGIME_VERSION,
            "score_version": METHOD_VERSION,
            "macro_note": macro["low_frequency_note"],
            "proxy_note": macro["proxy_note"],
            "divergence_note": div["generated_from"],
            "flow_note": FLOWS["note"],
            "global_filter_note": "整体状态按全球未筛选口径计算；顶部地区/资产/产业/指标类型筛选联动到资产地图、区域地图、产业地图、关联网络与观察中心。",
        },
    }


# ---------------- 模块三：资产 Treemap ----------------

def get_treemap(period: str = "1W", region: str | None = None, class_id: str | None = None,
                indicator_type: str | None = None, data_status: str | None = None,
                as_of: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    snap = v2_service.instrument_snapshot(as_of)
    classes = [c for c in v2_service.asset_classes() if c["level"] == 1]
    if class_id and class_id not in ("all", "全部"):
        classes = [c for c in classes if c["asset_class_id"] == class_id]
    out_classes = []
    total, valid, missing = 0, 0, 0
    for c in classes:
        cid = c["asset_class_id"]
        children = []
        for inst in v2_service.radar_instruments():
            if inst["asset_class_id"] != cid:
                continue
            if region and region not in ("all", "全部") and inst.get("region") != region:
                continue
            if indicator_type and indicator_type not in ("all", "全部") and inst.get("indicator_type") != indicator_type:
                continue
            s = snap.get(inst["instrument_id"]) or {}
            has_bars = (s.get("bars_count") or 0) > 0
            if data_status == "available" and not has_bars:
                continue
            if data_status == "missing" and has_bars:
                continue
            p = (s.get("periods") or {}).get(period) or {}
            score = p.get("score")
            if score is not None:
                valid += 1
            total += 1
            if not has_bars:
                missing += 1
            children.append({
                "id": inst["instrument_id"], "name": inst["name"], "symbol": inst.get("symbol"),
                "value": 1, "area": 1, "score": score, "has_data": score is not None,
                "raw_change": p.get("raw_change"), "raw_text": p.get("raw_text"), "raw_unit": p.get("raw_unit"),
                "indicator_type": inst.get("indicator_type"), "region": inst.get("region"),
                "currency": inst.get("currency"), "unit": inst.get("unit"),
                "percentile": s.get("percentile"), "latest_close": s.get("latest_close"),
                "last_date": s.get("last_date"), "bars_count": s.get("bars_count") or 0,
                "data_status": "delayed" if has_bars else "pending",
                "status": p.get("status") or ("待接入/未同步" if not has_bars else "样本不足"),
                "direction_text": p.get("direction_text") or "",
                "is_proxy": ("代理" in (inst.get("notes") or "")) or inst.get("indicator_type") == "volatility",
                "proxy_description": inst.get("notes") or "",
                "source": inst.get("source_id"), "detail_url": f"/asset-radar/instruments/{inst['instrument_id']}",
                "interpretation_rule": inst.get("interpretation_rule") or "",
            })
        scores = [ch["score"] for ch in children if ch["score"] is not None]
        avg_score = round(sum(scores) / len(scores), 1) if scores else None
        if not children:
            empty_reason = "公开数据源暂未接入该资产类别（不以代理填充）" if cid == "A05" else "当前筛选条件下无标的"
        elif avg_score is None:
            empty_reason = "当前周期缺少可用评分（样本不足）"
        else:
            empty_reason = ""
        out_classes.append({
            "id": cid, "name": c["name"], "description": c.get("description") or "",
            "value": len(children), "children": children,
            "score": avg_score, "has_data": avg_score is not None,
            "valid_count": len(scores), "total_count": len(children),
            "data_status": "delayed" if scores else ("pending" if not children else "partial"),
            "empty_reason": empty_reason,
        })
    out_classes.sort(key=lambda x: (-(x["value"]), x["id"]))
    return {
        "period": period, "as_of": as_of or None, "filters": {"region": region or "全部", "class_id": class_id or "全部",
                                      "indicator_type": indicator_type or "全部", "data_status": data_status or "all"},
        "classes": out_classes,
        "totals": {"classes": len(out_classes), "instruments": total, "valid": valid, "missing_or_insufficient": total - valid,
                   "no_data": missing},
        "legend": {
            "area": "矩形面积 = 该资产类别已配置标的数量（不代表市值、规模或权重）",
            "color": "颜色 = 标准化评分（-100~+100）：红色系偏强、绿色系偏弱、灰色缺失/近零；按用户配色设置渲染",
            "score": "标准化评分：原始变化相对自身近 250 期同口径波动 Z 分数映射 tanh(Z/2)*100；收益率上行按反向评分；样本不足留空",
        },
        "method_version": METHOD_VERSION,
    }


# ---------------- 模块四：全球股票区域分化 ----------------

REGION_FOCUS = [
    ("美国", "美国 ETF（SPY/QQQ/IWM）"), ("欧洲", "欧洲 ETF（EWG/EWU/EWQ，德国/英国/法国）"),
    ("中国", "中国 A 股 ETF（沪深300/创业板）"), ("香港", "香港 ETF（EWH）"), ("日本", "日本 ETF（EWJ）"),
    ("印度", "印度 ETF（INDA）"), ("韩国", "韩国 ETF（EWY）"), ("台湾", "台湾 ETF（EWT）"),
    ("新兴市场", "新兴市场 ETF（EEM）"), ("全球", "全球股市基准（ACWI）"),
]


def get_regions(period: str = "1W", region: str | None = None, as_of: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    snap = v2_service.instrument_snapshot(as_of)
    groups: dict[str, list[dict]] = {}
    for inst in v2_service.radar_instruments():
        if inst["asset_class_id"] != "A01" or inst.get("indicator_type") != "price":
            continue
        s = snap.get(inst["instrument_id"]) or {}
        p = (s.get("periods") or {}).get(period) or {}
        if p.get("raw_change") is None and p.get("score") is None:
            continue
        groups.setdefault(inst.get("region") or "其他", []).append({
            "instrument_id": inst["instrument_id"], "name": inst["name"], "symbol": inst.get("symbol"),
            "raw_change": p.get("raw_change"), "raw_text": p.get("raw_text"), "raw_unit": p.get("raw_unit"),
            "score": p.get("score"), "has_data": p.get("has_data", False),
            "currency": inst.get("currency"), "last_date": s.get("last_date"),
            "is_proxy": ("代理" in (inst.get("notes") or "")) or inst["instrument_id"] == "eq_gl_acwi",
            "detail_url": f"/asset-radar/instruments/{inst['instrument_id']}",
        })
    focus = region if region and region not in ("all", "全部") else None
    rows = []
    ordered = [r for r, _ in REGION_FOCUS] + [r for r in groups if r not in [x for x, _ in REGION_FOCUS]]
    for rname in ordered:
        members = groups.get(rname, [])
        raw_vals = [m["raw_change"] for m in members if m["raw_change"] is not None]
        sco_vals = [m["score"] for m in members if m["score"] is not None]
        avg_raw = round(sum(raw_vals) / len(raw_vals), 2) if raw_vals else None
        avg_sco = round(sum(sco_vals) / len(sco_vals), 1) if sco_vals else None
        up = sum(1 for v in raw_vals if v > 0)
        dates = [m["last_date"] for m in members if m.get("last_date")]
        currencies = sorted({m["currency"] for m in members if m.get("currency")})
        if not members:
            continue
        # 仅保留本地市场样本较完整的中国/美国，以及有真实标的的全球参照；单只海外 ETF 代理国家删除
        if rname not in ("中国", "美国", "全球"):
            continue
        if rname != "全球" and len(members) < 2:
            continue
        rows.append({
            "region": rname, "has_data": avg_raw is not None or avg_sco is not None,
            "value": avg_raw, "value_text": _fmt_pct(avg_raw),
            "standardized": avg_sco, "standardized_text": ("—" if avg_sco is None else f"{avg_sco:+.1f}"),
            "up_count": up, "total_count": len(members),
            "breadth": round(up / len(raw_vals), 4) if raw_vals else None,
            "members": members, "currencies": currencies or ["USD"], "fx_adjusted": False,
            "data_date": max(dates) if dates else None,
            "data_status": "delayed" if raw_vals else "partial",
            "status_text": "" if raw_vals else "样本不足", "is_focus": bool(focus and rname == focus),
            "proxy_description": "区域市场价格表现代理（在美上市 ETF 美元计价，未做汇率调整；交易时段与跟踪误差存在差异）",
            "note": "",
        })
    rows = [r for r in rows if r.get("has_data")]
    valid = [r for r in rows if r["value"] is not None]
    valid.sort(key=lambda x: x["value"], reverse=True)
    strongest = valid[0] if valid else None
    weakest = valid[-1] if valid else None
    return {
        "period": period, "as_of": as_of or None, "focus_region": focus, "regions": rows,
        "strongest": {"region": strongest["region"], "value": strongest["value"], "value_text": strongest["value_text"]} if strongest else None,
        "weakest": {"region": weakest["region"], "value": weakest["value"], "value_text": weakest["value_text"]} if weakest else None,
        "spread": round(strongest["value"] - weakest["value"], 2) if strongest and weakest and strongest["region"] != weakest["region"] else None,
        "proxy_note": "区域市场价格表现代理：使用各区域已配置代表性 ETF 的区间价格涨跌计算，美元计价未做汇率调整；跨市场交易时段不同、ETF 存在跟踪误差；不代表区域资金流向或经济景气。",
        "missing_note": "仅展示当前有有效样本的区域；数据不全的国家与图表已隐藏。",
        "method_version": METHOD_VERSION,
    }


# ---------------- 模块五：31 个产业主题热力 ----------------

def get_industry_map(period: str = "1W", theme: str | None = None, as_of: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    views, anomalies, _ = overview_service._theme_views(period, as_of)
    focus = theme if theme and theme not in ("all", "全部") else None
    themes = []
    for v in views:
        rets = v.get("core_returns") or []
        vals = [float(r["return_rate"]) for r in rets if r.get("return_rate") is not None]
        up = sum(1 for x in vals if x > 0.005)
        down = sum(1 for x in vals if x < -0.005)
        flat = len(vals) - up - down
        breadth = round(up / len(vals), 4) if vals else None
        flag = ""
        if v["value"] is not None and vals:
            if v["value"] >= 0.3 and breadth is not None and breadth < 0.5:
                flag = "内部广度偏弱"
            elif v["value"] <= -0.3 and breadth is not None and breadth > 0.5:
                flag = "下跌集中或权重拖累"
        themes.append({
            "theme_id": v["id"], "theme_name": v["name"], "value": v["value"], "value_text": v["value_text"],
            "status": v["status"], "trend_score": v.get("trend_score"),
            "coverage": v.get("coverage", 0.0), "product_count": v.get("product_count", len(rets)),
            "up_count": up, "down_count": down, "flat_count": flat, "valid_count": len(vals),
            "breadth": breadth, "breadth_text": (f"{up}/{len(vals)}（{breadth:.0%}）" if breadth is not None else "—"),
            "breadth_flag": flag, "has_data": v["value"] is not None,
            "data_status": "delayed" if vals else "partial",
            "is_focus": bool(focus and v["id"] == focus),
            "detail_url": f"/themes/{v['id']}",
        })
    up_n = sum(1 for t in themes if t["value"] is not None and t["value"] > 0)
    down_n = sum(1 for t in themes if t["value"] is not None and t["value"] < 0)
    return {
        "period": period, "as_of": as_of or None, "focus_theme": focus, "themes": themes,
        "summary": {"total": len(themes), "valid": sum(1 for t in themes if t["has_data"]),
                    "up": up_n, "down": down_n, "flags": sum(1 for t in themes if t["breadth_flag"])},
        "legend": {
            "color": "颜色 = 主题加权区间涨跌幅（红=上涨、绿=下跌、灰=近零/数据不足）；面积统一，不暗示产业规模/权重",
            "breadth": "内部广度 = 核心产品上涨家数 / 有有效数据核心产品数（|涨跌|<0.01% 计为持平）；主题加权涨跌与广度不一致时显示“内部广度偏弱/下跌集中或权重拖累”",
        },
        "method_version": METHOD_VERSION,
    }


# ---------------- 模块九：市场广度 ----------------

def _breadth_group(gid, name, obs: list[dict], denom_note: str) -> dict:
    vals = [(o["name"], o["value"]) for o in obs if o.get("value") is not None]
    up = sum(1 for _, v in vals if v > 0.005)
    down = sum(1 for _, v in vals if v < -0.005)
    flat = len(vals) - up - down
    missing = sum(1 for o in obs if o.get("value") is None)
    breadth = round(up / len(vals), 4) if vals else None
    avg = round(sum(v for _, v in vals) / len(vals), 2) if vals else None
    flag = ""
    if vals and breadth is not None:
        if avg is not None and avg > 0.1 and breadth < 0.5:
            flag = "上涨集中（均值受少数大涨成员驱动，广度偏弱）"
        elif avg is not None and avg < -0.1 and breadth > 0.5:
            flag = "下跌集中或权重拖累（多数成员上涨但等权均值受少数大跌拖累）"
        elif breadth >= 0.7:
            flag = "普涨"
        elif breadth <= 0.3:
            flag = "普跌"
        else:
            flag = "涨跌分化"
    return {
        "id": gid, "name": name, "up": up, "down": down, "flat": flat, "missing": missing,
        "valid": len(vals), "breadth": breadth,
        "breadth_text": (f"{up}/{len(vals)}（{breadth:.0%}）" if breadth is not None else "—"),
        "avg_return": avg, "avg_text": _fmt_pct(avg), "flag": flag,
        "denominator_note": denom_note,
        "members": obs,
        "has_data": bool(vals), "data_status": "delayed" if vals else "partial",
        "observationDate": (max([o.get("last_date") for o in obs if o.get("last_date")] or []) or None),
        "methodVersion": METHOD_VERSION,
    }


def get_breadth(period: str = "1W", region: str | None = None, as_of: str | None = None) -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    snap = v2_service.instrument_snapshot(as_of)
    # 1 全球股票 ETF
    eq_obs = []
    for inst in v2_service.radar_instruments():
        if inst["asset_class_id"] != "A01" or inst.get("indicator_type") != "price":
            continue
        if region and region not in ("all", "全部") and inst.get("region") != region:
            continue
        s = snap.get(inst["instrument_id"]) or {}
        p = (s.get("periods") or {}).get(period) or {}
        eq_obs.append({"name": inst["name"], "id": inst["instrument_id"], "value": p.get("raw_change"),
                       "value_text": p.get("raw_text"), "last_date": s.get("last_date"),
                       "detail_url": f"/asset-radar/instruments/{inst['instrument_id']}"})
    # 2 大宗商品
    comm_obs = []
    for inst in v2_service.radar_instruments():
        if inst["asset_class_id"] not in ("A06", "A07", "A08", "A09") or inst.get("indicator_type") != "price":
            continue
        s = snap.get(inst["instrument_id"]) or {}
        p = (s.get("periods") or {}).get(period) or {}
        comm_obs.append({"name": inst["name"], "id": inst["instrument_id"], "value": p.get("raw_change"),
                         "value_text": p.get("raw_text"), "last_date": s.get("last_date"),
                         "detail_url": f"/asset-radar/instruments/{inst['instrument_id']}"})
    # 3 产业主题核心产品
    products, ind_map, theme_map, mode = market_service.get_maps(as_of)
    tname = {t["theme_id"]: t["theme_name"] for t in db.query("SELECT theme_id, theme_name FROM theme WHERE theme_level=1")}
    core_obs = []
    for p in products:
        if p.get("product_tier", "core_default") != "core_default":
            continue
        row = ind_map.get((p["product_id"], period)) or {}
        core_obs.append({"name": f"{tname.get(p.get('theme_id'), '')} / {p['product_name']}",
                         "id": p["product_id"], "value": row.get("return_rate"),
                         "value_text": (f"{row['return_rate']:+.2f}%" if row.get("return_rate") is not None else None),
                         "last_date": (market_service.latest_bar(p) or {}).get("date"),
                         "detail_url": f"/products/{p['product_id']}"})
    # 4 区域代表资产（按区域平均）
    reg = get_regions(period, as_of=as_of)
    region_obs = []
    for r in reg["regions"]:
        if not r["has_data"]:
            continue
        region_obs.append({"name": r["region"], "id": r["region"], "value": r["value"], "value_text": r["value_text"],
                           "last_date": r["data_date"], "detail_url": f"/dashboard?class=A01&region={r['region']}",
                           "note": f"{r['total_count']} 只代表 ETF 均值"})
    groups = [
        _breadth_group("global_equity", "全球股票 ETF" + (f"（{region}）" if region and region not in ('all', '全部') else ""),
                       eq_obs, "分母=有有效区间涨跌的已配置全球股票 ETF（缺失/样本不足不计入分母，单独计入缺失数）"),
        _breadth_group("commodities", "大宗商品（贵金属/能源/工业金属/农产品）", comm_obs,
                       "分母=有有效区间涨跌的已配置商品价格代理（本币/美元混合，仅作方向概览）"),
        _breadth_group("industry_core", "产业主题核心产品（全部 31 主题）", core_obs,
                       "分母=全部一级主题默认核心产品中有有效区间涨跌的产品；等权统计，不代表主题权重口径"),
        _breadth_group("regions", "全球区域代表资产（区域等权）", region_obs,
                       "分母=有有效数据的区域代表 ETF 组合；每个区域先按成员 ETF 平均，避免区域资产数量不同造成偏差"),
    ]
    return {"period": period, "as_of": as_of or None, "groups": groups, "note": "平均涨跌幅与上涨广度必须同时看；均价为正但上涨家数少提示“上涨集中”，均价为负但上涨家数多提示“下跌集中或权重拖累”。",
            "method_version": METHOD_VERSION}
