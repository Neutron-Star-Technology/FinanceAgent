# -*- coding: utf-8 -*-
"""增量迁移运行器：记录 schema_migrations，幂等执行并自动备份。"""
from __future__ import annotations

import time

from .. import db


def run_migrations() -> dict:
    with db.connect() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version TEXT PRIMARY KEY, applied_at TEXT NOT NULL, note TEXT DEFAULT '')")
    applied = {r["version"] for r in db.query("SELECT version FROM schema_migrations")}
    done = []
    if "v001_global_industry" not in applied:
        from . import v001_global_industry
        res = v001_global_industry.migrate(do_backup=True)
        db.execute(
            "INSERT OR REPLACE INTO schema_migrations(version, applied_at, note) VALUES(?,?,?)",
            ("v001_global_industry", time.strftime("%Y-%m-%d %H:%M:%S"),
             f"global industry phase1; backup={res.get('backup')}"))
        done.append("v001_global_industry")
    return {"applied": sorted(applied | set(done)), "ran": done}


def schema_versions() -> list[dict]:
    try:
        return db.query("SELECT version, applied_at, note FROM schema_migrations ORDER BY version")
    except Exception:  # noqa: BLE001
        return []
