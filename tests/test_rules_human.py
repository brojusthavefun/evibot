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


if __name__ == "__main__":
    unittest.main()
