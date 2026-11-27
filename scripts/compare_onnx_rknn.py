"""
Ubuntu 22.04 虚拟机 / RK3588 真机 ONNX vs RKNN 同一冻结输入一致性比对脚本。

严格对齐 `docs/分工清单.md` 第 110、112 行要求：
1. 在同一组冻结输入（如 `val` / `test` 图像及可选对齐深度图）上比较 ONNX (FP32) 与
   RKNN (x86 模拟器 `target=None` 或 RK3588 板端 `RKNNLite`) 的输出：
   - 类别 Top-1 一致率、检出框数量对比、匹配框 IoU 与置信度偏差；
   - 通过 `build_vision_output` 后的正常/异常语义状态 (`status`) 一致率与漂移明细；
2. 记录预热后纯模型推理耗时与含前/后处理及深度评估在内的端到端链路耗时 (`p50` / `p95` ms)；
3. 输出结构化 JSON 报告，供 `G2/G3` 验收与 `daily_progress_log.md` 证据存档。
"""

import argparse
import json
from pathlib import Path
import sys
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.export_rknn_stage1 import build_rknn_for_yolov8  # noqa: E402
from scripts.prepare_yolo_dataset import load_yolo_classes  # noqa: E402
from src.robotclaw.interface import DetectionItem  # noqa: E402
from src.robotclaw.rknn_vision import (  # noqa: E402
    _box_iou,
    assess_visual_frame_quality,
    build_vision_output,
    decode_yolo_detections,
    preprocess_letterbox,
    _max_subthreshold_hazard_score,
)


DEFAULT_ONNX = REPO_ROOT / "results/yolo_runs/stage1_v2/stage1_v2_yolov8n.onnx"
DEFAULT_RKNN = REPO_ROOT / "results/yolo_runs/stage1_v2/stage1_v2_rk3588_int8.rknn"
DEFAULT_VAL_DIR = REPO_ROOT / "results/yolo_dataset_stage1/images/val"
DEFAULT_CLASSES_YAML = REPO_ROOT / "config/yolo_classes.yaml"
DEFAULT_REPORT_JSON = REPO_ROOT / "results/yolo_runs/stage1_v2/onnx_vs_rknn_parity.json"


def infer_target_from_filename(name: str) -> str:
    """从采集文件名 `g01_fallen_cup_abnormal_...` 推断巡检 target_id；未知时返回 `fallen_cup` 作兜底测试。"""
    lower = name.lower()
    for target in (
        "floor_obstacles",
        "corridor_passage",
        "fallen_cup",
        "heater_appliance",
        "person_lying",
        "front_door",
        "gas_stove",
    ):
        if f"_{target}_" in lower or lower.startswith(f"{target}_"):
            return target
    return "fallen_cup"


def summarize_latencies(latencies_ms: Sequence[float]) -> Dict[str, Optional[float]]:
    if not latencies_ms:
        return {"count": 0, "p50_ms": None, "p95_ms": None, "mean_ms": None}
    arr = np.asarray(latencies_ms, dtype=np.float64)
    return {
        "count": int(arr.size),
        "p50_ms": round(float(np.percentile(arr, 50)), 3),
        "p95_ms": round(float(np.percentile(arr, 95)), 3),
        "mean_ms": round(float(np.mean(arr)), 3),
    }


def match_detections(
    ref_dets: Sequence[DetectionItem],
    cand_dets: Sequence[DetectionItem],
    iou_threshold: float = 0.50,
) -> Tuple[List[Dict[str, Any]], int, int]:
    """按同类别贪心最大 IoU 配对两组检测框，量化 INT8 量化带来的框偏移与置信度漂移。"""
    used_cand = set()
    matches: List[Dict[str, Any]] = []
    for ref in ref_dets:
        best_idx = None
        best_iou = -1.0
        for j, cand in enumerate(cand_dets):
            if j in used_cand or cand.label != ref.label:
                continue
            iou = _box_iou(ref.bbox, cand.bbox)
            if iou >= iou_threshold and iou > best_iou:
                best_iou = iou
                best_idx = j
        if best_idx is not None:
            used_cand.add(best_idx)
            cand = cand_dets[best_idx]
            matches.append({
                "label": ref.label,
                "iou": round(float(best_iou), 4),
                "onnx_conf": round(float(ref.confidence), 4),
                "rknn_conf": round(float(cand.confidence), 4),
                "abs_conf_diff": round(abs(float(ref.confidence) - float(cand.confidence)), 4),
            })
    unmatched_ref = len(ref_dets) - len(matches)
    unmatched_cand = len(cand_dets) - len(matches)
    return matches, unmatched_ref, unmatched_cand


