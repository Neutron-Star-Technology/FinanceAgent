# -*- coding: utf-8 -*-
"""V2 数据同步：资产标的历史行情（instrument_observation）+ 宏观低频观测（macro_observation）。"""
from __future__ import annotations

import threading

from .. import config, db
from ..providers import eastmoney_macro, registry
from ..utils import now_iso

_lock = threading.Lock()
_state = {"running": False, "total": 0, "processed": 0, "ok": 0, "failed": 0,
          "macro_ok": 0, "macro_failed": 0, "errors": []}


def get_state() -> dict:
    return dict(_state)


def _store_instrument(inst_id: str, source_id: str, res) -> int:
    rows = []
    for b in res.bars:
        if not b.get("date") or b.get("close") is None:
            continue
        rows.append((inst_id, b["date"], b.get("open"), b.get("high"), b.get("low"), b.get("close"),
                     b.get("volume"), b.get("open_interest"), source_id, res.data_status or "delayed"))
    if rows:
        with db.connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO instrument_observation(instrument_id, date, open, high, low, close, "
                "volume, open_interest, source_id, data_status) VALUES(?,?,?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def _store_macro(ind: dict, series: list[dict]) -> int:
    rows = []
    prev_val = None
    prev_by_date = {}
    existing = {r["report_date"]: r["value"] for r in db.query(
        "SELECT report_date, value FROM macro_observation WHERE indicator_id=?", (ind["indicator_id"],))}
    for item in series:
        d = item["date"]
        if d in existing and existing[d] is not None:
            prev_by_date[d] = existing[d]
    cleaned = []
    for item in series:
        v = item.get("value")
        if v is None:
            continue
        cleaned.append(item)
    cleaned.sort(key=lambda x: x["date"])
    for i, item in enumerate(cleaned):
        v = item["value"]
        prev = cleaned[i - 1]["value"] if i > 0 else None
        rows.append((ind["indicator_id"], item["date"], item.get("reference_period", ""),
                     item.get("published_at", ""), float(v), prev,
                     "数据源未提供修订标记", ind.get("source_id") or "eastmoney_macro", "low_frequency"))
    if rows:
        with db.connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO macro_observation(indicator_id, report_date, reference_period, "
                "published_at, value, prev_value, revision_status, source_id, data_status) "
                "VALUES(?,?,?,?,?,?,?,?,?)", rows)
    return len(rows)


def sync_all(progress_cb=None) -> dict:
    if not _lock.acquire(blocking=False):
        return {"skipped": True}
    _state.update({"running": True, "total": 0, "processed": 0, "ok": 0, "failed": 0,
                   "macro_ok": 0, "macro_failed": 0, "errors": []})
    try:
        instruments = db.query(
            "SELECT * FROM asset_instrument WHERE active=1 ORDER BY display_order, instrument_id")
        _state["total"] = len(instruments)
        for idx, inst in enumerate(instruments):
            iid = inst["instrument_id"]
            src_id, sym = inst.get("source_id"), inst.get("source_symbol")
            if progress_cb:
                progress_cb(f"asset:{iid}")
            try:
                if not src_id or not sym:
                    raise RuntimeError("缺少数据源配置")
                res = registry.fetch_bars(src_id, sym, config.SYNC_LIMIT,
                                          product={"product_id": iid, "asset_type": "etf"})
                if not res.bars:
                    raise RuntimeError("empty")
                _store_instrument(iid, res.source_id or src_id, res)
                _state["ok"] += 1
            except Exception as e:  # noqa: BLE001
                _state["failed"] += 1
                _state["errors"].append(f"{iid}: {str(e)[:100]}")
            _state["processed"] = idx + 1

        indicators = db.query("SELECT * FROM macro_indicator WHERE active=1 ORDER BY indicator_id")
        if progress_cb:
            progress_cb("macro")
        for ind in indicators:
            try:
                series = eastmoney_macro.fetch_macro_series(ind["source_symbol"])
                if not series:
                    raise RuntimeError("empty")
                _store_macro(ind, series)
                _state["macro_ok"] += 1
            except Exception as e:  # noqa: BLE001
                _state["macro_failed"] += 1
                _state["errors"].append(f"macro:{ind['indicator_id']}: {str(e)[:100]}")
        summary = {"ok": _state["ok"], "failed": _state["failed"],
                   "macro_ok": _state["macro_ok"], "macro_failed": _state["macro_failed"],
                   "errors": _state["errors"][:12]}
        db.execute(
            "INSERT INTO sync_log(source_id, started_at, finished_at, status, rows_ok, rows_failed, message) "
            "VALUES(?,?,?,?,?,?,?)",
            ("v2_sync", now_iso(), now_iso(),
             "ok" if summary["failed"] == 0 and summary["macro_failed"] == 0 else "partial",
             summary["ok"] + summary["macro_ok"], summary["failed"] + summary["macro_failed"],
             f"assets ok={summary['ok']} failed={summary['failed']} | macro ok={summary['macro_ok']} "
             f"failed={summary['macro_failed']} | " + " || ".join(summary["errors"])[:1200]))
        return summary
    finally:
        _state["running"] = False
        _lock.release()
