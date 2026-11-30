"""语义化的求助意向判定：替代「精确短语白名单」。

两层实现，顺序执行：

1. 词法层（离线可用）：按分句切分，做否定/程度/不确定词识别，允许口语重复、
   语气词与标点差异，支持「不需要，不需要」「不用了谢谢」「行，帮我看下」等
   白名单从未覆盖的说法。
2. 语义层（可选，需联网）：`EVIBOT_HELP_INTENT_LLM=1` 时调用大模型做意图分类，
   失败自动回退词法层，不影响离线运行。

返回值固定为 `needs_help` / `declined_help` / `unknown` 之一，外加 0–1 置信度与
判定依据，便于审计，不再依赖「必须说某一句原话」。
"""

import json
import os
import re
import urllib.error
import urllib.request

NEEDS_HELP = "needs_help"
DECLINED_HELP = "declined_help"
UNKNOWN = "unknown"

# 词根而非整句：命中即认为该分句表达了对应意向，避免穷举原话。
_DECLINE_CUES = (
    "不需要", "不用", "不必", "没必要", "无需", "别叫", "别喊", "免了",
    "不用帮", "不需要帮", "我自己", "自己来",
    "没有问题", "没问题", "没有异常", "一切正常", "都正常", "挺好的", "不用谢",
)
_NEEDS_CUES = (
    "需要", "要帮", "帮我", "帮忙", "帮一下", "帮帮", "过来", "来看", "看看", "救",
    "快来", "有人吗", "不舒服", "有问题", "有异常", "不对", "出事了",
)
_UNCERTAIN_CUES = (
    "不确定", "不清楚", "不知道", "说不好", "可能", "也许", "好像", "似乎",
    "大概", "估计", "看情况", "再说", "等一下", "等等", "随便", "都行",
)
# 语气词/填充词，去掉后再判断，避免「嗯…不需要」被判成 needs
_FILLERS = ("嗯", "呃", "额", "啊", "哦", "哎", "诶", "那个", "这个", "就是", "然后")

_QUOTE_CHARS = "\u201c\u201d\"'\u300c\u300d\u300e\u300f"
_SPLIT_RE = re.compile(r"[，。！？、,.!?；;\r\n\t]+")
_FULLWIDTH = {ord("，"): ",", ord("。"): ".", ord("！"): "!", ord("？"): "?",
              ord("；"): ";", ord("、"): ","}
_CONDITIONAL_RE = re.compile(r"(如果|要是|假如|万一|除非|若是)")
_REPORTED_RE = re.compile(r"(说|讲|听说|电视|广播|别人|同事)")
_SECOND_PERSON_RE = re.compile(r"(你|您).{0,4}(需要|要)(帮|过|看)")
_META_NEGATION_RE = re.compile(r"(不是不需要|不能不|不能说|没有说|没说|不要以为|不是要)")
_HEDGE_RE = re.compile(r"(吧|呀|啦|呗|嘛)$")
# 只有「提供帮助」类问句的回答才按求助意向解读；问身体/问现场异常等不做同义复用
_HELP_OFFER_RE = re.compile(r"((需要|要不要|用不用|需不需要)[^。，？?]{0,4}(帮|帮助|帮忙)|要我帮|帮(您|你)|帮忙吗)")
_NON_HELP_TOPIC_RE = re.compile(r"(身体|不适|舒服|异常情况|有没有人受伤)")


def is_help_offer(question):
    """问句是否在「提供帮助」。用于避免把别的问题的回答当成求助/拒绝。"""
    text = normalize(question or "")
    if not text or _NON_HELP_TOPIC_RE.search(text):
        return False
    return bool(_HELP_OFFER_RE.search(text))


def normalize(text):
    """统一标点/空白/大小写，保留否定词与语义线索。"""
    if not isinstance(text, str):
        return ""
    cleaned = text.translate(_FULLWIDTH)
    cleaned = re.sub(r"\s+", "", cleaned)
    for filler in _FILLERS:
        cleaned = cleaned.replace(filler, "")
    return cleaned.strip()


def _clauses(text):
    return [part for part in _SPLIT_RE.split(normalize(text)) if part]


def _cue_state(clause):
    """单个分句的意向；同句同时含正反线索时按「先剥否定再看」判断。"""
    if clause in ("不", "没", "不是", "别"):
        return DECLINED_HELP
    has_decline = any(cue in clause for cue in _DECLINE_CUES)
    has_needs = any(cue in clause for cue in _NEEDS_CUES)
    if has_decline and has_needs:
        stripped = clause
        for cue in ("不需要帮助", "不需要", "不用帮助", "不用", "不必", "没必要", "无需"):
            stripped = stripped.replace(cue, "")
        # 剥掉否定短语后还残留求助线索 → 自相矛盾，不猜
        return UNKNOWN if any(cue in stripped for cue in _NEEDS_CUES) else DECLINED_HELP
    if has_decline:
        return DECLINED_HELP
    if has_needs:
        return NEEDS_HELP
    return UNKNOWN


