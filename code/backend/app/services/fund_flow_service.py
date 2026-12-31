# -*- coding: utf-8 -*-
"""V2.1 全球资金流向：ETF份额采集、申赎估算（B级）、季度规模代理（C级）、
全球资金配置矩阵与产业资金轮动、流动性环境分维度重组。

核心原则（与需求说明书一致）：
- 真实流量优先：B级=份额变化×参考净值（以收盘价近似）；C级=季度规模变化（含净值影响）。
- 不同层级不混算：B/C 不合并，缺失不填零、不显示为中性。
- 海外市场暂无公开份额数据源，一律标注"待接入"，不用其他数据顶替。
"""
from __future__ import annotations

import json
import re
import threading
import time
from datetime import date, timedelta

from .. import config, db
from ..providers import eastmoney
from ..providers.base import ProviderError, http_get, throttle
from ..utils import now_iso

PERIODS = ("1D", "1W", "1M", "3M", "6M", "1Y")
ASSET_TYPES = ("股票", "债券", "商品", "货币")
# 配置矩阵/流向分布仅展示有份额数据源的去向市场；海外市场拿不到公开份额数据，不列入矩阵（说明文字中标注待接入）
MATRIX_REGIONS = ("中国内地", "中国香港")
PENDING_REGIONS = ("美国", "欧洲", "日本", "韩国", "中国台湾", "印度", "新兴市场")
REGION_WITH_DATA = ("中国内地", "中国香港")

GRADE_META = {
    "A": {"name": "真实统计流量", "desc": "官方国际收支交易流、基金官方申赎，可作为正式流量展示"},
    "B": {"name": "可计算的流量估算", "desc": "ETF份额变化乘以参考净值，必须标注估算方法"},
    "C": {"name": "持仓或配置代理", "desc": "管理规模变化，含价格影响，不得直接称为净流量"},
    "D": {"name": "市场活跃度代理", "desc": "成交额、价格、波动率，只能作为辅助观察"},
}

SOURCE_NAMES = {
    "sse_etf_share": "上海证券交易所·ETF份额日报",
    "szse_etf_share": "深圳证券交易所·ETF当前规模",
    "eastmoney_close": "东方财富·ETF收盘价",
    "eastmoney_fund_scale": "天天基金·基金规模（季度）",
    # 流动性环境页沿用的代理源
    "eastmoney": "东方财富",
    "eastmoney_macro": "东方财富·宏观报表",
    "eastmoney_dc": "东方财富·数据中心",
    "sina_us": "新浪财经·美股",
    "sina_cn": "新浪财经·A股",
    "sina_hf": "新浪财经·外盘期货",
    "sina_fx": "新浪财经·外汇",
}

QUALITY_LABELS = {
    "available": "正常可用",
    "delayed": "数据延迟",
    "partial": "部分可用",
    "stale": "数据过期",
    "failed": "获取失败",
    "not_published": "尚未发布",
    "license_blocked": "授权限制",
    "not_supported": "暂无可用来源（待接入）",
    "accumulating": "自接入日起累积",
}

METHOD_NOTE_B = ("估算净申购 = 份额变化 × 参考净值；参考净值以当日收盘价近似，"
                 "未剔除折溢价与汇率影响；份额与净值按同一交易日匹配。")
DISCLAIMER = ("资金数据仅用于观察：B级为按公开份额估算的申赎流量，不是经托管核对的真实申赎；"
              "C级规模变化含净值涨跌影响；成交额与流动性指标不能推断资金流向。缺失数据不填零、不伪造。")

_SSE_URL = "http://query.sse.com.cn/commonQuery.do"
_SZSE_URL = "http://www.szse.cn/api/report/ShowReport/data"
_SSE_SQL = "COMMON_SSE_ZQPZ_ETFZL_XXPL_ETFGM_SEARCH_L"

_sync_lock = threading.Lock()
_ENTITY_CACHE: dict = {"stamp": None, "rows": []}


# ---------------------------------------------------------------- 基础查询

def _seed() -> dict:
    path = config.SEED_DIR / "fund_entities.json"
    if not path.exists():
        return {"sources": [], "entities": []}
    return json.loads(path.read_text(encoding="utf-8"))


def fund_sources() -> list[dict]:
    return list(_seed().get("sources") or [])


def entities(active_only: bool = True) -> list[dict]:
    sql = "SELECT * FROM fund_entity"
    if active_only:
        sql += " WHERE active=1"
    sql += " ORDER BY display_order, entity_id"
    rows = db.query(sql)
    return rows


def _entity_map() -> dict[str, dict]:
    return {e["entity_id"]: e for e in entities()}


def _theme_names() -> dict[str, str]:
    rows = db.query("SELECT theme_id, theme_name FROM theme WHERE theme_level=1 ORDER BY theme_id")
    return {r["theme_id"]: r["theme_name"] for r in rows}


def _look(period: str) -> int:
    return config.PERIOD_LOOKBACK.get(period or "1W", 5)


def _flow_dates(limit: int = 520, as_of: str | None = None) -> list[str]:
    if as_of:
        rows = db.query(
            "SELECT DISTINCT trade_date FROM fund_flow_obs WHERE trade_date<=? "
            "ORDER BY trade_date DESC LIMIT ?", (as_of, limit))
    else:
        rows = db.query(
            "SELECT DISTINCT trade_date FROM fund_flow_obs ORDER BY trade_date DESC LIMIT ?", (limit,))
    return [r["trade_date"] for r in rows]


def _window(period: str, as_of: str | None = None) -> dict:
    look = _look(period)
    dates = _flow_dates(look * 2 + 5, as_of)
    cur = dates[:look]
    prev = dates[look:look + look]
    return {
        "period": period, "look": look,
        "cur_dates": cur, "prev_dates": prev,
        "start": min(cur) if cur else None, "end": max(cur) if cur else None,
        "days": len(cur),
        "requested_as_of": as_of or None,
        "data_end": cur[0] if cur else None,
    }


def _in_clause(vals: list[str]) -> str:
    return ",".join("?" for _ in vals)


def _flow_sums(dates: list[str]) -> dict[str, dict]:
    """按实体汇总给定日期内的流量：{entity_id: {flow, share_chg, days}}。"""
    if not dates:
        return {}
    ph = _in_clause(dates)
    rows = db.query(
        f"SELECT entity_id, SUM(net_flow_yi) AS flow, SUM(shares_change_wan) AS chg, COUNT(*) AS n "
        f"FROM fund_flow_obs WHERE trade_date IN ({ph}) GROUP BY entity_id", tuple(dates))
    return {r["entity_id"]: {"flow": r["flow"], "chg": r["chg"], "days": r["n"]} for r in rows}


