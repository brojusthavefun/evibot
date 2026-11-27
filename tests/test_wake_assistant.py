"""Wake gating and audit correctness without ROS, devices or cloud requests."""

import json
import struct
from types import SimpleNamespace
import wave

import pytest

from scripts.audio_debug import omni_probe as omni
from scripts.audio_debug import wake_assistant as wake


def write_input(path, level=1000, tone_only=False):
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        values = ((level if i % 2 else -level) if not tone_only or i < 2400 else 0
                  for i in range(32000))
        w.writeframes(b"".join(struct.pack("<h", v) for v in values))


class FakeBridge:
    def __init__(self, triggers, events, level=1000, tone_only=False, change_hash=False):
        self.triggers = iter(triggers)
        self.events = events
        self.level = level
        self.tone_only = tone_only
        self.change_hash = change_hash
        self.records = 0

    def wait_for_wake(self, seconds):
        self.events.append("wait")
        return next(self.triggers, None)

    def record(self, directory, seconds):
        self.events.append("record")
        self.records += 1
        path = directory / "audio.wav"
        write_input(path, self.level + self.records if self.level else 0, self.tone_only)
        _, _, info = omni.load_wav(path)
        if self.change_hash:
            info["sha256"] = "changed-after-capture"
        return {"audio": info, "captured_live": False, "source": "test_fixture"}

    def play(self, path, timeout_s):
        self.events.append("play")
        assert path.name == "reply-stereo.wav" and path.exists()


def trigger():
    return {"data": 1, "source": "test_fixture_local_wake", "observed_at": 0}


def result():
    return {"text": "你好", "pcm": b"\x01\0" * 2400, "elapsed_ms": 100, "usage": {}}


def audits(root):
    return [json.loads(p.read_text(encoding="utf-8")) for p in (root / "turns").glob("*/session.json")]


def test_digital_silence_is_a_skippable_signal_result(tmp_path):
    path = tmp_path / "silence.wav"
    write_input(path, level=0)
    assert wake.has_audible_content(path) is False


def test_no_wake_never_records_or_calls_cloud(tmp_path):
    events = []
    bridge = FakeBridge([None], events)
    assert wake.run_sessions(bridge, lambda pcm: pytest.fail("cloud called while idle"), tmp_path,
                             say=lambda text: None) == 0
    assert events == ["wait"] and not (tmp_path / "turns").exists()


def test_inspection_trigger_dispatches_without_faking_a_wake_or_consuming_chat_round(tmp_path):
    events = []
    bridge = FakeBridge([{"source": "inspection_request", "request_id": "inquiry-one"}, None], events)
    seen = []
    assert wake.run_sessions(bridge, lambda *a, **kw: pytest.fail("chat cloud called"), tmp_path,
        inquiry_handler=lambda event: seen.append(event["request_id"]), say=lambda text: None) == 0
    assert seen == ["inquiry-one"] and bridge.records == 0 and not (tmp_path/"turns").exists()


def test_each_wake_uses_fresh_audio_once_then_returns_to_idle(tmp_path):
    events, uploaded = [], []
    bridge = FakeBridge([trigger(), trigger(), None], events)

    def answer(pcm):
        events.append("answer")
        uploaded.append(pcm)
        return result()

    assert wake.run_sessions(bridge, answer, tmp_path, say=lambda text: None) == 0
    assert events == ["wait", "record", "answer", "play", "wait", "record", "answer", "play", "wait"]
    assert len(uploaded) == 2 and uploaded[0] != uploaded[1]
    for audit in audits(tmp_path):
        assert audit["cloud_attempted"] and audit["cloud_completed"]
        assert audit["status"] == "answered" and audit["playback_status"] == "command_succeeded"
        assert audit["inspection_evidence"] is False and audit["captured_live"] is False


def test_round_budget_limits_even_repeated_wakes(tmp_path):
    events = []
    bridge = FakeBridge([trigger()] * 10, events)
    assert wake.run_sessions(bridge, lambda pcm: result(), tmp_path, max_turns=2, say=lambda t: None) == 0
    assert bridge.records == 2 and events.count("wait") == 2


@pytest.mark.parametrize("tone_only,level", [(False, 1), (True, 2000)])
def test_quiet_audio_or_ready_tone_alone_is_not_uploaded(tmp_path, tone_only, level):
    bridge = FakeBridge([trigger(), None], [], level=level, tone_only=tone_only)
    assert wake.run_sessions(bridge, lambda pcm: pytest.fail("unwanted cloud call"), tmp_path,
                             say=lambda text: None) == 0
    audit = audits(tmp_path)[0]
    assert audit["status"] == "skipped_low_signal" and not audit["cloud_attempted"]


