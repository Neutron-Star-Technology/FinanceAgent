# -*- coding: utf-8 -*-
from __future__ import annotations

import threading

from fastapi import APIRouter, Body, HTTPException, Request

from .. import config, db
from ..services import harness_diagnostic_service, market_service, sim_service, sync_service
from ..utils import now_iso
from .common import ok

router = APIRouter(prefix="/api", tags=["system"])


@router.get("/health")
def health():
    return {"status": "ok", "time": now_iso(), "pid": __import__("os").getpid()}


@router.get("/settings")
def get_settings():
    data = db.all_settings()
    data.pop("deepseek_api_key", None)
    data["deepseek_configured"] = bool(
        (__import__("os").environ.get("GMR_DEEPSEEK_API_KEY") or "").strip()
        or (db.get_setting("deepseek_api_key", "") or "").strip()
    )
    return ok(data)


@router.put("/settings")
def put_settings(payload: dict = Body(default={})):
    allowed = {
        "sign_mode": {"center_out", "bidirectional"},
        "color_scheme": {"red_up", "green_up"},
        "scale_mode": {"fixed", "auto"},
        "simulated_mode": {"true", "false"},
    }
    updates = {}
    for k, v in payload.items():
        if k == "deepseek_api_key":
            continue
        if k not in allowed:
            raise HTTPException(status_code=400, detail=f"不支持的设置项: {k}")
        val = str(v).lower() if isinstance(v, bool) or k == "simulated_mode" else str(v)
        if val not in allowed[k]:
            raise HTTPException(status_code=400, detail=f"设置项 {k} 的取值无效: {v}")
        updates[k] = val
    old_sim = db.get_setting("simulated_mode", "false")
    for k, v in updates.items():
        db.set_setting(k, v)
    if "deepseek_api_key" in payload:
        key = str(payload.get("deepseek_api_key") or "").strip()
        db.set_setting("deepseek_api_key", key)
    if old_sim != db.get_setting("simulated_mode", "false"):
        sim_service.clear()
    data = db.all_settings()
    data.pop("deepseek_api_key", None)
    data["deepseek_configured"] = bool(
        (__import__("os").environ.get("GMR_DEEPSEEK_API_KEY") or "").strip()
        or (db.get_setting("deepseek_api_key", "") or "").strip()
    )
    return ok(data)


@router.get("/meta")
def meta():
    return ok(market_service.get_meta())


@router.get("/system/data-status")
def data_status():
    return ok(market_service.get_data_status())


@router.get("/system/sync-state")
def sync_state():
    return ok(sync_service.get_state())


@router.post("/system/sync")
def trigger_sync():
    started = sync_service.start_sync_async("manual")
    return ok({"started": started, "state": sync_service.get_state()})


@router.get("/system/harness-status")
def harness_status():
    return ok(harness_diagnostic_service.get_harness_status())


@router.post("/system/harness-test")
def harness_test(payload: dict = Body(default={})):
    period = str((payload or {}).get("period") or "1W")
    return ok(harness_diagnostic_service.run_harness_test(period))


@router.post("/system/harness-reset")
def harness_reset(payload: dict = Body(default={})):
    period = str((payload or {}).get("period") or "1W")
    return ok(harness_diagnostic_service.reset_harness_session(period))


@router.post("/system/shutdown")
def shutdown(request: Request):
    server = getattr(request.app.state, "server", None)

    def _stop():
        if server is not None:
            server.should_exit = True
        else:
            import os
            import signal
            os.kill(os.getpid(), signal.SIGTERM)

    threading.Timer(0.4, _stop).start()
    return ok({"shutting_down": True})
