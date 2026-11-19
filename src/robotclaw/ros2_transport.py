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
) -> Optional[Dict[str, float]]:
    """
    从 360° 激光扫描序列提取前/左/右安全扇区最小距离 (m)。
    自动滤除车体与支架自反射 (< self_filter_radius_m) 与非有限值。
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
    def navigate_to_pose(self, target_pose: Pose2D, timeout_s: float) -> Tuple[bool, Optional[str]]:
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
        scan_sectors: Optional[Dict[str, float]] = None,
        rgbd_frame: Optional[RgbdFrame] = None,
        nav_handler: Optional[Callable[[Pose2D, float], Tuple[bool, Optional[str]]]] = None,
    ):
        self.ready = ready
        self.current_pose = initial_pose or Pose2D(0.0, 0.0, 0.0)
        self.scan_sectors = scan_sectors
        self.rgbd_frame = rgbd_frame
        self.nav_handler = nav_handler
        self.nav_goals: List[Tuple[Pose2D, float]] = []
        self.cmd_vel_history: List[Tuple[float, float]] = []
        self.logs: List[Tuple[str, str]] = []

    def is_ready(self) -> bool:
        return self.ready

    def navigate_to_pose(self, target_pose: Pose2D, timeout_s: float) -> Tuple[bool, Optional[str]]:
        self.nav_goals.append((target_pose, timeout_s))
        if self.nav_handler is not None:
            reached, err = self.nav_handler(target_pose, timeout_s)
            if reached:
                self.current_pose = Pose2D(target_pose.x, target_pose.y, target_pose.theta)
            return reached, err
        if not self.ready:
            return False, "ros2_transport_disconnected"
        self.current_pose = Pose2D(target_pose.x, target_pose.y, target_pose.theta)
        return True, None

    def publish_cmd_vel(self, linear_x: float, angular_z: float) -> None:
        self.cmd_vel_history.append((float(linear_x), float(angular_z)))

    def get_latest_pose(self) -> Optional[Pose2D]:
        return self.current_pose

    def get_latest_scan_sectors(self) -> Optional[Dict[str, float]]:
        return dict(self.scan_sectors) if self.scan_sectors is not None else None

    def get_latest_rgbd(self) -> Optional[RgbdFrame]:
        return self.rgbd_frame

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
    ):
        self.topics = {
            "scan": "/scan",
            "odom": "/odom",
            "cmd_vel": "/cmd_vel",
            "rgb_image": "/camera/color/image_raw",
            "depth_image": "/camera/depth/image_raw",
            "nav2_action": "/navigate_to_pose",
            **(topics or {}),
        }
        self.self_filter_radius_m = self_filter_radius_m
        self.node_name = node_name

        self._connected = False
        self._owns_rclpy_init = False
        self._node = None
        self._executor = None
        self._spin_thread: Optional[threading.Thread] = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()

        self._nav_client = None
        self._cmd_vel_pub = None
        self._latest_pose: Optional[Pose2D] = None
        self._latest_scan_sectors: Optional[Dict[str, float]] = None
        self._latest_rgb: Optional[Tuple[Any, int, int, float, str, str]] = None
        self._latest_depth: Optional[Tuple[Any, float]] = None

        # 延迟缓存的 ROS 2 消息类型
        self._rclpy = None
        self._NavigateToPose = None
        self._Twist = None
        self._GoalStatus = None

    def connect(self, wait_server_s: float = 3.0) -> bool:
        """初始化 rclpy 节点、订阅器、cmd_vel 发布器与 Nav2 ActionClient。"""
        if self._connected:
            return True
        if not ROS2_AVAILABLE:
            return False

        import rclpy
        from rclpy.action import ActionClient
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.qos import qos_profile_sensor_data
        from action_msgs.msg import GoalStatus
        from geometry_msgs.msg import Twist
        from nav2_msgs.action import NavigateToPose
        from nav_msgs.msg import Odometry
        from sensor_msgs.msg import Image, LaserScan

        self._rclpy = rclpy
        self._NavigateToPose = NavigateToPose
        self._Twist = Twist
        self._GoalStatus = GoalStatus

        if not rclpy.ok():
            rclpy.init(args=None)
            self._owns_rclpy_init = True

        self._node = rclpy.create_node(self.node_name)
        self._cmd_vel_pub = self._node.create_publisher(Twist, self.topics["cmd_vel"], 10)
        self._nav_client = ActionClient(self._node, NavigateToPose, self.topics["nav2_action"])

        self._node.create_subscription(Odometry, self.topics["odom"], self._on_odom, 10)
        self._node.create_subscription(
            LaserScan, self.topics["scan"], self._on_scan, qos_profile_sensor_data
        )
        self._node.create_subscription(
            Image, self.topics["rgb_image"], self._on_rgb, qos_profile_sensor_data
        )
        self._node.create_subscription(
            Image, self.topics["depth_image"], self._on_depth, qos_profile_sensor_data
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
            except Exception:
                break

    def _on_odom(self, msg: Any) -> None:
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        yaw = quaternion_to_yaw(q.x, q.y, q.z, q.w)
        with self._lock:
            self._latest_pose = Pose2D(x=float(p.x), y=float(p.y), theta=yaw)

    def _on_scan(self, msg: Any) -> None:
        sectors = extract_scan_sectors(
            msg.ranges,
            range_max=float(getattr(msg, "range_max", 12.0)),
            self_filter_radius_m=self.self_filter_radius_m,
        )
        if sectors is not None:
            with self._lock:
                self._latest_scan_sectors = sectors

    def _on_rgb(self, msg: Any) -> None:
        stamp = float(msg.header.stamp.sec) + float(msg.header.stamp.nanosec) * 1e-9
        if stamp <= 0.0:
            stamp = time.time()
        with self._lock:
            self._latest_rgb = (
                bytes(msg.data),
                int(msg.width),
                int(msg.height),
                stamp,
                str(msg.header.frame_id),
                str(msg.encoding),
            )

    def _on_depth(self, msg: Any) -> None:
        stamp = float(msg.header.stamp.sec) + float(msg.header.stamp.nanosec) * 1e-9
        if stamp <= 0.0:
            stamp = time.time()
        parsed = self._decode_depth_image(msg)
        with self._lock:
            self._latest_depth = (parsed, stamp)

    @staticmethod
    def _decode_depth_image(msg: Any) -> Any:
        try:
            import numpy as np
        except ImportError:
            return None
        encoding = str(getattr(msg, "encoding", "")).lower()
        buf = bytes(msg.data)
        if encoding in ("16uc1", "mono16"):
            arr = np.frombuffer(buf, dtype=np.uint16).astype(np.float32) * 0.001
            return arr
        if encoding == "32fc1":
            return np.frombuffer(buf, dtype=np.float32)
        return None

    def is_ready(self) -> bool:
        return bool(self._connected and self._node is not None and self._rclpy is not None and self._rclpy.ok())

    def navigate_to_pose(self, target_pose: Pose2D, timeout_s: float) -> Tuple[bool, Optional[str]]:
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
        if not self._wait_future(send_future, timeout_s=5.0):
            return False, "nav2_goal_send_timeout"

        goal_handle = send_future.result()
        if goal_handle is None or not goal_handle.accepted:
            return False, "nav2_goal_rejected"

        result_future = goal_handle.get_result_async()
        if not self._wait_future(result_future, timeout_s=timeout_s):
            cancel_future = goal_handle.cancel_goal_async()
            self._wait_future(cancel_future, timeout_sec=2.0)
            return False, "nav2_navigation_timeout"

        wrapped = result_future.result()
        status = getattr(wrapped, "status", None)
        if status == self._GoalStatus.STATUS_SUCCEEDED:
            return True, None
        return False, f"nav2_navigation_failed:status={status}"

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
            return self._latest_pose

    def get_latest_scan_sectors(self) -> Optional[Dict[str, float]]:
        with self._lock:
            return dict(self._latest_scan_sectors) if self._latest_scan_sectors is not None else None

    def get_latest_rgbd(self) -> Optional[RgbdFrame]:
        with self._lock:
            if self._latest_rgb is None:
                return None
            rgb_bytes, width, height, stamp, frame_id, encoding = self._latest_rgb
            depth_data = self._latest_depth[0] if self._latest_depth is not None else None
        return RgbdFrame(
            rgb=rgb_bytes,
            depth=depth_data,
            width=width,
            height=height,
            timestamp_s=stamp,
            frame_id=frame_id,
            encoding=encoding,
        )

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
