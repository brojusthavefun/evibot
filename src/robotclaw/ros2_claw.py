"""
RobotClaw ROS 2 Humble 真机适配器（轮趣 S100 Plus / RK3588）。

严格继承 `RobotClawInterface` 六大原语契约，与 `src/agent/` 保持零耦合：
- move_to: 经由 `Ros2Transport` 调用 Nav2 `NavigateToPose`，融合激光雷达+深度图安全检查并保证异常停障
- observe: 检验 RGB-D 帧时效性与遮挡深度，委托 `VisionInferenceBackend`（RK3588 NPU）推理
- zoom_in: 裁剪候选 ROI 并评估清晰度与局部重检，不可用时诚实降级
- query_iot: 委托可插拔 `IotBackend`，未接入网关时返回 `stale=True`
- ask_human: 结合 M260C DOA 方位角先差速转向说话人，再执行 ALSA 问询与超时降级
- emit_evidence: 线程安全追加 JSONL 证据日志并广播 ROS 2 日志
"""

from dataclasses import asdict
import json
import math
from pathlib import Path
import time
from typing import Any, Callable, Dict, List, Optional, Union

from .backends import (
    AudioInteractionBackend,
    DepthSafetyEstimator,
    IotBackend,
    UnavailableIotBackend,
    VisionInferenceBackend,
)
from .interface import (
    AskHumanResult,
    EvidenceRecord,
    IotResult,
    MoveResult,
    NavigationMode,
    ObserveResult,
    Pose2D,
    RobotClawInterface,
    ZoomResult,
)
from .m260c_audio import M260CAudioBackend
from .profile_loader import (
    RobotSafetyLimits,
    extract_safety_limits,
    load_capability_profile,
)
from .rknn_vision import RknnVisionBackend
from .ros2_transport import FakeRos2Transport, ROS2_AVAILABLE, RclpyNav2Transport, Ros2Transport