def _decode_pipeline(
    raw_output: Any,
    lb_info: Any,
    rgb: np.ndarray,
    depth: Optional[np.ndarray],
    target_name: str,
    class_names: Sequence[str],
    conf_threshold: float,
    iou_threshold: float,
) -> Dict[str, Any]:
    dets = decode_yolo_detections(
        raw_output,
        lb_info,
        class_names=class_names,
        conf_threshold=conf_threshold,
        iou_threshold=iou_threshold,
        yolo_format="auto",
        depth_map=depth,
    )
    sub_max = _max_subthreshold_hazard_score(
        raw_output,
        target_name=target_name,
        class_names=class_names,
        conf_threshold=conf_threshold,
        yolo_format="auto",
    )
    quality = assess_visual_frame_quality(rgb, depth=depth, subthreshold_hazard_max=sub_max)
    vision_out = build_vision_output(
        target_name,
        dets,
        occlusion=quality["occlusion"],
        frame_clear=quality["frame_clear"],
        clear_confidence=quality["clear_confidence"],
        clear_depth_m=quality["clear_depth_m"],
        frame_quality=quality,
    )
    return {
        "raw_detections": dets,
        "vision_output": vision_out,
        "top1_label": dets[0].label if dets else "__none__",
        "status": vision_out.scene_graph.get("status"),
    }


def make_onnx_runner(onnx_path: Path) -> Callable[[np.ndarray], Any]:
    import onnxruntime as ort

    session = ort.InferenceSession(str(onnx_path), providers=["CPUExecutionProvider"])
    input_name = session.get_inputs()[0].name

    def _run(tensor_nchw: np.ndarray) -> Any:
        return session.run(None, {input_name: tensor_nchw})[0]

    return _run


def make_rknn_runner(
    rknn_path: Path,
    runtime: str = "sim",
    core_mask: int = 0,
    onnx_path: Optional[Path] = None,
    calib_dataset_txt: Optional[Path] = None,
    quant_mode: str = "hybrid_head",
    quantized_dtype: str = "asymmetric_quantized-8",
    target_platform: str = "rk3588",
) -> Tuple[Callable[[np.ndarray], Any], Callable[[], None], str]:
    """
    创建 RKNN 推理闭包：
    - `sim`：x86_64 虚拟机中使用 `rknn.api.RKNN` 复用 `build_rknn_for_yolov8`（默认 `hybrid_head`）并调用 `init_runtime(target=None)` 模拟器
      （RKNN-Toolkit2 2.3.x 禁止对 `load_rknn` 载入的 `.rknn` 调用模拟器）；
    - `npu`：RK3588 板端使用 `rknnlite.api.RKNNLite` 加载 `.rknn` 并调用真实 NPU 推理。
    """
    if runtime == "npu":
        from rknnlite.api import RKNNLite

        rknn = RKNNLite()
        if rknn.load_rknn(str(rknn_path)) != 0:
            raise RuntimeError(f"RKNNLite.load_rknn failed: {rknn_path}")
        if rknn.init_runtime(core_mask=core_mask) != 0:
            raise RuntimeError("RKNNLite.init_runtime failed")

        def _run_npu(tensor_nhwc: np.ndarray) -> Any:
            return rknn.inference(inputs=[tensor_nhwc])[0]

        return _run_npu, rknn.release, "rknnlite_npu"

    if runtime == "sim":
        from rknn.api import RKNN

        resolved_onnx = onnx_path or DEFAULT_ONNX
        if not resolved_onnx.is_file():
            raise FileNotFoundError(f"ONNX model required for RKNN simulator not found: {resolved_onnx}")
        ds_path = calib_dataset_txt
        if ds_path is None:
            candidate_ds = rknn_path.parent / "calib_letterbox_dataset.txt"
            if candidate_ds.is_file():
                ds_path = candidate_ds
        effective_mode = "fp16" if (quant_mode == "pure_int8" and (ds_path is None or not ds_path.is_file())) else quant_mode

        rknn = RKNN(verbose=False)
        build_rknn_for_yolov8(
            rknn=rknn,
            onnx_path=resolved_onnx,
            dataset_txt=ds_path,
            quant_mode=effective_mode,
            quantized_dtype=quantized_dtype,
            target_platform=target_platform,
        )
        if rknn.init_runtime(target=None) != 0:
            raise RuntimeError("RKNN.init_runtime(target=None) simulator failed")

        def _run_sim(tensor_nhwc: np.ndarray) -> Any:
            return rknn.inference(inputs=[tensor_nhwc], data_format=["nhwc"])[0]

        return _run_sim, rknn.release, f"rknn_toolkit2_simulator:{effective_mode}"

    raise ValueError(f"Unsupported runtime mode: {runtime!r}")