def test_audio_changed_after_capture_is_not_uploaded(tmp_path):
    bridge = FakeBridge([trigger()], [], change_hash=True)
    assert wake.run_sessions(bridge, lambda pcm: pytest.fail("changed audio uploaded"), tmp_path,
                             say=lambda text: None) == 2
    audit = audits(tmp_path)[0]
    assert audit["error_code"] == "audio_changed_before_cloud_call"
    assert audit["cloud_attempted"] is False


def test_cloud_failure_stops_without_retry_or_claiming_completion(tmp_path):
    attempts = []
    bridge = FakeBridge([trigger(), trigger()], [])

    def fail(pcm):
        attempts.append(1)
        raise omni.ProbeError("authentication_failed")

    assert wake.run_sessions(bridge, fail, tmp_path, say=lambda t: None) == 2
    assert len(attempts) == 1 and bridge.records == 1
    audit = audits(tmp_path)[0]
    assert audit["cloud_attempted"] is True and audit["cloud_completed"] is False
    assert audit["status"] == "error"


def test_phase_timings_use_monotonic_clock_and_exclude_idle_wait(tmp_path):
    ticks = [100.0]

    def clock():
        return ticks[0]

    bridge = FakeBridge([trigger(), None], [])
    wait, record, play = bridge.wait_for_wake, bridge.record, bridge.play

    def delayed_wait(seconds):
        ticks[0] += 60
        return wait(seconds)

    def delayed_record(directory, seconds):
        ticks[0] += 8
        return record(directory, seconds)

    def delayed_play(path, timeout_s):
        ticks[0] += 2
        return play(path, timeout_s)

    def answer(pcm):
        ticks[0] += 3
        return result()

    bridge.wait_for_wake, bridge.record, bridge.play = delayed_wait, delayed_record, delayed_play
    assert wake.run_sessions(bridge, answer, tmp_path, say=lambda t: None, clock=clock) == 0
    audit = audits(tmp_path)[0]
    assert audit["timings_ms"] == {"capture_and_import": 8000, "cloud_request": 3000,
                                   "reply_files": 0, "playback_command": 2000,
                                   "wake_to_finished": 13000}
    assert "failed_phase" not in audit


def test_failed_cloud_phase_keeps_elapsed_time_without_retry(tmp_path):
    ticks = [10.0]
    calls = []

    def fail(pcm):
        calls.append(1)
        ticks[0] += 2.5
        raise omni.ProbeError("authentication_failed")

    assert wake.run_sessions(FakeBridge([trigger()], []), fail, tmp_path,
                             say=lambda t: None, clock=lambda: ticks[0]) == 2
    audit = audits(tmp_path)[0]
    assert calls == [1] and audit["failed_phase"] == "cloud_request"
    assert audit["timings_ms"]["cloud_request"] == 2500
    assert audit["timings_ms"]["wake_to_finished"] == 2500
    assert "playback_command" not in audit["timings_ms"]


