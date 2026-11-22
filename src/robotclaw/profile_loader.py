"""
Capability Profile 加载与硬件物理约束校验模块（纯 Python，无 ROS 依赖）。

负责加载 profiles/*.yaml 并将底盘限速、传感器盲区、无云台/差速运动学与
ROS 2 话题配置解析为强类型约束，供 Ros2RobotClaw 等适配器安全消费。
"""

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Union

import yaml


DEFAULT_PROFILES_DIR = Path(__file__).resolve().parents[2] / "profiles"
DEFAULT_S100_PLUS_PROFILE = DEFAULT_PROFILES_DIR / "wheeltec_s100_plus.yaml"
DEFAULT_PATROL_SPEED_LIMIT_MPS = 0.4


@dataclass(frozen=True)
class RobotSafetyLimits:
    """从 Capability Profile 派生的硬件安全与运动学边界。"""

    robot_id: str
    mobility: str
    allow_strafe: bool
    has_pan_tilt: bool
    patrol_speed_limit_mps: float
    careful_speed_limit_mps: float
    max_angular_speed_radps: float
    body_length_m: float
    body_width_m: float
    camera_min_range_m: float
    camera_max_range_m: float
    camera_fov_h_deg: float
    lidar_self_filter_radius_m: float
    lidar_can_detect_3d: bool
    auto_charge: bool
    calibration_status: str
    ros2_topics: Dict[str, str] = field(default_factory=dict)
    low_voltage_warn_v: Optional[float] = None


def validate_capability_profile(profile: Dict[str, Any]) -> Dict[str, Any]:
    """校验 Capability Profile 关键字段与硬件红线。"""
    if not isinstance(profile, dict):
        raise ValueError("Capability profile must be a mapping")

    robot_id = profile.get("robot_id")
    if not isinstance(robot_id, str) or not robot_id.strip():
        raise ValueError("Capability profile requires a non-empty 'robot_id'")

    mobility = profile.get("mobility")
    if mobility not in ("differential", "omnidirectional", "ackermann"):
        raise ValueError(f"Unsupported mobility type: {mobility!r}")

    kinematics = profile.get("kinematics") or {}
    if mobility == "differential" and kinematics.get("allow_strafe") is True:
        raise ValueError("Differential drive platform cannot enable allow_strafe=True")

    patrol_limit = float(profile.get("patrol_speed_limit_mps", DEFAULT_PATROL_SPEED_LIMIT_MPS))
    max_speed = float(profile.get("max_speed_mps", patrol_limit))
    if patrol_limit <= 0 or patrol_limit > max_speed:
        raise ValueError(
            f"Invalid patrol_speed_limit_mps={patrol_limit} (must be in (0, {max_speed}])"
        )
    if robot_id.startswith("wheeltec-s100") and patrol_limit > DEFAULT_PATROL_SPEED_LIMIT_MPS:
        raise ValueError(
            f"Wheeltec S100 patrol speed limit ({patrol_limit} m/s) exceeds indoor safety cap "
            f"({DEFAULT_PATROL_SPEED_LIMIT_MPS} m/s)"
        )

    camera = profile.get("camera") or {}
    min_range = float(camera.get("min_range_m", 0.60))
    max_range = float(camera.get("max_range_m", 4.00))
    if min_range <= 0 or max_range <= min_range:
        raise ValueError(f"Invalid camera depth range: [{min_range}, {max_range}]")

    return profile


def extract_safety_limits(profile: Dict[str, Any]) -> RobotSafetyLimits:
    """将校验后的 Capability Profile 转换为不可变安全边界对象。"""
    validated = validate_capability_profile(profile)
    body = validated.get("body") or {}
    camera = validated.get("camera") or {}
    lidar = validated.get("lidar") or {}
    power = validated.get("power") or {}
    kinematics = validated.get("kinematics") or {}

    patrol_limit = float(
        validated.get("patrol_speed_limit_mps", DEFAULT_PATROL_SPEED_LIMIT_MPS)
    )
    careful_limit = min(patrol_limit, 0.25)
    mobility = validated["mobility"]
    allow_strafe = bool(kinematics.get("allow_strafe", mobility == "omnidirectional"))
    pan_tilt = validated.get("pan_tilt", "none")

    default_topics = {
        "scan": "/scan",
        "odom": "/odom",
        "amcl_pose": "/amcl_pose",
        "cmd_vel": "/cmd_vel",
        "speed_limit": "/speed_limit",
        "rgb_image": "/camera/color/image_raw",
        "depth_image": "/camera/depth/image_raw",
        "nav2_action": "/navigate_to_pose",
        "battery_voltage": "/PowerVoltage",
    }
    topics = {**default_topics, **(validated.get("ros2_topics") or {})}
    raw_low_v = power.get("low_voltage_warn_v")
    low_voltage_warn_v = float(raw_low_v) if raw_low_v is not None else None

    return RobotSafetyLimits(
        robot_id=validated["robot_id"],
        mobility=mobility,
        allow_strafe=allow_strafe,
        has_pan_tilt=(pan_tilt not in (None, "none", False)),
        patrol_speed_limit_mps=patrol_limit,
        careful_speed_limit_mps=careful_limit,
        max_angular_speed_radps=float(validated.get("max_angular_speed_radps", 1.0)),
        body_length_m=float(body.get("length_m", 0.437)),
        body_width_m=float(body.get("width_m", 0.347)),
        camera_min_range_m=float(camera.get("min_range_m", 0.60)),
        camera_max_range_m=float(camera.get("max_range_m", 4.00)),
        camera_fov_h_deg=float(camera.get("fov_h_deg", 58.4)),
        lidar_self_filter_radius_m=float(lidar.get("self_filter_radius_m", 0.24)),
        lidar_can_detect_3d=bool(lidar.get("can_detect_3d_obstacles", False)),
        auto_charge=bool(power.get("auto_charge", False)),
        calibration_status=str(validated.get("calibration_status", "unknown")),
        ros2_topics=topics,
        low_voltage_warn_v=low_voltage_warn_v,
    )


def load_capability_profile(
    path: Optional[Union[str, Path]] = None,
) -> Dict[str, Any]:
    """从 YAML 文件加载并校验硬件能力档案，默认加载 S100 Plus 档案。"""
    target = Path(path) if path is not None else DEFAULT_S100_PLUS_PROFILE
    if not target.is_file():
        raise FileNotFoundError(f"Capability profile not found: {target}")
    data = yaml.safe_load(target.read_text(encoding="utf-8"))
    return validate_capability_profile(data)
