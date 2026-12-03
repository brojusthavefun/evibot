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
    transport = FakeRos2Transport(
        ready=True,
        scan_sectors={"front_min_m": 2.0, "left_min_m": 2.0, "right_min_m": 2.0},
        scan_timestamp_s=now,
        rgbd_frame=frame,
    )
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
    frame = RgbdFrame(rgb=_sample_rgb(), depth=[[1.8, 1.8]], timestamp_s=100.0)
    transport = FakeRos2Transport(
        ready=True,
        initial_pose=Pose2D(0.0, 0.0, 0.0),
        amcl_pose=Pose2D(2.0, -1.0, 0.5),
        scan_sectors={"front_min_m": 2.0, "left_min_m": 2.0, "right_min_m": 2.0},
        rgbd_frame=frame,
    )
    claw = Ros2RobotClaw(transport=transport, sleep_fn=lambda _: None, clock_fn=lambda: 100.0)
    assert claw.current_pose == Pose2D(2.0, -1.0, 0.5)

    res_careful = claw.move_to(Pose2D(2.5, -1.0, 0.5), mode=NavigationMode.CAREFUL)
    res_fast = claw.move_to(Pose2D(3.0, -1.0, 0.5), mode=NavigationMode.FAST)
    assert res_careful.reached is True
    assert res_fast.reached is True
    assert transport.speed_limits == [pytest.approx(0.25), pytest.approx(0.4)]

    claw._publish_safe_cmd_vel(2.0, 3.0)
    assert transport.cmd_vel_history[-1] == (pytest.approx(0.4), pytest.approx(1.0))


def test_extract_scan_sectors_uses_angles_when_angle_increment_nonzero():
    # angle_min = -pi -> idx 180 is 0 rad (front), idx 270 is +pi/2 (left), idx 90 is -pi/2 (right)
    ranges = [5.0] * 360
    ranges[0] = 0.30    # rear (-pi), must be ignored
    ranges[180] = 0.90  # front (0 rad)
    ranges[270] = 0.55  # left (+pi/2)
    ranges[90] = 0.70   # right (-pi/2)
    sectors = extract_scan_sectors(
        ranges,
        range_max=10.0,
        self_filter_radius_m=0.24,
        angle_min=-math.pi,
        angle_increment=(2.0 * math.pi) / 360.0,
    )
    assert sectors["front_min_m"] == pytest.approx(0.90)
    assert sectors["left_min_m"] == pytest.approx(0.55)
    assert sectors["right_min_m"] == pytest.approx(0.70)


def test_rclpy_transport_rgbd_skew_and_timeout_cancel():
    transport = RclpyNav2Transport(max_rgbd_skew_s=0.5)
    rgb_msg = SimpleNamespace(
        width=2,
        height=2,
        step=6,
        encoding="rgb8",
        data=bytes([10] * 12),
        header=SimpleNamespace(stamp=SimpleNamespace(sec=100, nanosec=0), frame_id="cam"),
    )
    depth_stale_msg = SimpleNamespace(
        width=2,
        height=2,
        step=4,
        encoding="16UC1",
        data=struct.pack("<4H", 1500, 1500, 1500, 1500),
        header=SimpleNamespace(stamp=SimpleNamespace(sec=98, nanosec=0), frame_id="cam"),
    )
    transport._on_rgb(rgb_msg)
    transport._on_depth(depth_stale_msg)

    skewed = transport.get_latest_rgbd()
    assert skewed is not None
    assert skewed.depth is None
    assert skewed.depth_timestamp_s == pytest.approx(98.0)

    depth_sync_msg = SimpleNamespace(
        width=2,
        height=2,
        step=4,
        encoding="16UC1",
        data=struct.pack("<4H", 1500, 1600, 1700, 1800),
        header=SimpleNamespace(stamp=SimpleNamespace(sec=100, nanosec=200_000_000), frame_id="cam"),
    )
    transport._on_depth(depth_sync_msg)
    synced = transport.get_latest_rgbd()
    assert synced is not None
    assert synced.depth is not None
    assert synced.depth_timestamp_s == pytest.approx(100.2)

    # Verify navigate_to_pose timeout cancel calls _wait_future with timeout_s=2.0 (no TypeError)
    class _DoneFuture:
        def __init__(self, res=None, done=True):
            self._res = res
            self._done = done
        def done(self):
            return self._done
        def result(self):
            return self._res

    cancel_calls = []
    class _GoalHandle:
        accepted = True
        def get_result_async(self):
            return _DoneFuture(done=False)
        def cancel_goal_async(self):
            cancel_calls.append(True)
            return _DoneFuture(done=True)

    class _NavClient:
        def wait_for_server(self, timeout_sec=0.0):
            return True
        def send_goal_async(self, msg):
            return _DoneFuture(res=_GoalHandle(), done=True)

    class _FakePoseMsg:
        def __init__(self):
            self.header = SimpleNamespace(frame_id="", stamp=None)
            self.pose = SimpleNamespace(
                position=SimpleNamespace(x=0.0, y=0.0, z=0.0),
                orientation=SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0),
            )

    class _FakeGoal:
        def __init__(self):
            self.pose = _FakePoseMsg()

    transport._connected = True
    transport._rclpy = SimpleNamespace(ok=lambda: True)
    transport._node = SimpleNamespace(
        get_clock=lambda: SimpleNamespace(now=lambda: SimpleNamespace(to_msg=lambda: 0))
    )
    transport._NavigateToPose = SimpleNamespace(Goal=_FakeGoal)
    transport._nav_client = _NavClient()

    reached, err = transport.navigate_to_pose(Pose2D(1.0, 0.0, 0.0), timeout_s=0.01)
    assert reached is False
    assert err == "nav2_navigation_timeout"
    assert cancel_calls == [True]


