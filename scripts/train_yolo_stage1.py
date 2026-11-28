#!/usr/bin/env python3
"""
EviBot Stage-1 YOLOv8n 训练、ONNX 导出与 RknnVisionBackend 同源一致性校验脚本。

严格遵循 docs/分工清单.md G2/G3 验收约束：
1. 训练前强制校验 `split_manifest.json` 满足 `zero_group_leakage == True` 且无未标注样本；
2. 固定输入 640x640 RGB letterbox、YOLOv8 raw head (`1, 4+C, 8400`)，对齐 `src/robotclaw/rknn_vision.py`；
3. 从 `train` 集抽取代表性校准图清单 `calib_images.txt`（严禁使用冻结 `test` 集调参或校准）；
4. 导出静态 `opset=12` ONNX 并对比 `.pt` 与 `RknnVisionBackend(.onnx)` 在验证/测试集上的输出与空背景误报。
"""

import argparse
import hashlib
import json
from pathlib import Path
import shutil
import sys
import time
from typing import Any, Dict, List, Optional

import cv2
import torch
import yaml

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from scripts.prepare_yolo_dataset import load_yolo_classes
from src.robotclaw.backends import RgbdFrame
from src.robotclaw.rknn_vision import RknnVisionBackend


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _verify_dataset_integrity(dataset_dir: Path) -> Dict[str, Any]:
    split_manifest_path = dataset_dir / "split_manifest.json"
    if not split_manifest_path.is_file():
        raise FileNotFoundError(f"Missing split_manifest.json in {dataset_dir}")
    summary = json.loads(split_manifest_path.read_text(encoding="utf-8"))
    if not summary.get("zero_group_leakage", False):
        raise RuntimeError("Dataset failed zero_group_leakage check")
    unlabeled = sum(
        len(summary["splits"][s].get("unlabeled_capture_ids") or [])
        for s in ("train", "val", "test")
    )
    if unlabeled > 0:
        raise RuntimeError(f"Dataset still has {unlabeled} unlabeled images; annotate before training")
    return summary


