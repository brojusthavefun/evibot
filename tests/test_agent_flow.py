import json
import inspect
import time
from dataclasses import replace

import pytest

from src.agent.agent import EvidenceAgent
from src.agent.run import run_scenario
from src.agent.scenarios import configure_scenario, mock_algorithm_profile
from src.robotclaw.interface import (
    AskHumanResult, DetectionItem, EvidenceLevel, IotResult, MoveResult,
    ObserveResult, Pose2D, RobotClawInterface, ZoomResult,
)
from src.robotclaw.mock_claw import MockRobotClaw
from src.robotclaw.mock_logging import LoggingMockRobotClaw


def scenario(name, claw=None):
    claw = claw or MockRobotClaw()
    item = configure_scenario(claw, name)
    return claw, item


def normal(target="normal", confidence=0.96):
    return ObserveResult([DetectionItem(target, confidence, [0.1, 0.1, 0.9, 0.9])], {}, 0.02)


def run(claw, item):
    records = EvidenceAgent(claw, mock_algorithm_profile(item), [item]).run()
    assert len(records) == 1
    assert len(claw.emitted_evidences) == 1
    return records[0]


@pytest.mark.parametrize("name,level,tools", [
    ("l0", EvidenceLevel.L0_GLANCE, ["move_to", "observe"]),
    ("l1", EvidenceLevel.L1_APPROACH, ["move_to", "observe", "move_to", "observe"]),
    ("l2", EvidenceLevel.L2_CROSS, ["move_to", "observe", "zoom_in", "query_iot"]),
    ("l3", EvidenceLevel.L3_UNCONFIRMED,
     ["move_to", "observe", "move_to", "observe", "zoom_in", "ask_human"]),
])
def test_four_end_to_end_scenarios_with_audit_log(tmp_path, name, level, tools):
    path = tmp_path / (name + ".jsonl")
    records = run_scenario(name, path)
    assert [record.level for record in records] == [level]
    data = json.loads(path.read_text(encoding="utf-8"))
    trace = data["details"]["trace"]
    assert [event["tool"] for event in trace] == tools
    assert data["details"]["tool_calls"] == len(tools)
    assert [event["step"] for event in trace] == list(range(1, len(tools) + 1))
    assert all("arguments" in event and "result" in event for event in trace)
    if name == "l2":
        assert trace[-1]["arguments"] == {"device_id": "gas_sensor_kitchen", "metric": "ppm"}
        assert trace[-1]["result"]["value"] == 8.0
        assert data["confidence"] == pytest.approx(0.94)
    if name == "l3":
        assert trace[-1]["result"]["no_response"] is True
        assert "minimum_requires_l3" in data["details"]["reason_codes"]


def test_all_scenarios_append_four_independent_records(tmp_path):
    path = tmp_path / "all.jsonl"
    records = run_scenario("all", path)
    assert len({record.item_id for record in records}) == 4
    assert len(path.read_text(encoding="utf-8").splitlines()) == 4
    assert [record.level for record in records] == list(EvidenceLevel)


@pytest.mark.parametrize("level", ["L2", "L2_交叉", "L3", "L3_未确认"])
def test_clear_approach_cannot_bypass_minimum(level):
    claw, item = scenario("l1")
    item["min_level"] = level
    record = run(claw, item)
    assert record.level == EvidenceLevel.L3_UNCONFIRMED


@pytest.mark.parametrize("level", ["L2", "L2_交叉", "L3", "L3_未确认"])
def test_cross_cannot_bypass_l3_requirement(level):
    claw, item = scenario("l2")
    item["min_level"] = level
    record = run(claw, item)
    assert record.level == (EvidenceLevel.L2_CROSS if level.startswith("L2") else EvidenceLevel.L3_UNCONFIRMED)


@pytest.mark.parametrize("change", [
    {"stale": True}, {"value": 50.0}, {"value": 500.0}, {"value": -1.0},
    {"value": None}, {"value": float("nan")}, {"value": float("inf")},
    {"value": True}, {"value": "8"}, {"timestamp": 0.0},
    {"device_id": "wrong_sensor"}, {"metric": "value"}, {"error_message": "sensor fault"},
])
def test_freshness_alone_does_not_confirm_gas(change):
    claw, item = scenario("l2")
    key = "gas_sensor_kitchen:ppm"
    claw.preset_iots[key] = replace(claw.preset_iots[key], **change)
    record = run(claw, item)
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    assert "gas_stale_invalid_or_abnormal" in record.details["reason_codes"]


