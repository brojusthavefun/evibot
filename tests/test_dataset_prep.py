"""Tests for group-wise leak-free YOLO dataset preparation."""

import json
from pathlib import Path

import yaml

from scripts.prepare_yolo_dataset import load_yolo_classes, prepare_dataset

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_load_yolo_classes_stages():
    s1 = load_yolo_classes(REPO_ROOT / "config/yolo_classes.yaml", stage="stage1")
    assert [c["name"] for c in s1] == ["cup_dry", "fallen_cup", "water_spill", "floor_obstacle"]
    s2 = load_yolo_classes(REPO_ROOT / "config/yolo_classes.yaml", stage="stage2")
    assert len(s2) == 8
    assert [c["id"] for c in s2] == list(range(8))


def test_prepare_dataset_keeps_all_frames_of_a_group_together(tmp_path):
    captures_dir = tmp_path / "captures"
    records = []
    for g_idx in range(1, 7):
        group = f"g{g_idx:02d}"
        target = "fallen_cup" if g_idx % 2 else "floor_obstacles"
        cond = "normal" if g_idx <= 3 else "abnormal"
        gdir = captures_dir / f"{group}_{target}_{cond}"
        gdir.mkdir(parents=True)
        for seq in range(1, 4):
            cid = f"{group}_{target}_{cond}_20261124_22000{seq}_{seq:04d}"
            rgb = gdir / f"{cid}_rgb.png"
            rgb.write_bytes(b"png")
            records.append(
                {
                    "capture_id": cid,
                    "group": group,
                    "scene": "dorm_floor",
                    "target": target,
                    "condition": cond,
                    "rgb_path": f"/remote/path/{cid}_rgb.png",
                }
            )
    manifest = captures_dir / "manifest.jsonl"
    manifest.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    out_dir = tmp_path / "yolo_ds"
    summary = prepare_dataset(
        manifest_path=manifest,
        classes_yaml=REPO_ROOT / "config/yolo_classes.yaml",
        out_dir=out_dir,
        stage="stage1",
        seed=42,
        copy_images=True,
    )
    assert summary["zero_group_leakage"] is True
    assert summary["total_groups"] == 6
    assert summary["total_records"] == 18
    assert summary["copied_images"] == 18
    for split in ("train", "val", "test"):
        assert summary["splits"][split]["count"] >= 3
        assert len(list((out_dir / "images" / split).glob("*.png"))) == summary["splits"][split]["count"]

    data_yaml = yaml.safe_load((out_dir / "data.yaml").read_text(encoding="utf-8"))
    assert data_yaml["nc"] == 4
    assert data_yaml["names"][0] == "cup_dry"


def test_prepare_dataset_cleans_stale_splits_and_copies_sidecar_labels(tmp_path):
    captures_dir = tmp_path / "captures"
    records = []
    for g_idx in range(1, 5):
        group = f"g{g_idx:02d}"
        target = "fallen_cup"
        cond = "abnormal"
        gdir = captures_dir / f"{group}_{target}_{cond}"
        gdir.mkdir(parents=True)
        cid = f"{group}_{target}_{cond}_20261124_22000{g_idx}_0001"
        (gdir / f"{cid}_rgb.png").write_bytes(b"png")
        if g_idx <= 2:
            (gdir / f"{cid}_rgb.txt").write_text("1 0.5 0.5 0.2 0.2\n", encoding="utf-8")
        records.append(
            {
                "capture_id": cid,
                "group": group,
                "scene": "dorm_floor",
                "target": target,
                "condition": cond,
                "rgb_path": f"/remote/path/{cid}_rgb.png",
            }
        )
    manifest = captures_dir / "manifest.jsonl"
    manifest.write_text("\n".join(json.dumps(r) for r in records[:3]) + "\n", encoding="utf-8")
    out_dir = tmp_path / "yolo_ds"
    prepare_dataset(
        manifest_path=manifest,
        classes_yaml=REPO_ROOT / "config/yolo_classes.yaml",
        out_dir=out_dir,
        stage="stage1",
        seed=42,
        copy_images=True,
    )

    # 追加第 4 组后重跑：不得残留旧 split 中的历史副本，且 sidecar .txt 应同步到对应 split
    manifest.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    summary = prepare_dataset(
        manifest_path=manifest,
        classes_yaml=REPO_ROOT / "config/yolo_classes.yaml",
        out_dir=out_dir,
        stage="stage1",
        seed=42,
        copy_images=True,
    )
    all_imgs = [p.name for s in ("train", "val", "test") for p in (out_dir / "images" / s).glob("*.png")]
    assert len(all_imgs) == 4
    assert len(set(all_imgs)) == 4
    assert summary["copied_labels"] == 2
    assert sum(summary["splits"][s]["labeled_count"] for s in ("train", "val", "test")) == 2
    assert sum(len(summary["splits"][s]["unlabeled_capture_ids"]) for s in ("train", "val", "test")) == 2


