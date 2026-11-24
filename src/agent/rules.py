"""Evidence predicates: chapter 5 table takes precedence over its pseudocode."""

import math
import re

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
    if target == "fallen_cup" and label in ("cup_dry", "cup_empty"):
        return (scene_graph or {}).get("status") in (None, "normal", "clear")
    if target == "heater_appliance" and label in ("power_off", "appliance_off"):
        return (scene_graph or {}).get("status") in (None, "normal", "clear")
    return target == "gas_stove" and label == "knob_off"


_AMBIGUOUS_HAZARD_LABELS = frozenset(
    ("abnormal", "hazard", "blocked", "water_spill", "spill", "smoke", "flame", "fall_confirmed", "power_on")
)


def visual_present_ambiguous(obs, item, min_confidence=MIN_VISUAL_CONFIDENCE):
    """True when target presence is clearly seen yet visual appearance alone cannot prove safety."""
    pomdp_cfg = item.get("pomdp") if isinstance(item, dict) else None
    allows_aliasing = (
        isinstance(pomdp_cfg, dict) and pomdp_cfg.get("visual_disambiguates") is False
    ) or item.get("target_id") == "person_lying"
    if not allows_aliasing or not observation_quality(obs, min_confidence):
        return False
    sg_status = (obs.scene_graph or {}).get("status")
    if sg_status in ("alarm", "hazard", "emergency", "fall_confirmed", "abnormal"):
        return False
    return not any(det.label.lower() in _AMBIGUOUS_HAZARD_LABELS for det in obs.detections)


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


_HUMAN_NEGATIVE_OR_UNCERTAIN = (
    "异常", "不适", "救命", "不舒服", "危险", "出事", "隐患", "出问题", "不对", "不对劲",
    "坏了", "漏了", "洒了", "倒了", "着火", "冒烟", "没关", "没灭", "未关",
    "不确定", "不太确定", "不是很确定", "不知道", "不知", "不清楚", "不太清楚", "不是很清楚",
    "拿不准", "说不准", "说不好", "说不清", "说不上", "看不出", "没看出",
    "没看清", "看不清", "没注意", "没看到", "没看见", "没看",
    "好像", "似乎", "可能", "也许", "大概", "估计", "兴许", "多半", "难说", "很难说",
    "不一定", "未必", "是否", "是不是", "有没有",
    "不确认", "未确认", "没确认", "不敢说", "不觉得", "没觉得", "不认为",
    "无法确认", "不能确认", "没法确认", "不敢确定", "不保证", "不能保证", "不好说",
    "安不安全", "正不正常", "吗", "?", "？",
)
_HUMAN_NEGATED_OK_RE = re.compile(
    r"(?:(?<!没)(?<!没有)有(?:事|问题))"
    r"|(?:(?:不|不大|不太|不是很|不是|并不|并非|非|没有|没|未|难以|无法|不能|谈不上|算不上|不够|不再|不敢)"
    r"(?:太|很|算|完全|十分|特别|怎么|大|多|真|好|能|敢)?"
    r"(?:觉得|认为|确定|确认|保证|说|看得出|看出)?(?:是|很)?"
    r"(?:正常|安全|没事|无需担心|确定|清楚|确认))"
    r"|(?:(?:正常|安全|没事)吧)"
    r"|(?:(?:哪里|哪儿|哪有|哪算|才不)(?:正常|安全|没事))"
)
_HUMAN_POSITIVE = ("正常", "无需担心", "没事", "安全")


def human_normal(result):
    if not human_usable(result):
        return False
    compact = "".join(result.answer.strip().split())
    if any(bad in compact for bad in _HUMAN_NEGATIVE_OR_UNCERTAIN):
        return False
    if _HUMAN_NEGATED_OK_RE.search(compact):
        return False
    return any(ok in compact for ok in _HUMAN_POSITIVE)