def _serialize_detection(det: DetectionItem) -> Dict[str, Any]:
    return {
        "label": det.label,
        "confidence": float(det.confidence),
        "bbox": [float(v) for v in det.bbox],
        "depth": float(det.depth) if det.depth is not None else None,
    }


def _deserialize_detection(item: Dict[str, Any]) -> DetectionItem:
    depth_val = item.get("depth")
    return DetectionItem(
        label=str(item["label"]),
        confidence=float(item["confidence"]),
        bbox=[float(v) for v in item["bbox"]],
        depth=float(depth_val) if depth_val is not None else None,
    )


def _index_depth_files(depth_dir: Optional[Path]) -> Dict[str, Path]:
    if depth_dir is not None and depth_dir.exists():
        return {p.name: p for p in depth_dir.rglob("*_depth_mm.png")}
    return {}


def _load_aligned_depth(img_path: Path, depth_index: Dict[str, Path]) -> Optional[np.ndarray]:
    if not depth_index:
        return None
    depth_name = img_path.name.replace("_rgb.png", "_depth_mm.png")
    dp = depth_index.get(depth_name)
    if dp is not None and dp.is_file():
        return np.asarray(Image.open(dp), dtype=np.float32) / 1000.0
    return None


def build_onnx_reference(
    image_paths: Sequence[Path],
    class_names: Sequence[str],
    onnx_runner: Callable[[np.ndarray], Any],
    depth_dir: Optional[Path] = None,
    input_size: Tuple[int, int] = (640, 640),
    conf_threshold: float = 0.45,
    iou_threshold: float = 0.45,
    warmup: int = 5,
) -> Dict[str, Any]:
    """在有 ONNXRuntime 的主机/虚拟机上冻结 ONNX 参考输出，供无 ONNXRuntime 的 RK3588 板端直接比对 NPU。"""
    if not image_paths:
        raise ValueError("No images provided for ONNX reference export")

    first_rgb = np.asarray(Image.open(image_paths[0]).convert("RGB"))
    warm_nchw, _ = preprocess_letterbox(first_rgb, input_size=input_size, normalize=True, layout="nchw")
    for _ in range(max(0, warmup)):
        onnx_runner(warm_nchw)

    depth_index = _index_depth_files(depth_dir)
    onnx_infer_ms: List[float] = []
    onnx_e2e_ms: List[float] = []
    frames: Dict[str, Any] = {}

    for img_path in image_paths:
        rgb = np.asarray(Image.open(img_path).convert("RGB"))
        depth = _load_aligned_depth(img_path, depth_index)
        target = infer_target_from_filename(img_path.name)

        t0 = time.perf_counter()
        nchw, lb_onnx = preprocess_letterbox(rgb, input_size=input_size, normalize=True, layout="nchw")
        ti0 = time.perf_counter()
        raw_onnx = onnx_runner(nchw)
        ti1 = time.perf_counter()
        res_onnx = _decode_pipeline(raw_onnx, lb_onnx, rgb, depth, target, class_names, conf_threshold, iou_threshold)
        t1 = time.perf_counter()
        onnx_infer_ms.append((ti1 - ti0) * 1000.0)
        onnx_e2e_ms.append((t1 - t0) * 1000.0)

        frames[img_path.name] = {
            "target": target,
            "top1_label": res_onnx["top1_label"],
            "status": res_onnx["status"],
            "detections": [_serialize_detection(d) for d in res_onnx["raw_detections"]],
        }

    return {
        "schema_version": "evibot_onnx_ref_v1",
        "images_evaluated": len(image_paths),
        "conf_threshold": conf_threshold,
        "iou_threshold": iou_threshold,
        "input_size": [int(input_size[0]), int(input_size[1])],
        "class_names": list(class_names),
        "latency": {
            "onnx_model_infer": summarize_latencies(onnx_infer_ms),
            "onnx_e2e_pipeline": summarize_latencies(onnx_e2e_ms),
        },
        "frames": frames,
    }


