"""Bounded local-wake -> fresh capture -> one Omni reply. ROS imports are lazy."""

import argparse
from contextlib import contextmanager
import math
from pathlib import Path
import struct
import sys
import time

SOURCE_PATH = Path(__file__).resolve()
ROOT = SOURCE_PATH.parents[2] if SOURCE_PATH.is_file() else None
if ROOT is not None and (ROOT / "src").is_dir() and str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if __package__:
    from . import omni_probe as omni
    from .mic_bridge import RosMicBridge, WakeError
else:
    import omni_probe as omni
    from mic_bridge import RosMicBridge, WakeError

from src.robotclaw.audio_io import AudioError, new_session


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


def vad_has_speech(capture):
    """Require an explicit trained-VAD result tied to the complete saved stream."""
    endpoint = capture.get("endpoint")
    if (capture.get("trained_speech_vad") is not True
            or capture.get("stream_matches_saved_capture") is not True
            or capture.get("speech_classifier") != "silero_v6.2_onnx_cpu"
            or not isinstance(endpoint, dict)
            or endpoint.get("reason") not in ("no_speech", "end_silence", "max_duration")
            or type(endpoint.get("speech_confirmed")) is not bool):
        raise WakeError("invalid_vad_capture_metadata")
    if endpoint["reason"] == "no_speech":
        if endpoint["speech_confirmed"]:
            raise WakeError("invalid_vad_capture_metadata")
        return False
    return endpoint["speech_confirmed"]


@contextmanager
def timed_phase(audit, name, clock):
    """Measure attempted phases, including failures, without wall-clock jumps."""
    started = clock()
    try:
        yield
    except BaseException:
        audit["failed_phase"] = name
        raise
    finally:
        audit["timings_ms"][name] = round((clock() - started) * 1000, 3)


def run_sessions(bridge, answer, capture_root, max_turns=3, seconds=8, idle_s=60, say=print,
                 clock=None):
    """No cloud connection is created by this controller before a local wake."""
    capture_root = Path(capture_root)
    clock = clock or time.perf_counter
    for turn in range(1, max_turns + 1):
        say("本地待机：请说“小微小微”；本轮最多等待 {} 秒。".format(idle_s))
        trigger = bridge.wait_for_wake(idle_s)
        if trigger is None:
            say("等待超时，本次联调结束。待机期间没有发起云端请求。")
            return 0
        if not isinstance(trigger, dict) or trigger.get("data") != 1:
            raise WakeError("invalid_local_wake_event")
        started = clock()
        _, directory = new_session(capture_root / "turns")
        audit = {"schema_version": "wake-chat-v1", "turn": turn, "trigger": trigger,
                 "model": omni.MODEL, "status": "triggered", "created_at": time.time(),
                 "cloud_attempted": False, "cloud_completed": False,
                 "inspection_evidence": False, "input_transcription_enabled": False,
                 "timing_schema": "monotonic_phases_v1", "timings_ms": {},
                 "conversation_history": "independent_question_per_wake"}
        omni.save_session(directory, audit)
        try:
            with timed_phase(audit, "capture_and_import", clock):
                capture = bridge.record(directory, seconds)
            audit.update(capture, status="recorded")
            omni.save_session(directory, audit)
            path = Path(capture["audio"]["path"])
            is_vad = capture.get("capture_mode") == "local_vad"
            speech_detected = vad_has_speech(capture) if is_vad else has_audible_content(path)
            if not speech_detected:
                audit["timings_ms"]["wake_to_finished"] = round((clock() - started) * 1000, 3)
                audit.update(status="skipped_no_speech" if is_vad else "skipped_low_signal",
                             finished_at=time.time())
                omni.save_session(directory, audit)
                say("未检测到有效语音，本轮不调用云端，返回本地待机。")
                continue
            _, pcm, info = omni.load_wav(path)
            if info["sha256"] != capture["audio"]["sha256"]:
                raise WakeError("audio_changed_before_cloud_call")
            audit.update(status="requesting", cloud_attempted=True)
            omni.save_session(directory, audit)
            say("录音完成，正在请求回答……")
            with timed_phase(audit, "cloud_request", clock):
                reply = answer(pcm)
            with timed_phase(audit, "reply_files", clock):
                omni.write_wav(directory / "reply.wav", reply["pcm"])
                omni.write_wav(directory / "reply-stereo.wav", reply["pcm"], 2)
                (directory / "reply.txt").write_text(reply["text"], encoding="utf-8")
            audit.update(status="answered", cloud_completed=True, reply_text=reply["text"],
                         usage=reply["usage"], elapsed_ms=reply["elapsed_ms"],
                         reply_pcm_sha256=omni.digest(reply["pcm"]), playback_status="pending")
            omni.save_session(directory, audit)
            say("模型回答：" + reply["text"])
            with timed_phase(audit, "playback_command", clock):
                bridge.play(directory / "reply-stereo.wav", len(reply["pcm"])/48000 + 5)
            audit["timings_ms"]["wake_to_finished"] = round((clock() - started) * 1000, 3)
            audit.update(playback_status="command_succeeded", human_listening_confirmation="pending",
                         finished_at=time.time())
            omni.save_session(directory, audit)
            say("本轮结束，结果目录：" + str(directory))
        except (Exception, KeyboardInterrupt) as exc:
            audit["timings_ms"]["wake_to_finished"] = round((clock() - started) * 1000, 3)
            code = str(exc) if isinstance(exc, (WakeError, omni.ProbeError, AudioError)) else (
                "cancelled" if isinstance(exc, KeyboardInterrupt) else "dialogue_or_io_error")
            audit.update(status="error", error_code=code, finished_at=time.time())
            omni.save_session(directory, audit)
            say("本轮停止，错误代码：" + code + "；结果目录：" + str(directory))
            return 2
    say("已达到本次 {} 轮联调上限，程序退出。".format(max_turns))
    return 0



def main(argv=None):
    parser = argparse.ArgumentParser(description="本地唤醒后的独立语音问答联调，每次唤醒回答一题")
    parser.add_argument("--capture-root", type=Path, required=True)
    parser.add_argument("--max-turns", type=int, choices=range(1, 6), default=3)
    parser.add_argument("--seconds", type=int, choices=range(3, 16), default=8)
    parser.add_argument("--idle-seconds", type=int, choices=range(10, 121), default=60)
    parser.add_argument("--vad-model", type=Path, help="使用本地 Silero 动态停录，最长 15 秒")
    args = parser.parse_args(argv)
    bridge = None
    try:
        if not args.capture_root.is_dir():
            raise WakeError("capture_root_missing")
        workspace, api_key = omni.resolve_credentials(allow_prompt=False)
        if args.vad_model:
            from src.robotclaw.silero_vad import SileroClassifier
            if __package__:
                from .live_endpoint_check import EndpointBridge
            else:
                from live_endpoint_check import EndpointBridge
            classifier = SileroClassifier(args.vad_model)
            bridge = EndpointBridge(args.capture_root)
            bridge.speech_classifier = classifier
            print("本地 VAD 已就绪；各轮复用模型，说完后自动停录。", flush=True)
        else:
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
