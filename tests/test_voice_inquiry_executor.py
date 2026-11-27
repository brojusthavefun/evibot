"""Static inquiry ownership, failure semantics, binding and no-speech cloud gate."""

import hashlib
import json
import threading

import pytest

from src.robotclaw.voice_inquiry import InspectionVoiceRequest
from src.robotclaw.voice_inquiry_executor import HELP_QUESTION, InquiryError, InspectionVoiceExecutor, help_answer


def req(request_id="req-a"):
    return InspectionVoiceRequest(request_id, "T4", HELP_QUESTION)


def executor(tmp_path, *, text="不需要帮助。", speech=True, **changes):
    calls = []

    def record(folder, **kw):
        calls.append("capture")
        audio = folder/"audio.wav"
        audio.write_bytes(b"test-human-input")
        return {"captured_live": True, "stream_matches_saved_capture": True,
                "endpoint": {"reason": "end_silence" if speech else "no_speech", "speech_confirmed": speech},
                "audio": {"path": str(audio), "sha256": hashlib.sha256(audio.read_bytes()).hexdigest()}}

    def transcribe(audio, **kw):
        calls.append("asr")
        return {"transcript": text, "source": "conversation.item.input_audio_transcription.completed",
                "assistant_response_requested": False}

    options = dict(prompt=lambda q: {"path": "fixed-question.wav", "duration_s": 3},
                   play=lambda *a, **kw: calls.append("question"), record=record, transcribe=transcribe)
    options.update(changes)
    return InspectionVoiceExecutor(tmp_path, **options), calls


def test_question_precedes_answer_and_human_transcript_binds_to_request(tmp_path):
    port, calls = executor(tmp_path)
    result = port.inquire(req())
    assert calls == ["question", "capture", "asr"]
    assert result.status == "answered" and result.human_transcript == "不需要帮助。"
    assert result.help_state == "declined_help" and result.transcript_confidence is None
    audit = json.loads(open(result.record_path, encoding="utf-8").read())
    assert audit["request"]["item_id"] == "T4" and audit["result"]["request_id"] == "req-a"
    assert audit["cloud_attempted"] and audit["cloud_completed"] and not audit["inspection_evidence"]
    assert result.audio_sha256 == hashlib.sha256(b"test-human-input").hexdigest()


def test_no_speech_never_opens_cloud_or_supplies_a_confirmation(tmp_path):
    port, calls = executor(tmp_path, speech=False)
    result = port.inquire(req())
    assert calls == ["question", "capture"] and result.status == "no_response"
    assert result.human_transcript is None and result.help_state == "unknown"
    assert not json.loads(open(result.record_path, encoding="utf-8").read())["cloud_attempted"]


@pytest.mark.parametrize("text", ["我不知道", "需要，但又不需要", "不用了，我现在需要帮助", "电视里说需要帮助", "我没事"])
def test_ambiguous_or_unlisted_answers_remain_unknown(tmp_path, text):
    port, _ = executor(tmp_path, text=text)
    result = port.inquire(req())
    assert result.status == "uncertain" and result.human_transcript == text and result.help_state == "unknown"


def test_help_semantics_are_not_reused_for_another_question():
    assert help_answer("您好，请问身体有不适吗？", "不需要帮助") == "unknown"
    assert help_answer(HELP_QUESTION, "我需要帮助。") == "needs_help"


@pytest.mark.parametrize("code", ["asr_transport_failed", "inquiry_deadline_exceeded", "mic_audio_service_timeout"])
def test_technical_failure_is_error_not_silence_or_safe_answer(tmp_path, code):
    def fail(*a, **kw):
        raise InquiryError(code)
    port, _ = executor(tmp_path, transcribe=fail)
    result = port.inquire(req())
    assert result.status == "error" and result.error_code == code
    assert result.human_transcript is None and result.help_state == "unknown"


def test_generated_reply_is_rejected_even_when_text_claims_no_help_needed(tmp_path):
    port, _ = executor(tmp_path, transcribe=lambda *a, **kw: {
        "transcript": "不需要帮助", "source": "response.audio_transcript.done",
        "assistant_response_requested": True})
    result = port.inquire(req())
    assert result.status == "error" and result.error_code == "inquiry_requires_human_input_transcript"


def test_only_matching_inquiry_can_be_cancelled_and_second_request_is_busy(tmp_path):
    ready, release = threading.Event(), threading.Event()

    def play(path, timeout_s, cancel_event):
        ready.set()
        assert release.wait(2)
        if cancel_event.is_set():
            raise InquiryError("inquiry_cancelled")

    port, calls = executor(tmp_path, play=play)
    results = []
    worker = threading.Thread(target=lambda: results.append(port.inquire(req())))
    worker.start()
    assert ready.wait(2)
    try:
        assert port.inquire(req("req-b")).status == "busy"
        assert not port.cancel("req-b") and port.cancel("req-a")
    finally:
        release.set()
        worker.join(2)
    assert results[0].status == "cancelled" and "asr" not in calls
    assert port.inquire(req("req-c")).status == "answered"


def test_insufficient_total_budget_does_not_play_or_start_recording(tmp_path):
    port, calls = executor(tmp_path)
    request = InspectionVoiceRequest("req-a", "T4", HELP_QUESTION, timeout_s=2)
    assert port.inquire(request).error_code == "inquiry_deadline_exceeded"
    assert not calls
