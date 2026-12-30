# -*- coding: utf-8 -*-
"""上证指数每日复盘 MVP（独立业务域）：交易日历、指数日线、日终只读快照、质量状态。
当前仅指数总览与质量骨架；全市场广度/成交额/消息板块/情绪/推演等待独立数据源，不以旧产业样本代替。"""
from __future__ import annotations

import hashlib
import json
import time
from datetime import date

from .. import config, db
from ..providers import registry
from ..utils import now_iso

RULE_VERSION = "review_snapshot_v1"
SYNC_SOURCE = "sina_cn"

# 上证指数 + 8 只对照指数（需求口径：不把深成指/创业板等混入“上证”）
REVIEW_INDICES = [
    {"code": "sh000001", "name": "上证指数", "role": "headline"},
    {"code": "sz399001", "name": "深证成指", "role": "compare"},
    {"code": "sz399006", "name": "创业板指", "role": "compare"},
    {"code": "sh000300", "name": "沪深300", "role": "compare"},
    {"code": "sh000016", "name": "上证50", "role": "compare"},
    {"code": "sh000905", "name": "中证500", "role": "compare"},
    {"code": "sh000852", "name": "中证1000", "role": "compare"},
    {"code": "sh000688", "name": "科创50", "role": "compare"},
    {"code": "bj899050", "name": "北证50", "role": "compare"},
]
INDEX_BY_CODE = {x["code"]: x for x in REVIEW_INDICES}

PENDING_MODULES = [
    {"id": "breadth", "name": "市场广度", "status": "pending",
     "reason": "需要全 A 个股日线（涨跌家数、均线站上比例、新高新低）；当前观察库只有 42 只产业样本股，不能用旧广度代替。"},
    {"id": "style", "name": "风格分化", "status": "pending",
     "reason": "需要全市场个股成交额与宽基成分映射；待全 A 日频数据源就绪。"},
    {"id": "volume", "name": "量能与资金", "status": "pending",
     "reason": "需要沪深成交额、分行业成交额、融资融券、ETF 申赎/份额；当前仅指数成交量，成交额字段待接入，资金类指标须标注口径与估算。"},
    {"id": "news", "name": "消息与板块", "status": "pending",
     "reason": "需要消息主数据、行业/概念板块主数据与多对多关联及审核流；待确认合法稳定的消息与板块数据源。"},
    {"id": "sentiment", "name": "短线情绪", "status": "pending",
     "reason": "需要全市场涨停/跌停/炸板/连板池；当前无涨跌停采集，不能编造。"},
    {"id": "technical", "name": "技术回放", "status": "pending",
     "reason": "需要分时/多分钟数据与按交易日截断的防未来函数快照；当前仅有指数日线。"},
    {"id": "outlook", "name": "明日情景观察", "status": "disabled",
     "reason": "产品原则冲突待确认（全球雷达不预测）；本复盘模块暂不启用推演，固定声明：情景观察不是投资建议。"},
]


def _valid_date(s: str | None) -> bool:
    if not s or len(s) != 10:
        return False
    try:
        date.fromisoformat(s)
        return True
    except Exception:  # noqa: BLE001
        return False


def get_calendar(limit: int = 120) -> dict:
    limit = max(1, min(int(limit or 120), 365))
    rows = db.query(
        "SELECT trade_date FROM trade_calendar WHERE market='CN' AND is_open=1 ORDER BY trade_date DESC LIMIT ?",
        (limit,))
    dates = [r["trade_date"] for r in rows]
    latest = dates[0] if dates else None
    oldest = dates[-1] if dates else None
    return {
        "market": "CN", "dates_desc": dates, "latest": latest, "earliest_in_window": oldest,
        "count": len(dates),
        "note": "交易日历当前由已入库的上证指数日线日期推导（真实交易日），非官方节假日日历；官方日历接入前非交易日按“无该日交易数据”识别。",
    }


def _prev_next_trade_dates(trade_date: str) -> tuple[str | None, str | None]:
    prev = db.query_one(
        "SELECT MAX(trade_date) AS d FROM trade_calendar WHERE market='CN' AND is_open=1 AND trade_date<?", (trade_date,))
    nxt = db.query_one(
        "SELECT MIN(trade_date) AS d FROM trade_calendar WHERE market='CN' AND is_open=1 AND trade_date>?", (trade_date,))
    return (prev or {}).get("d"), (nxt or {}).get("d")


