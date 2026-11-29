"""Offline tests for edge-truncated target recentering via in-place differential yaw (FOV-based)."""

import math
from pathlib import Path

import pytest

from src.robotclaw.backends import RgbdFrame, VisionOutput
from src.robotclaw.edge_recenter import (
    EdgeRecenterConfig,
    bearing_from_center_u,
    load_edge_recenter_config,
    normalize_bbox,
    plan_edge_recenter,
    yaw_to_center,
)
from src.robotclaw.interface import DetectionItem, EvidenceLevel, EvidenceRecord, Pose2D
from src.robotclaw.profile_loader import load_capability_profile
from src.robotclaw.rknn_vision import RknnVisionBackend
from src.robotclaw.ros2_claw import Ros2RobotClaw
from src.robotclaw.ros2_transport import FakeRos2Transport


REPO_ROOT = Path(__file__).resolve().parents[1]
S100_PROFILE = REPO_ROOT / "profiles/wheeltec_s100_plus.yaml"
TAN_HALF_FOV = math.tan(math.radians(58.4) / 2.0)


# ---------------------------------------------------------------------------
# Pure geometry / planning
# ---------------------------------------------------------------------------


def test_pinhole_bearing_matches_horizontal_fov_58_4():
    assert math.degrees(bearing_from_center_u(1.0, 58.4)) == pytest.approx(29.2)
    assert math.degrees(bearing_from_center_u(0.0, 58.4)) == pytest.approx(-29.2)
    assert bearing_from_center_u(0.5, 58.4) == pytest.approx(0.0)
    # 画面右侧 → 需向右（顺时针，REP-103 负值）转
    yaw, bearing = yaw_to_center(0.9, 58.4)
    assert bearing > 0.0 and yaw == pytest.approx(-bearing)
    assert math.degrees(yaw) == pytest.approx(-math.degrees(math.atan(0.8 * TAN_HALF_FOV)))


def test_depth_compensates_forward_camera_mount_offset():
    depth = 1.0
    yaw_raw, bearing = yaw_to_center(0.17, 58.4)
    yaw_comp, _ = yaw_to_center(0.17, 58.4, depth_m=depth, camera_offset_xy_m=(0.0375, 0.0))
    x_cam = depth * math.tan(bearing)
    assert yaw_comp == pytest.approx(math.atan2(-x_cam, depth + 0.0375))
    # 相机在旋转中心之前：目标相对轮轴的方位角略小于相对相机的方位角
    assert 0.0 < yaw_comp < yaw_raw


def test_plan_selects_single_edge_truncated_box_and_signs_yaw():
    cfg = EdgeRecenterConfig()
    right = DetectionItem("fallen_cup", 0.46, [0.80, 0.55, 1.0, 0.70])
    plan, reason = plan_edge_recenter([right], cfg)
    assert reason == "edge_truncated"
    assert plan.edge == "right" and plan.yaw_rad < 0.0
    assert math.degrees(plan.yaw_rad) == pytest.approx(-math.degrees(math.atan(0.8 * TAN_HALF_FOV)))

    left = DetectionItem("floor_obstacle", 0.94, [0.0, 0.56, 0.34, 0.74])
    plan, _ = plan_edge_recenter([left, DetectionItem("floor_obstacle", 0.30, [0.0, 0.1, 0.1, 0.2])], cfg)
    assert plan.edge == "left" and plan.yaw_rad > 0.0
    assert plan.confidence == pytest.approx(0.94)  # 选最高置信度贴边框


@pytest.mark.parametrize(
    "detections, expected_reason",
    [
        ([], "no_detections"),
        ([DetectionItem("door_closed", 0.95, [0.2, 0.1, 0.8, 0.9])], "no_edge_truncated_target"),
        ([DetectionItem("floor_obstacles_clear", 0.88, [0.0, 0.0, 1.0, 1.0])], "target_spans_fov"),
        ([DetectionItem("door_closed", 0.95, [0.05, 0.1, 0.95, 0.9])], "target_spans_fov"),
        ([DetectionItem("floor_obstacle", 0.10, [0.85, 0.2, 1.0, 0.4])], "no_edge_truncated_target"),
        ([DetectionItem("floor_obstacle", 0.90, [0.2, 0.2, float("nan"), 0.4])], "no_edge_truncated_target"),
    ],
)
def test_plan_does_not_trigger_motion_for_non_truncated_or_unusable_boxes(detections, expected_reason):
    plan, reason = plan_edge_recenter(detections, EdgeRecenterConfig())
    assert plan is None
    assert reason == expected_reason