def classify_lexical(transcript):
    """离线的分句级判定，返回 (state, confidence, detail)。"""
    raw = transcript or ""
    text = normalize(raw)
    if not text:
        return UNKNOWN, 0.0, "empty_transcript"
    # 先说清楚「什么不算本人明确表态」：引述、条件、反问、指代他人、语气含糊
    if any(ch in raw for ch in _QUOTE_CHARS):
        return UNKNOWN, 0.15, "quoted_speech"
    if _META_NEGATION_RE.search(text):
        return UNKNOWN, 0.2, "meta_negation"
    if _REPORTED_RE.search(text) and ("需要" in text or "帮" in text):
        return UNKNOWN, 0.2, "reported_speech"
    if _CONDITIONAL_RE.search(text):
        return UNKNOWN, 0.2, "conditional_statement"
    if _SECOND_PERSON_RE.search(text):
        return UNKNOWN, 0.2, "second_person_target"
    if "?" in text or "？" in raw or text.endswith("吗"):
        return UNKNOWN, 0.25, "answer_is_a_question"
    if _HEDGE_RE.search(text) and not any(
            cue in text for cue in ("帮我", "帮一下", "帮帮", "过来", "来看", "看看", "快来", "救命")):
        return UNKNOWN, 0.25, "hedged_wording"

    clauses = _clauses(text)
    if not clauses:
        return UNKNOWN, 0.0, "empty_transcript"

    states = [_cue_state(clause) for clause in clauses]
    uncertain = any(any(cue in clause for cue in _UNCERTAIN_CUES) for clause in clauses)
    decided = [state for state in states if state != UNKNOWN]

    if uncertain and not decided:
        return UNKNOWN, 0.2, "uncertain_wording"
    if not decided:
        return UNKNOWN, 0.0, "no_intent_cue"
    if len(set(decided)) > 1:
        return UNKNOWN, 0.3, "conflicting_clauses"

    state = decided[0]
    if uncertain:
        return UNKNOWN, 0.4, "mixed_with_uncertainty"
    confidence = 0.92 if len(clauses) == 1 else 0.85
    return state, confidence, "lexical:%d_clause(s)" % len(clauses)


_PROMPT = (
    "你在判断巡检机器人询问「是否需要帮助」后，住户回答的真实意图。\n"
    "只输出一行 JSON：{\"intent\":\"needs_help|declined_help|unknown\",\"confidence\":0-1,\"reason\":\"简短中文\"}\n"
    "判定原则：明确拒绝或表示无需帮助→declined_help；明确求助/确认需要→needs_help；"
    "含糊、反问、前后矛盾、听不清→unknown。不要臆测，不要解释。"
)


def _llm_endpoint():
    return os.environ.get("EVIBOT_HELP_INTENT_URL",
                          "https://dashscope.aliyuncs.com/api/v1/services/aigc/text-generation/generation")


def _load_key():
    path = os.environ.get("EVIBOT_CREDENTIALS", os.path.expanduser("~/.config/evibot/omni.json"))
    try:
        data = json.loads(open(path, encoding="utf-8").read())
    except (OSError, ValueError):
        return None
    key = data.get("api_key") or data.get("key")
    return key if isinstance(key, str) and key else None


def classify_llm(transcript, question, timeout=4.0):
    """调用大模型做意图分类；任何异常返回 None，让调用方回退词法层。"""
    key = _load_key()
    if not key:
        return None
    payload = {
        "model": os.environ.get("EVIBOT_HELP_INTENT_MODEL", "qwen-turbo"),
        "input": {"messages": [
            {"role": "system", "content": _PROMPT},
            {"role": "user", "content": "问题：%s\n回答：%s" % (question or "", transcript or "")},
        ]},
        "parameters": {"result_format": "message", "temperature": 0.0},
    }
    request = urllib.request.Request(
        _llm_endpoint(), data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
        method="POST")
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = json.loads(response.read().decode("utf-8"))
        text = body["output"]["choices"][0]["message"]["content"]
        match = re.search(r"\{.*\}", text, re.S)
        data = json.loads(match.group(0) if match else text)
        state = str(data.get("intent", "")).strip()
        if state not in (NEEDS_HELP, DECLINED_HELP, UNKNOWN):
            return None
        confidence = float(data.get("confidence", 0.6))
        return state, max(0.0, min(1.0, confidence)), "llm:" + str(data.get("reason", ""))[:60]
    except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError, TypeError):
        return None


def classify(transcript, question=None, use_llm=None):
    """统一入口：优先大模型（若开启），失败回退词法层。"""
    if use_llm is None:
        use_llm = os.environ.get("EVIBOT_HELP_INTENT_LLM", "0").strip().lower() in ("1", "true", "yes", "on")
    if use_llm:
        result = classify_llm(transcript, question)
        if result is not None:
            return result
    return classify_lexical(transcript)
