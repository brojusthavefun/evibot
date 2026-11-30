"""Lifecycle and ownership tests; no real audio/ROS hardware is started."""
import importlib.util
import contextlib
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("start_demo", ROOT / "scripts/start_demo.py")
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


def args(tmp_path, *extra):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    return demo.parser().parse_args(["--runtime-dir", str(tmp_path), "--port", str(port), *extra])


class Child:
    pid = 999999999
    returncode = None
    def poll(self):
        return self.returncode


def stub_spawn(session):
    names = []
    def spawn(command, name):
        names.append(name)
        (session.folder / (name + ".log")).write_text("", encoding="utf-8")
        session.audit[name].update(owned=True, pid=Child.pid)
        return Child()
    session.spawn = spawn
    return names


def test_default_is_fake_and_managed_arguments_cannot_be_overridden(tmp_path):
    config = args(tmp_path)
    backend, voice = demo.commands(config)
    assert "--fake" in backend and "--voice-port" not in backend and voice is None
    assert "--item-id" not in backend
    for value in ["--fake", "--host=0.0.0.0", "--voice-port", "--port=8000"]:
        config.backend_args = [value]
        with pytest.raises(ValueError):
            demo.commands(config)


def test_fake_mode_never_even_queries_voice_or_service(tmp_path):
    def forbidden():
        pytest.fail("hardware voice must not be inspected or started in fake mode")
    session = demo.DemoSession(args(tmp_path), status=forbidden, service=forbidden)
    names = stub_spawn(session)
    session.start()
    assert names == ["backend"]
    assert session.audit["voice"]["state"] == "disabled_simulated_mode"


@pytest.mark.parametrize("ipc,active", [("idle", False), ("inspection", False), ("unavailable", True)])
def test_existing_voice_is_reused_and_not_owned(tmp_path, ipc, active):
    session = demo.DemoSession(args(tmp_path, "--real"), status=lambda: ipc, service=lambda: active)
    names = stub_spawn(session)
    session.start()
    assert names == ["backend"] and session.voice is None
    assert session.audit["voice"]["reused"] and not session.audit["voice"]["owned"]


def test_unconfigured_or_invalid_voice_does_not_prevent_backend(tmp_path):
    config = args(tmp_path, "--real")
    config.voice_entry = config.voice_release = config.voice_overlay = config.voice_assets = tmp_path / "missing"
    session = demo.DemoSession(config, status=lambda: "unavailable", service=lambda: False)
    names = stub_spawn(session)
    session.start()
    assert names == ["backend"]
    assert session.audit["voice"]["state"] == "failed"
    assert session.audit["voice"]["error"].startswith("voice_path_not_found:")


def test_occupied_port_is_rejected_without_any_spawn_or_stop(tmp_path):
    config = args(tmp_path)
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", config.port)); listener.listen()
        session = demo.DemoSession(config)
        names = stub_spawn(session)
        with pytest.raises(RuntimeError, match="control_port_already_in_use"):
            session.start()
        assert not names and not session.backend_confirmed


def test_external_health_is_not_queried_before_owned_bind_marker(tmp_path):
    calls = []
    session = demo.DemoSession(args(tmp_path), request=lambda *a: calls.append(a))
    stub_spawn(session)
    session.start()
    assert session.tick()
    assert not calls and not session.backend_confirmed and not session.audit["backend"]["ready"]


def test_stop_requires_latch_and_stopped_state_not_http_ok():
    events = iter([{"ok": True}, {"state": "stopping", "stop_latched": True}])
    result = demo.stop_controller("http://localhost", timeout=0, request=lambda *a: next(events))
    assert not result["confirmed"]
    events = iter([{"ok": True}, {"state": "stopped", "stop_latched": True}])
    result = demo.stop_controller("http://localhost", request=lambda *a: next(events))
    assert result["confirmed"] and result["physical_stop_verified"] is False


def test_unconfirmed_or_failed_backend_never_sends_stop_and_voice_cleanup_still_runs(tmp_path, monkeypatch):
    calls, cleaned = [], []
    session = demo.DemoSession(args(tmp_path), request=lambda *a: calls.append(a))
    session.backend, session.voice = Child(), Child()
    def cleanup(process):
        cleaned.append(process)
        if process is session.backend:
            raise OSError("injected cleanup error")
    monkeypatch.setattr(demo, "terminate_owned", cleanup)
    session.close()
    assert not calls and cleaned == [session.backend, session.voice]
    assert session.audit["cleanup_errors"] == ["OSError"]


def test_duplicate_launcher_lock_is_rejected_and_released(tmp_path):
    with demo.demo_lock(tmp_path / "lock"):
        with pytest.raises(RuntimeError, match="another_demo_launcher"):
            with demo.demo_lock(tmp_path / "lock"):
                pytest.fail("second owner entered")
    with demo.demo_lock(tmp_path / "lock"):
        pass


@pytest.mark.parametrize("confirmed,expected", [(True, 0), (False, 2)])
def test_main_cleans_up_while_lock_is_held_and_stop_failure_is_nonzero(tmp_path, monkeypatch, confirmed, expected):
    held = []
    @contextlib.contextmanager
    def lock(_path):
        held.append(True)
        try:
            yield
        finally:
            held.pop()
    class Session:
        def __init__(self, args):
            import threading
            self.quit = threading.Event(); self.quit.set()
            self.audit = {}
        def start(self):
            pass
        def close(self):
            assert held == [True]
            self.audit["stop"] = {"confirmed": confirmed}
    monkeypatch.setattr(demo, "demo_lock", lock)
    monkeypatch.setattr(demo, "DemoSession", Session)
    monkeypatch.setattr(demo.signal, "signal", lambda *a: None)
    assert demo.main(["--runtime-dir", str(tmp_path)]) == expected
    assert not held


@pytest.mark.skipif(os.name != "posix", reason="POSIX process groups are checked on robot/Linux")
def test_exited_group_leader_does_not_skip_surviving_children(monkeypatch):
    calls = []
    class Exited:
        pid = 12345
        def poll(self):
            return 0
    def killpg(pid, sig):
        calls.append((pid, sig))
        if sig == 0:
            raise ProcessLookupError()
    monkeypatch.setattr(demo.os, "killpg", killpg)
    demo.terminate_owned(Exited())
    assert calls[0] == (12345, demo.signal.SIGTERM)


def test_real_fake_backend_starts_idle_and_stop_is_confirmed(tmp_path):
    session = demo.DemoSession(args(tmp_path))
    try:
        session.start()
        deadline = time.monotonic() + 15
        while not session.audit["backend"]["ready"] and time.monotonic() < deadline:
            assert session.tick()
            time.sleep(0.1)
        assert session.audit["backend"]["ready"], (session.folder / "backend.log").read_text()
        status = demo.http_json(session.url + "/api/status")
        assert status["state"] == "idle" and status["active_run"] is None
    finally:
        session.close()
    assert session.audit["stop"]["confirmed"]
    assert session.backend.poll() is not None
    assert json.loads((session.folder / "runtime.json").read_text())["task_auto_started"] is False
