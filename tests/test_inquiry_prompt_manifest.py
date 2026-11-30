"""多问句缓存清单：按语义匹配问句，不拿别的音频顶替。"""

import hashlib
import json
import wave

import pytest

from scripts.audio_debug.inquiry_probe import CachedQuestion
from src.robotclaw.voice_inquiry_executor import InquiryError

HELP = "您好，请问需要帮助吗？"
MEDICAL = "您好，请问身体有不适吗？"


def _wav(path, seconds=0.2, rate=16000):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00\x00\x00" * int(rate * seconds))


def _manifest(root, entries):
    data = {"schema_version": "cached-inquiry-prompts-v2", "entries": entries}
    (root / "manifest.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _entry(root, name, question, spoken=None):
    path = root / name
    _wav(path)
    return {"question": question,
            "spoken_text": spoken or question + "请在提示音后回答。",
            "file": name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "source": "unit-test"}


def test_v2_lookup_by_exact_question(tmp_path):
    _manifest(tmp_path, [_entry(tmp_path, "help.wav", HELP),
                         _entry(tmp_path, "medical.wav", MEDICAL)])
    prompt = CachedQuestion(tmp_path)
    assert prompt(HELP)["file"] == "help.wav"
    assert prompt(MEDICAL)["file"] == "medical.wav"


def test_v2_lookup_ignores_punctuation_difference(tmp_path):
    _manifest(tmp_path, [_entry(tmp_path, "help.wav", HELP)])
    prompt = CachedQuestion(tmp_path)
    # 同一句话少个逗号/问号也应命中，而不是报 unavailable
    assert prompt("您好请问需要帮助吗")["file"] == "help.wav"


def test_v2_unknown_question_raises_not_substitutes(tmp_path):
    _manifest(tmp_path, [_entry(tmp_path, "help.wav", HELP)])
    prompt = CachedQuestion(tmp_path)
    with pytest.raises(InquiryError) as exc:
        prompt("请问现场有异常情况吗？")
    assert str(exc.value) == "inquiry_question_prompt_unavailable"


def test_v2_digest_mismatch_is_rejected(tmp_path):
    entry = _entry(tmp_path, "help.wav", HELP)
    entry["sha256"] = "0" * 64
    _manifest(tmp_path, [entry])
    prompt = CachedQuestion(tmp_path)
    with pytest.raises(InquiryError) as exc:
        prompt(HELP)
    assert str(exc.value) == "inquiry_prompt_digest_mismatch"


def test_v1_manifest_still_works(tmp_path):
    path = tmp_path / "help-question.wav"
    _wav(path)
    (tmp_path / "manifest.json").write_text(json.dumps({
        "schema_version": "cached-inquiry-prompts-v1",
        "question": HELP,
        "spoken_text": HELP + "请在提示音后回答。",
        "file": "help-question.wav",
        "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        "source": "unit-test"}), encoding="utf-8")
    assert CachedQuestion(tmp_path)(HELP)["file"] == "help-question.wav"


def test_spoken_text_must_start_with_question(tmp_path):
    entry = _entry(tmp_path, "help.wav", HELP, spoken="完全不相干的一句话。")
    _manifest(tmp_path, [entry])
    with pytest.raises(InquiryError) as exc:
        CachedQuestion(tmp_path)(HELP)
    assert str(exc.value) == "inquiry_prompt_text_mismatch"
