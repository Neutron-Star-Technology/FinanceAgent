# -*- coding: utf-8 -*-
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import config
from ..services import conclusion_service, liquidity_service, snapshot_service
from .common import ok

router = APIRouter(prefix="/api", tags=["insight"])


@router.get("/liquidity/radar")
def liquidity_radar(period: str = "1W", as_of: str | None = None):
    if period not in config.PERIOD_KEYS:
        raise HTTPException(status_code=400, detail="不支持的周期")
    return ok(liquidity_service.get_liquidity_radar(period, as_of=as_of or None),
              metadata={"period": period, "as_of": as_of or None})


@router.get("/snapshot")
def snapshot(period: str = "1W", as_of: str | None = None):
    if period not in config.PERIOD_KEYS:
        raise HTTPException(status_code=400, detail="不支持的周期")
    return ok(snapshot_service.build_snapshot(period, as_of or None),
              metadata={"period": period, "schema": snapshot_service.SCHEMA, "as_of": as_of or None})


@router.get("/overview/conclusion")
def conclusion(period: str = "1W", use_ai: bool = True, force: bool = False, as_of: str | None = None):
    if period not in config.PERIOD_KEYS:
        raise HTTPException(status_code=400, detail="不支持的周期")
    return ok(conclusion_service.get_conclusion(period, use_ai=use_ai, force=force, as_of=as_of or None),
              metadata={"period": period, "as_of": as_of or None})
