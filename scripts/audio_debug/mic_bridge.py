"""Shared pure-microphone ROS bridge; ROS imports remain lazy."""

from dataclasses import asdict
import math
import os
from pathlib import Path
import struct
import subprocess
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

    def wait_for_wake(self, timeout_s):
        observed = []

        def on_wake(msg):
            if msg.data == 1 and not observed:
                observed.append({"source": "local_wake", "topic": "/audio_probe/awake_flag",
                                 "data": 1, "observed_at": time.time()})

        # A volatile subscription exists only during idle. Busy-phase wakes are
        # not queued for a later cloud call or replayed after the robot speaks.
        sub = self.node.create_subscription(self.Int8, "/audio_probe/awake_flag", on_wake, 10)
        deadline = None if timeout_s is None else time.monotonic() + timeout_s
        health_check_at = time.monotonic() + 5
        try:
            while self.ros.ok() and not observed and (deadline is None or time.monotonic() < deadline):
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
        if not self.client.wait_for_service(timeout_sec=min(3, timeout_s)):
            raise WakeError("mic_audio_service_unavailable")
        request = self.GetAudioData.Request()
        request.mode, request.duration_sec = mode, seconds
        future = self.client.call_async(request)
        deadline = time.monotonic() + timeout_s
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

    def record(self, directory, seconds):
        previous = set(self.capture_root.glob("origin_*.pcm"))
        requested_at = time.time()
        # Treat a timed-out start as potentially active until explicitly stopped.
        self.recording = True
        try:
            self.call_audio(1, seconds)
            self.play(self.tone_path, 3)
            print("已唤醒，请现在提问（{} 秒）；听到提示音后再说。".format(seconds), flush=True)
            deadline = time.monotonic() + seconds + 1
            while self.ros.ok() and time.monotonic() < deadline:
                self.ros.spin_once(self.node, timeout_sec=0.1)
        finally:
            if self.ros.ok():
                self.call_audio(0, 0)
                self.recording = False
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

    def close(self):
        try:
            if self.recording and self.ros.ok():
                self.call_audio(0, 0, timeout_s=2)
        finally:
            self.node.destroy_node()
            if self.ros.ok():
                self.ros.shutdown()
