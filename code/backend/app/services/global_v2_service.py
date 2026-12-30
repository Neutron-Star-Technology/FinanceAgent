# -*- coding: utf-8 -*-
"""全球产业 V2（Phase 1）：覆盖审计、数据源健康、产品/区域元数据；不含新全球计算（等待外部客观区域权重）。"""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date

from .. import config, db
from ..utils import exchange_region_name
from . import indicator_service, market_service, v2_service

REGION_ORDER = ["CN", "US", "EU", "JP", "KR", "TW", "IN", "HK", "GLOBAL", "OTHER"]
THRESHOLDS = {
    "cn_weight_high": 0.60, "cn_weight_severe": 0.70, "us_weight_high": 0.60,
    "single_region_dominant": 0.80, "source_concentration": 0.80, "stale_days": 14,
    "global_cn_similar_pp": 0.5, "min_valid_products": 2, "valid_min_bars": 20,
    "history_ready_3m_bars": 64,
    "coverage_grade": {"A_valid_products": 3, "A_completeness": 0.95, "B_valid_products": 2, "B_completeness": 0.90, "C_completeness": 0.70},
}
DECISIONS = {
    "region_weight_basis": "等待外部客观数据源（市值/产量/贸易/可靠指数区域成分）；在客观权重录入并审核前不发布全球综合值，不使用模型观察权重或产品数量权重。",
    "overseas_sources": "混合推进：T13 试点先用已核验可取数的美股上市行业 ETF/ADR（显式标注 ADR/区域口径），同时验证本地行情源。",
    "special_themes": "T01 货币与外汇、T31 加密资产与数字金融 单列为全球型主题，不参与国家区域拆分与覆盖等级。",
    "pilot": "T13 芯片与半导体 试点 + 双轨覆盖等级（文档初始完整率规则 / 区域多样性增强版）。",
}


def _grade_doc(valid: int, completeness: float) -> str:
    g = THRESHOLDS["coverage_grade"]
    if valid == 0 or completeness < g["C_completeness"]:
        return "D"
    if valid >= g["A_valid_products"] and completeness >= g["A_completeness"]:
        return "A"
    if valid >= g["B_valid_products"] and completeness >= g["B_completeness"]:
        return "B"
    return "C"


def _grade_proposed(valid: int, completeness: float, region_kinds: int) -> str:
    g = THRESHOLDS["coverage_grade"]
    if valid == 0 or completeness < g["C_completeness"]:
        return "D"
    if valid >= g["A_valid_products"] and completeness >= g["A_completeness"] and region_kinds >= 3:
        return "A"
    if valid >= g["B_valid_products"] and completeness >= g["B_completeness"] and region_kinds >= 2:
        return "B"
    return "C"