def _latest_aum(entity_id: str, as_of: str | None = None) -> tuple[float | None, float | None, str | None]:
    if as_of:
        rows = db.query(
            "SELECT period_end, aum_yi FROM fund_aum_obs WHERE entity_id=? AND period_end<=? "
            "ORDER BY period_end DESC LIMIT 2", (entity_id, as_of))
    else:
        rows = db.query(
            "SELECT period_end, aum_yi FROM fund_aum_obs WHERE entity_id=? ORDER BY period_end DESC LIMIT 2",
            (entity_id,))
    if not rows:
        return None, None, None
    now = rows[0]["aum_yi"]
    prev = rows[1]["aum_yi"] if len(rows) > 1 else None
    chg = round(float(now) - float(prev), 4) if (now is not None and prev is not None) else None
    return now, chg, rows[0]["period_end"]


def _latest_share(entity_id: str, as_of: str | None = None) -> tuple[float | None, str | None]:
    if as_of:
        row = db.query_one(
            "SELECT trade_date, shares_wan FROM fund_share_obs WHERE entity_id=? AND trade_date<=? "
            "ORDER BY trade_date DESC LIMIT 1", (entity_id, as_of))
    else:
        row = db.query_one(
            "SELECT trade_date, shares_wan FROM fund_share_obs WHERE entity_id=? "
            "ORDER BY trade_date DESC LIMIT 1", (entity_id,))
    if not row:
        return None, None
    return row["shares_wan"], row["trade_date"]


def _latest_nav(entity_id: str, as_of: str | None = None) -> tuple[float | None, str | None]:
    if as_of:
        row = db.query_one(
            "SELECT trade_date, nav FROM fund_nav_obs WHERE entity_id=? AND trade_date<=? "
            "ORDER BY trade_date DESC LIMIT 1", (entity_id, as_of))
    else:
        row = db.query_one(
            "SELECT trade_date, nav FROM fund_nav_obs WHERE entity_id=? ORDER BY trade_date DESC LIMIT 1",
            (entity_id,))
    if not row:
        return None, None
    return row["nav"], row["trade_date"]


# ---------------------------------------------------------------- 同步：交易所份额

def _parse_jsonp(text: str):
    m = re.match(r"^[^(]*\((.*)\)\s*$", text, re.S)
    if not m:
        raise ProviderError("jsonp 解析失败")
    return json.loads(m.group(1))


def _fetch_sse_shares(stat_date: str | None = None) -> tuple[dict[str, dict], str | None]:
    params = {
        "jsonCallBack": "cb", "isPagination": "true",
        "pageHelp.pageSize": "1200", "pageHelp.pageNo": "1", "sqlId": _SSE_SQL,
    }
    if stat_date:
        params["STAT_DATE"] = stat_date
    r = http_get(_SSE_URL, params=params, headers={"Referer": "http://www.sse.com.cn/"}, timeout=20)
    payload = _parse_jsonp(r.text)
    rows = ((payload or {}).get("pageHelp") or {}).get("data") or []
    out: dict[str, dict] = {}
    actual = None
    for row in rows:
        code = str(row.get("SEC_CODE") or "").strip()
        if not code:
            continue
        try:
            shares = float(str(row.get("TOT_VOL") or "").replace(",", ""))
        except ValueError:
            continue
        d = str(row.get("STAT_DATE") or "")[:10]
        actual = actual or d
        out[code] = {"shares_wan": shares, "date": d}
    return out, actual


def _fetch_szse_shares() -> tuple[dict[str, dict], str | None, int, list[str]]:
    out: dict[str, dict] = {}
    data_date = None
    pages = 1
    failed: list[str] = []
    for p in range(1, 121):
        try:
            throttle("szse", 0.12)
            r = http_get(_SZSE_URL, params={
                "SHOWTYPE": "JSON", "CATALOGID": "1945", "TABKEY": "tab1", "PAGENO": str(p)},
                headers={"User-Agent": "Mozilla/5.0"}, timeout=20, retries=2)
            j = r.json()
        except Exception as e:  # noqa: BLE001
            failed.append(f"第{p}页: {str(e)[:80]}")
            if p == 1:
                break
            continue
        meta = (j[0] or {}).get("metadata") or {}
        pages = int(meta.get("pagecount") or 1)
        if data_date is None:
            data_date = str(meta.get("subname") or "")[:10] or None
        for row in (j[0] or {}).get("data") or []:
            code = re.sub(r"<[^>]+>", "", str(row.get("sys_key") or "")).strip()
            if not code:
                continue
            try:
                shares = float(str(row.get("dqgm") or "").replace(",", ""))
            except ValueError:
                continue
            out[code] = {"shares_wan": shares, "date": data_date}
        if p >= pages:
            break
    return out, data_date, pages, failed


def _upsert_shares(code_map: dict[str, dict], by_code: dict[str, dict], source_id: str) -> int:
    rows = []
    stamp = now_iso()
    for code, item in code_map.items():
        ent = by_code.get(code)
        if not ent or not item.get("date"):
            continue
        rows.append((ent["entity_id"], item["date"], item["shares_wan"], source_id, "delayed", stamp))
    if rows:
        with db.connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO fund_share_obs(entity_id, trade_date, shares_wan, source_id, "
                "data_status, collected_at) VALUES(?,?,?,?,?,?)", rows)
    return len(rows)


def _backfill_missing_weekdays(entity_rows: list[dict], days: int) -> list[str]:
    """返回沪市份额缺失的工作日（近 days 个工作日，跳过周末）。

    已回溯足够的观察池只补最近 10 个工作日，避免每次同步重复请求节假日空数据。
    """
    if not entity_rows:
        return []
    have = {r["trade_date"] for r in db.query(
        "SELECT DISTINCT trade_date FROM fund_share_obs WHERE entity_id IN (%s)" %
        _in_clause([e["entity_id"] for e in entity_rows]),
        tuple(e["entity_id"] for e in entity_rows))}
    scan_days = days if len(have) < 200 else 10
    missing = []
    d = date.today()
    n = 0
    while n < scan_days:
        if d.weekday() < 5:
            n += 1
            ds = d.isoformat()
            if ds not in have:
                missing.append(ds)
        d -= timedelta(days=1)
    return missing


# ---------------------------------------------------------------- 同步：净值与季度规模

def _secid(ent: dict) -> str:
    return ("1." if ent["exchange"] == "SSE" else "0.") + str(ent["code"])


def _sync_nav(ent: dict) -> int:
    """收盘价近似参考净值：新浪A股日K优先（与主行情同源），东财日K兜底。"""
    prefix = "sh" if ent["exchange"] == "SSE" else "sz"
    res = None
    src = None
    try:
        from ..providers import registry
        res = registry.fetch_bars("sina_cn", prefix + str(ent["code"]), config.SYNC_LIMIT)
        src = "sina_cn"
    except Exception:  # noqa: BLE001
        throttle("eastmoney", config.EM_INTERVAL)
        res = eastmoney.fetch_eastmoney(_secid(ent), limit=config.SYNC_LIMIT)
        src = "eastmoney"
    rows = [(ent["entity_id"], b["date"], float(b["close"]), "close_proxy", src)
            for b in (res.bars or []) if b.get("date") and b.get("close") is not None]
    if rows:
        with db.connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO fund_nav_obs(entity_id, trade_date, nav, nav_kind, source_id) "
                "VALUES(?,?,?,?,?)", rows)
    return len(rows)


