"""Local wake -> fresh capture -> one Omni reply, with optional continuous idle."""

import argparse
from contextlib import contextmanager
import math
from pathlib import Path
import signal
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
                 clock=None, continuous=False, image_capture=None, photo_policy="fixed", inquiry_handler=None):
    """No cloud connection is created by this controller before a local wake."""
    capture_root = Path(capture_root)
    if photo_policy not in {"fixed", "on_demand"} or photo_policy == "on_demand" and image_capture is None:
        raise WakeError("invalid_photo_policy")
    clock = clock or time.perf_counter
    turn = 0
    while continuous or turn < max_turns:
        if continuous:
            say("持续本地待机：请说“小微小微”；空闲不退出、不调用云端。Ctrl+C 停止。")
        else:
            say("本地待机：请说“小微小微”；本轮最多等待 {} 秒。".format(idle_s))
        trigger = bridge.wait_for_wake(None if continuous else idle_s)
        if trigger is None:
            if continuous:
                raise WakeError("wake_monitor_stopped")
            say("等待超时，本次联调结束。待机期间没有发起云端请求。")
            return 0
        if isinstance(trigger, dict) and trigger.get("source") == "inspection_request":
            if inquiry_handler is None:
                raise WakeError("inspection_trigger_without_handler")
            inquiry_handler(trigger)
            continue
        if not isinstance(trigger, dict) or trigger.get("data") != 1:
            raise WakeError("invalid_local_wake_event")
        turn += 1
        started = clock()
        _, directory = new_session(capture_root / "turns")
        audit = {"schema_version": "wake-chat-v1", "turn": turn, "trigger": trigger,
                 "model": omni.MODEL, "status": "triggered", "created_at": time.time(),
                 "cloud_attempted": False, "cloud_completed": False,
                 "inspection_evidence": False, "input_transcription_enabled": False,
                 "timing_schema": "monotonic_phases_v1", "timings_ms": {},
                 "conversation_history": "independent_question_per_wake"}
        audit["controller_mode"] = "continuous" if continuous else "bounded"
        audit["photo_policy"] = "none" if image_capture is None else photo_policy
        if photo_policy == "on_demand":
            audit.update(tool_events=[], tool_decision="pending",
                         timing_schema="monotonic_tool_dialogue_phases_v2")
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
            image = None
            def capture_image():
                say("正在执行拍照工具，获取一张本轮新照片……")
                with timed_phase(audit, "image_capture", clock):
                    try:
                        data, snapshot = image_capture(directory)
                        if omni.digest(data) != snapshot["image"]["sha256"]:
                            raise WakeError("camera_image_changed_before_upload")
                        audit.update(input_image=snapshot["image"], image_capture=snapshot)
                    except (WakeError, AudioError, omni.ProbeError) as exc:
                        audit["tool_error_code"] = str(exc)
                        omni.save_session(directory, audit)
                        raise
                    omni.save_session(directory, audit)
                    return data

            def observe_tool(event):
                audit["tool_events"].append(event)
                if event["status"] == "requested":
                    audit["tool_decision"] = "take_photo"
                omni.save_session(directory, audit)
                if event["status"] == "requested":
                    say("模型决策：调用 take_photo。")
                elif event["status"] == "submitted":
                    say("本轮照片已提交，正在生成回答……")

            if image_capture is not None and photo_policy == "fixed":
                image = capture_image()
            audit.update(status="requesting", cloud_attempted=True)
            omni.save_session(directory, audit)
            say("录音完成，正在请求回答……")
            with timed_phase(audit, "cloud_request", clock):
                if photo_policy == "on_demand":
                    reply = answer(pcm, camera_tool=capture_image, on_tool_event=observe_tool)
                else:
                    reply = answer(pcm) if image_capture is None else answer(pcm, image=image)
            if photo_policy == "on_demand":
                audit.update(tool_decision=reply["tool_decision"],
                             response_count=reply["response_count"],
                             usage_by_response=reply["usage_by_response"])
                if reply["tool_decision"] == "direct_answer":
                    say("模型决策：直接回答；本轮未调用拍照工具。")
            with timed_phase(audit, "reply_files", clock):
                omni.write_wav(directory / "reply.wav", reply["pcm"])
                omni.write_wav(directory / "reply-stereo.wav", reply["pcm"], 2)
                (directory / "reply.txt").write_text(reply["text"], encoding="utf-8")
            audit.update(status="answered", cloud_completed=True, reply_text=reply["text"],
                         model_context=reply.get("context", {}),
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
            # Recover only after a safely stopped capture and a known transient
            # cloud failure or failed local playback. Never replay this request.
            recover = (continuous and not isinstance(exc, KeyboardInterrupt)
                       and not getattr(bridge, "recording", False)
                       and ((isinstance(exc, omni.ProbeError)
                             and audit.get("failed_phase") == "cloud_request"
                             and code in {"request_timeout", "connection_closed_before_completion",
                                          "connection_or_protocol_failed", "rate_limited", "camera_tool_failed"})
                            or (isinstance(exc, WakeError) and code == "alsa_playback_failed"
                                and audit.get("failed_phase") in {"playback_command", "capture_and_import"})))
            audit.update(status="error", error_code=code, finished_at=time.time(),
                         recovery_action="await_new_wake" if recover else "exit")
            if isinstance(exc, omni.ProbeError) and getattr(exc, "server_detail", None):
                audit["server_error_detail"] = exc.server_detail
                say("接口错误字段：" + str(exc.server_detail))
            if code == "alsa_playback_failed" and getattr(bridge, "playback_diagnostics", None):
                audit["playback_diagnostics"] = bridge.playback_diagnostics
            if audit.get("failed_phase") == "playback_command":
                audit["playback_status"] = "command_failed"
            omni.save_session(directory, audit)
            say("本轮停止，错误代码：" + code + "；结果目录：" + str(directory))
            if recover:
                say("本轮不会重试；返回本地待机，新问题请重新唤醒。")
                continue
            if isinstance(exc, KeyboardInterrupt):
                return 130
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
    parser.add_argument("--continuous", action="store_true", help="连续本地待机，忽略轮次/空闲退出限制")
    parser.add_argument("--driver-pid", type=int, help="启动脚本提供的本机麦克风进程号，用于待机健康检查")
    parser.add_argument("--camera-snapshot-tool", type=Path, help="为本轮有效语音采集新照片的独立脚本")
    parser.add_argument("--camera-pythonpath", default="", help="启动脚本提供的原始 ROS Python 环境")
    parser.add_argument("--photo-policy", choices=("fixed", "on_demand"), default="fixed")
    parser.add_argument("--with-inquiries", action="store_true", help="同一控制器承接本机队长询问接口")
    parser.add_argument("--prompt-root", type=Path, help="主动询问的精确问题缓存目录")
    args = parser.parse_args(argv)
    if args.continuous and args.vad_model is None:
        parser.error("--continuous 需要 --vad-model，以语音检测控制上传")
    if args.driver_pid is not None and args.driver_pid < 2:
        parser.error("--driver-pid 必须大于 1")
    if args.photo_policy == "on_demand" and args.camera_snapshot_tool is None:
        parser.error("按需工具模式需要 --camera-snapshot-tool")
    if args.with_inquiries and (not args.continuous or args.vad_model is None or args.prompt_root is None):
        parser.error("--with-inquiries 需要连续模式、本地 VAD 与 --prompt-root")
    bridge = None
    inquiry_server = None
    stop_handlers = {}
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
        bridge.driver_pid = args.driver_pid
        image_capture = None
        if args.camera_snapshot_tool:
            if __package__:
                from .vision_capture import LivePhotoCapture
            else:
                from vision_capture import LivePhotoCapture
            image_capture = LivePhotoCapture(args.camera_snapshot_tool, args.camera_pythonpath)
        if args.continuous:
            # Let Python unwind capture/network code before rclpy shuts down;
            # that keeps the audio stop service usable during cancellation.
            stop_requested = False

            def request_stop(signum, frame):
                nonlocal stop_requested
                if not stop_requested:
                    stop_requested = True
                    raise KeyboardInterrupt

            for signum in (signal.SIGINT, signal.SIGTERM):
                stop_handlers[signum] = signal.getsignal(signum)
                signal.signal(signum, request_stop)
        inquiry_handler = None
        if args.with_inquiries:
            if __package__:
                from .unified_voice import attach_inquiries
            else:
                from unified_voice import attach_inquiries
            bridge, inquiry_handler, inquiry_server = attach_inquiries(
                bridge, args.capture_root, args.prompt_root, workspace, api_key,
                stopping=lambda: stop_requested, say=lambda text: print(text, flush=True))
            print("队长主动询问接口已就绪：同机同用户调用；空闲不连接云端。", flush=True)
        return run_sessions(bridge, lambda pcm, **options: omni.ask_omni(pcm, workspace, api_key, **options),
                            args.capture_root, args.max_turns, args.seconds, args.idle_seconds,
                            say=lambda text: print(text, flush=True), continuous=args.continuous,
                            image_capture=image_capture, photo_policy=args.photo_policy,
                            inquiry_handler=inquiry_handler)
    except (Exception, KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc, (WakeError, omni.ProbeError, AudioError)) else (
            "cancelled" if isinstance(exc, KeyboardInterrupt) else "ros_or_io_error")
        print("联调停止，错误代码：" + code)
        return 130 if isinstance(exc, KeyboardInterrupt) else 2
    finally:
        if inquiry_server is not None:
            inquiry_server.close()
        if bridge is not None:
            try:
                bridge.close()
            except Exception:
                pass
        for signum, handler in stop_handlers.items():
            signal.signal(signum, handler)


if __name__ == "__main__":
    raise SystemExit(main())