def get_coverage_themes() -> dict:
    """31 主题覆盖审计矩阵（读取 Phase 1 新字段；只读，兼容旧表）。"""
    themes = db.query("SELECT * FROM theme WHERE theme_level=1 ORDER BY display_order, theme_id")
    products = db.query("SELECT * FROM product WHERE active=1 AND product_tier='core_default' ORDER BY theme_id, product_id")
    weights = indicator_service.get_weights_by_theme()
    wflat = {(tid, pid): float(w) for tid, m in weights.items() for pid, w in m.items()}
    src_rows = db.query("SELECT * FROM product_source ORDER BY product_id, priority")
    src_by_pid = defaultdict(list)
    for r in src_rows:
        src_by_pid[r["product_id"]].append(r)
    obs_rows = db.query(
        "SELECT product_id, COUNT(*) AS bars, MAX(timestamp) AS last_date FROM market_data WHERE period='1d' GROUP BY product_id")
    obs = {r["product_id"]: r for r in obs_rows}
    latest_global = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'") or {}).get("m") or ""
    latest_date = date.fromisoformat(latest_global) if latest_global else date.today()
    migration = {r["theme_id"]: r for r in db.query("SELECT * FROM theme_migration_status")}
    region_names = {r["region_code"]: r["name"] for r in db.query("SELECT region_code, name FROM market_regions")}
    region_weights_rows = db.query(
        "SELECT theme_id, region_code, weight, status, version FROM theme_region_weights WHERE status IN ('approved','published')")
    rw = defaultdict(list)
    for r in region_weights_rows:
        rw[r["theme_id"]].append(r)

    # global vs cn legacy radar values
    periods = ["1W", "1M", "3M"]
    radar = {}
    for mk in ("global", "cn"):
        for pk in periods:
            radar[(mk, pk)] = {x["id"]: x for x in market_service.get_radar(pk, "return_rate", "theme", None, mk)["items"]}

    rows = []
    grade_doc = Counter()
    grade_prop = Counter()
    anomaly_counts = Counter()
    for t in themes:
        tid = t["theme_id"]
        cps = [p for p in products if p["theme_id"] == tid]
        region_counts = Counter()
        region_weights = defaultdict(float)
        sources = Counter()
        total_weight = 0.0
        valid = ready3m = 0
        flags = []
        for p in cps:
            pid = p["product_id"]
            reg = p.get("region_code") or p.get("listing_region_code") or exchange_region_name(p.get("exchange")) or "OTHER"
            region_counts[reg] += 1
            w = wflat.get((tid, pid))
            if w is not None:
                region_weights[reg] += w
                total_weight += w
            o = obs.get(pid) or {}
            bars = int(o.get("bars") or 0)
            ld = o.get("last_date") or ""
            stale_days = (latest_date - date.fromisoformat(ld)).days if ld else 9999
            ok = bars >= THRESHOLDS["valid_min_bars"] and stale_days <= THRESHOLDS["stale_days"]
            if ok:
                valid += 1
                if bars >= THRESHOLDS["history_ready_3m_bars"]:
                    ready3m += 1
            ss = src_by_pid.get(pid) or []
            if ss:
                sources[ss[0]["source_id"]] += 1
        total = len(cps)
        completeness = round(valid / total, 4) if total else 0.0
        cn_share = round(region_weights.get("CN", 0.0) / total_weight, 4) if total_weight > 0 else None
        us_share = round(region_weights.get("US", 0.0) / total_weight, 4) if total_weight > 0 else None
        region_share = {r: round(region_weights[r] / total_weight, 4) for r in REGION_ORDER if region_counts.get(r)} if total_weight > 0 else {}
        max_region = max(region_share.items(), key=lambda kv: kv[1]) if region_share else (None, 0.0)
        max_src = max(sources.items(), key=lambda kv: kv[1]) if sources else (None, 0)
        max_src_share = round(max_src[1] / total, 4) if total else 0.0
        is_global_type = tid in ("T01", "T31")
        gd = _grade_doc(valid, completeness)
        gp = _grade_proposed(valid, completeness, len(region_counts))
        grade_doc[gd] += 1
        grade_prop[gp] += 1
        if not is_global_type:
            if total and region_counts.get("CN", 0) == total:
                flags.append("仅中国产品（无海外产品）"); anomaly_counts["themes_only_cn"] += 1
            if cn_share is not None and cn_share > THRESHOLDS["cn_weight_severe"]:
                flags.append("中国权重过高(>70%)"); anomaly_counts["cn_weight_over_70"] += 1
            elif cn_share is not None and cn_share > THRESHOLDS["cn_weight_high"]:
                flags.append("中国权重偏高(>60%)")
            if us_share is not None and us_share > THRESHOLDS["us_weight_high"]:
                flags.append("美国权重过高(>60%)"); anomaly_counts["us_weight_over_60"] += 1
            if max_region[0] and max_region[1] > THRESHOLDS["single_region_dominant"]:
                flags.append(f"单一区域主导({max_region[0]} {max_region[1]:.0%})"); anomaly_counts["single_region_dominant"] += 1
            for reg_key, label in (("US", "缺少美国产品"), ("EU", "缺少欧洲产品"), ("JP", "缺少日本产品"), ("KR", "缺少韩国产品"), ("TW", "缺少中国台湾产品"), ("IN", "缺少印度产品")):
                if region_counts.get(reg_key, 0) == 0:
                    anomaly_counts["missing_" + reg_key.lower()] += 1
                    if reg_key in ("US", "EU", "JP", "KR", "TW"):
                        flags.append(label)
            if not region_counts.get("JP") and not region_counts.get("KR"):
                anomaly_counts["missing_jp_kr"] += 1
        if max_src_share >= THRESHOLDS["source_concentration"]:
            flags.append(f"数据源集中({max_src[0]} {max_src_share:.0%})"); anomaly_counts["source_concentrated"] += 1
        if valid < THRESHOLDS["min_valid_products"]:
            flags.append(f"有效产品不足({valid})"); anomaly_counts["insufficient_products"] += 1
        gvals, cvals, diffs = {}, {}, []
        identical = True
        for pk in periods:
            gv = (radar[("global", pk)].get(tid) or {}).get("value")
            cv = (radar[("cn", pk)].get(tid) or {}).get("value")
            gvals[pk], cvals[pk] = gv, cv
            if gv is None or cv is None:
                identical = False
            else:
                diff = round(gv - cv, 4)
                diffs.append(abs(diff))
                if diff != 0:
                    identical = False
        avg_diff = round(sum(diffs) / len(diffs), 4) if diffs else None
        similar = bool(identical or (avg_diff is not None and avg_diff < THRESHOLDS["global_cn_similar_pp"] and len(diffs) == len(periods)))
        if not is_global_type:
            if identical:
                flags.append("全球与中国完全相同"); anomaly_counts["global_cn_identical"] += 1
            elif similar:
                flags.append("全球与中国高度相似"); anomaly_counts["global_cn_similar"] += 1
        approved_rw = rw.get(tid, [])
        rows.append({
            "theme_id": tid, "theme_name": t["theme_name"],
            "is_global_type": is_global_type,
            "migration_state": (migration.get(tid) or {}).get("state") or "NOT_AUDITED",
            "pilot": bool((migration.get(tid) or {}).get("pilot")),
            "migration_note": (migration.get(tid) or {}).get("note") or "",
            "core_total": total, "valid_products": valid, "history_ready_3m": ready3m,
            "data_completeness": completeness,
            "region_counts": {r: region_counts.get(r, 0) for r in REGION_ORDER},
            "region_weight_shares": {r: region_share.get(r, 0.0) for r in REGION_ORDER},
            "regions_present": [r for r in REGION_ORDER if region_counts.get(r)],
            "cn_weight_share": cn_share, "us_weight_share": us_share,
            "max_region": max_region[0], "max_region_share": max_region[1],
            "primary_sources": dict(sources.most_common()), "max_source_share": max_src_share,
            "coverage_grade_doc": gd, "coverage_grade_proposed": gp,
            "flags": flags,
            "global_3m": gvals["3M"], "cn_3m": cvals["3M"],
            "global_1m": gvals["1M"], "cn_1m": cvals["1M"],
            "global_1w": gvals["1W"], "cn_1w": cvals["1W"],
            "global_cn_class": "identical" if identical else ("similar" if similar else "different"),
            "objective_region_weights": approved_rw,
            "objective_weight_status": "AVAILABLE" if approved_rw else "WAITING_EXTERNAL_OBJECTIVE_SOURCE",
            "global_publication_status": "published" if approved_rw else "blocked_waiting_objective_region_weights",
            "legacy_radar_note": "旧版口径（legacy_config_v1）：保持原 product_weight 加权，不与新版结果混用",
        })
    latest_sync = db.query_one("SELECT * FROM sync_log WHERE source_id LIKE 'sync_all%' ORDER BY id DESC LIMIT 1")
    return {
        "as_of": latest_global, "period": "3M", "currency_basis": "local",
        "rule_version": "coverage_audit_v2_phase1", "phase": "Phase 1 数据模型与覆盖审计",
        "decisions": DECISIONS, "thresholds": THRESHOLDS,
        "themes": rows,
        "regions": [{"region_code": r["region_code"], "name": r["name"], "kind": r["kind"]} for r in db.query(
            "SELECT region_code, name, kind FROM market_regions WHERE enabled=1 ORDER BY display_order")],
        "region_names": region_names,
        "summary": {
            "themes": len(rows),
            "coverage_grade_doc": dict(grade_doc),
            "coverage_grade_proposed": dict(grade_prop),
            "anomaly_counts": dict(anomaly_counts),
            "pilot": {"theme_id": "T13", "theme_name": "芯片与半导体", "state": (migration.get("T13") or {}).get("state")},
            "global_publication": "blocked_waiting_objective_region_weights",
            "global_publication_note": "按决策：等待外部客观区域权重数据源；未录入并审核 objective 区域权重前，不发布任何新版全球综合值，缺失区域不当 0；旧版雷达继续保留展示并标注 legacy_config_v1。",
            "last_sync": latest_sync,
        },
        "notes": {
            "legacy": "旧圆形产业雷达 / 产品管理 / 历史趋势保持原逻辑与原数据；新版使用独立表与 /api/v2，逐主题切换。",
            "t01_t31": "T01 货币与外汇、T31 加密资产与数字金融为全球型主题，不参与国家区域拆分与覆盖等级统计（仅展示数据完整率）。",
            "region_weights": "区域权重表 theme_region_weights 当前为空（等待外部客观数据源）；禁止用产品数量或模型观察权重充当全球权重。",
        },
    }


