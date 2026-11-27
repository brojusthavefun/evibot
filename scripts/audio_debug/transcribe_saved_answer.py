"""One explicit ASR recheck of an existing failed inquiry; no hardware imports."""

import argparse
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
    from . import omni_probe as omni
    from .omni_transcription import transcribe_answer
else:
    import omni_probe as omni
    from omni_transcription import transcribe_answer
from src.robotclaw.audio_io import new_session
from src.robotclaw.voice_inquiry import InspectionVoiceRequest
from src.robotclaw.voice_inquiry_executor import help_answer


def load_failed_answer(record_path):
    path = Path(record_path).resolve(strict=True)
    with path.open("rb") as f:
        original = f.read(262145)
    if len(original) > 262144:
        raise omni.ProbeError("saved_inquiry_record_too_large")
    try:
        record = json.loads(original)
        if not isinstance(record, dict):
            raise omni.ProbeError("saved_inquiry_record_invalid")
        request = InspectionVoiceRequest.from_dict(record["request"])
        capture, result = record["capture"], record["result"]
        if not isinstance(capture, dict) or not isinstance(result, dict):
            raise omni.ProbeError("saved_inquiry_record_invalid")
        audio = capture["audio"]
        if not isinstance(audio, dict) or not isinstance(capture.get("endpoint"), dict):
            raise omni.ProbeError("saved_inquiry_record_invalid")
        if (record.get("schema_version") != "inspection-voice-execution-v1"
                or result.get("status") != "error"
                or result.get("error_code") != "asr_configuration_not_confirmed"
                or (result.get("request_id"), result.get("item_id")) != (request.request_id, request.item_id)
                or not capture.get("captured_live") or not capture.get("stream_matches_saved_capture")
                or capture.get("endpoint", {}).get("speech_confirmed") is not True):
            raise omni.ProbeError("saved_inquiry_not_a_verified_config_failure")
        audio_path = Path(audio["path"]).resolve(strict=True)
        if audio_path.parent != path.parent:
            raise omni.ProbeError("saved_answer_outside_inquiry_directory")
        raw, pcm, info = omni.load_wav(audio_path)
        if info["sha256"] != audio["sha256"] or info["sha256"] != result.get("audio_sha256"):
            raise omni.ProbeError("saved_answer_digest_mismatch")
    except (ValueError, TypeError, KeyError):
        raise omni.ProbeError("saved_inquiry_record_invalid") from None
    return request, pcm, {"path": str(path), "sha256": hashlib.sha256(original).hexdigest()}, info


def latest_config_failure(root):
    candidates = []
    for p in Path(root).glob("wake-chat-*/inquiries/*/inquiry.json"):
        try:
            load_failed_answer(p)
            candidates.append(p)
        except (OSError, omni.ProbeError):
            continue
    if not candidates:
        raise omni.ProbeError("no_verified_saved_config_failure")
    return max(candidates, key=lambda p: p.stat().st_mtime)


def recheck(record_path, output_root, transcribe):
    """No new recording or inspection request is fabricated by this diagnostic."""
    request, pcm, source_record, audio = load_failed_answer(record_path)
    _, folder = new_session(output_root)
    audit_path = folder / "asr-recheck.json"
    audit = {"schema_version": "inquiry-asr-recheck-v1", "status": "starting",
             "source_record": source_record, "source_request": request.to_dict(),
             "audio": audio, "existing_audio_reused": True, "captured_live_this_run": False,
             "inspection_evidence": False, "cloud_attempted": False, "cloud_completed": False,
             "started_at": time.time()}
    started = time.monotonic()
    print("复用此前录音：" + audio["path"], flush=True)
    print("本次不录音、不播放问题；仅请求一次输入转写。", flush=True)
    try:
        audit["cloud_attempted"] = True
        result = transcribe(pcm, timeout_s=20)
        if (result.get("source") != "conversation.item.input_audio_transcription.completed"
                or result.get("assistant_response_requested") is not False
                or result.get("sent_pcm_sha256") != omni.digest(pcm)):
            raise omni.ProbeError("saved_answer_requires_matching_input_transcript")
        text = result.get("transcript")
        if not isinstance(text, str) or not text.strip():
            raise omni.ProbeError("saved_answer_transcript_empty")
        audit.update(status="transcribed_saved_answer", transcription=result,
                     human_transcript=text, help_state=help_answer(request.question, text),
                     cloud_completed=True)
    except (Exception, KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc, omni.ProbeError) else (
            "cancelled" if isinstance(exc, KeyboardInterrupt) else "saved_answer_recheck_failed")
        audit.update(status="error", error_code=code)
        if isinstance(exc, omni.ProbeError) and getattr(exc, "asr_diagnostics", None):
            audit["asr_diagnostics"] = exc.asr_diagnostics
    audit.update(finished_at=time.time(), elapsed_ms=round((time.monotonic()-started)*1000, 3))
    with audit_path.open("x", encoding="utf-8") as f:
        json.dump(audit, f, ensure_ascii=False, indent=2)
    summary = {k: audit[k] for k in ("status", "existing_audio_reused", "inspection_evidence")}
    for key in ("human_transcript", "help_state", "error_code", "asr_diagnostics"):
        if key in audit:
            summary[key] = audit[key]
    summary["record_path"] = str(audit_path)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0 if audit["status"] == "transcribed_saved_answer" else 2


def main(argv=None):
    parser = argparse.ArgumentParser(description="复用此前配置失败的回答录音，仅验证一次输入 ASR")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--record", type=Path)
    group.add_argument("--latest-config-failure", action="store_true")
    parser.add_argument("--results-root", type=Path, default=Path.home()/"evibot/results/audio-day1")
    args = parser.parse_args(argv)
    try:
        workspace, key = omni.resolve_credentials(allow_prompt=False)
        path = args.record if args.record is not None else latest_config_failure(args.results_root)
        return recheck(path, args.results_root/"asr-rechecks", lambda pcm, **options:
                       transcribe_answer(pcm, workspace, key, **options))
    except (Exception, KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc, omni.ProbeError) else "saved_answer_recheck_setup_failed"
        print("转写复查未完成，错误代码：" + code, flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
