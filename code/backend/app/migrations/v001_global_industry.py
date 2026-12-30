# -*- coding: utf-8 -*-
"""Phase 1 全球产业数据体系增量迁移（只新增表/字段，不删除旧表、不修改旧计算逻辑）。
用法：cd code/backend && py -3 -m app.migrations.v001_global_industry [--no-backup]
幂等：重复执行安全；执行前默认备份 gmr.db 到 runtime/backups/。
"""
from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import sys
import time
from pathlib import Path

from .. import config, db

ENSURE_TABLES = """
CREATE TABLE IF NOT EXISTS market_regions (
  region_code TEXT PRIMARY KEY, name TEXT NOT NULL, kind TEXT NOT NULL DEFAULT 'country',
  default_currency TEXT DEFAULT '', timezone TEXT DEFAULT '', calendar_id TEXT DEFAULT '',
  display_order INTEGER DEFAULT 0, enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS theme_region_weights (
  id INTEGER PRIMARY KEY AUTOINCREMENT, theme_id TEXT NOT NULL, region_code TEXT NOT NULL,
  weight REAL NOT NULL, weight_basis TEXT NOT NULL DEFAULT 'objective_pending',
  evidence_source TEXT DEFAULT '', version TEXT NOT NULL, effective_date TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft', note TEXT DEFAULT '', created_by TEXT DEFAULT '',
  approved_by TEXT DEFAULT '', created_at TEXT DEFAULT '',
  UNIQUE(theme_id, region_code, version)
);
CREATE TABLE IF NOT EXISTS theme_region_product_weights (
  id INTEGER PRIMARY KEY AUTOINCREMENT, theme_id TEXT NOT NULL, region_code TEXT NOT NULL,
  product_id TEXT NOT NULL, weight REAL NOT NULL, weight_basis TEXT NOT NULL DEFAULT 'manual_reviewed',
  version TEXT NOT NULL, effective_date TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'draft',
  note TEXT DEFAULT '', UNIQUE(theme_id, region_code, product_id, version)
);
CREATE TABLE IF NOT EXISTS weight_versions (
  version TEXT PRIMARY KEY, theme_id TEXT NOT NULL, kind TEXT NOT NULL, effective_date TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'draft', note TEXT DEFAULT '', created_at TEXT DEFAULT '', published_at TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS industry_chain_nodes (
  node_id TEXT PRIMARY KEY, theme_id TEXT NOT NULL, parent_node_id TEXT,
  name TEXT NOT NULL, stage TEXT NOT NULL DEFAULT 'midstream', display_order INTEGER DEFAULT 0,
  enabled INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE IF NOT EXISTS product_chain_nodes (
  product_id TEXT NOT NULL, chain_node_id TEXT NOT NULL, link_type TEXT DEFAULT 'primary',
  is_primary INTEGER DEFAULT 1, allocation_weight REAL, PRIMARY KEY(product_id, chain_node_id)
);
CREATE TABLE IF NOT EXISTS fx_rates (
  date TEXT NOT NULL, base_currency TEXT NOT NULL, quote_currency TEXT NOT NULL DEFAULT 'USD',
  rate REAL NOT NULL, source_id TEXT DEFAULT '', data_status TEXT DEFAULT 'delayed',
  PRIMARY KEY(date, base_currency)
);
CREATE TABLE IF NOT EXISTS calculation_runs (
  run_id TEXT PRIMARY KEY, trigger TEXT DEFAULT '', started_at TEXT, finished_at TEXT,
  status TEXT DEFAULT 'running', rule_version TEXT DEFAULT '', weight_version TEXT DEFAULT '',
  periods_json TEXT DEFAULT '[]', currency_bases_json TEXT DEFAULT '[]', config_snapshot_json TEXT DEFAULT '{}',
  duration_ms INTEGER DEFAULT 0, error TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS theme_region_results (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, theme_id TEXT NOT NULL,
  region_code TEXT NOT NULL, period TEXT NOT NULL, currency_basis TEXT NOT NULL DEFAULT 'local',
  as_of TEXT, return_pct REAL, breadth_up INTEGER, breadth_down INTEGER, breadth_total INTEGER,
  valid_products INTEGER DEFAULT 0, coverage_ratio REAL, quality_status TEXT DEFAULT 'DELAYED',
  value_status TEXT DEFAULT 'pending', UNIQUE(run_id, theme_id, region_code, period, currency_basis)
);
CREATE TABLE IF NOT EXISTS theme_global_results (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, theme_id TEXT NOT NULL,
  period TEXT NOT NULL, currency_basis TEXT NOT NULL DEFAULT 'local', as_of TEXT,
  global_return REAL, breadth_up INTEGER, breadth_down INTEGER, breadth_total INTEGER,
  valid_regions INTEGER DEFAULT 0, planned_regions INTEGER DEFAULT 0, coverage_ratio REAL,
  valid_products INTEGER DEFAULT 0, publication_status TEXT DEFAULT 'blocked',
  quality_grade TEXT DEFAULT '', rule_version TEXT DEFAULT '', weight_version TEXT DEFAULT '',
  quality_status TEXT DEFAULT 'PARTIAL', warnings_json TEXT DEFAULT '[]',
  UNIQUE(run_id, theme_id, period, currency_basis)
);
CREATE TABLE IF NOT EXISTS calculation_contributions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT NOT NULL, theme_id TEXT NOT NULL,
  region_code TEXT, period TEXT, currency_basis TEXT DEFAULT 'local',
  planned_weight REAL, effective_weight REAL, region_return REAL, contribution REAL,
  included INTEGER DEFAULT 1, excluded_products_json TEXT DEFAULT '[]', exclude_reason TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS macro_industry_observations (
  id INTEGER PRIMARY KEY AUTOINCREMENT, theme_id TEXT, chain_node_id TEXT, region_code TEXT,
  metric_type TEXT, indicator_name TEXT, value REAL, unit TEXT, reference_period TEXT,
  report_date TEXT, published_at TEXT, ingested_at TEXT, source_id TEXT, revision_status TEXT DEFAULT ''
);
CREATE TABLE IF NOT EXISTS config_audit_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT, entity_type TEXT, entity_id TEXT, action TEXT,
  version TEXT, before_json TEXT, after_json TEXT, operator TEXT, reason TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS theme_migration_status (
  theme_id TEXT PRIMARY KEY, state TEXT NOT NULL DEFAULT 'NOT_AUDITED', pilot INTEGER DEFAULT 0,
  updated_at TEXT, note TEXT DEFAULT ''
);
"""

