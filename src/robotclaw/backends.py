"""
RobotClaw 可插拔多模态后端接口骨架（纯 Python，无 ROS/RKNN/ALSA 强依赖）。

定义视觉端侧推理、Astra 深度安全评估、M260C 音频交互与 IoT 遥测的标准抽象，
确保 Ros2RobotClaw 可在宿主机离线单测与虚拟机/实机后端之间无缝切换。
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
import math
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

from .interface import DetectionItem, IotResult


@dataclass
class RgbdFrame:
    """对齐时间戳的 RGB-D 传感器帧快照。"""

    rgb: Any
    depth: Any = None
    width: int = 640
    height: int = 480
    timestamp_s: float = 0.0
    frame_id: Optional[str] = None
    encoding: str = "rgb8"
    depth_timestamp_s: Optional[float] = None
    depth_frame_id: Optional[str] = None


@dataclass
class VisionOutput:
    """视觉后端推理标准化输出。"""

    detections: List[DetectionItem]
    scene_graph: Dict[str, Any] = field(default_factory=dict)
    occlusion: Optional[float] = None
    is_valid: bool = True
    error_message: Optional[str] = None


@dataclass(frozen=True)
class DepthAssessment:
    """基于 Orbbec Astra (0.6–4.0 m) 深度图的近距避障与遮挡评估结果。"""

    min_distance_m: Optional[float]
    valid_ratio: float
    near_blind_ratio: float
    estimated_occlusion: float
    safe_for_approach: bool
    reason: Optional[str] = None


class DepthSafetyEstimator:
    """
    弥补 M10P 单线 2D 激光雷达盲区的 RGB-D 近距安全与遮挡估算器。

    - 有效测距默认对齐 Orbbec Astra: [0.60, 4.00] m
    - 抵近最小安全净空 default = 0.50 m
    """

    def __init__(
        self,
        min_range_m: float = 0.60,
        max_range_m: float = 4.00,
        min_approach_clearance_m: float = 0.50,
    ):
        self.min_range_m = min_range_m
        self.max_range_m = max_range_m
        self.min_approach_clearance_m = min_approach_clearance_m

    @staticmethod
    def _flatten_depth(depth: Any) -> List[float]:
        if depth is None:
            return []
        if hasattr(depth, "tolist"):
            depth = depth.tolist()
        values: List[float] = []
        stack = [depth]
        while stack:
            cur = stack.pop()
            if isinstance(cur, (list, tuple)):
                stack.extend(cur)
            elif isinstance(cur, (int, float)) and not isinstance(cur, bool):
                val = float(cur)
                if math.isfinite(val):
                    values.append(val)
        return values

    @staticmethod
    def _analyze_samples(depth: Any, min_range_m: float, max_range_m: float) -> Optional[Tuple[int, int, int, int, float]]:
        """
        优先使用 NumPy 向量化统计深度样本；缺少 NumPy 或输入非规则数组时回退纯 Python。
        返回 (total, clear_positive_count, in_range_count, near_blind_count, min_positive_dist) 或 None。
        """
        if depth is None:
            return None
        try:
            import numpy as np

            arr = np.asarray(depth, dtype=np.float32)
            if arr.ndim > 0 and arr.size > 0 and arr.dtype != object:
                total = int(arr.size)
                finite = np.isfinite(arr)
                if not np.any(finite):
                    return None
                pos = arr[finite & (arr > 0.0)]
                if pos.size == 0:
                    return (total, 0, 0, 0, 0.0)
                min_dist = float(np.min(pos))
                near_blind_count = int(np.count_nonzero(pos < min_range_m))
                clear_positive_count = int(pos.size - near_blind_count)
                in_range_count = int(np.count_nonzero((pos >= min_range_m) & (pos <= max_range_m)))
                return (total, clear_positive_count, in_range_count, near_blind_count, min_dist)
        except (ImportError, TypeError, ValueError):
            pass

        samples = DepthSafetyEstimator._flatten_depth(depth)
        if not samples:
            return None
        total = len(samples)
        positive = [v for v in samples if v > 0.0]
        if not positive:
            return (total, 0, 0, 0, 0.0)
        min_dist = min(positive)
        near_blind_count = sum(1 for v in positive if v < min_range_m)
        clear_positive_count = len(positive) - near_blind_count
        in_range_count = sum(1 for v in positive if min_range_m <= v <= max_range_m)
        return (total, clear_positive_count, in_range_count, near_blind_count, min_dist)

    def assess(self, depth: Any) -> DepthAssessment:
        """评估深度图中的有效点占比、近距障碍与遮挡风险。"""
        stats = self._analyze_samples(depth, self.min_range_m, self.max_range_m)
        if stats is None:
            return DepthAssessment(
                min_distance_m=None,
                valid_ratio=0.0,
                near_blind_ratio=0.0,
                estimated_occlusion=0.5,
                safe_for_approach=True,
                reason="depth_unavailable",
            )

        total, clear_positive_count, in_range_count, near_blind_count, min_dist = stats
        if clear_positive_count == 0 and near_blind_count == 0:
            return DepthAssessment(
                min_distance_m=None,
                valid_ratio=0.0,
                near_blind_ratio=1.0,
                estimated_occlusion=0.85,
                safe_for_approach=False,
                reason="depth_all_zero_or_blind",
            )

        valid_ratio = in_range_count / total
        clear_positive_ratio = clear_positive_count / total
        near_blind_ratio = near_blind_count / total

        # 允许平滑地面近场/边缘自然存在一定比例零值空洞，仅当有效正值覆盖坍塌或存在近距盲区遮挡时抬高遮挡度
        missing_penalty = max(0.0, 0.50 - clear_positive_ratio) * 0.6
        occlusion = min(1.0, max(0.0, near_blind_ratio * 0.9 + missing_penalty))
        too_close = (
            min_dist < self.min_approach_clearance_m
            or near_blind_ratio >= 0.35
        )
        reason = None
        if too_close:
            reason = f"depth_obstacle_too_close:{min_dist:.2f}m"

        return DepthAssessment(
            min_distance_m=min_dist,
            valid_ratio=valid_ratio,
            near_blind_ratio=near_blind_ratio,
            estimated_occlusion=occlusion,
            safe_for_approach=not too_close,
            reason=reason,
        )

    def assess_navigation_clearance(
        self,
        depth: Any,
        min_clearance_m: Optional[float] = None,
    ) -> DepthAssessment:
        """
        导航过程专用近场深度净空检查：
        - 仍保留全盲/全零遮盖、有效覆盖坍塌与超近 blind-ratio >= 0.35 立即急停；
        - 对真实 2D 深度图（>=20x20）仅检查车宽前向走廊 ROI（row 15%-80%, col 22%-78%）且要求成簇近距点，
          避免地面前缘（~0.51 m）或侧向边缘（±25°）绕障时误触发急停，妨碍 Nav2 轻微转向绕过障碍。
        """
        full = self.assess(depth)
        if full.min_distance_m is None or not full.safe_for_approach and full.near_blind_ratio >= 0.35:
            return full

        clearance = (
            self.min_approach_clearance_m
            if min_clearance_m is None
            else min(self.min_approach_clearance_m, float(min_clearance_m))
        )
        if depth is None:
            return full

        try:
            import numpy as np

            arr = np.asarray(depth, dtype=np.float32)
            if arr.ndim >= 2 and arr.shape[0] >= 20 and arr.shape[1] >= 20 and arr.dtype != object:
                h, w = arr.shape[0], arr.shape[1]
                roi = arr[int(h * 0.15):int(h * 0.80), int(w * 0.22):int(w * 0.78)]
                pos_roi = roi[np.isfinite(roi) & (roi > 0.0)]
                if pos_roi.size == 0:
                    return DepthAssessment(
                        min_distance_m=full.min_distance_m,
                        valid_ratio=full.valid_ratio,
                        near_blind_ratio=full.near_blind_ratio,
                        estimated_occlusion=full.estimated_occlusion,
                        safe_for_approach=True,
                        reason=None,
                    )
                close_pts = pos_roi[pos_roi < clearance]
                min_cluster = max(15, int(roi.size * 0.008))
                if close_pts.size >= min_cluster:
                    cluster_min = float(np.min(close_pts))
                    return DepthAssessment(
                        min_distance_m=cluster_min,
                        valid_ratio=full.valid_ratio,
                        near_blind_ratio=full.near_blind_ratio,
                        estimated_occlusion=full.estimated_occlusion,
                        safe_for_approach=False,
                        reason=f"depth_obstacle_too_close:{cluster_min:.2f}m",
                    )
                return DepthAssessment(
                    min_distance_m=float(np.min(pos_roi)),
                    valid_ratio=full.valid_ratio,
                    near_blind_ratio=full.near_blind_ratio,
                    estimated_occlusion=full.estimated_occlusion,
                    safe_for_approach=True,
                    reason=None,
                )
        except (ImportError, TypeError, ValueError):
            pass

        too_close = full.min_distance_m < clearance
        return DepthAssessment(
            min_distance_m=full.min_distance_m,
            valid_ratio=full.valid_ratio,
            near_blind_ratio=full.near_blind_ratio,
            estimated_occlusion=full.estimated_occlusion,
            safe_for_approach=not too_close,
            reason=f"depth_obstacle_too_close:{full.min_distance_m:.2f}m" if too_close else None,
        )


class VisionInferenceBackend(ABC):
    """端侧视觉推理后端抽象（如 RK3588 RKNN INT8）。"""

    @abstractmethod
    def is_ready(self) -> bool:
        pass

    @abstractmethod
    def detect(self, frame: RgbdFrame, target_name: str) -> VisionOutput:
        pass

    @abstractmethod
    def detect_roi(
        self,
        frame: RgbdFrame,
        bbox: Sequence[float],
        target_name: Optional[str] = None,
        zoom_level: float = 2.0,
    ) -> Tuple[float, List[DetectionItem], Optional[str]]:
        """返回 (sharpness, detections, error_message)。"""
        pass


class AudioInteractionBackend(ABC):
    """现场语音问询与 DOA 声源定位后端抽象（如讯飞 M260C 6 麦 ALSA）。"""

    @abstractmethod
    def is_ready(self) -> bool:
        pass

    @abstractmethod
    def get_doa_angle(self) -> Optional[float]:
        """返回相对车体正前方的声源偏航角 (rad, [-pi, pi])，不可用则返回 None。"""
        pass

    @abstractmethod
    def speak(self, text: str) -> bool:
        pass

    @abstractmethod
    def listen(self, timeout_s: float) -> Tuple[Optional[str], float, bool, Optional[str]]:
        """返回 (answer, confidence, no_response, error_message)。"""
        pass


class IotBackend(ABC):
    """环境物联网传感器查询后端抽象。"""

    @abstractmethod
    def query(self, device_id: str, metric: str) -> IotResult:
        pass


class UnavailableIotBackend(IotBackend):
    """默认未接入真实 IoT 网关时的诚实降级实现：绝不伪造正常读数。"""

    def __init__(self, reason: str = "iot_backend_unconfigured"):
        self.reason = reason

    def query(self, device_id: str, metric: str) -> IotResult:
        return IotResult(
            device_id=device_id,
            metric=metric,
            value=None,
            timestamp=time.time(),
            stale=True,
            error_message=self.reason,
        )


class InMemoryIotBackend(IotBackend):
    """供联调或测试注入的带时效性（过期/未来时间戳）校验内存 IoT 后端。"""

    def __init__(
        self,
        max_age_s: float = 10.0,
        max_future_skew_s: float = 5.0,
        clock_fn=time.time,
        is_simulated: bool = True,
    ):
        self.max_age_s = max_age_s
        self.max_future_skew_s = max_future_skew_s
        self._clock_fn = clock_fn
        self.is_simulated = bool(is_simulated)
        self._readings: Dict[Tuple[str, str], Tuple[Any, float]] = {}

    def update(self, device_id: str, metric: str, value: Any, timestamp: Optional[float] = None) -> None:
        ts = self._clock_fn() if timestamp is None else float(timestamp)
        self._readings[(device_id, metric)] = (value, ts)

    def query(self, device_id: str, metric: str) -> IotResult:
        now = self._clock_fn()
        entry = self._readings.get((device_id, metric))
        if entry is None:
            return IotResult(
                device_id=device_id,
                metric=metric,
                value=None,
                timestamp=now,
                stale=True,
                error_message=f"iot_reading_missing:{device_id}:{metric}",
            )
        value, ts = entry
        if not math.isfinite(ts):
            return IotResult(
                device_id=device_id,
                metric=metric,
                value=value,
                timestamp=ts,
                stale=True,
                error_message="iot_reading_invalid_timestamp",
            )
        is_future = (ts - now) > self.max_future_skew_s
        is_expired = (ts <= 0.0) or ((now - ts) > self.max_age_s)
        is_stale = is_future or is_expired
        err = "iot_reading_future_timestamp" if is_future else ("iot_reading_stale" if is_expired else None)
        return IotResult(
            device_id=device_id,
            metric=metric,
            value=value,
            timestamp=ts,
            stale=is_stale,
            error_message=err,
        )
