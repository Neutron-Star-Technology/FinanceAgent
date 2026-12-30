# -*- coding: utf-8 -*-
"""界面快照执行：按 screenshot_config 生成离线 HTML / PNG 并写入指定文件夹。"""
from __future__ import annotations

import json
import re
from datetime import datetime

from .. import config, db
from ..utils import now_iso, now_cn, stamp_str

_BAD_FS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def resolve_route(cfg: dict) -> str:
    try:
        params = json.loads(cfg.get("params_json") or "{}")
    except Exception:  # noqa: BLE001
        params = {}

    def repl(m):
        key = m.group(1)
        return str(params.get(key, ""))

    route = re.sub(r"\{(\w+)\}", repl, cfg["route"])
    route = re.sub(r"([?&])[^=&]+=(?=&|$)", lambda m: "", route)
    route = route.replace("?&", "?").rstrip("?&")
    return route if route.startswith("/") else "/" + route


def _candidate_names(template: str, cfg: dict, stamp: str, ext: str) -> list[str]:
    name = template or "{config_id}_{datetime}"
    name = name.replace("{config_id}", cfg["config_id"]).replace(
        "{name}", cfg.get("name") or cfg["config_id"]).replace("{datetime}", stamp)
    name = _BAD_FS.sub("_", name).strip() or cfg["config_id"]
    cands = [f"{name}.{ext}"]
    for i in range(2, 50):
        cands.append(f"{name}_{i}.{ext}")
    return cands


def _unique_path(out_dir, template, cfg, stamp, ext) -> "object":
    for cand in _candidate_names(template, cfg, stamp, ext):
        p = out_dir / cand
        if not p.exists():
            return p
    return out_dir / _candidate_names(template, cfg, stamp, ext)[-1]


def validate_out_dir(path_str: str) -> "object":
    from pathlib import Path
    p = Path(path_str)
    if not p.is_absolute():
        p = config.CODE_ROOT / p
    p = p.resolve()
    low = str(p).lower()
    forbidden = ["c:\\windows", "c:\\program files", "c:\\program files (x86)", "c:\\users"]
    if p == p.anchor or any(low == f or low.startswith(f + "\\") for f in forbidden):
        raise ValueError(f"输出目录不允许写入敏感路径: {p}")
    p.mkdir(parents=True, exist_ok=True)
    return p


def _resolve_out_dir(cfg: dict, out_dir_override: str | None):
    if out_dir_override:
        return validate_out_dir(out_dir_override)
    raw = cfg.get("output_dir") or "runtime/exports"
    from pathlib import Path
    p = Path(raw)
    if not p.is_absolute():
        # 种子配置里的 data/exports 等相对路径统一落到 code/ 下
        p = config.CODE_ROOT / raw
    return validate_out_dir(str(p))


def run_capture(config_ids, out_dir: str | None = None, base_url: str | None = None) -> dict:
    from . import html_report, png_headless

    if isinstance(config_ids, str):
        config_ids = [config_ids]
    config_ids = [str(c).strip() for c in (config_ids or []) if str(c).strip()]
    all_cfgs = db.query("SELECT * FROM screenshot_config ORDER BY config_id")
    enabled = [c for c in all_cfgs if c["enabled"]]
    if not config_ids or "all" in [c.lower() for c in config_ids]:
        cfgs = enabled
    else:
        wanted = set(config_ids)
        cfgs = [c for c in all_cfgs if c["config_id"] in wanted]
        missing = wanted - {c["config_id"] for c in cfgs}
        if missing:
            raise ValueError("未找到界面快照配置: " + ", ".join(sorted(missing)))
    if not cfgs:
        raise ValueError("没有可执行的界面快照配置")
    if out_dir:
        validate_out_dir(out_dir)
    base_url = (base_url or f"http://127.0.0.1:{config.PORT}").rstrip("/")
    started = now_iso()
    stamp = stamp_str()
    items = []
    ok_cnt = fail_cnt = 0
    for cfg in cfgs:
        item = {"config_id": cfg["config_id"], "name": cfg["name"], "files": [], "status": "ok"}
        try:
            out_path_dir = _resolve_out_dir(cfg, out_dir)
            fmt = (cfg.get("format") or "html").lower()
            if fmt not in ("html", "png", "both"):
                fmt = "html"
            if fmt in ("html", "both"):
                html = html_report.render_html(cfg)
                path = _unique_path(out_path_dir, cfg.get("file_template"), cfg, stamp, "html")
                path.write_text(html, encoding="utf-8")
                item["files"].append({"path": str(path), "format": "html"})
            if fmt in ("png", "both"):
                route = resolve_route(cfg)
                url = base_url + route
                path = _unique_path(out_path_dir, cfg.get("file_template"), cfg, stamp, "png")
                png_headless.capture_png(url, path, cfg.get("viewport") or "1600x1000")
                item["files"].append({"path": str(path), "format": "png"})
            ok_cnt += 1
        except Exception as e:  # noqa: BLE001
            item["status"] = "failed"
            item["error"] = str(e)[:500]
            fail_cnt += 1
        items.append(item)
    status = "ok" if fail_cnt == 0 else ("partial" if ok_cnt > 0 else "failed")
    msg = json.dumps({
        "out_dir": out_dir or "", "ok": ok_cnt, "failed": fail_cnt,
        "files": [f["path"] for it in items for f in it["files"]],
    }, ensure_ascii=False)
    try:
        db.execute(
            "INSERT INTO sync_log(source_id, started_at, finished_at, status, rows_ok, rows_failed, message) "
            "VALUES(?,?,?,?,?,?,?)",
            ("snapshot", started, now_iso(), status, ok_cnt, fail_cnt, msg[:4000]))
    except Exception:  # noqa: BLE001
        pass
    out_dir_used = str(_resolve_out_dir(cfgs[0], out_dir)) if cfgs else str(config.EXPORT_DIR)
    return {"out_dir": out_dir_used, "items": items, "ok": ok_cnt, "failed": fail_cnt}
