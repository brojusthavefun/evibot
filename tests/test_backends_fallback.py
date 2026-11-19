"""Tests for RKNN vision, M260C DOA/ALSA audio, depth safety and IoT fallback behavior."""

import math

import pytest

from src.agent.agent import EvidenceAgent
from src.agent.scenarios import configure_scenario, mock_algorithm_profile
from src.robotclaw.backends import (
    DepthSafetyEstimator,
    InMemoryIotBackend,
    RgbdFrame,
    UnavailableIotBackend,
)
from src.robotclaw.interface import EvidenceLevel
from src.robotclaw.m260c_audio import M260CAudioBackend, parse_doa_to_relative_yaw
from src.robotclaw.mock_claw import MockRobotClaw
from src.robotclaw.rknn_vision import RknnVisionBackend, compute_laplacian_sharpness, crop_normalized_roi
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
