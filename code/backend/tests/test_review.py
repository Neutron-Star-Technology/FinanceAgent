# -*- coding: utf-8 -*-
"""上证复盘 MVP 基础单测（不依赖实时行情，仅校验配置与日期逻辑）。"""
import unittest

from app.services import review_service as rv


class TestReviewConfig(unittest.TestCase):
    def test_indices_config(self):
        self.assertEqual(len(rv.REVIEW_INDICES), 9)
        headline = [x for x in rv.REVIEW_INDICES if x["role"] == "headline"]
        compare = [x for x in rv.REVIEW_INDICES if x["role"] == "compare"]
        self.assertEqual(len(headline), 1)
        self.assertEqual(headline[0]["code"], "sh000001")
        self.assertEqual(headline[0]["name"], "上证指数")
        self.assertEqual(len(compare), 8)
        self.assertEqual(len({x["code"] for x in rv.REVIEW_INDICES}), 9)

    def test_valid_date(self):
        self.assertTrue(rv._valid_date("2026-12-24"))
        self.assertFalse(rv._valid_date("2026-2-1"))
        self.assertFalse(rv._valid_date("not-a-date"))
        self.assertFalse(rv._valid_date(""))
        self.assertFalse(rv._valid_date(None))

    def test_pending_modules_do_not_fake(self):
        ids = {m["id"] for m in rv.PENDING_MODULES}
        for need in ("breadth", "style", "volume", "news", "sentiment", "technical", "outlook"):
            self.assertIn(need, ids)
        for m in rv.PENDING_MODULES:
            self.assertIn(m["status"], ("pending", "disabled"))
            self.assertTrue(m["reason"])


if __name__ == "__main__":
    unittest.main()
