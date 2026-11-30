#!/usr/bin/env python3
"""Build the standalone audio zipapp from explicit sources and local dependencies."""

import argparse
import ast
import hashlib
import json
from pathlib import Path
import zipfile


def main(argv=None):
    parser = argparse.ArgumentParser(description="打包纯音频联调工具；不联网、不读取密钥")
    parser.add_argument("--deps", required=True, type=Path, help="pip --target 安装 websocket-client 的目录")
    parser.add_argument("--output", required=True, type=Path, help="新 .pyz 路径，拒绝覆盖已有文件")
    args = parser.parse_args(argv)
    repo = Path(__file__).resolve().parents[2]
    # Package metadata is executable build input: AST validation alone is insufficient.
    try:
        from .prepare_mic_stream import PACKAGE, validate_manifest
    except ImportError:
        from prepare_mic_stream import PACKAGE, validate_manifest
    validate_manifest(PACKAGE)
    dependency = args.deps.resolve()
    distributions = list(dependency.glob("websocket_client-*.dist-info"))
    if not (dependency / "websocket/__init__.py").is_file() or len(distributions) != 1:
        parser.error("依赖目录中需要唯一一套 websocket-client 和许可证元数据")
    sources = {
        "omni_probe.py": repo / "scripts/audio_debug/omni_probe.py",
        "wake_assistant.py": repo / "scripts/audio_debug/wake_assistant.py",
        "mic_bridge.py": repo / "scripts/audio_debug/mic_bridge.py",
        "vision_capture.py": repo / "scripts/audio_debug/vision_capture.py",
        "camera_snapshot.py": repo / "scripts/audio_debug/camera_snapshot.py",
        "camera_tool.py": repo / "scripts/audio_debug/camera_tool.py",
        "omni_transcription.py": repo / "scripts/audio_debug/omni_transcription.py",
        "tls_connector.py": repo / "scripts/audio_debug/tls_connector.py",
        "src/robotclaw/help_intent.py": repo / "src/robotclaw/help_intent.py",
        "inquiry_probe.py": repo / "scripts/audio_debug/inquiry_probe.py",
        "transcribe_saved_answer.py": repo / "scripts/audio_debug/transcribe_saved_answer.py",
        "unified_voice.py": repo / "scripts/audio_debug/unified_voice.py",
        "inquiry_client.py": repo / "scripts/audio_debug/inquiry_client.py",
        "prepare_mic_stream.py": repo / "scripts/audio_debug/prepare_mic_stream.py",
        "endpoint_probe.py": repo / "scripts/audio_debug/endpoint_probe.py",
        "live_endpoint_check.py": repo / "scripts/audio_debug/live_endpoint_check.py",
        "src/robotclaw/__init__.py": repo / "src/robotclaw/__init__.py",
        "src/robotclaw/interface.py": repo / "src/robotclaw/interface.py",
        "src/robotclaw/audio_io.py": repo / "src/robotclaw/audio_io.py",
        "src/robotclaw/raw_audio.py": repo / "src/robotclaw/raw_audio.py",
        "src/robotclaw/speech_endpoint.py": repo / "src/robotclaw/speech_endpoint.py",
        "src/robotclaw/silero_vad.py": repo / "src/robotclaw/silero_vad.py",
        "src/robotclaw/voice_inquiry.py": repo / "src/robotclaw/voice_inquiry.py",
        "src/robotclaw/voice_inquiry_executor.py": repo / "src/robotclaw/voice_inquiry_executor.py",
        "src/robotclaw/voice_controller.py": repo / "src/robotclaw/voice_controller.py",
        "src/robotclaw/voice_inquiry_ipc.py": repo / "src/robotclaw/voice_inquiry_ipc.py",
    }
    entries = {name: path.read_bytes() for name, path in sources.items()}
    entries["src/__init__.py"] = b"# Standalone audio package marker.\n"
    entries["__main__.py"] = (
        "import sys\nimport omni_probe\n"
        "for flag, name in [('--prepare-mic-stream', 'prepare_mic_stream'), "
        "('--endpoint-check', 'endpoint_probe'), ('--live-endpoint-check', 'live_endpoint_check'), "
        "('--inquiry-check', 'inquiry_probe'), ('--transcribe-answer', 'transcribe_saved_answer'), "
        "('--inquire', 'inquiry_client')]:\n"
        "    if sys.argv[1:2] == [flag]:\n"
        "        from importlib import import_module\n"
        "        raise SystemExit(import_module(name).main(sys.argv[2:]))\n"
        "if sys.argv[1:2] == ['--wake-chat']:\n"
        "    import wake_assistant\n"
        "    raise SystemExit(wake_assistant.main(sys.argv[2:]))\n"
        "raise SystemExit(omni_probe.main())\n").encode()
    for folder in (dependency / "websocket", distributions[0]):
        for path in sorted(folder.rglob("*")):
            if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                entries[path.relative_to(dependency).as_posix()] = path.read_bytes()
    entries["USAGE.md"] = (repo / "docs/wake_assistant.md").read_bytes()
    entries["CREDENTIALS.md"] = (repo / "docs/omni_probe.md").read_bytes()
    entries["ENDPOINT.md"] = (repo / "docs/audio_endpoint_check.md").read_bytes()
    entries["CONTINUOUS.md"] = (repo / "docs/continuous_voice.md").read_bytes()
    for name, data in entries.items():
        if name.endswith(".py"):
            ast.parse(data.decode("utf-8-sig"), feature_version=(3, 10))
    output = args.output.resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as f:
        with zipfile.ZipFile(f, "w", compression=zipfile.ZIP_DEFLATED) as z:
            for name, data in entries.items():
                z.writestr(name, data)
    manifest = {"artifact": str(output), "sha256": hashlib.sha256(output.read_bytes()).hexdigest(),
                "bytes": output.stat().st_size, "dependency": distributions[0].name,
                "source_sha256": {name: hashlib.sha256(entries[name]).hexdigest() for name in sources},
                "real_credentials_embedded": False, "hardware_validation": "not_run_by_builder"}
    output.with_suffix(".manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
