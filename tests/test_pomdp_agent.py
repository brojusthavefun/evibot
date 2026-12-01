"""Tests for T1-T5 dorm/venue checklists and POMDP online belief updates."""

from pathlib import Path
import time

import pytest
import yaml

from src.agent.agent import EvidenceAgent
from src.agent import nbv, rules
from src.robotclaw.interface import (
    AskHumanResult,
    DetectionItem,
    EvidenceLevel,
    IotResult,
    ObserveResult,
    Pose2D,
    ZoomResult,
)
from src.robotclaw.mock_claw import MockRobotClaw


REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_checklist(name: str):
    return yaml.safe_load((REPO_ROOT / "data" / name).read_text(encoding="utf-8"))


def test_dorm_and_venue_checklists_share_identical_semantic_contract():
    dorm = _load_checklist("checklist_dorm.yaml")
    venue = _load_checklist("checklist_venue.yaml")
    assert [item["id"] for item in dorm] == ["T1", "T2", "T3", "T4", "T5"]
    assert len(dorm) == len(venue) == 5
    for d_item, v_item in zip(dorm, venue):
        for key in ("id", "name", "target_id", "min_level", "cross_sources", "pomdp"):
            assert d_item[key] == v_item[key]
        assert d_item["room"] != v_item["room"]
        assert [v["label"] for v in d_item["alt_views"]] == [v["label"] for v in v_item["alt_views"]]


def test_pomdp_t4_skips_redundant_circling_and_branches_on_human_response():
    dorm = {item["id"]: item for item in _load_checklist("checklist_dorm.yaml")}
    t4 = dorm["T4"]

    # Branch A: person clearly seen lying on desk/bed, confirms "正常休息" -> skips bed_side_angle, reaches L2
    claw_ok = MockRobotClaw()
    claw_ok.preset_observes["person_lying"] = ObserveResult(
        [DetectionItem("person_lying", 0.92, [0.2, 0.2, 0.7, 0.7])],
        {},
        0.04,
    )
    claw_ok.preset_humans["请问现场有异常情况吗？"] = AskHumanResult("没事，在正常休息", 0.95, False, 1.2)
    rec_ok = EvidenceAgent(claw_ok, {"inspection_strategy": "belief_pomdp"}, [t4]).run()[0]
    assert rec_ok.level == EvidenceLevel.L2_CROSS
    assert [e["tool"] for e in rec_ok.details["trace"]] == ["move_to", "observe", "ask_human"]
    assert rec_ok.details["belief"]["normal"] >= 0.92
    assert len(rec_ok.details["belief_trajectory"]) == 2
    assert rec_ok.details["pomdp_decisions"][0]["selected_action"] == "ask_human:ask_human_voice"

    # Branch B: human silent -> no side circling wasted, belief drops, escalates cleanly to L3
    claw_silent = MockRobotClaw()
    claw_silent.preset_observes["person_lying"] = ObserveResult(
        [DetectionItem("person_lying", 0.92, [0.2, 0.2, 0.7, 0.7])],
        {},
        0.04,
    )
    claw_silent.preset_humans["请问现场有异常情况吗？"] = AskHumanResult(None, 0.0, True, 5.0)
    rec_silent = EvidenceAgent(claw_silent, {"inspection_strategy": "belief_pomdp"}, [t4]).run()[0]
    assert rec_silent.level == EvidenceLevel.L3_UNCONFIRMED
    assert [e["tool"] for e in rec_silent.details["trace"]] == ["move_to", "observe", "ask_human"]
    assert rec_silent.details["belief"]["normal"] < 0.40