def _quarter_floor(d: date) -> date:
    q = (d.month - 1) // 3
    return date(d.year, q * 3 + 1, 1)


def _expected_latest_quarter_end() -> str:
    """最近一个大概率已披露的季末日（当月已过季末次月则用上季末）。"""
    today = date.today()
    q_start = _quarter_floor(today)
    prev_q_end = q_start - timedelta(days=1)
    # 季末次月底前视为尚未披露，取再前一季
    if (today - prev_q_end).days <= 40:
        prev_q_end = _quarter_floor(prev_q_end) - timedelta(days=1)
    return prev_q_end.isoformat()


def _sync_aum(ent: dict) -> int:
    have = db.query_one(
        "SELECT MAX(period_end) AS m FROM fund_aum_obs WHERE entity_id=?", (ent["entity_id"],)) or {}
    if (have.get("m") or "") >= _expected_latest_quarter_end():
        return 0
    throttle("em_fund", 0.35)
    r = http_get(f"https://fund.eastmoney.com/pingzhongdata/{ent['code']}.js", timeout=15)
    m = re.search(r"Data_fluctuationScale\s*=\s*(\{.*?\})\s*;", r.text)
    if not m:
        return 0
    try:
        payload = json.loads(m.group(1))
    except json.JSONDecodeError:
        return 0
    cats = payload.get("categories") or []
    series = payload.get("series") or []
    rows = []
    for i, cat in enumerate(cats):
        if i >= len(series):
            break
        try:
            y = float(series[i].get("y"))
        except (TypeError, ValueError):
            continue
        rows.append((ent["entity_id"], str(cat)[:10], y, "eastmoney_fund_scale",
                     "季度规模（亿元），含净值涨跌影响，属配置代理"))
    if rows:
        with db.connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO fund_aum_obs(entity_id, period_end, aum_yi, source_id, note) "
                "VALUES(?,?,?,?,?)", rows)
    return len(rows)


# ---------------------------------------------------------------- 申赎估算

SPLIT_GUARD = 0.5  # 单日份额变动超过 50% 视为疑似拆分/合并，不估算流量


def compute_flows() -> int:
    stamp = now_iso()
    total = 0
    rows_all = []
    for ent in entities():
        eid = ent["entity_id"]
        shares = db.query(
            "SELECT trade_date, shares_wan FROM fund_share_obs WHERE entity_id=? AND shares_wan IS NOT NULL "
            "ORDER BY trade_date", (eid,))
        if len(shares) < 2:
            continue
        navs = db.query(
            "SELECT trade_date, nav FROM fund_nav_obs WHERE entity_id=? AND nav IS NOT NULL ORDER BY trade_date",
            (eid,))
        nav_dates = [n["trade_date"] for n in navs]
        nav_vals = [float(n["nav"]) for n in navs]
        if not nav_vals:
            continue

        import bisect
        for i in range(1, len(shares)):
            prev, cur = shares[i - 1], shares[i]
            try:
                delta = float(cur["shares_wan"]) - float(prev["shares_wan"])
            except (TypeError, ValueError):
                continue
            pos = bisect.bisect_right(nav_dates, cur["trade_date"]) - 1
            if pos < 0:
                continue
            nav = nav_vals[pos]
            if nav <= 0:
                continue
            ratio = abs(delta) / float(prev["shares_wan"]) if prev["shares_wan"] else 1.0
            if ratio >= SPLIT_GUARD:
                rows_all.append((eid, cur["trade_date"], round(delta, 4), nav, None, "B",
                                 "份额单日变动≥50%，疑似拆分/合并，不估算流量", "sse_etf_share" if ent["exchange"] == "SSE" else "szse_etf_share", stamp))
                continue
            net_yi = round(delta * nav / 10000.0, 4)
            rows_all.append((eid, cur["trade_date"], round(delta, 4), nav, net_yi, "B",
                             "份额变化×收盘价近似净值", "sse_etf_share" if ent["exchange"] == "SSE" else "szse_etf_share", stamp))
    if rows_all:
        with db.connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO fund_flow_obs(entity_id, trade_date, shares_change_wan, nav_used, "
                "net_flow_yi, grade, method, source_id, computed_at) VALUES(?,?,?,?,?,?,?,?,?)", rows_all)
        total = len(rows_all)
    return total


# ---------------------------------------------------------------- 同步入口

def sync_fund_data(trigger: str = "manual", backfill_days: int = 250,
                   progress_cb=None) -> dict:
    """同步：沪市份额（含历史回溯）、深市份额（当日）、收盘价、季度规模，并重算申赎估算。"""
    if not _sync_lock.acquire(blocking=False):
        return {"skipped": True, "reason": "基金数据同步已在进行"}
    started = now_iso()
    summary = {"trigger": trigger, "started_at": started, "sse_rows": 0, "szse_rows": 0,
               "backfill_days": 0, "backfill_requests": 0, "nav_rows": 0, "nav_failed": 0,
               "aum_rows": 0, "aum_failed": 0, "flow_rows": 0, "errors": []}
    try:
        ents = entities()
        by_code = {str(e["code"]): e for e in ents}
        sse_ents = [e for e in ents if e["exchange"] == "SSE"]

        def progress(msg: str) -> None:
            if progress_cb:
                try:
                    progress_cb(msg)
                except Exception:  # noqa: BLE001
                    pass

        # 1) 沪市：历史回溯 + 当日
        progress("fund_shares_sse")
        missing = _backfill_missing_weekdays(sse_ents, backfill_days)
        for d in sorted(missing):
            try:
                data, actual = _fetch_sse_shares(d)
                if data:
                    summary["sse_rows"] += _upsert_shares(data, by_code, "sse_etf_share")
                summary["backfill_requests"] += 1
            except Exception as e:  # noqa: BLE001
                summary["errors"].append(f"上交所{d}: {str(e)[:100]}")
            time.sleep(0.12)
        summary["backfill_days"] = len(missing)

        # 2) 深市：当日（无历史回溯）
        progress("fund_shares_szse")
        try:
            data, d_date, pages, failed = _fetch_szse_shares()
            if failed:
                summary["errors"].extend(f"深交所{msg}" for msg in failed[:5])
            if data:
                summary["szse_rows"] += _upsert_shares(data, by_code, "szse_etf_share")
        except Exception as e:  # noqa: BLE001
            summary["errors"].append(f"深交所: {str(e)[:100]}")

        # 3) 收盘价（近似参考净值）
        progress("fund_navs")
        for ent in ents:
            try:
                n = _sync_nav(ent)
                summary["nav_rows"] += n
            except Exception as e:  # noqa: BLE001
                summary["nav_failed"] += 1
                if len(summary["errors"]) < 12:
                    summary["errors"].append(f"净值{ent['entity_id']}: {str(e)[:90]}")

        # 4) 季度规模（C级代理）
        progress("fund_aum")
        for ent in ents:
            try:
                summary["aum_rows"] += _sync_aum(ent)
            except Exception as e:  # noqa: BLE001
                summary["aum_failed"] += 1

        # 5) 申赎估算
        progress("fund_flows_compute")
        summary["flow_rows"] = compute_flows()
        summary["finished_at"] = now_iso()
        db.execute(
            "INSERT INTO sync_log(source_id, started_at, finished_at, status, rows_ok, rows_failed, message) "
            "VALUES(?,?,?,?,?,?,?)",
            ("fund_flow:" + trigger, started, summary["finished_at"],
             "ok" if not summary["errors"] else "partial",
             summary["sse_rows"] + summary["szse_rows"] + summary["nav_rows"] + summary["aum_rows"],
             len(summary["errors"]),
             (f"基金数据：沪份额 {summary['sse_rows']}，深份额 {summary['szse_rows']}，"
              f"回溯 {summary['backfill_days']} 日，净值 {summary['nav_rows']}，"
              f"季度规模 {summary['aum_rows']}，申赎估算 {summary['flow_rows']}；"
              + ("；".join(summary["errors"][:5]) if summary["errors"] else ""))[:2000]))
        return summary
    finally:
        _sync_lock.release()


