"""
RobotClaw 工具层统一接口契约 v1 (草案，计划 10/24 冻结)

本模块定义巡检机器人感知与执行动作的统一抽象。
韦勇剑的纯 Python Mock 实现与队长的 Gazebo Sim 实现均需严格继承并遵循此契约。
"""

from abc import ABC, abstractmethod
from enum import Enum
from typing import List, Dict, Any, Optional
from dataclasses import dataclass, field


class NavigationMode(str, Enum):
    FAST = "fast"
    CAREFUL = "careful"
    SILENT = "silent"


class EvidenceLevel(str, Enum):
    L0_GLANCE = "L0_掠过"       # 巡检点视野内未见异常，常规继续巡逻
    L1_APPROACH = "L1_抵近"     # 疑似异常，靠近/停留/变焦观察
    L2_CROSS = "L2_交叉"        # 单视角不足，调取第二信源(IoT/问询/二次测)
    L3_UNCONFIRMED = "L3_未确认" # 信源冲突或物理不可达，显式标记未确认并告警升级


@dataclass
class Pose2D:
    x: float
    y: float
    theta: float  # 弧度或度数（统一标准：弧度 rad）


@dataclass
class MoveResult:
    reached: bool
    cost: float                     # 移动耗时或能量代价
    final_pose: Pose2D
    error_message: Optional[str] = None


@dataclass
class DetectionItem:
    label: str
    confidence: float
    bbox: List[float]               # [x_min, y_min, x_max, y_max] (归一化或像素坐标)
    depth: Optional[float] = None


@dataclass
class ObserveResult:
    detections: List[DetectionItem]
    scene_graph: Dict[str, Any]
    occlusion: float                # 遮挡度 0.0 (无遮挡) ~ 1.0 (全遮挡)
    raw_frame_id: Optional[str] = None
    is_valid: bool = True
    error_message: Optional[str] = None


@dataclass
class ZoomResult:
    sharpness: float                # 清晰度评级 0.0 ~ 1.0
    detections: List[DetectionItem]
    crop_path: Optional[str] = None
    is_valid: bool = True
    error_message: Optional[str] = None


@dataclass
class IotResult:
    device_id: str
    metric: str
    value: Any
    timestamp: float
    stale: bool                     # 数据是否过期失效
    error_message: Optional[str] = None


@dataclass
class AskHumanResult:
    answer: Optional[str]
    confidence: float               # 人工回答置信度
    no_response: bool               # 是否超时未响应
    response_time_s: float = 0.0
    error_message: Optional[str] = None


@dataclass
class EvidenceRecord:
    item_id: str                    # 巡检项编号，如 "B1" (燃气灶未关)
    level: EvidenceLevel            # 证据等级 L0 - L3
    sources: List[str]              # 证据链来源列表，例如 ["camera_wide", "camera_zoom", "iot_gas"]
    confidence: float               # 综合置信度 0.0 ~ 1.0
    timestamp: float
    reason: str                     # 判定理由或未确认原因说明
    details: Dict[str, Any] = field(default_factory=dict)


class RobotClawInterface(ABC):
    """RobotClaw 机器人能力执行抽象接口"""

    @abstractmethod
    def move_to(self, target_pose: Pose2D, mode: NavigationMode = NavigationMode.CAREFUL) -> MoveResult:
        """移动到底盘目标位姿。若受阻或撞障需返回 reached=False 及当前位姿。"""
        pass

    @abstractmethod
    def observe(self, target_name: str, dwell_ms: int = 500) -> ObserveResult:
        """定向观察目标物体。返回检测结果与环境遮挡度。"""
        pass

    @abstractmethod
    def zoom_in(self, bbox: List[float], level: float = 2.0) -> ZoomResult:
        """对候选 BoundingBox 执行细节变焦或裁剪高分辨重检测。返回清晰度与局部判定。"""
        pass

    @abstractmethod
    def query_iot(self, device_id: str, metric: str) -> IotResult:
        """查询关联 IoT 传感器状态。返回最新遥测与过期标记。"""
        pass

    @abstractmethod
    def ask_human(self, question: str, timeout_s: float = 5.0) -> AskHumanResult:
        """向现场人员发起语音/文字问询。若无人响应返回 no_response=True。"""
        pass

    @abstractmethod
    def emit_evidence(self, evidence: EvidenceRecord) -> bool:
        """
        全系统唯一结论输出通道！
        禁止决策层直接拼接最终巡检报告，所有巡检结论必须封装为规范证据记录提交。
        """
        pass
