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
MIN_VISUAL_CLUE_CONFIDENCE = 0.45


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
        return (scene_graph or {}).get("status") in (None, "normal", "clear")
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
_HAZARD_SCENE_STATUSES = frozenset(("alarm", "hazard", "emergency", "fall_confirmed", "abnormal"))


def _allows_visual_aliasing(item) -> bool:
    pomdp_cfg = item.get("pomdp") if isinstance(item, dict) else None
    return (
        isinstance(pomdp_cfg, dict) and pomdp_cfg.get("visual_disambiguates") is False
    ) or (isinstance(item, dict) and item.get("target_id") == "person_lying")


def visual_present_ambiguous(obs, item, min_confidence=MIN_VISUAL_CONFIDENCE):
    """True when target presence is clearly seen yet visual appearance alone cannot prove safety."""
    if not _allows_visual_aliasing(item) or not observation_quality(obs, min_confidence):
        return False
    sg_status = (obs.scene_graph or {}).get("status")
    if sg_status in _HAZARD_SCENE_STATUSES:
        return False
    return not any(det.label.lower() in _AMBIGUOUS_HAZARD_LABELS for det in obs.detections)


def observation_has_abnormal_entity(obs, item, min_confidence=MIN_VISUAL_CLUE_CONFIDENCE) -> bool:
    """True when an observation/zoom detects a non-normal hazard entity above decode confidence.

    Unlike `_visual_conflict`, this does not require clean occlusion (<0.20) or >=0.85 across all
    boxes, so it is only recorded as an abnormal clue if the item still ends in L3_UNCONFIRMED.
    """
    if obs is None or getattr(obs, "is_valid", False) is not True or getattr(obs, "error_message", None):
        return False
    detections = getattr(obs, "detections", None) or []
    if not detections:
        return False
    scene_graph = getattr(obs, "scene_graph", None)
    sg_status = scene_graph.get("status") if isinstance(scene_graph, dict) else None
    sg_hazard = sg_status in _HAZARD_SCENE_STATUSES
    aliasing = _allows_visual_aliasing(item)
    for det in detections:
        if not finite_number(det.confidence) or not (min_confidence <= det.confidence <= 1.0):
            continue
        if normal_label(det.label, item, scene_graph):
            continue
        label_l = det.label.lower() if isinstance(det.label, str) else ""
        if aliasing and not sg_hazard and label_l not in _AMBIGUOUS_HAZARD_LABELS:
            continue
        return True
    return False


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
# 人明确报告不正常 / 危险 / 不适：属于"异常线索"（知道有问题），不是"不知道"。
# 注意：不要把"需要帮助"直接放进本表，否则会连带拦截"不需要帮助"；求助句式由 _HELP_REQUEST_RE 单独识别。
_HUMAN_ABNORMAL = (
    "异常", "不适", "救命", "不舒服", "危险", "出事", "隐患", "出问题", "不对", "不对劲",
    "坏了", "漏了", "洒了", "倒了", "着火", "冒烟", "没关", "没灭", "未关",
)
# 人没有给出可判定陈述：属于"含糊 / 不知道"。
_HUMAN_UNCERTAIN = (
    "不确定", "不太确定", "不是很确定", "不知道", "不知", "不清楚", "不太清楚", "不是很清楚",
    "拿不准", "说不准", "说不好", "说不清", "说不上", "看不出", "没看出",
    "没看清", "看不清", "没注意", "没看到", "没看见", "没看",
    "好像", "似乎", "可能", "也许", "大概", "估计", "兴许", "多半", "难说", "很难说",
    "不一定", "未必", "是否", "是不是", "有没有",
    "不确认", "未确认", "没确认", "不敢说", "不觉得", "没觉得", "不认为",
    "无法确认", "不能确认", "没法确认", "不敢确定", "不保证", "不能保证", "不好说",
    "安不安全", "正不正常", "吗", "?", "？",
)
# 兼容旧名：拦截集合 = 异常词 ∪ 含糊词，与拆分前逐项一致，human_normal 行为不变。
_HUMAN_NEGATIVE_OR_UNCERTAIN = _HUMAN_ABNORMAL + _HUMAN_UNCERTAIN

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
# 清醒应答并明确拒绝帮助。实际播报的问句固定为控制器缓存问句"您好，请问需要帮助吗？"，因此对它的否定回答
# 本身就是"人员清醒、听懂问题并拒绝"的交叉证据（T4 人员卧姿核查要排除的核心风险是"躺着但无应答"）。
# 异常词、含糊词与否定正则仍在前面生效：如"不需要帮助，但我有点不舒服"依旧被拦。
_HUMAN_DECLINED_HELP = ("不需要", "不用")
# 求助句式：只看原话、不看置信度（求助是异常线索，不是正常确认）。否定前缀（不/没/无/需）不算求助，
# 所以"不需要帮助"不会命中；"救命/救我"等归入求助而不是普通异常词。
_HELP_REQUEST_RE = re.compile(
    r"(?<![不没无需])(?:需要|要|求).{0,2}(?:帮|救|援)|帮帮我|救我|救命|求救|快来人"
)
# 机器人自己的问句若被回声收进转写，不是人声求助。
_PROMPT_ECHO_MARKERS = ("请问需要帮助吗", "提示音后回答")


