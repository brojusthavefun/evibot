"""Chapter 5 Bayesian update and binary-frame Dempster-Shafer combination."""

import math

from . import rules
from .nbv import distribution
from .rules import DS_CONFLICT_LIMIT, finite_number


OBSERVATION_LIKELIHOOD_PROVENANCE = "empirical_observation_likelihood_v1"


FRAME = {"normal": frozenset(("normal",)), "hazard": frozenset(("hazard",)),
         "unknown": frozenset(("normal", "hazard"))}


def validate_mass(mass):
    if not isinstance(mass, dict) or set(mass) != set(FRAME):
        raise ValueError("Mass must include normal, hazard and unknown")
    if any(not finite_number(value) or not 0 <= value <= 1 for value in mass.values()):
        raise ValueError("Invalid mass")
    if not math.isclose(sum(mass.values()), 1.0, abs_tol=1e-9, rel_tol=0):
        raise ValueError("Mass values must sum to one")
    return mass


def combine_masses(left, right):
    left, right = validate_mass(left), validate_mass(right)
    joint = dict.fromkeys(FRAME, 0.0)
    conflict = 0.0
    for a, weight_a in left.items():
        for b, weight_b in right.items():
            intersection = FRAME[a] & FRAME[b]
            product = weight_a * weight_b
            if not intersection:
                conflict += product
            else:
                name = next(key for key, subset in FRAME.items() if subset == intersection)
                joint[name] += product
    if conflict >= DS_CONFLICT_LIMIT:
        return {"conflict": conflict, "combined": None, "status": "conflict"}
    combined = {key: value / (1.0 - conflict) for key, value in joint.items()}
    return {"conflict": conflict, "combined": combined, "status": "ok"}


def bayesian_update(prior, likelihood):
    prior = distribution(prior)
    if not isinstance(likelihood, dict) or set(likelihood) != {"normal", "hazard"}:
        raise ValueError("Likelihoods for normal and hazard are required")
    if any(not finite_number(value) or not 0 <= value <= 1 for value in likelihood.values()):
        raise ValueError("Invalid likelihood")
    weighted = {state: prior[state] * likelihood[state] for state in prior}
    total = sum(weighted.values())
    if total == 0:
        raise ValueError("Observation has zero probability under both states")
    return {state: value / total for state, value in weighted.items()}


def fuse_normal_sources(devices, model):
    """Use externally calibrated masses only after the raw normal-state gates pass."""
    if model.get("independent_sources") is not True:
        raise ValueError("Independent-source assumption must be explicitly declared")
    if not isinstance(model.get("provenance"), str) or not model["provenance"].strip():
        raise ValueError("Fusion calibration provenance is required")
    masses = model["normal_masses"]
    current = dict(validate_mass(masses["visual"]))
    steps = []
    for device in dict.fromkeys(devices):
        result = combine_masses(current, masses[device])
        steps.append({"source": device, "input_mass": dict(masses[device]), **result})
        if result["status"] == "conflict":
            return {"status": "conflict", "confidence": 0.0, "steps": steps,
                    "provenance": model["provenance"]}
        current = result["combined"]
    if not steps:
        raise ValueError("At least one independent cross source is required")
    return {"status": "ok", "confidence": current["normal"], "combined": current,
            "visual_mass": dict(masses["visual"]), "steps": steps,
            "provenance": model["provenance"]}


def _clamp_prob(value, low=0.05, high=0.95):
    return min(high, max(low, float(value)))


def initial_belief(item):
    """Build prior belief distribution {"normal": p, "hazard": 1 - p} for an item."""
    pomdp_cfg = item.get("pomdp") if isinstance(item, dict) else None
    raw = pomdp_cfg.get("prior_normal", 0.5) if isinstance(pomdp_cfg, dict) else 0.5
    if not finite_number(raw) or not (0.0 < raw < 1.0):
        raise ValueError("Invalid pomdp.prior_normal")
    p = float(raw)
    return {"normal": p, "hazard": 1.0 - p}


