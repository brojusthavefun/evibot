"""Protocol isolation: input ASR never accepts generated assistant text as evidence."""

import base64
import json
import threading

import pytest

from scripts.audio_debug.omni_probe import ProbeError
from scripts.audio_debug.omni_transcription import configuration_summary, transcribe_answer


class Socket:
    def __init__(self, events):
        self.events = iter(events)
        self.sent = []
        self.closed = False

    def settimeout(self, value):
        assert value > 0

    def send(self, raw):
        self.sent.append(json.loads(raw))

    def recv(self):
        return json.dumps(next(self.events))

    def close(self, **kw):
        self.closed = True


def final(text="我不需要帮助。", item="answer-1", kind="completed"):
    return {"type": "conversation.item.input_audio_transcription."+kind,
            "item_id": item, "content_index": 0, "transcript": text}


def setup():
    return [{"type": "session.created"}, {"type": "session.updated", "session": {
        "turn_detection": None, "input_audio_transcription": {"model": "qwen3-asr-flash-realtime"}}}]


def run(ws, **kwargs):
    return transcribe_answer(b"\x01\0"*3200, "workspace-test", "test-secret-key",
                             connector=lambda *a, **kw: ws, **kwargs)


@pytest.mark.parametrize("early", [False, True])
def test_only_current_input_item_is_transcribed_and_no_response_is_requested(early):
    commit = {"type": "input_audio_buffer.committed", "item_id": "answer-1"}
    events = [final(), commit] if early else [commit, final()]
    ws = Socket(setup()+[{"type": "response.text.done", "text": "模型生成：没事"}]+events)
    result = run(ws)
    assert result["transcript"] == "我不需要帮助。" and result["confidence"] is None
    assert not result["assistant_response_requested"] and ws.closed
    kinds = [e["type"] for e in ws.sent]
    assert "response.create" not in kinds and "conversation.item.create" not in kinds
    assert b"".join(base64.b64decode(e["audio"]) for e in ws.sent if "audio" in e) == b"\x01\0"*3200


@pytest.mark.parametrize("tail,code", [
    ([{"type": "input_audio_buffer.committed", "item_id": "different"}, final()], "item_mismatch"),
    ([{"type": "input_audio_buffer.committed", "item_id": "answer-1"}, final(kind="failed")], "transcription_failed"),
    ([{"type": "error", "error": {"message": "test-secret-key"}}], "asr_server_error"),
])
def test_wrong_item_and_failures_cannot_supply_a_human_answer(tail, code):
    ws = Socket(setup()+tail)
    with pytest.raises(ProbeError, match=code) as error:
        run(ws)
    assert "test-secret-key" not in str(error.value) and ws.closed


def test_cancel_closes_inflight_socket_without_resending_audio():
    cancel = threading.Event()
    ws = Socket(setup())
    receive = ws.recv

    def recv():
        if len(ws.sent) > 1:
            cancel.set()
            raise TimeoutError("sensitive socket detail")
        return receive()

    ws.recv = recv
    with pytest.raises(ProbeError, match="inquiry_cancelled"):
        run(ws, cancel_event=cancel)
    assert ws.closed and sum(e["type"] == "input_audio_buffer.commit" for e in ws.sent) == 1


def test_unrelated_events_are_bounded_by_whole_request_deadline():
    ws = Socket([{"type": "unrelated"}]*100)
    ticks = iter(i/10 for i in range(200))
    with pytest.raises(ProbeError, match="deadline_exceeded"):
        run(ws, timeout_s=1, clock=lambda: next(ticks))
    assert ws.closed


def test_no_disabled_asr_fallback_to_assistant_text():
    ws = Socket([{"type": "session.created"}, {"type": "session.updated", "session": {
        "turn_detection": None, "input_audio_transcription": None}}])
    with pytest.raises(ProbeError, match="configuration_not_confirmed"):
        run(ws)
    assert all(e["type"] != "input_audio_buffer.append" for e in ws.sent)


def test_beijing_manual_mode_ack_omits_disabled_turn_detection_field():
    # Shape observed in the user's config-only diagnostic, 2026-11-27.
    events = setup()
    events[1]["session"].pop("turn_detection")
    events[1]["session"]["audio"] = {"input": {"format": {"type": "pcm", "sample_rate": 16000}}}
    ws = Socket(events + [{"type": "input_audio_buffer.committed", "item_id": "answer-1"}, final()])
    result = run(ws)
    assert result["transcript"] == "我不需要帮助。"
    assert result["configuration"]["turn_detection"] == {"present": False, "kind": "null"}
    assert not result["assistant_response_requested"]
    assert all(e["type"] != "response.create" for e in ws.sent)
    assert ws.sent[0]["session"]["turn_detection"] is None


@pytest.mark.parametrize("detector", [{"type": "server_vad"}, {}, False])
def test_explicit_non_null_detector_is_still_rejected_before_audio_upload(detector):
    events = setup()
    events[1]["session"]["turn_detection"] = detector
    ws = Socket(events)
    with pytest.raises(ProbeError, match="configuration_not_confirmed") as caught:
        run(ws)
    assert not caught.value.asr_diagnostics["audio_upload_attempted"]
    assert all(e["type"] != "input_audio_buffer.append" for e in ws.sent)


def test_configuration_diagnostics_never_dump_instructions_or_credentials():
    raw = {"instructions": "test-secret-key", "input_audio_transcription": {
        "model": "test-secret-key", "secret": "test-secret-key"},
        "audio": {"input": {"transcription": {"model": "test-secret-key"}}}}
    report = configuration_summary(raw)
    assert "test-secret-key" not in json.dumps(report)
    assert report["input_audio_transcription"]["model_matches_requested"] is False
