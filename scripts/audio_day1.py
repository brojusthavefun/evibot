#!/usr/bin/env python3
"""Audio-only checks, raw/WAV import, capture/playback and ASR. Never starts ROS nodes."""

import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.robotclaw.audio_io import (
    AlsaWavAudio, AudioError, DEFAULT_MIC, DEFAULT_SPEAKER, inspect_wav, new_session,
)
from src.robotclaw.cloud_asr import AsrConfig, QwenAsrClient
from src.robotclaw.raw_audio import import_circle6_raw


def print_json(value):
    print(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False))


def save_audit(directory, audit):
    pending = directory / "session.json.tmp"
    pending.write_text(json.dumps(audit, ensure_ascii=False, indent=2, allow_nan=False), encoding="utf-8")
    pending.replace(directory / "session.json")


def doctor():
    devices = {}
    for name in ("arecord", "aplay"):
        executable = shutil.which(name)
        entry = {"installed": executable is not None}
        if executable:
            try:
                response = subprocess.run([executable, "-l"], capture_output=True, text=True,
                                          timeout=5, check=False)
                entry.update(returncode=response.returncode, devices=response.stdout[:8192],
                             diagnostic=response.stderr[:2048])
            except (OSError, subprocess.TimeoutExpired):
                entry["error_code"] = "device_enumeration_failed"
        devices[name] = entry
    try:
        AsrConfig.from_environment()
        config_status = "configured_not_yet_tested"
    except AudioError as exc:
        config_status = str(exc)
    print_json({"python": platform.python_version(), "architecture": platform.machine(),
                "mic": DEFAULT_MIC, "speaker": DEFAULT_SPEAKER, "alsa": devices,
                "cloud_config": config_status,
                "api_key_present": bool(os.environ.get("DASHSCOPE_API_KEY")),
                "hardware_acceptance": "pending_real_record_and_listen"})
    return 0 if all(entry.get("returncode") == 0 for entry in devices.values()) else 2


def build_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("doctor", help="只读枚举音频工具/设备和配置状态，不联网")
    raw = actions.add_parser("import-raw", help="离线导入已验证的 circle6 八路原始 PCM，导出单声道与回放 WAV")
    raw.add_argument("pcm", type=Path)
    raw.add_argument("--channel", type=int, choices=range(1, 7), default=1)
    raw.add_argument("--expected-seconds", type=float)
    raw.add_argument("--output-dir", type=Path, default=ROOT / "results/audio-day1")
    inspect = actions.add_parser("inspect", help="检查已有 WAV 的格式、音量与摘要")
    inspect.add_argument("wav", type=Path)
    play = actions.add_parser("play", help="从机器人扬声器播放指定 WAV")
    play.add_argument("wav", type=Path)
    play.add_argument("--speaker", default=DEFAULT_SPEAKER)
    for name in ("record", "transcribe", "listen"):
        action = actions.add_parser(name, help={
            "record": "仅录制 WAV 并落盘，不联网",
            "transcribe": "将指定 WAV 发送到所配置的云端 ASR",
            "listen": "可选播报预录问题，再录音并发送到云端 ASR",
        }[name])
        action.add_argument("--output-dir", type=Path, default=ROOT / "results/audio-day1")
        action.add_argument("--question", default="", help="本轮问题文字，仅作审计记录")
        if name == "transcribe":
            action.add_argument("--wav", type=Path, required=True)
        else:
            action.add_argument("--seconds", type=int, default=5, choices=range(1, 31), metavar="1..30")
            action.add_argument("--mic", default=DEFAULT_MIC)
        if name == "listen":
            action.add_argument("--prompt-wav", type=Path)
            action.add_argument("--speaker", default=DEFAULT_SPEAKER)
    return parser