def test_pomdp_t2_approaches_occluded_cup_and_blocks_fake_multi_frame_occluded_clear():
    dorm = {item["id"]: item for item in _load_checklist("checklist_dorm.yaml")}
    t2 = dorm["T2"]

    # Occluded initial glance followed by clear dry cup after moving to alt_view -> L1
    claw = MockRobotClaw()
    claw.observe_sequences["fallen_cup"] = [
        ObserveResult([DetectionItem("cup_dry", 0.95, [0.2, 0.2, 0.6, 0.6])], {}, 0.45),
        ObserveResult([DetectionItem("cup_dry", 0.92, [0.2, 0.2, 0.6, 0.6])], {}, 0.04),
    ]
    rec = EvidenceAgent(claw, {"inspection_strategy": "belief_pomdp"}, [t2]).run()[0]
    assert rec.level == EvidenceLevel.L1_APPROACH
    assert rec.details["belief"]["normal"] >= 0.90
    assert [e["tool"] for e in rec.details["trace"]] == ["move_to", "observe", "move_to", "observe"]

    # Hard occlusion floor: 3 occluded frames cannot accumulate belief to pass L1
    claw_occ = MockRobotClaw()
    claw_occ.observe_sequences["fallen_cup"] = [
        ObserveResult([DetectionItem("cup_dry", 0.99, [0.2, 0.2, 0.6, 0.6])], {}, 0.35),
        ObserveResult([DetectionItem("cup_dry", 0.99, [0.2, 0.2, 0.6, 0.6])], {}, 0.35),
        ObserveResult([DetectionItem("cup_dry", 0.99, [0.2, 0.2, 0.6, 0.6])], {}, 0.35),
    ]
    rec_occ = EvidenceAgent(claw_occ, {"inspection_strategy": "belief_pomdp"}, [t2]).run()[0]
    assert rec_occ.level == EvidenceLevel.L3_UNCONFIRMED
    assert rec_occ.details["belief"]["normal"] == pytest.approx(0.50)


def test_pomdp_t3_cross_validates_smart_plug_and_reverses_on_high_power_conflict():
    dorm = {item["id"]: item for item in _load_checklist("checklist_dorm.yaml")}
    t3 = dorm["T3"]

    # Weak initial glare -> smart plug 1.2W -> cheap zoom fails -> approach close visual power_off -> L2
    claw_ok = MockRobotClaw()
    claw_ok.observe_sequences["heater_appliance"] = [
        ObserveResult([DetectionItem("appliance_off", 0.72, [0.3, 0.3, 0.7, 0.7])], {}, 0.06),
        ObserveResult([DetectionItem("appliance_off", 0.93, [0.3, 0.3, 0.7, 0.7])], {}, 0.03),
    ]
    claw_ok.preset_iots["iot_smart_plug_power:watt"] = IotResult(
        "iot_smart_plug_power", "watt", 1.2, time.time(), False
    )
    rec_ok = EvidenceAgent(claw_ok, {"inspection_strategy": "belief_pomdp"}, [t3]).run()[0]
    assert rec_ok.level == EvidenceLevel.L2_CROSS
    assert [e["tool"] for e in rec_ok.details["trace"]] == [
        "move_to", "observe", "query_iot", "zoom_in", "move_to", "observe"
    ]
    assert rec_ok.details["belief"]["normal"] >= 0.92

    # Weak initial glare -> smart plug reads 850W -> immediate hazard reversal, skips pointless approach
    claw_hot = MockRobotClaw()
    claw_hot.preset_observes["heater_appliance"] = ObserveResult(
        [DetectionItem("appliance_off", 0.72, [0.3, 0.3, 0.7, 0.7])], {}, 0.06
    )
    claw_hot.preset_iots["iot_smart_plug_power:watt"] = IotResult(
        "iot_smart_plug_power", "watt", 850.0, time.time(), False
    )
    rec_hot = EvidenceAgent(claw_hot, {"inspection_strategy": "belief_pomdp"}, [t3]).run()[0]
    assert rec_hot.level == EvidenceLevel.L3_UNCONFIRMED
    assert [e["tool"] for e in rec_hot.details["trace"]] == ["move_to", "observe", "query_iot"]
    assert rec_hot.details["belief"]["hazard"] >= 0.70


def test_pomdp_actions_use_bayes_consistent_channels():
    ranked = nbv.score_pomdp_actions(
        Pose2D(0.0, 0.0, 0.0),
        {"normal": 0.4, "hazard": 0.6},
        [("side", {"pose": {"x": 1.0, "y": 0.0, "theta": 0.0}})],
        can_zoom=True,
        remaining_sources=["ask_human_voice"],
        visual_disambiguates=False,
    )
    by_id = {entry["action_id"]: entry for entry in ranked}
    assert by_id["side"]["information_gain"] == 0.0
    assert by_id["zoom_in"]["information_gain"] == 0.0
    assert by_id["ask_human_voice"]["information_gain"] > 0.0
    assert ranked[0]["action_id"] == "ask_human_voice"