def _build_daily_payload(trade_date: str) -> dict:
    rows = db.query("SELECT * FROM index_daily WHERE trade_date=? ORDER BY index_code", (trade_date,))
    by_code = {r["index_code"]: r for r in rows}
    items = []
    valid = 0
    missing = []
    sources = set()
    collected = []
    for cfg in REVIEW_INDICES:
        code, name, role = cfg["code"], cfg["name"], cfg["role"]
        r = by_code.get(code)
        item = {"code": code, "name": name, "role": role, "has_data": bool(r), "data_status": "missing" if not r else (r.get("data_status") or "delayed")}
        if r and r.get("close") is not None:
            prev_row = db.query_one(
                "SELECT close FROM index_daily WHERE index_code=? AND trade_date<? AND close IS NOT NULL "
                "ORDER BY trade_date DESC LIMIT 1", (code, trade_date))
            prev_close = float(prev_row["close"]) if prev_row and prev_row.get("close") is not None else None
            o, h, l, c = r.get("open"), r.get("high"), r.get("low"), r.get("close")
            chg = round(float(c) - prev_close, 2) if prev_close else None
            pct = round((float(c) / prev_close - 1.0) * 100.0, 2) if prev_close else None
            amp = round((float(h) - float(l)) / prev_close * 100.0, 2) if prev_close and h is not None and l is not None else None
            item.update({
                "open": o, "high": h, "low": l, "close": c, "prev_close": prev_close,
                "change_points": chg, "pct_chg": pct, "amplitude": amp,
                "volume": r.get("volume"), "amount": r.get("amount"),
                "source_id": r.get("source_id") or SYNC_SOURCE,
                "collected_at": r.get("collected_at") or None,
            })
            valid += 1
            if r.get("source_id"):
                sources.add(r["source_id"])
            if r.get("collected_at"):
                collected.append(r["collected_at"])
            if chg is not None:
                item["direction"] = "up" if chg > 0 else ("down" if chg < 0 else "flat")
            else:
                item["direction"] = "unknown"
        else:
            missing.append(name)
        items.append(item)
    total = len(REVIEW_INDICES)
    if valid == total:
        qstatus = "complete"
    elif valid > 0:
        qstatus = "partial"
    else:
        qstatus = "no_data"
    headline = next((x for x in items if x["role"] == "headline"), None)
    compare = [x for x in items if x["role"] == "compare"]
    return {
        "trade_date": trade_date, "rule_version": RULE_VERSION,
        "headline": headline, "compare_indices": compare, "indices": items,
        "quality": {
            "status": qstatus, "status_label": {"complete": "完整", "partial": "部分缺失", "no_data": "无数据"}.get(qstatus, qstatus),
            "valid_indices": valid, "total_indices": total, "missing_indices": missing,
            "sources": sorted(sources), "collected_at": max(collected) if collected else None,
            "source_note": "指数日线来自新浪财经公开延迟源（sina_cn）；成交额字段数据源未提供时留空，不按 0 处理。",
            "mode_label": "公开延迟源 · 仅供观察",
        },
        "pending_modules": PENDING_MODULES,
        "notes": [
            "本页当前只提供上证指数与对照指数总览、数据质量与不可变快照骨架；全市场广度/成交额/消息板块/情绪/技术回放/推演尚未接入，不以旧产业主题样本冒充。",
            "指数涨跌不等于全市场个股涨跌；涨跌点数/幅/振幅基于前一交易日收盘计算；来源与采集时间见质量条。",
            "复盘历史回看优先读取冻结快照；未冻结时按当前库中该交易日数据计算并明确标注“未冻结（实时口径）”。",
        ],
        "disclaimer": "数据为公开延迟源，仅供观察，不构成投资建议；缺失数据不填充为 0。",
        "computed_at": now_iso(),
    }


