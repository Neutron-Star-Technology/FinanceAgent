# -*- coding: utf-8 -*-
"""Phase 0 全球产业覆盖审计脚本（只读数据库，不修改任何生产数据/计算逻辑）。

输出目录：code/audit/
  - audit_summary.json
  - theme_coverage.csv
  - product_inventory.csv
  - data_source_distribution.csv
  - global_vs_cn_diff.csv
  - overseas_supplement_candidates.csv
"""
from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

from app import config, db
from app.services import indicator_service, market_service

OUT = config.CODE_ROOT / "audit"
THRESHOLDS = {
    "cn_weight_high": 0.60, "cn_weight_severe": 0.70, "us_weight_high": 0.60,
    "single_region_dominant": 0.80, "source_concentration": 0.80,
    "stale_days": 14, "global_cn_similar_pp": 0.5, "min_valid_products": 2,
    "valid_min_bars": 20, "history_ready_3m_bars": 64,
    "coverage_grade": {"A_valid_products": 3, "A_completeness": 0.95, "B_valid_products": 2, "B_completeness": 0.90, "C_completeness": 0.70},
}
REGION_LABELS = {"CN": "中国", "US": "美国", "EU": "欧洲", "JP": "日本", "KR": "韩国", "TW": "中国台湾",
                 "IN": "印度", "HK": "中国香港", "CA": "加拿大", "AU": "澳大利亚",
                 "GLOBAL": "全球/跨国", "OTHER": "其他"}
REGION_ORDER = ["CN", "US", "EU", "JP", "KR", "TW", "IN", "HK", "GLOBAL", "OTHER"]
EXCHANGE_TO_REGION = {}
for ex in config.CN_EXCHANGES:
    EXCHANGE_TO_REGION[ex] = "CN"
for ex in config.US_EXCHANGES:
    EXCHANGE_TO_REGION[ex] = "US"
EXCHANGE_TO_REGION.update({"HKEX": "HK", "TSE": "JP", "LSE": "EU", "XETRA": "EU", "EURONEXT": "EU",
                           "KRX": "KR", "TWSE": "TW", "NSE": "IN", "BSE": "IN", "TSX": "CA", "ASX": "AU",
                           "OTC": "GLOBAL", "CRYPTO": "GLOBAL"})