# ---------------------------------------------------------------- 视图：总览

def _fmt_yi(v) -> str | None:
    if v is None:
        return None
    return f"{v:+.2f} 亿元"


def _status_of_entity(eid: str, win: dict, sums: dict) -> dict:
    row = sums.get(eid) or {}
    days = row.get("days") or 0
    if days > 0:
        return {"status": "available", "status_label": "正常可用（B级估算）"}
    share, sdate = _latest_share(eid, win.get("requested_as_of"))
    if share is not None:
        return {"status": "accumulating", "status_label": "自接入日起累积（尚无完整变化区间）"}
    return {"status": "not_supported", "status_label": "暂无可靠数据（待接入）"}


def get_overview(period: str = "1W", as_of: str | None = None) -> dict:
    if period not in PERIODS:
        period = "1W"
    win = _window(period, as_of)
    sums = _flow_sums(win["cur_dates"])
    prev_sums = _flow_sums(win["prev_dates"])
    ents = entities()
    by_id = {e["entity_id"]: e for e in ents}

    cards = []
    total_flow = sum(v["flow"] for v in sums.values() if v.get("flow") is not None)
    total_prev = sum(v["flow"] for v in prev_sums.values() if v.get("flow") is not None)
    cards.append({
        "key": "total", "name": "可确认净申购合计", "scope": "中国ETF口径（沪市回溯、深市逐日累积）",
        "value_yi": round(total_flow, 4) if sums else None,
        "display": _fmt_yi(round(total_flow, 4)) if sums else None,
        "prev_yi": round(total_prev, 4) if prev_sums else None,
        "change_yi": round(total_flow - total_prev, 4) if (sums and prev_sums) else None,
        "entity_count": len(sums), "grade": "B",
    })
    for at in ASSET_TYPES:
        ids = [e["entity_id"] for e in ents if e["asset_type"] == at]
        cur = [sums[i]["flow"] for i in ids if i in sums and sums[i].get("flow") is not None]
        prev = [prev_sums[i]["flow"] for i in ids if i in prev_sums and prev_sums[i].get("flow") is not None]
        val = round(sum(cur), 4) if cur else None
        cards.append({
            "key": at, "name": f"{at}类基金净申购", "scope": "中国ETF口径",
            "value_yi": val, "display": _fmt_yi(val),
            "prev_yi": round(sum(prev), 4) if prev else None,
            "change_yi": round(sum(cur) - sum(prev), 4) if (cur and prev) else None,
            "entity_count": len([i for i in ids if i in sums]),
            "grade": "B",
            "status": "available" if cur else "accumulating",
        })

    pool = len(ents)
    if as_of:
        with_share = db.query_one(
            "SELECT COUNT(DISTINCT entity_id) AS n FROM fund_share_obs WHERE trade_date<=?", (as_of,))["n"]
    else:
        with_share = db.query_one(
            "SELECT COUNT(DISTINCT entity_id) AS n FROM fund_share_obs")["n"]
    entities_with_flow = len(sums)
    if as_of:
        sse_latest = db.query_one(
            "SELECT MAX(trade_date) AS m FROM fund_share_obs WHERE source_id='sse_etf_share' AND trade_date<=?",
            (as_of,)) or {}
        szse_latest = db.query_one(
            "SELECT MAX(trade_date) AS m FROM fund_share_obs WHERE source_id='szse_etf_share' AND trade_date<=?",
            (as_of,)) or {}
        aum_latest = db.query_one(
            "SELECT MAX(period_end) AS m FROM fund_aum_obs WHERE period_end<=?", (as_of,)) or {}
    else:
        sse_latest = db.query_one("SELECT MAX(trade_date) AS m FROM fund_share_obs WHERE source_id='sse_etf_share'") or {}
        szse_latest = db.query_one("SELECT MAX(trade_date) AS m FROM fund_share_obs WHERE source_id='szse_etf_share'") or {}
        aum_latest = db.query_one("SELECT MAX(period_end) AS m FROM fund_aum_obs") or {}

    regions = []
    for r in MATRIX_REGIONS:
        covered = [e for e in ents if e["region"] == r and (sums.get(e["entity_id"]) or {}).get("days")]
        if covered:
            flow = sum((sums[e["entity_id"]].get("flow") or 0) for e in covered)
            regions.append({"region": r, "status": "available", "entities": len(covered),
                            "net_flow_yi": round(flow, 4), "display": _fmt_yi(round(flow, 4))})
        elif r in REGION_WITH_DATA:
            regions.append({"region": r, "status": "accumulating", "entities": 0,
                            "reason": "份额数据自接入日起累积，暂无可确认流量"})
        else:
            regions.append({"region": r, "status": "not_supported", "entities": 0,
                            "reason": "无公开披露的ETF份额数据源，待接入（后续版本接入官方双边统计）；不绘制双边资金箭头"})

    return {
        "period": period, "as_of": as_of or None, "replay": bool(as_of),
        "window": win, "cards": cards,
        "coverage": {
            "pool_size": pool, "with_share": with_share, "with_flow": entities_with_flow,
            "coverage_ratio": round(with_share / pool, 4) if pool else None,
            "sse_latest": sse_latest.get("m"), "szse_latest": szse_latest.get("m"),
            "aum_latest": aum_latest.get("m"),
        },
        "regions": regions,
        "grade_meta": GRADE_META, "disclaimer": DISCLAIMER, "method_note": METHOD_NOTE_B,
        "method_version": "fund_flow_v1", "as_of": win.get("end"),
    }


# ---------------------------------------------------------------- 视图：排行榜

