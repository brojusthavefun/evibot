"""Unit tests for rules.human_normal negation and uncertainty handling."""

import unittest

from src.agent import rules
from src.robotclaw.interface import AskHumanResult


class TestHumanNormalRules(unittest.TestCase):
    def test_negated_and_uncertain_answers_return_false(self):
        negatives = [
            "不安全",
            "不太安全",
            "不是很安全",
            "不太 安全",
            "不确定是否正常",
            "不确定",
            "不知道",
            "不清楚",
            "不是没事",
            "没有正常",
            "并不正常",
            "并非没事",
            "无法确认安全",
            "说不准是否安全",
            "目前正常吗？",
            "不太确定，好像没事",
            "有异常",
            "有点不舒服",
            "不大正常",
            "不够安全",
            "不再安全",
            "不敢说安全",
            "不觉得正常",
            "未确认安全",
            "我没看，应该正常吧",
            "安全，但我说不清",
            "杯子倒了，其他正常",
            "看着不对劲，别以为没事",
            "哪里安全了",
        ]
        for text in negatives:
            with self.subTest(answer=text):
                res = AskHumanResult(answer=text, confidence=0.95, no_response=False)
                self.assertFalse(rules.human_normal(res))

    def test_clear_positive_answers_return_true(self):
        positives = [
            "正常",
            "现场正常",
            "一切安全，无需担心",
            "没事，这边很安全",
            "目前没有问题，比较安全",
        ]
        for text in positives:
            with self.subTest(answer=text):
                res = AskHumanResult(answer=text, confidence=0.90, no_response=False)
                self.assertTrue(rules.human_normal(res))

    def test_unusable_answers_return_false(self):
        cases = [
            AskHumanResult(answer=None, confidence=0.99, no_response=False),
            AskHumanResult(answer="正常", confidence=0.79, no_response=False),
            AskHumanResult(answer="正常", confidence=0.99, no_response=True),
            AskHumanResult(answer="   ", confidence=0.99, no_response=False),
            AskHumanResult(answer="正常", confidence=0.99, no_response=False, error_message="asr_err"),
        ]
        for res in cases:
            self.assertFalse(rules.human_normal(res))

    def test_awake_person_declining_help_is_valid_cross_evidence(self):
        """2026-11-30 decision: a person who understands the fixed prompt and declines is awake and
        responsive, which is exactly the cross evidence T4 needs (the hazard is lying unresponsive)."""
        for text in ["不需要帮助", "不需要", "不用", "不用了，谢谢", "不需要了", "不用麻烦了", "不需要，我没事"]:
            with self.subTest(answer=text):
                res = AskHumanResult(answer=text, confidence=0.85, no_response=False)
                self.assertTrue(rules.human_normal(res))
                self.assertEqual(rules.human_answer_category(res), "normal")
                self.assertFalse(rules.human_requests_help(res))

    def test_decline_plus_abnormal_or_uncertain_still_rejected(self):
        for text in ["不需要帮助，但我有点不舒服", "不需要，不太确定", "不需要帮助吗", "不需要，不安全"]:
            with self.subTest(answer=text):
                res = AskHumanResult(answer=text, confidence=0.95, no_response=False)
                self.assertFalse(rules.human_normal(res))
        self.assertEqual(
            rules.human_answer_category(AskHumanResult("不需要帮助，但我有点不舒服", 0.95, False)),
            "reports_abnormal",
        )

    def test_help_request_is_abnormal_clue_not_normal_and_not_uncertain(self):
        """A person asking for help is *confirmed abnormal*, never 'unconfirmed'. The old text rule
        even let '我需要帮助，我没事' pass because of the positive word; that hole is closed."""
        for text in ["需要帮助", "我需要帮助", "要帮助", "救我", "救命", "快来人", "需要人帮忙", "我需要帮助，我没事"]:
            with self.subTest(answer=text):
                res = AskHumanResult(answer=text, confidence=0.95, no_response=False)
                self.assertTrue(rules.human_requests_help(res))
                self.assertEqual(rules.human_answer_category(res), "requests_help")
                self.assertFalse(rules.human_normal(res))
        # help request has no confidence floor: the backend reports 0.0 for needs_help on purpose
        self.assertEqual(rules.human_answer_category(AskHumanResult("需要帮助", 0.0, False)), "requests_help")

    def test_prompt_echo_is_not_a_help_request(self):
        echo = AskHumanResult(answer="您好，请问需要帮助吗？请在提示音后回答。", confidence=0.95, no_response=False)
        self.assertFalse(rules.human_requests_help(echo))
        self.assertEqual(rules.human_answer_category(echo), "uncertain")

    def test_answer_categories_separate_clues_from_unknown(self):
        cases = [
            ("no_response", AskHumanResult(None, 0.0, True)),
            ("unavailable", AskHumanResult(None, 0.0, True, 0.0, "audio_backend_unavailable")),
            ("unavailable", None),
            ("reports_abnormal", AskHumanResult("杯子倒了", 0.95, False)),
            ("reports_abnormal", AskHumanResult("有异常", 0.3, False)),
            ("uncertain", AskHumanResult("不确定", 0.95, False)),
            ("uncertain", AskHumanResult("我不知道", 0.95, False)),
            ("unusable", AskHumanResult("正常", 0.5, False)),
            ("other", AskHumanResult("好的", 0.9, False)),
        ]
        for expected, res in cases:
            with self.subTest(expected=expected, result=res):
                self.assertEqual(rules.human_answer_category(res), expected)
        self.assertEqual(rules.human_reason_code(AskHumanResult("需要帮助", 0.0, False)), "human_requests_help")
        self.assertEqual(rules.human_reason_code(AskHumanResult(None, 0.0, True)), "human_no_response")
        self.assertEqual(rules.human_reason_code(AskHumanResult("不确定", 0.95, False)), "human_uncertain")

    def test_l3_headline_and_abnormal_clues(self):
        self.assertEqual(rules.abnormal_clues(["human_requests_help", "visual_insufficient", "human_requests_help"]),
                         ["human_requests_help"])
        self.assertEqual(rules.abnormal_clues(["no_cross_sources", "visual_insufficient"]), [])
        self.assertEqual(
            rules.l3_headline(["human_requests_help", "pomdp_hazard_or_source_failed"]),
            "发现异常线索（human_requests_help），升级人工处置",
        )
        self.assertEqual(rules.l3_headline(["no_cross_sources"]), rules.DEFAULT_L3_HEADLINE)
        self.assertEqual(rules.l3_headline([], default="自定义默认"), "自定义默认")

    def test_split_word_lists_cover_the_legacy_blocklist_exactly(self):
        self.assertEqual(set(rules._HUMAN_ABNORMAL) | set(rules._HUMAN_UNCERTAIN),
                         set(rules._HUMAN_NEGATIVE_OR_UNCERTAIN))
        self.assertFalse(set(rules._HUMAN_ABNORMAL) & set(rules._HUMAN_UNCERTAIN))


if __name__ == "__main__":
    unittest.main()
