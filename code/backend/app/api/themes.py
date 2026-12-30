# -*- coding: utf-8 -*-
from __future__ import annotations

import re

from fastapi import APIRouter, Body, HTTPException

from .. import db
from ..services import market_service, sim_service
from .common import ok

router = APIRouter(prefix="/api/themes", tags=["themes"])


@router.get("")
def list_themes():
    return ok(market_service.get_themes_tree())


@router.get("/{theme_id}")
def get_theme(theme_id: str, period: str = "1W", timeframe: str = "day", market: str = "cn",
              as_of: str | None = None):
    data = market_service.get_theme_detail(theme_id, period, timeframe, market, as_of=as_of or None)
    if not data:
        raise HTTPException(status_code=404, detail=f"主题不存在: {theme_id}")
    return ok(data)


@router.post("")
def create_theme(payload: dict = Body(default={})):
    name = str(payload.get("theme_name") or "").strip()
    if not name:
        raise HTTPException(status_code=400, detail="theme_name 必填")
    parent = payload.get("parent_theme_id") or None
    if parent:
        p = db.query_one("SELECT * FROM theme WHERE theme_id=? AND theme_level=1", (parent,))
        if not p:
            raise HTTPException(status_code=400, detail=f"父级一级主题不存在: {parent}")
        theme_id = str(payload.get("theme_id") or "").strip()
        if not theme_id:
            subs = db.query("SELECT theme_id FROM theme WHERE parent_theme_id=?", (parent,))
            n = len(subs) + 1
            while db.query_one("SELECT 1 AS x FROM theme WHERE theme_id=?", (f"{parent}-S{n}",)):
                n += 1
            theme_id = f"{parent}-S{n}"
        level = 2
    else:
        theme_id = str(payload.get("theme_id") or "").strip()
        if not theme_id:
            rows = db.query("SELECT theme_id FROM theme WHERE theme_level=1")
            nums = [int(m.group(1)) for r in rows if (m := re.match(r"^T(\d+)$", r["theme_id"]))]
            theme_id = "T%02d" % ((max(nums) + 1) if nums else 1)
        level = 1
    if db.query_one("SELECT 1 AS x FROM theme WHERE theme_id=?", (theme_id,)):
        raise HTTPException(status_code=400, detail=f"主题ID已存在: {theme_id}")
    order = payload.get("display_order")
    if order is None:
        q = db.query_one(
            "SELECT COALESCE(MAX(display_order),0)+1 AS n FROM theme WHERE "
            + ("parent_theme_id=?" if parent else "theme_level=1"),
            (parent,) if parent else ())
        order = q["n"]
    db.execute(
        "INSERT INTO theme(theme_id, theme_name, parent_theme_id, theme_level, description, display_order, enabled) "
        "VALUES(?,?,?,?,?,?,?)",
        (theme_id, name, parent, level, payload.get("description", ""), int(order),
         int(bool(payload.get("enabled", True)))))
    market_service.recompute_after_catalog_change()
    return ok(db.query_one("SELECT * FROM theme WHERE theme_id=?", (theme_id,)))


@router.put("/{theme_id}")
def update_theme(theme_id: str, payload: dict = Body(default={})):
    t = db.query_one("SELECT * FROM theme WHERE theme_id=?", (theme_id,))
    if not t:
        raise HTTPException(status_code=404, detail=f"主题不存在: {theme_id}")
    fields = []
    params = []
    for key in ("theme_name", "description", "display_order"):
        if key in payload:
            fields.append(f"{key}=?")
            params.append(payload[key])
    if "enabled" in payload:
        fields.append("enabled=?")
        params.append(int(bool(payload["enabled"])))
    if fields:
        params.append(theme_id)
        db.execute(f"UPDATE theme SET {', '.join(fields)} WHERE theme_id=?", tuple(params))
        market_service.recompute_after_catalog_change()
    return ok(db.query_one("SELECT * FROM theme WHERE theme_id=?", (theme_id,)))


@router.delete("/{theme_id}")
def delete_theme(theme_id: str):
    t = db.query_one("SELECT * FROM theme WHERE theme_id=?", (theme_id,))
    if not t:
        raise HTTPException(status_code=404, detail=f"主题不存在: {theme_id}")
    children = db.query("SELECT theme_id FROM theme WHERE parent_theme_id=?", (theme_id,))
    if children:
        raise HTTPException(status_code=400, detail="该主题下存在二级分类，请先删除或迁移二级分类")
    prods = db.query("SELECT product_id FROM product WHERE theme_id=? OR sub_theme_id=?", (theme_id, theme_id))
    if prods:
        raise HTTPException(status_code=400, detail="该主题下存在产品，请先解绑产品")
    db.execute("DELETE FROM theme WHERE theme_id=?", (theme_id,))
    market_service.recompute_after_catalog_change()
    return ok({"deleted": theme_id})


@router.get("/{theme_id}/weights")
def get_weights(theme_id: str):
    t = db.query_one("SELECT * FROM theme WHERE theme_id=? AND theme_level=1", (theme_id,))
    if not t:
        raise HTTPException(status_code=404, detail=f"主题不存在: {theme_id}")
    rows = db.query(
        "SELECT p.product_id, p.product_name, p.ticker, p.product_role, "
        "(SELECT w.weight FROM product_weight w WHERE w.theme_id=p.theme_id AND w.product_id=p.product_id "
        " ORDER BY w.effective_date DESC LIMIT 1) AS weight "
        "FROM product p WHERE p.theme_id=? AND p.product_tier='core_default' AND p.active=1 "
        "ORDER BY weight DESC, p.product_id", (theme_id,))
    return ok({"theme_id": theme_id, "items": rows})


@router.put("/{theme_id}/weights")
def put_weights(theme_id: str, payload: dict = Body(default={})):
    items = payload.get("items") or []
    try:
        market_service.update_weights(theme_id, items)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    sim_service.clear()
    return ok({"theme_id": theme_id, "items": items})