def get_rankings(period: str = "1W", kind: str = "entity",
                 asset_type: str | None = None, region: str | None = None,
                 as_of: str | None = None) -> dict:
    if period not in PERIODS:
        period = "1W"
    win = _window(period, as_of)
    sums = _flow_sums(win["cur_dates"])
    prev_sums = _flow_sums(win["prev_dates"])
    ents = entities()
    if asset_type and asset_type not in ("all", "全部"):
        ents = [e for e in ents if e["asset_type"] == asset_type]
    if region and region not in ("all", "全部"):
        ents = [e for e in ents if e["region"] == region]
    themes = _theme_names()

    rows = []
    for e in ents:
        cur = sums.get(e["entity_id"]) or {}
        if cur.get("flow") is None:
            continue
        aum, aum_chg, _ = _latest_aum(e["entity_id"], as_of)
        nav, nav_date = _latest_nav(e["entity_id"], as_of)
        share, share_date = _latest_share(e["entity_id"], as_of)
        prev = (prev_sums.get(e["entity_id"]) or {}).get("flow")
        rows.append({
            "entity_id": e["entity_id"], "name": e["name"], "code": e["code"],
            "exchange": e["exchange"], "region": e["region"], "asset_type": e["asset_type"],
            "theme_id": e.get("theme_id"),
            "theme_name": themes.get(e.get("theme_id") or "") if e.get("theme_id") else None,
            "net_flow_yi": round(cur["flow"], 4), "display": _fmt_yi(round(cur["flow"], 4)),
            "prev_flow_yi": round(prev, 4) if prev is not None else None,
            "share_change_wan": round(cur["chg"], 2) if cur.get("chg") is not None else None,
            "shares_wan": share, "share_date": share_date,
            "aum_yi": aum, "aum_change_yi": aum_chg, "nav": nav, "nav_date": nav_date,
            "days": cur.get("days"), "grade": "B",
            "method": "份额变化×收盘价近似净值",
            "source": SOURCE_NAMES["sse_etf_share" if e["exchange"] == "SSE" else "szse_etf_share"],
            "status": "available",
        })
    rows.sort(key=lambda r: r["net_flow_yi"], reverse=True)
    for i, r in enumerate(rows):
        r["rank"] = i + 1

    missing = []
    if kind in ("entity", "all"):
        for e in ents:
            if e["entity_id"] in sums:
                continue
            st = _status_of_entity(e["entity_id"], win, sums)
            missing.append({"entity_id": e["entity_id"], "name": e["name"], "code": e["code"],
                            "region": e["region"], "asset_type": e["asset_type"],
                            **st})

    theme_rows = None
    if kind == "theme":
        agg: dict = {}
        for r in rows:
            tid = r.get("theme_id")
            if not tid:
                continue
            a = agg.setdefault(tid, {"theme_id": tid, "theme_name": r["theme_name"],
                                     "net_flow_yi": 0.0, "share_change_wan": 0.0, "entities": 0})
            a["net_flow_yi"] += r["net_flow_yi"]
            a["share_change_wan"] += r["share_change_wan"] or 0
            a["entities"] += 1
        theme_rows = sorted(agg.values(), key=lambda x: x["net_flow_yi"], reverse=True)
        for i, r in enumerate(theme_rows):
            r["net_flow_yi"] = round(r["net_flow_yi"], 4)
            r["share_change_wan"] = round(r["share_change_wan"], 2)
            r["display"] = _fmt_yi(r["net_flow_yi"])
            r["rank"] = i + 1
            r["grade"] = "B"

    return {
        "period": period, "as_of": as_of or None, "kind": kind, "window": win,
        "rows": rows, "theme_rows": theme_rows, "missing": missing,
        "grade_meta": {k: GRADE_META[k] for k in ("B", "C")},
        "disclaimer": DISCLAIMER,
        "note": ("正负号按估算净申购（买入为流入）；无日报份额数据的标的保留在缺失清单，不填 0。"
                 "深市ETF自接入日起逐日累积，早期窗口可能不完整。"),
    }


# ---------------------------------------------------------------- 视图：配置矩阵

def get_matrix(period: str = "1W", mode: str = "flow", as_of: str | None = None) -> dict:
    if period not in PERIODS:
        period = "1W"
    if mode not in ("flow", "aum", "share"):
        mode = "flow"
    win = _window(period, as_of)
    sums = _flow_sums(win["cur_dates"])
    ents = entities()
    cell: dict[tuple, dict] = {}

    if mode in ("flow", "share"):
        for e in ents:
            s = sums.get(e["entity_id"]) or {}
            if s.get("days") is None:
                continue
            key = (e["region"], e["asset_type"])
            c = cell.setdefault(key, {"value": 0.0, "entities": 0, "days": 0})
            v = s.get("flow") if mode == "flow" else s.get("chg")
            if v is None:
                continue
            c["value"] += float(v)
            c["entities"] += 1
            c["days"] = max(c["days"], s.get("days") or 0)
    else:  # aum：最近两期季度规模变化（C级）
        for e in ents:
            aum, chg, pdate = _latest_aum(e["entity_id"], as_of)
            if chg is None:
                continue
            key = (e["region"], e["asset_type"])
            c = cell.setdefault(key, {"value": 0.0, "entities": 0, "period_end": pdate})
            c["value"] += float(chg)
            c["entities"] += 1

    rows = []
    for r in MATRIX_REGIONS:
        cells = []
        for at in ASSET_TYPES:
            c = cell.get((r, at))
            if c and c["entities"]:
                val = round(c["value"], 4)
                cells.append({
                    "region": r, "asset_type": at, "has_data": True,
                    "value": val,
                    "display": (f"{val:+.2f} 亿元" if mode == "flow"
                                else (f"{val:+.2f} 万份" if mode == "share" else f"{val:+.2f} 亿元")),
                    "entities": c["entities"],
                    "grade": "B" if mode != "aum" else "C",
                    "period_end": c.get("period_end"),
                })
            else:
                if r in REGION_WITH_DATA:
                    cells.append({"region": r, "asset_type": at, "has_data": False,
                                  "reason": "暂无可靠数据"})
                else:
                    cells.append({"region": r, "asset_type": at, "has_data": False,
                                  "reason": "待接入（无公开份额数据源）"})
        rows.append({"region": r, "cells": cells})

    if as_of:
        latest_aum = db.query_one(
            "SELECT MAX(period_end) AS m FROM fund_aum_obs WHERE period_end<=?", (as_of,)) or {}
    else:
        latest_aum = db.query_one("SELECT MAX(period_end) AS m FROM fund_aum_obs") or {}
    return {
        "period": period, "as_of": as_of or None, "mode": mode, "window": win,
        "cols": list(ASSET_TYPES), "rows": rows,
        "modes": [
            {"key": "flow", "name": "估算净申购（乙级）", "unit": "亿元",
             "desc": "份额变化×收盘价近似净值，仅含沪深ETF口径"},
            {"key": "share", "name": "份额变化（乙级）", "unit": "万份",
             "desc": "交易所披露的ETF总份额变化，未乘净值"},
            {"key": "aum", "name": "季度规模变化（丙级·代理）", "unit": "亿元",
             "desc": "最近两季规模之差，含净值涨跌影响，不等于净申购"},
        ],
        "aum_period_end": latest_aum.get("m"),
        "grade_meta": GRADE_META,
        "missing_note": ("缺失单元格显示“暂无可靠数据”，不显示为中性；海外市场（美国、欧洲、日本、韩国、中国台湾、印度、新兴市场）"
                         "暂无公开份额数据源，本期不列入矩阵，待接入。"),
        "disclaimer": DISCLAIMER,
        "method_version": "fund_allocation_v1",
        "as_of": win.get("end"),
    }