def test_pomdp_t4_declined_help_confirms_but_help_request_is_an_abnormal_clue():
    """L3 means 'could not confirm normal -> hand to human', not 'danger'. Whether there is an
    abnormal clue is a separate bit carried by reason codes / details.abnormal_clues."""
    dorm = {item["id"]: item for item in _load_checklist("checklist_dorm.yaml")}
    t4 = dorm["T4"]
    lying = lambda: ObserveResult([DetectionItem("person_lying", 0.92, [0.2, 0.2, 0.7, 0.7])], {}, 0.04)

    # Awake person declines help -> L2, and the conclusion quotes what was actually said
    claw_declined = MockRobotClaw()
    claw_declined.preset_observes["person_lying"] = lying()
    claw_declined.preset_humans["请问现场有异常情况吗？"] = AskHumanResult("不需要帮助", 0.85, False, 1.4)
    rec_declined = EvidenceAgent(claw_declined, {"inspection_strategy": "belief_pomdp"}, [t4]).run()[0]
    assert rec_declined.level == EvidenceLevel.L2_CROSS
    assert [e["tool"] for e in rec_declined.details["trace"]] == ["move_to", "observe", "ask_human"]
    assert "人员应答「不需要帮助」" in rec_declined.reason
    assert rec_declined.details["abnormal_clues"] == []

    # Awake person asks for help -> still L3, but flagged as an abnormal clue with belief pulled to hazard
    claw_help = MockRobotClaw()
    claw_help.preset_observes["person_lying"] = lying()
    claw_help.preset_humans["请问现场有异常情况吗？"] = AskHumanResult("需要帮助", 0.0, False, 1.4)
    rec_help = EvidenceAgent(claw_help, {"inspection_strategy": "belief_pomdp"}, [t4]).run()[0]
    assert rec_help.level == EvidenceLevel.L3_UNCONFIRMED
    assert "human_requests_help" in rec_help.details["reason_codes"]
    assert "human_unavailable_or_uncertain" not in rec_help.details["reason_codes"]
    assert rec_help.details["abnormal_clues"] == ["human_requests_help"]
    assert rec_help.reason.startswith("发现异常线索（human_requests_help），升级人工处置")
    assert rec_help.details["belief"]["hazard"] >= 0.90

    # Silence stays plain 'unconfirmed': no abnormal clue, no misleading 'danger'
    claw_silent = MockRobotClaw()
    claw_silent.preset_observes["person_lying"] = lying()
    claw_silent.preset_humans["请问现场有异常情况吗？"] = AskHumanResult(None, 0.0, True, 5.0)
    rec_silent = EvidenceAgent(claw_silent, {"inspection_strategy": "belief_pomdp"}, [t4]).run()[0]
    assert rec_silent.level == EvidenceLevel.L3_UNCONFIRMED
    assert rec_silent.details["reason_codes"].count("human_no_response") == 1
    assert rec_silent.details["abnormal_clues"] == []
    assert rec_silent.reason.startswith("POMDP 信念未达安全门槛，显式未确认并升级人工")

    # Visual analogue under the evidence strategy: a confident floor_obstacle is an abnormal clue too
    claw_hazard = MockRobotClaw()
    claw_hazard.preset_observes["floor_obstacles"] = ObserveResult(
        [DetectionItem("floor_obstacle", 0.94, [0.2, 0.2, 0.6, 0.6])], {"status": "anomaly_detected"}, 0.03
    )
    rec_hazard = EvidenceAgent(claw_hazard, {"inspection_strategy": "evidence"}, [dorm["T1"]]).run()[0]
    assert rec_hazard.level == EvidenceLevel.L3_UNCONFIRMED
    assert rec_hazard.details["abnormal_clues"] == ["visual_conflict"]
    assert rec_hazard.reason.startswith("发现异常线索（visual_conflict），升级人工处置")


