# -*- coding: utf-8 -*-
"""指标计算引擎（纯函数）。输入：按日期升序的日K列表 [{date, open, high, low, close, volume, open_interest}]。"""
from __future__ import annotations

import math
from statistics import mean, pstdev

from . import config


def _clamp(v: float, lo: float = -1.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def _tanh(v: float) -> float:
    return math.tanh(v)


def pct_change(closes: list[float], n: int):
    if n <= 0 or len(closes) <= n:
        return None
    base = closes[-1 - n]
    if base in (None, 0):
        return None
    return (closes[-1] / base - 1.0) * 100.0


def sma_last(values: list[float], n: int):
    if len(values) < n:
        return None
    return sum(values[-n:]) / n


def sma_series(values: list[float], n: int) -> list:
    out: list = [None] * len(values)
    if n <= 0:
        return out
    s = 0.0
    for i, v in enumerate(values):
        s += v
        if i >= n:
            s -= values[i - n]
        if i >= n - 1:
            out[i] = round(s / n, 4)
    return out


def ema_series(values: list[float], n: int) -> list[float]:
    if not values:
        return []
    k = 2.0 / (n + 1.0)
    out = [values[0]]
    for v in values[1:]:
        out.append(out[-1] + k * (v - out[-1]))
    return out


def macd_series(closes: list[float], fast: int = 12, slow: int = 26, signal: int = 9):
    ema_f = ema_series(closes, fast)
    ema_s = ema_series(closes, slow)
    dif = [a - b for a, b in zip(ema_f, ema_s)]
    dea = ema_series(dif, signal)
    hist = [2.0 * (a - b) for a, b in zip(dif, dea)]
    return dif, dea, hist


def rsi_series(closes: list[float], n: int = 14) -> list:
    out: list = [None] * len(closes)
    if len(closes) <= n:
        return out
    gains = []
    losses = []
    for i in range(1, len(closes)):
        d = closes[i] - closes[i - 1]
        gains.append(max(d, 0.0))
        losses.append(max(-d, 0.0))
    avg_g = sum(gains[:n]) / n
    avg_l = sum(losses[:n]) / n
    out[n] = round(100.0 if avg_l == 0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l), 2)
    for i in range(n, len(gains)):
        avg_g = (avg_g * (n - 1) + gains[i]) / n
        avg_l = (avg_l * (n - 1) + losses[i]) / n
        out[i + 1] = round(100.0 if avg_l == 0 else 100.0 - 100.0 / (1.0 + avg_g / avg_l), 2)
    return out


def _zscore_of_returns(closes: list[float], n: int):
    r_now = pct_change(closes, n)
    if r_now is None:
        return None
    samples = []
    start = max(n, len(closes) - 251)
    for i in range(start, len(closes)):
        base = closes[i - n]
        if base:
            samples.append((closes[i] / base - 1.0) * 100.0)
    if len(samples) < 20:
        return None
    sd = pstdev(samples)
    if sd <= 1e-12:
        return None
    return round((r_now - mean(samples)) / sd, 2)


def _volatility(closes: list[float], window: int = 20):
    if len(closes) < 6:
        return None
    rets = []
    for i in range(max(1, len(closes) - window), len(closes)):
        prev = closes[i - 1]
        if prev:
            rets.append(math.log(closes[i] / prev))
    if len(rets) < 5:
        return None
    return round(pstdev(rets) * math.sqrt(252) * 100.0, 2)


def _volume_change(bars: list[dict]):
    vols = [b.get("volume") for b in bars]
    if not vols or vols[-1] is None or vols[-1] <= 0:
        return None
    hist = [v for v in vols[:-1][-60:] if v is not None and v > 0]
    if len(hist) < 5:
        return None
    base = sum(hist) / len(hist)
    if base <= 0:
        return None
    return round((vols[-1] / base - 1.0) * 100.0, 2)


def _oi_change(bars: list[dict], n: int = 20):
    if len(bars) <= n:
        return None
    a = bars[-1].get("open_interest")
    b = bars[-1 - n].get("open_interest")
    if not a or not b:
        return None
    return round((a / b - 1.0) * 100.0, 2)


def _trend(closes: list[float]):
    """返回 (trend_score, momentum_score, trend_label)。"""
    if len(closes) < 20:
        return None, None, None
    roc20 = pct_change(closes, 20)
    roc60 = pct_change(closes, 60)
    rsi_arr = rsi_series(closes, 14)
    rsi = rsi_arr[-1] if rsi_arr else None
    rsi_score = 0.0 if rsi is None else _clamp((rsi - 50.0) / 50.0)

    short_mom = _clamp(_tanh((roc20 or 0.0) / 8.0) * 0.6 + rsi_score * 0.4)

    ma5 = sma_last(closes, 5)
    ma20 = sma_last(closes, 20)
    ma60 = sma_last(closes, 60)
    mid_parts = []
    if ma5 is not None and ma20 is not None:
        mid_parts.append(0.5 if ma5 > ma20 else -0.5)
    if ma20 is not None:
        mid_parts.append(0.5 if closes[-1] > ma20 else -0.5)
    mid_mom = _clamp(sum(mid_parts)) if mid_parts else 0.0

    if roc60 is not None and ma20 is not None and ma60 is not None:
        long_mom = _clamp(_tanh(roc60 / 15.0) * 0.6 + (0.4 if ma20 > ma60 else -0.4))
    elif roc60 is not None:
        long_mom = _clamp(_tanh(roc60 / 15.0) * 0.6)
    else:
        long_mom = 0.0

    if len(closes) >= 60:
        score = _clamp(0.3 * short_mom + 0.4 * mid_mom + 0.3 * long_mom)
    else:
        score = _clamp(short_mom * 0.5 + mid_mom * 0.5)
    return round(score, 4), round(short_mom, 4), trend_label_of(score)


