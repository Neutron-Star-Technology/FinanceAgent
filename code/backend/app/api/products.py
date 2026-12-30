# -*- coding: utf-8 -*-
from __future__ import annotations

import re

from fastapi import APIRouter, Body, HTTPException

from .. import db
from ..services import market_service, sim_service
from ..utils import today_str
from .common import ok

router = APIRouter(prefix="/api/products", tags=["products"])


def _validate_theme_sub(theme_id: str, sub_theme_id: str):
    t = db.query_one("SELECT * FROM theme WHERE theme_id=? AND theme_level=1", (theme_id,))
    if not t:
        raise HTTPException(status_code=400, detail=f"一级主题不存在: {theme_id}")
    s = db.query_one("SELECT * FROM theme WHERE theme_id=? AND theme_level=2", (sub_theme_id,))
    if not s:
        raise HTTPException(status_code=400, detail=f"二级分类不存在: {sub_theme_id}")
    if s["parent_theme_id"] != theme_id:
        raise HTTPException(status_code=400, detail=f"二级分类 {sub_theme_id} 不属于主题 {theme_id}")


def _check_tier_cap(theme_id: str, sub_theme_id: str, tier: str, exclude_pid: str | None = None):
    if tier == "core_default":
        rows = db.query(
            "SELECT product_id FROM product WHERE theme_id=? AND product_tier='core_default' AND active=1",
            (theme_id,))
        cnt = sum(1 for r in rows if r["product_id"] != exclude_pid)
        if cnt >= 5:
            raise HTTPException(
                status_code=400,
                detail="每个一级主题最多 5 个默认核心产品（当前已达上限 5 个；可将产品设为扩展观察产品）")
    elif tier == "extended":
        rows = db.query(
            "SELECT product_id FROM product WHERE sub_theme_id=? AND product_tier='extended' AND active=1",
            (sub_theme_id,))
        cnt = sum(1 for r in rows if r["product_id"] != exclude_pid)
        if cnt >= 5:
            raise HTTPException(status_code=400, detail="每个二级分类最多 5 个扩展观察产品")
    else:
        raise HTTPException(status_code=400, detail="product_tier 只能是 core_default 或 extended")


def _replace_source(pid: str, source_id: str, source_symbol: str):
    with db.connect() as conn:
        conn.execute("DELETE FROM product_source WHERE product_id=?", (pid,))
        conn.execute(
            "INSERT INTO product_source(product_id, source_id, source_symbol, priority) VALUES(?,?,?,1)",
            (pid, source_id, source_symbol))


@router.get("")
def list_products(theme: str | None = None, tier: str | None = None):
    return ok(market_service.get_products_admin(theme, tier))


@router.get("/selector")
def products_selector():
    return ok(market_service.get_products_all_for_selector())


@router.get("/{product_id}")
def get_product(product_id: str, period: str = "1W"):
    data = market_service.get_product_detail(product_id, period)
    if not data:
        raise HTTPException(status_code=404, detail=f"产品不存在: {product_id}")
    return ok(data)


@router.get("/{product_id}/history")
def get_product_history(product_id: str, limit: int = 260, timeframe: str = "day"):
    data = market_service.get_product_history(product_id, limit, timeframe)
    if not data:
        raise HTTPException(status_code=404, detail=f"产品不存在: {product_id}")
    return ok(data)


