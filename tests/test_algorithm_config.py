"""Tests for S100 Plus 11/25 algorithm config (rule_cross + heuristic_pose_cost) and G1 preflight."""

from argparse import Namespace
from pathlib import Path
import time

import pytest
import yaml

from scripts.verify_ros2_nav2 import load_algorithm_config, run_agent, validate_agent_preflight
from src.agent.agent import EvidenceAgent
from src.robotclaw.backends import RgbdFrame
from src.robotclaw.interface import (
    AskHumanResult,
    DetectionItem,
    EvidenceLevel,
    IotResult,
    ObserveResult,
    Pose2D,
)
from src.robotclaw.mock_claw import MockRobotClaw
from src.robotclaw.rknn_vision import VisionOutput, build_vision_output
from src.robotclaw.ros2_claw import Ros2RobotClaw
from tests.test_ros2_claw import FakeRos2Transport


REPO_ROOT = Path(__file__).resolve().parent.parent


def _s100_algorithm() -> dict:
    return load_algorithm_config(REPO_ROOT / "config/s100_plus_algorithm.yaml")


def _sample_dorm_item(item_id: str) -> dict:
    items = yaml.safe_load((REPO_ROOT / "data/checklist_dorm.yaml").read_text(encoding="utf-8"))
    return next(item for item in items if item["id"] == item_id)


def test_s100_algorithm_yaml_matches_1125_contract():
    algo = _s100_algorithm()
    assert algo["algorithm_version"] == "s100_plus_v1_rule_cross_heuristic"
    assert algo["fusion"]["mode"] == "rule_cross"
    assert algo["fusion"]["calibrated"] is False
    assert algo["fusion"]["provenance"].strip()
    assert algo["nbv"]["mode"] == "heuristic_pose_cost"
    assert algo["nbv"]["calibrated_eig"] is False
    assert algo["nbv"]["provenance"].strip()
    assert algo["nbv"]["cost"]["settle_s"] == pytest.approx(0.65)


def test_rule_cross_keeps_visual_confidence_and_distinguishes_raw_iot_rejection():
    algo = _s100_algorithm()
    profile = {"inspection_strategy": "evidence", "algorithm": algo}

    # Case 1: visual confidence 0.93 + fresh normal IoT -> L2_CROSS retaining 0.93 (no DS inflation)
    claw = MockRobotClaw()
    t3 = _sample_dorm_item("T3")
    # Keep L0 occluded so agent goes L0 -> L1 (heuristic_pose_cost) -> L2 (rule_cross)
    claw.observe_sequences["heater_appliance"] = [
        ObserveResult([DetectionItem("power_off", 0.93, [0.2, 0.2, 0.6, 0.6])], {"status": "clear"}, 0.45),
        ObserveResult([DetectionItem("power_off", 0.93, [0.2, 0.2, 0.6, 0.6])], {"status": "clear"}, 0.05),
    ]
    claw.preset_iots["iot_smart_plug_power:watt"] = IotResult(
        "iot_smart_plug_power", "watt", 0.5, time.time(), False
    )
    rec = EvidenceAgent(claw, profile, [t3]).run()[0]
    assert rec.level == EvidenceLevel.L2_CROSS
    assert rec.confidence == pytest.approx(0.93)
    assert rec.details["fusion"]["mode"] == "rule_cross"
    assert rec.details["fusion"]["calibrated"] is False
    assert rec.details["nbv_decisions"][0]["mode"] == "heuristic_pose_cost"
    assert rec.details["nbv_decisions"][0]["calibrated_eig"] is False

    # Case 2: raw IoT abnormal/high wattage is rejected BEFORE rule_cross (not a DS conflict code)
    claw_bad = MockRobotClaw()
    claw_bad.preset_observes["heater_appliance"] = ObserveResult(
        [DetectionItem("power_off", 0.93, [0.2, 0.2, 0.6, 0.6])], {"status": "clear"}, 0.05
    )
    claw_bad.preset_iots["iot_smart_plug_power:watt"] = IotResult(
        "iot_smart_plug_power", "watt", 850.0, time.time(), False
    )
    rec_bad = EvidenceAgent(claw_bad, profile, [t3]).run()[0]
    assert rec_bad.level == EvidenceLevel.L3_UNCONFIRMED
    assert "iot_stale_invalid_or_abnormal:iot_smart_plug_power" in rec_bad.details["reason_codes"]
    assert "ds_conflict_limit_reached" not in rec_bad.details["reason_codes"]


def test_rule_cross_requires_l2_visual_confidence_and_provenance():
    algo = _s100_algorithm()
    t3 = _sample_dorm_item("T3")

    # Visual confidence 0.89 < MIN_L2_CONFIDENCE (0.92): IoT cannot boost uncalibrated rule_cross to L2
    claw_low = MockRobotClaw()
    claw_low.preset_observes["heater_appliance"] = ObserveResult(
        [DetectionItem("power_off", 0.89, [0.2, 0.2, 0.6, 0.6])], {"status": "clear"}, 0.05
    )
    claw_low.preset_iots["iot_smart_plug_power:watt"] = IotResult(
        "iot_smart_plug_power", "watt", 0.0, time.time(), False
    )
    rec_low = EvidenceAgent(claw_low, {"inspection_strategy": "evidence", "algorithm": algo}, [t3]).run()[0]
    assert rec_low.level == EvidenceLevel.L3_UNCONFIRMED
    assert "visual_confidence_below_l2" in rec_low.details["reason_codes"]

    # Missing provenance fails configuration check cleanly
    algo_no_prov = {"nbv": algo["nbv"], "fusion": {"mode": "rule_cross", "provenance": ""}}
    claw_np = MockRobotClaw()
    claw_np.preset_observes["heater_appliance"] = ObserveResult(
        [DetectionItem("power_off", 0.95, [0.2, 0.2, 0.6, 0.6])], {"status": "clear"}, 0.05
    )
    claw_np.preset_iots["iot_smart_plug_power:watt"] = IotResult(
        "iot_smart_plug_power", "watt", 0.0, time.time(), False
    )
    rec_np = EvidenceAgent(claw_np, {"inspection_strategy": "evidence", "algorithm": algo_no_prov}, [t3]).run()[0]
    assert rec_np.level == EvidenceLevel.L3_UNCONFIRMED
    assert "fusion_configuration_invalid" in rec_np.details["reason_codes"]


