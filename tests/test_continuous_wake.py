"""Continuous idle and failure recovery. No ROS, cloud, devices or real waits."""

from types import SimpleNamespace

import pytest

from scripts.audio_debug import wake_assistant as wake
from scripts.audio_debug import mic_bridge
from test_wake_assistant import FakeNode, VadFakeBridge, audits, result, trigger


class ContinuousBridge(VadFakeBridge):
    def wait_for_wake(self, timeout):
        assert timeout is None
        try:
            return super().wait_for_wake(timeout)
        except StopIteration:
            raise KeyboardInterrupt


def stop_after_triggers(bridge):
    wait = bridge.wait_for_wake

    def poll(timeout):
        value = wait(timeout)
        if value is None:
            raise KeyboardInterrupt
        return value

    bridge.wait_for_wake = poll
    return bridge


def test_continuous_mode_handles_more_than_three_fresh_wakes(tmp_path):
    events, uploaded = [], []
    bridge = stop_after_triggers(ContinuousBridge([trigger()]*5, events))

    def answer(pcm):
        uploaded.append(pcm)
        return result()

    with pytest.raises(KeyboardInterrupt):
        wake.run_sessions(bridge, answer, tmp_path, continuous=True, say=lambda t: None)
    assert bridge.records == len(uploaded) == 5 and len(set(uploaded)) == 5
    assert events.count("wait") == 6
    assert all(a["controller_mode"] == "continuous" for a in audits(tmp_path))


def test_continuous_no_speech_rearms_without_cloud(tmp_path):
    bridge = stop_after_triggers(ContinuousBridge([trigger()]*4, [], speech=False))
    with pytest.raises(KeyboardInterrupt):
        wake.run_sessions(bridge, lambda pcm: pytest.fail("silence uploaded"), tmp_path,
                          continuous=True, say=lambda t: None)
    assert len(audits(tmp_path)) == 4
    assert all(a["status"] == "skipped_no_speech" and not a["cloud_attempted"] for a in audits(tmp_path))


@pytest.mark.parametrize("code", ["request_timeout", "connection_or_protocol_failed", "rate_limited", "camera_tool_failed"])
def test_transient_cloud_failure_waits_for_a_new_wake_and_never_replays_audio(tmp_path, code):
    bridge = stop_after_triggers(ContinuousBridge([trigger(), trigger()], []))
    uploaded = []

    def answer(pcm):
        uploaded.append(pcm)
        if len(uploaded) == 1:
            raise wake.omni.ProbeError(code)
        return result()

    with pytest.raises(KeyboardInterrupt):
        wake.run_sessions(bridge, answer, tmp_path, continuous=True, say=lambda t: None)
    assert len(uploaded) == 2 and uploaded[0] != uploaded[1]
    first, second = sorted(audits(tmp_path), key=lambda a: a["turn"])
    assert first["error_code"] == code and first["recovery_action"] == "await_new_wake"
    assert not first["cloud_completed"] and second["cloud_completed"]


def test_authentication_failure_is_not_hidden_by_continuous_mode(tmp_path):
    bridge = ContinuousBridge([trigger(), trigger()], [])
    attempts = []

    def fail(pcm):
        attempts.append(1)
        raise wake.omni.ProbeError("authentication_failed")

    assert wake.run_sessions(bridge, fail, tmp_path, continuous=True, say=lambda t: None) == 2
    assert len(attempts) == 1 and bridge.records == 1
    assert audits(tmp_path)[0]["recovery_action"] == "exit"


def test_reply_playback_failure_preserves_answer_and_rearms_without_replaying_it(tmp_path):
    events = []
    bridge = stop_after_triggers(ContinuousBridge([trigger(), trigger()], events))
    play = bridge.play
    calls = []

    def flaky_play(*args):
        calls.append(1)
        if len(calls) == 1:
            raise wake.WakeError("alsa_playback_failed")
        play(*args)

    bridge.play = flaky_play
    with pytest.raises(KeyboardInterrupt):
        wake.run_sessions(bridge, lambda pcm: result(), tmp_path, continuous=True, say=lambda t: None)
    first, second = sorted(audits(tmp_path), key=lambda a: a["turn"])
    assert first["cloud_completed"] and first["reply_text"] == "你好"
    assert first["playback_status"] == "command_failed"
    assert first["recovery_action"] == "await_new_wake"
    assert second["playback_status"] == "command_succeeded" and len(calls) == 2


def test_integrity_error_is_fatal_even_in_continuous_mode(tmp_path):
    bridge = ContinuousBridge([trigger(), trigger()], [], change_hash=True)
    assert wake.run_sessions(bridge, lambda pcm: pytest.fail("changed data uploaded"), tmp_path,
                             continuous=True, say=lambda t: None) == 2
    assert bridge.records == 1 and not audits(tmp_path)[0]["cloud_attempted"]