@router.post("")
def create_product(payload: dict = Body(default={})):
    name = str(payload.get("product_name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="product_name 必填")
    theme_id = str(payload.get("theme_id") or "").strip()
    sub_id = str(payload.get("sub_theme_id") or "").strip()
    _validate_theme_sub(theme_id, sub_id)
    tier = payload.get("product_tier") or "core_default"
    _check_tier_cap(theme_id, sub_id, tier)
    pid = str(payload.get("product_id") or "").strip()
    if not pid:
        base = re.sub(r"[^a-z0-9_]+", "_", str(payload.get("ticker") or name).lower()).strip("_") or "prod"
        pid = f"{sub_id.lower().replace('-', '_')}_{base}"
        n = 2
        while db.query_one("SELECT 1 AS x FROM product WHERE product_id=?", (pid,)):
            pid = f"{sub_id.lower().replace('-', '_')}_{base}_{n}"
            n += 1
    if db.query_one("SELECT 1 AS x FROM product WHERE product_id=?", (pid,)):
        raise HTTPException(status_code=400, detail=f"产品ID已存在: {pid}")
    db.execute(
        "INSERT INTO product(product_id, product_name, ticker, exchange, market_type, asset_type, currency, "
        "quote_unit, theme_id, sub_theme_id, product_role, benchmark_flag, product_tier, active, notes) "
        "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (pid, name, payload.get("ticker", ""), payload.get("exchange", ""),
         payload.get("market_type", "etf"), payload.get("asset_type", "equity"),
         payload.get("currency", "CNY"), payload.get("quote_unit", "元"),
         theme_id, sub_id, payload.get("product_role", "core"),
         int(bool(payload.get("benchmark_flag", False))), tier,
         int(bool(payload.get("active", True))), payload.get("notes", "")))
    src_id, sym = payload.get("source_id"), payload.get("source_symbol")
    if src_id and sym:
        _replace_source(pid, src_id, sym)
    for extra in payload.get("extra_sub_theme_ids") or []:
        db.execute(
            "INSERT OR IGNORE INTO product_theme_link(product_id, sub_theme_id, link_type) VALUES(?,?,?)",
            (pid, extra, "shared"))
    if tier == "core_default" and payload.get("weight") is not None:
        db.execute(
            "INSERT OR REPLACE INTO product_weight(theme_id, product_id, weight, weight_method, effective_date) "
            "VALUES(?,?,?,?,?)", (theme_id, pid, float(payload["weight"]), "manual", today_str()))
    market_service.recompute_after_catalog_change()
    return ok(db.query_one("SELECT * FROM product WHERE product_id=?", (pid,)))


@router.put("/{product_id}")
def update_product(product_id: str, payload: dict = Body(default={})):
    p = db.query_one("SELECT * FROM product WHERE product_id=?", (product_id,))
    if not p:
        raise HTTPException(status_code=404, detail=f"产品不存在: {product_id}")
    new_theme = str(payload.get("theme_id", p["theme_id"]) or p["theme_id"])
    new_sub = str(payload.get("sub_theme_id", p["sub_theme_id"]) or p["sub_theme_id"])
    new_tier = payload.get("product_tier", p["product_tier"]) or p["product_tier"]
    if new_theme != p["theme_id"] or new_sub != p["sub_theme_id"]:
        _validate_theme_sub(new_theme, new_sub)
    if "product_tier" in payload or new_theme != p["theme_id"] or new_sub != p["sub_theme_id"]:
        _check_tier_cap(new_theme, new_sub, new_tier, exclude_pid=product_id)
    fields, params = [], []
    for key in ("product_name", "ticker", "exchange", "market_type", "asset_type", "currency",
                "quote_unit", "theme_id", "sub_theme_id", "product_role", "product_tier", "notes"):
        if key in payload:
            fields.append(f"{key}=?")
            params.append(payload[key])
    if "benchmark_flag" in payload:
        fields.append("benchmark_flag=?")
        params.append(int(bool(payload["benchmark_flag"])))
    if "active" in payload:
        fields.append("active=?")
        params.append(int(bool(payload["active"])))
    if fields:
        params.append(product_id)
        db.execute(f"UPDATE product SET {', '.join(fields)} WHERE product_id=?", tuple(params))
    if payload.get("source_id") and payload.get("source_symbol"):
        _replace_source(product_id, payload["source_id"], payload["source_symbol"])
    if "extra_sub_theme_ids" in payload:
        with db.connect() as conn:
            conn.execute("DELETE FROM product_theme_link WHERE product_id=?", (product_id,))
            for extra in payload.get("extra_sub_theme_ids") or []:
                conn.execute(
                    "INSERT OR IGNORE INTO product_theme_link(product_id, sub_theme_id, link_type) VALUES(?,?,?)",
                    (product_id, extra, "shared"))
    market_service.recompute_after_catalog_change()
    sim_service.clear()
    return ok(db.query_one("SELECT * FROM product WHERE product_id=?", (product_id,)))


@router.delete("/{product_id}")
def delete_product(product_id: str):
    p = db.query_one("SELECT * FROM product WHERE product_id=?", (product_id,))
    if not p:
        raise HTTPException(status_code=404, detail=f"产品不存在: {product_id}")
    with db.connect() as conn:
        for t in ("product_source", "product_weight", "product_theme_link"):
            conn.execute(f"DELETE FROM {t} WHERE product_id=?", (product_id,))
        conn.execute("DELETE FROM product WHERE product_id=?", (product_id,))
    market_service.recompute_after_catalog_change()
    sim_service.clear()
    return ok({"deleted": product_id})
