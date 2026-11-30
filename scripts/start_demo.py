#!/usr/bin/env python3
"""Launch the existing EviBot control UI and optional cloud voice owner.

Default mode is simulated and never opens audio hardware. No task starts on launch.
"""
import argparse
import contextlib
import json
import math
import os
from pathlib import Path
import signal
import socket
import subprocess
import sys
import threading
import time
from urllib.request import Request, build_opener, ProxyHandler
import uuid

ROOT = Path(__file__).resolve().parents[1]


def http_json(url, payload=None, timeout=2):
    data = None if payload is None else json.dumps(payload).encode()
    req = Request(url, data=data, headers={"Content-Type": "application/json"})
    # Robot loopback must not depend on proxy or external network settings.
    with build_opener(ProxyHandler({})).open(req, timeout=timeout) as response:
        return json.load(response)


def stop_controller(url, *, timeout=5, request=http_json):
    """Confirm software stop latch/state, never claim physical braking verified."""
    try:
        result = request(url + "/api/stop", {"reason": "demo_launcher_exit"})
        if result.get("ok") is not True:
            return {"confirmed": False, "error": "controller_stop_rejected"}
        until = time.monotonic() + timeout
        while True:
            state = request(url + "/api/status")
            if state.get("state") == "stopped" and state.get("stop_latched") is True:
                return {"confirmed": True, "scope": "controller_state_only", "physical_stop_verified": False}
            if time.monotonic() >= until:
                return {"confirmed": False, "error": "controller_stop_not_confirmed", "state": state.get("state")}
            time.sleep(0.05)
    except Exception as exc:
        return {"confirmed": False, "error": "controller_stop_unavailable", "detail": type(exc).__name__}


@contextlib.contextmanager
def demo_lock(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    stream = path.open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            stream.seek(0)
            if not stream.read(1):
                stream.write(b"0"); stream.flush()
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        stream.close()
        raise RuntimeError("another_demo_launcher_owns_runtime") from None
    try:
        yield
    finally:
        stream.close()  # Kernel releases only this process's lock.


def terminate_owned(process):
    if process is None:
        return
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        until = time.monotonic() + 3
        while time.monotonic() < until:
            process.poll()  # Reap the group leader before checking surviving descendants.
            try:
                os.killpg(process.pid, 0)
            except ProcessLookupError:
                return
            time.sleep(0.05)
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait(timeout=2)
        return
    else:
        if process.poll() is not None:
            return
        process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        if os.name == "posix":
            os.killpg(process.pid, signal.SIGKILL)
        else:
            process.kill()
        process.wait(timeout=2)


def voice_status():
    if not sys.platform.startswith("linux"):
        return "unavailable"
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from src.robotclaw.voice_inquiry_ipc import LocalVoiceInquiryPort
    return LocalVoiceInquiryPort().status()


def active_voice_service():
    if not sys.platform.startswith("linux"):
        return False
    try:
        result = subprocess.run(["systemctl", "--user", "is-active", "evibot-voice"],
                                capture_output=True, text=True, timeout=2)
        return result.stdout.strip() in {"active", "activating", "reloading"}
    except (OSError, subprocess.TimeoutExpired):
        return False


def commands(args):
    extra = list(args.backend_args)
    if extra[:1] == ["--"]:
        extra = extra[1:]
    managed = {"--host", "--port", "--fake", "--voice-port"}
    if any(part.split("=", 1)[0] in managed for part in extra):
        raise ValueError("backend_host_port_mode_voice_are_managed_by_launcher")
    backend = [args.python, "-u", str(ROOT / "scripts/evibot_control_server.py"),
               "--host", args.host, "--port", str(args.port)]
    backend += ["--voice-port", "local_ipc"] if args.real else ["--fake"]
    backend += extra
    voice = None
    if args.real and all((args.voice_entry, args.voice_release, args.voice_overlay, args.voice_assets)):
        voice = ["/bin/bash", str(args.voice_entry), str(args.voice_release),
                 str(args.voice_overlay), str(args.voice_assets)]
    return backend, voice


class DemoSession:
    def __init__(self, args, *, request=http_json, status=voice_status, service=active_voice_service):
        self.args, self.request, self.status, self.service = args, request, status, service
        self.backend = self.voice = None
        self.backend_confirmed = False
        self.files = []
        self.quit = threading.Event()
        self.url = f"http://127.0.0.1:{args.port}"
        self.folder = args.runtime_dir / (time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:8])
        self.folder.mkdir(parents=True, exist_ok=False)
        self.audit = {"schema_version": "evibot-demo-runtime-v1", "mode": "real_cloud" if args.real else "simulated",
                      "task_auto_started": False, "backend": {"owned": False, "ready": False},
                      "voice": {"owned": False, "reused": False, "ipc_ready": False}, "started_at": time.time()}

    def save(self):
        temp = self.folder / "runtime.json.tmp"
        temp.write_text(json.dumps(self.audit, ensure_ascii=False, indent=2), encoding="utf-8")
        temp.replace(self.folder / "runtime.json")

    def spawn(self, command, name):
        log = (self.folder / (name + ".log")).open("xb")
        self.files.append(log)
        child = subprocess.Popen(command, cwd=str(ROOT), stdout=log, stderr=subprocess.STDOUT,
                                 start_new_session=(os.name == "posix"))
        self.audit[name].update(owned=True, pid=child.pid)
        return child

    def start(self):
        backend_cmd, voice_cmd = commands(self.args)
        # Refuse an occupied control port: do not attach to or stop someone else's task.
        with socket.socket() as probe:
            probe.settimeout(0.3)
            if probe.connect_ex(("127.0.0.1", self.args.port)) == 0:
                raise RuntimeError("control_port_already_in_use")
        self.backend = self.spawn(backend_cmd, "backend")
        if not self.args.real:
            self.audit["voice"].update(state="disabled_simulated_mode", cloud_attempted=False)
        else:
            state = self.status()
            if state != "unavailable" or self.service():
                self.audit["voice"].update(reused=True, state=state)
            elif voice_cmd:
                try:
                    for path in (self.args.voice_entry, self.args.voice_release, self.args.voice_overlay, self.args.voice_assets):
                        if not path.exists():
                            raise ValueError("voice_path_not_found:" + str(path))
                    self.voice = self.spawn(voice_cmd, "voice")
                    self.audit["voice"]["state"] = "starting"
                except (OSError, ValueError) as exc:
                    self.audit["voice"].update(state="failed", error=str(exc))
            else:
                self.audit["voice"].update(state="failed", error="voice_paths_not_configured")
        self.save()

    def tick(self):
        if self.backend.poll() is not None:
            self.audit["backend"].update(ready=False, state="failed", exit_code=self.backend.returncode)
            self.save()
            return False
        try:
            # Only our child writes this private log. The marker follows its own
            # successful HTTP bind, so a competing process's API is never adopted.
            marker = f"[ControlServer] listening on http://{self.args.host}:{self.args.port} "
            if marker not in (self.folder / "backend.log").read_text(encoding="utf-8", errors="replace"):
                raise RuntimeError("owned_backend_not_bound_yet")
            self.backend_confirmed = True
            health = self.request(self.url + "/api/health")
            self.audit["backend"].update(ready=health.get("ok") is True, state="running")
        except Exception:
            self.audit["backend"].update(ready=False, state="starting")
        if self.args.real:
            state = self.status()
            self.audit["voice"].update(ipc_ready=state != "unavailable", ipc_state=state,
                                       cloud_connectivity_verified=False, pcm_capture_verified=False)
            if self.voice is not None and self.voice.poll() is not None:
                self.audit["voice"].update(state="failed", exit_code=self.voice.returncode)
            elif state != "unavailable":
                self.audit["voice"]["state"] = "ipc_ready"
        self.save()
        return True

    def close(self):
        try:
            if self.backend_confirmed and self.backend is not None and self.backend.poll() is None:
                self.audit["stop"] = stop_controller(self.url, timeout=self.args.stop_timeout, request=self.request)
                if not self.audit["stop"]["confirmed"]:
                    print("停止未确认，请使用现场停止手段核查；详见 runtime.json。", file=sys.stderr)
            for process in (self.backend, self.voice):
                try:
                    terminate_owned(process)
                except (OSError, subprocess.TimeoutExpired) as exc:
                    self.audit.setdefault("cleanup_errors", []).append(type(exc).__name__)
        finally:
            for stream in self.files:
                stream.close()
            self.audit["finished_at"] = time.time()
            self.save()


