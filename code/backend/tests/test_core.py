# -*- coding: utf-8 -*-
"""后端核心逻辑单元测试（stdlib unittest，可被 pytest 直接收集）。"""
from __future__ import annotations

import math
import sys
import unittest
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import indicators  # noqa: E402
from app.providers import sina  # noqa: E402
from app.providers.sim import sim_bars  # noqa: E402
from app.snapshot.capture import resolve_route  # noqa: E402


def make_bars(n=420, start=100.0, daily=0.002, wobble=0.004):
    bars = []
    d = date(2026, 12, 18) - timedelta(days=int(n * 1.5))
    price = start
    for i in range(n):
        while d.weekday() >= 5:
            d += timedelta(days=1)
        price = price * (1 + daily + wobble * math.sin(i / 5.0))
        bars.append({"date": d.isoformat(), "open": price * 0.995, "high": price * 1.01,
                     "low": price * 0.99, "close": price,
                     "volume": 100000 + i * 100, "open_interest": 500000 + i * 50})
        d += timedelta(days=1)
    return bars


class TestIndicators(unittest.TestCase):
    def test_compute_indicators_uptrend(self):
        ind = indicators.compute_indicators(make_bars())
        self.assertGreater(ind["returns"]["1W"], 0)
        self.assertGreater(ind["returns"]["1Y"], 0)
        self.assertIsNotNone(ind["volatility"])
        self.assertIsNotNone(ind["z_scores"]["1W"])
        self.assertIsNotNone(ind["volume_change"])
        self.assertIsNotNone(ind["open_interest_change"])
        self.assertIn(ind["trend_label"], ("强势上涨", "温和上涨"))
        self.assertIsNotNone(ind["ma20"])
        self.assertIsNotNone(ind["macd"])

    def test_insufficient_data(self):
        ind = indicators.compute_indicators(make_bars(n=5))
        self.assertIsNone(ind["trend_label"])
        self.assertIsNone(ind["returns"]["1Y"])

    def test_series_alignment(self):
        bars = make_bars(n=80)
        s = indicators.compute_series(bars)
        for key in ("ma5", "ma20", "ma60", "dif", "dea", "hist", "rsi14"):
            self.assertEqual(len(s[key]), len(bars), key)


class TestThemeStatus(unittest.TestCase):
    rules = {"insufficient_coverage": 0.6, "abnormal_abs_z": 2.5, "reversal_min_abs_value": 1.0,
             "strong_threshold": 0.5, "mild_threshold": 0.15, "strong_momentum_threshold": 0.1}

    def test_priority_and_labels(self):
        self.assertEqual(indicators.theme_status(0.7, 0.3, 0, 1, 1, 0.3, self.rules)[0], "数据不足")
        self.assertEqual(indicators.theme_status(0.7, 0.3, 3.0, 1, 1, 1.0, self.rules)[0], "异常波动")
        self.assertEqual(indicators.theme_status(0.7, 0.3, 0, 2.0, -2.0, 1.0, self.rules)[0], "趋势反转")
        self.assertEqual(indicators.theme_status(0.7, 0.3, 0, 1, 1, 1.0, self.rules)[0], "强势上涨")
        self.assertEqual(indicators.theme_status(0.25, 0.0, 0, 1, 1, 1.0, self.rules)[0], "温和上涨")
        self.assertEqual(indicators.theme_status(0.0, 0.0, 0, 1, 1, 1.0, self.rules)[0], "震荡")
        self.assertEqual(indicators.theme_status(-0.25, 0.0, 0, -1, -1, 1.0, self.rules)[0], "温和下跌")
        self.assertEqual(indicators.theme_status(-0.7, -0.3, 0, -1, -1, 1.0, self.rules)[0], "强势下跌")


class TestHelpers(unittest.TestCase):
    def test_sina_jsonp(self):
        arr = sina._jsonp('var x=([{"d":"2026-01-01","c":"1.0"}]);')
        self.assertEqual(len(arr), 1)
        from app.providers.base import ProviderError
        with self.assertRaises(ProviderError):
            sina._jsonp('var x=(null);')

    def test_resolve_route(self):
        cfg = {"route": "/?period={period}&metric={metric}&level={level}&sign_mode={sign_mode}",
               "params_json": '{"period":"1W","metric":"return_rate","level":"theme","sign_mode":"center_out"}'}
        self.assertEqual(resolve_route(cfg), "/?period=1W&metric=return_rate&level=theme&sign_mode=center_out")
        cfg2 = {"route": "/themes/{theme_id}", "params_json": '{"theme_id":"T03"}'}
        self.assertEqual(resolve_route(cfg2), "/themes/T03")

    def test_sim_deterministic(self):
        a = sim_bars("gc_comex", "commodity", 60, end=date(2026, 12, 18)).bars
        b = sim_bars("gc_comex", "commodity", 60, end=date(2026, 12, 18)).bars
        self.assertEqual(a, b)
        self.assertEqual(len(a), 60)
        self.assertEqual(sim_bars("gc_comex", "commodity", 60, end=date(2026, 12, 18)).data_status, "simulated")


if __name__ == "__main__":
    unittest.main()
