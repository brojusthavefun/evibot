"""Tests for RKNN vision, M260C DOA/ALSA audio, depth safety and IoT fallback behavior."""

import math

import numpy as np
import pytest

from src.agent import rules
from src.agent.agent import EvidenceAgent
from src.agent.scenarios import configure_scenario, mock_algorithm_profile
from src.robotclaw.backends import (
    DepthSafetyEstimator,
    InMemoryIotBackend,
    RgbdFrame,
    UnavailableIotBackend,
)
from src.robotclaw.interface import DetectionItem, EvidenceLevel, ObserveResult, Pose2D
from src.robotclaw.m260c_audio import M260CAudioBackend, parse_doa_to_relative_yaw
from src.robotclaw.mock_claw import MockRobotClaw
from src.robotclaw.rknn_vision import (
    RknnVisionBackend,
    build_vision_output,
    compute_laplacian_sharpness,
    crop_normalized_roi,
    decode_yolo_detections,
    preprocess_letterbox,
)
from src.robotclaw.ros2_claw import Ros2RobotClaw
from src.robotclaw.ros2_transport import FakeRos2Transport


def test_rknn_backend_degrades_honestly_when_model_or_runtime_missing():
    backend = RknnVisionBackend(model_path="/nonexistent/evibot.rknn")
    assert backend.is_ready() is False
    frame = RgbdFrame(rgb=[[[10, 10, 10]] * 4] * 4, timestamp_s=10.0)

    out = backend.detect(frame, "gas_stove")
    assert out.is_valid is False
    assert out.detections == []
    assert out.error_message in ("rknn_model_missing", "rknnlite_runtime_unavailable")

    sharpness, dets, err = backend.detect_roi(frame, [0.0, 0.0, 1.0, 1.0])
    assert sharpness == 0.0 and dets == [] and err is not None


def test_laplacian_sharpness_and_roi_crop():
    textured = [
        [[0, 0, 0], [255, 255, 255], [0, 0, 0], [255, 255, 255]],
        [[255, 255, 255], [0, 0, 0], [255, 255, 255], [0, 0, 0]],
        [[0, 0, 0], [255, 255, 255], [0, 0, 0], [255, 255, 255]],
        [[255, 255, 255], [0, 0, 0], [255, 255, 255], [0, 0, 0]],
    ]
    flat = [[[128, 128, 128]] * 4 for _ in range(4)]
    assert compute_laplacian_sharpness(textured) > compute_laplacian_sharpness(flat)
    roi = crop_normalized_roi(textured, [0.0, 0.0, 0.75, 0.75])
    assert len(roi) == 3 and len(roi[0]) == 3


def test_doa_angle_parsing_and_deadband():
    assert parse_doa_to_relative_yaw(5.0) == 0.0
    assert parse_doa_to_relative_yaw(352.0) == 0.0
    assert parse_doa_to_relative_yaw(90.0) == pytest.approx(math.pi / 2, abs=1e-6)
    assert parse_doa_to_relative_yaw(270.0) == pytest.approx(-math.pi / 2, abs=1e-6)


def test_m260c_audio_unconfigured_degrades_to_no_response():
    audio = M260CAudioBackend(alsa_device=None)
    assert audio.is_ready() is False
    assert audio.get_doa_angle() is None
    assert audio.speak("hello") is False
    answer, conf, no_resp, err = audio.listen(2.0)
    assert answer is None and conf == 0.0 and no_resp is True
    assert err == "audio_device_unconfigured"


def test_depth_estimator_flags_blind_zone_and_valid_zone():
    estimator = DepthSafetyEstimator(min_range_m=0.60, max_range_m=4.00, min_approach_clearance_m=0.50)
    near = estimator.assess([[0.30, 0.35], [0.40, 0.45]])
    assert near.safe_for_approach is False
    assert near.min_distance_m == pytest.approx(0.30)

    clear = estimator.assess([[1.5, 1.8], [2.0, 2.2]])
    assert clear.safe_for_approach is True
    assert clear.valid_ratio == pytest.approx(1.0)
    assert clear.estimated_occlusion == pytest.approx(0.0)