COMMODITY_EXCHANGES = {"COMEX", "NYMEX", "CBOT", "CME", "ICE"}
# 底层暴露初判（审计用，需人工复核；仅对“交易所归属≠底层产业暴露”的已知产品做覆盖）
GLOBAL_EXPOSURE_TICKERS = {"GLD", "PPLT", "ROBO", "BOTZ", "DRIV", "AIQ", "DTCR", "ICLN", "HYDR", "UFO", "ARKX"}
# 半导体试点候选池（待 Phase 2 逐只核验；当前不进入数据库）
SEMI_CANDIDATES = [
    ("US", "VanEck半导体ETF", "SMH", "NASDAQ", "USD", "etf", "核心代表产品", "sina_us", "美国半导体行业ETF，与已配置SOXX互补/SOXX替代候选"),
    ("US", "英伟达", "NVDA", "NASDAQ", "USD", "stock", "核心代表产品", "sina_us", "AI算力芯片设计龙头（美国）"),
    ("US", "AMD", "AMD", "NASDAQ", "USD", "stock", "核心代表产品", "sina_us", "CPU/GPU芯片设计（美国）"),
    ("US", "博通", "AVGO", "NASDAQ", "USD", "stock", "核心代表产品", "sina_us", "半导体/网络芯片（美国）"),
    ("US", "美光科技", "MU", "NASDAQ", "USD", "stock", "核心代表产品", "sina_us", "存储芯片（美国）"),
    ("US", "应用材料", "AMAT", "NASDAQ", "USD", "stock", "核心代表产品", "sina_us", "半导体设备（美国）"),
    ("US", "泛林集团", "LRCX", "NASDAQ", "USD", "stock", "核心代表产品", "sina_us", "半导体设备（美国）"),
    ("US", "科磊", "KLAC", "NASDAQ", "USD", "stock", "核心代表产品", "sina_us", "半导体设备/检测（美国）"),
    ("US", "台积电ADR", "TSM", "NYSE", "USD", "stock", "核心代表产品", "sina_us", "晶圆制造；为台湾企业的美股ADR（需明确区域归属口径：台湾暴露/USD计价）"),
    ("US", "阿斯麦ADR", "ASML", "NASDAQ", "USD", "stock", "核心代表产品", "sina_us", "光刻机设备；欧洲（荷兰）企业美股ADR（需明确区域归属口径）"),
    ("TW", "元大台湾50ETF(区域基准)", "EWT", "AMEX", "USD", "etf", "区域基准产品", "sina_us", "美国上市台湾宽基ETF，非纯半导体（仅作区域基准/辅助，不冒充行业暴露）"),
    ("KR", "iShares韩国ETF(区域基准)", "EWY", "AMEX", "USD", "etf", "区域基准产品", "sina_us", "美国上市韩国宽基ETF，非纯半导体（仅作区域基准/辅助）"),
    ("JP", "iShares日本ETF(区域基准)", "EWJ", "AMEX", "USD", "etf", "区域基准产品", "sina_us", "美国上市日本宽基ETF，非纯半导体（仅作区域基准/辅助）"),
    ("EU", "iShares欧洲ETF系列(区域基准)", "EWG/EWU/EWQ", "AMEX", "USD", "etf", "区域基准产品", "sina_us", "美国上市欧洲国家宽基ETF，非纯半导体（仅作区域基准）"),
    ("TW", "台积电(台股)", "2330", "TWSE", "TWD", "stock", "核心代表产品", "待核验(eastmoney? 需验证)", "台股本地计价与本地市场表现；当前免费源未确认支持TWSE日K"),
    ("KR", "三星电子", "005930", "KRX", "KRW", "stock", "核心代表产品", "待核验(eastmoney? 需验证)", "韩国存储/半导体；当前免费源未确认支持KRX日K"),
    ("KR", "SK海力士", "000660", "KRX", "KRW", "stock", "核心代表产品", "待核验(eastmoney? 需验证)", "韩国存储芯片；当前免费源未确认支持KRX日K"),
    ("JP", "东京电子", "8035", "TSE", "JPY", "stock", "核心代表产品", "待核验(eastmoney? 需验证)", "日本半导体设备；当前免费源未确认支持TSE日K"),
    ("JP", "爱德万测试", "6857", "TSE", "JPY", "stock", "核心代表产品", "待核验(eastmoney? 需验证)", "日本半导体测试设备；当前免费源未确认支持TSE日K"),
    ("EU", "阿斯麦(阿姆斯特丹)", "ASML", "XETRA/EURONEXT", "EUR", "stock", "核心代表产品", "待核验(eastmoney? 需验证)", "欧洲本地上市半导体设备；当前免费源未确认支持欧股日K"),
]


def _listing_region(exchange: str | None) -> str:
    return EXCHANGE_TO_REGION.get((exchange or "").strip(), "OTHER")


def _exposure_region(p: dict) -> tuple[str, str]:
    """返回 (exposure_region, basis)。审计初判，需人工复核。"""
    ex = (p.get("exchange") or "").strip()
    ticker = (p.get("ticker") or "").upper()
    theme = p.get("theme_id")
    if theme == "T01":
        return "GLOBAL", "外汇/美元指数：全球市场（非单一国家产业）"
    if p.get("asset_type") == "crypto" or theme == "T31":
        return "GLOBAL", "加密资产：全球24h资产（美股ETF/信托仅上市地在美国）"
    if ex in COMMODITY_EXCHANGES:
        return "GLOBAL", "商品期货（全球定价商品；交易所位于美国）"
    if ticker in GLOBAL_EXPOSURE_TICKERS:
        return "GLOBAL", "美国上市全球行业ETF（底层跨区域，非美国单一暴露）"
    return _listing_region(ex), "按交易所/公司主营初判"


def _grade(valid: int, completeness: float) -> str:
    """按需求文档初始阈值的数据完整率覆盖等级（只看有效产品数与完整率）。"""
    g = THRESHOLDS["coverage_grade"]
    if valid == 0 or completeness < g["C_completeness"]:
        return "D"
    if valid >= g["A_valid_products"] and completeness >= g["A_completeness"]:
        return "A"
    if valid >= g["B_valid_products"] and completeness >= g["B_completeness"]:
        return "B"
    return "C"