def test_normal_gas_cannot_replace_visual_evidence():
    claw, item = scenario("l2")
    claw.preset_zooms.clear()
    record = run(claw, item)
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    assert "no_normal_visual_evidence" in record.details["reason_codes"]


def test_conflicting_clear_visual_cannot_be_erased_by_normal_zoom_and_iot():
    claw, item = scenario("l2")
    claw.preset_observes["gas_stove"] = normal("suspected_flame")
    record = run(claw, item)
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    assert "visual_conflict" in record.details["reason_codes"]


def test_unknown_cross_rule_does_not_generate_normal_telemetry():
    claw, item = scenario("l2")
    item["cross_sources"].append("iot_smoke_sensor")
    record = run(claw, item)
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    assert "cross_rule_missing:iot_smoke_sensor" in record.details["reason_codes"]
    assert sum(call["tool"] == "query_iot" for call in claw.call_history) == 1


def test_checklist_gas_alias_queries_ppm():
    claw, item = scenario("l2")
    item["cross_sources"] = ["iot_gas_sensor"]
    claw.preset_iots["iot_gas_sensor:ppm"] = IotResult("iot_gas_sensor", "ppm", 8, time.time(), False)
    assert run(claw, item).level == EvidenceLevel.L2_CROSS


def test_duplicate_cross_source_is_called_once():
    claw, item = scenario("l2")
    item["cross_sources"] *= 3
    record = run(claw, item)
    assert record.level == EvidenceLevel.L2_CROSS
    assert sum(event["tool"] == "query_iot" for event in record.details["trace"]) == 1


@pytest.mark.parametrize("response", [
    AskHumanResult(None, 0.0, True), AskHumanResult("", 0.99, False),
    AskHumanResult("正常", 0.99, False), AskHumanResult("我很不舒服", 0.99, False),
])
def test_d3_cannot_be_cleared_by_human_answer(response):
    claw, item = scenario("l3")
    claw.preset_humans["您好，请问身体有不适吗？"] = response
    assert run(claw, item).level == EvidenceLevel.L3_UNCONFIRMED


def test_two_failed_views_stop_even_if_third_would_succeed():
    claw, item = scenario("l1")
    item["alt_views"] = [{"pose": {"x": x, "y": 0.5, "theta": 0.0}} for x in (2.0, 3.0, 4.0)]
    claw.preset_moves["2.00,0.50"] = MoveResult(False, 1.0, Pose2D(1, 0.5, 0))
    claw.preset_moves["3.00,0.50"] = MoveResult(False, 1.0, Pose2D(1, 0.5, 0))
    record = run(claw, item)
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    assert record.details["approach_attempts"] == 2
    assert "approach_limit_reached" in record.details["reason_codes"]
    assert not any(call["tool"] == "move_to" and call["target"].x == 4.0 for call in claw.call_history)


def test_no_alternate_view_can_use_one_zoom_for_l1():
    claw, item = scenario("l1")
    item["alt_views"] = []
    claw.preset_zooms["0.10_0.10"] = ZoomResult(0.9, [DetectionItem("normal", 0.95, [0.1, 0.1, 0.9, 0.9])])
    record = run(claw, item)
    assert record.level == EvidenceLevel.L1_APPROACH
    assert record.sources == ["observe", "zoom_in"]


def test_l1_cannot_reuse_earlier_view_to_accept_an_under_threshold_approach():
    claw, item = scenario("l1")
    claw.observe_sequences["front_door"] = [normal(confidence=0.99), normal(confidence=0.86)]
    record = run(claw, item)
    assert record.level == EvidenceLevel.L3_UNCONFIRMED