def get_theme_regions(theme_id: str, period: str = "1W") -> dict | None:
    theme = db.query_one("SELECT * FROM theme WHERE theme_id=? AND theme_level=1", (theme_id,))
    if not theme:
        return None
    if period not in config.PERIOD_KEYS:
        period = "1W"
    cov = get_coverage_themes()
    single = next((x for x in cov["themes"] if x["theme_id"] == theme_id), None)
    mig = db.query_one("SELECT * FROM theme_migration_status WHERE theme_id=?", (theme_id,)) or {}
    products = db.query(
        "SELECT p.product_id, p.product_name, p.ticker, p.exchange, p.region_code, p.listing_region_code, "
        "p.currency, p.asset_type, p.product_role, p.quality_status, p.enabled_global, p.audit_status, "
        "TO2.source_id, TO2.source_symbol FROM product p LEFT JOIN product_source TO2 ON TO2.product_id=p.product_id "
        "AND TO2.priority=(SELECT MIN(priority) FROM product_source s WHERE s.product_id=p.product_id) "
        "WHERE p.theme_id=? AND p.active=1 AND p.product_tier='core_default' ORDER BY p.region_code, p.product_id", (theme_id,))
    weights = indicator_service.get_weights_by_theme().get(theme_id, {})
    obs = {r["product_id"]: r for r in db.query(
        "SELECT product_id, COUNT(*) AS bars, MAX(timestamp) AS last_date FROM market_data WHERE period='1d' GROUP BY product_id")}
    regions = []
    for reg, cnt in (single["region_counts"] if single else {}).items():
        if cnt == 0:
            continue
        rprods = [p for p in products if (p.get("region_code") or "OTHER") == reg]
        valid_prods = [p for p in rprods if (obs.get(p["product_id"]) or {}).get("bars", 0) >= 20]
        regions.append({
            "region_code": reg, "region_name": cov["region_names"].get(reg, reg),
            "product_count": len(rprods), "valid_products": len(valid_prods),
            "region_weight_planned": None,
            "value_status": "pending",
            "note": "新版引擎尚未运行；区域权重等待外部客观数据源，区域收益暂不发布（不以 0 代替）。",
            "products": [{
                "product_id": p["product_id"], "product_name": p["product_name"], "ticker": p.get("ticker"),
                "exchange": p.get("exchange"), "region_code": reg, "listing_region_code": p.get("listing_region_code"),
                "currency": p.get("currency"), "asset_type": p.get("asset_type"), "product_role": p.get("product_role"),
                "weight_legacy_pct": round(weights.get(p["product_id"], 0.0), 2),
                "quality_status": p.get("quality_status"), "enabled_global": bool(p.get("enabled_global")),
                "audit_status": p.get("audit_status"), "source_id": p.get("source_id"), "source_symbol": p.get("source_symbol"),
                "bars_count": int((obs.get(p["product_id"]) or {}).get("bars") or 0),
                "last_date": (obs.get(p["product_id"]) or {}).get("last_date"),
            } for p in rprods],
        })
    return {
        "theme_id": theme_id, "theme_name": theme["theme_name"], "period": period, "currency_basis": "local",
        "rule_version": "global_industry_v2_phase1",
        "migration": {"state": mig.get("state"), "pilot": bool(mig.get("pilot")), "note": mig.get("note") or ""},
        "global": {
            "value": None, "publication_status": "blocked_waiting_objective_region_weights",
            "coverage_ratio": None, "valid_regions": 0, "planned_regions": len(regions),
            "warnings": ["等待外部客观区域权重数据源与新版计算引擎；当前不发布新版全球综合值（旧版圆形雷达保持不变）。"],
            "weights": [],
        },
        "regions": regions,
        "legacy_compare": single,
    }