def get_daily(trade_date: str | None = None) -> dict:
    if trade_date and not _valid_date(trade_date):
        raise ValueError(f"trade_date 格式无效（需 YYYY-MM-DD）: {trade_date}")
    calendar = get_calendar(limit=365)
    latest = calendar["latest"]
    selected = trade_date or latest
    if not selected:
        return {"status": "empty", "trade_date": None, "calendar": calendar,
                "message": "尚未同步 A 股指数与交易日历，请先点击“同步复盘指数”（或顶栏刷新数据）。",
                "pending_modules": PENDING_MODULES}
    open_row = db.query_one("SELECT 1 AS ok FROM trade_calendar WHERE market='CN' AND is_open=1 AND trade_date=?", (selected,))
    if not open_row:
        prev_d, next_d = _prev_next_trade_dates(selected)
        nearest = prev_d or next_d or latest
        return {
            "status": "non_trading_day", "trade_date": selected,
            "is_trading_day": False,
            "nearest_previous": prev_d, "nearest_next": next_d, "nearest_trade_date": nearest,
            "message": f"{selected} 非 A 股交易日（周末/节假日，或交易日历尚未覆盖该日期）。可跳转到最近交易日 {nearest}。",
            "calendar": calendar, "pending_modules": PENDING_MODULES,
            "disclaimer": "数据为公开延迟源，仅供观察，不构成投资建议。",
        }
    snap = db.query_one(
        "SELECT * FROM review_snapshots WHERE trade_date=? ORDER BY snapshot_version DESC LIMIT 1", (selected,))
    if snap:
        payload = json.loads(snap["payload_json"])
        payload["status"] = "ok"
        payload["is_trading_day"] = True
        payload["snapshot"] = {
            "frozen": True, "snapshot_id": snap["snapshot_id"], "version": snap["snapshot_version"],
            "payload_hash": snap["payload_hash"], "created_at": snap["created_at"],
            "rule_version": snap["rule_version"],
            "note": "该交易日已冻结为不可变快照：后续行情修订/指标规则升级不会改写此快照。",
        }
        payload["calendar"] = calendar
        return payload
    payload = _build_daily_payload(selected)
    payload["status"] = "ok"
    payload["is_trading_day"] = True
    payload["snapshot"] = {
        "frozen": False, "snapshot_id": None, "version": None, "payload_hash": None, "created_at": None,
        "rule_version": RULE_VERSION,
        "note": "尚未冻结：当前按库中该交易日数据即时计算（实时口径）；点击“冻结当日快照”后只读快照保存，不再被后续修订改写。",
    }
    payload["calendar"] = calendar
    return payload


