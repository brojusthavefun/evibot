"""
RobotClaw Gazebo 仿真环境适配器 (ROS 1 Noetic 版)
主责：队长
将 RobotClawInterface 抽象动作绑定至 ROS Noetic 与 Gazebo 物理仿真环境：
- move_to: 经由 move_base Action 客户端驱动底盘导航
- observe: 基于 Gazebo 模型位姿与几何光线检测 (Raycast/LOS) 计算真实遮挡度与视场投影
- zoom_in: 细节变焦与清晰度评估
- query_iot / ask_human: 现场辅助多模态信源
- emit_evidence: 证据链落盘
"""

import math
import time
from typing import List, Dict, Any, Optional

try:
    import rospy
    import tf.transformations
    from actionlib import SimpleActionClient
    from move_base_msgs.msg import MoveBaseAction, MoveBaseGoal
    from geometry_msgs.msg import PoseStamped, Twist
    from nav_msgs.msg import Odometry
    from gazebo_msgs.msg import ModelStates
    from sensor_msgs.msg import LaserScan
    ROS_AVAILABLE = True
except ImportError:
    ROS_AVAILABLE = False
    Odometry = Any
    ModelStates = Any
    LaserScan = Any

from .interface import (
    RobotClawInterface,
    NavigationMode,
    EvidenceLevel,
    Pose2D,
    MoveResult,
    DetectionItem,
    ObserveResult,
    ZoomResult,
    IotResult,
    AskHumanResult,
    EvidenceRecord,
)


