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


def assign_stratified_groups_to_splits(
    group_strata: Dict[str, str],
    ratios: Tuple[float, float, float] = (0.70, 0.15, 0.15),
    seed: int = 42,
) -> Dict[str, str]:
    """按组类别标签分层并整体分配 split，兼顾全类别覆盖与组级零泄漏。"""
    if not group_strata:
        return {}
    buckets: Dict[str, List[str]] = defaultdict(list)
    for gkey, stratum in sorted(group_strata.items()):
        buckets[str(stratum)].append(gkey)

    rng = random.Random(seed)
    r_train, r_val, r_test = ratios
    if abs((r_train + r_val + r_test) - 1.0) > 1e-6:
        raise ValueError("Split ratios must sum to 1.0")

    mapping: Dict[str, str] = {}
    single_groups: List[str] = []
    pair_toggle = 0
    for stratum in sorted(buckets):
        g_list = list(buckets[stratum])
        rng.shuffle(g_list)
        n = len(g_list)
        if n >= 3:
            n_val = max(1, round(n * r_val))
            n_test = max(1, round(n * r_test))
            n_train = max(1, n - n_val - n_test)
            while n_train + n_val + n_test > n:
                if n_train > 1:
                    n_train -= 1
                elif n_val > 1:
                    n_val -= 1
                else:
                    n_test -= 1
            idx = 0
            for split_name, cnt in zip(("train", "val", "test"), (n_train, n_val, n_test)):
                for _ in range(cnt):
                    mapping[g_list[idx]] = split_name
                    idx += 1
        elif n == 2:
            # 2 组同签名桶强制保证 1 组进 train，另 1 组在 val/test 之间均衡轮转
            mapping[g_list[0]] = "train"
            mapping[g_list[1]] = "val" if (pair_toggle % 2 == 0) else "test"
            pair_toggle += 1
        else:
            single_groups.extend(g_list)

    if single_groups:
        # 单组长尾桶优先保留 train 覆盖，其余按比例轮转
        rng.shuffle(single_groups)
        for i, gkey in enumerate(single_groups):
            if i % 5 == 3:
                mapping[gkey] = "val"
            elif i % 5 == 4:
                mapping[gkey] = "test"
            else:
                mapping[gkey] = "train"
    return mapping


def _group_label_signature(records: Sequence[Dict[str, Any]], base_dir: Path, labels_root: Optional[Path]) -> str:
    cls_ids = set()
    for rec in records:
        if not rec.get("rgb_path"):
            continue
        src_name = Path(str(rec["rgb_path"])).name
        group_subdir = f"{rec['group']}_{rec['target']}_{rec['condition']}"
        lbl_name = f"{Path(src_name).stem}.txt"
        candidates = []
        if labels_root is not None:
            candidates.extend([labels_root / group_subdir / lbl_name, labels_root / lbl_name])
        candidates.append(base_dir / group_subdir / lbl_name)
        lbl_src = next((p for p in candidates if p.is_file()), None)
        if lbl_src is not None:
            for line in lbl_src.read_text(encoding="utf-8").splitlines():
                parts = line.strip().split()
                if parts:
                    cls_ids.add(int(parts[0]))
    if cls_ids:
        return "cls:" + ",".join(str(c) for c in sorted(cls_ids))
    return f"meta:{records[0].get('target', '')}|{records[0].get('condition', '')}"


def _clear_split_files(directory: Path, extensions: Tuple[str, ...]) -> None:
    if not directory.exists():
        return
    for item in directory.iterdir():
        if item.is_file() and item.suffix.lower() in extensions:
            item.unlink()