@pytest.mark.parametrize("scan_sectors,rgbd_frame,expected_reason", [
    (None, RgbdFrame(rgb=_sample_rgb(), depth=[[1.5]], timestamp_s=100.0), "lidar_scan_unavailable"),
    ({"left_min_m": 2.0}, RgbdFrame(rgb=_sample_rgb(), depth=[[1.5]], timestamp_s=100.0), "lidar_front_sector_unavailable"),
    ({"front_min_m": 2.0}, None, "depth_frame_unavailable"),
    ({"front_min_m": 2.0}, RgbdFrame(rgb=_sample_rgb(), depth=None, timestamp_s=100.0), "depth_frame_unavailable"),
    ({"front_min_m": 2.0}, RgbdFrame(rgb=_sample_rgb(), depth=[], timestamp_s=100.0), "depth_unavailable"),
    ({"front_min_m": 2.0}, RgbdFrame(rgb=_sample_rgb(), depth=[[1.5]], timestamp_s=90.0), "depth_frame_stale"),
    ({"front_min_m": 2.0}, RgbdFrame(rgb=_sample_rgb(), depth=[[1.5]], timestamp_s=100.0, depth_timestamp_s=95.0), "depth_frame_stale"),
    ({"front_min_m": 2.0}, RgbdFrame(rgb=_sample_rgb(), depth=[[1.5]], timestamp_s=100.0, depth_timestamp_s=99.0), "rgbd_timestamp_skew"),
])
def test_careful_move_fails_closed_when_sensors_missing_stale_or_skewed(scan_sectors, rgbd_frame, expected_reason):
    transport = FakeRos2Transport(
        ready=True,
        scan_sectors=scan_sectors,
        rgbd_frame=rgbd_frame,
    )
    claw = Ros2RobotClaw(
        transport=transport,
        max_frame_age_s=1.5,
        max_rgbd_skew_s=0.5,
        sleep_fn=lambda _: None,
        clock_fn=lambda: 100.0,
    )
    res = claw.move_to(Pose2D(1.0, 0.0, 0.0), mode=NavigationMode.CAREFUL)
    assert res.reached is False
    assert res.error_message == expected_reason
    assert transport.nav_goals == []
    assert transport.cmd_vel_history[-1] == (0.0, 0.0)


