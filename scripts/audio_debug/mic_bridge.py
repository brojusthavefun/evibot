"""Shared pure-microphone ROS bridge; ROS imports remain lazy."""

from dataclasses import asdict
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import time
import wave

from src.robotclaw.audio_io import DEFAULT_SPEAKER
from src.robotclaw.raw_audio import import_circle6_raw


class WakeError(RuntimeError):
    """Stable code, safe to include in a local audit."""


class RosMicBridge:
    """Only mic services and wake subscription; no motion publishers or drivers."""

    def __init__(self, capture_root):
        if os.environ.get("ROS_DOMAIN_ID") != "77" or os.environ.get("ROS_LOCALHOST_ONLY") != "1":
            raise WakeError("requires_isolated_ros_domain_77")
        try:
            import rclpy
            from std_msgs.msg import Int8
            from wheeltec_mic_msg.srv import GetAudioData
        except ImportError:
            raise WakeError("source_ros_and_robot_workspace_first") from None
        self.ros = rclpy
        self.Int8 = Int8
        self.GetAudioData = GetAudioData
        self.capture_root = Path(capture_root).resolve()
        self.recording = False
        self.ros.init(args=[])
        self.node = self.ros.create_node("wake_chat_client", namespace="/audio_probe")
        self.client = self.node.create_client(GetAudioData, "/audio_probe/get_audio_data")
        self.tone_path = self.capture_root / "ready-tone.wav"
        tone = b"".join(struct.pack("<hh", v, v) for v in (
            int(2600 * math.sin(2*math.pi*880*i/24000)) for i in range(3600)))
        with wave.open(str(self.tone_path), "wb") as w:
            w.setnchannels(2); w.setsampwidth(2); w.setframerate(24000); w.writeframes(tone)

    def wait_for_wake(self, timeout_s, *, idle_poll=None, accept_wake=None):
        observed = []

        def on_wake(msg):
            if msg.data == 1 and not observed and (accept_wake is None or accept_wake()):
                observed.append({"source": "local_wake", "topic": "/audio_probe/awake_flag",
                                 "data": 1, "observed_at": time.time()})

        # A volatile subscription exists only during idle. Busy-phase wakes are
        # not queued for a later cloud call or replayed after the robot speaks.
        sub = self.node.create_subscription(self.Int8, "/audio_probe/awake_flag", on_wake, 10)
        deadline = None if timeout_s is None else time.monotonic() + timeout_s
        health_check_at = time.monotonic() + 5
        try:
            while self.ros.ok() and not observed and (deadline is None or time.monotonic() < deadline):
                if idle_poll is not None:
                    pending = idle_poll()
                    if pending is not None:
                        return pending
                self.ros.spin_once(self.node, timeout_sec=0.1)
                if deadline is None and time.monotonic() >= health_check_at:
                    driver_pid = getattr(self, "driver_pid", None)
                    if driver_pid is not None:
                        try:
                            os.kill(driver_pid, 0)
                        except OSError:
                            raise WakeError("mic_driver_unavailable") from None
                    if (self.node.count_publishers("/audio_probe/awake_flag") != 1
                            or not self.client.service_is_ready()):
                        raise WakeError("mic_driver_unavailable")
                    health_check_at = time.monotonic() + 5
            return observed[0] if observed else None
        finally:
            self.node.destroy_subscription(sub)

    def call_audio(self, mode, seconds, timeout_s=15):
        deadline = time.monotonic() + timeout_s
        if not self.client.wait_for_service(timeout_sec=min(3, timeout_s)):
            raise WakeError("mic_audio_service_unavailable")
        if time.monotonic() >= deadline:
            raise WakeError("mic_audio_service_timeout")
        request = self.GetAudioData.Request()
        request.mode, request.duration_sec = mode, seconds
        future = self.client.call_async(request)
        while not future.done() and self.ros.ok() and time.monotonic() < deadline:
            self.ros.spin_once(self.node, timeout_sec=0.05)
        if not future.done():
            future.cancel()
            raise WakeError("mic_audio_service_timeout")
        try:
            response = future.result()
        except Exception:
            raise WakeError("mic_audio_service_failed") from None
        if response is None or not response.success:
            raise WakeError("mic_audio_service_rejected")

    def stop_capture(self, *, primary_error=None, timeout_s=None):
        """Keep the capture error while separately auditing an unconfirmed STOP.

        A rejected save of an empty buffer does not prove that the hardware is
        stopped. Leave recording set until a service call explicitly succeeds.
        """
        diagnostic = {"attempted": False, "service_succeeded": False}
        self.capture_stop_diagnostics = diagnostic
        try:
            if not self.ros.ok():
                raise WakeError("mic_stop_unconfirmed_ros_shutdown")
            diagnostic["attempted"] = True
            if timeout_s is None:
                self.call_audio(0, 0)
            else:
                self.call_audio(0, 0, timeout_s=timeout_s)
        except BaseException as exc:
            diagnostic["error_code"] = str(exc) if isinstance(exc, WakeError) else (
                "mic_stop_interrupted" if isinstance(exc, (KeyboardInterrupt, SystemExit)) else "mic_stop_failed")
            if primary_error is None:
                raise
        else:
            diagnostic["service_succeeded"] = True
            self.recording = False

    def record(self, directory, seconds):
        previous = set(self.capture_root.glob("origin_*.pcm"))
        requested_at = time.time()
        # Treat a timed-out start as potentially active until explicitly stopped.
        self.recording = True
        self.capture_stop_diagnostics = {}
        try:
            self.call_audio(1, seconds)
            self.play(self.tone_path, 3)
            print("已唤醒，请现在提问（{} 秒）；听到提示音后再说。".format(seconds), flush=True)
            deadline = time.monotonic() + seconds + 1
            while self.ros.ok() and time.monotonic() < deadline:
                self.ros.spin_once(self.node, timeout_sec=0.1)
        finally:
            self.stop_capture(primary_error=sys.exc_info()[1])
        created = [p for p in self.capture_root.glob("origin_*.pcm") if p not in previous]
        if len(created) != 1:
            raise WakeError("no_unique_fresh_capture")
        converted = import_circle6_raw(created[0], directory, channel=1, expected_seconds=seconds)
        return {"source": "fresh_vendor_serial", "captured_live": True,
                "capture_request_started_at": requested_at, **asdict(converted)}

    def play(self, path, timeout_s):
        self.playback_diagnostics = {"device": DEFAULT_SPEAKER, "audio_file": Path(path).name}
        try:
            done = subprocess.run(["aplay", "-q", "-D", DEFAULT_SPEAKER, str(path)],
                                  timeout=timeout_s, capture_output=True, check=False)
        except (OSError, subprocess.TimeoutExpired) as exc:
            self.playback_diagnostics["failure"] = "timeout" if isinstance(exc, subprocess.TimeoutExpired) else "os_error"
            raise WakeError("alsa_playback_failed") from None
        if done.returncode:
            self.playback_diagnostics.update(failure="nonzero_exit", returncode=done.returncode,
                                             stderr=(done.stderr or b"")[-2000:].decode("utf-8", errors="replace"))
            raise WakeError("alsa_playback_failed")
        self.playback_diagnostics = {}
        # Do not re-arm the local wake receiver during the playback tail.
        time.sleep(0.3)

    def play_inquiry(self, path, timeout_s, cancel_event, abort_event=None):
        """Bounded/cancellable playback of our own prompt or ready tone.

        abort_event asks for early stop without treating the turn as cancelled
        (user started speaking: barge-in). Returns {"aborted", "played_ms"}.
        """
        if cancel_event.is_set():
            raise WakeError("inquiry_cancelled")
        started = time.monotonic()
        deadline = started + timeout_s
        self.playback_diagnostics = {"device": DEFAULT_SPEAKER, "audio_file": Path(path).name}
        process = None
        aborted = False
        try:
            # A temporary file avoids a full stderr pipe blocking aplay while polling.
            import tempfile
            with tempfile.TemporaryFile() as error_log:
                process = subprocess.Popen(["aplay", "-q", "-D", DEFAULT_SPEAKER, str(path)],
                                           stdout=subprocess.DEVNULL, stderr=error_log)
                while process.poll() is None:
                    if cancel_event.is_set():
                        raise WakeError("inquiry_cancelled")
                    if abort_event is not None and abort_event.is_set():
                        aborted = True
                        self.playback_diagnostics["barge_in"] = True
                        break
                    if time.monotonic() >= deadline:
                        raise WakeError("inquiry_deadline_exceeded")
                    cancel_event.wait(min(0.05, max(0, deadline-time.monotonic())))
                if aborted:
                    process.terminate()
                    try:
                        process.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait(timeout=0.5)
                elif process.returncode:
                    error_log.seek(0, 2)
                    error_log.seek(max(0, error_log.tell()-2000))
                    self.playback_diagnostics.update(returncode=process.returncode,
                        stderr=error_log.read().decode("utf-8", errors="replace"))
                    raise WakeError("alsa_playback_failed")
            # Keep the local speaker tail out of the answer capture.
            if not aborted and cancel_event.wait(min(0.3, max(0, deadline-time.monotonic()))):
                raise WakeError("inquiry_cancelled")
            self.playback_diagnostics = {}
            return {"aborted": aborted,
                    "played_ms": round((time.monotonic()-started)*1000, 3)}
        except OSError:
            raise WakeError("alsa_playback_failed") from None
        finally:
            if process is not None and process.poll() is None:
                process.kill()
                process.wait(timeout=1)

    def close(self):
        try:
            if self.recording and self.ros.ok():
                self.call_audio(0, 0, timeout_s=2)
        finally:
            self.node.destroy_node()
            if self.ros.ok():
                self.ros.shutdown()
