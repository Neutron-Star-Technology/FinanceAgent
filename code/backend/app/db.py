# -*- coding: utf-8 -*-
"""SQLite 数据层：schema、初始化、种子导入、设置读写。"""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager

from . import config

SCHEMA = """
CREATE TABLE IF NOT EXISTS theme (
  theme_id        TEXT PRIMARY KEY,
  theme_name      TEXT NOT NULL,
  parent_theme_id TEXT REFERENCES theme(theme_id),
  theme_level     INTEGER NOT NULL,
  description     TEXT DEFAULT '',
  display_order   INTEGER NOT NULL DEFAULT 0,
  enabled         INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS product (
  product_id    TEXT PRIMARY KEY,
  product_name  TEXT NOT NULL,
  ticker        TEXT,
  exchange      TEXT,
  market_type   TEXT,
  asset_type    TEXT,
  currency      TEXT,
  quote_unit    TEXT,
  theme_id      TEXT REFERENCES theme(theme_id),
  sub_theme_id  TEXT REFERENCES theme(theme_id),
  product_role  TEXT DEFAULT 'core',
  benchmark_flag INTEGER DEFAULT 0,
  product_tier  TEXT NOT NULL DEFAULT 'core_default',
  active        INTEGER NOT NULL DEFAULT 1,
  notes         TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS product_theme_link (
  product_id   TEXT NOT NULL REFERENCES product(product_id),
  sub_theme_id TEXT NOT NULL REFERENCES theme(theme_id),
  link_type    TEXT DEFAULT 'shared',
  PRIMARY KEY (product_id, sub_theme_id)
);

CREATE TABLE IF NOT EXISTS product_source (
  product_id    TEXT NOT NULL REFERENCES product(product_id),
  source_id     TEXT NOT NULL,
  source_symbol TEXT NOT NULL,
  priority      INTEGER DEFAULT 1,
  PRIMARY KEY (product_id, source_id)
);

CREATE TABLE IF NOT EXISTS market_data (
  product_id    TEXT NOT NULL,
  timestamp     TEXT NOT NULL,
  period        TEXT NOT NULL DEFAULT '1d',
  open          REAL, high REAL, low REAL, close REAL,
  volume        REAL,
  open_interest REAL,
  source_id     TEXT NOT NULL,
  data_status   TEXT NOT NULL DEFAULT 'delayed',
  PRIMARY KEY (product_id, period, timestamp)
);
CREATE INDEX IF NOT EXISTS idx_market_data_pid ON market_data(product_id, timestamp);

CREATE TABLE IF NOT EXISTS indicator (
  product_id       TEXT NOT NULL,
  calculation_time TEXT NOT NULL,
  period           TEXT NOT NULL,
  return_rate      REAL,
  volatility       REAL,
  z_score          REAL,
  volume_change    REAL,
  trend_score      REAL,
  momentum_score   REAL,
  trend_label      TEXT,
  open_interest_change REAL,
  PRIMARY KEY (product_id, period, calculation_time)
);

CREATE TABLE IF NOT EXISTS theme_indicator (
  theme_id         TEXT NOT NULL,
  calculation_time TEXT NOT NULL,
  period           TEXT NOT NULL,
  metric           TEXT NOT NULL,
  value            REAL,
  trend_score      REAL,
  status           TEXT,
  status_reason    TEXT,
  coverage         REAL,
  PRIMARY KEY (theme_id, period, metric, calculation_time)
);

CREATE TABLE IF NOT EXISTS relation (
  relation_id      TEXT PRIMARY KEY,
  source_theme_id  TEXT NOT NULL,
  target_theme_id  TEXT NOT NULL,
  relation_type    TEXT NOT NULL,
  relation_strength REAL,
  correlation_window TEXT,
  label            TEXT DEFAULT '',
  updated_at       TEXT
);

CREATE TABLE IF NOT EXISTS product_weight (
  theme_id      TEXT NOT NULL,
  product_id    TEXT NOT NULL,
  weight        REAL NOT NULL,
  weight_method TEXT NOT NULL DEFAULT 'draft-importance-v1',
  effective_date TEXT NOT NULL,
  PRIMARY KEY (theme_id, product_id, effective_date)
);

CREATE TABLE IF NOT EXISTS data_source (
  source_id TEXT PRIMARY KEY,
  name TEXT, kind TEXT, priority INTEGER,
  enabled INTEGER DEFAULT 1, note TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS sync_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  source_id TEXT,
  started_at TEXT,
  finished_at TEXT,
  status TEXT,
  rows_ok INTEGER DEFAULT 0,
  rows_failed INTEGER DEFAULT 0,
  message TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS app_setting (
  key TEXT PRIMARY KEY,
  value TEXT
);

CREATE TABLE IF NOT EXISTS screenshot_config (
  config_id     TEXT PRIMARY KEY,
  name          TEXT NOT NULL,
  route         TEXT NOT NULL,
  params_json   TEXT DEFAULT '{}',
  viewport      TEXT DEFAULT '1600x1000',
  full_page     INTEGER DEFAULT 1,
  selector      TEXT DEFAULT '',
  format        TEXT DEFAULT 'html',
  file_template TEXT DEFAULT '{config_id}_{datetime}',
  output_dir    TEXT DEFAULT 'runtime/exports',
  enabled       INTEGER DEFAULT 1,
  updated_at    TEXT DEFAULT ''
);

-- ===== V2 统一数据模型：全球资产雷达 / 宏观与风险 / 关联网络 =====
CREATE TABLE IF NOT EXISTS asset_class (
  asset_class_id TEXT PRIMARY KEY,
  name           TEXT NOT NULL,
  parent_id      TEXT,
  level          INTEGER NOT NULL DEFAULT 1,
  display_order  INTEGER NOT NULL DEFAULT 0,
  description    TEXT DEFAULT '',
  enabled        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS asset_instrument (
  instrument_id        TEXT PRIMARY KEY,
  symbol               TEXT,
  name                 TEXT NOT NULL,
  asset_class_id       TEXT NOT NULL,
  sub_class_id         TEXT,
  indicator_type       TEXT NOT NULL DEFAULT 'price',
  currency             TEXT DEFAULT '',
  unit                 TEXT DEFAULT '',
  region               TEXT DEFAULT '',
  market               TEXT DEFAULT '',
  frequency            TEXT DEFAULT 'daily',
  economic_polarity    TEXT DEFAULT 'positive',
  direction_rule       TEXT DEFAULT 'price_up_positive',
  interpretation_rule  TEXT DEFAULT '',
  source_id            TEXT,
  source_symbol        TEXT,
  active               INTEGER NOT NULL DEFAULT 1,
  display_order        INTEGER NOT NULL DEFAULT 0,
  notes                TEXT DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_inst_class ON asset_instrument(asset_class_id, sub_class_id);

CREATE TABLE IF NOT EXISTS instrument_observation (
  instrument_id   TEXT NOT NULL,
  date            TEXT NOT NULL,
  open            REAL, high REAL, low REAL, close REAL,
  volume          REAL, open_interest REAL,
  source_id       TEXT,
  data_status     TEXT DEFAULT 'delayed',
  PRIMARY KEY (instrument_id, date)
);
CREATE INDEX IF NOT EXISTS idx_inst_obs ON instrument_observation(instrument_id, date);

CREATE TABLE IF NOT EXISTS macro_domain (
  macro_domain_id TEXT PRIMARY KEY,
  name            TEXT NOT NULL,
  display_order   INTEGER NOT NULL DEFAULT 0,
  description     TEXT DEFAULT '',
  enabled         INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS macro_indicator (
  indicator_id         TEXT PRIMARY KEY,
  name                 TEXT NOT NULL,
  macro_domain_id      TEXT NOT NULL,
  region               TEXT DEFAULT '',
  frequency            TEXT DEFAULT 'monthly',
  unit                 TEXT DEFAULT '',
  indicator_type       TEXT DEFAULT 'macro_yoy',
  economic_polarity    TEXT DEFAULT 'context_dependent',
  interpretation_rule  TEXT DEFAULT '',
  source_id            TEXT,
  source_symbol        TEXT,
  display_order        INTEGER NOT NULL DEFAULT 0,
  active               INTEGER NOT NULL DEFAULT 1,
  notes                TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS macro_observation (
  indicator_id     TEXT NOT NULL,
  report_date      TEXT NOT NULL,
  reference_period TEXT DEFAULT '',
  published_at     TEXT DEFAULT '',
  value            REAL,
  prev_value       REAL,
  revision_status  TEXT DEFAULT '数据源未提供修订标记',
  source_id        TEXT,
  data_status      TEXT DEFAULT 'delayed',
  PRIMARY KEY (indicator_id, report_date)
);
CREATE INDEX IF NOT EXISTS idx_macro_obs ON macro_observation(indicator_id, report_date);

CREATE TABLE IF NOT EXISTS entity_relation (
  relation_id     TEXT PRIMARY KEY,
  source_type     TEXT NOT NULL,
  source_id       TEXT NOT NULL,
  target_type     TEXT NOT NULL,
  target_id       TEXT NOT NULL,
  relation_type   TEXT NOT NULL,
  relation_group  TEXT NOT NULL DEFAULT 'structural',
  strength        REAL DEFAULT 0,
  evidence_window TEXT DEFAULT '',
  sample_size     INTEGER,
  direction       TEXT DEFAULT '->',
  label           TEXT DEFAULT '',
  note            TEXT DEFAULT '',
  updated_at      TEXT DEFAULT '',
  source          TEXT DEFAULT 'manual'
);
CREATE INDEX IF NOT EXISTS idx_ent_rel_src ON entity_relation(source_type, source_id);
CREATE INDEX IF NOT EXISTS idx_ent_rel_tgt ON entity_relation(target_type, target_id);

-- ===== 上证指数每日复盘（独立业务域；不混用产业主题/资产样本口径） =====
CREATE TABLE IF NOT EXISTS trade_calendar (
  trade_date TEXT NOT NULL,
  market     TEXT NOT NULL DEFAULT 'CN',
  is_open    INTEGER NOT NULL DEFAULT 1,
  source_id  TEXT DEFAULT '',
  note       TEXT DEFAULT '',
  PRIMARY KEY (trade_date, market)
);

CREATE TABLE IF NOT EXISTS index_daily (
  index_code   TEXT NOT NULL,
  trade_date   TEXT NOT NULL,
  name         TEXT DEFAULT '',
  open         REAL, high REAL, low REAL, close REAL,
  volume       REAL,
  amount       REAL,
  source_id    TEXT DEFAULT '',
  data_status  TEXT DEFAULT 'delayed',
  collected_at TEXT DEFAULT '',
  PRIMARY KEY (index_code, trade_date)
);
CREATE INDEX IF NOT EXISTS idx_index_daily_date ON index_daily(trade_date);
CREATE INDEX IF NOT EXISTS idx_index_daily_code ON index_daily(index_code, trade_date);

CREATE TABLE IF NOT EXISTS review_snapshots (
  snapshot_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  trade_date       TEXT NOT NULL,
  snapshot_version INTEGER NOT NULL DEFAULT 1,
  payload_hash     TEXT NOT NULL,
  payload_json     TEXT NOT NULL,
  rule_version     TEXT DEFAULT 'review_snapshot_v1',
  created_at       TEXT NOT NULL,
  source_summary   TEXT DEFAULT '',
  UNIQUE (trade_date, snapshot_version)
);

CREATE TABLE IF NOT EXISTS review_jobs (
  id          INTEGER PRIMARY KEY AUTOINCREMENT,
  job_type    TEXT NOT NULL,
  trade_date  TEXT,
  started_at  TEXT,
  finished_at TEXT,
  status      TEXT,
  message     TEXT DEFAULT ''
);

-- ===== V2.1 全球资金流向：基金实体 / 份额 / 净值 / 规模代理 / 申赎估算 =====
CREATE TABLE IF NOT EXISTS fund_entity (
  entity_id     TEXT PRIMARY KEY,
  code          TEXT NOT NULL,
  name          TEXT NOT NULL,
  exchange      TEXT NOT NULL,
  region        TEXT NOT NULL DEFAULT '中国',
  asset_type    TEXT NOT NULL,
  theme_id      TEXT,
  currency      TEXT DEFAULT 'CNY',
  shares_unit   TEXT DEFAULT '万份',
  active        INTEGER NOT NULL DEFAULT 1,
  display_order INTEGER NOT NULL DEFAULT 0,
  notes         TEXT DEFAULT ''
);

CREATE TABLE IF NOT EXISTS fund_share_obs (
  entity_id    TEXT NOT NULL,
  trade_date   TEXT NOT NULL,
  shares_wan   REAL,
  source_id    TEXT,
  data_status  TEXT DEFAULT 'delayed',
  collected_at TEXT DEFAULT '',
  PRIMARY KEY (entity_id, trade_date)
);
CREATE INDEX IF NOT EXISTS idx_fund_share_date ON fund_share_obs(trade_date);

CREATE TABLE IF NOT EXISTS fund_nav_obs (
  entity_id TEXT NOT NULL,
  trade_date TEXT NOT NULL,
  nav       REAL,
  nav_kind  TEXT DEFAULT 'close_proxy',
  source_id TEXT,
  PRIMARY KEY (entity_id, trade_date)
);

CREATE TABLE IF NOT EXISTS fund_aum_obs (
  entity_id  TEXT NOT NULL,
  period_end TEXT NOT NULL,
  aum_yi     REAL,
  source_id  TEXT,
  note       TEXT DEFAULT '',
  PRIMARY KEY (entity_id, period_end)
);

CREATE TABLE IF NOT EXISTS fund_flow_obs (
  entity_id         TEXT NOT NULL,
  trade_date        TEXT NOT NULL,
  shares_change_wan REAL,
  nav_used          REAL,
  net_flow_yi       REAL,
  grade             TEXT DEFAULT 'B',
  method            TEXT DEFAULT '',
  source_id         TEXT,
  computed_at       TEXT DEFAULT '',
  PRIMARY KEY (entity_id, trade_date)
);
CREATE INDEX IF NOT EXISTS idx_fund_flow_date ON fund_flow_obs(trade_date);
"""


