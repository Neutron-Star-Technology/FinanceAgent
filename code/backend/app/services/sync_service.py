# -*- coding: utf-8 -*-
"""行情同步服务：按产品主源/备源抓取日K入库 -> 重算指标。"""
from __future__ import annotations

import threading
import traceback

from .. import config, db
from ..providers import registry
from ..utils import now_iso
from . import indicator_service

_lock = threading.Lock()
_state = {
    "running": False, "trigger": None, "started_at": None, "finished_at": None,
    "total": 0, "processed": 0, "ok": 0, "failed": 0, "fallback_ok": 0,
    "last_error": None, "current": None,
}


def get_state() -> dict:
    return dict(_state)


def _store_bars(product_id: str, one_source: str, result) -> int:
    rows = []
    for b in result.bars:
        if b.get("date") is None or b.get("close") is None:
            continue
        rows.append((product_id, b["date"], "1d", b.get("open"), b.get("high"), b.get("low"),
                     b.get("close"), b.get("volume"), b.get("open_interest"),
                     one_source, result.data_status or "delayed"))
    if rows:
        with db.connect() as conn:
            conn.executemany(
                "INSERT OR REPLACE INTO market_data(product_id, timestamp, period, open, high, low, "
                "close, volume, open_interest, source_id, data_status) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
                rows)
    return len(rows)


def run_sync(trigger: str = "manual") -> None:
    if not _lock.acquire(blocking=False):
        return
    started = now_iso()
    _state.update({"running": True, "trigger": trigger, "started_at": started,
                   "finished_at": None, "total": 0, "processed": 0, "ok": 0, "failed": 0,
                   "fallback_ok": 0, "last_error": None, "current": None})
    try:
        products = db.query(
            "SELECT p.* FROM product p WHERE p.active=1 ORDER BY p.theme_id, p.product_id")
        _state["total"] = len(products)
        failed_msgs = []
        for idx, p in enumerate(products):
            pid = p["product_id"]
            _state["current"] = pid
            sources = db.query(
                "SELECT * FROM product_source WHERE product_id=? ORDER BY priority ASC, source_id ASC",
                (pid,))
            fetched = None
            errs = []
            for si, src in enumerate(sources):
                try:
                    res = registry.fetch_bars(src["source_id"], src["source_symbol"],
                                              config.SYNC_LIMIT, product=p)
                    if res.bars:
                        fetched = (src, res, si)
                        break
                    errs.append(f"{src['source_id']}: empty")
                except Exception as e:  # noqa: BLE001
                    errs.append(f"{src['source_id']}: {str(e)[:120]}")
            if fetched:
                src, res, si = fetched
                _store_bars(pid, res.source_id, res)
                _state["ok"] += 1
                if si > 0:
                    _state["fallback_ok"] += 1
            else:
                _state["failed"] += 1
                failed_msgs.append(f"{pid}: " + "; ".join(errs))
            _state["processed"] = idx + 1
        calc_time = indicator_service.compute_and_store_all()
        v2_summary = None
        try:
            from . import v2_sync, v2_service as _v2
            _state["current"] = "v2_sync"
            v2_summary = v2_sync.sync_all(progress_cb=lambda c: _state.__setitem__("current", c))
            _v2.clear_caches()
        except Exception as e:  # noqa: BLE001
            _state["last_error"] = f"v2: {str(e)[:160]}"
        review_summary = None
        try:
            from . import review_service as _rv
            _state["current"] = "review_indices"
            review_summary = _rv.sync_review_indices()
        except Exception as e:  # noqa: BLE001
            _state["last_error"] = f"review: {str(e)[:160]}"
        fund_summary = None
        try:
            from . import fund_flow_service as _ff
            _state["current"] = "fund_flow"
            fund_summary = _ff.sync_fund_data(
                trigger=trigger, progress_cb=lambda c: _state.__setitem__("current", c))
        except Exception as e:  # noqa: BLE001
            _state["last_error"] = f"fund_flow: {str(e)[:160]}"
        try:
            from . import market_service as _ms
            _ms.clear_asof_cache()
        except Exception:  # noqa: BLE001
            pass
        status = "ok" if _state["failed"] == 0 else ("partial" if _state["ok"] > 0 else "failed")
        msg = f"sync {status}: ok={_state['ok']} failed={_state['failed']} fallback={_state['fallback_ok']} calc={calc_time}"
        if v2_summary and not v2_summary.get("skipped"):
            msg += (f" | v2 assets ok={v2_summary.get('ok')} failed={v2_summary.get('failed')}"
                    f" macro ok={v2_summary.get('macro_ok')} failed={v2_summary.get('macro_failed')}")
        if review_summary:
            msg += f" | review indices ok={review_summary.get('ok')} failed={review_summary.get('failed')} latest={review_summary.get('latest_trade_date')}"
        if fund_summary and not fund_summary.get("skipped"):
            msg += (f" | fund sse={fund_summary.get('sse_rows')} szse={fund_summary.get('szse_rows')}"
                    f" nav={fund_summary.get('nav_rows')} aum={fund_summary.get('aum_rows')}"
                    f" flow={fund_summary.get('flow_rows')}")
        if failed_msgs:
            msg += " | " + " || ".join(failed_msgs[:8])
        db.execute(
            "INSERT INTO sync_log(source_id, started_at, finished_at, status, rows_ok, rows_failed, message) "
            "VALUES(?,?,?,?,?,?,?)",
            ("sync_all:" + trigger, started, now_iso(), status,
             _state["ok"], _state["failed"], msg[:2000]))
    except Exception as e:  # noqa: BLE001
        _state["last_error"] = str(e)
        try:
            db.execute(
                "INSERT INTO sync_log(source_id, started_at, finished_at, status, rows_ok, rows_failed, message) "
                "VALUES(?,?,?,?,?,?,?)",
                ("sync_all:" + trigger, started, now_iso(), "failed", _state["ok"],
                 _state["failed"], traceback.format_exc()[-1500:]))
        except Exception:  # noqa: BLE001
            pass
    finally:
        _state["running"] = False
        _state["finished_at"] = now_iso()
        _state["current"] = None
        _lock.release()


def start_sync_async(trigger: str = "manual") -> bool:
    if _state["running"]:
        return False
    t = threading.Thread(target=run_sync, args=(trigger,), daemon=True, name="gmr-sync")
    t.start()
    return True