def trend_label_of(score):
    if score is None:
        return None
    if score >= 0.5:
        return "强势上涨"
    if score >= 0.15:
        return "温和上涨"
    if score <= -0.5:
        return "强势下跌"
    if score <= -0.15:
        return "温和下跌"
    return "震荡"


def compute_indicators(bars: list[dict]) -> dict:
    """单产品全量指标：每个周期一条记录所需字段 + 详情页用到的技术指标。"""
    result = {
        "returns": {}, "z_scores": {}, "volatility": None,
        "volume_change": None, "open_interest_change": None,
        "trend_score": None, "momentum_score": None, "trend_label": None,
        "bars_count": len(bars),
        "last_date": bars[-1]["date"] if bars else None,
        "last_close": bars[-1]["close"] if bars else None,
        "rsi14": None, "macd": None, "ma5": None, "ma20": None, "ma60": None,
    }
    closes = [float(b["close"]) for b in bars if b.get("close") is not None]
    if not closes:
        return result
    for key in config.PERIOD_KEYS:
        n = config.PERIOD_LOOKBACK[key]
        result["returns"][key] = None if pct_change(closes, n) is None else round(pct_change(closes, n), 2)
        result["z_scores"][key] = _zscore_of_returns(closes, n)
    result["volatility"] = _volatility(closes, 20)
    result["volume_change"] = _volume_change(bars)
    result["open_interest_change"] = _oi_change(bars, 20)
    score, mom, label = _trend(closes)
    result["trend_score"] = score
    result["momentum_score"] = mom
    result["trend_label"] = label
    result["ma5"] = sma_last(closes, 5)
    result["ma20"] = sma_last(closes, 20)
    result["ma60"] = sma_last(closes, 60)
    rsi_arr = rsi_series(closes, 14)
    result["rsi14"] = rsi_arr[-1] if rsi_arr else None
    if len(closes) >= 26:
        dif, dea, hist = macd_series(closes)
        result["macd"] = {"dif": round(dif[-1], 4), "dea": round(dea[-1], 4), "hist": round(hist[-1], 4)}
    return result


def compute_series(bars: list[dict]) -> dict:
    """为 K 线图返回对齐的指标序列（均与 bars 等长）。"""
    closes = [float(b["close"]) for b in bars]
    n = len(bars)
    if n == 0:
        return {"ma5": [], "ma20": [], "ma60": [], "dif": [], "dea": [], "hist": [], "rsi14": []}
    dif, dea, hist = macd_series(closes) if n >= 26 else ([0.0] * n, [0.0] * n, [0.0] * n)
    return {
        "ma5": sma_series(closes, 5), "ma20": sma_series(closes, 20),
        "ma60": sma_series(closes, 60),
        "dif": [round(x, 4) for x in dif], "dea": [round(x, 4) for x in dea],
        "hist": [round(x, 4) for x in hist],
        "rsi14": rsi_series(closes, 14),
    }


def theme_status(trend_score, momentum_score, z_score, ret_1m, ret_3m, coverage, rules: dict):
    """主题状态判定（PRD 6.3）：数据不足 > 异常波动 > 趋势反转 > 五档趋势。"""
    if coverage is None or coverage < float(rules.get("insufficient_coverage", 0.6)) or trend_score is None:
        return "数据不足", "有效产品权重覆盖率 %.0f%% 低于阈值 %.0f%%，或趋势样本不足" % (
            (coverage or 0) * 100, float(rules.get("insufficient_coverage", 0.6)) * 100)
    if z_score is not None and abs(z_score) >= float(rules.get("abnormal_abs_z", 2.5)):
        return "异常波动", "加权 Z-score = %.2f，偏离历史波动水平（阈值 ±%.1f）" % (
            z_score, float(rules.get("abnormal_abs_z", 2.5)))
    rv = float(rules.get("reversal_min_abs_value", 1.0))
    if (ret_1m is not None and ret_3m is not None and ret_1m * ret_3m < 0
            and abs(ret_1m) >= rv and abs(ret_3m) >= rv):
        return "趋势反转", "1M 涨跌幅 %.2f%% 与 3M 涨跌幅 %.2f%% 方向相反且幅度超过 %.1f%%" % (
            ret_1m, ret_3m, rv)
    strong = float(rules.get("strong_threshold", 0.5))
    mild = float(rules.get("mild_threshold", 0.15))
    mom_th = float(rules.get("strong_momentum_threshold", 0.1))
    mom = momentum_score if momentum_score is not None else 0.0
    if trend_score >= strong and mom > mom_th:
        return "强势上涨", "趋势评分 %.2f ≥ %.2f 且短期动能 %.2f > %.2f" % (trend_score, strong, mom, mom_th)
    if trend_score >= mild:
        return "温和上涨", "趋势评分 %.2f ≥ %.2f" % (trend_score, mild)
    if trend_score <= -strong and mom < -mom_th:
        return "强势下跌", "趋势评分 %.2f ≤ -%.2f 且短期动能 %.2f < -%.2f" % (trend_score, strong, mom, mom_th)
    if trend_score <= -mild:
        return "温和下跌", "趋势评分 %.2f ≤ -%.2f" % (trend_score, mild)
    return "震荡", "趋势评分 %.2f 位于震荡区间 (±%.2f)" % (trend_score, mild)