class Ros2RobotClaw(RobotClawInterface):
    """基于 ROS 2 Humble + Nav2 + 可插拔端侧后端的真机执行工具层。"""

    def __init__(
        self,
        profile: Optional[Union[Dict[str, Any], str, Path]] = None,
        transport: Optional[Ros2Transport] = None,
        vision_backend: Optional[VisionInferenceBackend] = None,
        audio_backend: Optional[AudioInteractionBackend] = None,
        iot_backend: Optional[IotBackend] = None,
        depth_estimator: Optional[DepthSafetyEstimator] = None,
        evidence_log_path: Optional[Union[str, Path]] = None,
        max_frame_age_s: float = 1.5,
        max_rgbd_skew_s: float = 0.5,
        max_scan_age_s: float = 1.5,
        min_lidar_clearance_m: float = 0.36,
        min_emergency_clearance_m: float = 0.28,
        auto_connect: bool = False,
        sleep_fn: Callable[[float], None] = time.sleep,
        clock_fn: Callable[[], float] = time.time,
    ):
        if isinstance(profile, dict):
            self.profile = profile
        else:
            self.profile = load_capability_profile(profile)
        self.limits: RobotSafetyLimits = extract_safety_limits(self.profile)

        if transport is not None:
            self.transport = transport
        else:
            self.transport = RclpyNav2Transport(
                topics=self.limits.ros2_topics,
                self_filter_radius_m=self.limits.lidar_self_filter_radius_m,
            )
            if auto_connect and ROS2_AVAILABLE:
                self.transport.connect()

        self.vision_backend: VisionInferenceBackend = vision_backend or RknnVisionBackend()
        alsa_device = (self.profile.get("audio") or {}).get("alsa_device")
        self.audio_backend: AudioInteractionBackend = audio_backend or M260CAudioBackend(
            alsa_device=alsa_device
        )
        self.iot_backend: IotBackend = iot_backend or UnavailableIotBackend()
        self.depth_estimator = depth_estimator or DepthSafetyEstimator(
            min_range_m=self.limits.camera_min_range_m,
            max_range_m=self.limits.camera_max_range_m,
        )

        self.evidence_log_path = Path(evidence_log_path) if evidence_log_path is not None else None
        self.max_frame_age_s = float(max_frame_age_s)
        self.max_rgbd_skew_s = float(max_rgbd_skew_s)
        self.max_scan_age_s = float(max_scan_age_s)
        self.min_lidar_clearance_m = float(min_lidar_clearance_m)
        self.min_emergency_clearance_m = float(min_emergency_clearance_m)
        self._sleep_fn = sleep_fn
        self._clock_fn = clock_fn

        self.current_pose: Pose2D = self.transport.get_latest_pose() or Pose2D(0.0, 0.0, 0.0)
        self.emitted_evidences: List[EvidenceRecord] = []
        self._last_target_name: Optional[str] = None

    def _ensure_vision_ready(self) -> bool:
        if self.vision_backend.is_ready():
            return True
        if hasattr(self.vision_backend, "initialize"):
            self.vision_backend.initialize()
        return self.vision_backend.is_ready()

    def _sync_pose(self) -> Pose2D:
        latest = self.transport.get_latest_pose()
        if latest is not None:
            self.current_pose = latest
        return self.current_pose

    def get_battery_status(self) -> Dict[str, Any]:
        """返回底层驱动上报的真实电压读数，不虚构 SOC 百分比。"""
        voltage = self.transport.get_battery_voltage()
        warn_v = self.limits.low_voltage_warn_v
        low_voltage = (
            bool(voltage < warn_v)
            if (voltage is not None and warn_v is not None)
            else None
        )
        return {
            "voltage_v": voltage,
            "low_voltage_warn_v": warn_v,
            "low_voltage": low_voltage,
        }

    def _check_scan_clearance(self, min_clearance_m: float) -> Optional[str]:
        sectors = self.transport.get_latest_scan_sectors()
        if sectors is None:
            return "lidar_scan_unavailable"
        scan_ts = self.transport.get_latest_scan_timestamp()
        if scan_ts is not None:
            now = self._clock_fn()
            if scan_ts <= 0.0 or (now - scan_ts) > self.max_scan_age_s:
                return "lidar_scan_stale"
        front_min = sectors.get("front_min_m")
        if (
            front_min is None
            or not isinstance(front_min, (int, float))
            or isinstance(front_min, bool)
            or not math.isfinite(front_min)
        ):
            return "lidar_front_sector_unavailable"
        if front_min < min_clearance_m:
            return f"lidar_front_blocked:{front_min:.2f}m"
        return None

    def _check_depth_clearance(self) -> Optional[str]:
        if self.limits.lidar_can_detect_3d:
            return None
        frame = self.transport.get_latest_rgbd()
        if frame is None:
            return "depth_frame_unavailable"
        now = self._clock_fn()
        if frame.depth_timestamp_s is not None:
            if frame.depth_timestamp_s <= 0.0 or (now - frame.depth_timestamp_s) > self.max_frame_age_s:
                return "depth_frame_stale"
            if frame.timestamp_s > 0.0 and abs(frame.timestamp_s - frame.depth_timestamp_s) > self.max_rgbd_skew_s:
                return "rgbd_timestamp_skew"
        if frame.depth is None:
            return "depth_frame_unavailable"
        if frame.timestamp_s <= 0.0 or (now - frame.timestamp_s) > self.max_frame_age_s:
            return "depth_frame_stale"
        assessment = self.depth_estimator.assess(frame.depth)
        if not assessment.safe_for_approach:
            return assessment.reason or "depth_obstacle_too_close"
        if assessment.min_distance_m is None:
            return assessment.reason or "depth_unavailable"
        return None

    def _check_approach_clearance(self) -> Optional[str]:
        """在抵近模式下综合检查 M10P/N10P 单线雷达扇区与 Astra 深度近场净空（缺失/过期一律安全闭锁）。"""
        scan_err = self._check_scan_clearance(self.min_lidar_clearance_m)
        if scan_err is not None:
            return scan_err
        return self._check_depth_clearance()

    def _check_motion_safety(self, mode: NavigationMode) -> Optional[str]:
        """发车前及导航过程中持续执行的传感安全检查。"""
        if not self.transport.is_ready():
            return "ros2_transport_disconnected"
        if mode == NavigationMode.CAREFUL:
            return self._check_approach_clearance()
        scan_err = self._check_scan_clearance(self.min_emergency_clearance_m)
        if scan_err is not None:
            return scan_err
        if not self.limits.lidar_can_detect_3d:
            frame = self.transport.get_latest_rgbd()
            if frame is not None and frame.depth is not None:
                now = self._clock_fn()
                depth_fresh = (now - (frame.depth_timestamp_s or frame.timestamp_s)) <= self.max_frame_age_s
                if depth_fresh:
                    assessment = self.depth_estimator.assess(frame.depth)
                    if not assessment.safe_for_approach:
                        return assessment.reason or "depth_obstacle_too_close"
        return None

    @staticmethod
    def _normalize_angle(angle_rad: float) -> float:
        return (float(angle_rad) + math.pi) % (2.0 * math.pi) - math.pi

    def _publish_safe_cmd_vel(self, linear_x: float, angular_z: float) -> None:
        max_v = max(0.0, float(self.limits.patrol_speed_limit_mps))
        max_w = max(0.0, float(self.limits.max_angular_speed_radps))
        safe_v = max(-max_v, min(max_v, float(linear_x)))
        safe_w = max(-max_w, min(max_w, float(angular_z)))
        self.transport.publish_cmd_vel(safe_v, safe_w)

    def _rotate_in_place(self, delta_yaw_rad: float) -> bool:
        """
        针对 `pan_tilt: none` 差速底盘执行安全原地转向 (vx=0, vy=0)。
        支持基于实时 Pose 的闭环截止，并在无实时位姿更新时回退至受控时间步长；
        结束或异常时必定发布零速停稳。
        """
        if abs(delta_yaw_rad) < 1e-3:
            return True
        if not self.transport.is_ready():
            return False

        angular_speed = min(0.6, max(0.15, self.limits.max_angular_speed_radps * 0.6))
        signed_omega = math.copysign(angular_speed, delta_yaw_rad)
        total_duration = min(4.0, abs(delta_yaw_rad) / angular_speed)
        steps = max(1, int(math.ceil(total_duration / 0.1)))
        dt = total_duration / steps
        start_pose = self.transport.get_latest_pose()
        target_yaw = (
            self._normalize_angle(start_pose.theta + delta_yaw_rad)
            if start_pose is not None
            else None
        )
        try:
            for _ in range(steps):
                if not self.transport.is_ready():
                    return False
                self._publish_safe_cmd_vel(0.0, signed_omega)
                self._sleep_fn(dt)
                if target_yaw is not None and start_pose is not None:
                    cur_pose = self.transport.get_latest_pose()
                    if cur_pose is not None and abs(cur_pose.theta - start_pose.theta) > 1e-4:
                        if abs(self._normalize_angle(target_yaw - cur_pose.theta)) <= 0.05:
                            break
            return True
        finally:
            self.transport.publish_cmd_vel(0.0, 0.0)

    def move_to(self, target_pose: Pose2D, mode: NavigationMode = NavigationMode.CAREFUL) -> MoveResult:
        start = self._clock_fn()
        self._sync_pose()

        if not self.transport.is_ready():
            return MoveResult(
                reached=False,
                cost=0.0,
                final_pose=self.current_pose,
                error_message="ros2_transport_disconnected",
            )

        speed_limit = (
            self.limits.careful_speed_limit_mps
            if mode == NavigationMode.CAREFUL
            else self.limits.patrol_speed_limit_mps
        )
        self.transport.publish_speed_limit(speed_limit)

        blocked_reason = self._check_motion_safety(mode)
        if blocked_reason is not None:
            self.transport.publish_cmd_vel(0.0, 0.0)
            return MoveResult(
                reached=False,
                cost=max(0.0, self._clock_fn() - start),
                final_pose=self.current_pose,
                error_message=blocked_reason,
            )

        timeout_s = 45.0 if mode == NavigationMode.FAST else 60.0
        try:
            reached, error_message = self.transport.navigate_to_pose(
                target_pose,
                timeout_s=timeout_s,
                safety_check=lambda: self._check_motion_safety(mode),
            )
        finally:
            self.transport.publish_cmd_vel(0.0, 0.0)

        final_pose = self._sync_pose()
        cost = max(0.0, self._clock_fn() - start)
        return MoveResult(
            reached=bool(reached),
            cost=cost,
            final_pose=final_pose,
            error_message=error_message,
        )

    def observe(self, target_name: str, dwell_ms: int = 500) -> ObserveResult:
        self._last_target_name = target_name
        if dwell_ms > 0:
            self._sleep_fn(dwell_ms / 1000.0)

        if not self.transport.is_ready():
            return ObserveResult(
                detections=[],
                scene_graph={"target": target_name, "status": "transport_disconnected"},
                occlusion=1.0,
                is_valid=False,
                error_message="ros2_transport_disconnected",
            )

        frame = self.transport.get_latest_rgbd()
        if frame is None:
            return ObserveResult(
                detections=[],
                scene_graph={"target": target_name, "status": "camera_unavailable"},
                occlusion=1.0,
                is_valid=False,
                error_message="camera_frame_unavailable",
            )

        now = self._clock_fn()
        age_s = now - frame.timestamp_s
        if frame.timestamp_s <= 0.0 or age_s > self.max_frame_age_s:
            return ObserveResult(
                detections=[],
                scene_graph={"target": target_name, "status": "camera_stale"},
                occlusion=1.0,
                raw_frame_id=frame.frame_id,
                is_valid=False,
                error_message="camera_frame_stale",
            )

        depth_occlusion = None
        if frame.depth is not None:
            if frame.depth_timestamp_s is not None:
                if frame.depth_timestamp_s <= 0.0 or (now - frame.depth_timestamp_s) > self.max_frame_age_s:
                    return ObserveResult(
                        detections=[],
                        scene_graph={"target": target_name, "status": "depth_stale"},
                        occlusion=1.0,
                        raw_frame_id=frame.frame_id,
                        is_valid=False,
                        error_message="camera_depth_stale",
                    )
                if abs(frame.timestamp_s - frame.depth_timestamp_s) > self.max_rgbd_skew_s:
                    return ObserveResult(
                        detections=[],
                        scene_graph={"target": target_name, "status": "rgbd_skewed"},
                        occlusion=1.0,
                        raw_frame_id=frame.frame_id,
                        is_valid=False,
                        error_message="rgbd_timestamp_skew",
                    )
            assessment = self.depth_estimator.assess(frame.depth)
            depth_occlusion = assessment.estimated_occlusion

        if not self._ensure_vision_ready():
            return ObserveResult(
                detections=[],
                scene_graph={"target": target_name, "status": "vision_backend_unavailable"},
                occlusion=depth_occlusion if depth_occlusion is not None else 1.0,
                raw_frame_id=frame.frame_id,
                is_valid=False,
                error_message="vision_backend_unavailable",
            )

        output = self.vision_backend.detect(frame, target_name)
        if not output.is_valid:
            return ObserveResult(
                detections=[],
                scene_graph=output.scene_graph or {"target": target_name, "status": "vision_invalid"},
                occlusion=1.0,
                raw_frame_id=frame.frame_id,
                is_valid=False,
                error_message=output.error_message or "vision_detection_invalid",
            )

        occ_candidates = [v for v in (output.occlusion, depth_occlusion) if v is not None]
        occlusion = max(0.0, min(1.0, max(occ_candidates) if occ_candidates else 0.0))
        return ObserveResult(
            detections=output.detections,
            scene_graph=output.scene_graph,
            occlusion=occlusion,
            raw_frame_id=frame.frame_id,
            is_valid=True,
            error_message=output.error_message,
        )

    def zoom_in(self, bbox: List[float], level: float = 2.0) -> ZoomResult:
        if (
            not isinstance(bbox, (list, tuple))
            or len(bbox) != 4
            or any(not isinstance(v, (int, float)) or isinstance(v, bool) or not math.isfinite(v) for v in bbox)
            or not (0.0 <= bbox[0] < bbox[2] <= 1.0 and 0.0 <= bbox[1] < bbox[3] <= 1.0)
        ):
            return ZoomResult(
                sharpness=0.0,
                detections=[],
                crop_path=None,
                is_valid=False,
                error_message="invalid_zoom_bbox",
            )

        if not self.transport.is_ready():
            return ZoomResult(
                sharpness=0.0,
                detections=[],
                crop_path=None,
                is_valid=False,
                error_message="ros2_transport_disconnected",
            )

        frame = self.transport.get_latest_rgbd()
        if frame is None or (self._clock_fn() - frame.timestamp_s) > self.max_frame_age_s:
            return ZoomResult(
                sharpness=0.0,
                detections=[],
                crop_path=None,
                is_valid=False,
                error_message="camera_frame_unavailable_or_stale",
            )

        if not self._ensure_vision_ready():
            return ZoomResult(
                sharpness=0.0,
                detections=[],
                crop_path=None,
                is_valid=False,
                error_message="zoom_backend_unavailable",
            )

        sharpness, detections, err = self.vision_backend.detect_roi(
            frame,
            bbox,
            target_name=self._last_target_name,
            zoom_level=level,
        )
        is_valid = (err is None) and (sharpness > 0.0) and bool(detections)
        return ZoomResult(
            sharpness=max(0.0, min(1.0, float(sharpness))),
            detections=detections if is_valid else [],
            crop_path=None,
            is_valid=is_valid,
            error_message=err,
        )

    def query_iot(self, device_id: str, metric: str) -> IotResult:
        return self.iot_backend.query(device_id, metric)

    def ask_human(self, question: str, timeout_s: float = 5.0) -> AskHumanResult:
        start = self._clock_fn()

        if not self.audio_backend.is_ready():
            return AskHumanResult(
                answer=None,
                confidence=0.0,
                no_response=True,
                response_time_s=max(0.0, self._clock_fn() - start),
                error_message="audio_backend_unavailable",
            )

        # 若 M260C 6 麦提供有效 DOA 方位角，先差速原地转向面向说话人
        doa_yaw = self.audio_backend.get_doa_angle()
        if doa_yaw is not None and abs(doa_yaw) > 1e-3 and self.transport.is_ready():
            self._rotate_in_place(doa_yaw)

        self.audio_backend.speak(question)
        answer, confidence, no_response, err = self.audio_backend.listen(timeout_s)
        elapsed = max(0.0, self._clock_fn() - start)
        return AskHumanResult(
            answer=answer,
            confidence=max(0.0, min(1.0, float(confidence))),
            no_response=bool(no_response),
            response_time_s=elapsed,
            error_message=err,
        )

    def emit_evidence(self, evidence: EvidenceRecord) -> bool:
        if self.evidence_log_path is not None:
            try:
                payload = json.dumps(asdict(evidence), ensure_ascii=False, allow_nan=False)
                self.evidence_log_path.parent.mkdir(parents=True, exist_ok=True)
                with self.evidence_log_path.open("a", encoding="utf-8") as stream:
                    stream.write(payload + "\n")
            except (OSError, TypeError, ValueError) as exc:
                self.transport.log_warn(f"[Ros2RobotClaw] 证据落盘失败: {exc}")
                return False

        self.emitted_evidences.append(evidence)
        self.transport.log_info(
            f"[Ros2RobotClaw] 提交证据: [{evidence.level.value}] {evidence.item_id} - {evidence.reason}"
        )
        return True

    def close(self) -> None:
        if hasattr(self.vision_backend, "close"):
            self.vision_backend.close()
        self.transport.close()
