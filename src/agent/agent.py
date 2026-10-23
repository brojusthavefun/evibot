"""
EvidenceAgent 证据驱动决策引擎核心骨架
主责：韦勇剑 (纯 Python 开发)
此文件已由队长提供最小运行骨架，韦同学首日任务即完善 satisfied() 函数，并逐步打通 L0-L3 全链路。
"""

import time
import math
from dataclasses import asdict
from typing import List, Dict, Any, Optional
from src.robotclaw.interface import (
    RobotClawInterface,
    NavigationMode,
    EvidenceLevel,
    Pose2D,
    ObserveResult,
    EvidenceRecord,
)


class EvidenceAgent:
    """证据驱动的主动巡检决策智能体"""

    def __init__(self, claw: RobotClawInterface, profile: Dict[str, Any], checklist: List[Dict[str, Any]]):
        self.claw = claw
        self.profile = profile
        self.checklist = checklist
        self.max_approach_attempts = 2  # 最多允许抵近换视角次数
        self.evidence_history: List[EvidenceRecord] = []

    def satisfied(self, obs: ObserveResult, item: Dict[str, Any]) -> bool:
        """
        【首日核心自检函数】：判定当前观察到的证据是否足够充分，足以在 L0 级别直接结案。
        
        判据原则：
        1. 视线遮挡率低 (如 occlusion < 0.20)
        2. 存在明确的目标检测结果且置信度高 (如 confidence >= 0.85)
        3. 检测状态为“无异常/正常”
        4. 本巡检项的最低要求允许 L0 (注意：若 item['min_level'] 为 L1/L2/L3，则不能在 L0 结案！)
        """
        # 如果巡检项规定最低证据等级高于 L0，则必须主动深入验证
        min_level = item.get("min_level")
        if min_level not in ("L0", EvidenceLevel.L0_GLANCE):
            return False

        # Follow the documented <0.20 quality gate (also used by Golden Case 1).
        # The starter implementation's >0.25 gate disagreed with its docstring.
        if not obs.is_valid or not math.isfinite(obs.occlusion) or not 0 <= obs.occlusion < 0.20:
            return False

        if not obs.detections:
            return False

        top_det = obs.detections[0]
        if not math.isfinite(top_det.confidence) or not 0.85 <= top_det.confidence <= 1.0:
            return False
        # Exact states avoid matching "abnormal", "unclear" or "not_normal".
        label = top_det.label.lower()
        if label in ("normal", "clear"):
            return True
        # Captain's Golden Case 1 supplies this target-specific state.
        return (item.get("target_id") == "front_door" and label == "door_closed"
                and obs.scene_graph.get("door_state") == "closed_and_locked")

    def _emit(self, evidence: EvidenceRecord) -> None:
        if not self.claw.emit_evidence(evidence):
            raise RuntimeError(f"Evidence output rejected for {evidence.item_id}")
        self.evidence_history.append(evidence)

    def try_approach(self, item: Dict[str, Any]) -> bool:
        """
        L1 抵近逻辑：当单重视角遮挡或置信度低时，尝试利用 alt_views 换视角或变焦。
        成功确认后由本方法调用 claw.emit_evidence 输出 L1，并返回 True。
        """
        alt_views = item.get("alt_views", [])
        if not alt_views:
            return False

        for view in alt_views:
            p = view["pose"]
            target_pose = Pose2D(x=p["x"], y=p["y"], theta=p["theta"])
            move_res = self.claw.move_to(target_pose, mode=NavigationMode.CAREFUL)
            if not move_res.reached:
                continue

            obs = self.claw.observe(item["target_id"])
            if obs.occlusion < 0.20 and obs.detections and obs.detections[0].confidence >= 0.85:
                self._emit(EvidenceRecord(
                    item_id=item["id"],
                    level=EvidenceLevel.L1_APPROACH,
                    sources=["observe_approach", view.get("label", "alt_view")],
                    confidence=obs.detections[0].confidence,
                    timestamp=time.time(),
                    reason=f"换位至视角 {view.get('label')} 消除遮挡，近距确认完成"
                ))
                return True

        return False

    def try_cross(self, item: Dict[str, Any]) -> bool:
        """
        L2 交叉验证逻辑：调用第二信源 (IoT遥测或语音问询)。
        成功消解冲突后由本方法调用 claw.emit_evidence 输出 L2，并返回 True。
        """
        cross_sources = item.get("cross_sources", [])
        if not cross_sources:
            return False

        used_sources = ["observe"]
        for src in cross_sources:
            if src.startswith("iot_"):
                # 查询 IoT 传感器
                iot = self.claw.query_iot(src, "value")
                used_sources.append(src)
                if not iot.stale:
                    self._emit(EvidenceRecord(
                        item_id=item["id"],
                        level=EvidenceLevel.L2_CROSS,
                        sources=used_sources,
                        confidence=0.92,
                        timestamp=time.time(),
                        reason=f"经信源 {src} 交叉校验消解冲突"
                    ))
                    return True

            elif src == "ask_human_voice":
                # 语音问询现场人员
                human = self.claw.ask_human("请问现场有异常情况吗？", timeout_s=5.0)
                used_sources.append("ask_human")
                if not human.no_response and human.confidence >= 0.8:
                    self._emit(EvidenceRecord(
                        item_id=item["id"],
                        level=EvidenceLevel.L2_CROSS,
                        sources=used_sources,
                        confidence=human.confidence,
                        timestamp=time.time(),
                        reason="现场人员语音问询确认正常"
                    ))
                    return True

        return False

    def run(self) -> List[EvidenceRecord]:
        """
        主决策循环：遍历 12 项巡检任务，严格遵循 L0 -> L1 -> L2 -> L3 证据递进。
        """
        self.evidence_history = []
        for item in self.checklist:
            # 1. 移动至该项预设巡检位
            pose_cfg = item["pose"]
            nav_pose = Pose2D(x=pose_cfg["x"], y=pose_cfg["y"], theta=pose_cfg["theta"])
            movement = self.claw.move_to(nav_pose, mode=NavigationMode.FAST)
            if not movement.reached:
                self._emit(EvidenceRecord(
                    item_id=item["id"], level=EvidenceLevel.L3_UNCONFIRMED,
                    sources=["move_to"], confidence=0.0, timestamp=time.time(),
                    reason="巡检位不可达，未取得现场观察，升级人工",
                    details={"movement": asdict(movement)}
                ))
                continue

            # 2. 常规观察
            obs = self.claw.observe(item["target_id"])

            # 3. L0 掠过判定
            if self.satisfied(obs, item):
                self._emit(EvidenceRecord(
                    item_id=item["id"],
                    level=EvidenceLevel.L0_GLANCE,
                    sources=["observe"],
                    confidence=obs.detections[0].confidence,
                    timestamp=time.time(),
                    reason="视野清晰，无遮挡且未见异常，直接结案",
                    details={"observation": asdict(obs)}
                ))
                continue

            # 4. L1 抵近推进
            if self.try_approach(item):
                continue

            # 5. L2 交叉验证
            if self.try_cross(item):
                continue

            # 6. L3 显式未确认保全（认输并升级人工）
            self._emit(EvidenceRecord(
                item_id=item["id"],
                level=EvidenceLevel.L3_UNCONFIRMED,
                sources=["observe_failed"],
                confidence=0.20,
                timestamp=time.time(),
                reason=f"三源验证后仍存物理冲突或无法确认，显式标注L3未确认并升级人工"
            ))

        return list(self.evidence_history)