def _evaluate_split_onnx(
    backend: RknnVisionBackend,
    dataset_dir: Path,
    split: str,
    conf_eval: float = 0.50,
) -> Dict[str, Any]:
    img_dir = dataset_dir / "images" / split
    lbl_dir = dataset_dir / "labels" / split
    images = sorted(p for p in img_dir.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg"))
    latencies_ms: List[float] = []
    empty_total = 0
    empty_false_positives = 0
    per_class_gt = {name: 0 for name in (backend.class_names or [])}
    per_class_det = {name: 0 for name in (backend.class_names or [])}
    sample_records: List[Dict[str, Any]] = []

    for img_path in images:
        bgr = cv2.imread(str(img_path))
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        lbl_path = lbl_dir / f"{img_path.stem}.txt"
        gt_lines = [ln.strip() for ln in lbl_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
        for ln in gt_lines:
            cid = int(ln.split()[0])
            if backend.class_names and 0 <= cid < len(backend.class_names):
                per_class_gt[backend.class_names[cid]] += 1

        frame = RgbdFrame(rgb=rgb, depth=None, timestamp_s=time.time(), frame_id="camera_color_optical_frame")
        t0 = time.perf_counter()
        out = backend.detect(frame, "stage1_eval")
        dt_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(dt_ms)

        filtered = [d for d in out.detections if d.confidence >= conf_eval]
        for d in filtered:
            if d.label in per_class_det:
                per_class_det[d.label] += 1
        if not gt_lines:
            empty_total += 1
            if filtered:
                empty_false_positives += 1
        sample_records.append(
            {
                "image": img_path.name,
                "gt_count": len(gt_lines),
                "det_count": len(filtered),
                "detections": [
                    {
                        "label": d.label,
                        "conf": round(float(d.confidence), 4),
                        "bbox": [round(float(x), 4) for x in d.bbox],
                    }
                    for d in filtered
                ],
                "latency_ms": round(dt_ms, 2),
            }
        )

    sorted_lat = sorted(latencies_ms)
    p50 = sorted_lat[len(sorted_lat) // 2] if sorted_lat else 0.0
    p95 = sorted_lat[min(len(sorted_lat) - 1, int(len(sorted_lat) * 0.95))] if sorted_lat else 0.0
    return {
        "split": split,
        "images": len(images),
        "conf_threshold": conf_eval,
        "empty_bg_images": empty_total,
        "empty_bg_false_positives": empty_false_positives,
        "gt_boxes_by_class": per_class_gt,
        "pred_boxes_by_class": per_class_det,
        "onnx_cpu_latency_ms": {"p50": round(p50, 2), "p95": round(p95, 2)},
        "samples": sample_records,
    }


def _check_pt_onnx_parity(
    pt_model: Any,
    backend: RknnVisionBackend,
    dataset_dir: Path,
    max_images: int = 10,
) -> Dict[str, Any]:
    val_imgs = sorted((dataset_dir / "images" / "val").glob("*.png"))[:max_images]
    matched_top1 = 0
    compared = 0
    details: List[Dict[str, Any]] = []
    for img_path in val_imgs:
        bgr = cv2.imread(str(img_path))
        rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
        # Ultralytics predict(Path/str) 内部按 BGR 读取；传入 RGB ndarray 会导致红蓝通道反转
        pt_res = pt_model.predict(str(img_path), imgsz=640, conf=0.25, iou=0.45, verbose=False)[0]
        pt_labels = [
            (pt_model.names[int(cls_id)], round(float(conf), 4))
            for cls_id, conf in zip(pt_res.boxes.cls.tolist(), pt_res.boxes.conf.tolist())
        ]
        onnx_out = backend.detect(
            RgbdFrame(rgb=rgb, depth=None, timestamp_s=time.time(), frame_id="camera_color_optical_frame"),
            "parity_check",
        )
        onnx_labels = [(d.label, round(float(d.confidence), 4)) for d in onnx_out.detections]
        pt_top = pt_labels[0][0] if pt_labels else None
        onnx_top = onnx_labels[0][0] if onnx_labels else None
        if pt_top == onnx_top:
            matched_top1 += 1
        compared += 1
        details.append({"image": img_path.name, "pt": pt_labels, "onnx": onnx_labels})
    return {
        "compared_images": compared,
        "top1_label_agreement": matched_top1,
        "agreement_ratio": round(matched_top1 / max(1, compared), 4),
        "details": details,
    }


def _write_calibration_list(dataset_dir: Path, out_path: Path, max_count: int = 50) -> int:
    # 严格只从 train 集抽样代表性校准图（覆盖各采集组），禁止触碰 val/test
    train_imgs = sorted((dataset_dir / "images" / "train").glob("*.png"))
    if len(train_imgs) > max_count:
        step = len(train_imgs) / max_count
        selected = [train_imgs[int(i * step)] for i in range(max_count)]
    else:
        selected = train_imgs
    out_path.write_text("".join(f"{p.resolve()}\n" for p in selected), encoding="utf-8")
    return len(selected)


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset-dir", type=Path, default=WORKSPACE_ROOT / "results/yolo_dataset_stage1")
    parser.add_argument("--classes-yaml", type=Path, default=WORKSPACE_ROOT / "config/yolo_classes.yaml")
    parser.add_argument("--stage", choices=["stage1", "stage2"], default="stage1")
    parser.add_argument("--weights", type=Path, default=Path(r"E:\evibot_train\models\yolov8n.pt"))
    parser.add_argument("--project-dir", type=Path, default=WORKSPACE_ROOT / "results/yolo_runs/_ultralytics")
    parser.add_argument("--artifact-dir", type=Path, default=WORKSPACE_ROOT / "results/yolo_runs")
    parser.add_argument("--run-name", default="stage1_v1")
    parser.add_argument("--epochs", type=int, default=120)
    parser.add_argument("--batch", type=int, default=16)
    parser.add_argument("--imgsz", type=int, default=640)
    parser.add_argument("--hsv-h", type=float, default=0.02)
    parser.add_argument("--scale", type=float, default=0.4)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--eval-only", action="store_true", help="Skip training and export/evaluate existing best.pt")
    args = parser.parse_args(argv)

    split_summary = _verify_dataset_integrity(args.dataset_dir)
    classes = load_yolo_classes(args.classes_yaml, stage=args.stage)
    class_names = [str(c["name"]) for c in classes]
    data_yaml_path = args.dataset_dir / "data.yaml"
    if not data_yaml_path.is_file():
        raise FileNotFoundError(f"Missing data.yaml in {args.dataset_dir}")

    from ultralytics import YOLO

    device = 0 if torch.cuda.is_available() else "cpu"
    run_dir = args.project_dir / args.run_name
    best_pt = run_dir / "weights" / "best.pt"
    train_s = 0.0
    if not args.eval_only:
        args.weights.parent.mkdir(parents=True, exist_ok=True)
        model_source = str(args.weights if args.weights.is_file() else "yolov8n.pt")
        model = YOLO(model_source)
        if not args.weights.is_file() and Path("yolov8n.pt").is_file():
            shutil.move("yolov8n.pt", args.weights)
            model = YOLO(str(args.weights))

        print(f"[Train] starting run={args.run_name} device={device} epochs={args.epochs} imgsz={args.imgsz}")
        t_train0 = time.perf_counter()
        model.train(
            data=str(data_yaml_path),
            epochs=args.epochs,
            imgsz=args.imgsz,
            batch=args.batch,
            device=device,
            project=str(args.project_dir),
            name=args.run_name,
            exist_ok=True,
            workers=0,
            cache=True,
            patience=50,
            seed=args.seed,
            deterministic=True,
            amp=False,
            erasing=0.0,
            hsv_h=args.hsv_h,
            hsv_s=0.45,
            hsv_v=0.35,
            degrees=10.0,
            translate=0.1,
            scale=args.scale,
            fliplr=0.5,
            mosaic=0.8,
            close_mosaic=15,
            verbose=True,
        )
        train_s = round(time.perf_counter() - t_train0, 2)

    if not best_pt.is_file():
        raise FileNotFoundError(f"Training did not produce best.pt at {best_pt}")

    out_dir = args.artifact_dir / args.run_name
    out_dir.mkdir(parents=True, exist_ok=True)
    exported_pt = out_dir / f"{args.run_name}_best.pt"
    shutil.copy2(best_pt, exported_pt)

    best_model = YOLO(str(exported_pt))
    val_metrics = best_model.val(
        data=str(data_yaml_path),
        split="val",
        imgsz=args.imgsz,
        device=device,
        workers=0,
        project=str(args.project_dir),
        name=f"{args.run_name}_val",
        exist_ok=True,
        verbose=False,
    )
    test_metrics = best_model.val(
        data=str(data_yaml_path),
        split="test",
        imgsz=args.imgsz,
        device=device,
        workers=0,
        project=str(args.project_dir),
        name=f"{args.run_name}_test",
        exist_ok=True,
        verbose=False,
    )

    # 导出静态 opset=12 ONNX 供 RKNN-Toolkit2 与 RknnVisionBackend(CPU/ORT) 使用
    onnx_raw = Path(
        best_model.export(
            format="onnx",
            imgsz=args.imgsz,
            opset=12,
            simplify=False,
            dynamic=False,
        )
    )
    onnx_target = out_dir / f"{args.run_name}_yolov8n.onnx"
    shutil.copy2(onnx_raw, onnx_target)

    # 使用项目内真实 RknnVisionBackend(conf=0.25 用于对比, conf=0.50 用于部署评价) 检验 ONNX 输出
    backend_parity = RknnVisionBackend(
        model_path=onnx_target,
        conf_threshold=0.25,
        class_names=class_names,
        input_size=(args.imgsz, args.imgsz),
        iou_threshold=0.45,
        yolo_format="v8",
    )
    if not backend_parity.initialize():
        raise RuntimeError(f"ONNX RknnVisionBackend init failed: {backend_parity.last_error}")
    parity_report = _check_pt_onnx_parity(best_model, backend_parity, args.dataset_dir)
    backend_parity.close()

    backend_eval = RknnVisionBackend(
        model_path=onnx_target,
        conf_threshold=0.50,
        class_names=class_names,
        input_size=(args.imgsz, args.imgsz),
        iou_threshold=0.45,
        yolo_format="v8",
    )
    backend_eval.initialize()
    val_onnx_eval = _evaluate_split_onnx(backend_eval, args.dataset_dir, "val", conf_eval=0.50)
    test_onnx_eval = _evaluate_split_onnx(backend_eval, args.dataset_dir, "test", conf_eval=0.50)
    backend_eval.close()

    calib_path = out_dir / "calib_images_train_only.txt"
    calib_count = _write_calibration_list(args.dataset_dir, calib_path, max_count=50)

    def _metrics_dict(m: Any) -> Dict[str, Any]:
        return {
            "map50": round(float(m.box.map50), 4),
            "map50_95": round(float(m.box.map), 4),
            "precision": round(float(m.box.mp), 4),
            "recall": round(float(m.box.mr), 4),
            "per_class_ap50": {
                class_names[i]: round(float(ap), 4)
                for i, ap in enumerate(m.box.ap50.tolist())
                if i < len(class_names)
            },
        }

    manifest = {
        "schema_version": "evibot_model_manifest_v1",
        "run_name": args.run_name,
        "stage": args.stage,
        "base_weights": "yolov8n.pt",
        "device": torch.cuda.get_device_name(0) if torch.cuda.is_available() else "cpu",
        "train_elapsed_s": train_s,
        "epochs": args.epochs,
        "input_size": [args.imgsz, args.imgsz],
        "yolo_format": "v8",
        "preprocess": {
            "color_space": "RGB",
            "letterbox_pad_value": 114,
            "onnx_layout": "NCHW float32 /255.0",
            "rknn_layout": "NHWC uint8 (mean=[0,0,0], std=[255,255,255])",
        },
        "class_names": class_names,
        "split_manifest_sha256": _sha256(args.dataset_dir / "split_manifest.json"),
        "dataset_counts": {s: split_summary["splits"][s]["count"] for s in ("train", "val", "test")},
        "pt_path": str(exported_pt),
        "pt_sha256": _sha256(exported_pt),
        "onnx_path": str(onnx_target),
        "onnx_sha256": _sha256(onnx_target),
        "calib_list_path": str(calib_path),
        "calib_image_count": calib_count,
        "ultralytics_val": _metrics_dict(val_metrics),
        "ultralytics_test": _metrics_dict(test_metrics),
        "onnx_parity_val": {k: v for k, v in parity_report.items() if k != "details"},
        "onnx_eval_val_conf050": {k: v for k, v in val_onnx_eval.items() if k != "samples"},
        "onnx_eval_test_conf050": {k: v for k, v in test_onnx_eval.items() if k != "samples"},
    }
    manifest_path = out_dir / "model_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (out_dir / "onnx_eval_details.json").write_text(
        json.dumps({"parity": parity_report, "val": val_onnx_eval, "test": test_onnx_eval}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[Done] manifest={manifest_path}")
    print(f"[Val]  mAP50={manifest['ultralytics_val']['map50']} per_class={manifest['ultralytics_val']['per_class_ap50']}")
    print(f"[Test] mAP50={manifest['ultralytics_test']['map50']} per_class={manifest['ultralytics_test']['per_class_ap50']}")
    print(f"[ONNX] top1_parity={manifest['onnx_parity_val']['agreement_ratio']} empty_fp={test_onnx_eval['empty_bg_false_positives']}/{test_onnx_eval['empty_bg_images']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
