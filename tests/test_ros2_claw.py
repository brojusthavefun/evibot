"""Host offline unit tests for Ros2RobotClaw using FakeRos2Transport (no ROS 2 needed)."""

import json
import math
import struct
import time
from types import SimpleNamespace

import numpy as np
import pytest

from src.agent.agent import EvidenceAgent
from src.agent.scenarios import configure_scenario, mock_algorithm_profile
from src.robotclaw.backends import InMemoryIotBackend, RgbdFrame, VisionOutput
from src.robotclaw.interface import (
    AskHumanResult,
    DetectionItem,
    EvidenceLevel,
    EvidenceRecord,
    IotResult,
    MoveResult,
    NavigationMode,
    ObserveResult,
    Pose2D,
    RobotClawInterface,
    ZoomResult,
)
from src.robotclaw.m260c_audio import M260CAudioBackend
from src.robotclaw.rknn_vision import RknnVisionBackend, compute_laplacian_sharpness, crop_normalized_roi
from src.robotclaw.ros2_claw import Ros2RobotClaw
from src.robotclaw.ros2_transport import (
    FakeRos2Transport,
    RclpyNav2Transport,
    extract_scan_sectors,
    quaternion_to_yaw,
    yaw_to_quaternion,
)


def _sample_rgb(val_a=10, val_b=220):
    return [
        [[val_a, val_a, val_a], [val_b, val_b, val_b], [val_a, val_a, val_a], [val_b, val_b, val_b]],
        [[val_b, val_b, val_b], [val_a, val_a, val_a], [val_b, val_b, val_b], [val_a, val_a, val_a]],
        [[val_a, val_a, val_a], [val_b, val_b, val_b], [val_a, val_a, val_a], [val_b, val_b, val_b]],
        [[val_b, val_b, val_b], [val_a, val_a, val_a], [val_b, val_b, val_b], [val_a, val_a, val_a]],
    ]


def test_quaternion_roundtrip_and_scan_sector_filtering():
    for angle in (-2.8, -1.57, 0.0, 0.75, 3.1):
        qx, qy, qz, qw = yaw_to_quaternion(angle)
        assert quaternion_to_yaw(qx, qy, qz, qw) == pytest.approx(angle, abs=1e-6)

    ranges = [0.10] * 360  # self-reflections < 0.24m must be filtered out
    ranges[10] = 0.80      # front sector
    ranges[45] = 0.55      # left sector
    ranges[310] = 0.65     # right sector
    sectors = extract_scan_sectors(ranges, range_max=10.0, self_filter_radius_m=0.24)
    assert sectors["front_min_m"] == pytest.approx(0.80)
    assert sectors["left_min_m"] == pytest.approx(0.55)
    assert sectors["right_min_m"] == pytest.approx(0.65)