def human_normal(result):
    if not human_usable(result):
        return False
    compact = "".join(result.answer.strip().split())
    if human_requests_help(result):
        return False
    if any(bad in compact for bad in _HUMAN_NEGATIVE_OR_UNCERTAIN):
        return False
    if _HUMAN_NEGATED_OK_RE.search(compact):
        return False
    if any(ok in compact for ok in _HUMAN_POSITIVE):
        return True
    return any(ok in compact for ok in _HUMAN_DECLINED_HELP)


def _human_text(result) -> str:
    answer = getattr(result, "answer", None)
    return answer if isinstance(answer, str) else ""


def human_requests_help(result) -> bool:
    """人明确说了需要救助（有可读原话且命中求助句式）。"""
    if result is None or result.error_message or result.no_response:
        return False
    compact = "".join(_human_text(result).split())
    if not compact or any(marker in compact for marker in _PROMPT_ECHO_MARKERS):
        return False
    return _HELP_REQUEST_RE.search(compact) is not None


HUMAN_CATEGORIES = (
    "no_response", "unavailable", "requests_help", "reports_abnormal",
    "uncertain", "normal", "unusable", "other",
)
HUMAN_REASON_CODES = {
    "no_response": "human_no_response",
    "unavailable": "human_unavailable",
    "requests_help": "human_requests_help",
    "reports_abnormal": "human_reports_abnormal",
    "uncertain": "human_uncertain",
    "normal": "human_normal_confirmed",
    "unusable": "human_answer_not_calibrated",
    "other": "human_semantics_rule_missing",
}


def human_answer_category(result) -> str:
    """把 ask_human 结果归类为原因码用的类别。与证据等级正交：
    requests_help / reports_abnormal 是"异常线索"（知道有问题），uncertain / no_response 是"不知道"。"""
    if result is None or result.error_message:
        return "unavailable"
    if result.no_response or not _human_text(result).strip():
        return "no_response"
    compact = "".join(_human_text(result).split())
    if human_requests_help(result):
        return "requests_help"
    if any(bad in compact for bad in _HUMAN_ABNORMAL):
        return "reports_abnormal"
    if any(bad in compact for bad in _HUMAN_UNCERTAIN) or _HUMAN_NEGATED_OK_RE.search(compact):
        return "uncertain"
    if human_normal(result):
        return "normal"
    if not human_usable(result):
        return "unusable"
    return "other"


def human_reason_code(result) -> str:
    return HUMAN_REASON_CODES[human_answer_category(result)]


# 原因码 -> 属于"异常线索"。L3 仍表示"未能确认正常 → 升级人工"，但线索要与"未确认"分开呈现。
ABNORMAL_CLUE_REASON_CODES = frozenset({
    "human_requests_help",
    "human_reports_abnormal",
    "visual_conflict",
    "visual_abnormal_detected",
})
DEFAULT_L3_HEADLINE = "证据不足或冲突，未确认并升级人工"


def abnormal_clues(reason_codes):
    """按出现顺序返回属于异常线索的原因码（去重）。"""
    return [code for code in dict.fromkeys(reason_codes) if code in ABNORMAL_CLUE_REASON_CODES]


def l3_headline(reason_codes, default: str = DEFAULT_L3_HEADLINE) -> str:
    """L3 结论前缀：有异常线索时明说"发现异常线索"，否则才是"未确认"。"""
    clues = abnormal_clues(reason_codes)
    if clues:
        return "发现异常线索（" + ", ".join(clues) + "），升级人工处置"
    return default