def test_plan_handles_pixel_boxes_deadband_and_clamp():
    cfg = EdgeRecenterConfig()
    plan, _ = plan_edge_recenter([DetectionItem("door_open", 0.8, [560, 100, 640, 300])], cfg, frame_width=640)
    assert plan.edge == "right"
    assert plan.center_u == pytest.approx(0.9375)
    # 像素框缺少帧宽时不臆测
    assert plan_edge_recenter([DetectionItem("door_open", 0.8, [560, 100, 640, 300])], cfg)[0] is None
    assert normalize_bbox([10, 0, 20, 5], frame_width=None) is None

    wide_margin = EdgeRecenterConfig(edge_margin_ratio=0.4)
    plan, reason = plan_edge_recenter([DetectionItem("door_open", 0.8, [0.45, 0.0, 0.62, 1.0])], wide_margin)
    assert plan is None and reason == "yaw_below_deadband"

    clamped_cfg = EdgeRecenterConfig(max_yaw_deg=20.0)
    plan, _ = plan_edge_recenter([DetectionItem("door_open", 0.8, [0.94, 0.0, 1.0, 1.0])], clamped_cfg)
    assert plan.clamped is True
    assert math.degrees(plan.yaw_rad) == pytest.approx(-20.0)


def test_s100_plus_profile_derives_fov_offset_and_rotation_clearance():
    profile = load_capability_profile(S100_PROFILE)
    cfg = load_edge_recenter_config(profile)
    assert cfg.enabled is True
    assert cfg.fov_h_deg == pytest.approx(58.4)
    assert cfg.max_yaw_deg == pytest.approx(29.2)
    assert cfg.max_attempts == 1
    assert cfg.camera_offset_xy_m == pytest.approx((0.0375, 0.0001))
    # footprint 最大回转半径 hypot(0.36, 0.18) + 雷达偏移 0.0255 + 0.02 冗余
    assert cfg.min_side_clearance_m == pytest.approx(round(math.hypot(0.36, 0.18) + 0.0255 + 0.02, 3))

    with_pan_tilt = {**profile, "pan_tilt": "2dof_servo"}
    assert load_edge_recenter_config(with_pan_tilt).enabled is False
    ackermann = {**profile, "mobility": "ackermann", "kinematics": {}}
    assert load_edge_recenter_config(ackermann).enabled is False
    with pytest.raises(ValueError):
        load_edge_recenter_config({**profile, "camera": {**profile["camera"], "fov_h_deg": 0.0}})


# ---------------------------------------------------------------------------
# Ros2RobotClaw integration (FakeRos2Transport, no ROS 2)
# ---------------------------------------------------------------------------


class _RotatingFakeTransport(FakeRos2Transport):
    """Integrates in-place yaw from published cmd_vel using the injected virtual clock."""

    def __init__(self, clock, **kwargs):
        super().__init__(**kwargs)
        self._clock = clock
        self._last_cmd = (0.0, 0.0, clock["t"])

    def publish_cmd_vel(self, linear_x: float, angular_z: float) -> None:
        _, prev_w, prev_t = self._last_cmd
        now = self._clock["t"]
        if prev_w != 0.0:
            p = self.current_pose
            self.current_pose = Pose2D(p.x, p.y, p.theta + prev_w * (now - prev_t))
        self._last_cmd = (float(linear_x), float(angular_z), now)
        super().publish_cmd_vel(linear_x, angular_z)


def _make_claw(tmp_path, *, pre, post, scan_sectors=None, scan_ts=True, edge_recenter=None):
    clock = {"t": 1000.0}
    frame = RgbdFrame(
        rgb=[[[120, 120, 120] for _ in range(8)] for _ in range(8)],
        depth=[[1.2 for _ in range(8)] for _ in range(8)],
        width=8,
        height=8,
        timestamp_s=clock["t"],
        frame_id="camera_color_optical_frame",
        depth_timestamp_s=clock["t"],
        depth_frame_id="camera_color_optical_frame",
    )
    sectors = {"front_min_m": 2.0, "left_min_m": 1.5, "right_min_m": 1.5} if scan_sectors is None else scan_sectors
    transport = _RotatingFakeTransport(
        clock,
        ready=True,
        initial_pose=Pose2D(0.0, 0.0, 0.0),
        scan_sectors=sectors if sectors != "missing" else None,
        scan_timestamp_s=clock["t"] if scan_ts else None,
        rgbd_frame=frame,
    )

    def _sleep(dt):
        clock["t"] += max(0.0, float(dt))
        frame.timestamp_s = clock["t"]
        frame.depth_timestamp_s = clock["t"]
        if scan_ts:
            transport.scan_timestamp_s = clock["t"]

    def _infer(rgb, depth, target):
        rotated = any(w != 0.0 for _, w in transport.cmd_vel_history)
        return post(target) if rotated else pre(target)

    claw = Ros2RobotClaw(
        profile=S100_PROFILE,
        transport=transport,
        vision_backend=RknnVisionBackend(inference_fn=_infer),
        capture_dir=tmp_path / "captures",
        clock_fn=lambda: clock["t"],
        sleep_fn=_sleep,
        edge_recenter=edge_recenter,
    )
    return claw, transport


