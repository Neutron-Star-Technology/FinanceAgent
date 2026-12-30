# -*- coding: utf-8 -*-
"""流动性、快照与规则结论测试。依赖本地 runtime/gmr.db。"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import config, db  # noqa: E402
from app.services import conclusion_service, liquidity_service, market_service, snapshot_service  # noqa: E402


class TestInsightLayer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not config.DB_PATH.exists():
            raise unittest.SkipTest("本地数据库不存在")
        db.ensure_dirs()

    def test_markets_only_cn_us(self):
        self.assertEqual({m["key"] for m in config.MARKETS}, {"cn", "us"})

    def test_global_market_falls_back_to_cn(self):
        radar_global = market_service.get_radar("1W", "return_rate", "theme", None, "global")
        radar_cn = market_service.get_radar("1W", "return_rate", "theme", None, "cn")
        self.assertEqual(
            [(x["id"], x["value"]) for x in radar_global["items"]],
            [(x["id"], x["value"]) for x in radar_cn["items"]],
        )

    def test_liquidity_is_proxy_and_missing_not_zero(self):
        data = liquidity_service.get_liquidity_radar("1W")
        self.assertIn("不是真实资金净流入", data["disclaimer"])
        scopes = {s["scope"] for s in data["scopes"]}
        self.assertEqual(scopes, {"global", "cn", "us"})
        for scope in data["scopes"]:
            for m in scope["metrics"]:
                self.assertTrue(m["is_proxy"])
                if m["status"] == "unavailable":
                    self.assertIsNone(m["value"])
                    self.assertNotEqual(m["display"], "0")

    def test_snapshot_schema_and_no_global_industry(self):
        snap = snapshot_service.build_snapshot("1W")
        self.assertEqual(snap["schema"], "gmr.snapshot.v1")
        self.assertIn("cn", snap["industry"])
        self.assertIn("us", snap["industry"])
        self.assertNotIn("global", snap["industry"])
        self.assertTrue(snap["snapshot_hash"])
        self.assertTrue(any("不能据此判断全球产业趋势" in x for x in snap["disclaimer"]))

    def test_rule_conclusion_without_ai(self):
        out = conclusion_service.get_conclusion("1W", use_ai=False)
        self.assertEqual(out["ai_status"], "skipped")
        self.assertTrue(out["rule"]["headline"])
        self.assertTrue(any("不能判断全球产业趋势" in x for x in out["rule"]["cannot_judge"]))
        self.assertNotIn("snapshot", out["rule"])
