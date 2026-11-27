"""Validate the field-tested V11 files before installation or service launch."""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import sys

MODEL_SHA256 = "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3"


def sha256_file(path):
    h = hashlib.sha256()
    with Path(path).open("rb") as f:
        while block := f.read(1024*1024):
            h.update(block)
    return h.hexdigest()


def verify_release(release, overlay, assets, expected):
    for name, digest in expected.items():
        relative = PurePosixPath(name)
        if relative.is_absolute() or ".." in relative.parts:
            raise ValueError("boot_release_manifest_path_invalid")
        path = release / name
        if path.is_symlink() or not path.is_file() or sha256_file(path) != digest:
            raise ValueError("field_tested_v11_file_missing_or_changed:"+name)
    required = [overlay/"source-manifest.json",
                overlay/"install/evibot_mic_stream/lib/evibot_mic_stream/wheeltec_m2n",
                assets/"runtime/onnxruntime/__init__.py", assets/"runtime/numpy/__init__.py"]
    if any(not p.is_file() for p in required):
        raise ValueError("existing_overlay_or_vad_runtime_missing")
    if not os.access(required[1], os.X_OK):
        raise ValueError("existing_mic_executable_not_executable")
    if sha256_file(assets/"models/silero_vad.onnx") != MODEL_SHA256:
        raise ValueError("vad_model_hash_mismatch")


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 3:
        print("用法：verify_boot_release.py V11目录 overlay目录 VAD目录")
        return 2
    try:
        release, overlay, assets = (Path(p).resolve() for p in args)
        expected = json.loads((Path(__file__).parent/"frozen-v11.json").read_text(encoding="utf-8"))["files"]
        verify_release(release, overlay, assets, expected)
        print("已核对实机验证的 V11 程序与已有音频资源；未联网。", flush=True)
        return 0
    except (OSError, ValueError, KeyError):
        print("V11 资源校验未通过；请核对版本、overlay 与 VAD 资源，未启动硬件。", flush=True)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
