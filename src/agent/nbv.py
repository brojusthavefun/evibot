"""Chapter 5 entropy/cost scoring with explicit predicted distributions."""

import math

from .rules import finite_number


TOLERANCE = 1e-9


def distribution(values):
    if not isinstance(values, dict) or set(values) != {"normal", "hazard"}:
        raise ValueError("Expected normal/hazard distribution")
    if any(not finite_number(value) or not 0 <= value <= 1 for value in values.values()):
        raise ValueError("Invalid probability")
    if not math.isclose(sum(values.values()), 1.0, abs_tol=TOLERANCE, rel_tol=0):
        raise ValueError("Probabilities must sum to one")
    return values


def entropy(probabilities):
    return -sum(value * math.log2(value) for value in distribution(probabilities).values() if value)


def information_gain(prior, outcomes):
    prior = distribution(prior)
    if not isinstance(outcomes, list) or not outcomes:
        raise ValueError("Predicted outcomes are required")
    total = 0.0
    marginals = {"normal": 0.0, "hazard": 0.0}
    conditional_entropy = 0.0
    for outcome in outcomes:
        weight = outcome["probability"]
        if not finite_number(weight) or not 0 <= weight <= 1:
            raise ValueError("Invalid outcome probability")
        posterior = distribution(outcome["posterior"])
        total += weight
        conditional_entropy += weight * entropy(posterior)
        for state in marginals:
            marginals[state] += weight * posterior[state]
    if not math.isclose(total, 1.0, abs_tol=TOLERANCE, rel_tol=0):
        raise ValueError("Outcome probabilities must sum to one")
    if any(not math.isclose(marginals[state], prior[state], abs_tol=TOLERANCE, rel_tol=0)
           for state in marginals):
        raise ValueError("Predicted posteriors disagree with prior marginals")
    return max(0.0, entropy(prior) - conditional_entropy)


def action_cost(current_pose, target_pose, coefficients):
    for key in ("alpha", "beta", "gamma", "settle_s"):
        value = coefficients[key]
        if not finite_number(value) or value < 0:
            raise ValueError("Cost coefficients must be finite and nonnegative")
    if any(not finite_number(value) for pose in (current_pose, target_pose)
           for value in (pose.x, pose.y, pose.theta)):
        raise ValueError("Invalid action pose")
    cost = (coefficients["alpha"] * math.hypot(current_pose.x - target_pose.x, current_pose.y - target_pose.y)
            + coefficients["beta"] * abs(current_pose.theta - target_pose.theta)
            + coefficients["gamma"] * coefficients["settle_s"])
    if not math.isfinite(cost) or cost <= 0:
        raise ValueError("Action cost must be positive; no implicit epsilon is supplied")
    return cost


def score_views(current_pose, views, model, round_index):
    from src.robotclaw.interface import Pose2D

    if not isinstance(model.get("provenance"), str) or not model["provenance"].strip():
        raise ValueError("NBV parameter provenance is required")
    prediction = model["rounds"][round_index]
    scores = []
    for view_id, view in views:
        gain = information_gain(prediction["prior"], prediction["predictions"][view_id])
        cost = action_cost(current_pose, Pose2D(**view["pose"]), model["cost"])
        scores.append({"view_id": view_id, "information_gain": gain,
                       "cost": cost, "score": gain / cost})
    return scores


DEFAULT_POMDP_COST = {"alpha": 1.0, "beta": 0.5, "gamma": 1.0, "settle_s": 0.3}


def _bayes_channel_outcomes(prior, sensitivity, specificity):
    """Construct exact Bayes-consistent binary observation outcomes from current belief."""
    p_n = float(prior["normal"])
    p_h = float(prior["hazard"])
    p_pos = p_n * sensitivity + p_h * (1.0 - specificity)
    p_neg = 1.0 - p_pos
    outcomes = []
    if p_pos > TOLERANCE:
        outcomes.append({
            "probability": p_pos,
            "posterior": {
                "normal": (p_n * sensitivity) / p_pos,
                "hazard": (p_h * (1.0 - specificity)) / p_pos,
            },
        })
    if p_neg > TOLERANCE:
        outcomes.append({
            "probability": p_neg,
            "posterior": {
                "normal": (p_n * (1.0 - sensitivity)) / p_neg,
                "hazard": (p_h * specificity) / p_neg,
            },
        })
    return outcomes


def score_pomdp_actions(
    current_pose,
    belief,
    remaining_views,
    can_zoom,
    remaining_sources,
    visual_disambiguates=True,
    cost_cfg=None,
):
    """Rank candidate POMDP actions (viewpoint moves, zoom, IoT, voice) by live EIG / Cost."""
    from src.robotclaw.interface import Pose2D

    belief = distribution(belief)
    cfg = dict(DEFAULT_POMDP_COST if cost_cfg is None else cost_cfg)
    base_time = cfg["gamma"] * cfg["settle_s"]
    if base_time <= 0.0:
        raise ValueError("Positive settle cost is required for POMDP scoring")

    candidates = []
    for view_id, view in remaining_views:
        cost = action_cost(current_pose, Pose2D(**view["pose"]), cfg)
        if not visual_disambiguates:
            gain = 0.0
        else:
            gain = information_gain(belief, _bayes_channel_outcomes(belief, 0.90, 0.90))
        candidates.append({
            "action_type": "move_view",
            "action_id": view_id,
            "view": view,
            "information_gain": gain,
            "cost": cost,
            "score": gain / cost,
        })

    if can_zoom:
        cost = max(0.05, base_time * 0.8)
        gain = (
            information_gain(belief, _bayes_channel_outcomes(belief, 0.88, 0.88))
            if visual_disambiguates
            else 0.0
        )
        candidates.append({
            "action_type": "zoom_in",
            "action_id": "zoom_in",
            "information_gain": gain,
            "cost": cost,
            "score": gain / cost,
        })

    for source in remaining_sources:
        is_voice = source == "ask_human_voice"
        cost = max(0.05, base_time * (0.9 if is_voice else 0.5))
        sens = 0.94 if is_voice else 0.90
        gain = information_gain(belief, _bayes_channel_outcomes(belief, sens, sens))
        candidates.append({
            "action_type": "ask_human" if is_voice else "query_iot",
            "action_id": source,
            "information_gain": gain,
            "cost": cost,
            "score": gain / cost,
        })

    candidates.sort(key=lambda entry: entry["score"], reverse=True)
    return candidates
