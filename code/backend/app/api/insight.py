# -*- coding: utf-8 -*-
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from .. import config
from ..services import conclusion_service, liquidity_service, snapshot_service
from .common import ok

router = APIRouter(prefix="/api", tags=["insight"])


@router.get("/liquidity/radar")
def liquidity_radar(period: str = "1W"):
    if period not in config.PERIOD_KEYS:
        raise HTTPException(status_code=400, detail="不支持的周期")
    return ok(liquidity_service.get_liquidity_radar(period), metadata={"period": period})


@router.get("/snapshot")
def snapshot(period: str = "1W"):
    if period not in config.PERIOD_KEYS:
        raise HTTPException(status_code=400, detail="不支持的周期")
    return ok(snapshot_service.build_snapshot(period), metadata={"period": period, "schema": snapshot_service.SCHEMA})


@router.get("/overview/conclusion")
def conclusion(period: str = "1W", use_ai: bool = True, force: bool = False):
    if period not in config.PERIOD_KEYS:
        raise HTTPException(status_code=400, detail="不支持的周期")
    return ok(conclusion_service.get_conclusion(period, use_ai=use_ai, force=force), metadata={"period": period})
