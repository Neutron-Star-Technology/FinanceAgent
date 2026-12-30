# -*- coding: utf-8 -*-
from __future__ import annotations

import json
import re

from fastapi import APIRouter, Body, HTTPException

from .. import config, db
from ..snapshot import capture, script_gen
from ..utils import now_iso
from .common import ok

router = APIRouter(prefix="/api", tags=["screenshots"])

_CFG_ID_RE = re.compile(r"^[A-Za-z0-9_\-]{1,64}$")
_VIEWPORT_RE = re.compile(r"^\d{2,5}x\d{2,5}$")


def _row_to_dict(r: dict) -> dict:
    try:
        params = json.loads(r.get("params_json") or "{}")
    except Exception:  # noqa: BLE001
        params = {}
    return {
        "config_id": r["config_id"], "name": r["name"], "route": r["route"],
        "params": params, "viewport": r["viewport"], "full_page": bool(r["full_page"]),
        "selector": r.get("selector") or "", "format": r["format"],
        "file_template": r["file_template"], "output_dir": r["output_dir"],
        "enabled": bool(r["enabled"]), "updated_at": r.get("updated_at") or "",
    }


def _validate(payload: dict, *, create: bool):
    if create:
        cid = str(payload.get("config_id") or "").strip()
        if not _CFG_ID_RE.match(cid):
            raise HTTPException(status_code=400, detail="config_id 只能包含字母/数字/下划线/连字符")
    for key in ("name", "route"):
        if key in payload and not str(payload.get(key) or "").strip():
            raise HTTPException(status_code=400, detail=f"{key} 不能为空")
    if "route" in payload and not str(payload["route"]).startswith("/"):
        raise HTTPException(status_code=400, detail="route 必须以 / 开头")
    if "format" in payload and str(payload["format"]).lower() not in ("html", "png", "both"):
        raise HTTPException(status_code=400, detail="format 只能是 html / png / both")
    if "viewport" in payload and not _VIEWPORT_RE.match(str(payload["viewport"])):
        raise HTTPException(status_code=400, detail="viewport 格式应为 宽x高，如 1600x1000")
    if "params" in payload and not isinstance(payload["params"], (dict, type(None))):
        raise HTTPException(status_code=400, detail="params 必须是对象")


@router.get("/screenshot-configs")
def list_configs():
    rows = db.query("SELECT * FROM screenshot_config ORDER BY "
                    "CASE config_id WHEN 'radar_overview' THEN 1 WHEN 'themes_admin' THEN 2 "
                    "WHEN 'theme_detail' THEN 3 WHEN 'product_detail' THEN 4 "
                    "WHEN 'history_trend' THEN 5 ELSE 99 END, config_id")
    return ok({"configs": [_row_to_dict(r) for r in rows]})


@router.post("/screenshot-configs")
def create_config(payload: dict = Body(default={})):
    _validate(payload, create=True)
    cid = str(payload.get("config_id") or "").strip()
    if db.query_one("SELECT 1 AS x FROM screenshot_config WHERE config_id=?", (cid,)):
        raise HTTPException(status_code=400, detail=f"配置已存在: {cid}")
    if not str(payload.get("name") or "").strip() or not str(payload.get("route") or "").strip():
        raise HTTPException(status_code=400, detail="name 和 route 必填")
    db.execute(
        "INSERT INTO screenshot_config(config_id, name, route, params_json, viewport, full_page, selector, "
        "format, file_template, output_dir, enabled, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (cid, payload["name"], payload["route"],
         json.dumps(payload.get("params") or {}, ensure_ascii=False),
         payload.get("viewport") or "1600x1000", int(bool(payload.get("full_page", True))),
         payload.get("selector") or "", str(payload.get("format") or "html").lower(),
         payload.get("file_template") or "{config_id}_{datetime}",
         payload.get("output_dir") or "runtime/exports", int(bool(payload.get("enabled", True))),
         now_iso()))
    db.dump_screenshot_configs_to_json()
    return ok(_row_to_dict(db.query_one("SELECT * FROM screenshot_config WHERE config_id=?", (cid,))))


@router.put("/screenshot-configs/{config_id}")
def update_config(config_id: str, payload: dict = Body(default={})):
    row = db.query_one("SELECT * FROM screenshot_config WHERE config_id=?", (config_id,))
    if not row:
        raise HTTPException(status_code=404, detail=f"配置不存在: {config_id}")
    _validate(payload, create=False)
    fields, params = [], []
    for key in ("name", "route", "viewport", "selector", "file_template", "output_dir"):
        if key in payload:
            fields.append(f"{key}=?")
            params.append(payload[key])
    if "params" in payload:
        fields.append("params_json=?")
        params.append(json.dumps(payload.get("params") or {}, ensure_ascii=False))
    if "full_page" in payload:
        fields.append("full_page=?")
        params.append(int(bool(payload["full_page"])))
    if "enabled" in payload:
        fields.append("enabled=?")
        params.append(int(bool(payload["enabled"])))
    if "format" in payload:
        fields.append("format=?")
        params.append(str(payload["format"]).lower())
    fields.append("updated_at=?")
    params.append(now_iso())
    params.append(config_id)
    db.execute(f"UPDATE screenshot_config SET {', '.join(fields)} WHERE config_id=?", tuple(params))
    db.dump_screenshot_configs_to_json()
    return ok(_row_to_dict(db.query_one("SELECT * FROM screenshot_config WHERE config_id=?", (config_id,))))


@router.delete("/screenshot-configs/{config_id}")
def delete_config(config_id: str):
    row = db.query_one("SELECT * FROM screenshot_config WHERE config_id=?", (config_id,))
    if not row:
        raise HTTPException(status_code=404, detail=f"配置不存在: {config_id}")
    db.execute("DELETE FROM screenshot_config WHERE config_id=?", (config_id,))
    db.dump_screenshot_configs_to_json()
    return ok({"deleted": config_id})


@router.post("/system/script/generate")
def generate_script():
    result = script_gen.generate_script()
    return ok(result)


@router.get("/system/script")
def get_script():
    result = script_gen.read_scripts()
    return ok(result)


@router.post("/system/capture")
def run_capture(payload: dict = Body(default={})):
    configs = payload.get("configs") or ["all"]
    if isinstance(configs, str):
        configs = [configs]
    out_dir = payload.get("out_dir") or None
    base_url = payload.get("base_url") or f"http://127.0.0.1:{config.PORT}"
    try:
        result = capture.run_capture(configs, out_dir, base_url)
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    return ok(result)