PRODUCT_COLUMNS = {
    "region_code": "TEXT DEFAULT ''", "listing_region_code": "TEXT DEFAULT ''",
    "enabled_global": "INTEGER NOT NULL DEFAULT 0", "adjustment_method": "TEXT DEFAULT 'none'",
    "quality_status": "TEXT DEFAULT 'DELAYED'", "history_start": "TEXT DEFAULT ''",
    "last_update": "TEXT DEFAULT ''", "exposure_group": "TEXT DEFAULT ''",
    "audit_status": "TEXT NOT NULL DEFAULT 'NOT_AUDITED'",
}

COMMODITY_EXCHANGES = {"COMEX", "NYMEX", "CBOT", "CME", "ICE"}
GLOBAL_TICKERS = {"GLD", "PPLT", "ROBO", "BOTZ", "DRIV", "AIQ", "DTCR", "ICLN", "HYDR", "UFO", "ARKX"}
REGION_BY_EXCHANGE = {
    "HKEX": "HK", "TSE": "JP", "LSE": "EU", "XETRA": "EU", "EURONEXT": "EU",
    "KRX": "KR", "TWSE": "TW", "NSE": "IN", "BSE": "IN", "TSX": "CA", "ASX": "AU",
    "OTC": "GLOBAL", "CRYPTO": "GLOBAL",
}


def _listing_region(ex: str | None) -> str:
    ex = (ex or "").strip()
    if ex in config.CN_EXCHANGES:
        return "CN"
    if ex in config.US_EXCHANGES:
        return "US"
    return REGION_BY_EXCHANGE.get(ex, "OTHER")


def _exposure_region(theme_id: str, ex: str, ticker: str, asset_type: str) -> str:
    ex = (ex or "").strip()
    t = (ticker or "").upper()
    if theme_id == "T01" or asset_type == "crypto" or theme_id == "T31":
        return "GLOBAL"
    if ex in COMMODITY_EXCHANGES:
        return "GLOBAL"
    if t in GLOBAL_TICKERS:
        return "GLOBAL"
    return _listing_region(ex)


def _has_col(conn, table: str, col: str) -> bool:
    return any(r[1] == col for r in conn.execute(f"PRAGMA table_info({table})").fetchall())


def backup_db(backup_dir: Path) -> Path | None:
    src = config.DB_PATH
    if not src.exists():
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    dst = backup_dir / f"gmr_before_v001_{time.strftime('%Y%m%d_%H%M%S')}.db"
    try:
        conn = sqlite3.connect(str(src))
        conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        conn.commit()
        conn.close()
    except Exception:  # noqa: BLE001
        pass
    shutil.copy2(src, dst)
    return dst


