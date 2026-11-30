"""决赛冻结清单生成/复核的行为测试。

清单本身是交付物（分工清单 G5），所以它的"路径写错、哈希抄错、篡改未检出"都必须被测试挡住。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from scripts import freeze_manifest as fm

REPO_ROOT = Path(__file__).resolve().parents[1]
MODEL = REPO_ROOT / "results/yolo_runs/stage2_v6/stage2_v6_rk3588_int8.rknn"


def test_artifact_paths_are_unique_and_tracked_ones_exist():
    paths = [row[0] for row in fm.ARTIFACTS]
    assert len(paths) == len(set(paths)), "冻结件路径重复"

    rows = fm.collect_artifacts()
    assert len(rows) == len(fm.ARTIFACTS)
    for row in rows:
        if not row["tracked"]:
            continue
        assert row["status"] == "present", f"已入库的冻结件不存在：{row['path']}"
        assert len(row["sha256"]) == 64


def test_decode_confidence_is_a_real_ratio():
    value = fm.collect_decode_confidence()
    assert value is not None, "未能从控制后端 CLI 读出 --conf-threshold 默认值"
    assert 0 < value < 1


@pytest.mark.skipif(not MODEL.is_file(), reason="本机无 stage2_v6 RKNN 模型（车端/训练机才有）")
def test_manifest_roundtrip_and_tamper_detection(tmp_path):
    manifest = fm.build_manifest("testtag", None)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")

    assert manifest["schema_version"] == "evibot_freeze_manifest_v1"
    assert fm.check_manifest(manifest_path) == 0

    tampered = json.loads(manifest_path.read_text(encoding="utf-8"))
    tampered["artifacts"][0]["sha256"] = "0" * 64
    manifest_path.write_text(json.dumps(tampered, ensure_ascii=False), encoding="utf-8")
    assert fm.check_manifest(manifest_path) == 1


def test_robot_scope_skips_pc_only_artifacts(tmp_path):
    """车端只有 .rknn，没有 .onnx/.pt：robot 范围不得把它们报成缺失。"""
    head = fm._git("rev-parse", "HEAD")
    real = "config/s100_plus_algorithm.yaml"
    manifest = {
        "git": {"commit": head},
        "artifacts": [
            {
                "path": real,
                "status": "present",
                "bytes": (REPO_ROOT / real).stat().st_size,
                "sha256": fm._sha256(REPO_ROOT / real),
                "role": "r",
                "robot_scope": True,
            },
            {
                "path": "results/pc_only/not_deployed_to_robot.pt",
                "status": "present",
                "bytes": 1,
                "sha256": "e" * 64,
                "role": "r",
                "robot_scope": False,
            },
        ],
    }
    path = tmp_path / "m.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")

    # 该 .pt 不在车上：robot 范围跳过，full 范围必须报缺失
    assert fm.check_manifest(path, scope="robot") == 0
    assert fm.check_manifest(path, scope="full") == 1


def test_markdown_keeps_scope_limits_and_distinct_thresholds():
    manifest = {
        "tag": "20261130",
        "generated_at": "2026-11-30T21:00:00+08:00",
        "generator": "scripts/freeze_manifest.py",
        "git": {
            "commit": "a" * 40,
            "branch": "main",
            "subject": "demo",
            "dirty_tracked": False,
            "dirty_tracked_files": [],
            "remote_origin_main": "b" * 7,
        },
        "artifacts": [
            {"path": "config/x.yaml", "status": "present", "bytes": 1, "sha256": "c" * 64, "role": "r"}
        ],
        "model": {
            "run": "stage2_v6",
            "class_names": ["a", "b"],
            "input_size": [640, 640],
            "quantization": "q",
            "rknn_toolkit2_version": "2.3.2",
            "val_map50": 0.9,
            "test_map50": 0.7,
            "npu_decode_conf_threshold": 0.45,
        },
        "thresholds": {"MIN_VISUAL_CONFIDENCE": 0.85},
        "delivery_scope": [
            {
                "id": "T1",
                "name": "n",
                "room": "r",
                "target_id": "t",
                "min_level": "L0_掠过",
                "cross_sources": [],
                "coord_status": "placeholder_pending_slam_map",
                "alt_views": [],
            }
        ],
        "open_items": ["未决 A"],
        "dependencies": {"status": "captured", "count": 1, "sha256": "d" * 64, "packages": ["numpy==1.21.5"]},
    }
    text = fm.render_markdown(manifest)
    for heading in ("## 一、代码基线", "## 二、冻结件 SHA256", "## 五、交付范围", "## 六、未决项", "## 八、复核方法"):
        assert heading in text
    assert "config/x.yaml" in text
    assert "未决 A" in text
    # 出框门槛与结案门槛必须分开写，避免答辩时把 0.45 说成确认阈值
    assert "NPU 解码置信度" in text and "规则确认阈值" in text