def ensure_dirs() -> None:
    for d in (config.RUNTIME_DIR, config.EXPORT_DIR, config.SCRIPTS_DIR,
              config.RUN_DIR, config.LOG_DIR, config.CONFIG_OUT_DIR):
        d.mkdir(parents=True, exist_ok=True)
    conf = config.CONF_PATH
    if not conf.exists():
        try:
            conf.write_text(
                "# Global Market Radar runtime config (ASCII only; read by backend and gmr-*.cmd)\n"
                "# Frontend/API port shared by web page, desktop shell, snapshot capture.\n"
                "# Priority: env/--port  >  this file  >  8000\n"
                "GMR_PORT=8000\n", encoding="utf-8")
        except OSError:
            pass


@contextmanager
def connect():
    ensure_dirs()
    conn = sqlite3.connect(str(config.DB_PATH), timeout=30)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def query(sql: str, params=()) -> list[dict]:
    with connect() as conn:
        rows = conn.execute(sql, params).fetchall()
        return [dict(r) for r in rows]


def query_one(sql: str, params=()):
    rows = query(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params=()) -> int:
    with connect() as conn:
        cur = conn.execute(sql, params)
        return cur.lastrowid


def execute_many(sql: str, seq) -> None:
    with connect() as conn:
        conn.executemany(sql, seq)


