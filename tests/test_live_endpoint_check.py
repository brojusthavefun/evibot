"""Streaming stop/integrity checks using a fake ROS transport, never real hardware."""

import hashlib
import struct
import sys
from types import SimpleNamespace

import pytest

from scripts.audio_debug import live_endpoint_check as live
from scripts.audio_debug.wake_assistant import WakeError
from src.robotclaw.speech_endpoint import EnergyClassifier


def signal(ms, level=0):
    return struct.pack("<8h", level, 0, 0, 0, 0, 0, 0, 0) * (ms*16)


def fake_bridge(tmp_path, monkeypatch, raw, publisher_count=1):
    monkeypatch.setitem(sys.modules, "std_msgs.msg", SimpleNamespace(UInt8MultiArray=object))
    monkeypatch.setitem(sys.modules, "rclpy.qos", SimpleNamespace(
        QoSProfile=lambda **kw: kw, ReliabilityPolicy=SimpleNamespace(RELIABLE=1),
        DurabilityPolicy=SimpleNamespace(VOLATILE=0)))
    clock = [10.0]
    monkeypatch.setattr(live.time, "monotonic", lambda: clock[0])
    bridge = object.__new__(live.EndpointBridge)
    bridge.capture_root, bridge.recording = tmp_path, False
    bridge.tone_path = tmp_path/"unused.wav"
    bridge.play = lambda *args: None
    callbacks, calls, delivered = [], [], bytearray()
    chunks = iter(raw[i:i+2048] for i in range(0, len(raw), 2048))
    destroyed = []
    bridge.node = SimpleNamespace(
        create_subscription=lambda msg, topic, cb, qos: callbacks.append(cb) or "sub",
        destroy_subscription=lambda sub: destroyed.append(sub),
        count_publishers=lambda topic: publisher_count)

    def spin(node, timeout_sec):
        chunk = next(chunks, b"") if bridge.recording else b""
        clock[0] += len(chunk)/256000 if chunk else timeout_sec
        if chunk:
            delivered.extend(chunk)
            callbacks[0](SimpleNamespace(data=chunk))

    bridge.ros = SimpleNamespace(ok=lambda: True, spin_once=spin)

    def call(mode, seconds, **kwargs):
        calls.append((mode, seconds))
        if mode == 0:
            (tmp_path/"origin_new.pcm").write_bytes(delivered)

    bridge.call_audio = call
    directory = tmp_path/"turn"
    directory.mkdir()
    return bridge, directory, calls, destroyed


@pytest.mark.parametrize("cancel", [False, True])
def test_inquiry_deadline_or_cancel_stops_owned_capture_and_destroys_subscription(tmp_path, monkeypatch, cancel):
    import threading
    event = threading.Event()
    bridge, folder, calls, destroyed = fake_bridge(tmp_path, monkeypatch, signal(15000, 1000))
    bridge.play_inquiry = lambda *args: None
    original_spin = bridge.ros.spin_once

    def spin(*a, **kw):
        original_spin(*a, **kw)
        if cancel and live.time.monotonic() > 11:
            event.set()

    bridge.ros.spin_once = spin
    with pytest.raises(WakeError, match="inquiry_cancelled" if cancel else "inquiry_deadline_exceeded"):
        bridge.record_dynamic(folder, inquiry_deadline=15, cancel_event=event)
    assert calls == [(1, 20), (0, 0)] and not bridge.recording and destroyed == ["sub"]


def test_live_endpoint_stops_before_fixed_window_and_compares_entire_stream(tmp_path, monkeypatch):
    raw = signal(500) + signal(600, 1000) + signal(1200) + signal(5000, 1000)
    bridge, directory, calls, destroyed = fake_bridge(tmp_path, monkeypatch, raw)
    result = bridge.record_dynamic(directory)
    assert calls == [(1, 20), (0, 0)] and not bridge.recording and destroyed == ["sub"]
    assert result["endpoint"]["reason"] == "end_silence"
    assert 2.3 <= result["raw"]["duration_s"] < 2.4
    assert result["stream_matches_saved_capture"]
    assert result["raw"]["sha256"] == hashlib.sha256((directory/"source.pcm").read_bytes()).hexdigest()


def test_stalled_stream_still_sends_stop_and_destroys_subscription(tmp_path, monkeypatch):
    bridge, directory, calls, destroyed = fake_bridge(tmp_path, monkeypatch, signal(500))
    with pytest.raises(WakeError, match="live_audio_stream_stalled"):
        bridge.record_dynamic(directory)
    assert calls == [(1, 20), (0, 0)] and not bridge.recording and destroyed == ["sub"]
    assert bridge.endpoint_diagnostics["stream_bytes"] == len(signal(500))


