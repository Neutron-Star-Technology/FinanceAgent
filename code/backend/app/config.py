# -*- coding: utf-8 -*-
"""全局配置与路径常量（所有运行期文件都落在 code/ 下）。"""
from __future__ import annotations

import os
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parents[1]
CODE_ROOT = BACKEND_DIR.parent
SEED_DIR = BACKEND_DIR / "seed"
RUNTIME_DIR = CODE_ROOT / "runtime"
DB_PATH = RUNTIME_DIR / "gmr.db"
EXPORT_DIR = RUNTIME_DIR / "exports"
SCRIPTS_DIR = RUNTIME_DIR / "scripts"
RUN_DIR = RUNTIME_DIR / "run"
LOG_DIR = RUNTIME_DIR / "logs"
CONFIG_OUT_DIR = RUNTIME_DIR / "config"
FRONTEND_DIST = CODE_ROOT / "frontend" / "dist"
STATIC_VENDOR_DIR = BACKEND_DIR / "app" / "static" / "vendor"
SCRIPT_DESKTOP_PATH = SCRIPTS_DIR / "gmr-desktop.cmd"
SCRIPT_WEB_PATH = SCRIPTS_DIR / "gmr-web.cmd"
CONF_PATH = CONFIG_OUT_DIR / "app.conf"


def read_conf_value(key: str, default: str = "") -> str:
    """读取 runtime/config/app.conf（KEY=VALUE，纯文本，支持 # 注释）。"""
    try:
        for line in CONF_PATH.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip().upper() == key.upper():
                return v.strip()
    except OSError:
        pass
    return default


# 端口优先级：环境变量 GMR_PORT（脚本 --port 传入） > runtime/config/app.conf > 8000
HOST = os.environ.get("GMR_HOST") or read_conf_value("GMR_HOST", "127.0.0.1")
PORT = int(os.environ.get("GMR_PORT") or read_conf_value("GMR_PORT", "8000") or "8000")
AUTO_SYNC = os.environ.get("GMR_AUTO_SYNC", "true").lower() == "true"
SYNC_LIMIT = int(os.environ.get("GMR_SYNC_LIMIT", "420"))
EM_INTERVAL = float(os.environ.get("GMR_EM_INTERVAL", "1.2"))
EM_CIRCUIT_SECONDS = int(os.environ.get("GMR_EM_CIRCUIT_SECONDS", "600"))
API_TOKEN = os.environ.get("GMR_API_TOKEN", "").strip()

# 观察周期 -> 交易日回看数
PERIODS = [("1D", 1), ("1W", 5), ("1M", 21), ("3M", 63), ("6M", 126), ("1Y", 250)]
PERIOD_LOOKBACK = dict(PERIODS)
PERIOD_KEYS = [p for p, _ in PERIODS]

# 观察指标
METRICS = [
    {"key": "return_rate", "label": "涨跌幅", "unit": "%", "fixed_scale": 15.0},
    {"key": "volume_change", "label": "成交量变化", "unit": "%", "fixed_scale": 60.0},
    {"key": "volatility", "label": "波动率", "unit": "%", "fixed_scale": 60.0},
    {"key": "z_score", "label": "标准化波动", "unit": "z", "fixed_scale": 3.0},
    {"key": "trend_score", "label": "趋势动能", "unit": "", "fixed_scale": 1.0},
    {"key": "open_interest_change", "label": "持仓量变化", "unit": "%", "fixed_scale": 30.0},
]
METRIC_MAP = {m["key"]: m for m in METRICS}
METRIC_KEYS = [m["key"] for m in METRICS]

MARKETS = [
    {"key": "cn", "label": "中国市场"},
    {"key": "us", "label": "美国市场"},
]
MARKET_KEYS = {m["key"] for m in MARKETS}

CN_EXCHANGES = {"SSE", "SZSE", "SHFE", "DCE", "CZCE", "GFEX", "INE", "中债", "东财板块"}
US_EXCHANGES = {"NASDAQ", "NYSE", "AMEX", "COMEX", "NYMEX", "CBOT", "CME", "ICE", "美国财政部"}
HK_EXCHANGES = {"HKEX"}
JP_EXCHANGES = {"TSE"}
EU_EXCHANGES = {"LSE", "XETRA", "EURONEXT"}


def exchange_region(exchange: str | None) -> str | None:
    ex = (exchange or "").strip()
    if ex in CN_EXCHANGES:
        return "cn"
    if ex in US_EXCHANGES:
        return "us"
    if ex in HK_EXCHANGES:
        return "hk"
    if ex in JP_EXCHANGES:
        return "jp"
    if ex in EU_EXCHANGES:
        return "eu"
    return None  # OTC / CRYPTO / 其他 -> 仅全球


DEFAULT_SETTINGS = {
    "sign_mode": "center_out",       # center_out | bidirectional
    "color_scheme": "red_up",        # red_up(红涨绿跌) | green_up(绿涨红跌)
    "scale_mode": "auto",            # fixed | auto（默认自适应量程）
    "simulated_mode": "false",       # true | false
}
SETTING_KEYS = list(DEFAULT_SETTINGS.keys())

DATA_SOURCES = [
    {"source_id": "sina_inner", "name": "新浪(国内期货)", "kind": "public_free", "priority": 1, "note": "InnerFuturesNewService 日K（含持仓量）"},
    {"source_id": "sina_hf", "name": "新浪(外盘期货)", "kind": "public_free", "priority": 1, "note": "hf_* 快照+日K"},
    {"source_id": "sina_us", "name": "新浪(美股)", "kind": "public_free", "priority": 1, "note": "US_MinKService 日K+gb_快照"},
    {"source_id": "sina_cn", "name": "新浪(A股)", "kind": "public_free", "priority": 1, "note": "CN_MarketData 日K+快照"},
    {"source_id": "sina_fx", "name": "新浪(外汇)", "kind": "public_free", "priority": 1, "note": "NewForexService 日K"},
    {"source_id": "sina_crypto", "name": "新浪(加密快照)", "kind": "public_free", "priority": 1, "note": "仅快照，历史需每日入库累积"},
    {"source_id": "eastmoney_dc", "name": "东财数据中心", "kind": "public_free", "priority": 1, "note": "RPTA_WEB_TREASURYYIELD 国债收益率"},
    {"source_id": "eastmoney_macro", "name": "东财宏观报表", "kind": "public_free", "priority": 1, "note": "CPI/PPI/GDP/PMI/货币供应/房价（低频，无发布日期与修订标记字段）"},
    {"source_id": "eastmoney", "name": "东方财富", "kind": "public_free", "priority": 2, "note": "push2/push2his 日K（对突发请求敏感，需节流）"},
    {"source_id": "tencent", "name": "腾讯行情", "kind": "public_free", "priority": 3, "note": "备用报价源"},
    {"source_id": "sim", "name": "模拟数据", "kind": "simulated", "priority": 9, "note": "模拟模式专用，确定性生成"},
]
