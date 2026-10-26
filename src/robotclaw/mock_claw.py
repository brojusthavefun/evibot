"""
RobotClaw 纯 Python Mock 实现
供队员在无 ROS/Gazebo 环境下进行纯算法逻辑开发与契约测试
"""

import time
from copy import deepcopy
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
        self.move_sequences = {}
        self.observe_sequences = {}
        self.zoom_sequences = {}
        self.iot_sequences = {}
        self.human_sequences = {}
        self._sequence_positions = {}

    def reset_sequences(self):
        """Replay configured scripts from the beginning; keep emitted records intact."""
        self._sequence_positions.clear()

    def _response(self, tool, key, sequences, presets, missing):
        if key in sequences:
            position = self._sequence_positions.get((tool, key), 0)
            self._sequence_positions[(tool, key)] = position + 1
            script = sequences[key]
            value = script[position] if position < len(script) else missing
        else:
            value = presets.get(key, missing)
        if isinstance(value, Exception):
            raise value
        return deepcopy(value)

    def move_to(self, target_pose: Pose2D, mode: NavigationMode = NavigationMode.CAREFUL) -> MoveResult:
        self.call_history.append({"tool": "move_to", "target": deepcopy(target_pose), "mode": mode})
        # 检查是否有预设行为
        key = f"{target_pose.x:.2f},{target_pose.y:.2f}"
        if key in self.preset_moves or key in self.move_sequences:
            res = self._response("move_to", key, self.move_sequences, self.preset_moves,
                                 MoveResult(False, 0.0, self.current_pose, "mock sequence exhausted"))
            self.current_pose = deepcopy(res.final_pose)
            return res
        
        # 默认无障碍可达
        self.current_pose = deepcopy(target_pose)
        return MoveResult(reached=True, cost=1.5, final_pose=deepcopy(target_pose))

    def observe(self, target_name: str, dwell_ms: int = 500) -> ObserveResult:
        self.call_history.append({"tool": "observe", "target": target_name, "dwell_ms": dwell_ms})
        return self._response("observe", target_name, self.observe_sequences, self.preset_observes,
                              ObserveResult([], {}, 1.0, is_valid=False,
                                            error_message="mock observation missing or exhausted"))

    def zoom_in(self, bbox: List[float], level: float = 2.0) -> ZoomResult:
        self.call_history.append({"tool": "zoom_in", "bbox": deepcopy(bbox), "level": level})
        key = f"{bbox[0]:.2f}_{bbox[1]:.2f}"
        return self._response("zoom_in", key, self.zoom_sequences, self.preset_zooms,
                              ZoomResult(0.0, [], is_valid=False,
                                         error_message="mock zoom missing or exhausted"))

    def query_iot(self, device_id: str, metric: str) -> IotResult:
        self.call_history.append({"tool": "query_iot", "device_id": device_id, "metric": metric})
        key = f"{device_id}:{metric}"
        return self._response("query_iot", key, self.iot_sequences, self.preset_iots,
                              IotResult(device_id, metric, None, time.time(), True,
                                        "mock telemetry missing or exhausted"))

    def ask_human(self, question: str, timeout_s: float = 5.0) -> AskHumanResult:
        self.call_history.append({"tool": "ask_human", "question": question, "timeout_s": timeout_s})
        return self._response("ask_human", question, self.human_sequences, self.preset_humans,
                              AskHumanResult(None, 0.0, True, timeout_s,
                                             "mock human response missing or exhausted"))

    def emit_evidence(self, evidence: EvidenceRecord) -> bool:
        self.call_history.append({"tool": "emit_evidence", "evidence": deepcopy(evidence)})
        self.emitted_evidences.append(deepcopy(evidence))
        return True
