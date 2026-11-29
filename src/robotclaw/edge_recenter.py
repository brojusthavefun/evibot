"""
检测目标贴近图像左右边缘时的“差速原地转向对中重拍”几何规划（纯 Python，无 ROS 依赖）。

适用前提（对齐 AGENTS.md 真机约束）：
- `pan_tilt: none`：相机固定安装，水平视角调整只能靠差速底盘原地自转（vx=0, vy=0）；
- 依据 Capability Profile `camera.fov_h_deg`（S100 Plus Astra S 标称 58.4°）用针孔模型把
  检测框水平中心换算为相对相机光轴的方位角，再结合相机相对驱动轮轴的安装偏移与检测框深度
  换算为底盘需要原地转过的偏航角 Δyaw（ROS REP-103：逆时针/向左为正）。

本模块只做“该不该转、转多少”的纯几何规划；运动安全闭锁、重拍与结果裁决由
`Ros2RobotClaw.observe` 负责。
"""

from dataclasses import dataclass, replace
import math
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .interface import DetectionItem


DEFAULT_FOV_H_DEG = 58.4


@dataclass(frozen=True)
class EdgeRecenterConfig:
    """贴边对中重拍策略参数（均可在 Capability Profile `camera.edge_recenter` 中覆盖）。"""

    enabled: bool = True
    fov_h_deg: float = DEFAULT_FOV_H_DEG
    # 检测框左/右边界距画面边缘不超过该比例即视为“贴边/被截断”
    edge_margin_ratio: float = 0.06
    # 检测框宽度超过该比例视为“目标横跨视场”，原地转向无法对中（需后退而非转向）
    max_bbox_width_ratio: float = 0.85
    # 低于该置信度的贴边框不触发运动（避免为噪声框原地打转）
    min_trigger_confidence: float = 0.25
    # 计算出的转角小于死区则不转（Astra 标称 FOV 与 EKF 航向误差量级）
    min_yaw_deg: float = 3.0
    # 单次原地转向上限（默认 = 半个水平 FOV）
    max_yaw_deg: float = DEFAULT_FOV_H_DEG / 2.0
    # 有界重试：单次 observe 内最多对中重拍次数
    max_attempts: int = 1
    # 单次 observe 累计转角上限（默认 = 一个水平 FOV）
    max_total_yaw_deg: float = DEFAULT_FOV_H_DEG
    # 停稳后重拍前的驻留时间
    settle_ms: int = 300
    # 原地转向前要求左右扇区的最小净空（默认按 footprint 最大回转半径 + 雷达安装偏移 + 冗余推算）
    min_side_clearance_m: float = 0.45
    # 相机相对驱动轮轴中心（旋转中心）的安装偏移 [x前, y左] (m)
    camera_offset_xy_m: Tuple[float, float] = (0.0, 0.0)

    def with_enabled(self, enabled: bool) -> "EdgeRecenterConfig":
        return replace(self, enabled=bool(enabled))


@dataclass(frozen=True)
class EdgeRecenterPlan:
    """一次贴边对中转向的规划结果。"""

    edge: str                     # "left" | "right"
    label: str
    confidence: float
    bbox_norm: Tuple[float, float, float, float]
    center_u: float               # 检测框水平中心（归一化 0~1，0=画面最左）
    bearing_cam_deg: float        # 相对相机光轴方位角（正 = 画面右侧）
    yaw_rad: float                # 底盘需原地转过的偏航角（REP-103，正 = 向左/逆时针）
    depth_used_m: Optional[float]
    clamped: bool

    def to_dict(self) -> Dict[str, Any]:
        return {
            "edge": self.edge,
            "label": self.label,
            "confidence": round(float(self.confidence), 4),
            "bbox_norm": [round(float(v), 4) for v in self.bbox_norm],
            "center_u": round(float(self.center_u), 4),
            "bearing_cam_deg": round(float(self.bearing_cam_deg), 2),
            "commanded_yaw_deg": round(math.degrees(self.yaw_rad), 2),
            "depth_used_m": round(float(self.depth_used_m), 3) if self.depth_used_m is not None else None,
            "clamped": bool(self.clamped),
        }


