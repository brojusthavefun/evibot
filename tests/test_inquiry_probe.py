"""Audio content and immutable prompt association checked before any cloud call."""

import hashlib
import json
import wave

import pytest

from scripts.audio_debug.inquiry_probe import CachedQuestion, answer_transcriber
from src.robotclaw.voice_inquiry_executor import HELP_QUESTION, InquiryError


def test_cached_question_rejects_wrong_text_and_changed_wav(tmp_path):
    path = tmp_path/"question.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"\x01\0\x01\0"*1600)
    data = {"schema_version": "cached-inquiry-prompts-v1", "question": HELP_QUESTION,
            "spoken_text": HELP_QUESTION+"请在提示音后回答。", "file": path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "source": "test fixture"}
    (tmp_path/"manifest.json").write_text(json.dumps(data), encoding="utf-8")
    prompt = CachedQuestion(tmp_path)
    assert prompt(HELP_QUESTION)["duration_s"] == 0.1
    with pytest.raises(InquiryError, match="prompt_unavailable"):
        prompt("另一个问题")
    path.write_bytes(path.read_bytes()+b"changed")
    with pytest.raises(InquiryError, match="digest_mismatch"):
        prompt(HELP_QUESTION)


def test_changed_answer_file_is_rejected_before_network(tmp_path, monkeypatch):
    path = tmp_path/"answer.wav"
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"\x01\0"*1600)
    from scripts.audio_debug import inquiry_probe
    monkeypatch.setattr(inquiry_probe, "transcribe_answer", lambda *a, **kw: pytest.fail("network called"))
    with pytest.raises(InquiryError, match="answer_digest_mismatch"):
        answer_transcriber("workspace-test", "test-secret-key")({"path": path, "sha256": "0"*64})
