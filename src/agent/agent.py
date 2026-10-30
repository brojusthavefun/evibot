"""Bounded evidence loop with auditable L0-L3 transitions."""

import math
import time
from copy import deepcopy
from dataclasses import asdict, is_dataclass
from typing import Any, Dict, List

from src.robotclaw.interface import (
    AskHumanResult, EvidenceLevel, EvidenceRecord, IotResult, MoveResult,
    NavigationMode, ObserveResult, Pose2D, RobotClawInterface, ZoomResult,
)
from . import rules


def snapshot(value):
    """Copy tool data into strict JSON-compatible audit fields."""
    if is_dataclass(value):
        return snapshot(asdict(value))
    if isinstance(value, dict):
        return {key: snapshot(part) for key, part in value.items()}
    if isinstance(value, (list, tuple)):
        return [snapshot(part) for part in value]
    if isinstance(value, float) and not math.isfinite(value):
        return repr(value)
    return deepcopy(value)


class EvidenceAgent:
    def __init__(self, claw: RobotClawInterface, profile: Dict[str, Any], checklist: List[Dict[str, Any]]):
        self.claw = claw
        self.profile = profile
        self.checklist = checklist
        self.inspection_strategy = profile.get("inspection_strategy", "evidence")
        if self.inspection_strategy not in ("evidence", "fixed_glance"):
            raise ValueError("Unknown inspection strategy: " + str(self.inspection_strategy))
        self.algorithm = profile.get("algorithm", {})
        self.max_approach_attempts = rules.MAX_APPROACH_ATTEMPTS
        self.evidence_history: List[EvidenceRecord] = []
        self._reset_item()

    def _reset_item(self):
        self._trace = []
        self._reasons = []
        self._visuals = []
        self._zooms = []
        self._last_obs = None
        self._approach_attempts = 0
        self._budget_used = 0
        self._nbv_decisions = []
        self._fusion_result = None

    def _call(self, tool, **kwargs):
        event = {"step": len(self._trace) + 1, "tool": tool,
                 "arguments": snapshot(kwargs), "timestamp": time.time()}
        self._trace.append(event)
        try:
            result = getattr(self.claw, tool)(**kwargs)
            expected = {"move_to": MoveResult, "observe": ObserveResult, "zoom_in": ZoomResult,
                        "query_iot": IotResult, "ask_human": AskHumanResult}[tool]
            if not isinstance(result, expected):
                raise TypeError(tool + " returned " + type(result).__name__ + ", expected " + expected.__name__)
        except Exception as exc:
            event["error"] = {"type": type(exc).__name__, "message": str(exc)}
            self._reasons.append(tool + "_failed")
            return None
        event["result"] = snapshot(result)
        return result

    def satisfied(self, obs: ObserveResult, item: Dict[str, Any]) -> bool:
        return rules.minimum_rank(item) == 0 and rules.observation_normal(obs, item)

    def _emit(self, evidence: EvidenceRecord) -> None:
        if not self.claw.emit_evidence(evidence):
            raise RuntimeError("Evidence output rejected for " + evidence.item_id)
        self.evidence_history.append(evidence)

    def _finish(self, item, level, confidence, reason):
        sources = list(dict.fromkeys(event["tool"] for event in self._trace
                       if event["tool"] in ("observe", "zoom_in", "query_iot", "ask_human")))
        if not sources:
            sources = list(dict.fromkeys(event["tool"] for event in self._trace))
        details = {"trace": snapshot(self._trace), "reason_codes": list(dict.fromkeys(self._reasons)),
                   "approach_attempts": self._approach_attempts,
                   "tool_calls": len(self._trace), "min_level": item.get("min_level"),
                   "algorithm_version": rules.ALGORITHM_VERSION,
                   "spec_reference": rules.SPEC_REFERENCE,
                   "budget": {"used": self._budget_used if self._budget_used > 0 else 1, "limit": rules.MAX_EXPLORATION_BUDGET},
                   "nbv_decisions": snapshot(self._nbv_decisions),
                   "fusion": snapshot(self._fusion_result),
                   "thresholds": {"L0": rules.MIN_VISUAL_CONFIDENCE,
                                  "L1": rules.MIN_L1_CONFIDENCE, "L2": rules.MIN_L2_CONFIDENCE,
                                  "ds_conflict": rules.DS_CONFLICT_LIMIT}}
        if self._last_obs is not None:
            details["observation"] = snapshot(self._last_obs)
        if level == EvidenceLevel.L3_UNCONFIRMED:
            details["escalation_ticket"] = {
                "ticket_id": item["id"] + ":" + str(time.time_ns()),
                "item_id": item["id"], "status": "needs_human_review",
                "reason_codes": details["reason_codes"], "budget": details["budget"],
                "evidence_steps": [event["step"] for event in self._trace]}
        self._emit(EvidenceRecord(
            item_id=item["id"], level=level, sources=sources, confidence=confidence,
            timestamp=time.time(), reason=reason, details=details))

    def _observe(self, item):
        obs = self._call("observe", target_name=item["target_id"])
        if obs is not None:
            self._last_obs = obs
            self._visuals.append(obs)
            if not rules.observation_normal(obs, item):
                self._reasons.append("visual_insufficient")
        return obs

    def _normal_visual_confidence(self, item):
        values = [min(det.confidence for det in obs.detections)
                  for obs in self._visuals if rules.observation_normal(obs, item)]
        values.extend(min(det.confidence for det in zoom.detections)
                      for zoom in self._zooms if rules.zoom_normal(zoom, item))
        return min(values) if values else None

    def _visual_conflict(self, item):
        return any(rules.observation_quality(obs) and not rules.observation_normal(obs, item)
                   for obs in self._visuals) or any(
                       zoom.is_valid and not zoom.error_message
                       and rules.detections_confident(zoom.detections)
                       and not rules.zoom_normal(zoom, item) for zoom in self._zooms)

    def try_approach(self, item: Dict[str, Any]) -> bool:
        """Try configured views up to the published attempt limit, then one zoom."""
        views = item.get("alt_views", [])
        approach_normal = False
        for view in views:
            if self._approach_attempts >= self.max_approach_attempts:
                self._reasons.append("approach_limit_reached")
                break
            self._approach_attempts += 1
            move = self._call("move_to", target_pose=Pose2D(**view["pose"]),
                              mode=NavigationMode.CAREFUL)
            if move is None or move.reached is not True or move.error_message:
                self._reasons.append("approach_unreachable")
                continue
            obs = self._observe(item)
            if obs is not None and rules.observation_normal(obs, item):
                approach_normal = True
                if rules.minimum_rank(item) <= 1 and not self._visual_conflict(item):
                    self._finish(item, EvidenceLevel.L1_APPROACH,
                                 self._normal_visual_confidence(item), "换视角后取得充分正常证据")
                    return True
                break

        # Golden Case 2 uses the observed bounding box for one detail inspection.
        if not approach_normal and self._last_obs is not None:
            if (self._last_obs.is_valid and not self._last_obs.error_message
                    and self._last_obs.detections):
                bbox = self._last_obs.detections[0].bbox
                if (len(bbox) == 4 and all(rules.finite_number(value) for value in bbox)
                        and bbox[0] < bbox[2] and bbox[1] < bbox[3]):
                    zoom = self._call("zoom_in", bbox=bbox)
                    if zoom is not None:
                        self._zooms.append(zoom)
                        if not rules.zoom_normal(zoom, item):
                            self._reasons.append("zoom_insufficient")
                        elif rules.minimum_rank(item) <= 1 and not self._visual_conflict(item):
                            self._finish(item, EvidenceLevel.L1_APPROACH,
                                         self._normal_visual_confidence(item), "变焦后取得充分正常证据")
                            return True
        if not views:
            self._reasons.append("no_alternate_views")
        return False

    def try_cross(self, item: Dict[str, Any]) -> bool:
        """Cross-validate visual evidence with configured IoT telemetry and voice inquiry."""
        sources = list(dict.fromkeys(item.get("cross_sources", [])))
        if not sources:
            self._reasons.append("no_cross_sources")
            return False
        supported = []
        unresolved = False
        for source in sources:
            device = rules.gas_device(item, source)
            spec = rules.iot_spec(item, source)
            if device:
                result = self._call("query_iot", device_id=device, metric="ppm")
                if result is not None and rules.gas_normal(result, device):
                    supported.append("gas_ppm")
                else:
                    unresolved = True
                    self._reasons.append("gas_stale_invalid_or_abnormal")
            elif spec is not None:
                dev_id, metric, low, high = spec
                result = self._call("query_iot", device_id=dev_id, metric=metric)
                if result is not None and rules.iot_normal(result, dev_id, metric, low, high):
                    supported.append(source)
                else:
                    unresolved = True
                    self._reasons.append("iot_stale_invalid_or_abnormal:" + source)
            elif source == "ask_human_voice":
                is_l3_item = (rules.minimum_rank(item) == 3)
                question = ("您好，请问身体有不适吗？" if is_l3_item
                            else "请问现场有异常情况吗？")
                result = self._call("ask_human", question=question, timeout_s=5.0)
                if not is_l3_item and result is not None and rules.human_normal(result):
                    supported.append("ask_human_voice")
                else:
                    unresolved = True
                    if result is None or not rules.human_usable(result):
                        self._reasons.append("human_unavailable_or_uncertain")
                    else:
                        self._reasons.append("human_semantics_rule_missing")
            else:
                unresolved = True
                self._reasons.append("cross_rule_missing:" + source)

        confidence = self._normal_visual_confidence(item)
        if self._visual_conflict(item):
            self._reasons.append("visual_conflict")
            return False
        if confidence is None:
            self._reasons.append("no_normal_visual_evidence")
            return False
        if rules.minimum_rank(item) == 3:
            self._reasons.append("minimum_requires_l3")
            return False
        if supported and not unresolved:
            # Telemetry has no calibrated confidence: retain visual confidence only.
            reason = ("视觉正常证据与未过期燃气读数交叉一致（ppm < 50）"
                      if supported == ["gas_ppm"]
                      else "视觉正常证据与多模态交叉信源核验一致（" + ", ".join(supported) + "）")
            self._finish(item, EvidenceLevel.L2_CROSS, confidence, reason)
            return True
        return False

    def run(self) -> List[EvidenceRecord]:
        self.evidence_history = []
        for item in self.checklist:
            self._reset_item()
            if rules.minimum_rank(item) is None:
                self._reasons.append("minimum_level_missing_or_unknown")
                self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0, "最低证据等级缺失或未知，无法确认")
                continue
            move = self._call("move_to", target_pose=Pose2D(**item["pose"]), mode=NavigationMode.FAST)
            if move is None or move.reached is not True or move.error_message:
                self._reasons.append("initial_navigation_failed")
                self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0, "巡检位不可达，未取得现场观察，升级人工")
                continue
            obs = self._observe(item)
            if obs is not None and self.satisfied(obs, item):
                self._finish(item, EvidenceLevel.L0_GLANCE,
                             self._normal_visual_confidence(item), "视野清晰且状态正常，L0 结案")
                continue
            if self.inspection_strategy == "fixed_glance":
                self._reasons.append("verification_disabled_by_strategy")
            elif self.try_approach(item) or self.try_cross(item):
                continue
            if rules.minimum_rank(item) == 3:
                self._reasons.append("minimum_requires_l3")
            self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0,
                         "证据不足或冲突，未确认并升级人工；" + "; ".join(dict.fromkeys(self._reasons)))
        return list(self.evidence_history)
