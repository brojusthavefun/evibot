"""Static inquiry ownership, failure semantics, binding and no-speech cloud gate."""

import hashlib
import json
import threading
import time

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


@pytest.mark.parametrize("text", [
    "需要帮助，需要帮助。", "需要，需要帮助！我需要帮助。", "请帮帮我，帮帮我！",
    "需要帮助需要帮助", "需要 帮助 需要 帮助", "需要帮助\n需要帮助",
])
def test_repeated_explicit_help_answers_preserve_their_meaning(text):
    assert help_answer(HELP_QUESTION, text) == "needs_help"


@pytest.mark.parametrize("text", [
    "不需要帮助，不需要帮助。", "不需要；我不需要帮助。", "不用了谢谢，不需要谢谢。",
    "不需要帮助不需要帮助", "不需要 帮助 不需要 帮助",
])
def test_repeated_explicit_declines_remain_declines(text):
    assert help_answer(HELP_QUESTION, text) == "declined_help"


@pytest.mark.parametrize("text", [
    "", "，。！", "不知道，需要帮助", "可能需要帮助", "需要帮助吧", "好像不需要帮助",
    "不是不需要帮助", "不能说不需要帮助", "没有说需要帮助", "不要以为我需要帮助",
    "需要帮助，不需要帮助", "不需要帮助需要帮助", "需要帮助，不是，我不需要帮助",
    "不，需要帮助", "需要帮助？", "需要帮助?需要帮助", "不需要帮助？",
    "需要帮助吗", "你需要帮助", "电视里说需要帮助", "他说：需要帮助",
    "“需要帮助”", '"不需要帮助"', "如果需要帮助", "我没事", "随便",
])
def test_ambiguous_negative_question_or_quoted_speech_stays_unknown(text):
    assert help_answer(HELP_QUESTION, text) == "unknown"


@pytest.mark.parametrize("text,state,status", [
    ("需要帮助，需要帮助。", "needs_help", "answered"),
    ("不需要帮助，不需要帮助。", "declined_help", "answered"),
    ("需要帮助，不需要帮助。", "unknown", "uncertain"),
])
def test_repeated_answer_keeps_original_human_words_and_no_invented_confidence(tmp_path, text, state, status):
    port, _ = executor(tmp_path, text=text)
    result = port.inquire(req())
    audit = json.loads(open(result.record_path, encoding="utf-8").read())
    assert result.help_state == state and result.status == status
    assert result.human_transcript == text and result.transcript_confidence is None
    assert audit["result"]["human_transcript"] == text
    assert audit["result"]["transcript_confidence"] is None
    assert not audit["inspection_evidence"]


@pytest.mark.parametrize("code", ["asr_transport_failed", "inquiry_deadline_exceeded", "mic_audio_service_timeout"])
def test_technical_failure_is_error_not_silence_or_safe_answer(tmp_path, code):
    def fail(*a, **kw):
        raise InquiryError(code)
    port, _ = executor(tmp_path, transcribe=fail)
    result = port.inquire(req())
    assert result.status == "error" and result.error_code == code
    assert result.human_transcript is None and result.help_state == "unknown"


def test_inquiry_preserves_capture_and_cleanup_diagnostics_without_asr(tmp_path):
    from scripts.audio_debug.mic_bridge import WakeError
    diagnostic = {"stream_bytes": 0, "stop": {
        "attempted": True, "service_succeeded": False, "error_code": "mic_audio_service_rejected"}}

    def fail(*a, **kw):
        error = WakeError("live_audio_stream_stalled")
        error.capture_diagnostics = diagnostic
        raise error

    port, calls = executor(tmp_path, record=fail)
    result = port.inquire(req())
    audit = json.loads(open(result.record_path, encoding="utf-8").read())
    assert result.status == "error" and result.error_code == "live_audio_stream_stalled"
    assert audit["capture_diagnostics"] == diagnostic
    assert audit["cloud_attempted"] is False and "asr" not in calls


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


def test_barge_in_captures_first_and_aborts_playback_on_speech_onset(tmp_path):
    calls = []

    def record(folder, *, deadline=None, cancel_event=None, on_speech_onset=None):
        calls.append("capture")
        time.sleep(0.05)
        assert on_speech_onset is not None
        on_speech_onset({"voiced_ms": 320, "first_voice_ms": 40})
        audio = folder / "audio.wav"
        audio.write_bytes(b"human-barge-in")
        return {"captured_live": True, "stream_matches_saved_capture": True,
                "endpoint": {"reason": "end_silence", "speech_confirmed": True},
                "audio": {"path": str(audio),
                          "sha256": hashlib.sha256(audio.read_bytes()).hexdigest()}}

    def play(path, *, timeout_s, cancel_event=None, abort_event=None):
        calls.append("question")
        assert abort_event is not None
        assert abort_event.wait(2) is True
        return {"aborted": True, "played_ms": 780.0}

    def transcribe(audio, **kw):
        calls.append("asr")
        return {"transcript": "需要帮助。",
                "source": "conversation.item.input_audio_transcription.completed",
                "assistant_response_requested": False}

    port = InspectionVoiceExecutor(
        tmp_path, prompt=lambda q: {"path": "fixed-question.wav", "duration_s": 6},
        play=play, record=record, transcribe=transcribe, barge_in=True)
    result = port.inquire(req())
    assert calls[0] == "capture" and "question" in calls and calls[-1] == "asr"
    assert result.status == "answered" and result.help_state == "needs_help"
    audit = json.loads(open(result.record_path, encoding="utf-8").read())
    assert audit["barge_in"] == {"enabled": True, "triggered": True,
                                 "prompt_duration_s": 6, "played_ms": 780.0}
    assert "question_playback" in audit["timings_ms"]


def test_default_mode_never_passes_abort_event(tmp_path):
    seen = []

    def play(path, *, timeout_s, cancel_event=None, abort_event=None):
        assert abort_event is None, "barge-in must stay opt-in"
        seen.append("question")
        return {"aborted": False, "played_ms": 3000.0}

    port, calls = executor(tmp_path, play=play)
    assert port.inquire(req()).status == "answered"
    assert seen == ["question"]
    assert calls == ["capture", "asr"]
