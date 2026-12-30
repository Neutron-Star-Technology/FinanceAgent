# -*- coding: utf-8 -*-
"""DeepSeek Harness 桥接结果解析与归一化单元测试（纯函数）。"""
import unittest

from app.services import conclusion_service as cs


RULE = {
    "headline": "规则标题",
    "risks": ["风险A"],
    "cannot_judge": ["当前不能判断全球产业趋势。"],
}


class TestHarnessNormalize(unittest.TestCase):
    def test_parse_json_plain_and_fenced(self):
        raw = '{"headline":"H","paragraphs":["a"],"watchouts":["w"],"confidence":"high","limitations":["l"]}'
        self.assertEqual(cs._parse_ai_json(raw)["headline"], "H")
        fenced = "```json\n" + raw + "\n```"
        self.assertEqual(cs._parse_ai_json(fenced)["confidence"], "high")
        self.assertIsNone(cs._parse_ai_json("not json"))
        self.assertIsNone(cs._parse_ai_json(""))

    def test_normalize_json_payload(self):
        parsed = {"headline": "AI标题", "paragraphs": ["p1", "p2"], "watchouts": ["w1"], "confidence": "HIGH", "limitations": ["l1"]}
        ai = cs._normalize_ai(parsed, "ignored", RULE, {"provider": "deepseek-harness"})
        self.assertEqual(ai["headline"], "AI标题")
        self.assertEqual(ai["paragraphs"], ["p1", "p2"])
        self.assertEqual(ai["confidence"], "high")
        self.assertEqual(ai["parse_status"], "json")
        self.assertEqual(ai["provider"], "deepseek-harness")

    def test_normalize_text_fallback_and_defaults(self):
        ai = cs._normalize_ai(None, "第一行结论\n后续说明文字", RULE, {"provider": "deepseek-harness"})
        self.assertEqual(ai["headline"], "第一行结论")
        self.assertEqual(ai["paragraphs"], ["后续说明文字"])
        self.assertEqual(ai["watchouts"], ["风险A"])
        self.assertEqual(ai["limitations"], ["当前不能判断全球产业趋势。"])
        self.assertEqual(ai["parse_status"], "text")
        self.assertEqual(ai["confidence"], "medium")

    def test_normalize_bad_confidence_and_empty(self):
        ai = cs._normalize_ai({"headline": "", "confidence": "weird"}, "", RULE, {})
        self.assertEqual(ai["headline"], "规则标题")
        self.assertEqual(ai["confidence"], "medium")


if __name__ == "__main__":
    unittest.main()

class TestHarnessDiagnose(unittest.TestCase):
    def test_inject_error_maps_to_plugin_restart(self):
        from app.services import harness_diagnostic_service as hd
        faults = hd.diagnose_bridge_error("BRIDGE_ERROR", 'cannot get property "agentPresets" without inject')
        self.assertEqual(faults[0]["id"], "plugin_inject")
        self.assertTrue(any("重启" in x or "退出" in x for x in faults[0]["solutions"]))

    def test_account_and_busy_errors(self):
        from app.services import harness_diagnostic_service as hd
        self.assertEqual(hd.diagnose_bridge_error("ACCOUNT_SIGN_IN_REQUIRED", "Sign in to DeepSeek")[0]["id"], "dsh_account")
        self.assertEqual(hd.diagnose_bridge_error("SESSION_BUSY", "")[0]["id"], "session_busy")
        self.assertEqual(hd.diagnose_bridge_error("TURN_TIMEOUT", "timeout")[0]["id"], "turn_timeout")
        self.assertEqual(hd.diagnose_bridge_error("UNAUTHORIZED", "401")[0]["id"], "bridge_auth")
        self.assertTrue(len(hd.diagnose_bridge_error("SOME_OTHER", "boom")[0]["solutions"]) >= 1)
