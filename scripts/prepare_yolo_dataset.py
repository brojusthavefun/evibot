#!/usr/bin/env python3
"""
按采集批次防泄漏划分 EviBot RGB-D 数据集并生成 YOLO data.yaml 契约。

严格对齐 config/yolo_classes.yaml 与 docs/分工清单.md 第 143 行：
- 以 (scene, target, condition, group) 为最小不可分割单元分配 train/val/test；
- 严禁同一采集组的相邻帧跨集合泄漏；
- 输出 split_manifest.json 与 Ultralytics data.yaml。
"""

import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random
import shutil
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

import yaml

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]


def load_yolo_classes(classes_yaml: Path, stage: str = "stage1") -> List[Dict[str, Any]]:
    data = yaml.safe_load(classes_yaml.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("Invalid yolo_classes YAML")
    stage1 = list(data.get("stage1_mvp_classes") or [])
    stage2 = list(data.get("stage2_full_classes") or [])
    selected = stage1 if stage == "stage1" else (stage1 + stage2)
    if not selected:
        raise ValueError("Empty class list in " + str(classes_yaml))
    ids = [int(entry["id"]) for entry in selected]
    if ids != list(range(len(selected))):
        raise ValueError(f"Class IDs must be contiguous 0..{len(selected) - 1}, got {ids}")
    return selected


def read_manifest(manifest_path: Path) -> List[Dict[str, Any]]:
    records: List[Dict[str, Any]] = []
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        raw = line.strip()
        if raw:
            records.append(json.loads(raw))
    return records


def group_key(record: Dict[str, Any]) -> str:
    return "|".join(
        str(record.get(field) or "")
        for field in ("scene", "target", "condition", "group")
    )


def assign_groups_to_splits(
    group_ids: Sequence[str],
    ratios: Tuple[float, float, float] = (0.70, 0.15, 0.15),
    seed: int = 42,
) -> Dict[str, str]:
    """按采集组整体分配 split，确保同一组永不跨集。"""
    unique_groups = sorted(set(group_ids))
    if not unique_groups:
        return {}
    rng = random.Random(seed)
    shuffled = list(unique_groups)
    rng.shuffle(shuffled)

    n = len(shuffled)
    r_train, r_val, r_test = ratios
    if abs((r_train + r_val + r_test) - 1.0) > 1e-6:
        raise ValueError("Split ratios must sum to 1.0")

    if n == 1:
        counts = (1, 0, 0)
    elif n == 2:
        counts = (1, 1, 0)
    else:
        n_val = max(1, round(n * r_val))
        n_test = max(1, round(n * r_test))
        n_train = max(1, n - n_val - n_test)
        while n_train + n_val + n_test > n:
            if n_train >= n_val and n_train >= n_test and n_train > 1:
                n_train -= 1
            elif n_val >= n_test and n_val > 1:
                n_val -= 1
            else:
                n_test -= 1
        while n_train + n_val + n_test < n:
            n_train += 1
        counts = (n_train, n_val, n_test)

    mapping: Dict[str, str] = {}
    idx = 0
    for split_name, cnt in zip(("train", "val", "test"), counts):
        for _ in range(cnt):
            mapping[shuffled[idx]] = split_name
            idx += 1
    return mapping


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def prepare_dataset(
    *,
    manifest_path: Path,
    classes_yaml: Path,
    out_dir: Path,
    stage: str = "stage1",
    seed: int = 42,
    copy_images: bool = False,
    captures_root: Optional[Path] = None,
) -> Dict[str, Any]:
    classes = load_yolo_classes(classes_yaml, stage=stage)
    records = read_manifest(manifest_path)
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for rec in records:
        grouped[group_key(rec)].append(rec)

    group_to_split = assign_groups_to_splits(list(grouped.keys()), seed=seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    for split in ("train", "val", "test"):
        (out_dir / "images" / split).mkdir(parents=True, exist_ok=True)
        (out_dir / "labels" / split).mkdir(parents=True, exist_ok=True)

    splits_detail: Dict[str, Dict[str, Any]] = {
        split: {"groups": [], "capture_ids": [], "count": 0}
        for split in ("train", "val", "test")
    }
    base_dir = captures_root if captures_root is not None else manifest_path.parent
    copied = 0
    for gkey in sorted(grouped):
        split = group_to_split[gkey]
        splits_detail[split]["groups"].append(gkey)
        for rec in grouped[gkey]:
            splits_detail[split]["capture_ids"].append(rec["capture_id"])
            splits_detail[split]["count"] += 1
            if copy_images and rec.get("rgb_path"):
                src_name = Path(str(rec["rgb_path"])).name
                group_subdir = f"{rec['group']}_{rec['target']}_{rec['condition']}"
                candidate = base_dir / group_subdir / src_name
                if candidate.is_file():
                    shutil.copy2(candidate, out_dir / "images" / split / src_name)
                    copied += 1

    # 显式防泄漏断言：三个 split 的组集合必须两两互斥
    s_sets = [set(splits_detail[s]["groups"]) for s in ("train", "val", "test")]
    zero_leakage = (
        not (s_sets[0] & s_sets[1])
        and not (s_sets[0] & s_sets[2])
        and not (s_sets[1] & s_sets[2])
    )
    if not zero_leakage:
        raise RuntimeError("Cross-split group leakage detected")

    data_yaml = {
        "path": str(out_dir.resolve()),
        "train": "images/train",
        "val": "images/val",
        "test": "images/test",
        "nc": len(classes),
        "names": {int(c["id"]): str(c["name"]) for c in classes},
    }
    (out_dir / "data.yaml").write_text(
        yaml.safe_dump(data_yaml, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    summary = {
        "schema_version": "yolo_split_v1",
        "stage": stage,
        "seed": seed,
        "total_records": len(records),
        "total_groups": len(grouped),
        "copied_images": copied,
        "zero_group_leakage": zero_leakage,
        "manifest_sha256": _sha256(manifest_path),
        "classes_sha256": _sha256(classes_yaml),
        "splits": splits_detail,
    }
    (out_dir / "split_manifest.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return summary


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=WORKSPACE_ROOT / "results/rgbd_captures/manifest.jsonl",
    )
    parser.add_argument(
        "--classes",
        type=Path,
        default=WORKSPACE_ROOT / "config/yolo_classes.yaml",
    )
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=WORKSPACE_ROOT / "results/yolo_dataset_stage1",
    )
    parser.add_argument("--stage", choices=["stage1", "stage2"], default="stage1")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--copy-images", action="store_true")
    args = parser.parse_args(argv)

    summary = prepare_dataset(
        manifest_path=args.manifest,
        classes_yaml=args.classes,
        out_dir=args.out_dir,
        stage=args.stage,
        seed=args.seed,
        copy_images=args.copy_images,
    )
    print(
        f"[Dataset] groups={summary['total_groups']} records={summary['total_records']} "
        f"copied={summary['copied_images']} train={summary['splits']['train']['count']} "
        f"val={summary['splits']['val']['count']} test={summary['splits']['test']['count']} "
        f"zero_leakage={summary['zero_group_leakage']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