def test_prepare_dataset_stratifies_by_label_signature(tmp_path):
    captures_dir = tmp_path / "captures"
    records = []
    for cls_id, target in ((1, "fallen_cup"), (2, "fallen_cup")):
        for idx in range(1, 5):
            group = f"c{cls_id}g{idx:02d}"
            gdir = captures_dir / f"{group}_{target}_abnormal"
            gdir.mkdir(parents=True)
            cid = f"{group}_{target}_abnormal_20261126_12000{idx}_0001"
            (gdir / f"{cid}_rgb.png").write_bytes(b"png")
            (gdir / f"{cid}_rgb.txt").write_text(f"{cls_id} 0.5 0.5 0.2 0.2\n", encoding="utf-8")
            records.append(
                {
                    "capture_id": cid,
                    "group": group,
                    "scene": "dorm_floor",
                    "target": target,
                    "condition": "abnormal",
                    "rgb_path": f"/remote/path/{cid}_rgb.png",
                }
            )
    manifest = captures_dir / "manifest.jsonl"
    manifest.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")
    out_dir = tmp_path / "yolo_ds"
    summary = prepare_dataset(
        manifest_path=manifest,
        classes_yaml=REPO_ROOT / "config/yolo_classes.yaml",
        out_dir=out_dir,
        stage="stage1",
        seed=42,
        copy_images=True,
    )
    assert summary["zero_group_leakage"] is True
    for split in ("train", "val", "test"):
        lbl_texts = [p.read_text(encoding="utf-8").strip()[0] for p in (out_dir / "labels" / split).glob("*.txt")]
        assert "1" in lbl_texts and "2" in lbl_texts


def test_prepare_dataset_excludes_groups_and_balances_pair_buckets(tmp_path):
    captures_dir = tmp_path / "captures"
    records = []
    for cls_id, count in ((4, 2), (5, 2), (6, 2)):
        for idx in range(1, count + 1):
            group = f"g{cls_id}{idx}"
            gdir = captures_dir / f"{group}_target_normal"
            gdir.mkdir(parents=True)
            cid = f"{group}_target_normal_20261128_12000{idx}_0001"
            (gdir / f"{cid}_rgb.png").write_bytes(b"png")
            (gdir / f"{cid}_rgb.txt").write_text(f"{cls_id} 0.5 0.5 0.2 0.2\n", encoding="utf-8")
            records.append(
                {
                    "capture_id": cid,
                    "group": group,
                    "scene": "dorm",
                    "target": "target",
                    "condition": "normal",
                    "rgb_path": f"/remote/path/{cid}_rgb.png",
                }
            )
    manifest = captures_dir / "manifest.jsonl"
    manifest.write_text("\n".join(json.dumps(r) for r in records) + "\n", encoding="utf-8")

    out_dir = tmp_path / "yolo_ds_pairs"
    summary = prepare_dataset(
        manifest_path=manifest,
        classes_yaml=REPO_ROOT / "config/yolo_classes.yaml",
        out_dir=out_dir,
        stage="stage2",
        seed=42,
        copy_images=True,
        exclude_groups=["g61", "g62"],
    )
    assert summary["total_groups"] == 4
    assert summary["splits"]["train"]["count"] == 2
    assert summary["splits"]["val"]["count"] == 1
    assert summary["splits"]["test"]["count"] == 1
    train_cls = {p.read_text(encoding="utf-8").strip()[0] for p in (out_dir / "labels" / "train").glob("*.txt")}
    assert train_cls == {"4", "5"}
