"""
Ubuntu 22.04 (x86_64 RKNN-Toolkit2) 端侧 INT8 模型转换脚本：
将 `stage1_v2_yolov8n.onnx`（或后续全量阶段 ONNX）按与 `RknnVisionBackend` 完全一致的
`640x640 RGB letterbox (pad=114)` 预处理方式生成纯净训练集校准图，并导出为 RK3588 `.rknn`。

设计约束：
1. 自动将 Windows 训练机生成的 `calib_images_train_only.txt` 中的路径重映射为当前
   Linux/Windows 仓库内的实际文件位置；
2. 严禁任何 `val/` 或 `test/` 样本混入校准集（含文件名与父目录双重校验）；
3. 输出可审计的 `rknn_manifest.json`（工具版本、SHA256、类别顺序、量化类型、预处理参数）。
4. 支持 `--prepare-only` 在无 `rknn-toolkit2` 的宿主机提前验证路径映射与 letterbox 校准集生成。
"""

import argparse
import hashlib
import json
from pathlib import Path, PureWindowsPath
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.prepare_yolo_dataset import load_yolo_classes  # noqa: E402
from src.robotclaw.rknn_vision import preprocess_letterbox  # noqa: E402


DEFAULT_ONNX = REPO_ROOT / "results/yolo_runs/stage1_v2/stage1_v2_yolov8n.onnx"
DEFAULT_CALIB_TXT = REPO_ROOT / "results/yolo_runs/stage1_v2/calib_images_train_only.txt"
DEFAULT_CLASSES_YAML = REPO_ROOT / "config/yolo_classes.yaml"
DEFAULT_SPLIT_MANIFEST = REPO_ROOT / "results/yolo_dataset_stage1/split_manifest.json"
DEFAULT_OUTPUT_RKNN = REPO_ROOT / "results/yolo_runs/stage1_v2/stage1_v2_rk3588_int8.rknn"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _extract_relative_candidates(raw_line: str) -> List[Path]:
    """从 Windows 或 Linux 绝对/相对路径中提取常见仓库内相对后缀。"""
    text = raw_line.strip().strip('"').strip("'")
    if not text:
        return []
    norm = text.replace("\\", "/")
    parts = [p for p in PureWindowsPath(text).parts if p not in ("/", "\\") and not p.endswith(":")]
    candidates: List[Path] = [Path(norm)]
    for marker in ("results/", "images/", "data/"):
        idx = norm.lower().find(marker)
        if idx >= 0:
            candidates.append(Path(norm[idx:]))
    if len(parts) >= 3:
        candidates.append(Path(*parts[-3:]))
    if parts:
        candidates.append(Path(parts[-1]))
    return candidates


def resolve_calib_paths(
    calib_txt: Path,
    repo_root: Path = REPO_ROOT,
    calib_dir: Optional[Path] = None,
    split_manifest_path: Optional[Path] = DEFAULT_SPLIT_MANIFEST,
) -> List[Path]:
    """
    将校准清单（可能含跨平台绝对路径）解析为本机可读路径，
    并强制阻断任何来自 `val` 或 `test` 划分的图像进入 INT8 校准。
    """
    raw_lines = [
        line.strip()
        for line in calib_txt.read_text(encoding="utf-8").splitlines()
        if line.strip() and not line.strip().startswith("#")
    ]
    if not raw_lines:
        raise ValueError(f"Calibration list is empty: {calib_txt}")

    forbidden_capture_ids = set()
    if split_manifest_path is not None and split_manifest_path.is_file():
        split_data = json.loads(split_manifest_path.read_text(encoding="utf-8"))
        for split_name in ("val", "test"):
            split_info = (split_data.get("splits") or {}).get(split_name) or {}
            for cid in split_info.get("capture_ids", []):
                forbidden_capture_ids.add(str(cid))

    resolved: List[Path] = []
    search_roots = [repo_root, calib_txt.parent]
    if calib_dir is not None:
        search_roots.insert(0, calib_dir)

    for line in raw_lines:
        found: Optional[Path] = None
        for cand in _extract_relative_candidates(line):
            if cand.is_absolute() and cand.is_file():
                found = cand.resolve()
                break
            for root in search_roots:
                joined = root / cand
                if joined.is_file():
                    found = joined.resolve()
                    break
            if found is not None:
                break

        if found is None:
            raise FileNotFoundError(
                f"Cannot resolve calibration image {line!r} under repo_root={repo_root} or calib_dir={calib_dir}"
            )

        norm_parts = {p.lower() for p in found.parts}
        if "val" in norm_parts or "test" in norm_parts:
            raise ValueError(f"Calibration leak blocked (val/test path): {found}")
        stem_base = found.stem[:-4] if found.stem.endswith("_rgb") else found.stem
        if stem_base in forbidden_capture_ids:
            raise ValueError(f"Calibration leak blocked (val/test capture_id): {found}")
        resolved.append(found)

    return resolved


