# -*- coding: utf-8 -*-
from __future__ import annotations

from fastapi import APIRouter, Body, HTTPException

from ..services import review_service
from .common import ok

router = APIRouter(prefix="/api/review", tags=["review"])


@router.get("/calendar")
def calendar(limit: int = 120):
    return ok(review_service.get_calendar(limit))


@router.get("/daily")
def daily(trade_date: str | None = None):
    try:
        data = review_service.get_daily(trade_date or None)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return ok(data, metadata={"rule_version": review_service.RULE_VERSION, "trade_date": data.get("trade_date")})


@router.post("/snapshot/freeze")
def freeze(payload: dict = Body(default={})):
    trade_date = str((payload or {}).get("trade_date") or "").strip()
    if not trade_date:
        raise HTTPException(status_code=400, detail="trade_date 必填")
    try:
        data = review_service.freeze_snapshot(trade_date)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return ok(data)


@router.get("/snapshots")
def snapshots(limit: int = 30):
    return ok(review_service.get_snapshots(limit))


@router.post("/sync")
def sync():
    return ok(review_service.sync_review_indices())
