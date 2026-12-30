# -*- coding: utf-8 -*-
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..services import v2_service
from .common import ok

router = APIRouter(prefix="/api/assets", tags=["assets"])


@router.get("/tree")
def tree():
    return ok(v2_service.get_asset_tree())


@router.get("/radar")
def radar(period: str = "1W", level: str = "class", class_id: str | None = None,
          sub_id: str | None = None, region: str | None = None, as_of: str | None = None,
          currency: str | None = None, market: str | None = None):
    try:
        data = v2_service.get_asset_radar(period, level, class_id, sub_id, region, as_of or None,
                                          currency or None, market or None)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return ok(data, metadata={"period": period, "level": level, "as_of": data.get("as_of")})


@router.get("/instruments/{instrument_id}")
def instrument(instrument_id: str, period: str = "1W"):
    data = v2_service.get_instrument_detail(instrument_id, period)
    if not data:
        raise HTTPException(status_code=404, detail="资产标的不存在")
    return ok(data, metadata={"period": period})


@router.get("/admin")
def admin():
    return ok(v2_service.get_assets_admin())
