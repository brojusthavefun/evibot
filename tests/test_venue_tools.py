"""决赛赛场（12/06）快速建图、单发布者守卫与“开车按回车”采点脚本的离线单测。"""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest
import yaml

from scripts import record_checklist_poses as rec
from scripts import switch_map

REPO_ROOT = Path(__file__).resolve().parents[1]


def test_fast_slam_config_and_bringup_slam_only_isolation():
    cfg = yaml.safe_load((REPO_ROOT / "config/s100_plus_slam_fast.yaml").read_text(encoding="utf-8"))
    params = cfg["slam_toolbox"]["ros__parameters"]
    assert params["odom_frame"] == "odom_combined"
    assert params["base_frame"] == "base_footprint"
    assert params["map_frame"] == "map"
    assert params["scan_topic"] == "/scan"
    assert params["map_update_interval"] <= 1.0
    assert params["minimum_travel_distance"] <= 0.2

    launch_src = (REPO_ROOT / "scripts/bringup_s100_plus.launch.py").read_text(encoding="utf-8")
    assert 'DeclareLaunchArgument("slam_only"' in launch_src
    assert "online_sync_launch.py" in launch_src
    assert "slam_only" in launch_src and "launch_nav2" in launch_src


def test_venue_quick_map_script_guards_single_publisher_and_dorm_hash():
    script = (REPO_ROOT / "scripts/venue_quick_map.sh").read_text(encoding="utf-8")
    assert "slam_only:=true" in script
    assert "launch_nav2:=false" in script
    assert "launch_camera:=false" in script
    assert "/slam_toolbox/save_map" in script
    assert "dorm_map.pgm" in script
    assert "switch_map.sh" in script
    assert "set -u" not in script  # 与 ROS setup.bash 兼容（见 autostart 经验）


def test_extract_amcl_pose_rejects_odom_and_warns_wall_clearance():
    with pytest.raises(ValueError, match="AMCL"):
        rec.extract_amcl_pose({
            "pose": {"x": 1.0, "y": 0.0, "theta": 0.0},
            "pose_source": {"source": "odom", "age_s": 0.1, "ready": False},
        })

    pose, warns = rec.extract_amcl_pose({
        "pose": {"x": 1.23456, "y": -0.5678, "theta": 1.57079},
        "pose_source": {"source": "amcl", "age_s": 0.4, "ready": True},
        "scan_sectors": {"front_min_m": 0.39, "left_min_m": 0.28, "right_min_m": 1.2},
    })
    assert pose == {"x": 1.235, "y": -0.568, "theta": 1.571}
    assert len(warns) == 2 and "前方距障碍仅 0.39 m" in warns[0] and "左侧距障碍仅 0.28 m" in warns[1]


def test_record_checklist_interactive_calibrates_venue_template_and_passes_switch_map(tmp_path):
    chk = tmp_path / "checklist_venue.yaml"
    shutil.copy2(REPO_ROOT / "data/checklist_venue.yaml", chk)

    # 模拟现场逐点推车停稳后按 Enter 录入：T1(1) + T2(3) + T3(2) + T4(2) + T5(2) = 10 次位姿
    poses = [
        (0.50, 0.00, 0.10),
        (1.80, -0.50, -0.40),
        (2.30, -0.10, -0.80),  # T2 alt_0 (>0.25m)
        (1.82, -0.52, -0.42),  # T2 alt_1 故意放得过近 (<0.25m) 验证分离提醒，但仍按规则录入
        (1.40, 1.20, 1.57),
        (1.40, 1.70, 1.57),
        (3.40, 1.10, 0.50),
        (3.85, 1.50, 0.05),
        (2.80, -0.40, 0.00),
        (2.40, 0.05, -0.35),
    ]
    idx = {"i": 0}

    def fake_status():
        x, y, th = poses[min(idx["i"], len(poses) - 1)]
        return {
            "pose": {"x": x, "y": y, "theta": th},
            "pose_source": {"source": "amcl", "age_s": 0.2, "ready": True},
            "scan_sectors": {"front_min_m": 0.90, "left_min_m": 0.80, "right_min_m": 0.80},
        }

    logs = []
    inputs = iter([""] * len(poses))

    def fake_input(prompt: str) -> str:
        logs.append(prompt)
        val = next(inputs)
        idx["i"] += 1
        return val

    res = rec.record_checklist_interactive(
        chk,
        status_fetcher=fake_status,
        input_fn=fake_input,
        output_fn=logs.append,
    )
    assert res["updated_ids"] == ["T1", "T2", "T3", "T4", "T5"]
    assert res["aborted"] is False
    assert any("距主视角仅" in msg for msg in logs)

    loaded = yaml.safe_load(chk.read_text(encoding="utf-8"))
    assert all(item["coord_status"] == "amcl_calibrated" for item in loaded)
    assert loaded[0]["pose"] == {"x": 0.5, "y": 0.0, "theta": 0.1}
    assert loaded[1]["alt_views"][0]["pose"] == {"x": 2.3, "y": -0.1, "theta": -0.8}

    # 验证写出的清单可直接通过 switch_map.validate_map_and_checklist（不触发 uncalibrated 拦截）
    map_img = tmp_path / "venue_map.pgm"
    map_img.write_bytes(b"P5\n4 4\n255\n" + b"\xfe" * 16)
    map_yaml = tmp_path / "venue_map.yaml"
    map_yaml.write_text("image: venue_map.pgm\nresolution: 0.05\norigin: [0, 0, 0]\n", encoding="utf-8")
    report = switch_map.validate_map_and_checklist(map_yaml, chk)
    assert report.uncalibrated_ids == ()
    assert report.item_count == 5


def test_record_checklist_quit_preserves_unrecorded_items_as_placeholder(tmp_path):
    chk = tmp_path / "checklist_venue.yaml"
    shutil.copy2(REPO_ROOT / "data/checklist_venue.yaml", chk)
    st = {
        "pose": {"x": 0.9, "y": 0.1, "theta": 0.0},
        "pose_source": {"source": "amcl", "age_s": 0.1, "ready": True},
        "scan_sectors": {"front_min_m": 1.0, "left_min_m": 1.0, "right_min_m": 1.0},
    }
    answers = iter(["", "q"])  # 录完 T1，到 T2 按 q 退出
    res = rec.record_checklist_interactive(
        chk,
        status_fetcher=lambda: st,
        input_fn=lambda _: next(answers),
        output_fn=lambda _: None,
    )
    assert res["aborted"] is True
    assert res["updated_ids"] == ["T1"]
    loaded = yaml.safe_load(chk.read_text(encoding="utf-8"))
    assert loaded[0]["coord_status"] == "amcl_calibrated"
    assert loaded[1]["coord_status"] == "placeholder_pending_slam_map"