def test_ros2_claw_satisfies_full_contract_with_fake_transport(tmp_path):
    now = 1000.0
    frame = RgbdFrame(
        rgb=_sample_rgb(),
        depth=[[1.6, 1.8], [1.7, 1.9]],
        width=4,
        height=4,
        timestamp_s=now,
        frame_id="camera_color_optical_frame",
    )
    transport = FakeRos2Transport(
        ready=True,
        initial_pose=Pose2D(0.0, 0.0, 0.0),
        scan_sectors={"front_min_m": 2.0, "left_min_m": 1.5, "right_min_m": 1.5},
        rgbd_frame=frame,
    )
    vision = RknnVisionBackend(
        inference_fn=lambda rgb, depth, target: VisionOutput(
            detections=[DetectionItem("door_closed", 0.95, [0.1, 0.1, 0.9, 0.9], depth=1.6)],
            scene_graph={"status": "clear", "door_state": "closed_and_locked"},
            occlusion=0.04,
            is_valid=True,
        )
    )
    audio = M260CAudioBackend(
        doa_reader=lambda: 90.0,
        tts_speaker=lambda text: True,
        asr_listener=lambda timeout_s: ("现场正常", 0.91, False),
    )
    iot = InMemoryIotBackend(clock_fn=lambda: now)
    iot.update("gas_sensor_kitchen", "ppm", 7.5, timestamp=now)
    log_path = tmp_path / "evidence.jsonl"

    claw = Ros2RobotClaw(
        transport=transport,
        vision_backend=vision,
        audio_backend=audio,
        iot_backend=iot,
        evidence_log_path=log_path,
        sleep_fn=lambda _: None,
        clock_fn=lambda: now,
    )
    assert isinstance(claw, RobotClawInterface)

    move_res = claw.move_to(Pose2D(1.0, 0.5, 0.0), mode=NavigationMode.FAST)
    assert isinstance(move_res, MoveResult) and move_res.reached is True
    assert transport.nav_goals[-1][1] == 45.0
    assert transport.cmd_vel_history[-1] == (0.0, 0.0)

    obs_res = claw.observe("front_door", dwell_ms=200)
    assert isinstance(obs_res, ObserveResult) and obs_res.is_valid is True
    assert obs_res.detections[0].label == "door_closed"
    assert obs_res.occlusion < 0.2

    zoom_res = claw.zoom_in([0.1, 0.1, 0.9, 0.9], level=2.0)
    assert isinstance(zoom_res, ZoomResult) and zoom_res.is_valid is True
    assert 0.0 < zoom_res.sharpness <= 1.0

    iot_res = claw.query_iot("gas_sensor_kitchen", "ppm")
    assert isinstance(iot_res, IotResult) and iot_res.stale is False and iot_res.value == 7.5

    human_res = claw.ask_human("请问现场正常吗？", timeout_s=3.0)
    assert isinstance(human_res, AskHumanResult)
    assert human_res.no_response is False and human_res.answer == "现场正常"
    # DOA 90 deg 触发原地转向 (vx=0, omega>0)，结束后发布零速停车
    assert any(vx == 0.0 and omega > 0.0 for vx, omega in transport.cmd_vel_history)
    assert transport.cmd_vel_history[-1] == (0.0, 0.0)

    ok = claw.emit_evidence(
        EvidenceRecord("A1", EvidenceLevel.L0_GLANCE, ["observe"], 0.95, now, "ok")
    )
    assert ok is True
    assert len(claw.emitted_evidences) == 1
    assert json.loads(log_path.read_text(encoding="utf-8").strip())["item_id"] == "A1"


def test_move_to_stops_base_on_exception_and_blocks_near_obstacles():
    frame = RgbdFrame(rgb=_sample_rgb(), depth=[[0.35, 0.40]], timestamp_s=100.0)
    transport = FakeRos2Transport(
        ready=True,
        scan_sectors={"front_min_m": 1.2, "left_min_m": 1.2, "right_min_m": 1.2},
        rgbd_frame=frame,
    )
    claw = Ros2RobotClaw(transport=transport, sleep_fn=lambda _: None, clock_fn=lambda: 100.0)

    # CAREFUL 抵近模式应被 Astra 近场深度障碍 (< 0.50m) 拦截，防止撞上悬空桌沿
    blocked = claw.move_to(Pose2D(1.0, 0.0, 0.0), mode=NavigationMode.CAREFUL)
    assert blocked.reached is False
    assert "depth_obstacle_too_close" in blocked.error_message
    assert transport.nav_goals == []
    assert transport.cmd_vel_history[-1] == (0.0, 0.0)

    # 导航内部抛异常时也必须下发零速停障
    def exploding_nav(pose, timeout_s):
        raise RuntimeError("nav2 action dropped")

    transport.rgbd_frame = RgbdFrame(rgb=_sample_rgb(), depth=[[1.5, 1.6]], timestamp_s=100.0)
    transport.nav_handler = exploding_nav
    with pytest.raises(RuntimeError, match="nav2 action dropped"):
        claw.move_to(Pose2D(1.0, 0.0, 0.0), mode=NavigationMode.CAREFUL)
    assert transport.cmd_vel_history[-1] == (0.0, 0.0)


def test_observe_rejects_stale_camera_frame_without_faking_normal():
    stale_frame = RgbdFrame(rgb=_sample_rgb(), depth=[[1.5]], timestamp_s=90.0)
    transport = FakeRos2Transport(ready=True, rgbd_frame=stale_frame)
    vision = RknnVisionBackend(
        inference_fn=lambda rgb, depth, target: VisionOutput(
            detections=[DetectionItem("normal", 0.99, [0, 0, 1, 1])],
            scene_graph={"status": "normal"},
            occlusion=0.0,
            is_valid=True,
        )
    )
    claw = Ros2RobotClaw(
        transport=transport,
        vision_backend=vision,
        max_frame_age_s=1.5,
        sleep_fn=lambda _: None,
        clock_fn=lambda: 100.0,
    )
    obs = claw.observe("front_door")
    assert obs.is_valid is False
    assert obs.detections == []
    assert obs.error_message == "camera_frame_stale"


