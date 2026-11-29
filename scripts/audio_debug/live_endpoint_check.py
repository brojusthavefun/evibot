#!/usr/bin/env python3
"""One local capture/endpoint/playback check. Does not resolve cloud credentials."""

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys
import time

SOURCE_PATH = Path(__file__).resolve()
ROOT = SOURCE_PATH.parents[2] if SOURCE_PATH.is_file() else None
if ROOT is not None and (ROOT / "src").is_dir() and str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
if __package__:
    from .mic_bridge import RosMicBridge, WakeError
else:
    from mic_bridge import RosMicBridge, WakeError
from src.robotclaw.audio_io import AudioError, new_session
from src.robotclaw.raw_audio import MAX_RAW_BYTES, import_circle6_raw
from src.robotclaw.speech_endpoint import Circle6Stream, EnergyClassifier, SpeechEndpointer


def verify_stream_capture(converted, stream_bytes, stream_hash, decision):
    raw = converted.raw
    if raw["bytes"] != stream_bytes or raw["sha256"] != stream_hash:
        raise WakeError("live_stream_does_not_match_saved_capture")
    if not decision:
        raise WakeError("no_endpoint_decision")
    if not 0.1 <= raw["duration_s"] <= decision["decision_audio_ms"] / 1000 + 0.75:
        raise WakeError("capture_stop_delay_out_of_range")