def get_cell_detail(region: str, asset_type: str, period: str = "1W",
                    as_of: str | None = None) -> dict:
    if period not in PERIODS:
        period = "1W"
    win = _window(period, as_of)
    sums = _flow_sums(win["cur_dates"])
    ents = [e for e in entities() if e["region"] == region and e["asset_type"] == asset_type]
    if not ents:
        return {"region": region, "asset_type": asset_type, "period": period,
                "rows": [], "status": "not_supported" if region not in REGION_WITH_DATA else "unavailable",
                "reason": ("海外市场暂无公开份额数据源（待接入）" if region not in REGION_WITH_DATA
                           else "该区域暂无此资产类别的观察标的")}
    themes = _theme_names()
    rows = []
    for e in ents:
        cur = sums.get(e["entity_id"]) or {}
        share, sdate = _latest_share(e["entity_id"], as_of)
        nav, ndate = _latest_nav(e["entity_id"], as_of)
        aum, aum_chg, pdate = _latest_aum(e["entity_id"], as_of)
        if as_of:
            series = db.query(
                "SELECT trade_date, net_flow_yi FROM fund_flow_obs WHERE entity_id=? AND trade_date<=? "
                "ORDER BY trade_date DESC LIMIT 20", (e["entity_id"], as_of))
        else:
            series = db.query(
                "SELECT trade_date, net_flow_yi FROM fund_flow_obs WHERE entity_id=? "
                "ORDER BY trade_date DESC LIMIT 20", (e["entity_id"],))
        rows.append({
            "entity_id": e["entity_id"], "name": e["name"], "code": e["code"],
            "exchange": e["exchange"], "theme_id": e.get("theme_id"),
            "theme_name": themes.get(e.get("theme_id") or "") if e.get("theme_id") else None,
            "net_flow_yi": round(cur["flow"], 4) if cur.get("flow") is not None else None,
            "display": _fmt_yi(round(cur["flow"], 4)) if cur.get("flow") is not None else None,
            "share_change_wan": round(cur["chg"], 2) if cur.get("chg") is not None else None,
            "shares_wan": share, "share_date": sdate,
            "nav": nav, "nav_date": ndate,
            "aum_yi": aum, "aum_change_yi": aum_chg, "aum_period_end": pdate,
            "grade": "B" if cur.get("flow") is not None else None,
            "method": "份额变化×收盘价近似净值" if cur.get("flow") is not None else None,
            "source": SOURCE_NAMES["sse_etf_share" if e["exchange"] == "SSE" else "szse_etf_share"],
            "status": "available" if cur.get("flow") is not None else "accumulating",
            "series": list(reversed(series)),
        })
    return {
        "region": region, "asset_type": asset_type, "period": period, "as_of": as_of or None,
        "window": win, "rows": rows, "method_note": METHOD_NOTE_B,
        "disclaimer": DISCLAIMER,
    }


# ---------------------------------------------------------------- 视图：产业资金轮动

_QUADRANT = {
    (True, True): "资金与价格同步（流入且上涨）",
    (True, False): "资金与价格背离（流入但下跌）",
    (False, True): "价格上涨但配置流出",
    (False, False): "资金与价格同步走弱",
}


def _industry_price_map(period: str, as_of: str | None = None) -> dict:
    try:
        from . import dashboard_service
        imap = dashboard_service.get_industry_map(period, None, as_of=as_of)
        return {t["theme_id"]: t for t in imap.get("themes") or []}
    except Exception:  # noqa: BLE001
        return {}


def get_industry_overview(period: str = "1W", as_of: str | None = None) -> dict:
    if period not in PERIODS:
        period = "1W"
    win = _window(period, as_of)
    sums = _flow_sums(win["cur_dates"])
    ents = entities()
    themes = _theme_names()
    price_map = _industry_price_map(period, as_of)

    mapped: dict[str, list] = {}
    for e in ents:
        if e.get("theme_id"):
            mapped.setdefault(e["theme_id"], []).append(e)

    rows = []
    for tid in sorted(themes):
        tname = themes[tid]
        members = mapped.get(tid) or []
        with_flow = [e for e in members if (sums.get(e["entity_id"]) or {}).get("days")]
        flow = round(sum((sums[e["entity_id"]].get("flow") or 0) for e in with_flow), 4) if with_flow else None
        share_chg = round(sum((sums[e["entity_id"]].get("chg") or 0) for e in with_flow), 2) if with_flow else None
        aum_chg = 0.0
        aum_n = 0
        for e in members:
            _, chg, _ = _latest_aum(e["entity_id"], as_of)
            if chg is not None:
                aum_chg += chg
                aum_n += 1
        p = price_map.get(tid) or {}
        price = p.get("value")
        price_text = p.get("value_text")
        breadth_text = p.get("breadth_text")
        status, status_note = None, ""
        if not members:
            status, status_note = "未映射代表ETF", "该主题暂无代表ETF映射（待接入）"
        elif flow is None:
            status, status_note = "资金数据待接入", "代表ETF份额数据不足"
        elif price is None:
            status, status_note = "价格数据不足", ""
        else:
            status = _QUADRANT[(flow > 0, price > 0)]
        regions = sorted({e["region"] for e in members})
        rows.append({
            "theme_id": tid, "theme_name": tname,
            "mapped_entities": [{"entity_id": e["entity_id"], "name": e["name"],
                                 "code": e["code"], "region": e["region"],
                                 "asset_type": e["asset_type"]} for e in members],
            "mapped_count": len(members),
            "net_flow_yi": flow, "display": _fmt_yi(flow),
            "share_change_wan": share_chg,
            "aum_change_yi": round(aum_chg, 4) if aum_n else None,
            "price_change": price, "price_text": price_text,
            "breadth_text": breadth_text,
            "status": status, "status_note": status_note,
            "regions": regions, "has_data": flow is not None,
            "grade": "B" if flow is not None else None,
        })
    valid = [r for r in rows if r["has_data"]]
    return {
        "period": period, "as_of": as_of or None, "window": win, "rows": rows,
        "summary": {
            "total_themes": len(rows), "mapped": sum(1 for r in rows if r["mapped_count"]),
            "with_flow": len(valid),
            "inflow_themes": sum(1 for r in valid if r["net_flow_yi"] > 0),
            "outflow_themes": sum(1 for r in valid if r["net_flow_yi"] < 0),
        },
        "region_note": "区域分布当前仅覆盖中国内地（及跨境ETF的中国香港去向）；其他区域待接入。",
        "grade_meta": GRADE_META,
        "disclaimer": DISCLAIMER,
        "method_version": "industry_fund_flow_v1",
    }