def _out(label, conf, bbox, status="clear", depth=None):
    return lambda target: VisionOutput(
        detections=[DetectionItem(label, conf, list(bbox), depth=depth)],
        scene_graph={"target": target, "status": status},
        occlusion=0.05,
        is_valid=True,
    )


def test_observe_recenters_right_edge_target_by_in_place_yaw_and_reshoots(tmp_path):
    claw, transport = _make_claw(
        tmp_path,
        pre=_out("fallen_cup", 0.46, [0.80, 0.55, 1.0, 0.70], status="anomaly_detected"),
        post=_out("fallen_cup", 0.66, [0.40, 0.59, 0.60, 0.67], status="anomaly_detected"),
    )
    obs = claw.observe("fallen_cup", dwell_ms=0)

    assert obs.is_valid is True
    assert obs.detections[0].bbox == [0.40, 0.59, 0.60, 0.67]
    assert obs.detections[0].confidence == pytest.approx(0.66)
    # 差速原地转向：vx 恒为 0，向右转 omega < 0，结束必停稳；不发 Nav2 目标
    assert transport.nav_goals == []
    assert all(vx == 0.0 for vx, _ in transport.cmd_vel_history)
    assert any(w < 0.0 for _, w in transport.cmd_vel_history)
    assert transport.cmd_vel_history[-1] == (0.0, 0.0)

    meta = obs.scene_graph["edge_recenter"]
    expected_deg = -math.degrees(math.atan(0.8 * TAN_HALF_FOV))
    assert meta["outcome"] == "recentered"
    assert meta["fov_h_deg"] == pytest.approx(58.4)
    assert meta["pre_status"] == "anomaly_detected"
    assert meta["still_edge_truncated"] is False
    attempt = meta["attempts"][0]
    assert attempt["edge"] == "right"
    assert attempt["commanded_yaw_deg"] == pytest.approx(expected_deg, abs=0.01)
    assert attempt["achieved_yaw_deg"] == pytest.approx(expected_deg, abs=1.0)
    assert attempt["status"] == "recaptured"

    # 首拍 + 对中重拍两张现场图均进入本项证据链
    claw.emit_evidence(EvidenceRecord("T2", EvidenceLevel.L1_APPROACH, ["observe"], 0.66, 0.0, "ok"))
    captures = claw.emitted_evidences[-1].details["captures"]
    assert [c["reason"] for c in captures] == ["observe", "observe_edge_recenter"]
    assert all(Path(c["rgb_path"]).is_file() for c in captures)


def test_observe_turns_left_for_left_edge_target(tmp_path):
    claw, transport = _make_claw(
        tmp_path,
        pre=_out("floor_obstacle", 0.94, [0.0, 0.56, 0.34, 0.74], status="anomaly_detected", depth=1.0),
        post=_out("floor_obstacle", 0.92, [0.32, 0.57, 0.58, 0.74], status="anomaly_detected", depth=1.0),
    )
    obs = claw.observe("floor_obstacles", dwell_ms=0)
    assert obs.is_valid is True
    assert any(w > 0.0 for _, w in transport.cmd_vel_history)
    attempt = obs.scene_graph["edge_recenter"]["attempts"][0]
    assert attempt["edge"] == "left"
    assert 15.0 < attempt["commanded_yaw_deg"] < 29.2
    assert attempt["depth_used_m"] == pytest.approx(1.0)


