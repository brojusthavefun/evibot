"""Test protocol ordering, imported audio integrity and failures without cloud calls."""

import base64
from datetime import datetime, timezone
import json
import struct
import wave

import pytest

from scripts.audio_debug import omni_probe as probe


def make_wav(path, channels=1, rate=16000, frames=1600, identical=True):
    pcm = b"".join(struct.pack("<h", (i % 100) - 50) for i in range(frames))
    with wave.open(str(path), "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        if channels == 2:
            stereo = b"".join(pcm[i:i+2] + (pcm[i:i+2] if identical else b"\0\0")
                               for i in range(0, len(pcm), 2))
            w.writeframes(stereo)
        else:
            w.writeframes(pcm)
    return pcm


def event(kind, **fields):
    return {"type": kind, **fields}


class FakeSocket:
    def __init__(self, events):
        self.events = iter(events)
        self.sent = []
        self.closed = False

    def settimeout(self, seconds):
        assert 0 < seconds <= 120

    def send(self, value):
        self.sent.append(json.loads(value))

    def recv(self):
        value = next(self.events, "")
        return json.dumps(value) if isinstance(value, (dict, list)) else value

    def close(self, **kwargs):
        self.closed = True


def init_events():
    return [event("session.created"), event("session.updated"),
            event("input_audio_buffer.committed")]


def test_reply_protocol_commits_audio_and_image_before_requesting_reply():
    pcm = b"\x01\0" * 4000
    answer = struct.pack("<4h", -32768, 3, 200, 32767)
    ws = FakeSocket(init_events() + [
        event("response.audio_transcript.delta", delta="你"),
        event("response.audio.delta", delta=base64.b64encode(answer[:2]).decode()),
        event("response.audio.delta", delta=base64.b64encode(answer[2:]).decode()),
        event("response.audio_transcript.done", transcript="你好。"),
        event("response.done", response={"status": "completed", "usage": {
            "total_tokens": 18, "input_tokens": 10, "output_tokens": 8,
            "unknown": "do not persist arbitrary upstream content"}}),
    ])

    def connect(url, **options):
        assert url == ("wss://workspace-test.cn-beijing.maas.aliyuncs.com"
                       "/api-ws/v1/realtime?model=qwen3.8-omni-flash-realtime")
        assert options["header"] == ["Authorization: Bearer test-secret-key"]
        assert options["redirect_limit"] == 0
        return ws

    result = probe.ask_omni(pcm, "workspace-test", "test-secret-key", b"test-image", connect)
    assert result["text"] == "你好。" and result["pcm"] == answer
    assert result["usage"] == {"total_tokens": 18, "input_tokens": 10, "output_tokens": 8}
    kinds = [x["type"] for x in ws.sent]
    assert kinds == ["session.update", "input_audio_buffer.append",
                     "input_audio_buffer.append", "input_audio_buffer.append",
                     "input_image_buffer.append", "input_audio_buffer.commit", "response.create"]
    sent_audio = b"".join(base64.b64decode(x["audio"]) for x in ws.sent if "audio" in x)
    assert sent_audio == pcm
    assert base64.b64decode(ws.sent[-3]["image"]) == b"test-image"
    assert ws.sent[0]["session"]["turn_detection"] is None
    assert ws.sent[0]["session"]["input_audio_transcription"] is None
    assert ws.closed


def test_session_context_converts_utc_to_shanghai_and_supplies_weekday():
    context = probe.session_context(datetime(2026, 11, 25, 16, 10, tzinfo=timezone.utc))
    assert context["local_datetime"] == "2026-11-26T00:10:00+08:00"
    assert context["weekday"] == "星期四" and context["external_tools"] == []
    assert context["time_source"] == "host_system_clock"


def test_naive_context_time_is_not_silently_assigned_a_timezone():
    with pytest.raises(probe.ProbeError, match="context_time_requires_timezone"):
        probe.session_context(datetime(2026, 11, 26))


def test_each_new_cloud_session_refreshes_date_and_declares_absent_external_tools(monkeypatch):
    times = iter([datetime(2026, 11, 25, 15, 59, tzinfo=timezone.utc),
                  datetime(2026, 11, 25, 16, 1, tzinfo=timezone.utc)])
    context = probe.session_context
    monkeypatch.setattr(probe, "session_context", lambda: context(next(times)))
    dates = []
    for expected in ("2026-11-25", "2026-11-26"):
        ws = FakeSocket(init_events() + [
            event("response.audio.delta", delta=base64.b64encode(b"\x01\0").decode()),
            event("response.audio_transcript.done", transcript="测试回答"),
            event("response.done", response={"status": "completed"})])
        result = probe.ask_omni(b"\x01\0", "workspace-test", "test-secret-key",
                                connector=lambda *args, **kw: ws)
        instructions = ws.sent[0]["session"]["instructions"]
        assert expected in instructions and "未接入网络搜索、定位" in instructions
        assert "不能声称看到了现场" in instructions
        assert "test-secret-key" not in instructions
        assert result["context"]["date"] == expected and ws.closed
        dates.append(result["context"]["date"])
    assert dates[0] != dates[1]


@pytest.mark.parametrize("workspace", ["", "https://example.org", "foo.bar", "bad/host", "bad\nheader", "-bad"])
def test_workspace_cannot_redirect_the_key_to_another_host(workspace):
    with pytest.raises(probe.ProbeError, match="workspace_id_invalid"):
        probe.ask_omni(b"\x01\0", workspace, "test-secret-key", connector=lambda *a, **k: pytest.fail("connected"))


@pytest.mark.parametrize("events,code", [
    ([event("error", error={"message": "test-secret-key"})], "server_error_check"),
    ([""], "connection_closed"),
    (["not json"], "invalid_server_event"),
    ([[]], "invalid_server_event"),
    (init_events() + [event("response.done", response={"status": "failed"})], "response_not_completed"),
    (init_events() + [event("response.done", response={"status": "completed"})], "response_missing"),
    (init_events() + [event("response.audio.delta", delta="not*base64")], "invalid_reply_audio"),
])
def test_incomplete_and_failed_responses_never_succeed(events, code):
    ws = FakeSocket(events)
    with pytest.raises(probe.ProbeError, match=code) as caught:
        probe.ask_omni(b"\x01\0", "123456", "test-secret-key", connector=lambda *a, **k: ws)
    assert "test-secret-key" not in str(caught.value)
    assert ws.closed


def test_http_authentication_error_does_not_expose_exception_details():
    class AuthError(Exception):
        status_code = 401

    def fail(*args, **kwargs):
        raise AuthError("secret authorization header")

    with pytest.raises(probe.ProbeError, match="^authentication_failed$"):
        probe.ask_omni(b"\x01\0", "123456", "test-secret-key", connector=fail)


def test_transport_timeout_has_a_stable_code():
    class WebSocketTimeoutException(Exception):
        pass

    def fail(*args, **kwargs):
        raise WebSocketTimeoutException("upstream details")

    with pytest.raises(probe.ProbeError, match="^request_timeout$"):
        probe.ask_omni(b"\x01\0", "123456", "test-secret-key", connector=fail)


@pytest.mark.parametrize("data,code", [
    (b"\x89PNG\r\n\x1a\n", "image_requires_jpeg"),
    (b"\xff\xd8" + b"x" * 196605 + b"\xff\xd9", "image_exceeds_256k_base64"),
], ids=["png", "oversize_jpeg"])
def test_images_follow_realtime_format_and_size_limits(tmp_path, data, code):
    path = tmp_path / "input.jpg"
    path.write_bytes(data)
    with pytest.raises(probe.ProbeError, match=code):
        probe.load_image(path)


def test_deadline_stops_a_server_that_continues_sending_unrelated_events():
    ws = FakeSocket([event("unrelated")] * 20)
    ticks = iter(range(100))
    with pytest.raises(probe.ProbeError, match="request_timeout"):
        probe.ask_omni(b"\x01\0", "123456", "test-secret-key", connector=lambda *a, **k: ws,
                       timeout_s=5, clock=lambda: next(ticks))
    assert ws.closed


def test_oversized_audio_is_rejected_before_result_creation(monkeypatch):
    monkeypatch.setattr(probe, "MAX_REPLY_BYTES", 4)
    ws = FakeSocket(init_events() + [event("response.audio.delta", delta="AQACAAMA")])
    with pytest.raises(probe.ProbeError, match="reply_audio_exceeds"):
        probe.ask_omni(b"\x01\0", "123456", "test-secret-key", connector=lambda *a, **k: ws)
    assert ws.closed


def test_imported_stereo_is_folded_without_gain_or_resampling(tmp_path):
    path = tmp_path / "stereo.wav"
    expected = make_wav(path, channels=2)
    original = path.read_bytes()
    raw, pcm, info = probe.load_wav(path)
    assert raw == original and pcm == expected and path.read_bytes() == original
    assert info["channels"] == 2 and info["conversion"] == "identical_stereo_to_mono"
    assert info["sent_pcm_sha256"] == probe.digest(expected)


@pytest.mark.parametrize("channels,rate,identical,code", [
    (2, 16000, False, "stereo_requires_identical"),
    (1, 48000, True, "input_requires_16khz"),
])
def test_unsupported_imports_are_not_silently_changed(tmp_path, channels, rate, identical, code):
    path = tmp_path / "input.wav"
    make_wav(path, channels=channels, rate=rate, identical=identical)
    with pytest.raises(probe.ProbeError, match=code):
        probe.load_wav(path)


def test_truncated_wav_is_rejected(tmp_path):
    path = tmp_path / "input.wav"
    make_wav(path)
    path.write_bytes(path.read_bytes()[:-2])
    with pytest.raises(probe.ProbeError, match="input_truncated"):
        probe.load_wav(path)


def test_reply_stereo_keeps_the_audio_duration_and_signed_samples(tmp_path):
    path = tmp_path / "reply.wav"
    pcm = struct.pack("<4h", -32768, -1, 0, 32767)
    probe.write_wav(path, pcm, 2)
    with wave.open(str(path), "rb") as w:
        assert (w.getframerate(), w.getnchannels(), w.getsampwidth(), w.getnframes()) == (24000, 2, 2, 4)
        assert w.readframes(4) == struct.pack("<8h", -32768, -32768, -1, -1, 0, 0, 32767, 32767)
    with pytest.raises(FileExistsError):
        probe.write_wav(path, pcm, 2)


def test_check_does_not_prompt_for_keys_or_call_the_network(tmp_path, monkeypatch, capsys):
    path = tmp_path / "input.wav"
    make_wav(path)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    monkeypatch.setattr(probe, "ask_omni", lambda *a, **k: pytest.fail("network called"))
    assert probe.main(["--wav", str(path), "--check"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["network_called"] is False and result["captured_live"] is False
    assert not (tmp_path / "results").exists()


def test_main_archives_input_and_redacts_errors_without_claiming_an_answer(tmp_path, monkeypatch, capsys):
    path = tmp_path / "input.wav"
    make_wav(path)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-secret-key")
    monkeypatch.setenv("DASHSCOPE_WORKSPACE_ID", "123456")

    def fail(*args, **kwargs):
        raise probe.ProbeError("authentication_failed")

    monkeypatch.setattr(probe, "ask_omni", fail)
    output = tmp_path / "output"
    assert probe.main(["--wav", str(path), "--output-dir", str(output)]) == 2
    session = next(output.iterdir())
    audit = json.loads((session / "session.json").read_text(encoding="utf-8"))
    assert audit["status"] == "error" and not (session / "reply.wav").exists()
    assert (session / "input.wav").read_bytes() == path.read_bytes()
    assert "test-secret-key" not in capsys.readouterr().out
    assert "test-secret-key" not in (session / "session.json").read_text()


def test_main_saves_a_successful_reply_but_not_as_inspection_evidence(tmp_path, monkeypatch):
    path = tmp_path / "input.wav"
    make_wav(path)
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-secret-key")
    monkeypatch.setenv("DASHSCOPE_WORKSPACE_ID", "123456")
    monkeypatch.setattr(probe, "ask_omni", lambda *a, **k: {
        "text": "你好", "pcm": b"\x01\0" * 2400, "elapsed_ms": 100, "usage": {}})
    output = tmp_path / "output"
    assert probe.main(["--wav", str(path), "--output-dir", str(output)]) == 0
    session = next(output.iterdir())
    audit = json.loads((session / "session.json").read_text(encoding="utf-8"))
    assert audit["status"] == "answered" and audit["inspection_evidence"] is False
    assert audit["input_transcription_enabled"] is False
    assert (session / "reply.txt").read_text(encoding="utf-8") == "你好"
    assert (session / "reply-stereo.wav").exists()