def test_unavailable_iot_and_vision_escalate_agent_to_l3():
    now = 100.0
    frame = RgbdFrame(rgb=[[[50, 50, 50]] * 4] * 4, depth=[[1.5, 1.5]], timestamp_s=now)
    transport = FakeRos2Transport(ready=True, rgbd_frame=frame)
    claw = Ros2RobotClaw(
        transport=transport,
        vision_backend=RknnVisionBackend(),
        audio_backend=M260CAudioBackend(),
        iot_backend=UnavailableIotBackend(),
        sleep_fn=lambda _: None,
        clock_fn=lambda: now,
    )
    iot = claw.query_iot("gas_sensor_kitchen", "ppm")
    assert iot.stale is True and iot.value is None

    item = configure_scenario(MockRobotClaw(), "l2")
    records = EvidenceAgent(claw, mock_algorithm_profile(item), [item]).run()
    assert len(records) == 1
    assert records[0].level == EvidenceLevel.L3_UNCONFIRMED


def test_in_memory_iot_checks_staleness():
    iot = InMemoryIotBackend(max_age_s=5.0)
    assert iot.query("gas", "ppm").stale is True
    iot.update("gas", "ppm", 12.0, timestamp=1.0)
    assert iot.query("gas", "ppm").stale is True


def test_yolo_preprocess_decode_nms_depth_roi_and_rules_contract():
    rgb = np.zeros((480, 640, 3), dtype=np.uint8)
    depth = np.full((480, 640), 1.85, dtype=np.float32)
    tensor, lb = preprocess_letterbox(rgb, input_size=(640, 640), normalize=True, layout="nchw")
    assert tensor.shape == (1, 3, 640, 640)
    assert lb.pad_y == pytest.approx(80.0)

    # YOLOv5 format (1, 3, 7): 2 overlapping boxes for class 0 (door_closed) + 1 low-conf box
    raw_v5 = np.array([[
        [320.0, 320.0, 160.0, 240.0, 0.96, 0.98, 0.02],
        [324.0, 322.0, 158.0, 236.0, 0.80, 0.95, 0.05],
        [100.0, 100.0, 60.0, 60.0, 0.20, 0.90, 0.10],
    ]], dtype=np.float32)
    dets = decode_yolo_detections(
        raw_v5,
        lb,
        class_names=["door_closed", "door_open"],
        conf_threshold=0.50,
        iou_threshold=0.45,
        yolo_format="v5",
        depth_map=depth,
    )
    assert len(dets) == 1
    assert dets[0].label == "door_closed"
    assert dets[0].depth == pytest.approx(1.85, abs=0.02)
    assert dets[0].bbox[0] == pytest.approx(0.375, abs=0.01)

    vision_out = build_vision_output("front_door", dets)
    obs = ObserveResult(
        detections=vision_out.detections,
        scene_graph=vision_out.scene_graph,
        occlusion=vision_out.occlusion,
        is_valid=vision_out.is_valid,
    )
    assert rules.observation_normal(obs, {"target_id": "front_door"}) is True


def test_yolov8_transposed_output_decoding():
    rgb = np.zeros((480, 640, 3), dtype=np.uint8)
    _, lb = preprocess_letterbox(rgb, input_size=(640, 640), normalize=False, layout="nhwc")
    # (1, 6, 120): 4 bbox + 2 classes across 120 anchors
    raw_v8 = np.zeros((1, 6, 120), dtype=np.float32)
    raw_v8[0, :4, 10] = [320.0, 320.0, 120.0, 120.0]
    raw_v8[0, 4, 10] = 0.92  # knob_off
    raw_v8[0, 5, 10] = 0.05
    dets = decode_yolo_detections(
        raw_v8, lb, class_names=["knob_off", "knob_on"], conf_threshold=0.50
    )
    assert len(dets) == 1 and dets[0].label == "knob_off"