@pytest.mark.parametrize("tool,error", [
    ("observe", TimeoutError("camera timeout")),
    ("zoom_in", RuntimeError("zoom failed")),
    ("query_iot", OSError("sensor offline")),
])
def test_tool_exception_becomes_audited_l3(tool, error):
    claw, item = scenario("l2")
    if tool == "observe":
        claw.observe_sequences["gas_stove"] = [error]
    elif tool == "zoom_in":
        claw.zoom_sequences["0.40_0.40"] = [error]
    else:
        claw.iot_sequences["gas_sensor_kitchen:ppm"] = [error]
    record = run(claw, item)
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    failed = [event for event in record.details["trace"] if event["tool"] == tool]
    assert failed[0]["error"]["type"] == type(error).__name__


def test_nan_input_remains_loggable_without_nonstandard_json(tmp_path):
    path = tmp_path / "invalid.jsonl"
    claw, item = scenario("l2", LoggingMockRobotClaw(path))
    key = "gas_sensor_kitchen:ppm"
    claw.preset_iots[key] = replace(claw.preset_iots[key], value=float("nan"))
    assert run(claw, item).level == EvidenceLevel.L3_UNCONFIRMED
    logged = json.loads(path.read_text(encoding="utf-8"), parse_constant=lambda value: pytest.fail(value))
    assert logged["details"]["trace"][-1]["result"]["value"] == "nan"


def test_each_checklist_item_has_one_final_record():
    claw = MockRobotClaw()
    items = [configure_scenario(claw, name) for name in ("l2", "l3")]
    records = EvidenceAgent(claw, mock_algorithm_profile(items), items).run()
    assert [record.level for record in records] == [EvidenceLevel.L2_CROSS, EvidenceLevel.L3_UNCONFIRMED]
    assert len(claw.emitted_evidences) == len(items)
    assert [record.details["trace"][0]["step"] for record in records] == [1, 1]


def test_second_run_does_not_reuse_exhausted_script_or_previous_history():
    claw, item = scenario("l1")
    agent = EvidenceAgent(claw, mock_algorithm_profile(item), [item])
    assert agent.run()[0].level == EvidenceLevel.L1_APPROACH
    assert agent.run()[0].level == EvidenceLevel.L3_UNCONFIRMED
    assert len(agent.evidence_history) == 1
    claw.reset_sequences()
    assert agent.run()[0].level == EvidenceLevel.L1_APPROACH


def test_sequence_results_are_independent_and_exhaustion_is_failure():
    claw = MockRobotClaw()
    claw.observe_sequences["target"] = [normal(), normal(confidence=0.9)]
    first = claw.observe("target")
    first.detections.clear()
    assert claw.observe("target").detections[0].confidence == 0.9
    assert not claw.observe("target").is_valid
    claw.reset_sequences()
    assert claw.observe("target").detections


def test_unconfigured_mock_does_not_claim_healthy_sources():
    claw = MockRobotClaw()
    assert not claw.observe("missing").is_valid
    assert not claw.zoom_in([0, 0, 1, 1]).is_valid
    assert claw.query_iot("missing", "value").stale
    assert claw.ask_human("missing").no_response


def test_conflicting_detection_or_scene_never_passes_l0():
    claw, item = scenario("l0")
    obs = normal()
    obs.detections.append(DetectionItem("abnormal", 0.99, [0, 0, 1, 1]))
    assert not EvidenceAgent(claw, {}, []).satisfied(obs, item)
    obs = normal()
    obs.scene_graph["status"] = "alarm"
    assert not EvidenceAgent(claw, {}, []).satisfied(obs, item)


def test_unknown_minimum_level_emits_l3_without_actions():
    claw, item = scenario("l0")
    item["min_level"] = "L4"
    record = run(claw, item)
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    assert record.details["trace"] == []


@pytest.mark.parametrize("tool", ["move_to", "observe", "zoom_in", "query_iot", "ask_human", "emit_evidence"])
def test_mock_preserves_all_six_interface_signatures(tool):
    assert inspect.signature(getattr(MockRobotClaw, tool)) == inspect.signature(getattr(RobotClawInterface, tool))


def test_invalid_tool_return_is_reported_as_contract_failure():
    class InvalidAdapter(MockRobotClaw):
        def observe(self, target_name, dwell_ms=500):
            return {"status": "normal"}
    claw, item = scenario("l0", InvalidAdapter())
    record = run(claw, item)
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    event = record.details["trace"][1]
    assert event["error"]["type"] == "TypeError"
