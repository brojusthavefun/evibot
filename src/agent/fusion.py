"""Chapter 5 Bayesian update and binary-frame Dempster-Shafer combination."""

import math

from .nbv import distribution
from .rules import DS_CONFLICT_LIMIT, finite_number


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
