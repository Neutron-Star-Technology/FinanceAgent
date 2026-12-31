# -*- coding: utf-8 -*-
from __future__ import annotations

from fastapi import APIRouter

from ..services import dashboard_network, dashboard_service
from .common import ok

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])


@router.get("/overview")
def overview(period: str = "1W", as_of: str | None = None):
    return ok(dashboard_service.get_overview(period, as_of or None), metadata={"period": period, "as_of": as_of or None})


@router.get("/treemap")
def treemap(period: str = "1W", region: str | None = None, class_id: str | None = None,
            indicator_type: str | None = None, data_status: str | None = None, as_of: str | None = None):
    return ok(dashboard_service.get_treemap(period, region, class_id, indicator_type, data_status, as_of or None),
              metadata={"period": period, "as_of": as_of or None})


@router.get("/regions")
def regions(period: str = "1W", region: str | None = None, as_of: str | None = None):
    return ok(dashboard_service.get_regions(period, region, as_of or None), metadata={"period": period, "as_of": as_of or None})


@router.get("/industry-map")
def industry_map(period: str = "1W", theme: str | None = None, as_of: str | None = None):
    return ok(dashboard_service.get_industry_map(period, theme, as_of or None), metadata={"period": period, "as_of": as_of or None})


@router.get("/breadth")
def breadth(period: str = "1W", region: str | None = None, as_of: str | None = None):
    return ok(dashboard_service.get_breadth(period, region, as_of or None), metadata={"period": period, "as_of": as_of or None})


@router.get("/network")
def network(period: str = "1W", theme: str | None = None, class_id: str | None = None,
            region: str | None = None, relation_type: str | None = None, min_strength: float = 0.0,
            as_of: str | None = None):
    return ok(dashboard_network.get_layered_network(period, theme, class_id, region, relation_type, min_strength, as_of or None),
              metadata={"period": period, "as_of": as_of or None})


@router.get("/divergences")
def divergences(period: str = "1W", theme: str | None = None, region: str | None = None,
                as_of: str | None = None):
    return ok(dashboard_network.get_divergence_center(period, theme, region, as_of or None),
              metadata={"period": period, "as_of": as_of or None})
