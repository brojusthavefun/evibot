#!/usr/bin/env bash
# Install only into this audio bundle's new runtime directory, from local wheels.
set -eo pipefail
audio_vad_tools="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
python3 - <<'PY'
import platform, sys
if platform.system() != 'Linux' or platform.machine() != 'aarch64' or sys.version_info[:2] != (3, 10):
    raise SystemExit('本离线依赖包仅用于 Linux ARM64 / Python 3.10。')
PY
cd "$audio_vad_tools"
python3 - <<'PY'
import hashlib, json
from pathlib import Path
root = Path.cwd()
data = json.loads((root/'bundle-manifest.json').read_text())
for name, expected in data['files_sha256'].items():
    path = (root/name).resolve()
    if root not in path.parents or not path.is_file():
        raise SystemExit('文件缺失或路径错误：'+name)
    if hashlib.sha256(path.read_bytes()).hexdigest() != expected:
        raise SystemExit('文件摘要不一致：'+name)
print('离线包摘要核对通过。')
PY
audio_vad_runtime="$audio_vad_tools/runtime"
audio_vad_check() {
    env PYTHONPATH="$1${PYTHONPATH:+:$PYTHONPATH}" \
        python3 - "$audio_vad_tools/mic_endpoint_probe.pyz" "$audio_vad_tools/models/silero_vad.onnx" <<'PY'
import sys
sys.path.insert(0, sys.argv[1])
import numpy, onnxruntime
from src.robotclaw.silero_vad import SileroClassifier
if (numpy.__version__, onnxruntime.__version__) != ('1.26.4', '1.20.1'):
    raise SystemExit('独立依赖版本不符。')
vad = SileroClassifier(sys.argv[2])
for _ in range(32):
    if vad(bytes(640)):
        raise SystemExit('静音自检未通过。')
print('本地 VAD 导入、模型校验与静音推理通过。')
print(vad.statistics())
PY
}
if [[ -e "$audio_vad_runtime" ]]; then
    audio_vad_check "$audio_vad_runtime"
else
    audio_vad_stage="$(mktemp -d "$audio_vad_tools/runtime-staging-XXXXXX")"
    python3 -m pip install --no-index --find-links "$audio_vad_tools/wheelhouse" \
        --target "$audio_vad_stage" --no-compile -r "$audio_vad_tools/requirements-vad.txt"
    audio_vad_check "$audio_vad_stage"
    mv -- "$audio_vad_stage" "$audio_vad_runtime"
fi
printf '\n独立依赖已就绪。今后启动测试会复用，不必重复安装。\n'
