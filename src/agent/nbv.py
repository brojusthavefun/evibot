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