def test_observe_rejects_rgbd_timestamp_skew():
    skewed = RgbdFrame(rgb=_sample_rgb(), depth=[[1.5]], timestamp_s=100.0, depth_timestamp_s=99.0)
    transport = FakeRos2Transport(ready=True, rgbd_frame=skewed)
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
        max_rgbd_skew_s=0.5,
        sleep_fn=lambda _: None,
        clock_fn=lambda: 100.0,
    )
    obs = claw.observe("front_door")
    assert obs.is_valid is False
    assert obs.error_message == "rgbd_timestamp_skew"


def test_fast_move_fails_closed_when_scan_missing_stale_or_critical():
    frame = RgbdFrame(rgb=_sample_rgb(), depth=[[1.8]], timestamp_s=100.0)
    for sectors, scan_ts, expected in [
        (None, 100.0, "lidar_scan_unavailable"),
        ({"front_min_m": 2.0}, 95.0, "lidar_scan_stale"),
        ({"front_min_m": 0.22}, 100.0, "lidar_front_blocked:0.22m"),
    ]:
        transport = FakeRos2Transport(
            ready=True, scan_sectors=sectors, scan_timestamp_s=scan_ts, rgbd_frame=frame
        )
        claw = Ros2RobotClaw(
            transport=transport, max_scan_age_s=1.5, sleep_fn=lambda _: None, clock_fn=lambda: 100.0
        )
        res = claw.move_to(Pose2D(1.0, 0.0, 0.0), mode=NavigationMode.FAST)
        assert res.reached is False
        assert res.error_message == expected
        assert transport.nav_goals == []
        assert transport.cmd_vel_history[-1] == (0.0, 0.0)


def test_mid_navigation_safety_abort_triggers_stop_and_returns_reason():
    frame = RgbdFrame(rgb=_sample_rgb(), depth=[[1.8]], timestamp_s=100.0)
    transport = FakeRos2Transport(
        ready=True,
        scan_sectors={"front_min_m": 2.0, "left_min_m": 2.0, "right_min_m": 2.0},
        scan_timestamp_s=100.0,
        rgbd_frame=frame,
    )

    def mid_nav_obstacle(pose, timeout_s):
        transport.scan_sectors = {"front_min_m": 0.25, "left_min_m": 2.0, "right_min_m": 2.0}
        return True, None

    transport.nav_handler = mid_nav_obstacle
    claw = Ros2RobotClaw(transport=transport, sleep_fn=lambda _: None, clock_fn=lambda: 100.0)
    res = claw.move_to(Pose2D(2.0, 0.0, 0.0), mode=NavigationMode.CAREFUL)
    assert res.reached is False
    assert res.error_message == "safety_aborted:lidar_front_blocked:0.25m"
    assert transport.cmd_vel_history[-1] == (0.0, 0.0)


def test_rclpy_transport_wait_result_with_safety_aborts_and_cancels():
    class _DoneFuture:
        def __init__(self, res=None, done=True):
            self._res = res
            self._done = done
        def done(self):
            return self._done
        def result(self):
            return self._res

    cancel_calls = []
    class _GoalHandle:
        accepted = True
        def get_result_async(self):
            return _DoneFuture(done=False)
        def cancel_goal_async(self):
            cancel_calls.append(True)
            return _DoneFuture(done=True)

    class _NavClient:
        def wait_for_server(self, timeout_sec=0.0):
            return True
        def send_goal_async(self, msg):
            return _DoneFuture(res=_GoalHandle(), done=True)

    class _FakePoseMsg:
        def __init__(self):
            self.header = SimpleNamespace(frame_id="", stamp=None)
            self.pose = SimpleNamespace(
                position=SimpleNamespace(x=0.0, y=0.0, z=0.0),
                orientation=SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0),
            )

    class _FakeGoal:
        def __init__(self):
            self.pose = _FakePoseMsg()

    transport = RclpyNav2Transport()
    transport._connected = True
    transport._rclpy = SimpleNamespace(ok=lambda: True)
    transport._node = SimpleNamespace(
        get_clock=lambda: SimpleNamespace(now=lambda: SimpleNamespace(to_msg=lambda: 0))
    )
    transport._Twist = lambda: SimpleNamespace(
        linear=SimpleNamespace(x=0.0, y=0.0), angular=SimpleNamespace(z=0.0)
    )
    published_vel = []
    transport._cmd_vel_pub = SimpleNamespace(publish=lambda msg: published_vel.append((msg.linear.x, msg.angular.z)))
    transport._NavigateToPose = SimpleNamespace(Goal=_FakeGoal)
    transport._nav_client = _NavClient()

    reached, err = transport.navigate_to_pose(
        Pose2D(1.0, 0.0, 0.0),
        timeout_s=1.0,
        safety_check=lambda: "lidar_scan_stale",
    )
    assert reached is False
    assert err == "safety_aborted:lidar_scan_stale"
    assert cancel_calls == [True]
    assert published_vel[-1] == (0.0, 0.0)