def _global_grade(valid: int, completeness: float, region_kinds: int) -> str:
    """建议增强版“全球代表性覆盖等级”：在完整率基础上纳入区域多样性（避免 5 个中国产品也得 A）。"""
    g = THRESHOLDS["coverage_grade"]
    if valid == 0 or completeness < g["C_completeness"]:
        return "D"
    if valid >= g["A_valid_products"] and completeness >= g["A_completeness"] and region_kinds >= 3:
        return "A"
    if valid >= g["B_valid_products"] and completeness >= g["B_completeness"] and region_kinds >= 2:
        return "B"
    return "C"


def _write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def run() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    themes = db.query("SELECT * FROM theme WHERE theme_level=1 ORDER BY display_order, theme_id")
    subs = db.query("SELECT * FROM theme WHERE theme_level=2 ORDER BY parent_theme_id, display_order")
    products = db.query("SELECT p.*, t.theme_name FROM product p LEFT JOIN theme t ON t.theme_id=p.theme_id ORDER BY p.theme_id, p.product_tier, p.product_id")
    weights = indicator_service.get_weights_by_theme()
    # latest weight per (theme, product) plain dict
    wmap_flat = {}
    for tid, m in weights.items():
        for pid, w in m.items():
            wmap_flat[(tid, pid)] = float(w)

    src_rows = db.query("SELECT * FROM product_source ORDER BY product_id, priority")
    src_by_pid = defaultdict(list)
    for r in src_rows:
        src_by_pid[r["product_id"]].append(r)

    obs_rows = db.query(
        "SELECT product_id, COUNT(*) AS bars, MIN(timestamp) AS first_date, MAX(timestamp) AS last_date "
        "FROM market_data WHERE period='1d' GROUP BY product_id")
    obs = {r["product_id"]: r for r in obs_rows}
    latest_global = (db.query_one("SELECT MAX(timestamp) AS m FROM market_data WHERE period='1d'") or {}).get("m") or ""
    latest_date = date.fromisoformat(latest_global) if latest_global else date.today()

    core_by_theme = defaultdict(list)
    for p in products:
        if not p.get("active"):
            continue
        if p.get("product_tier", "core_default") == "core_default":
            core_by_theme[p["theme_id"]].append(p)

    # global vs cn radar results
    periods = ["1W", "1M", "3M"]
    radar = {}
    for mk in ("global", "cn"):
        for pk in periods:
            radar[(mk, pk)] = {x["id"]: x for x in market_service.get_radar(pk, "return_rate", "theme", None, mk)["items"]}

    theme_rows, diff_rows = [], []
    anomalies = defaultdict(list)
    grade_count = Counter()
    proposed_grade_count = Counter()
    region_matrix_rows, cn_weight_rows, dq_rows = [], [], []
    src_primary_count = Counter()
    src_theme_map = defaultdict(set)
    src_region_map = defaultdict(Counter)
    missing_weight_products = []
    listing_none_products = []
    exposure_changed = []

    for t in themes:
        tid = t["theme_id"]
        cps = core_by_theme.get(tid, [])
        sub_ids = [s["theme_id"] for s in subs if s["parent_theme_id"] == tid]
        region_counts = Counter()
        region_weights = defaultdict(float)
        total_weight = 0.0
        missing_weight = 0
        sources = Counter()
        valid_products = 0
        ready_3m = 0
        bars_list = []
        last_dates = []
        missing_currency = 0
        valid_names = []
        for p in cps:
            pid = p["product_id"]
            lreg = _listing_region(p.get("exchange"))
            ereg, basis = _exposure_region(p)
            region_counts[ereg] += 1
            if lreg != ereg:
                exposure_changed.append({"product_id": pid, "name": p["product_name"], "theme_id": tid,
                                         "listing_region": lreg, "exposure_region": ereg, "basis": basis})
            if lreg == "OTHER":
                listing_none_products.append({"product_id": pid, "name": p["product_name"], "exchange": p.get("exchange"), "theme_id": tid})
            w = wmap_flat.get((tid, pid))
            if w is None:
                missing_weight += 1
                missing_weight_products.append({"product_id": pid, "name": p["product_name"], "theme_id": tid})
            else:
                region_weights[ereg] += w
                total_weight += w
            if not (p.get("currency") or "").strip():
                missing_currency += 1
            o = obs.get(pid) or {}
            bars = int(o.get("bars") or 0)
            bars_list.append(bars)
            ld = o.get("last_date")
            if ld:
                last_dates.append(ld)
                stale_days = (latest_date - date.fromisoformat(ld)).days
            else:
                stale_days = 9999
            is_valid = bars >= THRESHOLDS["valid_min_bars"] and stale_days <= THRESHOLDS["stale_days"]
            if is_valid:
                valid_products += 1
                valid_names.append(p["product_name"])
            if bars >= THRESHOLDS["history_ready_3m_bars"] and is_valid:
                ready_3m += 1
            srcs = src_by_pid.get(pid) or []
            primary = srcs[0] if srcs else None
            if primary:
                sid = primary["source_id"]
                sources[sid] += 1
                src_primary_count[sid] += 1
                src_theme_map[sid].add(tid)
                src_region_map[sid][ereg] += 1
        total_core = len(cps)
        completeness = round(valid_products / total_core, 4) if total_core else 0.0
        history_3m_completeness = round(ready_3m / total_core, 4) if total_core else 0.0
        cn_share = round(region_weights.get("CN", 0.0) / total_weight, 4) if total_weight > 0 else None
        us_share = round(region_weights.get("US", 0.0) / total_weight, 4) if total_weight > 0 else None
        share_items = {r: (round(region_weights.get(r, 0.0) / total_weight, 4) if total_weight > 0 else 0.0)
                       for r in REGION_ORDER if region_counts.get(r)}
        max_region = max(share_items.items(), key=lambda kv: kv[1]) if share_items else (None, 0.0)
        max_src = max(sources.items(), key=lambda kv: kv[1]) if sources else (None, 0)
        max_src_share = round(max_src[1] / total_core, 4) if total_core else 0.0
        grade = _grade(valid_products, completeness)
        grade_count[grade] += 1
        region_kinds = len(region_counts)
        pgrade = _global_grade(valid_products, completeness, region_kinds)
        proposed_grade_count[pgrade] += 1
        flags = []
        if total_core and region_counts.get("CN", 0) == total_core:
            flags.append("仅中国产品（无海外产品）")
            anomalies["themes_only_cn"].append({"theme_id": tid, "theme_name": t["theme_name"]})
        if cn_share is not None and cn_share > THRESHOLDS["cn_weight_severe"]:
            flags.append(f"中国权重过高(>{int(THRESHOLDS['cn_weight_severe']*100)}%)")
            anomalies["cn_weight_over_70"].append({"theme_id": tid, "theme_name": t["theme_name"], "cn_weight_share": cn_share})
        elif cn_share is not None and cn_share > THRESHOLDS["cn_weight_high"]:
            flags.append(f"中国权重偏高(>{int(THRESHOLDS['cn_weight_high']*100)}%)")
        anomalies["cn_weight_over_60_check"].append((tid, t["theme_name"], cn_share)) if cn_share is not None and cn_share > THRESHOLDS["cn_weight_high"] else None
        if us_share is not None and us_share > THRESHOLDS["us_weight_high"]:
            flags.append(f"美国权重过高(>{int(THRESHOLDS['us_weight_high']*100)}%)")
            anomalies["us_weight_over_60"].append({"theme_id": tid, "theme_name": t["theme_name"], "us_weight_share": us_share})
        if max_region[0] and max_region[1] > THRESHOLDS["single_region_dominant"]:
            flags.append(f"单一区域主导({max_region[0]} {max_region[1]:.0%})")
            anomalies["single_region_dominant"].append({"theme_id": tid, "theme_name": t["theme_name"], "region": max_region[0], "share": max_region[1]})
        for reg_key, label in (("US", "缺少美国产品"), ("EU", "缺少欧洲产品"), ("JP", "缺少日本产品"), ("KR", "缺少韩国产品"), ("TW", "缺少中国台湾产品"), ("IN", "缺少印度产品")):
            if region_counts.get(reg_key, 0) == 0:
                anomalies["missing_" + reg_key.lower()].append({"theme_id": tid, "theme_name": t["theme_name"]})
                if reg_key in ("US", "EU", "JP", "KR", "TW"):
                    flags.append(label)
        if not region_counts.get("JP") and not region_counts.get("KR"):
            anomalies["missing_jp_kr"].append({"theme_id": tid, "theme_name": t["theme_name"]})
        if max_src_share >= THRESHOLDS["source_concentration"]:
            flags.append(f"数据源集中({max_src[0]} {max_src_share:.0%})")
            anomalies["source_concentrated"].append({"theme_id": tid, "theme_name": t["theme_name"], "source_id": max_src[0], "share": max_src_share})
        stale_products = [p["product_name"] for p in cps if (p["product_id"] not in obs) or ((latest_date - date.fromisoformat(obs[p["product_id"]]["last_date"])).days > THRESHOLDS["stale_days"])]
        if stale_products:
            flags.append(f"行情陈旧/缺失({len(stale_products)})")
            anomalies["stale_themes"].append({"theme_id": tid, "theme_name": t["theme_name"], "products": stale_products})
        if valid_products < THRESHOLDS["min_valid_products"]:
            flags.append(f"有效产品不足({valid_products})")
            anomalies["insufficient_products"].append({"theme_id": tid, "theme_name": t["theme_name"], "valid": valid_products})
        # global vs cn through radar values
        gvals, cvals = {}, {}
        diffs = []
        identical_all = True
        for pk in periods:
            gv = (radar[("global", pk)].get(tid) or {}).get("value")
            cv = (radar[("cn", pk)].get(tid) or {}).get("value")
            gvals[pk], cvals[pk] = gv, cv
            if gv is None or cv is None:
                diff = None
                identical_all = False
            else:
                diff = round(gv - cv, 4)
                diffs.append(abs(diff))
                if diff != 0:
                    identical_all = False
            diff_rows.append([tid, t["theme_name"], pk, gv, cv, diff])
        avg_diff = round(sum(diffs) / len(diffs), 4) if diffs else None
        similar = bool(identical_all or (avg_diff is not None and avg_diff < THRESHOLDS["global_cn_similar_pp"] and len(diffs) == len(periods)))
        if identical_all:
            anomalies["global_cn_identical"].append({"theme_id": tid, "theme_name": t["theme_name"]})
        elif similar:
            anomalies["global_cn_similar"].append({"theme_id": tid, "theme_name": t["theme_name"], "avg_abs_diff_pp": avg_diff})
        if identical_all or similar:
            flags.append("全球与中国高度相似" if not identical_all else "全球与中国完全相同")
        if valid_products < total_core:
            flags.append(f"数据完整率{completeness:.0%}")
        src_str = "; ".join(f"{k}:{v}" for k, v in sources.most_common())
        reg_str = "; ".join(f"{k}={region_counts[k]}" for k in REGION_ORDER if region_counts.get(k))
        wshare_str = "; ".join(f"{k}={share_items[k]:.1%}" for k in REGION_ORDER if k in share_items)
        theme_rows.append([
            tid, t["theme_name"], total_core, valid_products, ready_3m, completeness, history_3m_completeness,
            round(total_weight, 2), missing_weight, missing_currency, reg_str, wshare_str,
            cn_share if cn_share is not None else "", us_share if us_share is not None else "",
            max_region[0] or "", round(max_region[1], 4),
            src_str, max_src_share, min(last_dates) if last_dates else "", max(last_dates) if last_dates else "",
            min(bars_list) if bars_list else 0, round(sum(bars_list) / len(bars_list), 1) if bars_list else 0,
            grade, " | ".join(flags),
            gvals["3M"], cvals["3M"], round(gvals["3M"] - cvals["3M"], 4) if gvals["3M"] is not None and cvals["3M"] is not None else "",
            gvals["1M"], cvals["1M"], gvals["1W"], cvals["1W"],
            "identical" if identical_all else ("similar" if similar else "different"),
            len(sub_ids), pgrade, region_kinds,
        ])
        region_matrix_rows.append([tid, t["theme_name"]] + [region_counts.get(k, 0) for k in ["CN", "US", "EU", "JP", "KR", "TW", "IN", "HK", "GLOBAL", "OTHER"]] + [pgrade])
        cn_weight_rows.append([tid, t["theme_name"], total_core, round(total_weight, 2), round(region_weights.get("CN", 0.0), 2),
                               f"{cn_share:.2%}" if cn_share is not None else "", f"{us_share:.2%}" if us_share is not None else "",
                               " | ".join(flags)])
        dq_rows.append([tid, t["theme_name"], total_core, valid_products, completeness, ready_3m, history_3m_completeness,
                        min(last_dates) if last_dates else "", max(last_dates) if last_dates else "", min(bars_list) if bars_list else 0,
                        missing_weight, missing_currency, len(stale_products), grade, pgrade, "; ".join(f"{k}:{v}" for k, v in sources.most_common())])

    _write_csv(OUT / "theme_coverage.csv", [
        "theme_id", "theme_name", "core_total", "valid_products", "history_ready_3m", "data_completeness", "history_3m_completeness",
        "weight_sum", "missing_weight_count", "missing_currency_count", "region_counts", "region_weight_shares",
        "cn_weight_share", "us_weight_share", "max_region", "max_region_share", "primary_sources", "max_source_share",
        "latest_date_min", "latest_date_max", "min_bars", "avg_bars", "coverage_grade", "flags",
        "global_3m", "cn_3m", "diff_3m", "global_1m", "cn_1m", "global_1w", "cn_1w", "global_cn_class", "sub_theme_count",
        "global_coverage_grade_proposed", "exposure_region_kinds",
    ], theme_rows)
    _write_csv(OUT / "global_vs_cn_diff.csv",
               ["theme_id", "theme_name", "period", "global_value", "cn_value", "diff_pp"], diff_rows)
    _write_csv(OUT / "region_matrix.csv",
               ["theme_id", "theme_name", "CN", "US", "EU", "JP", "KR", "TW", "IN", "HK", "GLOBAL", "OTHER", "global_coverage_grade_proposed"],
               region_matrix_rows)
    _write_csv(OUT / "china_weight_report.csv",
               ["theme_id", "theme_name", "core_total", "weight_sum", "cn_weight_sum", "cn_weight_share", "us_weight_share", "flags"],
               cn_weight_rows)
    _write_csv(OUT / "data_quality_report.csv",
               ["theme_id", "theme_name", "core_total", "valid_products", "data_completeness", "history_ready_3m", "history_3m_completeness",
                "latest_date_min", "latest_date_max", "min_bars", "missing_weight", "missing_currency", "stale_or_missing_products",
                "coverage_grade_doc_rule", "global_coverage_grade_proposed", "primary_sources"],
               dq_rows)

    # product inventory
    inv_rows = []
    primary_source_rows = []
    for p in products:
        pid = p["product_id"]
        if not p.get("active"):
            continue
        tid = p["theme_id"]
        tier = p.get("product_tier", "core_default")
        lreg = _listing_region(p.get("exchange"))
        ereg, basis = _exposure_region(p)
        o = obs.get(pid) or {}
        bars = int(o.get("bars") or 0)
        ld = o.get("last_date") or ""
        stale_days = (latest_date - date.fromisoformat(ld)).days if ld else ""
        valid = bool(ld and bars >= THRESHOLDS["valid_min_bars"] and stale_days != "" and int(stale_days) <= THRESHOLDS["stale_days"])
        w = wmap_flat.get((tid, pid)) if tier == "core_default" else None
        srcs = src_by_pid.get(pid) or []
        primary = srcs[0] if srcs else None
        if primary:
            primary_source_rows.append((primary["source_id"], tid, ereg, pid))
        inv_rows.append([
            pid, p["product_name"], p.get("ticker") or "", tid, p.get("theme_name") or "", p.get("sub_theme_id") or "", tier,
            p.get("product_role") or "", p.get("exchange") or "", lreg, ereg, basis,
            p.get("currency") or "", p.get("quote_unit") or "", p.get("asset_type") or "", p.get("market_type") or "",
            f"{w:.2f}" if w is not None else ("" if tier == "core_default" else "no_default_weight"),
            primary["source_id"] if primary else "", primary["source_symbol"] if primary else "",
            bars, o.get("first_date") or "", ld, stale_days, valid, bool(bars >= THRESHOLDS["history_ready_3m_bars"] and valid),
            int(bool(p.get("benchmark_flag"))), p.get("notes") or "",
        ])
    _write_csv(OUT / "product_inventory.csv", [
        "product_id", "product_name", "ticker", "theme_id", "theme_name", "sub_theme_id", "product_tier", "product_role",
        "exchange", "listing_region", "exposure_region", "exposure_basis", "currency", "quote_unit", "asset_type", "market_type",
        "weight_pct", "primary_source_id", "primary_source_symbol", "bars_count", "first_date", "last_date", "stale_days",
        "valid", "history_ready_3m", "benchmark_flag", "notes",
    ], inv_rows)

    # data source distribution
    md_rows = db.query("SELECT source_id, COUNT(*) AS rows, COUNT(DISTINCT product_id) AS products, MIN(timestamp) AS first_date, MAX(timestamp) AS last_date FROM market_data WHERE period='1d' GROUP BY source_id")
    md_map = {r["source_id"]: r for r in md_rows}
    ds_rows = []
    for sid, n in src_primary_count.most_common():
        regs = Counter()
        for x in primary_source_rows:
            if x[0] == sid:
                regs[x[2]] += 1
        m = md_map.get(sid) or {}
        ds_rows.append([sid, n, len(src_theme_map[sid]), "; ".join(f"{k}={v}" for k, v in regs.most_common()),
                        m.get("products", ""), m.get("rows", ""), m.get("first_date", ""), m.get("last_date", "")])
    _write_csv(OUT / "data_source_distribution.csv",
               ["source_id", "primary_products", "themes_covered", "primary_products_by_region", "market_data_products", "market_data_rows", "first_date", "last_date"], ds_rows)

    # overseas candidate pool
    cand_rows = []
    for reg, name, sym, ex, cur, atype, role, provider, note in SEMI_CANDIDATES:
        cand_rows.append(["T13", "芯片与半导体", reg, name, sym, ex, cur, atype, role, provider, "待核验", note])
    _write_csv(OUT / "overseas_supplement_candidates.csv",
               ["theme_id", "theme_name", "target_region", "candidate_name", "symbol", "exchange", "currency", "asset_type", "product_role", "planned_provider", "verification_status", "rationale_note"], cand_rows)

    # summary
    summary = {
        "generated_at": latest_global,
        "scope": {"themes_l1": len(themes), "sub_themes": len(subs), "products_total_active": sum(1 for p in products if p.get("active")),
                  "core_products": sum(len(v) for v in core_by_theme.values()),
                  "extended_products": sum(1 for p in products if p.get("active") and p.get("product_tier") == "extended")},
        "thresholds": THRESHOLDS,
        "region_labels": REGION_LABELS,
        "listing_region_counts_core": dict(Counter(_listing_region(p.get("exchange")) for p in products if p.get("active") and p.get("product_tier") == "core_default")),
        "exposure_region_counts_core": dict(Counter(_exposure_region(p)[0] for p in products if p.get("active") and p.get("product_tier") == "core_default")),
        "coverage_grade_distribution_doc_rule": dict(grade_count),
        "coverage_grade_distribution_proposed": dict(proposed_grade_count),
        "primary_source_distribution": dict(src_primary_count),
        "data_quality": {
            "products_without_data": sum(1 for p in products if p.get("active") and not (obs.get(p["product_id"]) or {}).get("bars")),
            "products_history_lt_20": sum(1 for p in products if p.get("active") and int((obs.get(p["product_id"]) or {}).get("bars") or 0) < 20),
            "products_history_lt_64": sum(1 for p in products if p.get("active") and int((obs.get(p["product_id"]) or {}).get("bars") or 0) < 64),
            "missing_weight_core": missing_weight_products,
            "missing_currency_core": 0,
            "listing_region_unassigned_core": listing_none_products,
            "listing_vs_exposure_mismatch_count": len(exposure_changed),
            "listing_vs_exposure_mismatch": exposure_changed[:30],
            "weight_sum_issues": [t["theme_id"] for t in themes if abs(sum(wmap_flat.get((t["theme_id"], p["product_id"]), 0.0) for p in core_by_theme.get(t["theme_id"], [])) - 100.0) > 0.01],
            "market_latest_date": latest_global,
        },
        "anomalies": {k: v for k, v in anomalies.items() if k != "cn_weight_over_60_check"},
        "anomaly_counts": {k: len(v) for k, v in anomalies.items() if k != "cn_weight_over_60_check"},
        "candidates_preview": {"theme_id": "T13", "count": len(SEMI_CANDIDATES), "note": "全部为待核验候选，未写入数据库/未进入计算；半导体试点详见 overseas_supplement_candidates.csv"},
    }
    (OUT / "audit_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return summary


if __name__ == "__main__":
    s = run()
    print(json.dumps({k: s[k] for k in ("generated_at", "scope", "listing_region_counts_core", "exposure_region_counts_core",
                                        "coverage_grade_distribution_doc_rule", "coverage_grade_distribution_proposed", "primary_source_distribution", "data_quality",
                                        "anomaly_counts")}, ensure_ascii=False, indent=2)[:6000])
