# -*- coding: utf-8 -*-
from __future__ import annotations

from fastapi import APIRouter

from ..services import overview_service
from .common import ok

router = APIRouter(prefix="/api/overview", tags=["overview"])


@router.get("")
def overview(period: str = "1W", as_of: str | None = None):
    return ok(overview_service.get_overview(period, as_of or None),
              metadata={"period": period, "as_of": as_of or None})