def test_battery_status_reports_raw_voltage_without_faking_soc():
    transport = FakeRos2Transport(
        ready=True,
        battery_voltage=23.15,
        scan_sectors={"front_min_m": 2.0},
        rgbd_frame=RgbdFrame(rgb=_sample_rgb(), depth=[[1.5]], timestamp_s=100.0),
    )
    claw = Ros2RobotClaw(transport=transport, sleep_fn=lambda _: None, clock_fn=lambda: 100.0)
    status = claw.get_battery_status()
    assert status["voltage_v"] == pytest.approx(23.15)
    assert status["low_voltage"] is None
    assert "soc" not in status


def test_rclpy_transport_defers_rgbd_decode_until_read_and_drains_spin_loop(monkeypatch):
    transport = RclpyNav2Transport(max_rgbd_skew_s=0.5)
    decode_calls = []

    monkeypatch.setattr(
        RclpyNav2Transport,
        "_decode_rgb_image",
        classmethod(lambda cls, msg: decode_calls.append(("rgb", msg.width)) or [[[1, 2, 3]]]),
    )
    monkeypatch.setattr(
        RclpyNav2Transport,
        "_decode_depth_image",
        classmethod(lambda cls, msg: decode_calls.append(("depth", msg.width)) or [[1.5]]),
    )

    rgb_msg = SimpleNamespace(
        width=2, height=1, encoding="rgb8",
        header=SimpleNamespace(stamp=SimpleNamespace(sec=100, nanosec=0), frame_id="cam"),
    )
    depth_skewed = SimpleNamespace(
        width=2, height=1, encoding="16UC1",
        header=SimpleNamespace(stamp=SimpleNamespace(sec=98, nanosec=0), frame_id="cam"),
    )
    transport._on_rgb(rgb_msg)
    transport._on_depth(depth_skewed)
    assert decode_calls == []

    frame = transport.get_latest_rgbd()
    assert frame is not None and frame.depth is None
    assert decode_calls == [("rgb", 2)]

    spin_timeouts = []

    class _Executor:
        def spin_once(self, timeout_sec=0.0):
            spin_timeouts.append(timeout_sec)
            if len(spin_timeouts) >= 17:
                transport._stop_event.set()

    transport._executor = _Executor()
    transport._rclpy = SimpleNamespace(ok=lambda: True)
    transport._stop_event.clear()
    transport._spin_loop()
    assert spin_timeouts[0] == pytest.approx(0.05)
    assert spin_timeouts[1:] == [0.0] * 16


def test_g1_observe_saves_capture_provenance_even_without_model(tmp_path):
    now = 2000.0
    frame = RgbdFrame(
        rgb=_sample_rgb(),
        depth=[[1.2, 1.3], [1.4, 1.5]],
        width=4,
        height=4,
        timestamp_s=now,
        frame_id="camera_color_optical_frame",
        depth_timestamp_s=now - 0.02,
        depth_frame_id="camera_color_optical_frame",
    )
    transport = FakeRos2Transport(ready=True, rgbd_frame=frame)
    capture_dir = tmp_path / "captures"
    log_path = tmp_path / "evidence.jsonl"
    claw = Ros2RobotClaw(
        transport=transport,
        vision_backend=RknnVisionBackend(model_path=None),
        evidence_log_path=log_path,
        capture_dir=capture_dir,
        provenance={"map_path": "maps/dorm_map.yaml"},
        sleep_fn=lambda _: None,
        clock_fn=lambda: now,
    )
    obs = claw.observe("fallen_cup", dwell_ms=0)
    assert obs.is_valid is False
    assert obs.error_message == "vision_backend_unavailable"
    assert "capture" in obs.scene_graph
    rgb_file = capture_dir / f"{obs.scene_graph['capture']['capture_id']}_rgb.png"
    assert rgb_file.is_file()
    assert rgb_file.read_bytes().startswith(b"\x89PNG\r\n\x1a\n")

    ok = claw.emit_evidence(
        EvidenceRecord("T2", EvidenceLevel.L3_UNCONFIRMED, ["observe"], 0.0, now, "vision_backend_unavailable")
    )
    assert ok is True
    logged = json.loads(log_path.read_text(encoding="utf-8").strip())
    assert logged["details"]["capture"]["capture_id"] == obs.scene_graph["capture"]["capture_id"]
    assert logged["details"]["capture"]["depth_aligned"] is True
    assert logged["details"]["provenance"]["map_path"] == "maps/dorm_map.yaml"