def test_onnx_backend_degrades_honestly_when_invalid_or_runtime_missing(tmp_path):
    dummy_onnx = tmp_path / "evibot.onnx"
    dummy_onnx.write_bytes(b"not_a_valid_onnx")
    backend = RknnVisionBackend(model_path=dummy_onnx)
    assert backend.initialize() is False
    assert backend.is_ready() is False
    assert backend.last_error == "onnxruntime_unavailable" or backend.last_error.startswith("onnx_load_failed:")


def test_yolo_per_class_nms_does_not_suppress_across_classes():
    rgb = np.zeros((480, 640, 3), dtype=np.uint8)
    _, lb = preprocess_letterbox(rgb, input_size=(640, 640), normalize=True, layout="nchw")
    # Two nearly identical boxes from DIFFERENT classes + one duplicate of class 0
    raw_v5 = np.array([[
        [320.0, 320.0, 160.0, 200.0, 0.95, 0.96, 0.04],  # class 0: door_closed
        [322.0, 321.0, 158.0, 198.0, 0.90, 0.05, 0.95],  # class 1: door_open (must NOT be suppressed!)
        [324.0, 322.0, 156.0, 196.0, 0.70, 0.92, 0.08],  # class 0 duplicate (must be suppressed)
    ]], dtype=np.float32)
    dets = decode_yolo_detections(
        raw_v5,
        lb,
        class_names=["door_closed", "door_open"],
        conf_threshold=0.50,
        iou_threshold=0.45,
        yolo_format="v5",
    )
    assert [d.label for d in dets] == ["door_closed", "door_open"]
    mixed_out = build_vision_output("front_door", dets)
    assert mixed_out.scene_graph["status"] == "anomaly_detected"
    assert "door_state" not in mixed_out.scene_graph


def test_depth_estimator_handles_smooth_floor_holes_and_far_field_vs_covered_lens():
    estimator = DepthSafetyEstimator(min_range_m=0.40, max_range_m=2.00, min_approach_clearance_m=0.50)

    # Simulate real Astra S corridor frame: bottom 46% smooth floor=0.0, top 54% positive in [1.6, 3.3]m
    corridor = np.zeros((480, 640), dtype=np.float32)
    corridor[:260, :] = 2.25
    corridor[100:260, :200] = 1.75
    res_corridor = estimator.assess(corridor)
    assert res_corridor.safe_for_approach is True
    assert res_corridor.min_distance_m == pytest.approx(1.75)
    assert res_corridor.estimated_occlusion < 0.20

    # Covered lens / 88% zero dropout -> must raise occlusion >= 0.20 (cannot confirm L0)
    occluded = np.zeros((100, 100), dtype=np.float32)
    occluded[:12, :] = 1.2
    res_occluded = estimator.assess(occluded)
    assert res_occluded.estimated_occlusion >= 0.20