def get_theme_products(theme_id: str, region: str | None = None) -> dict:
    theme = db.query_one("SELECT * FROM theme WHERE theme_id=? AND theme_level=1", (theme_id,))
    if not theme:
        return None
    sql = ("SELECT p.product_id, p.product_name, p.ticker, p.exchange, p.region_code, p.listing_region_code, "
           "p.currency, p.asset_type, p.market_type, p.product_role, p.product_tier, p.quality_status, "
           "p.enabled_global, p.audit_status, p.adjustment_method, p.history_start, p.last_update, p.exposure_group, "
           "s.source_id, s.source_symbol, w.weight AS legacy_weight "
           "FROM product p LEFT JOIN product_source s ON s.product_id=p.product_id AND s.priority=(SELECT MIN(priority) FROM product_source x WHERE x.product_id=p.product_id) "
           "LEFT JOIN product_weight w ON w.theme_id=p.theme_id AND w.product_id=p.product_id "
           "WHERE p.theme_id=? AND p.active=1 ")
    params: list = [theme_id]
    if region and region not in ("all", "全部"):
        sql += "AND p.region_code=? "
        params.append(region)
    sql += "ORDER BY p.product_tier, p.region_code, p.product_id"
    rows = db.query(sql, tuple(params))
    return {"theme_id": theme_id, "theme_name": theme["theme_name"], "region": region or "全部",
            "products": rows, "note": "默认核心产品参与旧版计算；新版全球引擎仅使用 enabled_global=1 且审核通过的产品；当前所有产品 enabled_global=0（等待模型/权重审核）。"}