def test_g1_observe_rejects_misaligned_depth_and_stale_pre_move_frame():
    clock = [100.0]
    old_frame = RgbdFrame(
        rgb=_sample_rgb(),
        depth=[[1.4, 1.4]],
        timestamp_s=99.5,
        frame_id="camera_color_optical_frame",
        depth_timestamp_s=99.5,
        depth_frame_id="camera_color_optical_frame",
    )
    transport = FakeRos2Transport(
        ready=True,
        scan_sectors={"front_min_m": 2.0, "left_min_m": 2.0, "right_min_m": 2.0},
        scan_timestamp_s=100.0,
        rgbd_frame=old_frame,
    )
    claw = Ros2RobotClaw(transport=transport, sleep_fn=lambda _: None, clock_fn=lambda: clock[0])
    clock[0] = 100.2
    move_res = claw.move_to(Pose2D(0.5, 0.0, 0.0), mode=NavigationMode.FAST)
    assert move_res.reached is True

    # Frame captured before move_to finished (99.5 < 100.2) must be rejected as not fresh
    obs_old = claw.observe("floor_obstacles", dwell_ms=0)
    assert obs_old.is_valid is False
    assert obs_old.error_message == "camera_frame_not_fresh"

    # Fresh frame with mismatched depth frame_id must be rejected when depth_align_required=True
    clock[0] = 101.0
    transport.rgbd_frame = RgbdFrame(
        rgb=_sample_rgb(),
        depth=[[1.4, 1.4]],
        timestamp_s=100.9,
        frame_id="camera_color_optical_frame",
        depth_timestamp_s=100.9,
        depth_frame_id="camera_depth_optical_frame",
    )
    claw.profile = {**claw.profile, "camera": {**(claw.profile.get("camera") or {}), "depth_align_required": True}}
    obs_misaligned = claw.observe("floor_obstacles", dwell_ms=0)
    assert obs_misaligned.is_valid is False
    assert obs_misaligned.error_message == "rgbd_frame_misaligned"


def test_save_grouped_rgbd_sample_writes_png_depth_and_manifest(tmp_path):
    from scripts.capture_rgbd import save_grouped_rgbd_sample
    from src.robotclaw.backends import DepthSafetyEstimator

    now = 3000.0
    frame = RgbdFrame(
        rgb=np.zeros((8, 8, 3), dtype=np.uint8),
        depth=np.full((8, 8), 1.25, dtype=np.float32),
        width=8,
        height=8,
        timestamp_s=now,
        frame_id="camera_color_optical_frame",
        depth_timestamp_s=now - 0.015,
        depth_frame_id="camera_color_optical_frame",
    )
    rec = save_grouped_rgbd_sample(
        tmp_path,
        frame,
        scene="dorm_floor",
        target="fallen_cup",
        condition="abnormal",
        group="g01",
        seq=1,
        depth_estimator=DepthSafetyEstimator(0.4, 2.0),
        pose=Pose2D(1.0, 0.2, 0.0),
        scan_sectors={"front_min_m": 1.3},
    )
    assert rec["depth_aligned"] is True
    assert rec["depth_min_m"] == pytest.approx(1.25, abs=1e-3)
    assert (tmp_path / "manifest.jsonl").is_file()
    assert rec["rgb_path"] and len(open(rec["rgb_path"], "rb").read()) > 20
    assert rec["depth_path"] and len(open(rec["depth_path"], "rb").read()) > 20