# ---------------- settings ----------------

def get_setting(key: str, default: str | None = None) -> str | None:
    row = query_one("SELECT value FROM app_setting WHERE key=?", (key,))
    if row is None:
        return config.DEFAULT_SETTINGS.get(key, default)
    return row["value"]


def set_setting(key: str, value: str) -> None:
    execute(
        "INSERT INTO app_setting(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, str(value)))


def all_settings() -> dict:
    out = dict(config.DEFAULT_SETTINGS)
    for row in query("SELECT key, value FROM app_setting"):
        if row["key"] in config.SETTING_KEYS:
            out[row["key"]] = row["value"]
    return out


def simulated_mode() -> bool:
    return str(get_setting("simulated_mode", "false")).lower() == "true"


# ---------------- init & seed ----------------

def _backup_source_for_eastmoney(secid: str):
    """东财 secid 形如 101.GC00Y / 1.515790 / 0.159995：A股/ETF 时给出新浪备源。"""
    mkt, _, code = (secid or "").partition(".")
    if mkt == "1":
        return "sina_cn", "sh" + code
    if mkt == "0":
        return "sina_cn", "sz" + code
    return None


def seed_if_empty(force: bool = False) -> bool:
    """表为空（或 force）时导入种子配置。返回是否执行了导入。"""
    with connect() as conn:
        conn.executescript(SCHEMA)
    has_data = query_one("SELECT COUNT(*) AS n FROM theme")
    if has_data and has_data["n"] > 0 and not force:
        _seed_v2()
        _ensure_defaults()
        _seed_fund()
        return False

    themes = json.loads((config.SEED_DIR / "themes.json").read_text(encoding="utf-8"))
    products = json.loads((config.SEED_DIR / "products.json").read_text(encoding="utf-8"))
    weights = json.loads((config.SEED_DIR / "weights.json").read_text(encoding="utf-8"))
    relations = json.loads((config.SEED_DIR / "relations.json").read_text(encoding="utf-8"))
    shot = json.loads((config.SEED_DIR / "screenshot_configs.json").read_text(encoding="utf-8"))

    with connect() as conn:
        if force:
            for t in ("product_theme_link", "product_source", "product_weight", "relation",
                      "screenshot_config", "theme", "product"):
                conn.execute(f"DELETE FROM {t}")
        conn.executemany(
            "INSERT OR REPLACE INTO theme(theme_id, theme_name, parent_theme_id, theme_level, "
            "description, display_order, enabled) VALUES(?,?,?,?,?,?,?)",
            [(t["theme_id"], t["theme_name"], t.get("parent_theme_id"), t["theme_level"],
              t.get("description", ""), t.get("display_order", 0), int(t.get("enabled", True)))
             for t in themes])

        for p in products:
            conn.execute(
                "INSERT OR REPLACE INTO product(product_id, product_name, ticker, exchange, market_type, "
                "asset_type, currency, quote_unit, theme_id, sub_theme_id, product_role, benchmark_flag, "
                "product_tier, active, notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (p["product_id"], p["product_name"], p.get("ticker"), p.get("exchange"),
                 p.get("market_type"), p.get("asset_type"), p.get("currency"), p.get("quote_unit"),
                 p.get("theme_id"), p.get("sub_theme_id"), p.get("product_role", "core"),
                 int(bool(p.get("benchmark_flag"))), p.get("product_tier", "core_default"),
                 int(p.get("active", True)), p.get("notes", "")))
            src = p.get("data_source") or {}
            src_id, symbol = src.get("source_id"), src.get("source_symbol")
            if src_id and symbol:
                if src_id == "eastmoney":
                    backup = _backup_source_for_eastmoney(symbol)
                    if backup:
                        conn.execute(
                            "INSERT OR REPLACE INTO product_source(product_id, source_id, source_symbol, priority) "
                            "VALUES(?,?,?,?)", (p["product_id"], backup[0], backup[1], 1))
                        conn.execute(
                            "INSERT OR REPLACE INTO product_source(product_id, source_id, source_symbol, priority) "
                            "VALUES(?,?,?,?)", (p["product_id"], src_id, symbol, 2))
                    else:
                        conn.execute(
                            "INSERT OR REPLACE INTO product_source(product_id, source_id, source_symbol, priority) "
                            "VALUES(?,?,?,?)", (p["product_id"], src_id, symbol, 1))
                else:
                    conn.execute(
                        "INSERT OR REPLACE INTO product_source(product_id, source_id, source_symbol, priority) "
                        "VALUES(?,?,?,?)", (p["product_id"], src_id, symbol, 1))
            for extra_sub in p.get("extra_sub_theme_ids") or []:
                conn.execute(
                    "INSERT OR IGNORE INTO product_theme_link(product_id, sub_theme_id, link_type) "
                    "VALUES(?,?,?)", (p["product_id"], extra_sub, "shared"))

        for w in weights:
            conn.execute(
                "INSERT OR REPLACE INTO product_weight(theme_id, product_id, weight, weight_method, effective_date) "
                "VALUES(?,?,?,?,?)",
                (w["theme_id"], w["product_id"], float(w["weight"]),
                 w.get("weight_method", "draft-importance-v1"), w.get("effective_date", "2026-12-18")))

        for r in relations:
            conn.execute(
                "INSERT OR REPLACE INTO relation(relation_id, source_theme_id, target_theme_id, relation_type, "
                "relation_strength, correlation_window, label, updated_at) VALUES(?,?,?,?,?,?,?,?)",
                (r["relation_id"], r["source_theme_id"], r["target_theme_id"], r["relation_type"],
                 r.get("relation_strength"), r.get("correlation_window"), r.get("label", ""),
                 r.get("updated_at", "")))

        for c in shot.get("configs", []):
            conn.execute(
                "INSERT OR REPLACE INTO screenshot_config(config_id, name, route, params_json, viewport, "
                "full_page, selector, format, file_template, output_dir, enabled, updated_at) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (c["config_id"], c["name"], c["route"], json.dumps(c.get("params", {}), ensure_ascii=False),
                 c.get("viewport", "1600x1000"), int(c.get("full_page", True)), c.get("selector", ""),
                 c.get("format", "html"), c.get("file_template", "{config_id}_{datetime}"),
                 c.get("output_dir", "runtime/exports"), int(c.get("enabled", True)), "2026-12-18"))
    _seed_v2()
    _ensure_defaults()
    _seed_fund()
    return True