class EndpointBridge(RosMicBridge):
    def record(self, directory, seconds):
        """Wake controller adapter; VAD uses its own 15s maximum, not fixed seconds."""
        classifier = getattr(self, "speech_classifier", None)
        if classifier is None or classifier.name != "silero_v6.2_onnx_cpu":
            raise WakeError("trained_vad_required_for_wake_chat")
        requested_at = time.time()
        result = self.record_dynamic(directory)
        return self._capture_metadata(result, requested_at)

    @staticmethod
    def _capture_metadata(result, requested_at):
        return {"source": "fresh_vendor_serial", "captured_live": True,
                "capture_request_started_at": requested_at, "capture_mode": "local_vad",
                "raw": result["raw"], "audio": result["audio"], "playback_audio": result["playback_audio"],
                "endpoint": result["endpoint"], "speech_classifier": result["classifier"],
                "trained_speech_vad": True,
                "stream_matches_saved_capture": result["stream_matches_saved_capture"],
                "stream_bytes": result["stream_bytes"], "stream_sha256": result["stream_sha256"],
                "vad_statistics": result["vad_statistics"],
                "capture_timings_ms": result["timings_ms"]}

    def record_inquiry(self, directory, *, deadline, cancel_event, on_speech_onset=None):
        classifier = getattr(self, "speech_classifier", None)
        if classifier is None or classifier.name != "silero_v6.2_onnx_cpu":
            raise WakeError("trained_vad_required_for_inquiry")
        requested_at = time.time()
        result = self.record_dynamic(directory, inquiry_deadline=deadline, cancel_event=cancel_event,
                                     on_speech_onset=on_speech_onset)
        return self._capture_metadata(result, requested_at)

    def record_dynamic(self, directory, *, inquiry_deadline=None, cancel_event=None, on_speech_onset=None):
        from std_msgs.msg import UInt8MultiArray
        from rclpy.qos import QoSProfile, ReliabilityPolicy, DurabilityPolicy

        classifier = getattr(self, "speech_classifier", None) or EnergyClassifier()
        if hasattr(classifier, "reset"):
            classifier.reset()
        endpoint = SpeechEndpointer(classifier)
        phases = {}
        first_packet_at = None
        decision_at = None
        demux = Circle6Stream(1)
        observed = hashlib.sha256()
        stream_bytes = 0
        packet_count = 0
        last_packet_at = None
        callback_error = None
        onset_fired = False
        self.capture_stop_diagnostics = {}
        previous = set(self.capture_root.glob("origin_*.pcm"))

        def check_inquiry(reserve=3):
            if cancel_event is not None and cancel_event.is_set():
                raise WakeError("inquiry_cancelled")
            if inquiry_deadline is not None and time.monotonic() >= inquiry_deadline-reserve:
                raise WakeError("inquiry_deadline_exceeded")

        def on_audio(msg):
            nonlocal stream_bytes, packet_count, last_packet_at, callback_error, first_packet_at, decision_at
            nonlocal onset_fired
            if callback_error:
                return
            raw = bytes(msg.data)
            if not raw or len(raw) > 10240 or stream_bytes + len(raw) > MAX_RAW_BYTES:
                callback_error = "live_audio_chunk_invalid"
                return
            observed.update(raw)
            stream_bytes += len(raw)
            packet_count += 1
            last_packet_at = time.monotonic()
            if first_packet_at is None:
                first_packet_at = last_packet_at
                phases["first_audio_from_start"] = round((last_packet_at - started) * 1000, 3)
            endpoint.feed(demux.feed(raw))
            if endpoint.decision is not None and decision_at is None:
                decision_at = time.monotonic()
                phases["endpoint_decision_from_start"] = round((decision_at - started) * 1000, 3)
            # Speech onset is reported once, before the end-of-utterance decision.
            if on_speech_onset is not None and not onset_fired and endpoint.speech_confirmed:
                onset_fired = True
                phases["speech_onset_from_start"] = round((time.monotonic() - started) * 1000, 3)
                try:
                    on_speech_onset({"voiced_ms": endpoint.voiced_ms,
                                     "first_voice_ms": endpoint.first_voice_ms})
                except Exception:
                    onset_fired = False

        qos = QoSProfile(depth=100, reliability=ReliabilityPolicy.RELIABLE,
                         durability=DurabilityPolicy.VOLATILE)
        sub = self.node.create_subscription(UInt8MultiArray, "/audio_probe/audio_chunks", on_audio, qos)
        started = time.monotonic()
        try:
            # Discovery must finish before starting; volatile QoS has no old capture history.
            deadline = started + 5
            while self.ros.ok() and self.node.count_publishers("/audio_probe/audio_chunks") == 0:
                check_inquiry()
                if time.monotonic() >= deadline:
                    raise WakeError("live_audio_publisher_unavailable")
                self.ros.spin_once(self.node, timeout_sec=0.05)
            if self.node.count_publishers("/audio_probe/audio_chunks") != 1:
                raise WakeError("live_audio_publisher_not_unique")
            phases["publisher_discovery"] = round((time.monotonic() - started) * 1000, 3)
            check_inquiry()
            # Vendor has a 20s fallback. Local policy ends at <=15s of PCM;
            # a separate wall timeout covers a stalled transport.
            self.recording = True
            started = time.monotonic()
            try:
                if inquiry_deadline is None:
                    self.call_audio(1, 20)
                else:
                    self.call_audio(1, 20, timeout_s=min(3, inquiry_deadline-time.monotonic()-3))
                phases["start_request"] = round((time.monotonic() - started) * 1000, 3)
                tone_started = time.monotonic()
                check_inquiry()
                if inquiry_deadline is None:
                    self.play(self.tone_path, 3)
                else:
                    self.play_inquiry(self.tone_path, min(3, inquiry_deadline-time.monotonic()-3), cancel_event)
                phases["ready_tone_command"] = round((time.monotonic() - tone_started) * 1000, 3)
                print("请现在说一句话，说完保持安静；约 1.2 秒安静后停录。", flush=True)
                while self.ros.ok() and endpoint.decision is None:
                    check_inquiry()
                    self.ros.spin_once(self.node, timeout_sec=0.02)
                    now = time.monotonic()
                    if callback_error:
                        raise WakeError(callback_error)
                    if now - started > 18:
                        raise WakeError("live_audio_wall_timeout")
                    if (last_packet_at is None and now - started > 3
                            or last_packet_at is not None and now - last_packet_at > 2):
                        raise WakeError("live_audio_stream_stalled")
            finally:
                primary_error = sys.exc_info()[1]
                stopping = time.monotonic()
                try:
                    # Cleanup still gets a bounded stop attempt after cancellation.
                    self.stop_capture(primary_error=primary_error,
                                      timeout_s=None if inquiry_deadline is None else 2)
                finally:
                    phases["stop_request"] = round((time.monotonic() - stopping) * 1000, 3)
                    if decision_at is not None:
                        phases["decision_to_stop_response"] = round((time.monotonic() - decision_at) * 1000, 3)
            # Drain bytes already published before the stop response was delivered.
            deadline = time.monotonic() + 0.4
            while self.ros.ok() and time.monotonic() < deadline:
                self.ros.spin_once(self.node, timeout_sec=0.02)
            if callback_error:
                raise WakeError(callback_error)
            check_inquiry(reserve=0)
            demux.finish()
            created = [p for p in self.capture_root.glob("origin_*.pcm") if p not in previous]
            if len(created) != 1:
                raise WakeError("no_unique_fresh_capture")
            converted = import_circle6_raw(created[0], directory, channel=1)
            verify_stream_capture(converted, stream_bytes, observed.hexdigest(), endpoint.decision)
            return {**asdict(converted), "endpoint": endpoint.decision,
                    "classifier": endpoint.classifier.name, "config": asdict(endpoint.config),
                    "timings_ms": phases,
                    "vad_statistics": (endpoint.classifier.statistics()
                                       if hasattr(endpoint.classifier, "statistics") else {}),
                    "stream_bytes": stream_bytes, "stream_sha256": observed.hexdigest(),
                    "stream_packets": packet_count, "stream_matches_saved_capture": True,
                    "capture_and_import_ms": round((time.monotonic() - started) * 1000, 3)}
        finally:
            failure = sys.exc_info()[1]
            self.endpoint_diagnostics = {"stream_bytes": stream_bytes, "stream_packets": packet_count,
                                         "stream_sha256": observed.hexdigest(), "timings_ms": phases,
                                         "stop": self.capture_stop_diagnostics,
                                         **endpoint.snapshot()}
            if isinstance(failure, WakeError):
                failure.capture_diagnostics = self.endpoint_diagnostics
            self.node.destroy_subscription(sub)