def freeze_snapshot(trade_date: str) -> dict:
    if not _valid_date(trade_date):
        raise ValueError(f"trade_date 格式无效（需 YYYY-MM-DD）: {trade_date}")
    open_row = db.query_one("SELECT 1 AS ok FROM trade_calendar WHERE market='CN' AND is_open=1 AND trade_date=?", (trade_date,))
    if not open_row:
        prev_d, next_d = _prev_next_trade_dates(trade_date)
        return {"ok": False, "status": "non_trading_day", "trade_date": trade_date,
                "nearest_previous": prev_d, "nearest_next": next_d,
                "message": f"{trade_date} 非交易日，无法生成复盘快照。"}
    existing = db.query_one(
        "SELECT * FROM review_snapshots WHERE trade_date=? ORDER BY snapshot_version DESC LIMIT 1", (trade_date,))
    if existing:
        return {"ok": True, "already_frozen": True, "trade_date": trade_date,
                "snapshot_id": existing["snapshot_id"], "version": existing["snapshot_version"],
                "payload_hash": existing["payload_hash"], "created_at": existing["created_at"],
                "message": "该交易日已有冻结快照，保持不变（不可变快照不覆盖）。"}
    payload = _build_daily_payload(trade_date)
    if payload["quality"]["valid_indices"] == 0:
        return {"ok": False, "status": "no_data", "trade_date": trade_date,
                "message": "该交易日没有任何指数数据，无法冻结快照。"}
    # 冻结快照不含易变的 computed_at（避免同数据重复冻结产生不同 hash）
    clean = {k: v for k, v in payload.items() if k not in ("computed_at",)}
    clean["frozen_at"] = now_iso()
    raw = json.dumps(clean, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    phash = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    created = now_iso()
    with db.connect() as conn:
        cur = conn.execute(
            "INSERT INTO review_snapshots(trade_date, snapshot_version, payload_hash, payload_json, rule_version, created_at, source_summary) "
            "VALUES(?,?,?,?,?,?,?)",
            (trade_date, 1, phash, raw, RULE_VERSION, created,
             ",".join(payload["quality"].get("sources") or [])))
        snap_id = cur.lastrowid
        conn.execute(
            "INSERT INTO review_jobs(job_type, trade_date, started_at, finished_at, status, message) VALUES(?,?,?,?,?,?)",
            ("freeze_snapshot", trade_date, created, now_iso(), "ok",
             f"snapshot_id={snap_id} hash={phash[:12]} valid={payload['quality']['valid_indices']}/{payload['quality']['total_indices']}"))
    return {"ok": True, "already_frozen": False, "trade_date": trade_date, "snapshot_id": snap_id,
            "version": 1, "payload_hash": phash, "created_at": created,
            "quality": payload["quality"], "message": "已冻结当日复盘快照（不可变）。"}


def get_snapshots(limit: int = 30) -> dict:
    rows = db.query(
        "SELECT snapshot_id, trade_date, snapshot_version, payload_hash, rule_version, created_at, source_summary "
        "FROM review_snapshots ORDER BY trade_date DESC, snapshot_version DESC LIMIT ?", (max(1, min(int(limit or 30), 200)),))
    return {"snapshots": rows, "count": len(rows)}


def sync_review_indices(limit: int = 420) -> dict:
    """同步上证及对照指数日线，并据上证指数日期更新交易日历。"""
    started = now_iso()
    ok = failed = 0
    errors = []
    rows_written = 0
    for cfg in REVIEW_INDICES:
        code = cfg["code"]
        try:
            res = registry.fetch_bars(SYNC_SOURCE, code, limit)
            bars = res.bars or []
            if not bars:
                raise RuntimeError("empty")
            collected = now_iso()
            payload = [(code, b["date"], cfg["name"], b.get("open"), b.get("high"), b.get("low"), b.get("close"),
                        b.get("volume"), None, res.source_id or SYNC_SOURCE, res.data_status or "delayed", collected)
                       for b in bars if b.get("date") and b.get("close") is not None]
            if payload:
                with db.connect() as conn:
                    conn.executemany(
                        "INSERT INTO index_daily(index_code, trade_date, name, open, high, low, close, volume, amount, source_id, data_status, collected_at) "
                        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) "
                        "ON CONFLICT(index_code, trade_date) DO UPDATE SET open=excluded.open, high=excluded.high, low=excluded.low, "
                        "close=excluded.close, volume=excluded.volume, source_id=excluded.source_id, data_status=excluded.data_status, "
                        "collected_at=excluded.collected_at",
                        payload)
                rows_written += len(payload)
            ok += 1
        except Exception as e:  # noqa: BLE001
            failed += 1
            errors.append(f"{code}: {str(e)[:100]}")
    # 交易日历来自上证指数真实交易日
    sh_rows = db.query("SELECT DISTINCT trade_date FROM index_daily WHERE index_code='sh000001' AND trade_date IS NOT NULL ORDER BY trade_date")
    with db.connect() as conn:
        for r in sh_rows:
            conn.execute(
                "INSERT INTO trade_calendar(trade_date, market, is_open, source_id, note) VALUES(?,?,?,?,?) "
                "ON CONFLICT(trade_date, market) DO UPDATE SET is_open=1, source_id=excluded.source_id, note=excluded.note",
                (r["trade_date"], "CN", 1, SYNC_SOURCE, "由上证指数真实交易日推导（非官方节假日日历）"))
        conn.execute(
            "INSERT INTO review_jobs(job_type, trade_date, started_at, finished_at, status, message) VALUES(?,?,?,?,?,?)",
            ("sync_indices", sh_rows[-1]["trade_date"] if sh_rows else None, started, now_iso(),
             "ok" if failed == 0 else "partial",
             f"ok={ok} failed={failed} rows={rows_written}" + (" | " + "; ".join(errors[:6]) if errors else "")))
    return {"ok": ok, "failed": failed, "rows_written": rows_written, "errors": errors[:10],
            "latest_trade_date": sh_rows[-1]["trade_date"] if sh_rows else None,
            "calendar_days": len(sh_rows)}
