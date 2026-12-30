# -*- coding: utf-8 -*-
"""市场态势驾驶舱规则与语义方向单元测试（纯函数，不依赖数据库）。"""
import unittest

from app.services import dashboard_network, dashboard_service


def _dim(key, dir_, weight, available=True):
    return {"id": key, "name": key, "status": "delayed" if available else "unavailable",
            "signal": {"dir": dir_, "weight": weight, "detail": key}}


class TestRegimeRules(unittest.TestCase):
    def test_conflict_gives_divided_when_strong_both_sides(self):
        dims = {
            "equity": _dim("equity", -1.0, 1.5),
            "fx": _dim("fx", -0.5, 0.5),
            "commodities": _dim("commodities", 0.5, 0.5),
            "vol_credit": _dim("vol_credit", 1.0, 1.25),
            "rates": _dim("rates", 0.0, 0.5),
            "liquidity": _dim("liquidity", 0.0, 0.0),
        }
        out = dashboard_service._overall_state(dims, "1W")
        self.assertEqual(out["label"], "市场方向分化")
        self.assertTrue(out["conflict"])

    def test_improve_and_avoid(self):
        pos = {k: _dim(k, 1.0, 1.0) for k in ("equity", "fx", "commodities", "vol_credit")}
        self.assertEqual(dashboard_service._overall_state(pos, "1W")["label"], "风险偏好改善")
        neg = {k: _dim(k, -1.0, 1.0) for k in ("equity", "fx", "commodities", "vol_credit")}
        self.assertEqual(dashboard_service._overall_state(neg, "1W")["label"], "风险规避增强")
        mild_neg = {k: _dim(k, -0.5, 1.0) for k in ("equity", "fx", "commodities", "vol_credit")}
        self.assertEqual(dashboard_service._overall_state(mild_neg, "1W")["label"], "风险偏好降温")

    def test_insufficient_or_flat(self):
        few = {"equity": _dim("equity", 1.0, 1.5), "fx": _dim("fx", 0.0, 0.5)}
        self.assertEqual(dashboard_service._overall_state(few, "1W")["label"], "信号混合／暂无法判断")
        flat = {k: _dim(k, 0.0, 1.0) for k in ("equity", "fx", "commodities", "vol_credit")}
        self.assertEqual(dashboard_service._overall_state(flat, "1W")["label"], "窄幅震荡")

    def test_risk_proxy_semantics(self):
        # VIXY 分位高/上行 → 风险偏好负向；分位低/下行 → 正向
        self.assertLess(dashboard_service._signal_risk(85, 4.0, None), -0.5)
        self.assertGreater(dashboard_service._signal_risk(15, -4.0, None), 0.5)
        # 信用债下跌（HYG 负）贡献负向
        self.assertLess(dashboard_service._signal_risk(None, None, -0.5), 0)


class TestSemanticDirection(unittest.TestCase):
    def test_yield_up_is_bond_price_negative(self):
        sem, label, strength = dashboard_network._sem_from_raw("yield", 10.0)
        self.assertEqual(sem, -1)
        self.assertIn("承压", label)
        self.assertGreater(strength, 0.5)
        sem2, _, _ = dashboard_network._sem_from_raw("yield", -3.0)
        self.assertEqual(sem2, 1)

    def test_volatility_proxy_up_is_risk_off(self):
        sem, label, _ = dashboard_network._sem_from_raw("volatility", 5.0)
        self.assertEqual(sem, -1)
        self.assertIn("走弱", label)

    def test_edge_state_rules(self):
        a = {"semantic_dir": 1, "semantic_strength": 0.9}
        b = {"semantic_dir": -1, "semantic_strength": 0.9}
        self.assertEqual(dashboard_network._edge_state(a, b)[0], "check")
        self.assertEqual(dashboard_network._edge_state(a, {"semantic_dir": -1, "semantic_strength": 0.4})[0], "opposite")
        self.assertEqual(dashboard_network._edge_state(a, {"semantic_dir": 1, "semantic_strength": 0.4})[0], "sync")
        self.assertEqual(dashboard_network._edge_state(a, {"semantic_dir": 0, "semantic_strength": 0.0})[0], "unclear")
        self.assertEqual(dashboard_network._edge_state(a, {"semantic_dir": None, "semantic_strength": 0.0})[0], "insufficient")
        # 统计相关负相关（expected=-1）：当前两端反向 → 与历史关系一致（sync）
        self.assertEqual(dashboard_network._edge_state(a, b, expected_sign=-1)[0], "sync")


if __name__ == "__main__":
    unittest.main()