def main(argv=None):
    parser = argparse.ArgumentParser(description="实时 PCM 本地停录检查：无云端调用")
    parser.add_argument("--capture-root", type=Path, required=True)
    parser.add_argument("--vad-model", type=Path, help="固定版本 Silero v6.2 ONNX 模型；省略时为能量基线")
    args = parser.parse_args(argv)
    bridge = None
    audit_path = None
    audit = {"schema_version": "live-endpoint-check-v1", "status": "starting",
             "cloud_called": False, "inspection_evidence": False,
             "human_listening_confirmation": "pending", "trained_speech_vad": False}
    try:
        if not args.capture_root.is_dir():
            raise WakeError("capture_root_missing")
        _, directory = new_session(args.capture_root / "turns")
        audit_path = directory / "endpoint.json"
        audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
        initialization = time.monotonic()
        classifier = None
        if args.vad_model:
            from src.robotclaw.silero_vad import SileroClassifier
            classifier = SileroClassifier(args.vad_model)
            audit["trained_speech_vad"] = True
        audit["classifier_initialization_ms"] = round((time.monotonic() - initialization) * 1000, 3)
        bridge = EndpointBridge(args.capture_root)
        bridge.speech_classifier = classifier
        audit.update(bridge.record_dynamic(directory), status="captured")
        print("停录原因：" + audit["endpoint"]["reason"], flush=True)
        print("实际录音：{:.3f} 秒；实时数据与落盘文件摘要一致。".format(audit["raw"]["duration_s"]), flush=True)
        print("正在回放；请确认是否完整收录，以及有无提前截断。", flush=True)
        playback_started = time.monotonic()
        bridge.play(audit["playback_audio"]["path"], audit["audio"]["duration_s"] + 5)
        audit["timings_ms"]["playback_command"] = round((time.monotonic() - playback_started) * 1000, 3)
        audit.update(status="playback_command_succeeded")
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc, (WakeError, AudioError)) else (
            "cancelled" if isinstance(exc, KeyboardInterrupt) else "local_endpoint_io_error")
        audit.update(status="error", error_code=code)
        if bridge is not None:
            audit["live_stream"] = getattr(bridge, "endpoint_diagnostics", {})
        print("本地检查停止，错误代码：" + code, flush=True)
        return 2
    finally:
        if audit_path is not None:
            audit_path.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
            print("结果：" + str(audit_path), flush=True)
        if bridge is not None:
            bridge.close()


if __name__ == "__main__":
    raise SystemExit(main())
