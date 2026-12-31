# -*- coding: utf-8 -*-
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..services import network_service, overview_service
from .common import ok

router = APIRouter(prefix="/api/network", tags=["network"])


@router.get("/entities")
def entities():
    return ok(network_service.list_entities())


@router.get("/graph")
def graph(center: str = "theme:T03", window: int = 120, group: str = "all",
          min_strength: float = 0.0, period: str = "1W", limit: int = 10,
          as_of: str | None = None):
    ctype, _, cid = (center or "").partition(":")
    if not cid:
        raise HTTPException(status_code=400, detail="center 需形如 theme:T03 / instrument:cm_gold / macro:cn_cpi")
    try:
        data = network_service.get_network(ctype, cid, window, group, min_strength, period, limit, as_of or None)
    except ValueError as e:
        raise HTTPException(status_code=404 if "不存在" in str(e) else 400, detail=str(e)) from e
    return ok(data, metadata={"center": center, "window": window, "group": group, "period": period})


@router.get("/divergences")
def divergences(period: str = "1W", as_of: str | None = None):
    return ok(overview_service.get_divergences(period, as_of or None), metadata={"period": period, "as_of": as_of or None})