def test_cancel_during_capture_does_not_recover_or_call_cloud(tmp_path):
    bridge = ContinuousBridge([trigger(), trigger()], [])
    bridge.record = lambda *args: (_ for _ in ()).throw(KeyboardInterrupt())
    assert wake.run_sessions(bridge, lambda pcm: pytest.fail("cancelled audio uploaded"), tmp_path,
                             continuous=True, say=lambda t: None) == 130
    assert audits(tmp_path)[0]["error_code"] == "cancelled"


def test_stopped_monitor_cannot_spin_or_invent_a_wake(tmp_path):
    bridge = ContinuousBridge([None], [])
    with pytest.raises(wake.WakeError, match="wake_monitor_stopped"):
        wake.run_sessions(bridge, lambda pcm: pytest.fail("no wake"), tmp_path,
                          continuous=True, say=lambda t: None)
    assert not (tmp_path/"turns").exists()


def ros_bridge(monkeypatch, after_s=75, alive=True):
    bridge = object.__new__(wake.RosMicBridge)
    bridge.node, bridge.Int8 = FakeNode(), object
    clock = [0.0]
    monkeypatch.setattr(mic_bridge.time, "monotonic", lambda: clock[0])
    bridge.node.count_publishers = lambda topic: 1 if alive else 0
    bridge.client = SimpleNamespace(service_is_ready=lambda: alive)

    def spin(node, **kwargs):
        clock[0] += 1
        if clock[0] >= after_s:
            node.callback(SimpleNamespace(data=1))

    bridge.ros = SimpleNamespace(ok=lambda: True, spin_once=spin)
    return bridge, clock


def test_one_subscription_still_receives_wake_after_seventy_five_seconds(monkeypatch):
    bridge, clock = ros_bridge(monkeypatch)
    assert bridge.wait_for_wake(None)["data"] == 1 and clock[0] == 75
    assert bridge.node.destroyed == 1 and bridge.node.callback is None


def test_missing_driver_destroys_idle_subscription(monkeypatch):
    bridge, _ = ros_bridge(monkeypatch, alive=False)
    with pytest.raises(wake.WakeError, match="mic_driver_unavailable"):
        bridge.wait_for_wake(None)
    assert bridge.node.destroyed == 1


def test_driver_pid_failure_is_detected_before_ros_graph_expires(monkeypatch):
    bridge, _ = ros_bridge(monkeypatch)
    bridge.driver_pid = 4321

    def missing(pid, signal):
        assert (pid, signal) == (4321, 0)
        raise ProcessLookupError

    monkeypatch.setattr(mic_bridge.os, "kill", missing)
    with pytest.raises(wake.WakeError, match="mic_driver_unavailable"):
        bridge.wait_for_wake(None)
    assert bridge.node.destroyed == 1


def test_continuous_cli_requires_local_vad_before_any_ros_or_credentials(tmp_path):
    with pytest.raises(SystemExit) as e:
        wake.main(["--continuous", "--capture-root", str(tmp_path)])
    assert e.value.code == 2


def test_cli_cancellation_closes_bridge_before_restoring_ros_signal_handlers(tmp_path, monkeypatch):
    from scripts.audio_debug import live_endpoint_check
    from src.robotclaw import silero_vad
    closed = []
    signals = {wake.signal.SIGINT: object(), wake.signal.SIGTERM: object()}
    original = dict(signals)
    monkeypatch.setattr(wake.signal, "getsignal", lambda s: signals[s])
    monkeypatch.setattr(wake.signal, "signal", lambda s, f: signals.__setitem__(s, f))
    monkeypatch.setattr(wake.omni, "resolve_credentials", lambda **kw: ("fixture", "fixture"))
    monkeypatch.setattr(silero_vad, "SileroClassifier", lambda path: object())
    bridge = SimpleNamespace()

    def close():
        # A subsequent wrapper TERM must not interrupt the audio stop cleanup.
        assert signals[wake.signal.SIGINT] is signals[wake.signal.SIGTERM]
        signals[wake.signal.SIGTERM](wake.signal.SIGTERM, None)
        closed.append(True)

    bridge.close = close
    monkeypatch.setattr(live_endpoint_check, "EndpointBridge", lambda path: bridge)

    def interrupt(*args, **kwargs):
        signals[wake.signal.SIGINT](wake.signal.SIGINT, None)

    monkeypatch.setattr(wake, "run_sessions", interrupt)
    assert wake.main(["--continuous", "--vad-model", "fixture.onnx",
                      "--capture-root", str(tmp_path)]) == 130
    assert closed == [True] and signals == original
