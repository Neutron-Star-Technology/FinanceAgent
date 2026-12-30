# -*- coding: utf-8 -*-
from __future__ import annotations

from fastapi import APIRouter

from ..services import dashboard_network, dashboard_service
from .common import ok

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/overview")
def overview(period: str = "1W"):
    return ok(dashboard_service.get_overview(period), metadata={"period": period})


@router.get("/treemap")
def treemap(period: str = "1W", region: str | None = None, class_id: str | None = None,
            indicator_type: str | None = None, data_status: str | None = None):
    return ok(dashboard_service.get_treemap(period, region, class_id, indicator_type, data_status),
              metadata={"period": period})


@router.get("/regions")
def regions(period: str = "1W", region: str | None = None):
    return ok(dashboard_service.get_regions(period, region), metadata={"period": period})


@router.get("/industry-map")
def industry_map(period: str = "1W", theme: str | None = None):
    return ok(dashboard_service.get_industry_map(period, theme), metadata={"period": period})


@router.get("/breadth")
def breadth(period: str = "1W", region: str | None = None):
    return ok(dashboard_service.get_breadth(period, region), metadata={"period": period})


@router.get("/network")
def network(period: str = "1W", theme: str | None = None, class_id: str | None = None,
            region: str | None = None, relation_type: str | None = None, min_strength: float = 0.0):
    return ok(dashboard_network.get_layered_network(period, theme, class_id, region, relation_type, min_strength),
              metadata={"period": period})


@router.get("/divergences")
def divergences(period: str = "1W", theme: str | None = None, region: str | None = None):
    return ok(dashboard_network.get_divergence_center(period, theme, region), metadata={"period": period})