def test_heuristic_pose_cost_picks_lowest_cost_view():
    algo = _s100_algorithm()
    claw = MockRobotClaw()
    t2 = _sample_dorm_item("T2")
    claw.observe_sequences["fallen_cup"] = [
        ObserveResult([DetectionItem("cup_dry", 0.94, [0.2, 0.2, 0.5, 0.5])], {"status": "clear"}, 0.45),
        ObserveResult([DetectionItem("cup_dry", 0.94, [0.2, 0.2, 0.5, 0.5])], {"status": "clear"}, 0.03),
    ]
    rec = EvidenceAgent(claw, {"inspection_strategy": "evidence", "algorithm": algo}, [t2]).run()[0]
    assert rec.level == EvidenceLevel.L1_APPROACH
    decisions = rec.details["nbv_decisions"]
    assert len(decisions) == 1
    assert decisions[0]["mode"] == "heuristic_pose_cost"
    assert decisions[0]["calibrated_eig"] is False
    min_cost_entry = min(decisions[0]["scores"], key=lambda s: s["cost"])
    assert decisions[0]["selected_view"] == min_cost_entry["view_id"]


def test_build_vision_output_fallen_cup_clear():
    out = build_vision_output("fallen_cup", [DetectionItem("cup_dry", 0.94, [0.1, 0.1, 0.3, 0.3])])
    assert out.scene_graph["status"] == "clear"
    assert out.is_valid is True


def test_g1_preflight_blocks_missing_artifacts_and_allows_calibrated_t2(tmp_path):
    dummy_model = tmp_path / "dummy.rknn"
    dummy_model.write_bytes(b"rknn")
    all_dorm = [_sample_dorm_item(item_id) for item_id in ("T1", "T2", "T3", "T4", "T5")]
    placeholder_item = {**all_dorm[0], "id": "T_UNSET", "coord_status": "placeholder_pending_slam_map"}
    algo = _s100_algorithm()
    rgbd = RgbdFrame(
        rgb=[[[0, 0, 0]]],
        depth=[[1.2]],
        timestamp_s=100.0,
        frame_id="camera_color_optical_frame",
        depth_timestamp_s=100.0,
        depth_frame_id="camera_color_optical_frame",
    )

    ok_errors = validate_agent_preflight(
        map_path=REPO_ROOT / "maps/dorm_map.yaml",
        checklist_path=REPO_ROOT / "data/checklist_dorm.yaml",
        checklist_items=all_dorm,
        model_path=dummy_model,
        class_names=["cup_dry", "fallen_cup"],
        vision_ready=True,
        algorithm=algo,
        pose=Pose2D(0.0, 0.0, 0.0),
        scan={"front_min_m": 1.5, "left_min_m": 1.0, "right_min_m": 1.0},
        rgbd=rgbd,
    )
    assert ok_errors == []

    # Uncalibrated placeholder item, gazebo checklist_12, missing map/model/sensors/algo must all block
    bad_errors = validate_agent_preflight(
        map_path=None,
        checklist_path=REPO_ROOT / "data/checklist_12.yaml",
        checklist_items=[placeholder_item],
        model_path=None,
        class_names=None,
        vision_ready=False,
        algorithm={},
        pose=None,
        scan=None,
        rgbd=None,
    )
    assert "map_path_missing_or_not_found" in bad_errors
    assert "gazebo_default_checklist_forbidden" in bad_errors
    assert "uncalibrated_item_pose:T_UNSET" in bad_errors
    assert "model_path_missing_or_not_found" in bad_errors
    assert "class_names_missing" in bad_errors
    assert "algorithm_nbv_missing_or_no_provenance" in bad_errors
    assert "algorithm_fusion_missing_or_no_provenance" in bad_errors
    assert "sensor_pose_missing" in bad_errors
    assert "sensor_scan_missing" in bad_errors
    assert "sensor_rgb_missing" in bad_errors

    # run_agent must not call move_to when preflight fails
    transport = FakeRos2Transport(ready=True)
    claw = Ros2RobotClaw(transport=transport, sleep_fn=lambda _: None)
    args = Namespace(
        wait_s=0.1,
        checklist=REPO_ROOT / "data/checklist_dorm.yaml",
        item_id="T1",
        map_path=REPO_ROOT / "maps/dorm_map.yaml",
        model_path=None,
        class_names="",
        algorithm_config=REPO_ROOT / "config/s100_plus_algorithm.yaml",
        strategy="evidence",
    )
    rc = run_agent(claw, args)
    assert rc == 2
    assert transport.nav_goals == []
