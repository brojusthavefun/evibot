"""
RobotClaw ROS 2 Humble 真机适配器（轮趣 S100 Plus / RK3588）。

严格继承 `RobotClawInterface` 六大原语契约，与 `src/agent/` 保持零耦合：
- move_to: 经由 `Ros2Transport` 调用 Nav2 `NavigateToPose`，融合激光雷达+深度图安全检查并保证异常停障
- observe: 检验 RGB-D 帧时效性与遮挡深度，委托 `VisionInferenceBackend`（RK3588 NPU）推理；
  检测框贴近画面左/右边缘时，按 Profile 水平 FOV（S100 Plus 58.4°）差速原地转向对中并有界重拍
- zoom_in: 裁剪候选 ROI 并评估清晰度与局部重检，不可用时诚实降级
- query_iot: 委托可插拔 `IotBackend`，未接入网关时返回 `stale=True`
- ask_human: 结合 M260C DOA 方位角先差速转向说话人，再执行 ALSA 问询与超时降级
- emit_evidence: 线程安全追加 JSONL 证据日志并广播 ROS 2 日志
"""

from dataclasses import asdict
import hashlib
import json
import math
from pathlib import Path
import struct
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
import uuid
import zlib

from .backends import (
    AudioInteractionBackend,
    DepthSafetyEstimator,
    IotBackend,
    UnavailableIotBackend,
    VisionInferenceBackend,
)
from .edge_recenter import (
    EdgeRecenterConfig,
    load_edge_recenter_config,
    plan_edge_recenter,
)
from .interface import (
    AskHumanResult,
    DetectionItem,
    EvidenceRecord,
    IotResult,
    MoveResult,
    NavigationMode,
    ObserveResult,
    Pose2D,
    RobotClawInterface,
    ZoomResult,
)
from .m260c_audio import M260CAudioBackend, parse_doa_to_relative_yaw
from .profile_loader import (
    RobotSafetyLimits,
    extract_safety_limits,
    load_capability_profile,
)
from .rknn_vision import RknnVisionBackend
from .ros2_transport import FakeRos2Transport, ROS2_AVAILABLE, RclpyNav2Transport, Ros2Transport
from .voice_inquiry import (
    InquiryScene,
    InspectionVoiceRequest,
    InspectionVoiceResult,
    UnconfiguredVoiceInquiryPort,
    VoiceInquiryPort,
)


# 语音控制器当前唯一可播放的缓存问句。键值必须与控制器 prompts/manifest.json 的 `question` 字段逐字一致
# （help-question.wav sha256 7a3f4d7c…，2026-11-28 真机三轮验证）。接口约定：固定缓存问题之外的文本须增加
# 匹配音频、不能套用旧音频，否则控制器返回 inquiry_question_prompt_unavailable（2026-11-30 demo 入口复现）。
# 因此未显式配置覆盖问句时一律播报该缓存问句；状态机原话保留在审计字段 requested_question 中。
CACHED_INQUIRY_QUESTION = "您好，请问需要帮助吗？"