def migrate(do_backup: bool = True) -> dict:
    config.RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    backup_path = str(backup_db(config.RUNTIME_DIR / "backups")) if do_backup else None
    db.ensure_dirs()
    with db.connect() as conn:
        conn.executescript(ENSURE_TABLES)
        for col, ddl in PRODUCT_COLUMNS.items():
            if not _has_col(conn, "product", col):
                conn.execute(f"ALTER TABLE product ADD COLUMN {col} {ddl}")
        # 1) 区域种子
        regions = json.loads((config.SEED_DIR / "market_regions.json").read_text(encoding="utf-8"))
        for r in regions:
            conn.execute(
                "INSERT OR IGNORE INTO market_regions(region_code, name, kind, default_currency, timezone, calendar_id, display_order, enabled) "
                "VALUES(?,?,?,?,?,?,?,?)",
                (r["region_code"], r["name"], r["kind"], r.get("default_currency", ""), r.get("timezone", ""),
                 r.get("calendar_id", ""), r.get("display_order", 0), int(r.get("enabled", 1))))
        # 2) 产品区域初判（Phase 0 审计口径；不启用全球计算）
        obs = {r[0]: r for r in conn.execute(
            "SELECT product_id, COUNT(*), MIN(timestamp), MAX(timestamp) FROM market_data WHERE period='1d' GROUP BY product_id").fetchall()}
        latest = conn.execute("SELECT MAX(timestamp) FROM market_data WHERE period='1d'").fetchone()[0] or ""
        products = conn.execute("SELECT product_id, theme_id, exchange, ticker, asset_type FROM product").fetchall()
        now = time.strftime("%Y-%m-%d %H:%M:%S")
        for pid, theme_id, ex, ticker, asset_type in products:
            lreg = _listing_region(ex)
            ereg = _exposure_region(theme_id or "", ex or "", ticker or "", asset_type or "")
            o = obs.get(pid) or (pid, 0, "", "")
            bars, first_d, last_d = int(o[1] or 0), (o[2] or ""), (o[3] or "")
            from datetime import date as _date
            qstatus = "DELAYED" if bars > 0 else "INVALID"
            if bars > 0 and latest and last_d:
                try:
                    if (_date.fromisoformat(latest) - _date.fromisoformat(last_d)).days > 14:
                        qstatus = "STALE"
                except Exception:  # noqa: BLE001
                    pass
            if bars > 0 and bars < 20:
                qstatus = "PARTIAL"
            conn.execute(
                "UPDATE product SET region_code=?, listing_region_code=?, enabled_global=0, "
                "adjustment_method=COALESCE(NULLIF(adjustment_method,''),'none'), quality_status=?, "
                "history_start=CASE WHEN history_start IS NULL OR history_start='' THEN ? ELSE history_start END, "
                "last_update=CASE WHEN last_update IS NULL OR last_update='' THEN ? ELSE last_update END, "
                "exposure_group=CASE WHEN exposure_group IS NULL OR exposure_group='' THEN ? ELSE exposure_group END, "
                "audit_status=CASE WHEN audit_status IS NULL OR audit_status='' OR audit_status='NOT_AUDITED' THEN 'AUDITED' ELSE audit_status END "
                "WHERE product_id=?",
                (ereg, lreg, qstatus, first_d, last_d, f"{theme_id}:{ereg}", pid))
        # 3) 主题迁移状态初值（Phase 0 审计完成；尚未映射/计算/发布）
        themes = conn.execute("SELECT theme_id FROM theme WHERE theme_level=1").fetchall()
        for (tid,) in themes:
            conn.execute(
                "INSERT OR IGNORE INTO theme_migration_status(theme_id, state, pilot, updated_at, note) VALUES(?,?,?,?,?)",
                (tid, "AUDITED", 1 if tid == "T13" else 0, now,
                 "Phase 0 审计完成；等待外部客观区域权重数据源后再进入 T13 试点计算（全球综合值暂不发布）" if tid == "T13"
                 else "Phase 0 审计完成；待 T13 试点验收后逐主题推广"))
            if tid == "T13":
                conn.execute("UPDATE theme_migration_status SET pilot=1, updated_at=? WHERE theme_id='T13'", (now,))
    counts = {
        "market_regions": db.query_one("SELECT COUNT(*) AS n FROM market_regions")["n"],
        "theme_migration_status": db.query_one("SELECT COUNT(*) AS n FROM theme_migration_status")["n"],
        "products_with_region": db.query_one("SELECT COUNT(*) AS n FROM product WHERE region_code IS NOT NULL AND region_code!=''")["n"],
        "products_enabled_global": db.query_one("SELECT COUNT(*) AS n FROM product WHERE enabled_global=1")["n"],
    }
    return {"backup": backup_path, "counts": counts}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-backup", action="store_true")
    args = ap.parse_args()
    res = migrate(do_backup=not args.no_backup)
    print(json.dumps(res, ensure_ascii=False, indent=2))