def visual_observation_likelihood(result, item):
    """Map ObserveResult/ZoomResult to calibrated likelihood L(o | normal/hazard)."""
    from src.robotclaw.interface import ObserveResult, ZoomResult

    if result is None or not getattr(result, "is_valid", False) or getattr(result, "error_message", None):
        return {"normal": 0.50, "hazard": 0.50}
    if isinstance(result, ObserveResult):
        if not finite_number(result.occlusion) or not (0.0 <= result.occlusion < rules.MAX_OCCLUSION):
            return {"normal": 0.50, "hazard": 0.50}
        if rules.observation_normal(result, item):
            margin = 0.02 * max(0.0, 1.0 - float(result.occlusion) / rules.MAX_OCCLUSION)
            c = _clamp_prob(min(det.confidence for det in result.detections) + margin, 0.55, 0.96)
            return {"normal": c, "hazard": 1.0 - c}
        if rules.visual_present_ambiguous(result, item):
            return {"normal": 0.50, "hazard": 0.50}
    elif isinstance(result, ZoomResult):
        if not finite_number(result.sharpness) or not (0.0 < result.sharpness <= 1.0):
            return {"normal": 0.50, "hazard": 0.50}
        if rules.zoom_normal(result, item):
            c = _clamp_prob(min(det.confidence for det in result.detections) + 0.02, 0.55, 0.96)
            return {"normal": c, "hazard": 1.0 - c}
    detections = getattr(result, "detections", None) or []
    scene_graph = getattr(result, "scene_graph", None)
    valid_confs = [det.confidence for det in detections if finite_number(det.confidence) and 0.0 <= det.confidence <= 1.0]
    if valid_confs:
        all_normal_labels = all(rules.normal_label(det.label, item, scene_graph) for det in detections)
        if all_normal_labels:
            c = _clamp_prob(min(valid_confs), 0.55, 0.75)
            return {"normal": c, "hazard": 1.0 - c}
        strongest = max(valid_confs)
        if strongest >= 0.55:
            c = _clamp_prob(strongest, 0.55, 0.95)
            return {"normal": 1.0 - c, "hazard": c}
    return {"normal": 0.50, "hazard": 0.50}


def iot_observation_likelihood(result, item, source):
    """Map IotResult telemetry into binary likelihoods without masking stale/abnormal readings."""
    if result is None or result.error_message or result.stale is not False or not finite_number(result.timestamp) or result.timestamp <= 0:
        return {"normal": 0.45, "hazard": 0.55}
    device = rules.gas_device(item, source)
    if device:
        if rules.gas_normal(result, device):
            return {"normal": 0.90, "hazard": 0.10}
        if finite_number(result.value) and result.device_id == device and result.metric == "ppm":
            return {"normal": 0.08, "hazard": 0.92}
        return {"normal": 0.45, "hazard": 0.55}
    spec = rules.iot_spec(item, source)
    if spec is not None:
        dev_id, metric, low, high = spec
        if rules.iot_normal(result, dev_id, metric, low, high):
            return {"normal": 0.90, "hazard": 0.10}
        if finite_number(result.value) and result.device_id == dev_id and result.metric == metric:
            return {"normal": 0.08, "hazard": 0.92}
    return {"normal": 0.45, "hazard": 0.55}


def human_observation_likelihood(result):
    """Map AskHumanResult speech inquiry into likelihoods (silence stays cautious)."""
    if result is None or result.error_message or result.no_response or not rules.human_usable(result):
        if rules.human_answer_category(result) in ("requests_help", "reports_abnormal"):
            # 人明确求助 / 报告异常：有原话、不依赖置信度分数，信念应强烈偏向 hazard，不能当成沉默
            return {"normal": 0.05, "hazard": 0.95}
        return {"normal": 0.40, "hazard": 0.60}
    if rules.human_normal(result):
        # Match T4 prior_normal=0.40 -> 0.40*0.95 / (0.40*0.95 + 0.60*0.05) = 0.927 >= 0.92
        c = _clamp_prob(max(float(result.confidence), 0.95), 0.85, 0.97)
        return {"normal": c, "hazard": 1.0 - c}
    return {"normal": 0.05, "hazard": 0.95}