def test_zero_pcm_preserves_stall_when_stop_rejects_empty_buffer(tmp_path, monkeypatch):
    bridge, directory, calls, destroyed = fake_bridge(tmp_path, monkeypatch, b"")
    original_call = bridge.call_audio

    def reject_stop(mode, seconds, **kwargs):
        original_call(mode, seconds, **kwargs)
        if mode == 0:
            raise WakeError("mic_audio_service_rejected")

    bridge.call_audio = reject_stop
    with pytest.raises(WakeError, match="^live_audio_stream_stalled$") as caught:
        bridge.record_dynamic(directory)
    assert calls == [(1, 20), (0, 0)] and destroyed == ["sub"]
    assert bridge.recording  # Rejected STOP is not evidence that capture is safe to reuse.
    diagnostics = caught.value.capture_diagnostics
    assert diagnostics["stream_bytes"] == 0
    assert diagnostics["stop"]["service_succeeded"] is False
    assert diagnostics["stop"]["error_code"] == "mic_audio_service_rejected"
    assert not list(directory.glob("*.wav"))


def test_stop_failure_without_capture_error_still_aborts_capture(tmp_path, monkeypatch):
    raw = signal(500) + signal(600, 1000) + signal(1200)
    bridge, directory, calls, destroyed = fake_bridge(tmp_path, monkeypatch, raw)
    original_call = bridge.call_audio

    def reject_stop(mode, seconds, **kwargs):
        original_call(mode, seconds, **kwargs)
        if mode == 0:
            raise WakeError("mic_audio_service_timeout")

    bridge.call_audio = reject_stop
    with pytest.raises(WakeError, match="^mic_audio_service_timeout$") as caught:
        bridge.record_dynamic(directory)
    assert bridge.recording and destroyed == ["sub"]
    assert caught.value.capture_diagnostics["stop"]["service_succeeded"] is False
    assert not list(directory.glob("*.wav"))


def test_missing_stream_publisher_does_not_start_recording(tmp_path, monkeypatch):
    bridge, directory, calls, destroyed = fake_bridge(tmp_path, monkeypatch, b"", publisher_count=0)
    with pytest.raises(WakeError, match="live_audio_publisher_unavailable"):
        bridge.record_dynamic(directory)
    assert calls == [] and destroyed == ["sub"]


@pytest.mark.parametrize("count,digest", [(100, "correct"), (200, "wrong")])
def test_missing_or_changed_stream_bytes_cannot_be_declared_valid(count, digest):
    converted = SimpleNamespace(raw={"bytes": 200, "sha256": "correct", "duration_s": 2})
    with pytest.raises(WakeError, match="live_stream_does_not_match_saved_capture"):
        live.verify_stream_capture(converted, count, digest, {"decision_audio_ms": 2000})


def test_wake_adapter_keeps_capture_timings_separate_from_controller_timings(tmp_path):
    bridge = object.__new__(live.EndpointBridge)
    bridge.speech_classifier = SimpleNamespace(name="silero_v6.2_onnx_cpu")
    bridge.record_dynamic = lambda directory: {
        "raw": {}, "audio": {}, "playback_audio": {},
        "endpoint": {"reason": "end_silence", "speech_confirmed": True},
        "classifier": "silero_v6.2_onnx_cpu", "stream_matches_saved_capture": True,
        "stream_bytes": 100, "stream_sha256": "fixture", "vad_statistics": {},
        "timings_ms": {"start_request": 20}}
    result = bridge.record(tmp_path, 8)
    assert result["capture_mode"] == "local_vad" and result["trained_speech_vad"]
    assert result["capture_timings_ms"] == {"start_request": 20} and "timings_ms" not in result


def test_wake_adapter_requires_trained_vad_and_cannot_use_energy_fallback(tmp_path):
    bridge = object.__new__(live.EndpointBridge)
    bridge.speech_classifier = EnergyClassifier()
    with pytest.raises(WakeError, match="trained_vad_required_for_wake_chat"):
        bridge.record(tmp_path, 8)


def test_each_dynamic_capture_resets_classifier_even_when_model_is_shared(tmp_path, monkeypatch):
    class SharedClassifier(EnergyClassifier):
        resets = 0

        def reset(self):
            self.resets += 1

    classifier = SharedClassifier()
    raw = signal(500) + signal(600, 1000) + signal(1200)
    for turn in ("a", "b"):
        folder = tmp_path/turn
        folder.mkdir()
        bridge, directory, _, _ = fake_bridge(folder, monkeypatch, raw)
        bridge.speech_classifier = classifier
        assert bridge.record_dynamic(directory)["endpoint"]["reason"] == "end_silence"
    assert classifier.resets == 2