def get_global_matrix(period: str = "1W", currency_basis: str = "local") -> dict:
    if period not in config.PERIOD_KEYS:
        period = "1W"
    cov = get_coverage_themes()
    regions = [r for r in REGION_ORDER if r != "OTHER"]
    cells = []
    for row in cov["themes"]:
        for reg in regions:
            cnt = row["region_counts"].get(reg, 0)
            cells.append({
                "theme_id": row["theme_id"], "theme_name": row["theme_name"], "region_code": reg,
                "value": None, "displayValue": "待发布", "unit": "%", "period": period, "currency_basis": currency_basis,
                "status": "pending" if cnt else "pending_uncovered",
                "note": "新版全球/区域计算待客观区域权重与引擎上线；缺失不显示为 0。" if cnt else "该区域暂无已配置产品（未覆盖）",
            })
    return {"as_of": cov["as_of"], "period": period, "currency_basis": currency_basis,
            "rule_version": "global_industry_v2_phase1", "publication_status": "blocked",
            "regions": regions, "themes": [{"theme_id": r["theme_id"], "theme_name": r["theme_name"], "pilot": r["pilot"]} for r in cov["themes"]],
            "cells": cells,
            "warnings": ["Phase 1 仅完成数据模型与覆盖审计；全球综合/区域表现尚未计算发布（等待外部客观区域权重数据源）。"]}