def _seed_fund() -> None:
    """幂等导入 V2.1 基金观察池（ETF份额/申赎估算），不触碰已累积的份额与行情数据。"""
    path = config.SEED_DIR / "fund_entities.json"
    if not path.exists():
        return
    data = json.loads(path.read_text(encoding="utf-8"))
    with connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO fund_entity(entity_id, code, name, exchange, region, asset_type, "
            "theme_id, currency, shares_unit, active, display_order, notes) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            [(e["entity_id"], e["code"], e["name"], e["exchange"], e.get("region", "中国"),
              e["asset_type"], e.get("theme_id"), e.get("currency", "CNY"),
              e.get("shares_unit", "万份"), int(e.get("active", 1)),
              int(e.get("display_order", 0)), e.get("notes", ""))
             for e in data.get("entities", [])])


def _seed_v2() -> None:
    """幂等导入 V2 种子（资产分类/标的、宏观领域/指标、结构性关联）；force 时不删除已累积行情。"""
    classes = json.loads((config.SEED_DIR / "asset_classes.json").read_text(encoding="utf-8"))
    instruments = json.loads((config.SEED_DIR / "asset_instruments.json").read_text(encoding="utf-8"))
    domains = json.loads((config.SEED_DIR / "macro_domains.json").read_text(encoding="utf-8"))
    indicators = json.loads((config.SEED_DIR / "macro_indicators.json").read_text(encoding="utf-8"))
    rels = json.loads((config.SEED_DIR / "relationships_v2.json").read_text(encoding="utf-8"))
    with connect() as conn:
        conn.executemany(
            "INSERT OR REPLACE INTO asset_class(asset_class_id, name, parent_id, level, display_order, "
            "description, enabled) VALUES(?,?,?,?,?,?,?)",
            [(c["asset_class_id"], c["name"], c.get("parent_id"), int(c["level"]),
              c.get("display_order", 0), c.get("description", ""), int(c.get("enabled", 1)))
             for c in classes])
        conn.executemany(
            "INSERT OR REPLACE INTO asset_instrument(instrument_id, symbol, name, asset_class_id, sub_class_id, "
            "indicator_type, currency, unit, region, market, frequency, economic_polarity, direction_rule, "
            "interpretation_rule, source_id, source_symbol, active, display_order, notes) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(i["instrument_id"], i.get("symbol"), i["name"], i["asset_class_id"], i.get("sub_class_id"),
              i.get("indicator_type", "price"), i.get("currency", ""), i.get("unit", ""), i.get("region", ""),
              i.get("market", ""), i.get("frequency", "daily"), i.get("economic_polarity", "positive"),
              i.get("direction_rule", "price_up_positive"), i.get("interpretation_rule", ""),
              i.get("source_id"), i.get("source_symbol"), int(i.get("active", 1)),
              i.get("display_order", 0), i.get("notes", "")) for i in instruments])
        conn.executemany(
            "INSERT OR REPLACE INTO macro_domain(macro_domain_id, name, display_order, description, enabled) "
            "VALUES(?,?,?,?,?)",
            [(d["macro_domain_id"], d["name"], d.get("display_order", 0), d.get("description", ""),
              int(d.get("enabled", 1))) for d in domains])
        conn.executemany(
            "INSERT OR REPLACE INTO macro_indicator(indicator_id, name, macro_domain_id, region, frequency, unit, "
            "indicator_type, economic_polarity, interpretation_rule, source_id, source_symbol, display_order, "
            "active, notes) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(m["indicator_id"], m["name"], m["macro_domain_id"], m.get("region", ""),
              m.get("frequency", "monthly"), m.get("unit", ""), m.get("indicator_type", "macro_yoy"),
              m.get("economic_polarity", "context_dependent"), m.get("interpretation_rule", ""),
              m.get("source_id"), m.get("source_symbol"), m.get("display_order", 0),
              int(m.get("active", 1)), m.get("notes", "")) for m in indicators])
        conn.executemany(
            "INSERT OR IGNORE INTO entity_relation(relation_id, source_type, source_id, target_type, target_id, "
            "relation_type, relation_group, strength, evidence_window, sample_size, direction, label, note, "
            "updated_at, source) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [(r["relation_id"], r["source_type"], r["source_id"], r["target_type"], r["target_id"],
              r["relation_type"], r.get("relation_group", "structural"), r.get("strength", 0),
              r.get("evidence_window", ""), r.get("sample_size"), r.get("direction", "->"),
              r.get("label", ""), r.get("note", ""), r.get("updated_at", ""), r.get("source", "manual"))
             for r in rels])