def evaluate_parity(
    image_paths: Sequence[Path],
    class_names: Sequence[str],
    onnx_runner: Optional[Callable[[np.ndarray], Any]],
    rknn_runner: Callable[[np.ndarray], Any],
    rknn_kind: str,
    depth_dir: Optional[Path] = None,
    input_size: Tuple[int, int] = (640, 640),
    conf_threshold: float = 0.45,
    iou_threshold: float = 0.45,
    warmup: int = 5,
    onnx_ref_data: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """在同一批冻结输入上逐帧比对 ONNX 与 RKNN 推理精度、语义一致性与预热后耗时。"""
    if not image_paths:
        raise ValueError("No images provided for ONNX vs RKNN comparison")
    if onnx_runner is None and onnx_ref_data is None:
        raise ValueError("Either onnx_runner or onnx_ref_data must be provided")

    first_rgb = np.asarray(Image.open(image_paths[0]).convert("RGB"))
    warm_nchw, _ = preprocess_letterbox(first_rgb, input_size=input_size, normalize=True, layout="nchw")
    warm_nhwc, _ = preprocess_letterbox(first_rgb, input_size=input_size, normalize=False, layout="nhwc")
    for _ in range(max(0, warmup)):
        if onnx_runner is not None:
            onnx_runner(warm_nchw)
        rknn_runner(warm_nhwc)

    onnx_infer_ms: List[float] = []
    onnx_e2e_ms: List[float] = []
    rknn_infer_ms: List[float] = []
    rknn_e2e_ms: List[float] = []

    top1_agreements = 0
    semantic_agreements = 0
    matched_ious: List[float] = []
    matched_conf_diffs: List[float] = []
    tensor_maes: List[float] = []
    drifts: List[Dict[str, Any]] = []
    per_image: List[Dict[str, Any]] = []

    depth_index = _index_depth_files(depth_dir)
    ref_frames = (onnx_ref_data or {}).get("frames", {})

    for img_path in image_paths:
        rgb = np.asarray(Image.open(img_path).convert("RGB"))
        depth = _load_aligned_depth(img_path, depth_index)
        target = infer_target_from_filename(img_path.name)

        raw_onnx = None
        if onnx_runner is not None:
            t0 = time.perf_counter()
            nchw, lb_onnx = preprocess_letterbox(rgb, input_size=input_size, normalize=True, layout="nchw")
            ti0 = time.perf_counter()
            raw_onnx = onnx_runner(nchw)
            ti1 = time.perf_counter()
            res_onnx = _decode_pipeline(raw_onnx, lb_onnx, rgb, depth, target, class_names, conf_threshold, iou_threshold)
            t1 = time.perf_counter()
            onnx_infer_ms.append((ti1 - ti0) * 1000.0)
            onnx_e2e_ms.append((t1 - t0) * 1000.0)
        else:
            if img_path.name not in ref_frames:
                raise KeyError(f"Image {img_path.name} missing from onnx_ref_data")
            ref_row = ref_frames[img_path.name]
            res_onnx = {
                "raw_detections": [_deserialize_detection(d) for d in ref_row.get("detections", [])],
                "top1_label": ref_row["top1_label"],
                "status": ref_row["status"],
            }

        t2 = time.perf_counter()
        nhwc, lb_rknn = preprocess_letterbox(rgb, input_size=input_size, normalize=False, layout="nhwc")
        tr0 = time.perf_counter()
        raw_rknn = rknn_runner(nhwc)
        tr1 = time.perf_counter()
        res_rknn = _decode_pipeline(raw_rknn, lb_rknn, rgb, depth, target, class_names, conf_threshold, iou_threshold)
        t3 = time.perf_counter()
        rknn_infer_ms.append((tr1 - tr0) * 1000.0)
        rknn_e2e_ms.append((t3 - t2) * 1000.0)

        mae = None
        if raw_onnx is not None:
            arr_o = np.asarray(raw_onnx, dtype=np.float32)
            arr_r = np.asarray(raw_rknn, dtype=np.float32)
            mae = float(np.mean(np.abs(arr_o - arr_r))) if arr_o.shape == arr_r.shape else None
            if mae is not None:
                tensor_maes.append(mae)

        top1_same = res_onnx["top1_label"] == res_rknn["top1_label"]
        status_same = res_onnx["status"] == res_rknn["status"]
        if top1_same:
            top1_agreements += 1
        if status_same:
            semantic_agreements += 1

        box_matches, missed_onnx, extra_rknn = match_detections(
            res_onnx["raw_detections"], res_rknn["raw_detections"], iou_threshold=0.50
        )
        for m in box_matches:
            matched_ious.append(m["iou"])
            matched_conf_diffs.append(m["abs_conf_diff"])

        row = {
            "image": img_path.name,
            "target": target,
            "onnx_top1": res_onnx["top1_label"],
            "rknn_top1": res_rknn["top1_label"],
            "top1_match": top1_same,
            "onnx_status": res_onnx["status"],
            "rknn_status": res_rknn["status"],
            "semantic_match": status_same,
            "onnx_box_count": len(res_onnx["raw_detections"]),
            "rknn_box_count": len(res_rknn["raw_detections"]),
            "matched_boxes": box_matches,
            "unmatched_onnx": missed_onnx,
            "unmatched_rknn": extra_rknn,
            "raw_tensor_mae": round(mae, 6) if mae is not None else None,
        }
        per_image.append(row)
        if not (top1_same and status_same) or missed_onnx > 0 or extra_rknn > 0:
            drifts.append(row)

    total = len(image_paths)
    ref_latency = (onnx_ref_data or {}).get("latency", {})
    return {
        "schema_version": "evibot_onnx_rknn_parity_v1",
        "rknn_runtime_kind": rknn_kind,
        "onnx_reference_source": "frozen_json" if onnx_runner is None else "live_onnxruntime",
        "images_evaluated": total,
        "conf_threshold": conf_threshold,
        "iou_threshold": iou_threshold,
        "warmup_runs": warmup,
        "class_names": list(class_names),
        "parity_summary": {
            "top1_agreement": top1_agreements,
            "top1_agreement_ratio": round(top1_agreements / total, 4),
            "semantic_status_agreement": semantic_agreements,
            "semantic_status_agreement_ratio": round(semantic_agreements / total, 4),
            "matched_box_count": len(matched_ious),
            "mean_matched_iou": round(float(np.mean(matched_ious)), 4) if matched_ious else None,
            "min_matched_iou": round(float(np.min(matched_ious)), 4) if matched_ious else None,
            "mean_abs_conf_diff": round(float(np.mean(matched_conf_diffs)), 4) if matched_conf_diffs else None,
            "max_abs_conf_diff": round(float(np.max(matched_conf_diffs)), 4) if matched_conf_diffs else None,
            "mean_raw_tensor_mae": round(float(np.mean(tensor_maes)), 6) if tensor_maes else None,
            "drift_image_count": len(drifts),
        },
        "latency": {
            "onnx_model_infer": summarize_latencies(onnx_infer_ms) if onnx_runner is not None else ref_latency.get("onnx_model_infer", summarize_latencies([])),
            "onnx_e2e_pipeline": summarize_latencies(onnx_e2e_ms) if onnx_runner is not None else ref_latency.get("onnx_e2e_pipeline", summarize_latencies([])),
            "rknn_model_infer": summarize_latencies(rknn_infer_ms),
            "rknn_e2e_pipeline": summarize_latencies(rknn_e2e_ms),
        },
        "drifts": drifts,
        "per_image": per_image,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Compare ONNX vs RKNN on frozen RGB(-D) inputs.")
    parser.add_argument("--onnx", type=Path, default=DEFAULT_ONNX)
    parser.add_argument("--rknn", type=Path, default=DEFAULT_RKNN)
    parser.add_argument("--images-dir", type=Path, default=DEFAULT_VAL_DIR)
    parser.add_argument("--depth-dir", type=Path, default=REPO_ROOT / "results/rgbd_captures")
    parser.add_argument("--classes-yaml", type=Path, default=DEFAULT_CLASSES_YAML)
    parser.add_argument("--stage", choices=["stage1", "stage2"], default="stage1")
    parser.add_argument("--runtime", choices=["sim", "npu"], default="sim")
    parser.add_argument("--quant-mode", choices=["hybrid_head", "pure_int8", "fp16"], default="hybrid_head")
    parser.add_argument("--calib-dataset", type=Path, default=None, help="Letterbox dataset txt for INT8 simulator build.")
    parser.add_argument("--onnx-ref-json", type=Path, default=None, help="Precomputed frozen ONNX ref JSON for boards without onnxruntime.")
    parser.add_argument("--dump-onnx-ref", type=Path, default=None, help="Export frozen ONNX ref JSON and exit without running RKNN.")
    parser.add_argument("--core-mask", type=int, default=0)
    parser.add_argument("--conf-threshold", type=float, default=0.45)
    parser.add_argument("--iou-threshold", type=float, default=0.45)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--report", type=Path, default=DEFAULT_REPORT_JSON)
    args = parser.parse_args()

    image_paths = sorted(args.images_dir.glob("*.png"))
    classes = load_yolo_classes(args.classes_yaml, stage=args.stage)
    class_names = [str(c["name"]) for c in classes]
    resolved_depth_dir = args.depth_dir if args.depth_dir.exists() else None

    if args.dump_onnx_ref is not None:
        onnx_runner = make_onnx_runner(args.onnx)
        ref_payload = build_onnx_reference(
            image_paths=image_paths,
            class_names=class_names,
            onnx_runner=onnx_runner,
            depth_dir=resolved_depth_dir,
            input_size=(args.imgsz, args.imgsz),
            conf_threshold=args.conf_threshold,
            iou_threshold=args.iou_threshold,
            warmup=args.warmup,
        )
        args.dump_onnx_ref.parent.mkdir(parents=True, exist_ok=True)
        args.dump_onnx_ref.write_text(json.dumps(ref_payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({
            "schema_version": ref_payload["schema_version"],
            "images_evaluated": ref_payload["images_evaluated"],
            "latency": ref_payload["latency"],
            "onnx_ref_path": str(args.dump_onnx_ref),
        }, ensure_ascii=False, indent=2))
        return 0

    onnx_ref_data = None
    onnx_runner = None
    if args.onnx_ref_json is not None:
        onnx_ref_data = json.loads(args.onnx_ref_json.read_text(encoding="utf-8"))
    else:
        onnx_runner = make_onnx_runner(args.onnx)

    rknn_runner, release_fn, kind = make_rknn_runner(
        args.rknn,
        runtime=args.runtime,
        core_mask=args.core_mask,
        onnx_path=args.onnx,
        calib_dataset_txt=args.calib_dataset,
        quant_mode=args.quant_mode,
    )
    try:
        report = evaluate_parity(
            image_paths=image_paths,
            class_names=class_names,
            onnx_runner=onnx_runner,
            rknn_runner=rknn_runner,
            rknn_kind=kind,
            depth_dir=resolved_depth_dir,
            input_size=(args.imgsz, args.imgsz),
            conf_threshold=args.conf_threshold,
            iou_threshold=args.iou_threshold,
            warmup=args.warmup,
            onnx_ref_data=onnx_ref_data,
        )
    finally:
        release_fn()

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "rknn_runtime_kind": report["rknn_runtime_kind"],
        "images_evaluated": report["images_evaluated"],
        "parity_summary": report["parity_summary"],
        "latency": report["latency"],
        "report_path": str(args.report),
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