def prepare_letterbox_calib_dataset(
    image_paths: Sequence[Path],
    output_dir: Path,
    input_size: Tuple[int, int] = (640, 640),
) -> Tuple[Path, List[Path]]:
    """
    按 `preprocess_letterbox(..., normalize=False, layout='nhwc')` 生成固定 640x640 RGB 校准 PNG 与 dataset.txt。
    保证量化校准阶段的裁剪填充比例与实机 `RknnVisionBackend` 完全一致（pad=114）。
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    calib_img_dir = output_dir / "calib_letterbox_640"
    calib_img_dir.mkdir(parents=True, exist_ok=True)

    prepared_paths: List[Path] = []
    for idx, src_path in enumerate(image_paths):
        rgb = np.asarray(Image.open(src_path).convert("RGB"))
        tensor_nhwc, _ = preprocess_letterbox(
            rgb,
            input_size=input_size,
            normalize=False,
            layout="nhwc",
        )
        canvas_rgb = tensor_nhwc[0]
        dst_path = (calib_img_dir / f"{idx:03d}_{src_path.stem}.png").resolve()
        Image.fromarray(canvas_rgb, mode="RGB").save(dst_path)
        prepared_paths.append(dst_path)

    dataset_txt = (output_dir / "calib_letterbox_dataset.txt").resolve()
    dataset_txt.write_text(
        "\n".join(str(p) for p in prepared_paths) + "\n",
        encoding="utf-8",
    )
    return dataset_txt, prepared_paths


def _detect_rknn_toolkit_version() -> Optional[str]:
    try:
        from importlib.metadata import version

        return version("rknn-toolkit2")
    except Exception:
        return None


def export_onnx_to_rknn(
    onnx_path: Path,
    output_rknn: Path,
    calib_txt: Path,
    classes_yaml: Path = DEFAULT_CLASSES_YAML,
    stage: str = "stage1",
    target_platform: str = "rk3588",
    quantized_dtype: str = "asymmetric_quantized-8",
    do_quantization: bool = True,
    input_size: Tuple[int, int] = (640, 640),
    calib_dir: Optional[Path] = None,
    split_manifest_path: Optional[Path] = DEFAULT_SPLIT_MANIFEST,
    prepare_only: bool = False,
    verbose: bool = True,
) -> Dict[str, Any]:
    """执行校准集校验、640x640 letterbox 预处理并在可用的 RKNN-Toolkit2 环境下导出 `.rknn`。"""
    if not onnx_path.is_file():
        raise FileNotFoundError(f"ONNX model not found: {onnx_path}")

    classes = load_yolo_classes(classes_yaml, stage=stage)
    class_names = [str(c["name"]) for c in classes]
    resolved_calib = resolve_calib_paths(
        calib_txt,
        repo_root=REPO_ROOT,
        calib_dir=calib_dir,
        split_manifest_path=split_manifest_path,
    )

    work_dir = output_rknn.parent
    dataset_txt, prepared_paths = prepare_letterbox_calib_dataset(
        resolved_calib,
        output_dir=work_dir,
        input_size=input_size,
    )

    manifest: Dict[str, Any] = {
        "schema_version": "evibot_rknn_manifest_v1",
        "stage": stage,
        "target_platform": target_platform,
        "quantization": {
            "enabled": bool(do_quantization),
            "dtype": quantized_dtype if do_quantization else "fp16",
            "calib_list_source": str(calib_txt),
            "calib_dataset_txt": str(dataset_txt),
            "calib_image_count": len(prepared_paths),
            "train_only_verified": True,
        },
        "input_size": [int(input_size[0]), int(input_size[1])],
        "preprocess": {
            "color_space": "RGB",
            "letterbox_pad_value": 114,
            "layout": "NHWC uint8",
            "mean_values": [0, 0, 0],
            "std_values": [255, 255, 255],
            "quant_img_RGB2BGR": False,
        },
        "class_names": class_names,
        "onnx_path": str(onnx_path.resolve()),
        "onnx_sha256": sha256_file(onnx_path),
        "rknn_path": str(output_rknn.resolve()),
        "rknn_sha256": None,
        "rknn_toolkit2_version": _detect_rknn_toolkit_version(),
        "status": "prepared_only" if prepare_only else "pending",
    }

    if prepare_only:
        manifest_path = work_dir / "rknn_manifest.json"
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return manifest

    try:
        from rknn.api import RKNN
    except ImportError as exc:
        raise RuntimeError(
            "rknn-toolkit2 (`from rknn.api import RKNN`) is not installed in this environment. "
            "Run this script inside the Ubuntu 22.04 RKNN VM, or pass --prepare-only to stage calibration files."
        ) from exc

    rknn = RKNN(verbose=verbose)
    try:
        ret = rknn.config(
            mean_values=[[0, 0, 0]],
            std_values=[[255, 255, 255]],
            quant_img_RGB2BGR=False,
            quantized_dtype=quantized_dtype,
            target_platform=target_platform,
        )
        if ret != 0:
            raise RuntimeError(f"rknn.config failed with code {ret}")

        ret = rknn.load_onnx(model=str(onnx_path))
        if ret != 0:
            raise RuntimeError(f"rknn.load_onnx failed with code {ret}")

        ret = rknn.build(
            do_quantization=do_quantization,
            dataset=str(dataset_txt) if do_quantization else None,
        )
        if ret != 0:
            raise RuntimeError(f"rknn.build failed with code {ret}")

        output_rknn.parent.mkdir(parents=True, exist_ok=True)
        ret = rknn.export_rknn(str(output_rknn))
        if ret != 0:
            raise RuntimeError(f"rknn.export_rknn failed with code {ret}")
    finally:
        rknn.release()

    manifest["rknn_sha256"] = sha256_file(output_rknn)
    manifest["status"] = "exported"
    manifest_path = work_dir / "rknn_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description="Export EviBot YOLOv8 ONNX to RK3588 INT8 RKNN.")
    parser.add_argument("--onnx", type=Path, default=DEFAULT_ONNX)
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT_RKNN)
    parser.add_argument("--calib-txt", type=Path, default=DEFAULT_CALIB_TXT)
    parser.add_argument("--calib-dir", type=Path, default=None, help="Optional extra folder to search calibration images.")
    parser.add_argument("--classes-yaml", type=Path, default=DEFAULT_CLASSES_YAML)
    parser.add_argument("--split-manifest", type=Path, default=DEFAULT_SPLIT_MANIFEST)
    parser.add_argument("--stage", choices=["stage1", "stage2"], default="stage1")
    parser.add_argument("--target-platform", default="rk3588")
    parser.add_argument("--quantized-dtype", default="asymmetric_quantized-8")
    parser.add_argument("--fp16", action="store_true", help="Disable INT8 quantization and build FP16 RKNN.")
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--prepare-only", action="store_true", help="Only resolve and generate 640x640 letterbox calibration PNGs + manifest.")
    parser.add_argument("--quiet", action="store_true")
    args = parser.parse_args()

    manifest = export_onnx_to_rknn(
        onnx_path=args.onnx,
        output_rknn=args.output,
        calib_txt=args.calib_txt,
        classes_yaml=args.classes_yaml,
        stage=args.stage,
        target_platform=args.target_platform,
        quantized_dtype=args.quantized_dtype,
        do_quantization=not args.fp16,
        input_size=(args.imgsz, args.imgsz),
        calib_dir=args.calib_dir,
        split_manifest_path=args.split_manifest if args.split_manifest.is_file() else None,
        prepare_only=args.prepare_only,
        verbose=not args.quiet,
    )
    print(json.dumps(manifest, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