def test_fast_move_recovers_from_front_block_and_retries_nav2():
    frame = RgbdFrame(rgb=_sample_rgb(), depth=[[1.8]], timestamp_s=100.0)
    transport = FakeRos2Transport(
        ready=True,
        scan_sectors={"front_min_m": 0.24, "left_min_m": 1.2, "right_min_m": 0.8},
        scan_timestamp_s=100.0,
        rgbd_frame=frame,
    )

    orig_publish = transport.publish_cmd_vel

    def tracking_publish(vx, wz):
        orig_publish(vx, wz)
        if vx < 0:
            transport.scan_sectors = {"front_min_m": 0.65, "left_min_m": 1.2, "right_min_m": 0.8}

    transport.publish_cmd_vel = tracking_publish
    claw = Ros2RobotClaw(transport=transport, sleep_fn=lambda _: None, clock_fn=lambda: 100.0)
    res = claw.move_to(Pose2D(1.0, 0.0, 0.0), mode=NavigationMode.FAST)
    assert res.reached is True
    assert len(transport.nav_goals) == 1
    assert any(vx < 0 for vx, _ in transport.cmd_vel_history)
    assert transport.cmd_vel_history[-1] == (0.0, 0.0)

    # Mid-navigation front block triggers bounded escape and 1 Nav2 retry
    attempts = {"n": 0}

    def retry_nav(pose, timeout_s):
        attempts["n"] += 1
        if attempts["n"] == 1:
            transport.scan_sectors = {"front_min_m": 0.23, "left_min_m": 1.2, "right_min_m": 0.8}
            return True, None
        return True, None

    transport.nav_handler = retry_nav
    res2 = claw.move_to(Pose2D(2.0, 0.0, 0.0), mode=NavigationMode.FAST)
    assert res2.reached is True
    assert attempts["n"] == 2
    assert transport.cmd_vel_history[-1] == (0.0, 0.0)


def test_transport_pose_source_tracks_amcl_vs_odom_and_runtime_voice_binding(tmp_path):
    transport = RclpyNav2Transport()
    assert transport.get_pose_source()["source"] is None
    assert transport.get_pose_source()["ready"] is False

    pose_msg = lambda x, y: SimpleNamespace(
        pose=SimpleNamespace(
            pose=SimpleNamespace(
                position=SimpleNamespace(x=x, y=y),
                orientation=SimpleNamespace(x=0.0, y=0.0, z=0.0, w=1.0),
            )
        )
    )
    transport._on_odom(pose_msg(1.0, 2.0))
    odom_src = transport.get_pose_source()
    assert odom_src["source"] == "odom" and odom_src["ready"] is False

    transport._on_amcl_pose(pose_msg(3.0, 4.0))
    amcl_src = transport.get_pose_source()
    assert amcl_src["source"] == "amcl" and amcl_src["ready"] is True

    # Runtime-installed VoiceInquiryAudioBackend still receives item/scene providers in ask_human
    from src.robotclaw.ros2_claw import CACHED_INQUIRY_QUESTION, VoiceInquiryAudioBackend
    from src.robotclaw.voice_inquiry import InspectionVoiceResult

    class _FakePort:
        def inquire(self, req):
            self.last_req = req
            return InspectionVoiceResult(
                request_id=req.request_id,
                item_id=req.item_id,
                status="answered",
                human_transcript="不需要，谢谢。",
                help_state="declined_help",
                transcript_confidence=0.92,
            )

        def cancel(self, request_id):
            return False

    fake_port = _FakePort()
    fake_transport = FakeRos2Transport(ready=True)
    claw = Ros2RobotClaw(transport=fake_transport, sleep_fn=lambda _: None, clock_fn=lambda: 10.0)
    claw.set_active_item("T4")
    claw.audio_backend = VoiceInquiryAudioBackend(fake_port)
    res = claw.ask_human("请问需要帮助吗？", timeout_s=5.0)
    assert res.error_message is None
    assert fake_port.last_req.item_id == "T4"
    assert fake_port.last_req.question == CACHED_INQUIRY_QUESTION