def prepare_dataset(
    *,
    manifest_path: Path,
    classes_yaml: Path,
    out_dir: Path,
    stage: str = "stage1",
    seed: int = 42,
    copy_images: bool = False,
    captures_root: Optional[Path] = None,
    labels_root: Optional[Path] = None,
    exclude_groups: Optional[Sequence[str]] = None,
) -> Dict[str, Any]:
    classes = load_yolo_classes(classes_yaml, stage=stage)
    excluded = {str(g).strip() for g in (exclude_groups or ()) if str(g).strip()}
    records = [
        rec for rec in read_manifest(manifest_path)
        if str(rec.get("group") or "") not in excluded
        and f"{rec.get('group', '')}_{rec.get('target', '')}_{rec.get('condition', '')}" not in excluded
    ]
    grouped: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for rec in records:
        grouped[group_key(rec)].append(rec)

    base_dir = captures_root if captures_root is not None else manifest_path.parent
    group_strata = {
        gkey: _group_label_signature(recs, base_dir, labels_root)
        for gkey, recs in grouped.items()
    }
    group_to_split = assign_stratified_groups_to_splits(group_strata, seed=seed)
    out_dir.mkdir(parents=True, exist_ok=True)
    for split in ("train", "val", "test"):
        img_dir = out_dir / "images" / split
        lbl_dir = out_dir / "labels" / split
        img_dir.mkdir(parents=True, exist_ok=True)
        lbl_dir.mkdir(parents=True, exist_ok=True)
        if copy_images:
            # 清理历史划分残留文件，防止增量重新划分后同一图像同时留在多个 split 中造成泄漏
            _clear_split_files(img_dir, (".png", ".jpg", ".jpeg", ".bmp", ".webp"))
            _clear_split_files(lbl_dir, (".txt",))

    splits_detail: Dict[str, Dict[str, Any]] = {
        split: {
            "groups": [],
            "capture_ids": [],
            "count": 0,
            "labeled_count": 0,
            "unlabeled_capture_ids": [],
        }
        for split in ("train", "val", "test")
    }
    base_dir = captures_root if captures_root is not None else manifest_path.parent
    copied = 0
    copied_labels = 0
    split_filenames: Dict[str, set] = {split: set() for split in ("train", "val", "test")}
    for gkey in sorted(grouped):
        split = group_to_split[gkey]
        splits_detail[split]["groups"].append(gkey)
        for rec in grouped[gkey]:
            splits_detail[split]["capture_ids"].append(rec["capture_id"])
            splits_detail[split]["count"] += 1
            if rec.get("rgb_path"):
                src_name = Path(str(rec["rgb_path"])).name
                split_filenames[split].add(src_name)
                group_subdir = f"{rec['group']}_{rec['target']}_{rec['condition']}"
                img_candidate = base_dir / group_subdir / src_name
                lbl_name = f"{Path(src_name).stem}.txt"
                lbl_candidates = []
                if labels_root is not None:
                    lbl_candidates.append(labels_root / group_subdir / lbl_name)
                    lbl_candidates.append(labels_root / lbl_name)
                lbl_candidates.append(base_dir / group_subdir / lbl_name)
                lbl_src = next((p for p in lbl_candidates if p.is_file()), None)

                if copy_images and img_candidate.is_file():
                    shutil.copy2(img_candidate, out_dir / "images" / split / src_name)
                    copied += 1
                    if lbl_src is not None:
                        shutil.copy2(lbl_src, out_dir / "labels" / split / lbl_name)
                        copied_labels += 1
                        splits_detail[split]["labeled_count"] += 1
                    else:
                        splits_detail[split]["unlabeled_capture_ids"].append(rec["capture_id"])
                elif lbl_src is not None:
                    splits_detail[split]["labeled_count"] += 1
                else:
                    splits_detail[split]["unlabeled_capture_ids"].append(rec["capture_id"])

    # 显式防泄漏断言：三个 split 的组集合与文件名集合均必须两两互斥
    s_sets = [set(splits_detail[s]["groups"]) for s in ("train", "val", "test")]
    f_sets = [split_filenames[s] for s in ("train", "val", "test")]
    zero_leakage = (
        not (s_sets[0] & s_sets[1])
        and not (s_sets[0] & s_sets[2])
        and not (s_sets[1] & s_sets[2])
        and not (f_sets[0] & f_sets[1])
        and not (f_sets[0] & f_sets[2])
        and not (f_sets[1] & f_sets[2])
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
        "copied_labels": copied_labels,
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
    parser.add_argument("--labels-root", type=Path, default=None)
    parser.add_argument(
        "--exclude-groups",
        default="",
        help="可选逗号分隔的排除采集组编号（如 g28）",
    )
    args = parser.parse_args(argv)

    exclude_groups = [g.strip() for g in args.exclude_groups.split(",") if g.strip()]
    summary = prepare_dataset(
        manifest_path=args.manifest,
        classes_yaml=args.classes,
        out_dir=args.out_dir,
        stage=args.stage,
        seed=args.seed,
        copy_images=args.copy_images,
        labels_root=args.labels_root,
        exclude_groups=exclude_groups,
    )
    unlabeled_total = sum(len(summary["splits"][s]["unlabeled_capture_ids"]) for s in ("train", "val", "test"))
    print(
        f"[Dataset] groups={summary['total_groups']} records={summary['total_records']} "
        f"copied_img={summary['copied_images']} copied_lbl={summary['copied_labels']} "
        f"unlabeled={unlabeled_total} train={summary['splits']['train']['count']} "
        f"val={summary['splits']['val']['count']} test={summary['splits']['test']['count']} "
        f"zero_leakage={summary['zero_group_leakage']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