def test_evidence_agent_runs_unchanged_against_ros2_claw():
    now = 500.0
    frame = RgbdFrame(rgb=_sample_rgb(), depth=[[1.8, 1.8]], timestamp_s=now)
    transport = FakeRos2Transport(ready=True, rgbd_frame=frame)
    vision = RknnVisionBackend(
        inference_fn=lambda rgb, depth, target: VisionOutput(
            detections=[DetectionItem("door_closed", 0.96, [0.1, 0.1, 0.9, 0.9])],
            scene_graph={"door_state": "closed_and_locked", "status": "clear"},
            occlusion=0.02,
            is_valid=True,
        )
    )
    claw = Ros2RobotClaw(
        transport=transport,
        vision_backend=vision,
        sleep_fn=lambda _: None,
        clock_fn=lambda: now,
    )
    item = configure_scenario(FakeStub := __import__("src.robotclaw.mock_claw", fromlist=["MockRobotClaw"]).MockRobotClaw(), "l0")
    records = EvidenceAgent(claw, mock_algorithm_profile(item), [item]).run()
    assert len(records) == 1
    assert records[0].level == EvidenceLevel.L0_GLANCE


def test_decode_rgb_and_depth_messages_support_bgr8_step_and_16uc1_32fc1():
    # 4x4 bgr8 with 2 bytes row padding (step = 4 * 3 + 2 = 14)
    rows = []
    for r in range(4):
        row = bytearray()
        for c in range(4):
            val = 20 if (r + c) % 2 == 0 else 220
            # B, G, R -> expect R=val, G=10, B=5 after decoding
            row.extend([5, 10, val])
        row.extend([0, 0])
        rows.append(bytes(row))
    bgr_msg = SimpleNamespace(
        width=4, height=4, step=14, encoding="bgr8", data=b"".join(rows)
    )
    rgb = RclpyNav2Transport._decode_rgb_image(bgr_msg)
    assert rgb.shape == (4, 4, 3)
    assert int(rgb[0, 0, 0]) == 20 and int(rgb[0, 0, 1]) == 10 and int(rgb[0, 0, 2]) == 5
    roi = crop_normalized_roi(rgb, [0.0, 0.0, 1.0, 1.0])
    assert roi is not None and compute_laplacian_sharpness(roi) > 0.0

    # 2x2 16UC1 in millimetres -> float32 metres
    depth_16_msg = SimpleNamespace(
        width=2, height=2, step=4, encoding="16UC1",
        data=struct.pack("<4H", 1500, 1800, 2000, 2200),
    )
    depth_16 = RclpyNav2Transport._decode_depth_image(depth_16_msg)
    assert depth_16.shape == (2, 2)
    assert float(depth_16[0, 0]) == pytest.approx(1.5)

    # 2x2 32FC1 in metres
    depth_32_msg = SimpleNamespace(
        width=2, height=2, step=8, encoding="32FC1",
        data=struct.pack("<4f", 0.9, 1.1, 1.3, 1.7),
    )
    depth_32 = RclpyNav2Transport._decode_depth_image(depth_32_msg)
    assert depth_32.shape == (2, 2)
    assert float(depth_32[1, 1]) == pytest.approx(1.7)


def test_amcl_pose_preferred_and_speed_limit_enforced():
    transport = FakeRos2Transport(
        ready=True,
        initial_pose=Pose2D(0.0, 0.0, 0.0),
        amcl_pose=Pose2D(2.0, -1.0, 0.5),
        scan_sectors={"front_min_m": 2.0, "left_min_m": 2.0, "right_min_m": 2.0},
    )
    claw = Ros2RobotClaw(transport=transport, sleep_fn=lambda _: None, clock_fn=lambda: 100.0)
    assert claw.current_pose == Pose2D(2.0, -1.0, 0.5)

    claw.move_to(Pose2D(2.5, -1.0, 0.5), mode=NavigationMode.CAREFUL)
    claw.move_to(Pose2D(3.0, -1.0, 0.5), mode=NavigationMode.FAST)
    assert transport.speed_limits == [pytest.approx(0.25), pytest.approx(0.4)]

    claw._publish_safe_cmd_vel(2.0, 3.0)
    assert transport.cmd_vel_history[-1] == (pytest.approx(0.4), pytest.approx(1.0))