def get_industry_heatmap(weeks: int = 12, as_of: str | None = None) -> dict:
    """产业主题 × 近N周 周度估算净申购热力矩阵（乙级，仅含已回溯份额数据的标的）；as_of 非空时截断到该日。"""
    try:
        weeks = max(4, min(int(weeks or 12), 26))
    except (TypeError, ValueError):
        weeks = 12
    dates = _flow_dates(400, as_of)
    if not dates:
        return {"weeks": [], "rows": [], "unmapped_themes": [], "max_abs": 0,
                "grade": "B", "note": "暂无已计算的申赎数据", "disclaimer": DISCLAIMER}
    asc = sorted(dates)
    buckets: dict[str, list[str]] = {}
    for d in asc:
        try:
            y, m, dd = (int(x) for x in d.split("-"))
            monday = date(y, m, dd) - timedelta(days=date(y, m, dd).weekday())
        except ValueError:
            continue
        buckets.setdefault(monday.isoformat(), []).append(d)
    keys = sorted(buckets)[-weeks:]
    week_meta = [{"key": k, "start": buckets[k][0], "end": buckets[k][-1],
                  "label": buckets[k][-1][5:]} for k in keys]
    key_set = set(keys)
    date_to_week = {d: k for k, ds in buckets.items() for d in ds}

    ph = _in_clause(asc)
    rows_db = db.query(
        f"SELECT entity_id, trade_date, net_flow_yi FROM fund_flow_obs WHERE trade_date IN ({ph})",
        tuple(asc))
    ents = {e["entity_id"]: e for e in entities()}
    themes = _theme_names()

    agg: dict[tuple, float] = {}
    with_flow: dict[str, set] = {}
    for r in rows_db:
        w = date_to_week.get(r["trade_date"])
        if w not in key_set or r.get("net_flow_yi") is None:
            continue
        ent = ents.get(r["entity_id"])
        tid = ent.get("theme_id") if ent else None
        if not tid:
            continue
        agg[(tid, w)] = agg.get((tid, w), 0.0) + float(r["net_flow_yi"])
        with_flow.setdefault(tid, set()).add(r["entity_id"])

    mapped: dict[str, list] = {}
    for e in ents.values():
        if e.get("theme_id"):
            mapped.setdefault(e["theme_id"], []).append(e)

    rows = []
    for tid in sorted(themes):
        members = mapped.get(tid) or []
        if not members:
            continue
        cells = [round(agg[(tid, w)], 3) if (tid, w) in agg else None for w in keys]
        vals = [x for x in cells if x is not None]
        rows.append({
            "theme_id": tid, "theme_name": themes[tid], "cells": cells,
            "total": round(sum(vals), 3) if vals else None,
            "mapped_count": len(members), "with_flow": len(with_flow.get(tid, set())),
        })
    rows.sort(key=lambda r: (r["total"] is None, -(r["total"] or 0)))
    max_abs = max([abs(x) for r in rows for x in r["cells"] if x is not None] or [0])
    unmapped = [{"theme_id": tid, "theme_name": themes[tid]}
                for tid in sorted(themes) if tid not in mapped]
    return {
        "weeks": week_meta, "rows": rows, "max_abs": round(max_abs, 3), "as_of": as_of or None,
        "unmapped_themes": unmapped, "grade": "B",
        "note": ("周度估算净申购=当周各交易日净申购之和（份额变化×收盘价近似净值）；"
                 "仅含已回溯份额数据的标的（沪市ETF）；空白单元格=该周无数据，不填零；"
                 "未映射代表ETF的主题单列待接入。"),
        "disclaimer": DISCLAIMER,
        "method_version": "industry_fund_flow_heatmap_v1",
    }


def get_industry_detail(theme_id: str, period: str = "1W", as_of: str | None = None) -> dict:
    if period not in PERIODS:
        period = "1W"
    ents = [e for e in entities() if e.get("theme_id") == theme_id]
    win = _window(period, as_of)
    sums = _flow_sums(win["cur_dates"])
    themes = _theme_names()
    rows = []
    for e in ents:
        cur = sums.get(e["entity_id"]) or {}
        share, sdate = _latest_share(e["entity_id"], as_of)
        nav, ndate = _latest_nav(e["entity_id"], as_of)
        aum, aum_chg, pdate = _latest_aum(e["entity_id"], as_of)
        rows.append({
            "entity_id": e["entity_id"], "name": e["name"], "code": e["code"],
            "exchange": e["exchange"], "region": e["region"], "asset_type": e["asset_type"],
            "net_flow_yi": round(cur["flow"], 4) if cur.get("flow") is not None else None,
            "display": _fmt_yi(round(cur["flow"], 4)) if cur.get("flow") is not None else None,
            "share_change_wan": round(cur["chg"], 2) if cur.get("chg") is not None else None,
            "shares_wan": share, "share_date": sdate,
            "nav": nav, "nav_date": ndate,
            "aum_yi": aum, "aum_change_yi": aum_chg, "aum_period_end": pdate,
            "status": "available" if cur.get("flow") is not None else "accumulating",
        })
    price = (_industry_price_map(period, as_of) or {}).get(theme_id) or {}
    return {
        "theme_id": theme_id, "theme_name": themes.get(theme_id, theme_id),
        "period": period, "as_of": as_of or None, "window": win, "rows": rows,
        "price": {"value": price.get("value"), "value_text": price.get("value_text"),
                  "breadth_text": price.get("breadth_text"),
                  "detail_url": f"/themes/{theme_id}"},
        "region_note": "仅展示已映射代表ETF的区域；数据不足的区域不显示（不以其他区域数据替代）。",
        "grade_meta": GRADE_META, "disclaimer": DISCLAIMER,
    }


# ---------------------------------------------------------------- 视图：流动性环境（四维重组）

_DIM_ORDER = ("money_supply", "financing", "cross_border", "central_bank_credit")