def get_data_sources_health() -> dict:
    sources = db.query("SELECT * FROM data_source ORDER BY priority, source_id")
    src_products = db.query(
        "SELECT s.source_id, p.product_id, p.product_tier, p.quality_status, p.enabled_global "
        "FROM product_source s JOIN product p ON p.product_id=s.product_id "
        "WHERE s.priority=(SELECT MIN(priority) FROM product_source x WHERE x.product_id=s.product_id)")
    md = {r["source_id"]: r for r in db.query(
        "SELECT source_id, COUNT(*) AS rows, COUNT(DISTINCT product_id) AS products, MAX(timestamp) AS last_date "
        "FROM market_data WHERE period='1d' GROUP BY source_id")}
    latest = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'") or {}).get("m") or ""
    by_src = defaultdict(list)
    for r in src_products:
        by_src[r["source_id"]].append(r)
    out = []
    for s in sources:
        ps = by_src.get(s["source_id"], [])
        if not ps and s["source_id"] not in md:
            continue
        q = Counter(p["quality_status"] or "UNKNOWN" for p in ps)
        n = len(ps)
        with_data = n - q.get("INVALID", 0)
        out.append({
            "source_id": s["source_id"], "name": s.get("name"), "kind": s.get("kind"), "priority": s.get("priority"),
            "note": s.get("note") or "", "enabled": bool(s.get("enabled")),
            "primary_products": n, "valid_products": with_data,
            "availability_ratio": round(with_data / n, 4) if n else None,
            "quality_counts": dict(q),
            "stale_products": q.get("STALE", 0), "invalid_products": q.get("INVALID", 0),
            "market_data_products": (md.get(s["source_id"]) or {}).get("products"),
            "market_data_rows": (md.get(s["source_id"]) or {}).get("rows"),
            "last_observation_date": (md.get(s["source_id"]) or {}).get("last_date"),
            "freshness_days": ((date.fromisoformat(latest) - date.fromisoformat((md.get(s["source_id"]) or {}).get("last_date"))).days
                               if latest and (md.get(s["source_id"]) or {}).get("last_date") else None),
            "license_status": "public_free_public_interface（公开接口，不代表允许商业长期抓取/再分发，待法务确认）",
        })
    out.sort(key=lambda x: (-(x["primary_products"] or 0), x["source_id"]))
    last_sync = db.query_one("SELECT * FROM sync_log WHERE source_id LIKE 'sync_all%' ORDER BY id DESC LIMIT 1")
    logs = db.query("SELECT * FROM sync_log ORDER BY id DESC LIMIT 10")
    return {
        "as_of": latest, "phase": "Phase 1 数据源健康（基于产品主源与行情观测）",
        "data_sources": out,
        "summary": {
            "sources": len(out),
            "products_missing_data": sum(1 for p in db.query("SELECT quality_status FROM product WHERE active=1") if p["quality_status"] == "INVALID"),
            "products_stale": sum(1 for p in db.query("SELECT quality_status FROM product WHERE active=1") if p["quality_status"] == "STALE"),
            "last_sync": last_sync,
        },
        "recent_sync_logs": logs,
        "notes": [
            "成功率/失败次数：现有同步仅记录整轮 sync_all 日志（单源失败保留旧行情），暂无逐源成功率历史；后续 Phase 3 增加逐源同步统计。",
            "延迟按最新观测日与全局行情日差值计算；公开免费源均为延迟数据；license_status 需人工/法务确认商业使用与再分发权限。",
        ],
    }
