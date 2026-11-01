"""Evidence predicates: chapter 5 table takes precedence over its pseudocode."""

import math

from src.robotclaw.interface import EvidenceLevel


MAX_OCCLUSION = 0.20
MIN_VISUAL_CONFIDENCE = 0.85
MIN_L1_CONFIDENCE = 0.90
MIN_L2_CONFIDENCE = 0.92
DS_CONFLICT_LIMIT = 0.35
MAX_EXPLORATION_BUDGET = 3
ALGORITHM_VERSION = "chapter5-table-v1"
SPEC_REFERENCE = "docs/chapter5_algorithm_design.md@56cb685"
MAX_APPROACH_ATTEMPTS = 2
GAS_NORMAL_PPM = 50.0
HUMAN_MIN_CONFIDENCE = 0.8


def finite_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def minimum_rank(item):
    level = item.get("min_level")
    if isinstance(level, EvidenceLevel):
        level = level.value
    for rank, member in enumerate(EvidenceLevel):
        if level in ("L" + str(rank), member.value):
            return rank
    return None


def observation_quality(obs, min_confidence=MIN_VISUAL_CONFIDENCE):
    return (obs.is_valid is True and not obs.error_message
            and finite_number(obs.occlusion) and 0 <= obs.occlusion < MAX_OCCLUSION
            and detections_confident(obs.detections, min_confidence))


def detections_confident(detections, min_confidence=MIN_VISUAL_CONFIDENCE):
    return bool(detections) and all(
        finite_number(det.confidence) and min_confidence <= det.confidence <= 1.0
        for det in detections)


def normal_label(label, item, scene_graph=None):
    if not isinstance(label, str):
        return False
    target = item.get("target_id", "")
    label = label.lower()
    if scene_graph and scene_graph.get("status") not in (None, "normal", "clear"):
        return False
    if label in ("normal", "clear"):
        return True
    # SimRobotClaw labels use the exact target prefix, not arbitrary substring matches.
    if target and label in (target.lower() + "_normal", target.lower() + "_clear"):
        return (scene_graph or {}).get("status") in ("normal", "clear")
    if target == "front_door" and label == "door_closed":
        return (scene_graph or {}).get("door_state") == "closed_and_locked"
    return target == "gas_stove" and label == "knob_off"


def observation_normal(obs, item, min_confidence=MIN_VISUAL_CONFIDENCE):
    return observation_quality(obs, min_confidence) and all(
        normal_label(det.label, item, obs.scene_graph) for det in obs.detections)


def zoom_normal(zoom, item, min_confidence=MIN_VISUAL_CONFIDENCE):
    # No calibrated sharpness cutoff is published. Reject invalid/zero quality only.
    return (zoom.is_valid is True and not zoom.error_message
            and finite_number(zoom.sharpness) and 0 < zoom.sharpness <= 1
            and detections_confident(zoom.detections, min_confidence)
            and all(normal_label(det.label, item) for det in zoom.detections))


IOT_SPECS = {
    ("heater_appliance", "iot_smart_plug_power"): ("iot_smart_plug_power", "watt", 0.0, 15.0),
    ("kitchen_ceiling", "iot_smoke_sensor"): ("iot_smoke_sensor", "ppm", 0.0, 20.0),
    ("kitchen_ceiling", "iot_temp_sensor"): ("iot_temp_sensor", "celsius", 10.0, 42.0),
    ("person_bed", "iot_bed_pressure"): ("iot_bed_pressure", "state", 0.5, 1.5),
    ("bedroom_light_ac", "iot_light_switch"): ("iot_light_switch", "state", 0.0, 0.5),
    ("bedroom_light_ac", "iot_ac_status"): ("iot_ac_status", "state", 0.0, 0.5),
}


def gas_device(item, source):
    if item.get("target_id") != "gas_stove":
        return None
    if source == "iot_gas_sensor":
        return source
    if source in ("gas_sensor_kitchen", "iot_gas"):
        return "gas_sensor_kitchen"
    return None


def iot_spec(item, source):
    return IOT_SPECS.get((item.get("target_id"), source))


def gas_normal(result, device_id):
    return (not result.error_message and result.stale is False
            and result.device_id == device_id and result.metric == "ppm"
            and finite_number(result.timestamp) and result.timestamp > 0
            and finite_number(result.value) and 0 <= result.value < GAS_NORMAL_PPM)


def iot_normal(result, device_id, metric, low, high):
    return (not result.error_message and result.stale is False
            and result.device_id == device_id and result.metric == metric
            and finite_number(result.timestamp) and result.timestamp > 0
            and finite_number(result.value) and low <= result.value <= high)


def human_usable(result):
    return (not result.error_message and result.no_response is False
            and isinstance(result.answer, str) and bool(result.answer.strip())
            and finite_number(result.confidence)
            and HUMAN_MIN_CONFIDENCE <= result.confidence <= 1)


def human_normal(result):
    if not human_usable(result):
        return False
    text = result.answer.strip()
    if any(bad in text for bad in ("不正常", "异常", "不适", "救命", "不舒服")):
        return False
    return any(ok in text for ok in ("正常", "无需担心", "没事", "安全"))