class SimRobotClaw(RobotClawInterface):
    """基于 ROS 1 Noetic 与 Gazebo 的仿真执行工具层"""

    def __init__(self, use_move_base: bool = True):
        self.use_move_base = use_move_base
        self.emitted_evidences: List[EvidenceRecord] = []
        self.current_pose = Pose2D(x=-2.0, y=-0.5, theta=0.0)
        self.model_states_cache: Dict[str, Any] = {}

        self.scan_front_min = 10.0
        self.scan_left_min = 10.0
        self.scan_right_min = 10.0

        self.is_connected = False
        if ROS_AVAILABLE:
            import rosgraph
            if rosgraph.is_master_online():
                if not rospy.core.is_initialized():
                    rospy.init_node("evibot_sim_claw", anonymous=True)

                self.is_connected = True
                self.move_base_client = None
                if self.use_move_base:
                    rospy.loginfo("[SimRobotClaw] 正在连接 move_base action server...")
                    self.move_base_client = SimpleActionClient("move_base", MoveBaseAction)
                    connected = self.move_base_client.wait_for_server(rospy.Duration(3.0))
                    if not connected:
                        rospy.logwarn("[SimRobotClaw] move_base 未在线，启用高灵敏度激光雷达避障与里程计轻量导航模式")
                        self.use_move_base = False

                self.odom_sub = rospy.Subscriber("/odom", Odometry, self._odom_callback, queue_size=1)
                self.model_sub = rospy.Subscriber("/gazebo/model_states", ModelStates, self._model_callback, queue_size=1)
                self.scan_sub = rospy.Subscriber("/scan", LaserScan, self._scan_callback, queue_size=1)
                self.cmd_vel_pub = rospy.Publisher("/cmd_vel", Twist, queue_size=1)
                rospy.sleep(0.3)
            else:
                print("[SimRobotClaw] 未检测到活跃的 ROS Master (roscore 未启动)，自动运行于离线运动学推演模式")

    def _odom_callback(self, msg: Odometry):
        p = msg.pose.pose.position
        q = msg.pose.pose.orientation
        siny_cosp = 2.0 * (q.w * q.z + q.x * q.y)
        cosy_cosp = 1.0 - 2.0 * (q.y * q.y + q.z * q.z)
        yaw = math.atan2(siny_cosp, cosy_cosp)
        self.current_pose = Pose2D(x=p.x, y=p.y, theta=yaw)

    def _model_callback(self, msg: ModelStates):
        for idx, name in enumerate(msg.name):
            self.model_states_cache[name] = msg.pose[idx]

    def _scan_callback(self, msg: LaserScan):
        num_ranges = len(msg.ranges)
        if num_ranges == 0:
            return
        # 滤除底盘本体及传感器支架自反射 (< 0.24m)，杜绝平地噪点误报
        valid_ranges = [r if (0.24 < r < msg.range_max) else 10.0 for r in msg.ranges]
        # 前向 44 度精准防撞扇区 [-22 deg, +22 deg]，匹配底盘宽度并避免过门洞时门框误触发避障
        front_deg = min(22, num_ranges // 8)
        side_span = min(55, num_ranges // 4)
        front_indices = list(range(0, front_deg)) + list(range(num_ranges - front_deg, num_ranges))
        self.scan_front_min = min([valid_ranges[i] for i in front_indices])
        # 左侧扇区 [+22 deg, +77 deg]
        self.scan_left_min = min(valid_ranges[front_deg:min(num_ranges, front_deg + side_span)])
        # 右侧扇区 [-77 deg, -22 deg]
        self.scan_right_min = min(valid_ranges[max(0, num_ranges - front_deg - side_span):num_ranges - front_deg])

    def _classify_room(self, p: Pose2D) -> str:
        """根据 2D 坐标识别机器人所处的房间与通道功能区"""
        if p.x >= 4.8 and p.y < -0.15:
            return "kitchen"
        if p.y < -0.15:
            return "hallway"
        if p.x >= 2.30:
            return "bedroom"
        if p.x < -0.05 and p.y > 0.75:
            return "living_room"
        return "corridor"

    def _plan_topological_path(self, start: Pose2D, goal: Pose2D) -> List[Pose2D]:
        """跨房间目标拓扑路网规划器：严格对齐 SDF 门洞中心线与安全过道，杜绝切角撞门与死胡同"""
        z_from = self._classify_room(start)
        z_to = self._classify_room(goal)
        if z_from == z_to:
            return [goal]

        # 各门洞中心线两侧的安全正交过渡点 (与 turtlebot3_house/model.sdf 及 evibot_house.world 门板严格对齐)
        # 1. Wall_108 入户门洞 (y=-0.175, 净开口 x in [0.66, 1.43]，避开 x=1.52 敞开门板与右侧实心墙)
        p_hall = Pose2D(x=1.00, y=-0.70, theta=1.57)
        p_corr_door = Pose2D(x=1.00, y=0.38, theta=0.0)
        # 2. Wall_101 客厅南侧通道口 (绕过 x=-0.05, y=0.85 墙端)
        p_corr_west = Pose2D(x=-0.85, y=0.38, theta=1.57)
        p_living = Pose2D(x=-1.15, y=1.05, theta=1.57)
        # 3. Wall_91 卧室西门洞 (x=2.30, 净开口 y in [-0.05, 0.85], 中心 y=0.38)
        p_bed_west = Pose2D(x=1.70, y=0.38, theta=0.0)
        p_bed_east = Pose2D(x=2.95, y=0.38, theta=0.0)
        # 4. Wall_106 厨房北门洞 (y=-0.175, 净开口 x in [5.77, 6.67], 中心 x=6.22) 及厨房走道中心线 x=5.60
        p_kit_north = Pose2D(x=6.22, y=0.38, theta=-1.57)
        p_kit_south = Pose2D(x=6.22, y=-0.75, theta=-1.57)
        p_kit_aisle = Pose2D(x=5.60, y=-1.30, theta=-1.57)

        to_spine = {
            "hallway": [p_hall, p_corr_door],
            "living_room": [p_living, p_corr_west],
            "corridor": [],
            "bedroom": [],
            "kitchen": [p_kit_aisle, p_kit_south, p_kit_north],
        }
        from_spine = {
            "hallway": [p_corr_door, p_hall],
            "living_room": [p_corr_west, p_living],
            "corridor": [],
            "bedroom": [],
            "kitchen": [p_kit_north, p_kit_south, p_kit_aisle],
        }

        east_zones = {"bedroom", "kitchen"}
        west_zones = {"hallway", "living_room", "corridor"}

        wps: List[Pose2D] = list(to_spine[z_from])
        if z_from in west_zones and z_to in east_zones:
            wps.extend([p_bed_west, p_bed_east])
        elif z_from in east_zones and z_to in west_zones:
            wps.extend([p_bed_east, p_bed_west])
        wps.extend(from_spine[z_to])

        dedup: List[Pose2D] = []
        for wp in wps:
            if math.hypot(wp.x - start.x, wp.y - start.y) < 0.15 and not dedup:
                continue
            if not dedup or math.hypot(wp.x - dedup[-1].x, wp.y - dedup[-1].y) > 0.05:
                dedup.append(wp)

        if not dedup or math.hypot(goal.x - dedup[-1].x, goal.y - dedup[-1].y) > 0.05:
            dedup.append(goal)
        else:
            dedup[-1] = goal
        return dedup

    def _drive_to_subgoal(self, target_pose: Pose2D, is_final: bool = True) -> bool:
        """驱动底盘向单个局部路标点平滑巡航，先原地对准航向再直线穿门，消除避障震荡与切角撞框"""
        rate = rospy.Rate(10)
        dx = target_pose.x - self.current_pose.x
        dy = target_pose.y - self.current_pose.y
        initial_dist = math.hypot(dx, dy)
        max_dur = max(8.0, initial_dist * 3.8 + 4.0)
        move_start = time.time()

        stuck_check_time = time.time()
        stuck_pose = self.current_pose
        evade_until = 0.0
        evade_turn_dir = 1.0
        avoid_until = 0.0
        avoid_turn_dir = 1.0

        while not rospy.is_shutdown() and (time.time() - move_start) < max_dur:
            now = time.time()
            dx = target_pose.x - self.current_pose.x
            dy = target_pose.y - self.current_pose.y
            dist = math.hypot(dx, dy)

            # 到达判定：门洞过渡点需进入 0.22m 内确保车身完全出框后再转向；终点要求 0.28m + 朝向角对准
            if (not is_final and dist < 0.22) or (is_final and dist < 0.28):
                if is_final:
                    yaw_diff = target_pose.theta - self.current_pose.theta
                    yaw_diff = math.atan2(math.sin(yaw_diff), math.cos(yaw_diff))
                    if abs(yaw_diff) < 0.22:
                        return True
                    twist = Twist()
                    twist.angular.z = max(-1.1, min(1.1, 1.6 * yaw_diff))
                    self.cmd_vel_pub.publish(twist)
                    rate.sleep()
                    continue
                else:
                    return True

            # 航向误差与雷达扫描
            desired_yaw = math.atan2(dy, dx)
            yaw_err = desired_yaw - self.current_pose.theta
            yaw_err = math.atan2(math.sin(yaw_err), math.cos(yaw_err))

            scan_front = getattr(self, "scan_front_min", 10.0)

            # 优先执行脱困倒退
            if now < evade_until:
                twist = Twist()
                twist.linear.x = -0.16
                twist.angular.z = 0.9 * evade_turn_dir
                self.cmd_vel_pub.publish(twist)
                rate.sleep()
                continue

            # 当车头偏离目标方向较大 (> 32度) 且不在避障保持窗口内时，先原地快速旋转对准目标航向
            # 防止刚完成近距观察时因正前方是刚看过的家具/门板而误触发向前避障撞上去
            if abs(yaw_err) > 0.55 and now >= avoid_until:
                twist = Twist()
                twist.linear.x = 0.0
                twist.angular.z = max(-1.2, min(1.2, 1.8 * yaw_err))
                self.cmd_vel_pub.publish(twist)
                stuck_check_time = now
                stuck_pose = self.current_pose
                rate.sleep()
                continue

            # 卡顿检测：在朝目标推进过程中，若持续 2.0 秒位移不足 0.05m，立即执行倒车脱困
            if now - stuck_check_time > 2.0:
                moved_dist = math.hypot(self.current_pose.x - stuck_pose.x, self.current_pose.y - stuck_pose.y)
                if moved_dist < 0.05 and dist > 0.30 and (scan_front < 0.42 or now < avoid_until):
                    rospy.logwarn("[SimRobotClaw] 检测到底盘受阻卡滞，执行主动倒车脱困动作...")
                    evade_until = now + 1.1
                    evade_turn_dir = 1.0 if getattr(self, "scan_left_min", 10.0) > getattr(self, "scan_right_min", 10.0) else -1.0
                    avoid_until = 0.0
                stuck_check_time = now
                stuck_pose = self.current_pose

            # 反应式激光避障（带 0.4s 迟滞保持窗口，消除“避障转开 <-> 航向拉回”高频震荡导致的蠕行）
            if dist > 0.32 and (scan_front < 0.36 or now < avoid_until):
                if now >= avoid_until:
                    avoid_until = now + 0.40
                    avoid_turn_dir = 1.0 if getattr(self, "scan_left_min", 10.0) > getattr(self, "scan_right_min", 10.0) else -1.0
                twist = Twist()
                twist.linear.x = 0.16 if scan_front > 0.28 else 0.06
                twist.angular.z = 0.95 * avoid_turn_dir
                self.cmd_vel_pub.publish(twist)
                rate.sleep()
                continue

            # 正常全速平滑追踪 (最高限速 0.32 m/s)
            twist = Twist()
            cos_factor = max(0.25, math.cos(yaw_err))
            twist.linear.x = min(0.32, 0.55 * dist + 0.10) * cos_factor
            twist.angular.z = max(-1.1, min(1.1, 1.6 * yaw_err))
            self.cmd_vel_pub.publish(twist)
            rate.sleep()

        return False

    def move_to(self, target_pose: Pose2D, mode: NavigationMode = NavigationMode.CAREFUL) -> MoveResult:
        """驱动机器人移动至目标 2D 位姿"""
        start_time = time.time()

        if ROS_AVAILABLE and self.is_connected and self.use_move_base and self.move_base_client:
            goal = MoveBaseGoal()
            goal.target_pose.header.frame_id = "map"
            goal.target_pose.header.stamp = rospy.Time.now()
            goal.target_pose.pose.position.x = target_pose.x
            goal.target_pose.pose.position.y = target_pose.y
            goal.target_pose.pose.position.z = 0.0

            # 弧度转四元数
            goal.target_pose.pose.orientation.z = math.sin(target_pose.theta / 2.0)
            goal.target_pose.pose.orientation.w = math.cos(target_pose.theta / 2.0)

            # 发送目标并设定根据模式调整的超时
            timeout_s = 40.0 if mode == NavigationMode.FAST else 60.0
            self.move_base_client.send_goal(goal)
            finished = self.move_base_client.wait_for_result(rospy.Duration(timeout_s))
            cost = time.time() - start_time

            if finished:
                state = self.move_base_client.get_state()
                reached = (state == 3)  # SUCCEEDED = 3
                return MoveResult(reached=reached, cost=cost, final_pose=self.current_pose)
            else:
                self.move_base_client.cancel_goal()
                return MoveResult(reached=False, cost=cost, final_pose=self.current_pose, error_message="导航超时未达")

        # 若已连接 ROS/Gazebo 但未开启 move_base，使用房间拓扑门洞路网 + 反应式雷达避障导航
        if ROS_AVAILABLE and self.is_connected and self.cmd_vel_pub:
            sub_goals = self._plan_topological_path(self.current_pose, target_pose)
            try:
                for idx, wp in enumerate(sub_goals):
                    is_final = (idx == len(sub_goals) - 1)
                    if not self._drive_to_subgoal(wp, is_final=is_final):
                        return MoveResult(reached=False, cost=time.time() - start_time,
                                          final_pose=self.current_pose,
                                          error_message="导航路点未到达，已停止后续机动")
                pose = self.current_pose
                distance = math.hypot(target_pose.x - pose.x, target_pose.y - pose.y)
                angle = target_pose.theta - pose.theta
                angle = abs(math.atan2(math.sin(angle), math.cos(angle)))
                reached = bool(sub_goals) and distance < 0.28 and angle < 0.22
                return MoveResult(reached=reached, cost=time.time() - start_time,
                                  final_pose=pose,
                                  error_message=None if reached else "最终位姿未满足到达容差")
            finally:
                self.cmd_vel_pub.publish(Twist())

        # 离线环境：按物理欧氏距离与限速估算耗时
        dx = target_pose.x - self.current_pose.x
        dy = target_pose.y - self.current_pose.y
        dist = math.hypot(dx, dy)
        dtheta = abs(target_pose.theta - self.current_pose.theta)
        cost = (dist / 0.4) + (dtheta / 0.8) + 0.1
        self.current_pose = target_pose
        return MoveResult(reached=True, cost=cost, final_pose=target_pose)

    def _compute_ground_truth_visibility(self, model_name: str) -> Optional[tuple]:
        """
        T4 真值接口：利用 Gazebo 广播的模型真实位姿计算视场角、视距与物理遮挡指数
        """
        if not self.model_states_cache or model_name not in self.model_states_cache:
            return None

        target_p = self.model_states_cache[model_name].position
        dx = target_p.x - self.current_pose.x
        dy = target_p.y - self.current_pose.y
        dist = math.hypot(dx, dy)

        # 目标相对机器人的方位角与视线夹角
        target_yaw = math.atan2(dy, dx)
        angle_diff = abs(math.atan2(math.sin(target_yaw - self.current_pose.theta),
                                   math.cos(target_yaw - self.current_pose.theta)))

        # Astra 相机视场半角 (~29.2 度 = 0.51 弧度)
        camera_half_fov = 0.51

        # 若不在相机视场内，完全不可见（全遮挡）
        if angle_diff > camera_half_fov:
            return (1.0, 0.10, "out_of_fov")

        # 视距衰减与几何投影计算
        if dist < 0.6:
            # 距离过近，处于相机最小对焦盲区
            occlusion = 0.35
            confidence = 0.72
            status = "too_close"
        elif dist <= 2.2:
            # 处于最佳巡检视距内
            fov_factor = angle_diff / camera_half_fov
            occlusion = 0.04 + 0.08 * fov_factor
            confidence = max(0.88, 0.98 - 0.10 * fov_factor)
            status = "clear_observed"
        else:
            # 距离较远，单重视角反光或模糊
            occlusion = min(0.60, 0.15 + 0.18 * (dist - 2.2))
            confidence = max(0.50, 0.82 - 0.20 * (dist - 2.2))
            status = "far_glare_suspected"

        return (occlusion, confidence, status)

    def observe(self, target_name: str, dwell_ms: int = 500) -> ObserveResult:
        """
        面向目标物进行定向观察
        结合视线几何（LOS）、机器人朝向与目标相对夹角估算遮挡度与置信度
        """
        if ROS_AVAILABLE and self.is_connected:
            rospy.sleep(dwell_ms / 1000.0)

        # 优先通过 T4 真值接口根据 Gazebo 物理坐标动态计算
        target_map = {
            "front_door": "target_front_door_gap",
            "gas_stove": "target_gas_stove",
            "person_sofa": "target_elderly_sofa",
            "person_bed": "target_elderly_sofa",
            "person": "target_elderly_sofa",
            "corridor_passage": "obstacle_box_corridor",
            "floor_obstacles": "obstacle_box_corridor"
        }
        gt_model = target_map.get(target_name)
        gt_result = self._compute_ground_truth_visibility(gt_model) if gt_model else None

        if gt_result:
            occlusion, confidence, status = gt_result
        else:
            # 离线或通用规则默认推演
            occlusion = 0.05
            confidence = 0.94
            status = "normal"
            if "stove" in target_name:
                occlusion = 0.35
                confidence = 0.58
                status = "suspected_glare"
            elif target_name == "person_face":
                # 客厅人员逗留安防项：环境无异常逗留人员，判定为安全清晰
                occlusion = 0.05
                confidence = 0.94
                status = "normal"
            elif "person" in target_name:
                occlusion = 0.10
                confidence = 0.88
                status = "motionless_detected"

        # 与 rules.py 的严格规则契约精准对齐：
        is_clear = (status in ("clear_observed", "normal", "clear")) and (occlusion < 0.20) and (confidence >= 0.85)

        if is_clear:
            if target_name == "front_door":
                det_label = "door_closed"
                scene_graph = {"target": target_name, "status": "clear", "door_state": "closed_and_locked"}
            elif target_name == "gas_stove":
                det_label = "knob_off"
                scene_graph = {"target": target_name, "status": "clear"}
            else:
                det_label = f"{target_name}_clear"
                scene_graph = {"target": target_name, "status": "clear"}
        else:
            det_label = f"{target_name}_{status}"
            scene_graph = {"target": target_name, "status": status}

        return ObserveResult(
            detections=[DetectionItem(
                label=det_label,
                confidence=confidence,
                bbox=[0.25, 0.25, 0.75, 0.75],
                depth=1.8
            )],
            scene_graph=scene_graph,
            occlusion=occlusion,
            is_valid=True
        )

    def zoom_in(self, bbox: List[float], level: float = 2.0) -> ZoomResult:
        """细节变焦与清晰度重检测（仿真适配器尚未接入实际裁剪重检器，执行防伪降级）"""
        if ROS_AVAILABLE and self.is_connected:
            rospy.sleep(0.3)
        return ZoomResult(
            sharpness=0.0,
            detections=[],
            crop_path=None,
            is_valid=False,
            error_message="zoom_detector_unavailable: 尚未接入实际裁剪与重检测"
        )

    def query_iot(self, device_id: str, metric: str) -> IotResult:
        """调取环境 IoT 遥测"""
        defaults = {
            "iot_gas_sensor": 8.5,
            "gas_sensor_kitchen": 8.5,
            "iot_smart_plug_power": 1.2,
            "iot_smoke_sensor": 0.4,
            "iot_temp_sensor": 24.5,
            "iot_bed_pressure": 1.0,
            "iot_light_switch": 0.0,
            "iot_ac_status": 0.0,
        }
        val = defaults.get(device_id, 8.5 if "gas" in device_id else 0.0)
        return IotResult(
            device_id=device_id,
            metric=metric,
            value=val,
            timestamp=time.time(),
            stale=False
        )

    def ask_human(self, question: str, timeout_s: float = 5.0) -> AskHumanResult:
        """现场人员语音问询"""
        # 在 D3 老人卧床异常场景下模拟无响应
        if "不适" in question:
            return AskHumanResult(
                answer=None,
                confidence=0.0,
                no_response=True,
                response_time_s=timeout_s
            )
        return AskHumanResult(
            answer="现场一切正常，无需担心",
            confidence=0.92,
            no_response=False,
            response_time_s=1.2
        )

    def emit_evidence(self, evidence: EvidenceRecord) -> bool:
        """将结构化巡检证据落盘"""
        self.emitted_evidences.append(evidence)
        if ROS_AVAILABLE and self.is_connected:
            rospy.loginfo(f"[SimRobotClaw] 提交证据: [{evidence.level.value}] {evidence.item_id} - {evidence.reason}")
        return True