def parser():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--real", action="store_true", help="Explicitly enable real backend and cloud voice hardware")
    cli.add_argument("--host", choices=["127.0.0.1", "0.0.0.0"], default="127.0.0.1")
    cli.add_argument("--port", type=int, default=8088)
    cli.add_argument("--python", default=sys.executable)
    cli.add_argument("--runtime-dir", type=Path, default=ROOT / "results/demo-runtime")
    cli.add_argument("--voice-entry", type=Path, help="Existing deployed start_voice_service.sh")
    cli.add_argument("--voice-release", type=Path)
    cli.add_argument("--voice-overlay", type=Path)
    cli.add_argument("--voice-assets", type=Path)
    cli.add_argument("--startup-timeout", type=float, default=20)
    cli.add_argument("--stop-timeout", type=float, default=5)
    cli.add_argument("backend_args", nargs=argparse.REMAINDER)
    return cli


def main(argv=None):
    args = parser().parse_args(argv)
    if (not 1 <= args.port <= 65535 or not math.isfinite(args.startup_timeout)
            or not math.isfinite(args.stop_timeout) or args.startup_timeout <= 0 or args.stop_timeout < 0):
        raise SystemExit("invalid_demo_port_or_timeout")
    if args.real and not sys.platform.startswith("linux"):
        raise SystemExit("real_demo_requires_robot_linux")
    session = None
    try:
        with demo_lock(args.runtime_dir / "launcher.lock"):
            session = DemoSession(args)
            for signum in (signal.SIGINT, signal.SIGTERM):
                signal.signal(signum, lambda *_: session.quit.set())
            try:
                session.start()
                deadline = time.monotonic() + args.startup_timeout
                announced = False
                while not session.quit.is_set():
                    if not session.tick():
                        return 2
                    if session.audit["backend"]["ready"]:
                        if not announced:
                            print(f"EviBot 演示已待命：{session.url}/?demo_mode={session.audit['mode']}；未启动巡检。", flush=True)
                            print(f"运行证据：{session.folder}", flush=True)
                            announced = True
                    elif not announced and time.monotonic() >= deadline:
                        raise RuntimeError("control_backend_startup_timeout")
                    session.quit.wait(1)
            finally:
                session.close()
            return 0 if session.audit.get("stop", {}).get("confirmed") and not session.audit.get("cleanup_errors") else 2
    except (OSError, RuntimeError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