class VoiceInquiryAudioBackend(AudioInteractionBackend):
    """将队友侧单主控 `VoiceInquiryPort`（含 `LocalVoiceInquiryPort` IPC）适配到 `AudioInteractionBackend`。"""

    def __init__(
        self,
        port: Optional[VoiceInquiryPort] = None,
        *,
        item_id_provider: Optional[Callable[[], str]] = None,
        scene_provider: Optional[Callable[[], Optional[Dict[str, Any]]]] = None,
        prompt_override: Optional[str] = None,
        min_timeout_s: float = 30.0,
        answered_uncalibrated_confidence: float = 0.85,
        reason: str = "inspection_needs_human_confirmation",
        doa_reader: Optional[Callable[[], Optional[float]]] = None,
        mic_zero_offset_deg: float = 0.0,
        doa_deadband_deg: float = 12.0,
    ):
        self.port: VoiceInquiryPort = port or UnconfiguredVoiceInquiryPort()
        self._item_id_provider = item_id_provider
        self._scene_provider = scene_provider
        self.prompt_override = prompt_override
        self.min_timeout_s = float(min_timeout_s)
        self.answered_uncalibrated_confidence = float(answered_uncalibrated_confidence)
        self.reason = reason
        self._doa_reader = doa_reader
        self.mic_zero_offset_deg = float(mic_zero_offset_deg)
        self.doa_deadband_deg = float(doa_deadband_deg)
        self._pending_question: Optional[str] = None
        self.last_inquiry_record: Optional[Dict[str, Any]] = None
        self.last_error: Optional[str] = None

    def is_ready(self) -> bool:
        if isinstance(self.port, UnconfiguredVoiceInquiryPort):
            return False
        status_fn = getattr(self.port, "status", None)
        if callable(status_fn):
            return status_fn() != "unavailable"
        return True

    def get_doa_angle(self) -> Optional[float]:
        if self._doa_reader is None:
            return None
        raw_deg = self._doa_reader()
        if raw_deg is None or not math.isfinite(float(raw_deg)):
            return None
        return parse_doa_to_relative_yaw(
            float(raw_deg),
            mic_zero_offset_deg=self.mic_zero_offset_deg,
            deadband_deg=self.doa_deadband_deg,
        )

    def speak(self, text: str) -> bool:
        # VoiceInquiryPort.inquire 在单次原子 IPC 内完成“先播报再收音”，此处仅暂存本轮问题。
        self._pending_question = text
        return self.is_ready()

    def _build_scene(self) -> Optional[InquiryScene]:
        if self._scene_provider is None:
            return None
        meta = self._scene_provider()
        if not isinstance(meta, dict):
            return None
        rgb_path = meta.get("rgb_path")
        capture_id = meta.get("capture_id")
        timestamp_s = meta.get("timestamp_s")
        if not rgb_path or not capture_id or timestamp_s is None:
            return None
        img_file = Path(rgb_path)
        if not img_file.is_file():
            return None
        digest = _compute_file_sha256(img_file)
        resolved = str(img_file.resolve())
        if not digest or not resolved.startswith("/"):
            return None
        try:
            scene = InquiryScene(
                capture_id=str(capture_id),
                image_path=resolved,
                image_sha256=digest,
                captured_at_s=float(timestamp_s),
            )
            scene.validate()
            return scene
        except ValueError:
            return None

    def listen(self, timeout_s: float) -> Tuple[Optional[str], float, bool, Optional[str]]:
        requested_question = self._pending_question or "请问现场有异常情况吗？"
        self._pending_question = None
        # 控制器只能播放已缓存的固定问句：空白/缺省 override 一律落到缓存问句，避免把状态机原话发成不可播放请求。
        override = (self.prompt_override or "").strip()
        dispatched_question = override or CACHED_INQUIRY_QUESTION
        item_id = (self._item_id_provider() if self._item_id_provider is not None else None) or "inspection_item"
        bounded_timeout = max(1.0, min(120.0, max(float(timeout_s), self.min_timeout_s)))
        scene = self._build_scene()
        req = InspectionVoiceRequest(
            request_id=uuid.uuid4().hex,
            item_id=str(item_id),
            question=dispatched_question,
            timeout_s=bounded_timeout,
            scene=scene,
            reason=self.reason,
        )
        res = self.port.inquire(req)
        res.validate_for(req)

        audit: Dict[str, Any] = {
            "schema_version": "inspection-voice-inquiry-v1",
            "request_id": req.request_id,
            "item_id": req.item_id,
            "requested_question": requested_question,
            "dispatched_question": dispatched_question,
            "timeout_s": bounded_timeout,
            "scene": asdict(scene) if scene is not None else None,
            "status": res.status,
            "help_state": res.help_state,
            "human_transcript": res.human_transcript,
            "transcript_confidence": res.transcript_confidence,
            "audio_path": res.audio_path,
            "audio_sha256": res.audio_sha256,
            "record_path": res.record_path,
            "error_code": res.error_code,
            "inspection_evidence": False,
        }
        self.last_inquiry_record = audit

        if res.status == "no_response":
            self.last_error = None
            return None, 0.0, True, None
        if res.status in ("busy", "cancelled", "error", "not_configured"):
            err = res.error_code or f"voice_{res.status}"
            self.last_error = err
            return None, 0.0, True, err
        if res.status == "uncertain":
            self.last_error = None
            return res.human_transcript, 0.0, False, None

        # status == "answered": 仅保留人类原话与显式求助门控，不把“不需要帮助”直接等同于安全
        if res.help_state == "needs_help":
            self.last_error = None
            return res.human_transcript, 0.0, False, None

        if res.transcript_confidence is not None:
            conf = max(0.0, min(1.0, float(res.transcript_confidence)))
        else:
            conf = self.answered_uncalibrated_confidence
            audit["confidence_source"] = "uncalibrated_answered_floor"
        self.last_error = None
        return res.human_transcript, conf, False, None


def _compute_file_sha256(path_like: Optional[Union[str, Path]]) -> Optional[str]:
    if not path_like:
        return None
    path = Path(path_like)
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_git_commit(repo_root: Optional[Path] = None) -> Optional[str]:
    root = repo_root or Path(__file__).resolve().parents[2]
    head_file = root / ".git" / "HEAD"
    if not head_file.is_file():
        return None
    try:
        head_text = head_file.read_text(encoding="utf-8").strip()
        if head_text.startswith("ref:"):
            ref_path = root / ".git" / head_text.split(":", 1)[1].strip()
            if ref_path.is_file():
                return ref_path.read_text(encoding="utf-8").strip()[:12]
        return head_text[:12] if head_text else None
    except OSError:
        return None