def get_liquidity_environment(period: str = "1W", as_of: str | None = None) -> dict:
    if period not in PERIODS:
        period = "1W"
    if period == "6M" or period == "1Y":
        period = "3M"  # 现有代理指标只计算 1D~3M 窗口
    from . import liquidity_service
    base = liquidity_service.get_liquidity_radar(period, as_of=as_of)
    metrics_by_id: dict[str, dict] = {}
    for scope in base.get("scopes") or []:
        for m in scope.get("metrics") or []:
            m = dict(m)
            m["scope_name"] = scope.get("name")
            m["source_name"] = SOURCE_NAMES.get(m.get("source") or "", m.get("source"))
            metrics_by_id[m["id"]] = m

    def pick(ids: list[str]) -> list[dict]:
        return [metrics_by_id[i] for i in ids if i in metrics_by_id]

    def money_state(ms: list[dict]) -> tuple[str, str]:
        usable = [m for m in ms if m.get("direction") not in (None, "unavailable")]
        if len(usable) < 2:
            return "数据不足", "unknown"
        loose = sum(1 for m in usable if m["direction"] in ("loose", "active"))
        tight = sum(1 for m in usable if m["direction"] in ("tight", "cool"))
        if loose > tight:
            return "偏扩张", "expand"
        if tight > loose:
            return "偏收缩", "contract"
        return "中性", "neutral"

    money = pick(["cn_m1", "cn_m2", "cn_m2_m1_gap"])
    money_label, money_key = money_state(money)
    fin = pick(["us_10y", "cn_10y", "us_10y2y"])
    fin_usable = [m for m in fin if m.get("direction") not in (None, "unavailable")]
    if not fin_usable:
        fin_label, fin_key = "数据不足", "unknown"
    else:
        up = sum(1 for m in fin_usable if m["direction"] == "tight")
        down = sum(1 for m in fin_usable if m["direction"] == "loose")
        fin_label, fin_key = (("融资成本上升", "contract") if up > down else
                              (("融资成本下降", "expand") if down > up else ("融资成本持平", "neutral")))
    cross = pick(["dxy", "usdcnh", "acwi_volume"])
    cross_usable = [m for m in cross if m.get("direction") not in (None, "unavailable")]
    if not cross_usable:
        cross_label, cross_key = "数据不足", "unknown"
    else:
        tight = sum(1 for m in cross_usable if m["direction"] in ("tight", "cool"))
        loose = sum(1 for m in cross_usable if m["direction"] in ("loose", "active"))
        cross_label, cross_key = (("跨境流动性偏收紧", "contract") if tight > loose else
                                  (("跨境流动性偏改善", "expand") if loose > tight else ("跨境流动性中性", "neutral")))

    dims = [
        {"key": "money_supply", "name": "货币供给", "status_label": money_label, "state": money_key,
         "metrics": money, "cover": f"{len([m for m in money if m.get('direction') not in (None, 'unavailable')])}/{len(money)}",
         "note": "M1/M2 同比与剪刀差反映货币环境，不代表资金进入某类资产。"},
        {"key": "financing", "name": "融资环境（利率与利差）", "status_label": fin_label, "state": fin_key,
         "metrics": fin, "cover": f"{len(fin_usable)}/{len(fin)}",
         "note": "收益率上行视为环境偏紧；期限利差走陡的解读需结合增长与通胀。"},
        {"key": "cross_border", "name": "跨境流动性", "status_label": cross_label, "state": cross_key,
         "metrics": cross, "cover": f"{len(cross_usable)}/{len(cross)}",
         "note": "美元指数与汇率变化为外部流动性代理；成交活跃度不代表跨境资金净流入。"},
        {"key": "central_bank_credit", "name": "央行与银行信用", "status_label": "待接入", "state": "not_supported",
         "metrics": [],
         "cover": "0/0",
         "note": "主要央行资产负债表与国际清算银行跨境银行信用为后续版本接入项，当前无公开稳定数据源，不填充替代值。"},
    ]
    total_metrics = sum(len(d["metrics"]) for d in dims)
    valid_metrics = sum(len([m for m in d["metrics"] if m.get("direction") not in (None, "unavailable")]) for d in dims)
    return {
        "period": period, "as_of": base.get("as_of"), "replay_as_of": as_of or None,
        "dims": dims,
        "coverage": {"metrics": total_metrics, "valid": valid_metrics},
        "conclusion_note": ("按维度分别判断，不将不同维度的指标简单汇总成单一的“资金偏紧/降温”结论；"
                            "每个维度的贡献指标与覆盖情况见下方明细。"),
        "dimension_rule": "货币供给=扩张/收缩；融资环境=成本上升/下降；跨境流动性=改善/趋紧；央行与银行信用=待接入。",
        "disclaimer": base.get("disclaimer"),
        "method_version": "liquidity_environment_v1",
    }


# ---------------------------------------------------------------- 视图：数据质量

def get_data_quality() -> dict:
    sources = []
    for s in fund_sources():
        sid = s["source_id"]
        if sid in ("sse_etf_share", "szse_etf_share"):
            latest = db.query_one(
                "SELECT MAX(trade_date) AS m, COUNT(*) AS n FROM fund_share_obs WHERE source_id=?", (sid,)) or {}
            sources.append({**s, "latest": latest.get("m"), "rows": latest.get("n") or 0,
                            "status": "available" if latest.get("n") else "accumulating"})
        elif sid == "close_proxy":
            latest = db.query_one("SELECT MAX(trade_date) AS m, COUNT(*) AS n FROM fund_nav_obs") or {}
            sources.append({**s, "latest": latest.get("m"), "rows": latest.get("n") or 0,
                            "status": "available" if latest.get("n") else "accumulating"})
        elif sid == "eastmoney_fund_scale":
            latest = db.query_one("SELECT MAX(period_end) AS m, COUNT(*) AS n FROM fund_aum_obs") or {}
            sources.append({**s, "latest": latest.get("m"), "rows": latest.get("n") or 0,
                            "status": "available" if latest.get("n") else "accumulating"})
        else:
            sources.append({**s, "latest": None, "rows": 0, "status": "not_supported"})

    ents = []
    for e in entities():
        share, sdate = _latest_share(e["entity_id"])
        n_share = db.query_one("SELECT COUNT(*) AS n FROM fund_share_obs WHERE entity_id=?",
                               (e["entity_id"],))["n"]
        n_flow = db.query_one("SELECT COUNT(*) AS n FROM fund_flow_obs WHERE entity_id=?",
                              (e["entity_id"],))["n"]
        if n_flow:
            st, st_label = "available", QUALITY_LABELS["available"]
        elif n_share:
            st, st_label = "accumulating", QUALITY_LABELS["accumulating"]
        else:
            st, st_label = "not_supported", QUALITY_LABELS["not_supported"]
        ents.append({**{k: e[k] for k in ("entity_id", "code", "name", "exchange", "region",
                                          "asset_type", "theme_id")},
                     "shares_wan": share, "share_date": sdate, "share_days": n_share,
                     "flow_days": n_flow, "status": st, "status_label": st_label})

    pending_regions = list(PENDING_REGIONS)
    return {
        "sources": sources,
        "entities": ents,
        "coverage": {
            "pool_size": len(ents),
            "with_share": sum(1 for e in ents if e["share_days"]),
            "with_flow": sum(1 for e in ents if e["flow_days"]),
        },
        "pending_regions": [{"region": r, "reason": "无公开披露的ETF份额数据源，待接入（后续版本）"}
                            for r in pending_regions],
        "quality_glossary": QUALITY_LABELS,
        "grade_meta": GRADE_META,
        "disclaimer": DISCLAIMER,
    }
