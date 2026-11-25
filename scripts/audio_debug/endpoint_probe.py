#!/usr/bin/env python3
"""Replay a saved circle6 PCM through a local endpoint baseline, without cloud."""

import argparse
from dataclasses import asdict
import hashlib
import json
from pathlib import Path
import sys

SOURCE_PATH = Path(__file__).resolve()
ROOT = SOURCE_PATH.parents[2] if SOURCE_PATH.is_file() else None
if ROOT is not None and (ROOT / "src").is_dir() and str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from src.robotclaw.audio_io import AudioError
from src.robotclaw.raw_audio import MAX_RAW_BYTES
from src.robotclaw.speech_endpoint import Circle6Stream, EnergyClassifier, SpeechEndpointer


def replay(path, channel=1, classifier=None):
    stream = Circle6Stream(channel)
    classifier = classifier or EnergyClassifier()
    endpoint = SpeechEndpointer(classifier)
    digest = hashlib.sha256()
    total = 0
    with Path(path).open("rb") as source:
        while raw := source.read(4096):
            if total == 0 and raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
                raise AudioError("raw_pcm_requires_headerless_input")
            total += len(raw)
            if total > MAX_RAW_BYTES:
                raise AudioError("raw_pcm_too_large")
            digest.update(raw)
            endpoint.feed(stream.feed(raw))
    stream.finish()
    if not total:
        raise AudioError("raw_pcm_empty")
    return {"schema_version": "endpoint-replay-v1", "source_sha256": digest.hexdigest(),
            "source_bytes": total, "source_duration_s": stream.frames / 16000,
            "selected_channel": channel, "classifier": classifier.name,
            "classifier_threshold": classifier.threshold, "config": asdict(endpoint.config),
            "vad_statistics": classifier.statistics() if hasattr(classifier, "statistics") else {},
            **endpoint.snapshot(), "captured_live": False, "cloud_called": False,
            "hardware_stop_verified": False,
            "limitation": "saved_audio_replay_does_not_stop_robot_or_prove_speech_accuracy"}


def main(argv=None):
    parser = argparse.ArgumentParser(description="本地回放停录策略；不联网、不读取密钥、不操作声卡")
    parser.add_argument("raw_pcm", type=Path, help="已保存的八路交织 PCM16LE/16kHz 文件")
    parser.add_argument("--channel", type=int, choices=range(1, 7), default=1)
    parser.add_argument("--vad-model", type=Path)
    args = parser.parse_args(argv)
    try:
        classifier = None
        if args.vad_model:
            from src.robotclaw.silero_vad import SileroClassifier
            classifier = SileroClassifier(args.vad_model)
        print(json.dumps(replay(args.raw_pcm, args.channel, classifier), ensure_ascii=False, indent=2))
        return 0
    except (OSError, AudioError) as exc:
        code = str(exc) if isinstance(exc, AudioError) else "raw_pcm_unreadable"
        print(json.dumps({"error_code": code}, ensure_ascii=False))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