def _encode_rgb_png_bytes(rgb: Any) -> Optional[bytes]:
    try:
        import numpy as np
    except ImportError:
        np = None  # type: ignore[assignment]

    if np is not None:
        arr = np.asarray(rgb)
        if arr.ndim != 3 or arr.shape[2] < 3 or arr.shape[0] <= 0 or arr.shape[1] <= 0:
            return None
        arr = np.ascontiguousarray(arr[:, :, :3], dtype=np.uint8)
        height, width = int(arr.shape[0]), int(arr.shape[1])
        try:
            import cv2

            ok, buf = cv2.imencode(".png", arr[:, :, ::-1])
            if ok:
                return buf.tobytes()
        except ImportError:
            pass
        raw_rows = b"".join(b"\x00" + arr[row].tobytes() for row in range(height))
    else:
        if not isinstance(rgb, (list, tuple)) or not rgb or not rgb[0]:
            return None
        height = len(rgb)
        width = len(rgb[0])
        rows = []
        for row in rgb:
            buf_row = bytearray(b"\x00")
            for px in row:
                buf_row.extend((int(px[0]) & 0xFF, int(px[1]) & 0xFF, int(px[2]) & 0xFF))
            rows.append(bytes(buf_row))
        raw_rows = b"".join(rows)

    def _chunk(tag: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(tag + data) & 0xFFFFFFFF
        return struct.pack("!I", len(data)) + tag + data + struct.pack("!I", crc)

    ihdr = struct.pack("!IIBBBBB", width, height, 8, 2, 0, 0, 0)
    idat = zlib.compress(raw_rows, level=6)
    return b"\x89PNG\r\n\x1a\n" + _chunk(b"IHDR", ihdr) + _chunk(b"IDAT", idat) + _chunk(b"IEND", b"")


def _write_depth_capture(depth: Any, dest_stem: Path) -> Optional[str]:
    if depth is None:
        return None
    try:
        import numpy as np
    except ImportError:
        return None
    arr = np.asarray(depth, dtype=np.float32)
    if arr.ndim != 2 or arr.shape[0] <= 0 or arr.shape[1] <= 0:
        return None
    try:
        import cv2

        mm = np.where(np.isfinite(arr) & (arr > 0.0), np.clip(arr * 1000.0, 0.0, 65535.0), 0.0).astype(
            np.uint16
        )
        depth_png = Path(f"{dest_stem}_depth_mm.png")
        if cv2.imwrite(str(depth_png), mm):
            return str(depth_png)
    except ImportError:
        pass
    depth_npy = Path(f"{dest_stem}_depth_m.npy")
    np.save(str(depth_npy), arr)
    return str(depth_npy)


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
        capture_dir: Optional[Union[str, Path]] = None,
        provenance: Optional[Dict[str, Any]] = None,
        max_frame_age_s: float = 1.5,
        max_rgbd_skew_s: float = 0.5,
        max_scan_age_s: float = 1.5,
        min_lidar_clearance_m: float = 0.36,
        min_emergency_clearance_m: float = 0.26,
        edge_recenter: Optional[Union[EdgeRecenterConfig, Dict[str, Any], bool]] = None,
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
        self.capture_dir = Path(capture_dir) if capture_dir is not None else None
        model_path = getattr(self.vision_backend, "model_path", None)
        base_provenance: Dict[str, Any] = {
            "robot_id": self.limits.robot_id,
            "calibration_status": self.limits.calibration_status,
            "git_commit": _resolve_git_commit(),
            "model_path": str(model_path) if model_path is not None else None,
            "model_sha256": _compute_file_sha256(model_path),
        }
        if isinstance(profile, (str, Path)):
            base_provenance["profile_path"] = str(profile)
            base_provenance["profile_sha256"] = _compute_file_sha256(profile)
        if provenance:
            for key, value in provenance.items():
                base_provenance[key] = value
        self.provenance: Dict[str, Any] = base_provenance
        self.max_frame_age_s = float(max_frame_age_s)
        self.max_rgbd_skew_s = float(max_rgbd_skew_s)
        self.max_scan_age_s = float(max_scan_age_s)
        self.min_lidar_clearance_m = float(min_lidar_clearance_m)
        self.min_emergency_clearance_m = float(min_emergency_clearance_m)
        if isinstance(edge_recenter, EdgeRecenterConfig):
            self.edge_recenter: EdgeRecenterConfig = edge_recenter
        elif isinstance(edge_recenter, dict):
            self.edge_recenter = load_edge_recenter_config(self.profile, overrides=edge_recenter)
        else:
            self.edge_recenter = load_edge_recenter_config(self.profile)
            if isinstance(edge_recenter, bool):
                self.edge_recenter = self.edge_recenter.with_enabled(edge_recenter)
        self._edge_recenter_default_enabled: bool = self.edge_recenter.enabled
        self._sleep_fn = sleep_fn
        self._clock_fn = clock_fn

        self.current_pose: Pose2D = self.transport.get_latest_pose() or Pose2D(0.0, 0.0, 0.0)
        self.emitted_evidences: List[EvidenceRecord] = []
        self._last_target_name: Optional[str] = None
        self._last_move_completed_at: Optional[float] = None
        self._capture_seq: int = 0
        self._last_capture_meta: Optional[Dict[str, Any]] = None
        self._item_captures: List[Dict[str, Any]] = []
        self._active_item_id: Optional[str] = None
        self._item_iot_records: List[Dict[str, Any]] = []
        self._last_voice_inquiry: Optional[Dict[str, Any]] = None
        self._stop_requested = threading.Event()

        self._bind_voice_inquiry_context()

    def _bind_voice_inquiry_context(self) -> None:
        """为构造期或运行期挂载的 VoiceInquiryAudioBackend 绑定项与画面上下文。"""
        if isinstance(self.audio_backend, VoiceInquiryAudioBackend):
            if self.audio_backend._item_id_provider is None:
                self.audio_backend._item_id_provider = (
                    lambda: self._active_item_id or self._last_target_name or "inspection_item"
                )
            if self.audio_backend._scene_provider is None:
                self.audio_backend._scene_provider = lambda: self._last_capture_meta

    def set_active_item(self, item_id: Optional[str]) -> None:
        self._active_item_id = str(item_id) if item_id else None

    def set_edge_recenter_enabled(self, enabled: Optional[bool]) -> None:
        """
        由上层任务编排（L4）按策略开关贴边对中重拍：
        `fixed_glance` 固定路线基线应保持被动单拍；传入 None 恢复 Profile 默认值。
        """
        target = self._edge_recenter_default_enabled if enabled is None else bool(enabled)
        self.edge_recenter = self.edge_recenter.with_enabled(target)

    def request_stop(self) -> None:
        """立即置位停止标志、取消进行中的 Nav2 目标并发布零速。"""
        self._stop_requested.set()
        cancel_fn = getattr(self.transport, "cancel_navigation", None)
        if callable(cancel_fn):
            cancel_fn()
        self.transport.publish_cmd_vel(0.0, 0.0)

    def clear_stop(self) -> None:
        """显式复位停止标志（不会自动重启任何任务）。"""
        self._stop_requested.clear()

    def is_stop_requested(self) -> bool:
        return self._stop_requested.is_set()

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

    def _check_depth_clearance(self, min_clearance_m: Optional[float] = None) -> Optional[str]:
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
        assessment = (
            self.depth_estimator.assess_navigation_clearance(frame.depth, min_clearance_m=min_clearance_m)
            if hasattr(self.depth_estimator, "assess_navigation_clearance")
            else self.depth_estimator.assess(frame.depth)
        )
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
        return self._check_depth_clearance(min_clearance_m=0.42)

    def _check_motion_safety(self, mode: NavigationMode) -> Optional[str]:
        """发车前及导航过程中持续执行的传感安全检查。"""
        if self._stop_requested.is_set():
            return "operator_stop_requested"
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
                    assessment = (
                        self.depth_estimator.assess_navigation_clearance(frame.depth, min_clearance_m=0.36)
                        if hasattr(self.depth_estimator, "assess_navigation_clearance")
                        else self.depth_estimator.assess(frame.depth)
                    )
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
        if self._stop_requested.is_set() or not self.transport.is_ready():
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
                if self._stop_requested.is_set() or not self.transport.is_ready():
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
            self._last_move_completed_at = self._clock_fn()

    @staticmethod
    def _is_front_clearance_block(reason: Optional[str]) -> bool:
        if not reason:
            return False
        core = reason.removeprefix("safety_aborted:")
        return core.startswith(
            ("lidar_front_blocked:", "depth_obstacle_too_close", "depth_corridor_blocked")
        )

    def _recover_front_clearance(self, target_pose: Pose2D, mode: NavigationMode) -> bool:
        """
        巡检模式（FAST）遭遇近距前向阻挡时的有界脱困：
        仅在左右扇区均有安全净空 (>=0.22 m) 时，先低速直退 <=0.28 m，
        若仍未解阻再朝较宽一侧/目标方向原地转向，使传感器与代价地图重规划绕开障碍。
        """
        if mode != NavigationMode.FAST or self._stop_requested.is_set() or not self.transport.is_ready():
            return False
        sectors = self.transport.get_latest_scan_sectors() or {}
        left_min = sectors.get("left_min_m")
        right_min = sectors.get("right_min_m")
        if (
            not isinstance(left_min, (int, float))
            or isinstance(left_min, bool)
            or not math.isfinite(left_min)
            or not isinstance(right_min, (int, float))
            or isinstance(right_min, bool)
            or not math.isfinite(right_min)
        ):
            return False
        if left_min < 0.22 or right_min < 0.22:
            return False

        start_pose = self.transport.get_latest_pose()
        try:
            for _ in range(16):
                if self._stop_requested.is_set() or not self.transport.is_ready():
                    return False
                if self._check_motion_safety(mode) is None:
                    return True
                cur_sectors = self.transport.get_latest_scan_sectors() or {}
                l_now = cur_sectors.get("left_min_m")
                r_now = cur_sectors.get("right_min_m")
                if not isinstance(l_now, (int, float)) or not isinstance(r_now, (int, float)):
                    break
                if l_now < 0.22 or r_now < 0.22:
                    break
                cur_pose = self.transport.get_latest_pose()
                if start_pose is not None and cur_pose is not None:
                    if math.hypot(cur_pose.x - start_pose.x, cur_pose.y - start_pose.y) >= 0.28:
                        break
                self._publish_safe_cmd_vel(-0.07, 0.0)
                self._sleep_fn(0.12)

            if self._check_motion_safety(mode) is None:
                return True

            cur_sectors = self.transport.get_latest_scan_sectors() or {}
            l_now = float(cur_sectors.get("left_min_m") or 0.0)
            r_now = float(cur_sectors.get("right_min_m") or 0.0)
            if min(l_now, r_now) >= 0.24:
                turn_sign = 1.0 if l_now >= r_now else -1.0
                cur_pose = self.transport.get_latest_pose()
                if cur_pose is not None:
                    bearing = math.atan2(target_pose.y - cur_pose.y, target_pose.x - cur_pose.x)
                    err = self._normalize_angle(bearing - cur_pose.theta)
                    if abs(err) > 0.25 and ((err > 0 and l_now >= 0.30) or (err < 0 and r_now >= 0.30)):
                        turn_sign = 1.0 if err > 0 else -1.0
                omega = turn_sign * min(0.5, max(0.20, self.limits.max_angular_speed_radps * 0.5))
                for _ in range(14):
                    if self._stop_requested.is_set() or not self.transport.is_ready():
                        return False
                    if self._check_motion_safety(mode) is None:
                        return True
                    self._publish_safe_cmd_vel(0.0, omega)
                    self._sleep_fn(0.12)
        finally:
            self.transport.publish_cmd_vel(0.0, 0.0)
        return self._check_motion_safety(mode) is None

    def move_to(self, target_pose: Pose2D, mode: NavigationMode = NavigationMode.CAREFUL) -> MoveResult:
        start = self._clock_fn()
        self._sync_pose()

        if self._stop_requested.is_set():
            self.transport.publish_cmd_vel(0.0, 0.0)
            return MoveResult(
                reached=False,
                cost=0.0,
                final_pose=self.current_pose,
                error_message="operator_stop_requested",
            )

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
            if mode == NavigationMode.FAST and self._is_front_clearance_block(blocked_reason):
                if self._recover_front_clearance(target_pose, mode):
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
        reached = False
        error_message: Optional[str] = None
        max_attempts = 2 if mode == NavigationMode.FAST else 1
        try:
            for attempt in range(max_attempts):
                reached, error_message = self.transport.navigate_to_pose(
                    target_pose,
                    timeout_s=timeout_s,
                    safety_check=lambda: self._check_motion_safety(mode),
                )
                if reached or attempt + 1 >= max_attempts:
                    break
                if not self._is_front_clearance_block(error_message):
                    break
                if not self._recover_front_clearance(target_pose, mode):
                    break
        finally:
            self.transport.publish_cmd_vel(0.0, 0.0)
            self._last_move_completed_at = self._clock_fn()

        final_pose = self._sync_pose()
        cost = max(0.0, self._clock_fn() - start)
        return MoveResult(
            reached=bool(reached),
            cost=cost,
            final_pose=final_pose,
            error_message=error_message,
        )

    def _record_capture(
        self,
        target_name: str,
        frame: Any,
        depth_assessment: Any,
        reason: str,
    ) -> Dict[str, Any]:
        self._capture_seq += 1
        ts_str = time.strftime("%Y%m%d_%H%M%S", time.localtime(frame.timestamp_s))
        safe_target = "".join(ch if ch.isalnum() or ch in ("-", "_") else "_" for ch in (target_name or "target"))
        capture_id = f"{safe_target}_{ts_str}_{self._capture_seq:04d}"
        skew_s = (
            round(float(frame.timestamp_s - frame.depth_timestamp_s), 6)
            if frame.depth_timestamp_s is not None
            else None
        )
        depth_aligned = (
            bool(frame.frame_id and frame.depth_frame_id == frame.frame_id)
            if frame.depth_frame_id is not None
            else None
        )
        rgb_path_str: Optional[str] = None
        depth_path_str: Optional[str] = None
        if self.capture_dir is not None:
            self.capture_dir.mkdir(parents=True, exist_ok=True)
            stem = self.capture_dir / capture_id
            png_bytes = _encode_rgb_png_bytes(frame.rgb)
            if png_bytes is not None:
                rgb_file = Path(f"{stem}_rgb.png")
                rgb_file.write_bytes(png_bytes)
                rgb_path_str = str(rgb_file)
            depth_path_str = _write_depth_capture(frame.depth, stem)

        pose = self._sync_pose()
        meta: Dict[str, Any] = {
            "capture_id": capture_id,
            "target": target_name,
            "reason": reason,
            "timestamp_s": float(frame.timestamp_s),
            "depth_timestamp_s": float(frame.depth_timestamp_s) if frame.depth_timestamp_s is not None else None,
            "rgbd_skew_s": skew_s,
            "rgb_frame_id": frame.frame_id,
            "depth_frame_id": frame.depth_frame_id,
            "depth_aligned": depth_aligned,
            "rgb_path": rgb_path_str,
            "depth_path": depth_path_str,
            "pose": asdict(pose),
            "provenance": dict(self.provenance),
        }
        if depth_assessment is not None:
            meta["depth_min_m"] = depth_assessment.min_distance_m
            meta["depth_valid_ratio"] = round(float(depth_assessment.valid_ratio), 4)
            meta["depth_occlusion"] = round(float(depth_assessment.estimated_occlusion), 4)
        self._last_capture_meta = meta
        self._item_captures.append(dict(meta))
        return meta

    def observe(self, target_name: str, dwell_ms: int = 500) -> ObserveResult:
        first = self._observe_once(target_name, dwell_ms, capture_reason="observe")
        if not self.edge_recenter.enabled:
            return first
        return self._recenter_on_edge(target_name, first)

    def _check_rotation_clearance(self) -> Optional[str]:
        """
        原地转向前的安全闭锁：S100 Plus 驱动轮轴靠前、车尾外伸约 0.34 m，原地旋转时车尾扫掠半径
        显著大于半车宽；单线雷达只给出扇区最小距离，因此要求左右扇区均不小于 footprint 回转半径推算的净空，
        雷达缺失/过期一律拒绝转向（不影响已取得的原始观测）。
        """
        if self._stop_requested.is_set():
            return "operator_stop_requested"
        if not self.transport.is_ready():
            return "ros2_transport_disconnected"
        sectors = self.transport.get_latest_scan_sectors()
        if sectors is None:
            return "lidar_scan_unavailable"
        scan_ts = self.transport.get_latest_scan_timestamp()
        if scan_ts is not None:
            if scan_ts <= 0.0 or (self._clock_fn() - scan_ts) > self.max_scan_age_s:
                return "lidar_scan_stale"
        side_need = float(self.edge_recenter.min_side_clearance_m)
        for key, need in (
            ("front_min_m", self.min_emergency_clearance_m),
            ("left_min_m", side_need),
            ("right_min_m", side_need),
        ):
            value = sectors.get(key)
            if (
                value is None
                or not isinstance(value, (int, float))
                or isinstance(value, bool)
                or not math.isfinite(value)
            ):
                return f"lidar_{key[:-2]}_sector_unavailable"
            if value < need:
                return f"rotation_clearance_blocked:{key[:-2]}={value:.2f}m<{need:.2f}m"
        return None

    @staticmethod
    def _detections_summary(detections: List[DetectionItem]) -> List[Dict[str, Any]]:
        return [
            {
                "label": det.label,
                "confidence": round(float(det.confidence), 4),
                "bbox": [round(float(v), 4) for v in det.bbox] if isinstance(det.bbox, (list, tuple)) else det.bbox,
            }
            for det in detections
        ]

    @staticmethod
    def _with_recenter_meta(result: ObserveResult, meta: Dict[str, Any]) -> ObserveResult:
        scene_graph = dict(result.scene_graph or {})
        scene_graph["edge_recenter"] = meta
        result.scene_graph = scene_graph
        return result

    def _recenter_on_edge(self, target_name: str, first: ObserveResult) -> ObserveResult:
        """
        检测框贴近画面左/右边缘时，按水平 FOV 计算偏航角，差速原地转向（vx=0）对中后重拍。

        裁决原则（绝不把“没看全”伪装成“正常”）：
        - 未贴边 / 横跨视场 / 转角低于死区：原样返回首拍，不产生任何运动；
        - 转向被安全闭锁拒绝：底盘未动，返回首拍并标注阻塞原因；
        - 已转动后重拍无效或转向中断：首拍检测框已与当前朝向不对应，返回无效观测并说明原因；
        - 首拍判定异常而对中重拍不再呈现异常：视角间冲突，返回无效观测交由状态机升级取证。
        """
        cfg = self.edge_recenter
        if not first.is_valid or cfg.max_attempts <= 0:
            return first

        frame = self.transport.get_latest_rgbd()
        frame_width = getattr(frame, "width", None) if frame is not None else None
        plan, reason = plan_edge_recenter(first.detections, cfg, frame_width=frame_width)
        if plan is None:
            # 未贴边 / 横跨视场（需后退而非转向）/ 转角低于死区：不产生任何运动，横跨视场保留元信息
            if reason == "target_spans_fov":
                return self._with_recenter_meta(
                    first,
                    {"triggered": False, "reason": reason, "fov_h_deg": cfg.fov_h_deg},
                )
            return first

        meta: Dict[str, Any] = {
            "triggered": True,
            "fov_h_deg": cfg.fov_h_deg,
            "edge_margin_ratio": cfg.edge_margin_ratio,
            "max_attempts": cfg.max_attempts,
            "pre_status": (first.scene_graph or {}).get("status"),
            "pre_detections": self._detections_summary(first.detections),
            "pre_capture_id": ((first.scene_graph or {}).get("capture") or {}).get("capture_id"),
            "attempts": [],
            "outcome": None,
        }
        current = first
        total_yaw = 0.0
        max_total = math.radians(cfg.max_total_yaw_deg)

        for _ in range(cfg.max_attempts):
            if plan is None:
                break
            attempt: Dict[str, Any] = plan.to_dict()
            if abs(total_yaw + plan.yaw_rad) > max_total + 1e-9:
                attempt["status"] = "skipped"
                attempt["reason"] = "total_yaw_budget_exhausted"
                meta["attempts"].append(attempt)
                meta["outcome"] = meta["outcome"] or "total_yaw_budget_exhausted"
                break

            blocked = self._check_rotation_clearance()
            if blocked is not None:
                attempt["status"] = "blocked"
                attempt["reason"] = blocked
                meta["attempts"].append(attempt)
                if current is first:
                    meta["outcome"] = f"rotation_blocked:{blocked}"
                    self.transport.log_warn(
                        f"[Ros2RobotClaw] 贴边对中转向被拒绝（{blocked}），保留首拍并标注未对中"
                    )
                    return self._with_recenter_meta(first, meta)
                meta["outcome"] = f"partial_recentered_then_blocked:{blocked}"
                break

            pose_before = self.transport.get_latest_pose()
            self.transport.log_info(
                f"[Ros2RobotClaw] {target_name} 检测框贴{plan.edge}边 (u={plan.center_u:.2f})，"
                f"按 FOV {cfg.fov_h_deg:.1f}° 原地转向 {math.degrees(plan.yaw_rad):+.1f}° 对中重拍"
            )
            rotated = self._rotate_in_place(plan.yaw_rad)
            pose_after = self.transport.get_latest_pose()
            total_yaw += plan.yaw_rad
            if pose_before is not None and pose_after is not None:
                attempt["achieved_yaw_deg"] = round(
                    math.degrees(self._normalize_angle(pose_after.theta - pose_before.theta)), 2
                )
            else:
                attempt["achieved_yaw_deg"] = None

            if not rotated:
                err = "operator_stop_requested" if self._stop_requested.is_set() else "edge_recenter_rotation_aborted"
                attempt["status"] = "rotation_aborted"
                attempt["reason"] = err
                meta["attempts"].append(attempt)
                meta["outcome"] = err
                return self._with_recenter_meta(
                    ObserveResult(
                        detections=[],
                        scene_graph={"target": target_name, "status": "edge_recenter_rotation_aborted"},
                        occlusion=1.0,
                        raw_frame_id=current.raw_frame_id,
                        is_valid=False,
                        error_message=err,
                    ),
                    meta,
                )

            recaptured = self._observe_once(target_name, cfg.settle_ms, capture_reason="observe_edge_recenter")
            attempt["status"] = "recaptured" if recaptured.is_valid else "recapture_invalid"
            attempt["post_status"] = (recaptured.scene_graph or {}).get("status")
            attempt["post_capture_id"] = ((recaptured.scene_graph or {}).get("capture") or {}).get("capture_id")
            attempt["post_detections"] = self._detections_summary(recaptured.detections)
            if recaptured.error_message:
                attempt["post_error"] = recaptured.error_message
            meta["attempts"].append(attempt)
            current = recaptured
            if not recaptured.is_valid:
                meta["outcome"] = f"recapture_invalid:{recaptured.error_message}"
                return self._with_recenter_meta(recaptured, meta)
            meta["outcome"] = "recentered"

            next_frame = self.transport.get_latest_rgbd()
            plan, _ = plan_edge_recenter(
                current.detections,
                cfg,
                frame_width=getattr(next_frame, "width", None) if next_frame is not None else None,
            )

        meta["total_commanded_yaw_deg"] = round(math.degrees(total_yaw), 2)
        if current is first:
            return self._with_recenter_meta(first, meta)

        final_plan, final_reason = plan_edge_recenter(
            current.detections,
            cfg,
            frame_width=getattr(self.transport.get_latest_rgbd(), "width", None),
        )
        meta["still_edge_truncated"] = final_plan is not None
        meta["final_reason"] = final_reason

        pre_status = meta["pre_status"]
        post_status = (current.scene_graph or {}).get("status")
        if pre_status == "anomaly_detected" and post_status != "anomaly_detected":
            meta["outcome"] = "view_inconsistent_after_recenter"
            self.transport.log_warn(
                f"[Ros2RobotClaw] {target_name} 首拍异常但对中重拍为 {post_status}，视角冲突，标记观测无效以触发升级取证"
            )
            return self._with_recenter_meta(
                ObserveResult(
                    detections=[],
                    scene_graph={**(current.scene_graph or {}), "status": "edge_recenter_view_inconsistent"},
                    occlusion=1.0,
                    raw_frame_id=current.raw_frame_id,
                    is_valid=False,
                    error_message="edge_recenter_view_inconsistent",
                ),
                meta,
            )
        return self._with_recenter_meta(current, meta)

    def _observe_once(self, target_name: str, dwell_ms: int, capture_reason: str = "observe") -> ObserveResult:
        self._last_target_name = target_name
        if self._stop_requested.is_set():
            return ObserveResult(
                detections=[],
                scene_graph={"target": target_name, "status": "operator_stop_requested"},
                occlusion=1.0,
                is_valid=False,
                error_message="operator_stop_requested",
            )
        if dwell_ms > 0:
            self._sleep_fn(dwell_ms / 1000.0)
        if self._stop_requested.is_set():
            return ObserveResult(
                detections=[],
                scene_graph={"target": target_name, "status": "operator_stop_requested"},
                occlusion=1.0,
                is_valid=False,
                error_message="operator_stop_requested",
            )

        if not self.transport.is_ready():
            return ObserveResult(
                detections=[],
                scene_graph={"target": target_name, "status": "transport_disconnected"},
                occlusion=1.0,
                is_valid=False,
                error_message="ros2_transport_disconnected",
            )

        frame = self.transport.get_latest_rgbd()
        if self._last_move_completed_at is not None:
            for _ in range(10):
                if frame is not None and frame.timestamp_s >= self._last_move_completed_at:
                    break
                self._sleep_fn(0.05)
                frame = self.transport.get_latest_rgbd()

        if frame is None:
            return ObserveResult(
                detections=[],
                scene_graph={"target": target_name, "status": "camera_unavailable"},
                occlusion=1.0,
                is_valid=False,
                error_message="camera_frame_unavailable",
            )

        if self._last_move_completed_at is not None and frame.timestamp_s < self._last_move_completed_at:
            return ObserveResult(
                detections=[],
                scene_graph={"target": target_name, "status": "camera_not_fresh"},
                occlusion=1.0,
                raw_frame_id=frame.frame_id,
                is_valid=False,
                error_message="camera_frame_not_fresh",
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
        depth_assessment = None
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
            depth_align_required = bool((self.profile.get("camera") or {}).get("depth_align_required", False))
            if (
                depth_align_required
                and frame.depth_frame_id
                and frame.frame_id
                and frame.depth_frame_id != frame.frame_id
            ):
                return ObserveResult(
                    detections=[],
                    scene_graph={"target": target_name, "status": "rgbd_misaligned"},
                    occlusion=1.0,
                    raw_frame_id=frame.frame_id,
                    is_valid=False,
                    error_message="rgbd_frame_misaligned",
                )
            depth_assessment = self.depth_estimator.assess(frame.depth)
            depth_occlusion = depth_assessment.estimated_occlusion

        capture_meta = self._record_capture(target_name, frame, depth_assessment, reason=capture_reason)

        if not self._ensure_vision_ready():
            scene_graph: Dict[str, Any] = {"target": target_name, "status": "vision_backend_unavailable"}
            if self.capture_dir is not None:
                scene_graph["capture"] = capture_meta
            return ObserveResult(
                detections=[],
                scene_graph=scene_graph,
                occlusion=depth_occlusion if depth_occlusion is not None else 1.0,
                raw_frame_id=frame.frame_id,
                is_valid=False,
                error_message="vision_backend_unavailable",
            )

        output = self.vision_backend.detect(frame, target_name)
        if not output.is_valid:
            scene_graph = dict(output.scene_graph or {"target": target_name, "status": "vision_invalid"})
            if self.capture_dir is not None:
                scene_graph["capture"] = capture_meta
            return ObserveResult(
                detections=[],
                scene_graph=scene_graph,
                occlusion=1.0,
                raw_frame_id=frame.frame_id,
                is_valid=False,
                error_message=output.error_message or "vision_detection_invalid",
            )

        occ_candidates = [v for v in (output.occlusion, depth_occlusion) if v is not None]
        occlusion = max(0.0, min(1.0, max(occ_candidates) if occ_candidates else 0.0))
        scene_graph = dict(output.scene_graph)
        if self.capture_dir is not None:
            scene_graph["capture"] = capture_meta
        return ObserveResult(
            detections=output.detections,
            scene_graph=scene_graph,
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

        if self._stop_requested.is_set():
            return ZoomResult(
                sharpness=0.0,
                detections=[],
                crop_path=None,
                is_valid=False,
                error_message="operator_stop_requested",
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
        res = self.iot_backend.query(device_id, metric)
        self._item_iot_records.append(
            {
                "device_id": res.device_id,
                "metric": res.metric,
                "value": res.value,
                "timestamp": res.timestamp,
                "stale": res.stale,
                "error_message": res.error_message,
                "simulated": bool(getattr(self.iot_backend, "is_simulated", False)),
            }
        )
        return res

    def ask_human(self, question: str, timeout_s: float = 5.0) -> AskHumanResult:
        start = self._clock_fn()

        if self._stop_requested.is_set():
            return AskHumanResult(
                answer=None,
                confidence=0.0,
                no_response=True,
                response_time_s=0.0,
                error_message="operator_stop_requested",
            )

        self._bind_voice_inquiry_context()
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

        if self._stop_requested.is_set():
            return AskHumanResult(
                answer=None,
                confidence=0.0,
                no_response=True,
                response_time_s=max(0.0, self._clock_fn() - start),
                error_message="operator_stop_requested",
            )

        self.audio_backend.speak(question)
        answer, confidence, no_response, err = self.audio_backend.listen(timeout_s)
        inquiry_record = getattr(self.audio_backend, "last_inquiry_record", None)
        if isinstance(inquiry_record, dict):
            self._last_voice_inquiry = dict(inquiry_record)
        elapsed = max(0.0, self._clock_fn() - start)
        return AskHumanResult(
            answer=answer,
            confidence=max(0.0, min(1.0, float(confidence))),
            no_response=bool(no_response),
            response_time_s=elapsed,
            error_message=err,
        )

    def emit_evidence(self, evidence: EvidenceRecord) -> bool:
        if evidence.details is None:
            evidence.details = {}
        evidence.details.setdefault("provenance", dict(self.provenance))
        if self._last_capture_meta is not None:
            evidence.details.setdefault("capture", dict(self._last_capture_meta))
        if self._item_captures:
            evidence.details.setdefault("captures", [dict(c) for c in self._item_captures])
        if self._item_iot_records:
            evidence.details.setdefault("iot_queries", [dict(r) for r in self._item_iot_records])
            if any(r.get("simulated") for r in self._item_iot_records):
                evidence.details.setdefault("iot_simulated", True)
        if self._last_voice_inquiry is not None:
            evidence.details.setdefault("voice_inquiry", dict(self._last_voice_inquiry))
        self._last_capture_meta = None
        self._item_captures = []
        self._item_iot_records = []
        self._last_voice_inquiry = None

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
