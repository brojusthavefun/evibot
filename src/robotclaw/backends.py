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

    def assess(self, depth: Any) -> DepthAssessment:
        """评估深度图中的有效点占比、近距障碍与遮挡风险。"""
        samples = self._flatten_depth(depth)
        if not samples:
            return DepthAssessment(
                min_distance_m=None,
                valid_ratio=0.0,
                near_blind_ratio=0.0,
                estimated_occlusion=0.5,
                safe_for_approach=True,
                reason="depth_unavailable",
            )

        total = len(samples)
        positive = [v for v in samples if v > 0.0]
        if not positive:
            return DepthAssessment(
                min_distance_m=None,
                valid_ratio=0.0,
                near_blind_ratio=1.0,
                estimated_occlusion=0.85,
                safe_for_approach=False,
                reason="depth_all_zero_or_blind",
            )

        in_range = [v for v in positive if self.min_range_m <= v <= self.max_range_m]
        near_blind = [v for v in positive if v < self.min_range_m]
        min_dist = min(positive)
        valid_ratio = len(in_range) / total
        near_blind_ratio = len(near_blind) / total

        # 近距盲区占比较高或最小距离小于抵近安全净空时，判定遮挡偏高且禁止继续抵近
        occlusion = min(1.0, max(0.0, near_blind_ratio * 0.9 + (1.0 - valid_ratio) * 0.35))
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
    """供联调或测试注入的带时效性校验内存 IoT 后端。"""

    def __init__(self, max_age_s: float = 10.0, clock_fn=time.time):
        self.max_age_s = max_age_s
        self._clock_fn = clock_fn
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
        is_stale = (ts <= 0.0) or ((now - ts) > self.max_age_s)
        return IotResult(
            device_id=device_id,
            metric=metric,
            value=value,
            timestamp=ts,
            stale=is_stale,
            error_message="iot_reading_stale" if is_stale else None,
        )
