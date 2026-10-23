"""
RobotClaw 纯 Python Mock 实现
供队员在无 ROS/Gazebo 环境下进行纯算法逻辑开发与契约测试
"""

import time
from typing import List, Dict, Any, Optional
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


class MockRobotClaw(RobotClawInterface):
    """可配置预设剧本的 Mock 工具层"""

    def __init__(self, current_pose: Optional[Pose2D] = None):
        self.current_pose = current_pose or Pose2D(x=0.0, y=0.0, theta=0.0)
        self.emitted_evidences: List[EvidenceRecord] = []
        
        # 预设响应桩数据（按目标或测试场景注入）
        self.preset_moves: Dict[str, MoveResult] = {}
        self.preset_observes: Dict[str, ObserveResult] = {}
        self.preset_zooms: Dict[str, ZoomResult] = {}
        self.preset_iots: Dict[str, IotResult] = {}
        self.preset_humans: Dict[str, AskHumanResult] = {}
        self.call_history: List[Dict[str, Any]] = []

    def move_to(self, target_pose: Pose2D, mode: NavigationMode = NavigationMode.CAREFUL) -> MoveResult:
        self.call_history.append({"tool": "move_to", "target": target_pose, "mode": mode})
        # 检查是否有预设行为
        key = f"{target_pose.x:.2f},{target_pose.y:.2f}"
        if key in self.preset_moves:
            res = self.preset_moves[key]
            if res.reached:
                self.current_pose = res.final_pose
            return res
        
        # 默认无障碍可达
        self.current_pose = target_pose
        return MoveResult(reached=True, cost=1.5, final_pose=target_pose)

    def observe(self, target_name: str, dwell_ms: int = 500) -> ObserveResult:
        self.call_history.append({"tool": "observe", "target": target_name, "dwell_ms": dwell_ms})
        if target_name in self.preset_observes:
            return self.preset_observes[target_name]
        
        # 默认返回空检测，低遮挡
        return ObserveResult(
            detections=[DetectionItem(label=target_name, confidence=0.88, bbox=[0.2, 0.2, 0.8, 0.8])],
            scene_graph={"target": target_name, "status": "clear"},
            occlusion=0.0,
        )

    def zoom_in(self, bbox: List[float], level: float = 2.0) -> ZoomResult:
        self.call_history.append({"tool": "zoom_in", "bbox": bbox, "level": level})
        key = f"{bbox[0]:.2f}_{bbox[1]:.2f}"
        if key in self.preset_zooms:
            return self.preset_zooms[key]
        
        return ZoomResult(
            sharpness=0.92,
            detections=[DetectionItem(label="feature_detail", confidence=0.90, bbox=bbox)],
            crop_path="/tmp/mock_crop.jpg"
        )

    def query_iot(self, device_id: str, metric: str) -> IotResult:
        self.call_history.append({"tool": "query_iot", "device_id": device_id, "metric": metric})
        key = f"{device_id}:{metric}"
        if key in self.preset_iots:
            return self.preset_iots[key]
        
        return IotResult(
            device_id=device_id,
            metric=metric,
            value=0.0,
            timestamp=time.time(),
            stale=False
        )

    def ask_human(self, question: str, timeout_s: float = 5.0) -> AskHumanResult:
        self.call_history.append({"tool": "ask_human", "question": question, "timeout_s": timeout_s})
        if question in self.preset_humans:
            return self.preset_humans[question]
        
        return AskHumanResult(
            answer="正常，不用担心",
            confidence=0.95,
            no_response=False,
            response_time_s=1.2
        )

    def emit_evidence(self, evidence: EvidenceRecord) -> bool:
        self.call_history.append({"tool": "emit_evidence", "evidence": evidence})
        self.emitted_evidences.append(evidence)
        return True
