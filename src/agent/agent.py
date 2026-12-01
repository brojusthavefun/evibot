"""Bounded evidence loop with auditable L0-L3 transitions."""

import math
import time
from copy import deepcopy
from dataclasses import asdict, is_dataclass
from typing import Any, Callable, Dict, List, Optional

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
    def __init__(
        self,
        claw: RobotClawInterface,
        profile: Dict[str, Any],
        checklist: List[Dict[str, Any]],
        should_stop: Optional[Callable[[], bool]] = None,
    ):
        self.claw = claw
        self.profile = profile
        self.checklist = checklist
        self.should_stop = should_stop
        self.inspection_strategy = profile.get("inspection_strategy", "evidence")
        if self.inspection_strategy not in ("fixed_glance", "evidence", "belief_pomdp"):
            raise ValueError("Unknown inspection strategy: " + str(self.inspection_strategy))
        self.algorithm = profile.get("algorithm", {})
        if not isinstance(self.algorithm, dict):
            raise ValueError("Algorithm configuration must be an object")
        self.max_approach_attempts = rules.MAX_APPROACH_ATTEMPTS
        self.evidence_history: List[EvidenceRecord] = []
        self._reset_item()

    def _is_stopped(self) -> bool:
        return bool(self.should_stop is not None and self.should_stop())

    def _reset_item(self):
        self._trace = []
        self._reasons = []
        self._visuals = []
        self._zooms = []
        self._last_obs = None
        self._approach_attempts = 0
        self._budget_used = 0
        self._nbv_decisions = []
        self._pomdp_decisions = []
        self._belief = {"normal": 0.5, "hazard": 0.5}
        self._belief_trajectory = []
        self._fusion_result = None
        self._current_pose = None
        self._last_human_answer = None

    def _record_belief(self, source: str, likelihood: Dict[str, float]) -> None:
        prior = dict(self._belief)
        posterior = fusion.bayesian_update(prior, likelihood)
        self._belief = posterior
        self._belief_trajectory.append({
            "step": len(self._trace),
            "source": source,
            "prior": prior,
            "likelihood": dict(likelihood),
            "posterior": dict(posterior),
            "entropy": nbv.entropy(posterior),
            "provenance": fusion.OBSERVATION_LIKELIHOOD_PROVENANCE,
        })

    def _reserve_observation(self):
        if self._budget_used >= rules.MAX_EXPLORATION_BUDGET:
            self._reasons.append("exploration_budget_exhausted")
            return False
        self._budget_used += 1
        return True

    def _voice_answer_suffix(self) -> str:
        """L2 结论文案附上人员原话：报告里直接看到"清醒应答并拒绝帮助"的依据，而不是笼统的"人员正常"。"""
        answer = self._last_human_answer
        if not isinstance(answer, str) or not answer.strip():
            return ""
        return "，人员应答「" + answer.strip() + "」"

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
        reason_codes = list(dict.fromkeys(self._reasons))
        details = {"trace": snapshot(self._trace), "reason_codes": reason_codes,
                   # 异常线索与"未确认"正交：等级不变，但线索单独列出，供 UI/报告分开呈现
                   "abnormal_clues": rules.abnormal_clues(reason_codes),
                   "approach_attempts": self._approach_attempts,
                   "tool_calls": len(self._trace), "min_level": item.get("min_level"),
                   "algorithm_version": rules.ALGORITHM_VERSION,
                   "spec_reference": rules.SPEC_REFERENCE,
                   "budget": {"used": self._budget_used, "limit": rules.MAX_EXPLORATION_BUDGET},
                   "nbv_decisions": snapshot(self._nbv_decisions),
                   "belief": snapshot(self._belief),
                   "belief_trajectory": snapshot(self._belief_trajectory),
                   "pomdp_decisions": snapshot(self._pomdp_decisions),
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
            self._record_belief("observe", fusion.visual_observation_likelihood(obs, item))
            if not rules.observation_normal(obs, item) and not rules.visual_present_ambiguous(obs, item):
                self._reasons.append("visual_insufficient")
        return obs

    def _normal_visual_confidence(self, item):
        values = [min(det.confidence for det in obs.detections)
                  for obs in self._visuals if rules.observation_normal(obs, item)]
        values.extend(min(det.confidence for det in zoom.detections)
                      for zoom in self._zooms if rules.zoom_normal(zoom, item))
        return min(values) if values else None

    def _visual_conflict(self, item):
        return any(
            rules.observation_quality(obs)
            and not rules.observation_normal(obs, item)
            and not rules.visual_present_ambiguous(obs, item)
            for obs in self._visuals
        ) or any(
            zoom.is_valid and not zoom.error_message
            and rules.detections_confident(zoom.detections)
            and not rules.zoom_normal(zoom, item)
            for zoom in self._zooms
        )

    def _has_visual_abnormal_clue(self, item) -> bool:
        return any(
            rules.observation_has_abnormal_entity(obs, item)
            for obs in self._visuals
        ) or any(
            rules.observation_has_abnormal_entity(zoom, item)
            for zoom in self._zooms
        )

    def _record_visual_l3_clue(self, item) -> None:
        if self._visual_conflict(item):
            self._reasons.append("visual_conflict")
        elif self._has_visual_abnormal_clue(item):
            self._reasons.append("visual_abnormal_detected")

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
            self._record_belief("zoom_in", fusion.visual_observation_likelihood(zoom, item))
            if not rules.zoom_normal(zoom, item):
                self._reasons.append("zoom_insufficient")
        return zoom

    def _select_view(self, remaining):
        model = self.algorithm.get("nbv")
        if model is None:
            self._reasons.append("nbv_configuration_missing")
            return None
        try:
            mode = model.get("mode", "eig_predicted")
            if mode == "heuristic_pose_cost":
                if not isinstance(model.get("provenance"), str) or not model["provenance"].strip():
                    raise ValueError("NBV parameter provenance is required")
                scores = [
                    {
                        "view_id": view_id,
                        "information_gain": None,
                        "cost": nbv.action_cost(self._current_pose, Pose2D(**view["pose"]), model["cost"]),
                        "score": None,
                    }
                    for view_id, view in remaining
                ]
                for entry in scores:
                    entry["score"] = 1.0 / entry["cost"]
                best = min(scores, key=lambda entry: entry["cost"])
                decision = {
                    "round": self._approach_attempts + 1,
                    "mode": "heuristic_pose_cost",
                    "calibrated_eig": False,
                    "scores": scores,
                    "provenance": model["provenance"],
                    "selected_view": best["view_id"],
                }
                self._nbv_decisions.append(decision)
                return next(pair for pair in remaining if pair[0] == best["view_id"])
            if mode != "eig_predicted":
                raise ValueError("Unknown NBV mode: " + str(mode))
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
        return next(pair for pair in remaining if pair[0] == best["view_id"])

    def try_approach(self, item: Dict[str, Any]) -> bool:
        """Choose unused views by explicit IG/cost models; all attempts share one budget."""
        views = item.get("alt_views", [])
        remaining = [(view.get("label", "view_" + str(index)), view) for index, view in enumerate(views)]
        if len({key for key, view in remaining}) != len(remaining):
            self._reasons.append("duplicate_view_id")
            return False
        approach_normal = False
        while remaining:
            if self._is_stopped():
                self._reasons.append("operator_stop_requested")
                return False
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
            if self._is_stopped():
                self._reasons.append("operator_stop_requested")
                return False
            if move is None or move.reached is not True or move.error_message:
                self._reasons.append("approach_unreachable")
                continue
            is_zoom = "zoom" in view_id
            result = self._zoom(item) if is_zoom else self._observe(item)
            if self._is_stopped():
                self._reasons.append("operator_stop_requested")
                return False
            predicate = rules.zoom_normal if is_zoom else rules.observation_normal
            if result is not None and predicate(result, item, rules.MIN_L1_CONFIDENCE):
                if rules.minimum_rank(item) <= 1 and not self._visual_conflict(item):
                    self._finish(item, EvidenceLevel.L1_APPROACH,
                                 min(det.confidence for det in result.detections), "NBV 取证达到 L1 门槛")
                    return True
            elif result is not None and predicate(result, item) and rules.minimum_rank(item) <= 1:
                self._reasons.append("visual_confidence_below_l1")
            if result is not None and predicate(result, item) and rules.minimum_rank(item) >= 2:
                approach_normal = True
                break

        if not self._is_stopped() and not approach_normal and self._bbox() is not None and self._reserve_observation():
            zoom = self._zoom(item)
            if (zoom is not None and rules.zoom_normal(zoom, item, rules.MIN_L1_CONFIDENCE)
                    and rules.minimum_rank(item) <= 1 and not self._visual_conflict(item)):
                self._finish(item, EvidenceLevel.L1_APPROACH,
                             min(det.confidence for det in zoom.detections), "局部变焦达到 L1 门槛")
                return True
        if not views:
            self._reasons.append("no_alternate_views")
        return False

    def _query_cross_source(self, item: Dict[str, Any], source: str):
        device = rules.gas_device(item, source)
        spec = rules.iot_spec(item, source)
        if device:
            result = self._call("query_iot", device_id=device, metric="ppm")
            self._record_belief("query_iot:" + device, fusion.iot_observation_likelihood(result, item, source))
            if result is not None and rules.gas_normal(result, device):
                return True, device
            self._reasons.append("gas_stale_invalid_or_abnormal")
            return False, None
        if spec is not None:
            dev_id, metric, low, high = spec
            result = self._call("query_iot", device_id=dev_id, metric=metric)
            self._record_belief("query_iot:" + source, fusion.iot_observation_likelihood(result, item, source))
            if result is not None and rules.iot_normal(result, dev_id, metric, low, high):
                return True, source
            self._reasons.append("iot_stale_invalid_or_abnormal:" + source)
            return False, None
        if source == "ask_human_voice":
            is_l3_item = (rules.minimum_rank(item) == 3)
            question = ("您好，请问身体有不适吗？" if is_l3_item
                        else "请问现场有异常情况吗？")
            result = self._call("ask_human", question=question, timeout_s=5.0)
            self._record_belief("ask_human", fusion.human_observation_likelihood(result))
            if not is_l3_item and result is not None and rules.human_normal(result):
                self._last_human_answer = result.answer
                return True, "ask_human_voice"
            # 区分"异常线索"（human_requests_help / human_reports_abnormal）与"未确认"（no_response / uncertain）
            self._reasons.append(rules.human_reason_code(result))
            return False, None
        self._reasons.append("cross_rule_missing:" + source)
        return False, None

    def try_cross(self, item: Dict[str, Any]) -> bool:
        """Cross-validate visual evidence with configured IoT telemetry and voice inquiry."""
        sources = list(dict.fromkeys(item.get("cross_sources", [])))
        if not sources:
            self._reasons.append("no_cross_sources")
            return False
        supported = []
        unresolved = False
        for source in sources:
            if self._is_stopped():
                self._reasons.append("operator_stop_requested")
                return False
            ok, tag = self._query_cross_source(item, source)
            if ok:
                supported.append(tag)
            else:
                unresolved = True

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
                fusion_mode = model.get("mode", "ds") if isinstance(model, dict) else None
                if fusion_mode == "rule_cross":
                    provenance = model.get("provenance")
                    if not isinstance(provenance, str) or not provenance.strip():
                        self._fusion_result = {"status": "configuration_invalid",
                                               "error": "Fusion calibration provenance is required"}
                        self._reasons.append("fusion_configuration_invalid")
                        return False
                    self._fusion_result = {
                        "status": "ok",
                        "mode": "rule_cross",
                        "calibrated": False,
                        "confidence": confidence,
                        "sources": list(supported),
                        "provenance": provenance,
                    }
                    if confidence < rules.MIN_L2_CONFIDENCE:
                        self._reasons.append("visual_confidence_below_l2")
                        return False
                    self._finish(
                        item,
                        EvidenceLevel.L2_CROSS,
                        confidence,
                        "视觉正常证据与多模态规则交叉核验一致（rule_cross 未做概率融合: " + ", ".join(supported) + "）"
                        + self._voice_answer_suffix(),
                    )
                    return True
                if fusion_mode != "ds":
                    self._fusion_result = {"status": "configuration_invalid",
                                           "error": "Unknown fusion mode: " + str(fusion_mode)}
                    self._reasons.append("fusion_configuration_invalid")
                    return False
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

    def _run_pomdp_item(self, item: Dict[str, Any]) -> None:
        self._belief = fusion.initial_belief(item)
        rank = rules.minimum_rank(item)
        if rank is None:
            self._reasons.append("minimum_level_missing_or_unknown")
            self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0, "最低证据等级缺失或未知，无法确认")
            return
        move = self._call("move_to", target_pose=Pose2D(**item["pose"]), mode=NavigationMode.FAST)
        if self._is_stopped():
            self._reasons.append("operator_stop_requested")
            self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0, "任务被操作员停止，未确认并升级人工")
            return
        if move is None or move.reached is not True or move.error_message:
            self._reasons.append("initial_navigation_failed")
            self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0, "巡检位不可达，未取得现场观察，升级人工")
            return

        self._reserve_observation()
        obs = self._observe(item)
        if self._is_stopped():
            self._reasons.append("operator_stop_requested")
            self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0, "任务被操作员停止，未确认并升级人工")
            return
        if obs is not None and self.satisfied(obs, item) and self._belief["normal"] >= rules.MIN_VISUAL_CONFIDENCE:
            self._finish(item, EvidenceLevel.L0_GLANCE, self._belief["normal"],
                         "POMDP 在线信念直接越过 L0 门槛，早停结案")
            return

        remaining_views = [(view.get("label", "view_" + str(i)), view)
                           for i, view in enumerate(item.get("alt_views", []))]
        remaining_sources = list(dict.fromkeys(item.get("cross_sources", [])))
        supported_sources = []
        failed_sources = False
        zoom_used = False
        cost_cfg = (self.algorithm.get("nbv") or {}).get("cost")

        while True:
            if self._is_stopped():
                self._reasons.append("operator_stop_requested")
                break
            has_clear_aliasing = any(rules.visual_present_ambiguous(v, item) for v in self._visuals)
            visual_disambiguates = (
                (item.get("pomdp") or {}).get("visual_disambiguates", True)
                and not has_clear_aliasing
            )
            can_move_more = (
                self._budget_used < rules.MAX_EXPLORATION_BUDGET
                and self._approach_attempts < self.max_approach_attempts
            )
            can_zoom = (
                not zoom_used
                and self._budget_used < rules.MAX_EXPLORATION_BUDGET
                and self._bbox() is not None
                and (
                    (self._last_obs is not None and self._last_obs.occlusion < rules.MAX_OCCLUSION)
                    or not remaining_views
                )
            )
            candidates = nbv.score_pomdp_actions(
                self._current_pose,
                self._belief,
                remaining_views if can_move_more else [],
                can_zoom,
                remaining_sources,
                visual_disambiguates=visual_disambiguates,
                cost_cfg=cost_cfg,
            )
            if not candidates or candidates[0]["score"] <= 0.0:
                self._reasons.append("pomdp_zero_voi_stop")
                break

            best = candidates[0]
            self._pomdp_decisions.append({
                "belief_before": dict(self._belief),
                "selected_action": best["action_type"] + ":" + best["action_id"],
                "candidates": [
                    {"action": c["action_type"] + ":" + c["action_id"],
                     "ig": c["information_gain"], "cost": c["cost"], "score": c["score"]}
                    for c in candidates
                ],
            })

            if best["action_type"] == "move_view":
                remaining_views = [pair for pair in remaining_views if pair[0] != best["action_id"]]
                self._reserve_observation()
                self._approach_attempts += 1
                step_move = self._call("move_to", target_pose=Pose2D(**best["view"]["pose"]), mode=NavigationMode.CAREFUL)
                if step_move is None or step_move.reached is not True or step_move.error_message:
                    self._reasons.append("approach_unreachable")
                    continue
                if "zoom" in best["action_id"]:
                    zoom_used = True
                    self._zoom(item)
                else:
                    self._observe(item)
            elif best["action_type"] == "zoom_in":
                zoom_used = True
                self._reserve_observation()
                self._zoom(item)
            else:
                remaining_sources.remove(best["action_id"])
                ok, tag = self._query_cross_source(item, best["action_id"])
                if ok:
                    supported_sources.append(tag)
                else:
                    failed_sources = True

            if self._is_stopped():
                self._reasons.append("operator_stop_requested")
                break
            if self._visual_conflict(item):
                self._reasons.append("visual_conflict")
                break
            if failed_sources or self._belief["hazard"] >= 0.70:
                self._reasons.append("pomdp_hazard_or_source_failed")
                break

            has_clear_aliasing = any(rules.visual_present_ambiguous(v, item) for v in self._visuals)
            visual_normal_conf = self._normal_visual_confidence(item)
            visual_gate_ok = (visual_normal_conf is not None) or (
                has_clear_aliasing and bool(supported_sources) and not remaining_sources
            )
            if rank == 3:
                continue
            if rank <= 1 and not item.get("cross_sources") and visual_normal_conf is not None:
                if visual_normal_conf >= rules.MIN_L1_CONFIDENCE and self._belief["normal"] >= rules.MIN_L1_CONFIDENCE:
                    self._finish(item, EvidenceLevel.L1_APPROACH, self._belief["normal"],
                                 "POMDP 在线信念更新越过 L1 门槛，早停结案")
                    return
            if (rank <= 2 and item.get("cross_sources") and not remaining_sources
                    and supported_sources and visual_gate_ok
                    and self._belief["normal"] >= rules.MIN_L2_CONFIDENCE):
                self._finish(item, EvidenceLevel.L2_CROSS, self._belief["normal"],
                             "POMDP 多模态在线信念更新越过 L2 门槛（" + ", ".join(supported_sources) + "）"
                             + self._voice_answer_suffix())
                return

        if rank == 3:
            self._reasons.append("minimum_requires_l3")
        self._record_visual_l3_clue(item)
        self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0,
                     rules.l3_headline(self._reasons, default="POMDP 信念未达安全门槛，显式未确认并升级人工")
                     + "；" + "; ".join(dict.fromkeys(self._reasons)))

    def run(self) -> List[EvidenceRecord]:
        self.evidence_history = []
        for item in self.checklist:
            if self._is_stopped():
                break
            if hasattr(self.claw, "set_active_item"):
                self.claw.set_active_item(item.get("id"))
            self._reset_item()
            if self.inspection_strategy == "belief_pomdp":
                self._run_pomdp_item(item)
                continue
            self._belief = fusion.initial_belief(item)
            if rules.minimum_rank(item) is None:
                self._reasons.append("minimum_level_missing_or_unknown")
                self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0, "最低证据等级缺失或未知，无法确认")
                continue
            move = self._call("move_to", target_pose=Pose2D(**item["pose"]), mode=NavigationMode.FAST)
            if self._is_stopped():
                self._reasons.append("operator_stop_requested")
                self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0, "任务被操作员停止，未取得完整确认，中止后续巡检")
                break
            if move is None or move.reached is not True or move.error_message:
                self._reasons.append("initial_navigation_failed")
                self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0, "巡检位不可达，未取得现场观察，升级人工")
                continue
            self._reserve_observation()
            obs = self._observe(item)
            if self._is_stopped():
                self._reasons.append("operator_stop_requested")
                self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0, "任务被操作员停止，未完成确认，中止后续巡检")
                break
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
            self._record_visual_l3_clue(item)
            self._finish(item, EvidenceLevel.L3_UNCONFIRMED, 0.0,
                         rules.l3_headline(self._reasons) + "；" + "; ".join(dict.fromkeys(self._reasons)))
            if self._is_stopped():
                break
        return list(self.evidence_history)