def import_raw(args):
    directory = None
    audit = {"schema_version": "audio-raw-import-v1", "created_at": time.time(),
             "status": "started", "source": "imported_factory_raw", "captured_live": False,
             "source_pcm": str(args.pcm.resolve()), "selected_channel": args.channel,
             "hardware_acceptance": "requires_human_listening",
             "semantic_interpretation": "not_implemented"}
    try:
        session_id, directory = new_session(args.output_dir)
        audit["session_id"] = session_id
        save_audit(directory, audit)
        converted = import_circle6_raw(args.pcm, directory, args.channel, args.expected_seconds)
        audit.update(asdict(converted))
        audit.update(status="converted", finished_at=time.time())
        save_audit(directory, audit)
        print_json({**audit, "audit_path": str(directory / "session.json")})
        return 0
    except (AudioError, OSError) as exc:
        audit.update(status="error", error_code=str(exc) if isinstance(exc, AudioError) else "audio_io_error",
                     finished_at=time.time())
        if directory:
            try:
                save_audit(directory, audit)
                audit["audit_path"] = str(directory / "session.json")
            except OSError:
                audit["audit_write_error"] = True
        print_json(audit)
        return 2


def main(argv=None):
    args = build_parser().parse_args(argv)
    if args.command == "doctor":
        return doctor()
    if args.command == "import-raw":
        return import_raw(args)
    try:
        if args.command == "inspect":
            print_json(asdict(inspect_wav(args.wav)))
            return 0
        if args.command == "play":
            info = AlsaWavAudio(speaker=args.speaker).play(args.wav)
            print_json({"status": "played", "audio": asdict(info)})
            return 0
    except (AudioError, OSError) as exc:
        print_json({"status": "error", "error_code": str(exc) if isinstance(exc, AudioError) else "audio_io_error"})
        return 2

    directory = None
    audit = {"schema_version": "audio-day1-v1", "created_at": time.time(),
             "question": args.question, "status": "started", "prompt_status": "not_played",
             "source": "imported_wav" if args.command == "transcribe" else "real_alsa",
             "semantic_interpretation": "not_implemented_day1",
             "hardware_acceptance": "requires_human_listening"}
    try:
        session_id, directory = new_session(args.output_dir)
        audit["session_id"] = session_id
        save_audit(directory, audit)
        # Fail preflight before recording/playing when cloud credentials are absent.
        client = QwenAsrClient(AsrConfig.from_environment()) if args.command != "record" else None
        if args.command == "transcribe":
            source_info = inspect_wav(args.wav)
            target = directory / "audio.wav"
            shutil.copyfile(source_info.path, target)
            info = inspect_wav(target)
            if info.sha256 != source_info.sha256:
                raise AudioError("audio_changed_during_import")
        else:
            audio = AlsaWavAudio(mic=args.mic, speaker=getattr(args, "speaker", DEFAULT_SPEAKER))
            prompt = getattr(args, "prompt_wav", None)
            if prompt:
                if not args.question.strip():
                    raise AudioError("question_required_for_prompt")
                audit["prompt_audio"] = asdict(audio.play(prompt))
                audit["prompt_status"] = "played"
                audit["prompt_finished_at"] = time.time()
                save_audit(directory, audit)
            print("开始录音，请现在说话（{} 秒）。".format(args.seconds), file=sys.stderr, flush=True)
            info, capture = audio.record(directory, args.seconds)
            audit["capture"] = capture
        audit["audio"] = asdict(info)
        audit["status"] = "recorded"
        save_audit(directory, audit)
        if client:
            response = client.transcribe(info.path, expected_sha256=info.sha256)
            audit["asr"] = asdict(response)
            audit["status"] = response.status
        audit["finished_at"] = time.time()
        save_audit(directory, audit)
        print_json({**audit, "audit_path": str(directory / "session.json")})
        return {"recorded": 0, "transcribed": 0, "no_transcript": 3}.get(audit["status"], 2)
    except (AudioError, OSError) as exc:
        audit.update(status="error", error_code=str(exc) if isinstance(exc, AudioError) else "audio_io_error",
                     finished_at=time.time())
        if directory:
            try:
                save_audit(directory, audit)
                audit["audit_path"] = str(directory / "session.json")
            except OSError:
                audit["audit_write_error"] = True
        print_json(audit)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