class VadFakeBridge(FakeBridge):
    def __init__(self, *args, speech=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.speech = speech

    def record(self, directory, seconds):
        capture = super().record(directory, seconds)
        capture.update(capture_mode="local_vad", trained_speech_vad=True,
                       speech_classifier="silero_v6.2_onnx_cpu", stream_matches_saved_capture=True,
                       capture_timings_ms={"start_request": 20},
                       endpoint={"reason": "end_silence" if self.speech else "no_speech",
                                 "speech_confirmed": self.speech})
        return capture


def test_vad_rejects_loud_background_without_cloud_then_rearms(tmp_path):
    events = []
    bridge = VadFakeBridge([trigger(), None], events, speech=False, level=2000)
    assert wake.run_sessions(bridge, lambda pcm: pytest.fail("noise uploaded"), tmp_path,
                             say=lambda t: None) == 0
    audit = audits(tmp_path)[0]
    assert audit["status"] == "skipped_no_speech" and not audit["cloud_attempted"]
    assert events == ["wait", "record", "wait"]


def test_trained_vad_is_primary_for_quiet_speech_and_preserves_phase_timings(tmp_path):
    bridge = VadFakeBridge([trigger(), None], [], speech=True, level=1)
    assert wake.run_sessions(bridge, lambda pcm: result(), tmp_path, say=lambda t: None) == 0
    audit = audits(tmp_path)[0]
    assert audit["cloud_completed"] and audit["playback_status"] == "command_succeeded"
    assert "capture_and_import" in audit["timings_ms"] and "cloud_request" in audit["timings_ms"]
    assert audit["capture_timings_ms"] == {"start_request": 20}


@pytest.mark.parametrize("field,value", [("trained_speech_vad", False),
                                        ("stream_matches_saved_capture", False),
                                        ("speech_classifier", "energy_rms_baseline_v1")])
def test_incomplete_vad_provenance_cannot_fall_back_to_energy_and_upload(tmp_path, field, value):
    bridge = VadFakeBridge([trigger()], [])
    record = bridge.record

    def invalid(directory, seconds):
        capture = record(directory, seconds)
        capture[field] = value
        return capture

    bridge.record = invalid
    assert wake.run_sessions(bridge, lambda pcm: pytest.fail("invalid capture uploaded"),
                             tmp_path, say=lambda t: None) == 2
    audit = audits(tmp_path)[0]
    assert audit["error_code"] == "invalid_vad_capture_metadata" and not audit["cloud_attempted"]


def test_playback_failure_preserves_cloud_answer_without_repeating_request(tmp_path):
    bridge = FakeBridge([trigger(), trigger()], [])

    def fail(*args):
        raise wake.WakeError("alsa_playback_failed")

    bridge.play = fail
    assert wake.run_sessions(bridge, lambda pcm: result(), tmp_path, say=lambda t: None) == 2
    audit = audits(tmp_path)[0]
    assert audit["cloud_completed"] is True and audit["reply_text"] == "你好"
    assert audit["status"] == "error" and bridge.records == 1


def test_saved_config_is_required_without_interactive_fallback(tmp_path, monkeypatch):
    monkeypatch.setattr(omni, "credentials_file", lambda: tmp_path / "missing.json")
    monkeypatch.delenv("DASHSCOPE_WORKSPACE_ID", raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    monkeypatch.setattr("builtins.input", lambda *a: pytest.fail("prompted"))
    with pytest.raises(omni.ProbeError, match="saved_credentials_missing_run_setup"):
        omni.resolve_credentials(allow_prompt=False)


class FakeNode:
    def __init__(self):
        self.callback = None
        self.destroyed = 0

    def create_subscription(self, msg_type, topic, callback, qos):
        assert topic == "/audio_probe/awake_flag"
        self.callback = callback
        return "subscription"

    def destroy_subscription(self, sub):
        assert sub == "subscription"
        self.callback = None
        self.destroyed += 1


def test_ros_wake_subscription_is_destroyed_before_capture_or_playback():
    bridge = object.__new__(wake.RosMicBridge)
    bridge.node = FakeNode()
    bridge.Int8 = object
    messages = iter([0, 1])
    bridge.ros = SimpleNamespace(ok=lambda: True, spin_once=lambda node, **kw: node.callback(
        SimpleNamespace(data=next(messages))))
    assert bridge.wait_for_wake(5)["data"] == 1
    assert bridge.node.callback is None and bridge.node.destroyed == 1


def test_wake_subscription_is_destroyed_on_keyboard_interrupt():
    bridge = object.__new__(wake.RosMicBridge)
    bridge.node, bridge.Int8 = FakeNode(), object

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt

    bridge.ros = SimpleNamespace(ok=lambda: True, spin_once=interrupt)
    with pytest.raises(KeyboardInterrupt):
        bridge.wait_for_wake(5)
    assert bridge.node.callback is None and bridge.node.destroyed == 1


def test_idle_inspection_poll_unsubscribes_wake_before_dispatching_hardware():
    bridge = object.__new__(wake.RosMicBridge)
    bridge.node, bridge.Int8 = FakeNode(), object
    bridge.ros = SimpleNamespace(ok=lambda: True, spin_once=lambda *a, **kw: pytest.fail("unneeded spin"))
    control = {"source": "inspection_request", "request_id": "one"}
    assert bridge.wait_for_wake(None, idle_poll=lambda: control, accept_wake=lambda: False) == control
    assert bridge.node.callback is None and bridge.node.destroyed == 1


def test_failed_start_still_attempts_explicit_stop(tmp_path):
    bridge = object.__new__(wake.RosMicBridge)
    bridge.capture_root, bridge.recording = tmp_path, False
    bridge.ros = SimpleNamespace(ok=lambda: True)
    calls = []

    def call(mode, seconds):
        calls.append((mode, seconds))
        if mode == 1:
            raise wake.WakeError("mic_audio_service_timeout")

    bridge.call_audio = call
    with pytest.raises(wake.WakeError, match="mic_audio_service_timeout"):
        bridge.record(tmp_path, 8)
    assert calls == [(1, 8), (0, 0)] and bridge.recording is False


def test_no_new_capture_cannot_fall_back_to_previous_file(tmp_path, monkeypatch):
    (tmp_path / "origin_previous.pcm").write_bytes(b"old recording")
    bridge = object.__new__(wake.RosMicBridge)
    bridge.capture_root, bridge.recording = tmp_path, False
    bridge.ros = SimpleNamespace(ok=lambda: True)
    bridge.call_audio = lambda mode, seconds: None
    bridge.play = lambda *args: None
    bridge.tone_path = tmp_path / "unused.wav"
    ticks = iter([0, 100])
    monkeypatch.setattr(wake.time, "monotonic", lambda: next(ticks))
    with pytest.raises(wake.WakeError, match="no_unique_fresh_capture"):
        bridge.record(tmp_path, 8)
    assert not (tmp_path / "audio.wav").exists()
