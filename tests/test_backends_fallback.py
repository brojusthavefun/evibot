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
from src.robotclaw.interface import EvidenceLevel, ObserveResult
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
