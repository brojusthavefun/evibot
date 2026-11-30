"""语义求助判定：覆盖白名单漏掉的口语说法，并验证离线回退。"""

import pytest

from src.robotclaw import help_intent as hi
from src.robotclaw.voice_inquiry_executor import help_answer

HELP = "您好，请问需要帮助吗？"


@pytest.mark.parametrize("transcript", [
    "不需要",
    "不需要帮助",
    "不需要，不需要。",
    "不用了，谢谢",
    "不用帮我，我自己来",
    "没事，都正常",
    "一切正常，没有问题",
    "嗯……不用了",
])
def test_declined_variants(transcript):
    assert help_answer(HELP, transcript) == "declined_help"


@pytest.mark.parametrize("transcript", [
    "需要",
    "需要帮助",
    "帮我看看吧",
    "过来一下",
    "有人吗，我需要帮忙",
    "是的，需要",
])
def test_needs_help_variants(transcript):
    assert help_answer(HELP, transcript) == "needs_help"


@pytest.mark.parametrize("transcript", [
    "不确定",
    "好像不用吧",
    "再说吧",
    "不需要，但是好像有点问题",
    "需要还是不需要呢？",
    "",
    "啊这",
])
def test_unknown_variants(transcript):
    assert help_answer(HELP, transcript) == "unknown"


def test_conflicting_clauses_are_unknown():
    state, confidence, reason = hi.classify_lexical("不需要帮助，但是需要你过来看看")
    assert state == "unknown"
    assert confidence < 0.5
    assert reason == "conflicting_clauses"


def test_confidence_reflects_clause_count():
    single = hi.classify_lexical("不需要")
    repeated = hi.classify_lexical("不需要，不需要")
    assert single[0] == repeated[0] == "declined_help"
    assert single[1] >= repeated[1] > 0.5


def test_llm_path_is_used_when_available(monkeypatch):
    monkeypatch.setattr(hi, "classify_llm", lambda t, q, timeout=4.0: ("declined_help", 0.97, "llm:test"))
    assert hi.classify("行吧你忙你的", HELP, use_llm=True)[0] == "declined_help"


def test_llm_failure_falls_back_to_lexical(monkeypatch):
    monkeypatch.setattr(hi, "classify_llm", lambda t, q, timeout=4.0: None)
    state, confidence, reason = hi.classify("不需要，不需要", HELP, use_llm=True)
    assert state == "declined_help" and reason.startswith("lexical")


def test_no_network_when_llm_disabled(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("LLM 不应被调用")
    monkeypatch.setattr(hi, "classify_llm", boom)
    assert hi.classify("需要帮助", HELP, use_llm=False)[0] == "needs_help"


def test_question_text_no_longer_gates_judgement():
    # 换一种问法也应能识别（原实现要求 question 完全等于固定问句）
    assert help_answer("您好，需要帮忙吗？", "不需要") == "declined_help"
