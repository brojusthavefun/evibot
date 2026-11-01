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
from . import fusion, nbv, rules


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
        if self.inspection_strategy not in ("fixed_glance", "evidence"):
            raise ValueError("Unknown inspection strategy: " + str(self.inspection_strategy))
        self.algorithm = profile.get("algorithm", {})
        if not isinstance(self.algorithm, dict):
            raise ValueError("Algorithm configuration must be an object")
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
        self._view_decisions = []
        self._fusion_result = None
        self._current_pose = None

    def _reserve_observation(self):
        if self._budget_used >= rules.MAX_EXPLORATION_BUDGET:
            self._reasons.append("exploration_budget_exhausted")
            return False
        self._budget_used += 1
        return True

    def _call(self, tool, **kwargs):
        event = {"step": len(self._trace) + 1, "tool": tool,
                 "arguments": snapshot(kwargs), "timestamp": time.time(),
                 "budget_used": self._budget_used}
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
        if tool == "move_to":
            self._current_pose = deepcopy(result.final_pose)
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
                   "budget": {"used": self._budget_used, "limit": rules.MAX_EXPLORATION_BUDGET},
                   "nbv_decisions": snapshot(self._nbv_decisions),
                   "view_decisions": snapshot(self._view_decisions),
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

    def _bbox(self):
        obs = self._last_obs
        if (obs is None or not obs.is_valid or obs.error_message or not obs.detections
                or not rules.finite_number(obs.occlusion) or not 0 <= obs.occlusion < 1):
            return None
        bbox = obs.detections[0].bbox
        if (isinstance(bbox, list) and len(bbox) == 4 and all(rules.finite_number(v) for v in bbox)
                and bbox[0] < bbox[2] and bbox[1] < bbox[3]):
            return bbox
        return None

    def _zoom(self, item):
        bbox = self._bbox()
        if bbox is None:
            self._reasons.append("zoom_bbox_unavailable")
            return None
        zoom = self._call("zoom_in", bbox=bbox)
        if zoom is not None:
            self._zooms.append(zoom)
            if not rules.zoom_normal(zoom, item):
                self._reasons.append("zoom_insufficient")
        return zoom

    def _select_view(self, remaining):
        model = self.algorithm.get("nbv")
        if model is None:
            if "algorithm" not in self.profile:
                selected = remaining[0]
                self._view_decisions.append({"round": self._approach_attempts + 1,
                                             "method": "configured_order", "selected_view": selected[0]})
                return selected
            self._reasons.append("nbv_configuration_missing")
            return None
        try:
            scores = nbv.score_views(self._current_pose, remaining, model, self._approach_attempts)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
            self._reasons.append("nbv_configuration_invalid")
            self._nbv_decisions.append({"error": str(exc)})
            return None
        best = max(scores, key=lambda score: score["score"])
        decision = {"round": self._approach_attempts + 1, "scores": scores,
                    "provenance": model["provenance"], "selected_view": None}
        self._nbv_decisions.append(decision)
        if best["information_gain"] <= 0:
            self._reasons.append("no_positive_information_gain")
            return None
        decision["selected_view"] = best["view_id"]
        self._view_decisions.append({"round": self._approach_attempts + 1,
                                     "method": "nbv", "selected_view": best["view_id"]})
        return next(pair for pair in remaining if pair[0] == best["view_id"])

    def try_approach(self, item: Dict[str, Any]) -> bool:
        """Use configured order by default; explicit algorithms require valid NBV inputs."""
        views = item.get("alt_views", [])
        remaining = [(view.get("label", "view_" + str(index)), view) for index, view in enumerate(views)]
        if len({key for key, view in remaining}) != len(remaining):
            self._reasons.append("duplicate_view_id")
            return False
        approach_normal = False
        while remaining:
            if self._approach_attempts >= self.max_approach_attempts or self._budget_used >= rules.MAX_EXPLORATION_BUDGET:
                self._reasons.extend(("approach_limit_reached", "exploration_budget_exhausted"))
                break
            selected = self._select_view(remaining)
            if selected is None:
                break
            remaining.remove(selected)
            view_id, view = selected
            self._reserve_observation()
            self._approach_attempts += 1
            move = self._call("move_to", target_pose=Pose2D(**view["pose"]), mode=NavigationMode.CAREFUL)
            if move is None or move.reached is not True or move.error_message:
                self._reasons.append("approach_unreachable")
                continue
            # Static labels name viewpoints, not tool commands. Always observe after moving.
            is_zoom = "algorithm" in self.profile and "zoom" in view_id
            result = self._zoom(item) if is_zoom else self._observe(item)
            predicate = rules.zoom_normal if is_zoom else rules.observation_normal
            if result is not None and predicate(result, item, rules.MIN_L1_CONFIDENCE):
                if rules.minimum_rank(item) <= 1 and not self._visual_conflict(item):
                    method = "NBV" if "algorithm" in self.profile else "预设视点"
                    self._finish(item, EvidenceLevel.L1_APPROACH,
                                 min(det.confidence for det in result.detections), method + "取证达到 L1 门槛")
                    return True
            elif result is not None and predicate(result, item) and rules.minimum_rank(item) <= 1:
                self._reasons.append("visual_confidence_below_l1")
            if result is not None and predicate(result, item) and rules.minimum_rank(item) >= 2:
                approach_normal = True
                break

        if not approach_normal and self._bbox() is not None and self._reserve_observation():
            zoom = self._zoom(item)
            if (zoom is not None and rules.zoom_normal(zoom, item, rules.MIN_L1_CONFIDENCE)
                    and rules.minimum_rank(item) <= 1 and not self._visual_conflict(item)):
                self._finish(item, EvidenceLevel.L1_APPROACH,
                             min(det.confidence for det in zoom.detections), "局部变焦达到 L1 门槛")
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
                    supported.append(device)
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
            if "algorithm" in self.profile and "fusion" in self.algorithm:
                model = self.algorithm.get("fusion")
                try:
                    self._fusion_result = fusion.fuse_normal_sources(supported, model)
                except (ValueError, KeyError, TypeError, AttributeError) as exc:
                    self._fusion_result = {"status": "configuration_invalid", "error": str(exc)}
                    self._reasons.append("fusion_configuration_invalid")
                    return False
                if self._fusion_result["status"] == "conflict":
                    self._reasons.append("ds_conflict_limit_reached")
                    return False
                confidence = self._fusion_result["confidence"]
                if confidence < rules.MIN_L2_CONFIDENCE:
                    self._reasons.append("fused_confidence_below_l2")
                    return False
                self._finish(item, EvidenceLevel.L2_CROSS, confidence,
                             "视觉与燃气证据一致，DS 融合正常信任度达到 L2 门槛")
                return True
            elif "algorithm" in self.profile:
                self._reasons.append("fusion_configuration_missing")
                return False
            else:
                # Telemetry has no calibrated confidence: retain visual confidence only.
                reason = ("视觉正常证据与未过期燃气读数交叉一致（ppm < 50）"
                          if supported == ["gas_ppm"]
                          else "视觉正常证据与多模态交叉信源核验一致（" + ", ".join(supported) + "）")
                self._finish(item, EvidenceLevel.L2_CROSS, confidence, reason)
                return True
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
            self._reserve_observation()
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