def _finite(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _as_float(value: Any, default: float) -> float:
    return float(value) if _finite(value) else float(default)


def _footprint_swing_radius_m(profile: Dict[str, Any]) -> Optional[float]:
    kinematics = profile.get("kinematics") or {}
    footprint = kinematics.get("footprint")
    radii: List[float] = []
    if isinstance(footprint, (list, tuple)):
        for corner in footprint:
            if isinstance(corner, (list, tuple)) and len(corner) >= 2 and _finite(corner[0]) and _finite(corner[1]):
                radii.append(math.hypot(float(corner[0]), float(corner[1])))
    if radii:
        return max(radii)
    body = profile.get("body") or {}
    length = body.get("length_m")
    width = body.get("width_m")
    if _finite(length) and _finite(width):
        # 无 footprint 时退化为“旋转中心位于车体几何中心”的半对角线估计
        return 0.5 * math.hypot(float(length), float(width))
    return None


def load_edge_recenter_config(
    profile: Optional[Dict[str, Any]],
    overrides: Optional[Dict[str, Any]] = None,
) -> EdgeRecenterConfig:
    """
    从 Capability Profile 推导贴边对中参数：
    - `camera.fov_h_deg` → 针孔模型水平 FOV；
    - `camera.mount_offset_xy_m` → 相机相对旋转中心偏移；
    - `kinematics.footprint` + `lidar.mount_offset_xy_m` → 原地回转所需侧向净空；
    - `camera.edge_recenter.*` → 显式覆盖。
    带云台机型（应改用云台）或不能原地转向的阿克曼底盘默认关闭。
    """
    profile = profile or {}
    camera = profile.get("camera") or {}
    lidar = profile.get("lidar") or {}
    section = dict(camera.get("edge_recenter") or {})
    if overrides:
        section.update(overrides)

    fov_h = _as_float(section.get("fov_h_deg", camera.get("fov_h_deg")), DEFAULT_FOV_H_DEG)
    if not (10.0 <= fov_h < 180.0):
        raise ValueError(f"Invalid camera fov_h_deg for edge recenter: {fov_h}")

    pan_tilt = profile.get("pan_tilt", "none")
    has_pan_tilt = pan_tilt not in (None, "none", False)
    can_rotate_in_place = profile.get("mobility", "differential") in ("differential", "omnidirectional")
    default_enabled = (not has_pan_tilt) and can_rotate_in_place

    offset_raw = camera.get("mount_offset_xy_m") or [0.0, 0.0]
    if isinstance(offset_raw, (list, tuple)) and len(offset_raw) >= 2 and _finite(offset_raw[0]) and _finite(offset_raw[1]):
        camera_offset = (float(offset_raw[0]), float(offset_raw[1]))
    else:
        camera_offset = (0.0, 0.0)

    swing = _footprint_swing_radius_m(profile)
    lidar_offset_raw = lidar.get("mount_offset_xy_m") or [0.0, 0.0]
    lidar_offset = (
        math.hypot(float(lidar_offset_raw[0]), float(lidar_offset_raw[1]))
        if isinstance(lidar_offset_raw, (list, tuple)) and len(lidar_offset_raw) >= 2
        and _finite(lidar_offset_raw[0]) and _finite(lidar_offset_raw[1])
        else 0.0
    )
    default_clearance = (
        round(swing + lidar_offset + 0.02, 3) if swing is not None else EdgeRecenterConfig.min_side_clearance_m
    )

    max_yaw_default = fov_h / 2.0
    cfg = EdgeRecenterConfig(
        enabled=bool(section.get("enabled", default_enabled)) and can_rotate_in_place and not has_pan_tilt,
        fov_h_deg=fov_h,
        edge_margin_ratio=_as_float(section.get("edge_margin_ratio"), EdgeRecenterConfig.edge_margin_ratio),
        max_bbox_width_ratio=_as_float(section.get("max_bbox_width_ratio"), EdgeRecenterConfig.max_bbox_width_ratio),
        min_trigger_confidence=_as_float(
            section.get("min_trigger_confidence"), EdgeRecenterConfig.min_trigger_confidence
        ),
        min_yaw_deg=_as_float(section.get("min_yaw_deg"), EdgeRecenterConfig.min_yaw_deg),
        max_yaw_deg=min(_as_float(section.get("max_yaw_deg"), max_yaw_default), max_yaw_default),
        max_attempts=max(0, int(section.get("max_attempts", EdgeRecenterConfig.max_attempts))),
        max_total_yaw_deg=_as_float(section.get("max_total_yaw_deg"), fov_h),
        settle_ms=max(0, int(section.get("settle_ms", EdgeRecenterConfig.settle_ms))),
        min_side_clearance_m=_as_float(section.get("min_side_clearance_m"), default_clearance),
        camera_offset_xy_m=camera_offset,
    )
    if not (0.0 < cfg.edge_margin_ratio < 0.5):
        raise ValueError(f"edge_margin_ratio must be in (0, 0.5): {cfg.edge_margin_ratio}")
    if not (0.0 < cfg.max_bbox_width_ratio <= 1.0):
        raise ValueError(f"max_bbox_width_ratio must be in (0, 1]: {cfg.max_bbox_width_ratio}")
    if cfg.min_yaw_deg < 0.0 or cfg.min_yaw_deg >= cfg.max_yaw_deg:
        raise ValueError("min_yaw_deg must be in [0, max_yaw_deg)")
    return cfg


def normalize_bbox(bbox: Sequence[Any], frame_width: Optional[int] = None) -> Optional[Tuple[float, float, float, float]]:
    """把检测框统一为水平归一化坐标；像素坐标需提供帧宽，非法框返回 None。"""
    if not isinstance(bbox, (list, tuple)) or len(bbox) != 4 or not all(_finite(v) for v in bbox):
        return None
    x1, y1, x2, y2 = (float(v) for v in bbox)
    if max(x1, x2) > 1.0 + 1e-6:
        if not frame_width or frame_width <= 0:
            return None
        x1, x2 = x1 / float(frame_width), x2 / float(frame_width)
        # 纵向坐标不参与水平对中，仅保留原值供审计
    x1 = max(0.0, min(1.0, x1))
    x2 = max(0.0, min(1.0, x2))
    if not x1 < x2:
        return None
    return (x1, y1, x2, y2)


def bearing_from_center_u(center_u: float, fov_h_deg: float) -> float:
    """针孔模型：归一化水平坐标 → 相对光轴方位角 (rad)，正值表示目标位于画面右侧。"""
    half = math.radians(fov_h_deg) / 2.0
    return math.atan((2.0 * float(center_u) - 1.0) * math.tan(half))


def yaw_to_center(
    center_u: float,
    fov_h_deg: float,
    depth_m: Optional[float] = None,
    camera_offset_xy_m: Tuple[float, float] = (0.0, 0.0),
) -> Tuple[float, float]:
    """
    计算让底盘（绕驱动轮轴中心原地旋转）正对目标所需偏航角。

    返回 (yaw_rad, bearing_cam_rad)。相机光学坐标系 x 向右、z 向前；底盘坐标系 x 向前、y 向左。
    有有效深度时补偿相机前置安装偏移（目标点在底盘系下的方位角），否则直接取 -bearing。
    """
    bearing = bearing_from_center_u(center_u, fov_h_deg)
    if depth_m is not None and _finite(depth_m) and depth_m > 0.0:
        z = float(depth_m)
        x_cam = z * math.tan(bearing)
        forward = z + float(camera_offset_xy_m[0])
        left = -x_cam + float(camera_offset_xy_m[1])
        if forward > 1e-6:
            return math.atan2(left, forward), bearing
    return -bearing, bearing


def plan_edge_recenter(
    detections: Sequence[DetectionItem],
    config: EdgeRecenterConfig,
    frame_width: Optional[int] = None,
) -> Tuple[Optional[EdgeRecenterPlan], str]:
    """
    选择“恰好贴住左/右单侧边缘”的最高置信度检测框，计算对中转角。
    返回 (plan, reason)；plan 为 None 时 reason 说明不触发原因。
    """
    if not detections:
        return None, "no_detections"

    candidates: List[Tuple[DetectionItem, Tuple[float, float, float, float], str]] = []
    spans_fov = False
    for det in detections:
        if not isinstance(det, DetectionItem) or not _finite(det.confidence):
            continue
        norm = normalize_bbox(det.bbox, frame_width)
        if norm is None:
            continue
        x1, _, x2, _ = norm
        touches_left = x1 <= config.edge_margin_ratio
        touches_right = x2 >= 1.0 - config.edge_margin_ratio
        if not (touches_left or touches_right):
            continue
        if (touches_left and touches_right) or (x2 - x1) >= config.max_bbox_width_ratio:
            spans_fov = True
            continue
        if float(det.confidence) < config.min_trigger_confidence:
            continue
        candidates.append((det, norm, "left" if touches_left else "right"))

    if not candidates:
        return None, ("target_spans_fov" if spans_fov else "no_edge_truncated_target")

    det, norm, edge = max(candidates, key=lambda c: float(c[0].confidence))
    center_u = 0.5 * (norm[0] + norm[2])
    depth = float(det.depth) if _finite(det.depth) and float(det.depth) > 0.0 else None
    yaw, bearing = yaw_to_center(center_u, config.fov_h_deg, depth, config.camera_offset_xy_m)

    limit = math.radians(config.max_yaw_deg)
    clamped = abs(yaw) > limit
    if clamped:
        yaw = math.copysign(limit, yaw)
    if abs(yaw) < math.radians(config.min_yaw_deg):
        return None, "yaw_below_deadband"

    return (
        EdgeRecenterPlan(
            edge=edge,
            label=str(det.label),
            confidence=float(det.confidence),
            bbox_norm=norm,
            center_u=center_u,
            bearing_cam_deg=math.degrees(bearing),
            yaw_rad=yaw,
            depth_used_m=depth,
            clamped=clamped,
        ),
        "edge_truncated",
    )
