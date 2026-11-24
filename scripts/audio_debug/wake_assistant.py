"""Bounded local-wake -> fresh capture -> one Omni reply. ROS imports are lazy."""

import argparse
from dataclasses import asdict
import math
import os
from pathlib import Path
import struct
import subprocess
import sys
import time
import wave

SOURCE_PATH = Path(__file__).resolve()
ROOT = SOURCE_PATH.parents[2] if SOURCE_PATH.is_file() else None
if ROOT is not None and (ROOT / "src").is_dir() and str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if __package__:
    from . import omni_probe as omni
else:
    import omni_probe as omni

from src.robotclaw.audio_io import AudioError, DEFAULT_SPEAKER, new_session
from src.robotclaw.raw_audio import import_circle6_raw


class WakeError(RuntimeError):
    """Stable code, safe to include in a local audit."""


def has_audible_content(path):
    """Energy gate, not ASR or calibrated VAD; ignore the ready-tone interval."""
    try:
        _, pcm, _ = omni.load_wav(path)
    except omni.ProbeError as exc:
        if str(exc) == "input_digital_silence":
            return False
        raise
    samples = [v[0] for v in struct.iter_unpack("<h", pcm)]
    active_frames = 0
    for offset in range(8000, len(samples), 800):
        block = samples[offset:offset+800]
        rms = math.sqrt(sum(v*v for v in block) / len(block))
        if rms >= 120:
            active_frames += len(block)
    return active_frames >= 4800


def run_sessions(bridge, answer, capture_root, max_turns=3, seconds=8, idle_s=60, say=print):
    """No cloud connection is created by this controller before a local wake."""
    capture_root = Path(capture_root)
    for turn in range(1, max_turns + 1):
        say("本地待机：请说“小微小微”；本轮最多等待 {} 秒。".format(idle_s))
        trigger = bridge.wait_for_wake(idle_s)
        if trigger is None:
            say("等待超时，本次联调结束。待机期间没有发起云端请求。")
            return 0
        if not isinstance(trigger, dict) or trigger.get("data") != 1:
            raise WakeError("invalid_local_wake_event")
        _, directory = new_session(capture_root / "turns")
        audit = {"schema_version": "wake-chat-v1", "turn": turn, "trigger": trigger,
                 "model": omni.MODEL, "status": "triggered", "created_at": time.time(),
                 "cloud_attempted": False, "cloud_completed": False,
                 "inspection_evidence": False, "input_transcription_enabled": False,
                 "conversation_history": "independent_question_per_wake"}
        omni.save_session(directory, audit)
        try:
            capture = bridge.record(directory, seconds)
            audit.update(capture, status="recorded")
            omni.save_session(directory, audit)
            path = Path(capture["audio"]["path"])
            if not has_audible_content(path):
                audit.update(status="skipped_low_signal", finished_at=time.time())
                omni.save_session(directory, audit)
                say("有效音量不足，本轮不调用云端，返回本地待机。")
                continue
            _, pcm, info = omni.load_wav(path)
            if info["sha256"] != capture["audio"]["sha256"]:
                raise WakeError("audio_changed_before_cloud_call")
            audit.update(status="requesting", cloud_attempted=True)
            omni.save_session(directory, audit)
            say("录音完成，正在请求回答……")
            reply = answer(pcm)
            omni.write_wav(directory / "reply.wav", reply["pcm"])
            omni.write_wav(directory / "reply-stereo.wav", reply["pcm"], 2)
            (directory / "reply.txt").write_text(reply["text"], encoding="utf-8")
            audit.update(status="answered", cloud_completed=True, reply_text=reply["text"],
                         usage=reply["usage"], elapsed_ms=reply["elapsed_ms"],
                         reply_pcm_sha256=omni.digest(reply["pcm"]), playback_status="pending")
            omni.save_session(directory, audit)
            say("模型回答：" + reply["text"])
            bridge.play(directory / "reply-stereo.wav", len(reply["pcm"])/48000 + 5)
            audit.update(playback_status="command_succeeded", human_listening_confirmation="pending",
                         finished_at=time.time())
            omni.save_session(directory, audit)
            say("本轮结束，结果目录：" + str(directory))
        except (Exception, KeyboardInterrupt) as exc:
            code = str(exc) if isinstance(exc, (WakeError, omni.ProbeError, AudioError)) else (
                "cancelled" if isinstance(exc, KeyboardInterrupt) else "dialogue_or_io_error")
            audit.update(status="error", error_code=code, finished_at=time.time())
            omni.save_session(directory, audit)
            say("本轮停止，错误代码：" + code + "；结果目录：" + str(directory))
            return 2
    say("已达到本次 {} 轮联调上限，程序退出。".format(max_turns))
    return 0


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
        deadline = time.monotonic() + timeout_s
        try:
            while self.ros.ok() and not observed and time.monotonic() < deadline:
                self.ros.spin_once(self.node, timeout_sec=0.1)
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
        try:
            done = subprocess.run(["aplay", "-q", "-D", DEFAULT_SPEAKER, str(path)],
                                  timeout=timeout_s, capture_output=True, check=False)
        except (OSError, subprocess.TimeoutExpired):
            raise WakeError("alsa_playback_failed") from None
        if done.returncode:
            raise WakeError("alsa_playback_failed")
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


def main(argv=None):
    parser = argparse.ArgumentParser(description="本地唤醒后的独立语音问答联调，每次唤醒回答一题")
    parser.add_argument("--capture-root", type=Path, required=True)
    parser.add_argument("--max-turns", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--seconds", type=int, choices=range(3, 16), default=8)
    parser.add_argument("--idle-seconds", type=int, choices=range(10, 121), default=60)
    args = parser.parse_args(argv)
    bridge = None
    try:
        if not args.capture_root.is_dir():
            raise WakeError("capture_root_missing")
        workspace, api_key = omni.resolve_credentials(allow_prompt=False)
        bridge = RosMicBridge(args.capture_root)
        return run_sessions(bridge, lambda pcm: omni.ask_omni(pcm, workspace, api_key),
                            args.capture_root, args.max_turns, args.seconds, args.idle_seconds,
                            say=lambda text: print(text, flush=True))
    except (Exception, KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc, (WakeError, omni.ProbeError, AudioError)) else (
            "cancelled" if isinstance(exc, KeyboardInterrupt) else "ros_or_io_error")
        print("联调停止，错误代码：" + code)
        return 2
    finally:
        if bridge is not None:
            try:
                bridge.close()
            except Exception:
                pass


if __name__ == "__main__":
    raise SystemExit(main())