def test_visual_abnormal_entity_clue_without_premature_l1_veto():
    """Moderate-conf or occluded hazard detections yield visual_abnormal_detected on L3,
    without prematurely vetoing L1 recovery when a later viewpoint proves normal."""
    dorm = {item["id"]: item for item in _load_checklist("checklist_dorm.yaml")}
    t2 = dorm["T2"]

    # 1. Moderate-confidence fallen_cup (0.68 < 0.85) or occluded (0.25 >= 0.20) ending in L3
    claw_mod = MockRobotClaw()
    claw_mod.preset_observes["fallen_cup"] = ObserveResult(
        [DetectionItem("fallen_cup", 0.68, [0.3, 0.3, 0.6, 0.6])], {}, 0.25
    )
    rec_mod = EvidenceAgent(claw_mod, {"inspection_strategy": "evidence"}, [t2]).run()[0]
    assert rec_mod.level == EvidenceLevel.L3_UNCONFIRMED
    assert rec_mod.details["abnormal_clues"] == ["visual_abnormal_detected"]
    assert rec_mod.reason.startswith("发现异常线索（visual_abnormal_detected），升级人工处置")

    # 2. L0 noisy fallen_cup (0.52) followed by L1 clear cup_dry (0.93) still confirms L1
    algo = yaml.safe_load((REPO_ROOT / "config/s100_plus_algorithm.yaml").read_text(encoding="utf-8"))
    nbv_profile = {"inspection_strategy": "evidence", "algorithm": algo}
    claw_recover = MockRobotClaw()
    claw_recover.observe_sequences["fallen_cup"] = [
        ObserveResult([DetectionItem("fallen_cup", 0.52, [0.3, 0.3, 0.5, 0.5])], {}, 0.04),
        ObserveResult([DetectionItem("cup_dry", 0.93, [0.3, 0.3, 0.5, 0.5])], {}, 0.03),
    ]
    rec_recover = EvidenceAgent(claw_recover, nbv_profile, [t2]).run()[0]
    assert rec_recover.level == EvidenceLevel.L1_APPROACH
    assert rec_recover.details["abnormal_clues"] == []

    # 3. Also test T2 under belief_pomdp: moderate fallen_cup (0.68) at L3 produces visual_abnormal_detected
    claw_pomdp_mod = MockRobotClaw()
    claw_pomdp_mod.preset_observes["fallen_cup"] = ObserveResult(
        [DetectionItem("fallen_cup", 0.68, [0.3, 0.3, 0.6, 0.6])], {}, 0.04
    )
    rec_pomdp_mod = EvidenceAgent(claw_pomdp_mod, {"inspection_strategy": "belief_pomdp"}, [t2]).run()[0]
    assert rec_pomdp_mod.level == EvidenceLevel.L3_UNCONFIRMED
    assert rec_pomdp_mod.details["abnormal_clues"] == ["visual_abnormal_detected"]

    # 4. Normal label under occlusion (cup_dry=0.99, occ=0.35) must NOT produce an abnormal clue
    claw_occ = MockRobotClaw()
    claw_occ.preset_observes["fallen_cup"] = ObserveResult(
        [DetectionItem("cup_dry", 0.99, [0.3, 0.3, 0.6, 0.6])], {}, 0.35
    )
    rec_occ = EvidenceAgent(claw_occ, {"inspection_strategy": "evidence"}, [t2]).run()[0]
    assert rec_occ.level == EvidenceLevel.L3_UNCONFIRMED
    assert rec_occ.details["abnormal_clues"] == []

    # 5. T4 person_lying (0.88) + no_response stays unconfirmed with empty abnormal_clues
    t4 = dorm["T4"]
    claw_t4 = MockRobotClaw()
    claw_t4.preset_observes["person_lying"] = ObserveResult(
        [DetectionItem("person_lying", 0.88, [0.2, 0.2, 0.7, 0.7])], {}, 0.04
    )
    claw_t4.preset_humans["请问现场有异常情况吗？"] = AskHumanResult(None, 0.0, True, 5.0)
    rec_t4 = EvidenceAgent(claw_t4, {"inspection_strategy": "belief_pomdp"}, [t4]).run()[0]
    assert rec_t4.level == EvidenceLevel.L3_UNCONFIRMED
    assert rec_t4.details["abnormal_clues"] == []


def test_t5_corridor_clear_zoom_in_confirms_l1_without_false_conflict():
    """ZoomResult has no scene_graph; `<target>_clear` must still satisfy zoom_normal."""
    dorm = {item["id"]: item for item in _load_checklist("checklist_dorm.yaml")}
    t5 = dict(dorm["T5"])
    t5["alt_views"] = []
    assert rules.normal_label("corridor_passage_clear", t5, None) is True
    assert rules.normal_label("corridor_passage_clear", t5, {"status": "clear"}) is True
    assert rules.normal_label("corridor_passage_clear", t5, {"status": "anomaly_detected"}) is False

    claw = MockRobotClaw()
    claw.preset_observes["corridor_passage"] = ObserveResult(
        [DetectionItem("corridor_passage_clear", 0.9014, [0.0, 0.0, 1.0, 1.0])],
        {"target": "corridor_passage", "status": "clear"},
        0.0473,
    )
    claw.preset_zooms["0.00_0.00"] = ZoomResult(
        0.3736,
        [DetectionItem("corridor_passage_clear", 0.8512, [0.0, 0.0, 1.0, 1.0])],
    )
    rec = EvidenceAgent(claw, {"inspection_strategy": "belief_pomdp"}, [t5]).run()[0]
    assert rec.level == EvidenceLevel.L1_APPROACH
    assert rec.details["abnormal_clues"] == []
    assert rec.details["reason_codes"] == []
