# -*- coding: utf-8 -*-
from __future__ import annotations

from fastapi import APIRouter

from ..services import v2_service
from .common import ok

router = APIRouter(prefix="/api/macro", tags=["macro"])


@router.get("/overview")
def overview(region: str | None = None, period: str = "1W"):
    return ok(v2_service.get_macro_overview(region or None, period), metadata={"period": period, "region": region})


@router.get("/admin")
def admin():
    return ok(v2_service.get_macro_admin())
