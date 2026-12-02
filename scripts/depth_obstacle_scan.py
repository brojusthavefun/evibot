#!/usr/bin/env python3
"""
EviBot 通用 3D 深度避障投影节点（S100 Plus / Orbbec Astra S -> Nav2 LaserScan）。

问题背景：
  S100 Plus 标配的 M10P/N10P 为 2D 单线激光雷达（安装高度 0.1461 m），对低于扫描面的
  水杯、拖鞋、插排、小盒或高于扫描面的悬空桌角/椅背存在几何盲区；此前深度相机仅做
  0.36 m 前向紧急刹停（`safety_aborted`），无法把矮/悬空障碍提前写入 Nav2 代价地图绕行。

原理（纯 3D 几何高度过滤，不依赖任何目标检测类别）：
  1. 订阅 D2C 对齐深度图 `/camera/depth/image_raw` 与 `/camera/depth/camera_info`；
  2. 以 `stride` 步长向量化采样，结合相机在 `base_footprint` 下的外参（前偏 `0.0375 m`、
     高度 `0.2144 m`）反投影至底盘坐标系 `(x_base, y_base, z_base)`；
  3. 仅保留离地高度处于 `[max(0.035, base_min_z + slope * r), max_z_m]` 且水平距离处于
     `[min_range_m, max_range_m]` 内的任意障碍点，按角度分箱（至少 `min_points_per_bin` 个点
     才标障，抑制单像素飞点）生成 `sensor_msgs/LaserScan` 发布到 `/depth_scan`（`~8 Hz`）；
  4. 远距背景/地面有效净空返回 `+inf` 配合 Nav2 `inf_is_valid: true` 清理历史残影，盲区全零
     返回 `NaN`（既不误标也不擦除近距已见障碍）。
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass
from typing import Optional

import numpy as np


@dataclass(frozen=True)
class DepthObstacleConfig:
    camera_x_m: float = 0.0375
    camera_y_m: float = 0.0001
    camera_z_m: float = 0.2144
    stride: int = 4
    min_range_m: float = 0.42
    max_range_m: float = 1.85
    raytrace_range_m: float = 2.05
    base_min_z_m: float = 0.025
    min_z_floor_m: float = 0.035
    z_slope_per_m: float = 0.015
    max_z_m: float = 0.70
    angle_min_rad: float = -0.50
    angle_max_rad: float = 0.50
    num_bins: int = 59
    min_points_per_bin: int = 3
    min_clear_points_per_bin: int = 4
    max_rate_hz: float = 8.0


def _decode_depth_meters(arr: np.ndarray) -> np.ndarray:
    if arr.dtype == np.uint16 or np.issubdtype(arr.dtype, np.integer):
        return arr.astype(np.float32) * 0.001
    return arr.astype(np.float32)


def compute_depth_obstacle_scan(
    depth_raw: np.ndarray,
    *,
    fx: float,
    fy: float,
    cx: float,
    cy: float,
    config: Optional[DepthObstacleConfig] = None,
) -> np.ndarray:
    """将 2D 深度图按 base_footprint 3D 高度带向量化投影为一维避障 LaserScan 距离数组。"""
    cfg = config or DepthObstacleConfig()
    ranges = np.full(cfg.num_bins, np.nan, dtype=np.float32)
    if depth_raw is None or depth_raw.ndim != 2 or fx <= 0.0 or fy <= 0.0 or cfg.num_bins < 2:
        return ranges

    h, w = depth_raw.shape
    step = max(1, int(cfg.stride))
    ys, xs = np.mgrid[0:h:step, 0:w:step]
    d = _decode_depth_meters(depth_raw[ys, xs])

    valid_mask = np.isfinite(d) & (d >= cfg.min_range_m) & (d <= 6.0)
    if not np.any(valid_mask):
        return ranges

    dv = d[valid_mask]
    xv = xs[valid_mask].astype(np.float32)
    yv = ys[valid_mask].astype(np.float32)

    # optical frame (+x right, +y down, +z forward) -> base_footprint (+x forward, +y left, +z up)
    x_cam = (xv - float(cx)) * dv / float(fx)
    y_cam = (yv - float(cy)) * dv / float(fy)
    x_base = float(cfg.camera_x_m) + dv
    y_base = float(cfg.camera_y_m) - x_cam
    z_base = float(cfg.camera_z_m) - y_cam

    r_base = np.hypot(x_base, y_base)
    angles = np.arctan2(y_base, x_base)

    angle_span = float(cfg.angle_max_rad) - float(cfg.angle_min_rad)
    bin_step = angle_span / float(cfg.num_bins - 1)
    bins = np.rint((angles - float(cfg.angle_min_rad)) / bin_step).astype(np.int32)
    in_fov = (bins >= 0) & (bins < cfg.num_bins)
    if not np.any(in_fov):
        return ranges

    bins = bins[in_fov]
    r_fov = r_base[in_fov]
    z_fov = z_base[in_fov]

    z_thresh = np.maximum(float(cfg.min_z_floor_m), float(cfg.base_min_z_m) + float(cfg.z_slope_per_m) * r_fov)
    obs_mask = (r_fov >= float(cfg.min_range_m)) & (r_fov <= float(cfg.max_range_m)) & (z_fov >= z_thresh) & (z_fov <= float(cfg.max_z_m))
    # 超过探测上限的有效背景点，或明确低于地面阈值的有效地面点，均可视为“前方通道已知无障”用于 Raytrace 清理
    clear_mask = (r_fov > float(cfg.max_range_m)) | ((r_fov >= float(cfg.min_range_m)) & (z_fov < z_thresh))

    obs_bins = bins[obs_mask]
    obs_r = r_fov[obs_mask]
    clear_bins = bins[clear_mask]

    obs_counts = np.bincount(obs_bins, minlength=cfg.num_bins) if obs_bins.size else np.zeros(cfg.num_bins, dtype=np.int64)
    clear_counts = np.bincount(clear_bins, minlength=cfg.num_bins) if clear_bins.size else np.zeros(cfg.num_bins, dtype=np.int64)

    for b in range(cfg.num_bins):
        if obs_counts[b] >= cfg.min_points_per_bin:
            pts = np.sort(obs_r[obs_bins == b])
            # 取第 2 近点避免单像素近距飞点，同时保持避障保守距离
            idx = 1 if pts.size >= 2 else 0
            ranges[b] = float(pts[idx])
        elif clear_counts[b] >= cfg.min_clear_points_per_bin:
            ranges[b] = np.inf

    return ranges


def main() -> None:
    import rclpy
    from rclpy.node import Node
    from rclpy.qos import QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
    from sensor_msgs.msg import CameraInfo, Image, LaserScan

    class DepthObstacleScanNode(Node):
        def __init__(self) -> None:
            super().__init__("evibot_depth_obstacle_scan")
            self.declare_parameter("camera_x_m", 0.0375)
            self.declare_parameter("camera_y_m", 0.0001)
            self.declare_parameter("camera_z_m", 0.2144)
            self.declare_parameter("stride", 4)
            self.declare_parameter("min_range_m", 0.42)
            self.declare_parameter("max_range_m", 1.85)
            self.declare_parameter("raytrace_range_m", 2.05)
            self.declare_parameter("base_min_z_m", 0.025)
            self.declare_parameter("min_z_floor_m", 0.035)
            self.declare_parameter("z_slope_per_m", 0.015)
            self.declare_parameter("max_z_m", 0.70)
            self.declare_parameter("num_bins", 59)
            self.declare_parameter("min_points_per_bin", 3)
            self.declare_parameter("max_rate_hz", 8.0)

            self._cfg = DepthObstacleConfig(
                camera_x_m=float(self.get_parameter("camera_x_m").value),
                camera_y_m=float(self.get_parameter("camera_y_m").value),
                camera_z_m=float(self.get_parameter("camera_z_m").value),
                stride=int(self.get_parameter("stride").value),
                min_range_m=float(self.get_parameter("min_range_m").value),
                max_range_m=float(self.get_parameter("max_range_m").value),
                raytrace_range_m=float(self.get_parameter("raytrace_range_m").value),
                base_min_z_m=float(self.get_parameter("base_min_z_m").value),
                min_z_floor_m=float(self.get_parameter("min_z_floor_m").value),
                z_slope_per_m=float(self.get_parameter("z_slope_per_m").value),
                max_z_m=float(self.get_parameter("max_z_m").value),
                num_bins=int(self.get_parameter("num_bins").value),
                min_points_per_bin=int(self.get_parameter("min_points_per_bin").value),
                max_rate_hz=float(self.get_parameter("max_rate_hz").value),
            )
            self._intrinsics: Optional[tuple[float, float, float, float]] = None
            self._last_pub_t = 0.0
            self._min_period = 1.0 / max(1.0, self._cfg.max_rate_hz)

            scan_qos = QoSProfile(depth=5, reliability=ReliabilityPolicy.RELIABLE)
            self._pub = self.create_publisher(LaserScan, "/depth_scan", scan_qos)
            self.create_subscription(CameraInfo, "/camera/depth/camera_info", self._on_info, qos_profile_sensor_data)
            self.create_subscription(Image, "/camera/depth/image_raw", self._on_depth, qos_profile_sensor_data)

        def _on_info(self, msg: CameraInfo) -> None:
            if len(msg.k) >= 6 and msg.k[0] > 0.0 and msg.k[4] > 0.0:
                self._intrinsics = (float(msg.k[0]), float(msg.k[4]), float(msg.k[2]), float(msg.k[5]))

        def _on_depth(self, msg: Image) -> None:
            if self._intrinsics is None:
                return
            now = time.monotonic()
            if (now - self._last_pub_t) < self._min_period:
                return
            if msg.height <= 0 or msg.width <= 0:
                return
            if msg.encoding in ("16UC1", "mono16"):
                arr = np.frombuffer(msg.data, dtype=np.uint16).reshape(msg.height, msg.width)
            elif msg.encoding == "32FC1":
                arr = np.frombuffer(msg.data, dtype=np.float32).reshape(msg.height, msg.width)
            else:
                return

            fx, fy, cx, cy = self._intrinsics
            ranges = compute_depth_obstacle_scan(arr, fx=fx, fy=fy, cx=cx, cy=cy, config=self._cfg)

            scan = LaserScan()
            scan.header.stamp = msg.header.stamp
            scan.header.frame_id = "base_footprint"
            scan.angle_min = float(self._cfg.angle_min_rad)
            scan.angle_max = float(self._cfg.angle_max_rad)
            scan.angle_increment = (float(self._cfg.angle_max_rad) - float(self._cfg.angle_min_rad)) / float(self._cfg.num_bins - 1)
            scan.time_increment = 0.0
            scan.scan_time = float(self._min_period)
            scan.range_min = float(self._cfg.min_range_m)
            scan.range_max = float(self._cfg.raytrace_range_m)
            scan.ranges = [float(x) for x in ranges]
            self._pub.publish(scan)
            self._last_pub_t = now

    rclpy.init()
    node = DepthObstacleScanNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
