# -*- coding: utf-8 -*-
"""V2.1 全球资金流向 API：流向总览/排行榜、配置矩阵、产业资金轮动、流动性环境、数据质量。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..services import fund_flow_service as svc
from .common import ok

router = APIRouter(prefix="/api/v2", tags=["fund-flow"])


@router.get("/fund-flows/overview")
def fund_flows_overview(period: str = "1W", as_of: str | None = None):
    return ok(svc.get_overview(period, as_of or None),
              metadata={"period": period, "currency": "CNY", "scope": "china_etf_share"})


@router.get("/fund-flows/rankings")
def fund_flows_rankings(period: str = "1W", kind: str = "entity",
                        asset_type: str | None = None, region: str | None = None,
                        as_of: str | None = None):
    return ok(svc.get_rankings(period, kind, asset_type, region, as_of or None),
              metadata={"period": period, "kind": kind})


@router.get("/fund-allocation/matrix")
def fund_allocation_matrix(period: str = "1W", mode: str = "flow", as_of: str | None = None):
    return ok(svc.get_matrix(period, mode, as_of or None),
              metadata={"period": period, "mode": mode, "currency": "CNY"})


@router.get("/fund-allocation/cells")
def fund_allocation_cell(region: str, asset_type: str, period: str = "1W",
                         as_of: str | None = None):
    return ok(svc.get_cell_detail(region, asset_type, period, as_of or None),
              metadata={"period": period, "region": region, "asset_type": asset_type})


@router.get("/industry-fund-flows/overview")
def industry_fund_flows_overview(period: str = "1W", as_of: str | None = None):
    return ok(svc.get_industry_overview(period, as_of or None), metadata={"period": period, "as_of": as_of or None})


@router.get("/industry-fund-flows/heatmap")
def industry_fund_flows_heatmap(weeks: int = 12, as_of: str | None = None):
    # 注意：必须声明在 /{theme_id} 之前，否则会被路径参数吞掉
    return ok(svc.get_industry_heatmap(weeks, as_of or None), metadata={"grade": "B", "as_of": as_of or None})


@router.get("/industry-fund-flows/{theme_id}")
def industry_fund_flow_detail(theme_id: str, period: str = "1W", as_of: str | None = None):
    from .. import db
    if not db.query_one("SELECT theme_id FROM theme WHERE theme_id=?", (theme_id,)):
        raise HTTPException(status_code=404, detail="主题不存在")
    return ok(svc.get_industry_detail(theme_id, period, as_of or None), metadata={"period": period, "as_of": as_of or None})


@router.get("/liquidity/environment")
def liquidity_environment(period: str = "1W", as_of: str | None = None):
    return ok(svc.get_liquidity_environment(period, as_of or None), metadata={"period": period, "is_proxy": True, "as_of": as_of or None})


@router.get("/fund-data-quality")
def fund_data_quality():
    return ok(svc.get_data_quality(), metadata={"phase": "v2.1"})
