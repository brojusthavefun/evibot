#!/usr/bin/env python3
"""
EviBot 静态零偏自适应 IMU 滤波节点（S100 Plus / ICM20948）。

问题背景：实测底层 `/imu/data_raw` 在静置时存在约 -0.0032 rad/s 的 Z 轴陀螺零偏，
若直接送入 EKF 融合 `yaw` 会导致静止停放时 `/odom_combined` 航向持续漂移（~10°/min），
进而破坏 AMCL 与扫描匹配一致性。

方案（不修改出厂 `~/wheeltec_ros2/src`）：
1. 上电静置阶段（`|odom.vx| < 0.002` 且 `|odom.wz| < 0.002` 且原始角速度 `< 0.03 rad/s`）
   在线递推估计陀螺零偏 `bias_x/y/z`；
2. 静置死区内输出 `vyaw = 0.0` 并冻结积分航向四元数，消除静止漂移；
3. 运动期间输出去零偏后的真实角速度及积分航向，保留 EKF 约 1% 的动态转角精度。
"""

import math
from typing import Optional

import rclpy
from nav_msgs.msg import Odometry
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy
from sensor_msgs.msg import Imu


class ImuBiasFilterNode(Node):
    def __init__(self) -> None:
        super().__init__("evibot_imu_bias_filter")
        self.declare_parameter("deadband_radps", 0.015)
        self.declare_parameter("max_bias_sample_radps", 0.035)
        self.declare_parameter("ema_alpha", 0.02)

        self._deadband = float(self.get_parameter("deadband_radps").value)
        self._max_bias_sample = float(self.get_parameter("max_bias_sample_radps").value)
        self._ema_alpha = float(self.get_parameter("ema_alpha").value)

        self._wheel_stationary = True
        self._last_wheel_ts: Optional[float] = None
        self._bias_z: float = 0.0
        self._bias_samples: int = 0
        self._yaw_rad: float = 0.0
        self._last_imu_stamp_s: Optional[float] = None

        sensor_qos = QoSProfile(depth=10, reliability=ReliabilityPolicy.BEST_EFFORT)
        self._pub = self.create_publisher(Imu, "/imu/data_calibrated", 10)
        self.create_subscription(Odometry, "/odom", self._on_odom, 10)
        self.create_subscription(Imu, "/imu/data_raw", self._on_imu, sensor_qos)

    @staticmethod
    def _stamp_sec(msg) -> float:
        st = getattr(getattr(msg, "header", None), "stamp", None)
        if st is None:
            return 0.0
        return float(st.sec) + float(st.nanosec) * 1e-9

    def _on_odom(self, msg: Odometry) -> None:
        vx = abs(float(msg.twist.twist.linear.x))
        wz = abs(float(msg.twist.twist.angular.z))
        self._wheel_stationary = (vx < 0.002) and (wz < 0.002)
        self._last_wheel_ts = self.get_clock().now().nanoseconds * 1e-9

    def _on_imu(self, msg: Imu) -> None:
        gz_raw = float(msg.angular_velocity.z)
        stamp_s = self._stamp_sec(msg)

        if self._wheel_stationary and abs(gz_raw) < self._max_bias_sample:
            if self._bias_samples < 50:
                self._bias_samples += 1
                self._bias_z += (gz_raw - self._bias_z) / float(self._bias_samples)
            else:
                self._bias_z = (1.0 - self._ema_alpha) * self._bias_z + self._ema_alpha * gz_raw

        gz_corr = gz_raw - self._bias_z
        if self._wheel_stationary and abs(gz_corr) < self._deadband:
            gz_out = 0.0
        else:
            gz_out = gz_corr

        if self._last_imu_stamp_s is not None and stamp_s > self._last_imu_stamp_s:
            dt = min(0.2, stamp_s - self._last_imu_stamp_s)
            self._yaw_rad = (self._yaw_rad + gz_out * dt + math.pi) % (2.0 * math.pi) - math.pi
        if stamp_s > 0.0:
            self._last_imu_stamp_s = stamp_s

        out = Imu()
        out.header = msg.header
        half = self._yaw_rad * 0.5
        out.orientation.x = 0.0
        out.orientation.y = 0.0
        out.orientation.z = math.sin(half)
        out.orientation.w = math.cos(half)
        out.orientation_covariance = list(msg.orientation_covariance)
        out.angular_velocity.x = float(msg.angular_velocity.x)
        out.angular_velocity.y = float(msg.angular_velocity.y)
        out.angular_velocity.z = float(gz_out)
        out.angular_velocity_covariance = list(msg.angular_velocity_covariance)
        out.linear_acceleration = msg.linear_acceleration
        out.linear_acceleration_covariance = list(msg.linear_acceleration_covariance)
        self._pub.publish(out)


def main() -> None:
    rclpy.init()
    node = ImuBiasFilterNode()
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