def _ensure_defaults() -> None:
    with connect() as conn:
        for s in config.DATA_SOURCES:
            conn.execute(
                "INSERT OR IGNORE INTO data_source(source_id, name, kind, priority, enabled, note) "
                "VALUES(?,?,?,?,?,?)",
                (s["source_id"], s["name"], s["kind"], s["priority"], 1, s["note"]))
        for k, v in config.DEFAULT_SETTINGS.items():
            conn.execute("INSERT OR IGNORE INTO app_setting(key, value) VALUES(?, ?)", (k, v))


def dump_screenshot_configs_to_json() -> None:
    """把 DB 中的快照配置同步一份到 runtime/config/screenshot_configs.json。"""
    rows = query("SELECT * FROM screenshot_config ORDER BY config_id")
    configs = []
    for r in rows:
        configs.append({
            "config_id": r["config_id"], "name": r["name"], "route": r["route"],
            "params": json.loads(r["params_json"] or "{}"), "viewport": r["viewport"],
            "full_page": bool(r["full_page"]), "selector": r["selector"] or "",
            "format": r["format"], "file_template": r["file_template"],
            "output_dir": r["output_dir"], "enabled": bool(r["enabled"]),
            "updated_at": r["updated_at"],
        })
    ensure_dirs()
    (config.CONFIG_OUT_DIR / "screenshot_configs.json").write_text(
        json.dumps({"version": 1, "updated_at": rows[0]["updated_at"] if rows else "",
                    "configs": configs}, ensure_ascii=False, indent=2), encoding="utf-8")
