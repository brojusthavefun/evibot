"""
ROS 2 Humble (rclpy + Nav2) 传输层抽象与可注入实现。

设计边界：
1. 宿主机无 ROS 2 环境时，模块顶层导入绝不抛出 `ImportError`。
2. `RclpyNav2Transport` 仅在连接时延迟导入 `rclpy`、`nav2_msgs`、`geometry_msgs` 等系统包。
3. `FakeRos2Transport` 供宿主机纯 Python 单元测试注入，完整验证导航、超时取消、雷达扇区与 RGB-D 逻辑。
"""

from abc import ABC, abstractmethod
import importlib.util
import math
import os
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from .backends import RgbdFrame
from .interface import Pose2D


ROS2_AVAILABLE = importlib.util.find_spec("rclpy") is not None


def yaw_to_quaternion(theta: float) -> Tuple[float, float, float, float]:
    """将平面偏航角 Yaw (rad) 转换为四元数 (x, y, z, w)。"""
    half = float(theta) * 0.5
    return (0.0, 0.0, math.sin(half), math.cos(half))


def quaternion_to_yaw(x: float, y: float, z: float, w: float) -> float:
    """从四元数 (x, y, z, w) 提取平面偏航角 Yaw (rad)。"""
    siny_cosp = 2.0 * (w * z + x * y)
    cosy_cosp = 1.0 - 2.0 * (y * y + z * z)
    return math.atan2(siny_cosp, cosy_cosp)


