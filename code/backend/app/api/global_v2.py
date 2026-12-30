# -*- coding: utf-8 -*-
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..services import global_v2_service as g2
from .common import ok

router = APIRouter(prefix="/api/v2", tags=["global-v2"])


@router.get("/coverage/themes")
def coverage_themes():
    return ok(g2.get_coverage_themes(), metadata={"phase": "phase1", "rule_version": "coverage_audit_v2_phase1"})


@router.get("/data-sources/health")
def data_sources_health():
    return ok(g2.get_data_sources_health(), metadata={"phase": "phase1"})


@router.get("/themes/{theme_id}/regions")
def theme_regions(theme_id: str, period: str = "1W"):
    data = g2.get_theme_regions(theme_id, period)
    if not data:
        raise HTTPException(status_code=404, detail="主题不存在")
    return ok(data, metadata={"phase": "phase1", "period": period, "currency_basis": "local"})


@router.get("/themes/{theme_id}/products")
def theme_products(theme_id: str, region: str | None = None):
    data = g2.get_theme_products(theme_id, region)
    if not data:
        raise HTTPException(status_code=404, detail="主题不存在")
    return ok(data, metadata={"phase": "phase1"})


@router.get("/industry/global-matrix")
def industry_global_matrix(period: str = "1W", currency_basis: str = "local"):
    return ok(g2.get_global_matrix(period, currency_basis), metadata={"phase": "phase1", "period": period, "currency_basis": currency_basis})


@router.get("/results/{result_id}/explain")
def result_explain(result_id: str):
    return ok({
        "result_id": result_id, "status": "unavailable",
        "message": "新版全球计算结果尚未发布（Phase 1 仅完成数据模型与覆盖审计；等待外部客观区域权重数据源与 Phase 3 计算引擎）。",
        "rule_version": "global_industry_v2_phase1",
    }, metadata={"phase": "phase1"})