def test_absence_is_clear_and_covered_lens_never_fakes_safe():
    from src.robotclaw.backends import RgbdFrame
    from src.robotclaw.rknn_vision import assess_visual_frame_quality

    # Direct build_vision_output without verified frame clarity must NOT fake clear for T1/T5
    unverified_t1 = build_vision_output("floor_obstacles", [])
    assert unverified_t1.detections == []
    assert unverified_t1.scene_graph["status"] == "not_detected"
    assert unverified_t1.occlusion >= 0.50

    # Presence-required target must remain not_detected even when frame_clear=True
    absent_cup = build_vision_output("fallen_cup", [], occlusion=0.03, frame_clear=True)
    assert absent_cup.detections == []
    assert absent_cup.scene_graph["status"] == "not_detected"

    # Verified clear T1 -> synthesizes floor_obstacles_clear satisfying rules.observation_normal
    clear_t1 = build_vision_output(
        "floor_obstacles", [], occlusion=0.04, frame_clear=True, clear_confidence=0.91, clear_depth_m=1.25
    )
    assert len(clear_t1.detections) == 1
    assert clear_t1.detections[0].label == "floor_obstacles_clear"
    assert clear_t1.scene_graph["status"] == "clear"
    assert clear_t1.scene_graph["absence_verified"] is True
    obs_t1 = ObserveResult(clear_t1.detections, clear_t1.scene_graph, clear_t1.occlusion, is_valid=True)
    assert rules.observation_normal(obs_t1, {"target_id": "floor_obstacles"}) is True

    # High occlusion blocks absence-is-clear even if frame_clear=True was mistakenly passed
    blocked_t1 = build_vision_output("floor_obstacles", [], occlusion=0.32, frame_clear=True)
    assert blocked_t1.detections == []
    assert blocked_t1.occlusion >= 0.50

    # Real frame quality check: dark/covered RGB+D fails frame_clear; textured sharp RGB+D passes
    dark_rgb = np.zeros((120, 160, 3), dtype=np.uint8)
    dark_depth = np.zeros((120, 160), dtype=np.float32)
    q_dark = assess_visual_frame_quality(dark_rgb, dark_depth)
    assert q_dark["frame_clear"] is False
    assert q_dark["occlusion"] >= 0.80

    # Sub-threshold weak candidate (e.g. 0.36) blocks premature L0 >= 0.85 confidence
    grid_y, grid_x = np.indices((120, 160))
    sharp_rgb = (((grid_x // 4 + grid_y // 4) % 2) * 180 + 30).astype(np.uint8)
    sharp_rgb = np.repeat(sharp_rgb[:, :, None], 3, axis=2)
    clear_depth = np.full((120, 160), 1.6, dtype=np.float32)
    q_clear = assess_visual_frame_quality(sharp_rgb, clear_depth, subthreshold_hazard_max=0.02)
    q_suspicious = assess_visual_frame_quality(sharp_rgb, clear_depth, subthreshold_hazard_max=0.36)
    assert q_clear["frame_clear"] is True
    assert q_clear["clear_confidence"] >= 0.88
    assert q_suspicious["clear_confidence"] < 0.85

    # Label-independent occlusion: same quality occlusion applies equally to normal vs anomaly labels
    same_occ_ok = build_vision_output(
        "fallen_cup", [DetectionItem("cup_dry", 0.93, [0.1, 0.1, 0.3, 0.3])], occlusion=q_clear["occlusion"]
    )
    same_occ_bad = build_vision_output(
        "fallen_cup", [DetectionItem("fallen_cup", 0.93, [0.1, 0.1, 0.3, 0.3])], occlusion=q_clear["occlusion"]
    )
    assert same_occ_ok.occlusion == pytest.approx(same_occ_bad.occlusion)


def test_cross_target_detection_isolation():
    # Clean mug (cup_dry) in background must not falsely fail floor_obstacles when frame is clear
    t1_with_cup = build_vision_output(
        "floor_obstacles",
        [DetectionItem("cup_dry", 0.92, [0.7, 0.2, 0.8, 0.4])],
        occlusion=0.04,
        frame_clear=True,
        clear_confidence=0.90,
    )
    assert t1_with_cup.scene_graph["status"] == "clear"
    assert [d.label for d in t1_with_cup.detections] == ["floor_obstacles_clear"]
    assert [d["label"] for d in t1_with_cup.scene_graph["context_detections"]] == ["cup_dry"]

    # Adjacent slipper (floor_obstacle) must be isolated into context_detections when inspecting fallen_cup
    t2_with_slipper = build_vision_output(
        "fallen_cup",
        [
            DetectionItem("cup_dry", 0.94, [0.6, 0.5, 0.7, 0.8]),
            DetectionItem("floor_obstacle", 0.91, [0.2, 0.6, 0.4, 0.8]),
        ],
        occlusion=0.04,
    )
    assert t2_with_slipper.scene_graph["status"] == "clear"
    assert [d.label for d in t2_with_slipper.detections] == ["cup_dry"]
    assert [d["label"] for d in t2_with_slipper.scene_graph["context_detections"]] == ["floor_obstacle"]


def test_stage1_v2_onnx_end_to_end_offline_validation():
    import json
    from pathlib import Path
    import yaml
    from PIL import Image

    repo_root = Path(__file__).resolve().parent.parent
    onnx_path = repo_root / "results/yolo_runs/stage1_v2/stage1_v2_yolov8n.onnx"
    manifest_path = repo_root / "results/rgbd_captures/manifest.jsonl"
    split_path = repo_root / "results/yolo_dataset_stage1/split_manifest.json"
    if not (onnx_path.is_file() and manifest_path.is_file() and split_path.is_file()):
        pytest.skip("local stage1_v2 ONNX model or rgbd captures not present")

    dorm = {
        item["id"]: item
        for item in yaml.safe_load((repo_root / "data/checklist_dorm.yaml").read_text(encoding="utf-8"))
    }
    algo = yaml.safe_load((repo_root / "config/s100_plus_algorithm.yaml").read_text(encoding="utf-8"))
    split = json.loads(split_path.read_text(encoding="utf-8"))
    test_ids = set(split["splits"]["test"]["capture_ids"])
    by_group = {}
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            rec = json.loads(line)
            by_group.setdefault(rec["group"], []).append(rec)

    def load_rgbd(rec):
        rp = repo_root / "results/rgbd_captures" / rec["rgb_path"].split("results/rgbd_captures/", 1)[1]
        dp = repo_root / "results/rgbd_captures" / rec["depth_path"].split("results/rgbd_captures/", 1)[1]
        rgb = np.asarray(Image.open(rp).convert("RGB"))
        depth = np.asarray(Image.open(dp), dtype=np.float32) / 1000.0
        return RgbdFrame(
            rgb=rgb,
            depth=depth,
            width=rgb.shape[1],
            height=rgb.shape[0],
            timestamp_s=1000.0,
            frame_id="camera_color_optical_frame",
            depth_timestamp_s=1000.0,
            depth_frame_id="camera_color_optical_frame",
        )

    vision = RknnVisionBackend(
        model_path=onnx_path,
        class_names=["cup_dry", "fallen_cup", "water_spill", "floor_obstacle"],
        conf_threshold=0.45,
    )
    assert vision.initialize() is True

    def run_agent_single(item, frame):
        transport = FakeRos2Transport(
            ready=True,
            initial_pose=Pose2D(0.0, 0.0, 0.0),
            scan_sectors={"front_min_m": 2.0, "left_min_m": 1.5, "right_min_m": 1.5},
            rgbd_frame=frame,
        )
        claw = Ros2RobotClaw(
            transport=transport,
            vision_backend=vision,
            sleep_fn=lambda _: None,
            clock_fn=lambda: 1000.0,
        )
        return EvidenceAgent(claw, {"inspection_strategy": "evidence", "algorithm": algo}, [item]).run()[0]

    # 1) Clean corridor (g25) passes T1 at L0 with real floor_obstacles_clear and measured depth occlusion
    rec_t1_clear = run_agent_single(dorm["T1"], load_rgbd(by_group["g25"][0]))
    assert rec_t1_clear.level == EvidenceLevel.L0_GLANCE
    assert rec_t1_clear.details["observation"]["detections"][0]["label"] == "floor_obstacles_clear"
    assert rec_t1_clear.details["observation"]["occlusion"] < 0.20

    # 2) Frozen test obstacle (g07) blocks T1 honestly as L3 with anomaly_detected
    fr_g07 = load_rgbd([r for r in by_group["g07"] if r["capture_id"] in test_ids][0])
    rec_t1_obs = run_agent_single(dorm["T1"], fr_g07)
    assert rec_t1_obs.level == EvidenceLevel.L3_UNCONFIRMED
    assert rec_t1_obs.details["observation"]["scene_graph"]["status"] == "anomaly_detected"
    assert rec_t1_obs.details["observation"]["detections"][0]["label"] == "floor_obstacle"

    # 3) Covered dark lens must be detected as occluded by vision backend and never fake clear
    dark_fr = RgbdFrame(
        rgb=np.zeros((480, 640, 3), dtype=np.uint8),
        depth=np.zeros((480, 640), dtype=np.float32),
        width=640,
        height=480,
        timestamp_s=1000.0,
    )
    dark_out = vision.detect(dark_fr, "floor_obstacles")
    assert dark_out.detections == []
    assert dark_out.scene_graph["status"] == "occluded"
    assert dark_out.occlusion >= 0.80

    # 4) Frozen test doorway clear (g10) achieves L1 on T5 with corridor_passage_clear
    fr_g10 = load_rgbd([r for r in by_group["g10"] if r["capture_id"] in test_ids][0])
    rec_t5_clear = run_agent_single(dorm["T5"], fr_g10)
    assert rec_t5_clear.level == EvidenceLevel.L1_APPROACH
    assert rec_t5_clear.details["observation"]["detections"][0]["label"] == "corridor_passage_clear"

    # 5) Frozen test fallen_cup (g01) triggers anomaly_detected -> L3_UNCONFIRMED
    fr_g01 = load_rgbd([r for r in by_group["g01"] if r["capture_id"] in test_ids][0])
    rec_t2_fallen = run_agent_single(dorm["T2"], fr_g01)
    assert rec_t2_fallen.level == EvidenceLevel.L3_UNCONFIRMED
    assert rec_t2_fallen.details["observation"]["scene_graph"]["status"] == "anomaly_detected"

    # 6) Cross-target isolation: clean cup_dry in g19 (test) does not pollute T1 corridor check
    fr_g19 = load_rgbd([r for r in by_group["g19"] if r["capture_id"] in test_ids][0])
    rec_t1_g19 = run_agent_single(dorm["T1"], fr_g19)
    assert rec_t1_g19.level == EvidenceLevel.L0_GLANCE
    assert rec_t1_g19.details["observation"]["scene_graph"]["context_detections"][0]["label"] == "cup_dry"


def test_navigation_depth_clearance_allows_side_bypass_and_stops_head_on():
    estimator = DepthSafetyEstimator(min_range_m=0.40, max_range_m=2.00, min_approach_clearance_m=0.50)

    # Peripheral side obstacles (left/right edges) & bottom floor edge at 0.45m should let Nav2 bypass
    bypass_frame = np.full((100, 100), 1.60, dtype=np.float32)
    bypass_frame[:, :15] = 0.45
    bypass_frame[85:, :] = 0.48
    assert estimator.assess_navigation_clearance(bypass_frame, min_clearance_m=0.42).safe_for_approach is True

    # Real obstacle cluster inside forward chassis corridor must still stop immediately
    blocked_frame = np.full((100, 100), 1.60, dtype=np.float32)
    blocked_frame[30:60, 35:65] = 0.35
    res_blocked = estimator.assess_navigation_clearance(blocked_frame, min_clearance_m=0.42)
    assert res_blocked.safe_for_approach is False
    assert res_blocked.reason == "depth_obstacle_too_close:0.35m"

    # High near-blind coverage must always block regardless of ROI
    covered = np.full((100, 100), 0.25, dtype=np.float32)
    assert estimator.assess_navigation_clearance(covered, min_clearance_m=0.36).safe_for_approach is False


def test_indoor_sharpness_calibration_allows_026_and_blocks_blurry():
    from src.robotclaw.rknn_vision import assess_visual_frame_quality

    # Build a synthetic textured indoor frame with clean features + uniform dark-ish background
    base = np.full((120, 160, 3), 90, dtype=np.uint8)
    for y in range(20, 100, 8):
        base[y:y+2, 20:140] = 128
    base[:, 140:] = 150
    depth = np.full((120, 160), 1.40, dtype=np.float32)
    q = assess_visual_frame_quality(base, depth)
    assert q["frame_clear"] is True
    assert q["clear_confidence"] >= 0.90

    # Extremely blurred / uniform frame must still stay obscured
    blurry = np.full((120, 160, 3), 90, dtype=np.uint8)
    blurry[:, 80:] = 94
    q_blur = assess_visual_frame_quality(blurry, depth)
    assert q_blur["frame_clear"] is False
    assert q_blur["clear_confidence"] == 0.0