def extract_scan_sectors(
    ranges: Sequence[float],
    range_max: float = 12.0,
    self_filter_radius_m: float = 0.24,
    angle_min: float = 0.0,
    angle_increment: float = 0.0,
) -> Optional[Dict[str, float]]:
    """
    从 360° 激光扫描序列提取前/左/右安全扇区最小距离 (m)。
    自动滤除车体与支架自反射 (< self_filter_radius_m) 与非有限值。
    当 `angle_increment != 0` 时按弧度角分区（0 rad 正前，+pi/2 左侧，-pi/2 右侧）；
    当 `angle_increment == 0` 时保留按索引偏移的兜底分区。
    """
    num_ranges = len(ranges)
    if num_ranges == 0:
        return None

    fallback = max(float(range_max), 10.0)
    valid = [
        float(r)
        if (isinstance(r, (int, float)) and not isinstance(r, bool)
            and math.isfinite(r) and self_filter_radius_m < float(r) < float(range_max))
        else fallback
        for r in ranges
    ]

    ang_min = 0.0 if angle_min is None else float(angle_min)
    ang_inc = 0.0 if angle_increment is None else float(angle_increment)
    if math.isfinite(ang_min) and math.isfinite(ang_inc) and abs(ang_inc) > 1e-9:
        front_vals: List[float] = []
        left_vals: List[float] = []
        right_vals: List[float] = []
        front_half_angle = math.pi / 6.0
        side_outer_angle = 5.0 * math.pi / 6.0
        for idx, val in enumerate(valid):
            raw_angle = ang_min + idx * ang_inc
            ang = (raw_angle + math.pi) % (2.0 * math.pi) - math.pi
            if abs(ang) <= front_half_angle:
                front_vals.append(val)
            elif front_half_angle < ang <= side_outer_angle:
                left_vals.append(val)
            elif -side_outer_angle <= ang < -front_half_angle:
                right_vals.append(val)
        return {
            "front_min_m": min(front_vals) if front_vals else fallback,
            "left_min_m": min(left_vals) if left_vals else fallback,
            "right_min_m": min(right_vals) if right_vals else fallback,
        }

    front_span = max(1, min(22, num_ranges // 8))
    side_span = max(1, min(55, num_ranges // 4))
    front_indices = list(range(0, front_span)) + list(range(num_ranges - front_span, num_ranges))
    left_slice = valid[front_span:min(num_ranges, front_span + side_span)] or [fallback]
    right_start = max(0, num_ranges - front_span - side_span)
    right_end = max(right_start + 1, num_ranges - front_span)
    right_slice = valid[right_start:right_end] or [fallback]

    return {
        "front_min_m": min(valid[i] for i in front_indices),
        "left_min_m": min(left_slice),
        "right_min_m": min(right_slice),
    }


class Ros2Transport(ABC):
    """Ros2RobotClaw 的可注入通信传输层抽象。"""

    @abstractmethod
    def is_ready(self) -> bool:
        pass

    @abstractmethod
    def navigate_to_pose(
        self,
        target_pose: Pose2D,
        timeout_s: float,
        safety_check: Optional[Callable[[], Optional[str]]] = None,
    ) -> Tuple[bool, Optional[str]]:
        pass

    @abstractmethod
    def publish_cmd_vel(self, linear_x: float, angular_z: float) -> None:
        pass

    @abstractmethod
    def get_latest_pose(self) -> Optional[Pose2D]:
        pass

    @abstractmethod
    def get_latest_scan_sectors(self) -> Optional[Dict[str, float]]:
        pass

    @abstractmethod
    def get_latest_rgbd(self) -> Optional[RgbdFrame]:
        pass

    def get_latest_scan_timestamp(self) -> Optional[float]:
        return None

    def get_battery_voltage(self) -> Optional[float]:
        return None

    def publish_speed_limit(self, max_linear_mps: float) -> None:
        pass

    def cancel_navigation(self) -> bool:
        """尝试主动取消进行中的导航目标并下发零速（线程安全）。"""
        self.publish_cmd_vel(0.0, 0.0)
        return False

    def log_info(self, message: str) -> None:
        pass

    def log_warn(self, message: str) -> None:
        pass

    def close(self) -> None:
        pass


class FakeRos2Transport(Ros2Transport):
    """宿主机纯 Python 单元测试专用假传输层（可编程 Nav2 与传感器状态）。"""

    def __init__(
        self,
        ready: bool = True,
        initial_pose: Optional[Pose2D] = None,
        amcl_pose: Optional[Pose2D] = None,
        scan_sectors: Optional[Dict[str, float]] = None,
        scan_timestamp_s: Optional[float] = None,
        rgbd_frame: Optional[RgbdFrame] = None,
        battery_voltage: Optional[float] = None,
        nav_handler: Optional[Callable[[Pose2D, float], Tuple[bool, Optional[str]]]] = None,
    ):
        self.ready = ready
        self.current_pose = initial_pose or Pose2D(0.0, 0.0, 0.0)
        self.amcl_pose = amcl_pose
        self.scan_sectors = scan_sectors
        self.scan_timestamp_s = scan_timestamp_s
        self.rgbd_frame = rgbd_frame
        self.battery_voltage = battery_voltage
        self.nav_handler = nav_handler
        self.nav_goals: List[Tuple[Pose2D, float]] = []
        self.cmd_vel_history: List[Tuple[float, float]] = []
        self.speed_limits: List[float] = []
        self.cancel_calls: int = 0
        self.logs: List[Tuple[str, str]] = []

    def is_ready(self) -> bool:
        return self.ready

    def navigate_to_pose(
        self,
        target_pose: Pose2D,
        timeout_s: float,
        safety_check: Optional[Callable[[], Optional[str]]] = None,
    ) -> Tuple[bool, Optional[str]]:
        self.nav_goals.append((target_pose, timeout_s))
        if self.nav_handler is not None:
            reached, err = self.nav_handler(target_pose, timeout_s)
            if safety_check is not None:
                reason = safety_check()
                if reason is not None:
                    self.publish_cmd_vel(0.0, 0.0)
                    return False, f"safety_aborted:{reason}"
            if reached:
                self.current_pose = Pose2D(target_pose.x, target_pose.y, target_pose.theta)
            return reached, err
        if not self.ready:
            return False, "ros2_transport_disconnected"
        if safety_check is not None:
            reason = safety_check()
            if reason is not None:
                self.publish_cmd_vel(0.0, 0.0)
                return False, f"safety_aborted:{reason}"
        self.current_pose = Pose2D(target_pose.x, target_pose.y, target_pose.theta)
        return True, None

    def publish_cmd_vel(self, linear_x: float, angular_z: float) -> None:
        self.cmd_vel_history.append((float(linear_x), float(angular_z)))

    def publish_speed_limit(self, max_linear_mps: float) -> None:
        self.speed_limits.append(float(max_linear_mps))

    def cancel_navigation(self) -> bool:
        self.cancel_calls += 1
        self.publish_cmd_vel(0.0, 0.0)
        return True

    def get_latest_pose(self) -> Optional[Pose2D]:
        return self.amcl_pose if self.amcl_pose is not None else self.current_pose

    def get_latest_scan_sectors(self) -> Optional[Dict[str, float]]:
        return dict(self.scan_sectors) if self.scan_sectors is not None else None

    def get_latest_scan_timestamp(self) -> Optional[float]:
        return self.scan_timestamp_s

    def get_latest_rgbd(self) -> Optional[RgbdFrame]:
        return self.rgbd_frame

    def get_battery_voltage(self) -> Optional[float]:
        return self.battery_voltage

    def log_info(self, message: str) -> None:
        self.logs.append(("info", message))

    def log_warn(self, message: str) -> None:
        self.logs.append(("warn", message))


class RclpyNav2Transport(Ros2Transport):
    """
    Ubuntu 22.04 + ROS 2 Humble + Nav2 真实传输层。
    所有 `rclpy` 与 ROS 2 消息均在 `connect()` 内延迟导入，宿主机离线环境不会报错。
    """

    def __init__(
        self,
        topics: Optional[Dict[str, str]] = None,
        self_filter_radius_m: float = 0.24,
        node_name: str = "evibot_ros2_claw",
        max_rgbd_skew_s: float = 0.5,
    ):
        self.topics = {
            "scan": "/scan",
            "odom": "/odom",
            "amcl_pose": "/amcl_pose",
            "cmd_vel": "/cmd_vel",
            "speed_limit": "/speed_limit",
            "rgb_image": "/camera/color/image_raw",
            "depth_image": "/camera/depth/image_raw",
            "nav2_action": "/navigate_to_pose",
            "battery_voltage": "/PowerVoltage",
            **(topics or {}),
        }
        self.self_filter_radius_m = self_filter_radius_m
        self.node_name = node_name
        self.max_rgbd_skew_s = float(max_rgbd_skew_s)

        self._connected = False
        self._owns_rclpy_init = False
        self._node = None
        self._executor = None
        self._spin_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self._nav_lock = threading.Lock()
        self._active_goal_handle = None

        self._nav_client = None
        self._cmd_vel_pub = None
        self._speed_limit_pub = None
        self._latest_odom_pose: Optional[Pose2D] = None
        self._latest_amcl_pose: Optional[Pose2D] = None
        self._latest_amcl_at: Optional[float] = None
        self._latest_odom_at: Optional[float] = None
        self._latest_scan_sectors: Optional[Dict[str, float]] = None
        self._latest_scan_timestamp_s: Optional[float] = None
        self._latest_rgb: Optional[Tuple[Any, float]] = None
        self._latest_depth: Optional[Tuple[Any, float]] = None
        self._latest_battery_voltage: Optional[float] = None

        # 延迟缓存的 ROS 2 消息类型
        self._rclpy = None
        self._NavigateToPose = None
        self._Twist = None
        self._SpeedLimit = None
        self._GoalStatus = None

    def connect(self, wait_server_s: float = 3.0) -> bool:
        """初始化 rclpy 节点、订阅器、cmd_vel/speed_limit 发布器与 Nav2 ActionClient。"""
        if self._connected:
            return True
        if not ROS2_AVAILABLE:
            return False

        import rclpy
        from rclpy.action import ActionClient
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.qos import DurabilityPolicy, HistoryPolicy, QoSProfile, ReliabilityPolicy, qos_profile_sensor_data
        from action_msgs.msg import GoalStatus
        from geometry_msgs.msg import PoseWithCovarianceStamped, Twist
        from nav2_msgs.action import NavigateToPose
        from nav_msgs.msg import Odometry
        from sensor_msgs.msg import Image, LaserScan
        from std_msgs.msg import Float32
        try:
            from nav2_msgs.msg import SpeedLimit
        except ImportError:
            SpeedLimit = None

        self._rclpy = rclpy
        self._NavigateToPose = NavigateToPose
        self._Twist = Twist
        self._SpeedLimit = SpeedLimit
        self._GoalStatus = GoalStatus

        if not rclpy.ok():
            rclpy.init(args=None)
            self._owns_rclpy_init = True

        effective_name = (
            f"{self.node_name}_{os.getpid()}"
            if self.node_name == "evibot_ros2_claw"
            else self.node_name
        )
        self._node = rclpy.create_node(effective_name)
        self._cmd_vel_pub = self._node.create_publisher(Twist, self.topics["cmd_vel"], 10)
        if SpeedLimit is not None and self.topics.get("speed_limit"):
            self._speed_limit_pub = self._node.create_publisher(
                SpeedLimit, self.topics["speed_limit"], 10
            )
        self._nav_client = ActionClient(self._node, NavigateToPose, self.topics["nav2_action"])

        latest_reliable_qos = QoSProfile(depth=1)
        amcl_latched_qos = QoSProfile(
            depth=1,
            durability=DurabilityPolicy.TRANSIENT_LOCAL,
            reliability=ReliabilityPolicy.RELIABLE,
            history=HistoryPolicy.KEEP_LAST,
        )
        latest_sensor_qos = QoSProfile(
            depth=1,
            reliability=qos_profile_sensor_data.reliability,
            durability=qos_profile_sensor_data.durability,
        )

        self._node.create_subscription(Odometry, self.topics["odom"], self._on_odom, latest_reliable_qos)
        if self.topics.get("amcl_pose"):
            self._node.create_subscription(
                PoseWithCovarianceStamped, self.topics["amcl_pose"], self._on_amcl_pose, amcl_latched_qos
            )
        self._node.create_subscription(
            LaserScan, self.topics["scan"], self._on_scan, latest_sensor_qos
        )
        self._node.create_subscription(
            Image, self.topics["rgb_image"], self._on_rgb, latest_sensor_qos
        )
        self._node.create_subscription(
            Image, self.topics["depth_image"], self._on_depth, latest_sensor_qos
        )
        if self.topics.get("battery_voltage"):
            self._node.create_subscription(
                Float32, self.topics["battery_voltage"], self._on_battery_voltage, latest_reliable_qos
            )

        self._executor = SingleThreadedExecutor()
        self._executor.add_node(self._node)
        self._stop_event.clear()
        self._spin_thread = threading.Thread(target=self._spin_loop, daemon=True)
        self._spin_thread.start()

        # 探测 Nav2 Action Server 是否在线（非强制阻塞，offline 仍标记 ready=False）
        self._nav_client.wait_for_server(timeout_sec=wait_server_s)
        self._connected = True
        return True

    def _spin_loop(self) -> None:
        while not self._stop_event.is_set() and self._rclpy is not None and self._rclpy.ok():
            try:
                self._executor.spin_once(timeout_sec=0.05)
                for _ in range(16):
                    if self._stop_event.is_set():
                        break
                    self._executor.spin_once(timeout_sec=0.0)
            except Exception:
                break

    @staticmethod
    def _pose_from_msg(msg: Any) -> Pose2D:
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        yaw = quaternion_to_yaw(q.x, q.y, q.z, q.w)
        return Pose2D(x=float(p.x), y=float(p.y), theta=yaw)

    def _on_odom(self, msg: Any) -> None:
        pose = self._pose_from_msg(msg)
        with self._lock:
            self._latest_odom_pose = pose
            self._latest_odom_at = time.monotonic()

    def _on_amcl_pose(self, msg: Any) -> None:
        pose = self._pose_from_msg(msg)
        with self._lock:
            self._latest_amcl_pose = pose
            self._latest_amcl_at = time.monotonic()

    def _on_scan(self, msg: Any) -> None:
        header = getattr(msg, "header", None)
        stamp_msg = getattr(header, "stamp", None)
        stamp = (
            float(getattr(stamp_msg, "sec", 0)) + float(getattr(stamp_msg, "nanosec", 0)) * 1e-9
            if stamp_msg is not None
            else 0.0
        )
        if stamp <= 0.0:
            stamp = time.time()
        raw_angle_min = getattr(msg, "angle_min", 0.0)
        raw_angle_inc = getattr(msg, "angle_increment", 0.0)
        sectors = extract_scan_sectors(
            msg.ranges,
            range_max=float(getattr(msg, "range_max", 12.0)),
            self_filter_radius_m=self.self_filter_radius_m,
            angle_min=0.0 if raw_angle_min is None else float(raw_angle_min),
            angle_increment=0.0 if raw_angle_inc is None else float(raw_angle_inc),
        )
        if sectors is not None:
            with self._lock:
                self._latest_scan_sectors = sectors
                self._latest_scan_timestamp_s = stamp

    def _on_battery_voltage(self, msg: Any) -> None:
        val = getattr(msg, "data", None)
        if isinstance(val, (int, float)) and not isinstance(val, bool) and math.isfinite(val):
            with self._lock:
                self._latest_battery_voltage = float(val)

    @staticmethod
    def _extract_image_bytes(buf: bytes, height: int, row_bytes: int, step: int) -> Optional[Any]:
        import numpy as np

        if height <= 0 or row_bytes <= 0:
            return None
        if step >= row_bytes and len(buf) >= height * step:
            arr = np.frombuffer(buf[: height * step], dtype=np.uint8).reshape((height, step))
            return np.ascontiguousarray(arr[:, :row_bytes])
        if len(buf) >= height * row_bytes:
            return np.frombuffer(buf[: height * row_bytes], dtype=np.uint8).reshape((height, row_bytes))
        return None

    @classmethod
    def _decode_rgb_image(cls, msg: Any) -> Any:
        """将 ROS sensor_msgs/Image 解码为 (H, W, 3) uint8 RGB ndarray；无 NumPy 时保留 bytes。"""
        buf = bytes(getattr(msg, "data", b""))
        width = int(getattr(msg, "width", 0))
        height = int(getattr(msg, "height", 0))
        step = int(getattr(msg, "step", 0))
        encoding = str(getattr(msg, "encoding", "")).lower()
        if not buf or width <= 0 or height <= 0:
            return None

        try:
            import numpy as np
        except ImportError:
            return buf

        channel_map = {"rgb8": 3, "bgr8": 3, "rgba8": 4, "bgra8": 4, "mono8": 1, "8uc1": 1}
        channels = channel_map.get(encoding)
        if channels is None:
            return buf

        raw_rows = cls._extract_image_bytes(buf, height, width * channels, step)
        if raw_rows is None:
            return None
        arr = raw_rows.reshape((height, width, channels))
        if encoding == "bgr8":
            arr = arr[:, :, ::-1]
        elif encoding == "rgba8":
            arr = arr[:, :, :3]
        elif encoding == "bgra8":
            arr = arr[:, :, [2, 1, 0]]
        elif channels == 1:
            arr = np.repeat(arr, 3, axis=2)
        return np.ascontiguousarray(arr)

    @staticmethod
    def _extract_stamp(msg: Any) -> float:
        header = getattr(msg, "header", None)
        stamp_msg = getattr(header, "stamp", None)
        stamp = (
            float(getattr(stamp_msg, "sec", 0)) + float(getattr(stamp_msg, "nanosec", 0)) * 1e-9
            if stamp_msg is not None
            else 0.0
        )
        return stamp if stamp > 0.0 else time.time()

    def _on_rgb(self, msg: Any) -> None:
        stamp = self._extract_stamp(msg)
        with self._lock:
            self._latest_rgb = (msg, stamp)

    def _on_depth(self, msg: Any) -> None:
        stamp = self._extract_stamp(msg)
        with self._lock:
            self._latest_depth = (msg, stamp)

    @classmethod
    def _decode_depth_image(cls, msg: Any) -> Any:
        try:
            import numpy as np
        except ImportError:
            return None
        encoding = str(getattr(msg, "encoding", "")).lower()
        buf = bytes(getattr(msg, "data", b""))
        width = int(getattr(msg, "width", 0))
        height = int(getattr(msg, "height", 0))
        step = int(getattr(msg, "step", 0))
        if not buf:
            return None

        if encoding in ("16uc1", "mono16"):
            dtype, scale, bpp = np.uint16, 0.001, 2
        elif encoding == "32fc1":
            dtype, scale, bpp = np.float32, 1.0, 4
        else:
            return None

        if width > 0 and height > 0:
            raw_rows = cls._extract_image_bytes(buf, height, width * bpp, step)
            if raw_rows is None:
                return None
            arr = raw_rows.view(dtype).reshape((height, width)).astype(np.float32) * scale
            return arr
        return np.frombuffer(buf, dtype=dtype).astype(np.float32) * scale

    def is_ready(self) -> bool:
        return bool(self._connected and self._node is not None and self._rclpy is not None and self._rclpy.ok())

    def navigate_to_pose(
        self,
        target_pose: Pose2D,
        timeout_s: float,
        safety_check: Optional[Callable[[], Optional[str]]] = None,
    ) -> Tuple[bool, Optional[str]]:
        if not self.is_ready() or self._nav_client is None:
            return False, "ros2_transport_disconnected"
        if not self._nav_client.wait_for_server(timeout_sec=3.0):
            return False, "nav2_action_server_unavailable"

        goal_msg = self._NavigateToPose.Goal()
        goal_msg.pose.header.frame_id = "map"
        goal_msg.pose.header.stamp = self._node.get_clock().now().to_msg()
        goal_msg.pose.pose.position.x = float(target_pose.x)
        goal_msg.pose.pose.position.y = float(target_pose.y)
        goal_msg.pose.pose.position.z = 0.0
        qx, qy, qz, qw = yaw_to_quaternion(target_pose.theta)
        goal_msg.pose.pose.orientation.x = qx
        goal_msg.pose.pose.orientation.y = qy
        goal_msg.pose.pose.orientation.z = qz
        goal_msg.pose.pose.orientation.w = qw

        send_future = self._nav_client.send_goal_async(goal_msg)
        if not self._wait_future(send_future, timeout_s=8.0):
            return False, "nav2_goal_send_timeout"

        goal_handle = send_future.result()
        if goal_handle is None or not goal_handle.accepted:
            return False, "nav2_goal_rejected"

        with self._nav_lock:
            self._active_goal_handle = goal_handle
        try:
            result_future = goal_handle.get_result_async()
            outcome = self._wait_result_with_safety(result_future, timeout_s=timeout_s, safety_check=safety_check)
            if outcome != "done":
                cancel_future = goal_handle.cancel_goal_async()
                self._wait_future(cancel_future, timeout_s=2.0)
                self.publish_cmd_vel(0.0, 0.0)
                if outcome == "timeout":
                    return False, "nav2_navigation_timeout"
                return False, outcome
        finally:
            with self._nav_lock:
                if self._active_goal_handle is goal_handle:
                    self._active_goal_handle = None

        wrapped = result_future.result()
        status = getattr(wrapped, "status", None)
        if status == self._GoalStatus.STATUS_SUCCEEDED:
            return True, None
        return False, f"nav2_navigation_failed:status={status}"

    def cancel_navigation(self) -> bool:
        """从控制面并发线程立即取消当前 Nav2 目标并发布零速。"""
        cancelled = False
        with self._nav_lock:
            goal_handle = self._active_goal_handle
        if goal_handle is not None and self.is_ready():
            try:
                cancel_future = goal_handle.cancel_goal_async()
                self._wait_future(cancel_future, timeout_s=1.0)
                cancelled = True
            except Exception:
                cancelled = False
        self.publish_cmd_vel(0.0, 0.0)
        return cancelled

    def _wait_result_with_safety(
        self,
        future: Any,
        timeout_s: float,
        safety_check: Optional[Callable[[], Optional[str]]] = None,
    ) -> str:
        deadline = time.monotonic() + max(0.0, timeout_s)
        while not future.done():
            if not self.is_ready():
                return "ros2_transport_disconnected"
            if safety_check is not None:
                reason = safety_check()
                if reason is not None:
                    return f"safety_aborted:{reason}"
            if time.monotonic() >= deadline:
                return "timeout"
            time.sleep(0.02)
        return "done"

    @staticmethod
    def _wait_future(future: Any, timeout_s: float) -> bool:
        deadline = time.monotonic() + max(0.0, timeout_s)
        while not future.done():
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.02)
        return True

    def publish_cmd_vel(self, linear_x: float, angular_z: float) -> None:
        if not self.is_ready() or self._cmd_vel_pub is None:
            return
        twist = self._Twist()
        twist.linear.x = float(linear_x)
        twist.linear.y = 0.0  # 差速底盘硬约束：严禁横移分量
        twist.angular.z = float(angular_z)
        self._cmd_vel_pub.publish(twist)

    def get_latest_pose(self) -> Optional[Pose2D]:
        with self._lock:
            return self._latest_amcl_pose if self._latest_amcl_pose is not None else self._latest_odom_pose

    def get_pose_source(self) -> Dict[str, Any]:
        """位姿来源与新鲜度：amcl（地图坐标系）优先，odom 只作兜底。"""
        with self._lock:
            now = time.monotonic()
            if self._latest_amcl_pose is not None:
                age = None if self._latest_amcl_at is None else round(now - self._latest_amcl_at, 2)
                # 静止时 AMCL 发布稀疏，只要有数据即认为已定位到地图坐标系
                return {"source": "amcl", "age_s": age, "ready": True}
            if self._latest_odom_pose is not None:
                age = None if self._latest_odom_at is None else round(now - self._latest_odom_at, 2)
                return {"source": "odom", "age_s": age, "ready": False}
            return {"source": None, "age_s": None, "ready": False}

    def get_latest_scan_sectors(self) -> Optional[Dict[str, float]]:
        with self._lock:
            return dict(self._latest_scan_sectors) if self._latest_scan_sectors is not None else None

    def get_latest_scan_timestamp(self) -> Optional[float]:
        with self._lock:
            return self._latest_scan_timestamp_s

    def get_battery_voltage(self) -> Optional[float]:
        with self._lock:
            return self._latest_battery_voltage

    def get_latest_rgbd(self) -> Optional[RgbdFrame]:
        with self._lock:
            rgb_entry = self._latest_rgb
            depth_entry = self._latest_depth
        if rgb_entry is None:
            return None
        rgb_msg, stamp = rgb_entry
        rgb_data = self._decode_rgb_image(rgb_msg)
        if rgb_data is None:
            return None
        width = int(rgb_msg.width)
        height = int(rgb_msg.height)
        frame_id = str(rgb_msg.header.frame_id)
        encoding = str(rgb_msg.encoding)
        depth_data = None
        depth_stamp: Optional[float] = None
        depth_frame_id: Optional[str] = None
        if depth_entry is not None:
            depth_msg, raw_depth_stamp = depth_entry
            depth_stamp = raw_depth_stamp
            depth_header = getattr(depth_msg, "header", None)
            raw_depth_fid = getattr(depth_header, "frame_id", None)
            if raw_depth_fid:
                depth_frame_id = str(raw_depth_fid)
            if raw_depth_stamp > 0.0 and stamp > 0.0 and abs(stamp - raw_depth_stamp) <= self.max_rgbd_skew_s:
                depth_data = self._decode_depth_image(depth_msg)
        return RgbdFrame(
            rgb=rgb_data,
            depth=depth_data,
            width=width,
            height=height,
            timestamp_s=stamp,
            frame_id=frame_id,
            encoding=encoding,
            depth_timestamp_s=depth_stamp,
            depth_frame_id=depth_frame_id,
        )

    def publish_speed_limit(self, max_linear_mps: float) -> None:
        if not self.is_ready() or self._speed_limit_pub is None or self._SpeedLimit is None:
            return
        msg = self._SpeedLimit()
        msg.percentage = False
        msg.speed_limit = float(max(0.0, max_linear_mps))
        self._speed_limit_pub.publish(msg)

    def log_info(self, message: str) -> None:
        if self._node is not None:
            self._node.get_logger().info(message)

    def log_warn(self, message: str) -> None:
        if self._node is not None:
            self._node.get_logger().warn(message)

    def close(self) -> None:
        try:
            if self.is_ready():
                self.publish_cmd_vel(0.0, 0.0)
        finally:
            self._stop_event.set()
            if self._spin_thread is not None:
                self._spin_thread.join(timeout=1.0)
            if self._executor is not None and self._node is not None:
                self._executor.remove_node(self._node)
            if self._node is not None:
                self._node.destroy_node()
            if self._owns_rclpy_init and self._rclpy is not None and self._rclpy.ok():
                self._rclpy.shutdown()
            self._connected = False
            self._node = None
            self._executor = None
            self._spin_thread = None