@pytest.mark.parametrize(
    "scan_sectors, scan_ts, reason_prefix",
    [
        ({"front_min_m": 2.0, "left_min_m": 0.30, "right_min_m": 1.5}, True, "rotation_clearance_blocked:left_min"),
        ({"front_min_m": 2.0, "left_min_m": 1.5, "right_min_m": 0.40}, True, "rotation_clearance_blocked:right_min"),
        ({"front_min_m": 0.20, "left_min_m": 1.5, "right_min_m": 1.5}, True, "rotation_clearance_blocked:front_min"),
        ("missing", True, "lidar_scan_unavailable"),
    ],
)
def test_rotation_refused_when_clearance_unsafe_keeps_first_shot_without_motion(
    tmp_path, scan_sectors, scan_ts, reason_prefix
):
    claw, transport = _make_claw(
        tmp_path,
        pre=_out("door_closed", 0.9, [0.82, 0.1, 1.0, 0.9]),
        post=_out("door_closed", 0.9, [0.4, 0.1, 0.6, 0.9]),
        scan_sectors=scan_sectors,
        scan_ts=scan_ts,
    )
    obs = claw.observe("front_door", dwell_ms=0)
    assert obs.is_valid is True
    assert obs.detections[0].bbox == [0.82, 0.1, 1.0, 0.9]
    assert all(w == 0.0 for _, w in transport.cmd_vel_history)
    meta = obs.scene_graph["edge_recenter"]
    assert meta["outcome"].startswith("rotation_blocked:" + reason_prefix)
    assert meta["attempts"][0]["status"] == "blocked"


def test_recenter_contradicting_pre_anomaly_is_reported_invalid_not_safe(tmp_path):
    claw, _ = _make_claw(
        tmp_path,
        pre=_out("door_open", 0.85, [0.0, 0.1, 0.2, 0.9], status="anomaly_detected"),
        post=_out("door_closed", 0.95, [0.35, 0.1, 0.65, 0.9], status="clear"),
    )
    obs = claw.observe("front_door", dwell_ms=0)
    assert obs.is_valid is False
    assert obs.detections == []
    assert obs.error_message == "edge_recenter_view_inconsistent"
    assert obs.scene_graph["edge_recenter"]["outcome"] == "view_inconsistent_after_recenter"


def test_stop_during_recenter_rotation_returns_invalid_and_stops_base(tmp_path):
    claw, transport = _make_claw(
        tmp_path,
        pre=_out("door_closed", 0.9, [0.85, 0.1, 1.0, 0.9]),
        post=_out("door_closed", 0.9, [0.4, 0.1, 0.6, 0.9]),
    )
    original_sleep = claw._sleep_fn

    def stop_once_rotating(dt):
        original_sleep(dt)
        if any(w != 0.0 for _, w in transport.cmd_vel_history):
            claw.request_stop()

    claw._sleep_fn = stop_once_rotating
    obs = claw.observe("front_door", dwell_ms=0)
    assert obs.is_valid is False
    assert obs.error_message == "operator_stop_requested"
    assert transport.cmd_vel_history[-1] == (0.0, 0.0)


def test_centered_target_and_disabled_recenter_produce_no_motion(tmp_path):
    claw, transport = _make_claw(
        tmp_path,
        pre=_out("door_closed", 0.95, [0.2, 0.1, 0.8, 0.9]),
        post=_out("door_closed", 0.95, [0.2, 0.1, 0.8, 0.9]),
    )
    obs = claw.observe("front_door", dwell_ms=0)
    assert obs.is_valid is True and "edge_recenter" not in obs.scene_graph
    assert transport.cmd_vel_history == []

    claw2, transport2 = _make_claw(
        tmp_path,
        pre=_out("door_closed", 0.9, [0.85, 0.1, 1.0, 0.9]),
        post=_out("door_closed", 0.9, [0.4, 0.1, 0.6, 0.9]),
        edge_recenter=False,
    )
    obs2 = claw2.observe("front_door", dwell_ms=0)
    assert obs2.detections[0].bbox == [0.85, 0.1, 1.0, 0.9]
    assert "edge_recenter" not in obs2.scene_graph
    assert transport2.cmd_vel_history == []

    # fixed_glance 基线由任务层关闭；None 恢复构造时的默认值（此处为 False）
    claw2.set_edge_recenter_enabled(True)
    assert claw2.edge_recenter.enabled is True
    claw2.set_edge_recenter_enabled(None)
    assert claw2.edge_recenter.enabled is False
    claw.set_edge_recenter_enabled(False)
    assert claw.edge_recenter.enabled is False
    claw.set_edge_recenter_enabled(None)
    assert claw.edge_recenter.enabled is True
