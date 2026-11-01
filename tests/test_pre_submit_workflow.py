"""Default-profile regressions and the real Agent quickstart workflow."""

import json
from pathlib import Path

import pytest
import yaml

import quickstart
from src.agent.agent import EvidenceAgent
from src.agent.scenarios import configure_scenario, mock_algorithm_profile
from src.robotclaw.interface import EvidenceLevel, MoveResult, Pose2D
from src.robotclaw.mock_claw import MockRobotClaw


def l1_case():
    claw = MockRobotClaw()
    return claw, configure_scenario(claw, "l1")


def test_actual_waffle_profile_uses_configured_view_without_fake_nbv():
    claw, item = l1_case()
    profile = yaml.safe_load((Path(__file__).resolve().parents[1] / "profiles/turtlebot3_waffle.yaml").read_text(encoding="utf-8"))
    assert "algorithm" not in profile
    record = EvidenceAgent(claw, profile, [item]).run()[0]
    assert record.level == EvidenceLevel.L1_APPROACH
    assert [event["tool"] for event in record.details["trace"]] == ["move_to", "observe", "move_to", "observe"]
    assert record.details["nbv_decisions"] == []
    assert record.details["view_decisions"] == [{"round": 1, "method": "configured_order", "selected_view": "door_front"}]
    assert "NBV" not in record.reason


def test_default_mode_keeps_configured_order_and_can_try_next_view():
    claw, item = l1_case()
    item["alt_views"] = [{"label": "far_first", "pose": {"x": 3.0, "y": 0.5, "theta": 0}},
                         {"label": "near_second", "pose": {"x": 1.2, "y": 0.5, "theta": 0}}]
    claw.preset_moves["3.00,0.50"] = MoveResult(False, 1, Pose2D(1, 0.5, 0), "blocked")
    record = EvidenceAgent(claw, {}, [item]).run()[0]
    assert record.level == EvidenceLevel.L1_APPROACH
    assert [event["arguments"]["target_pose"]["x"] for event in record.details["trace"] if event["tool"] == "move_to"] == [1.0, 3.0, 1.2]
    assert record.details["budget"] == {"used": 3, "limit": 3}
    assert [event["selected_view"] for event in record.details["view_decisions"]] == ["far_first", "near_second"]


def test_static_view_label_does_not_turn_move_then_observe_into_zoom():
    claw, item = l1_case()
    item["alt_views"][0]["label"] = "detail_zoom"
    record = EvidenceAgent(claw, {}, [item]).run()[0]
    assert record.level == EvidenceLevel.L1_APPROACH
    assert not any(event["tool"] == "zoom_in" for event in record.details["trace"])


def test_static_failures_still_consume_shared_budget_and_stop():
    claw, item = l1_case()
    item["alt_views"] = [{"label": "view" + str(x), "pose": {"x": x, "y": 0.5, "theta": 0}}
                         for x in (2.0, 3.0, 4.0)]
    for x in (2.0, 3.0):
        claw.preset_moves["{:.2f},0.50".format(x)] = MoveResult(False, 1, Pose2D(1, 0.5, 0))
    record = EvidenceAgent(claw, {}, [item]).run()[0]
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    assert record.details["budget"] == {"used": 3, "limit": 3}
    assert len(record.details["view_decisions"]) == 2
    assert not any(event["tool"] == "zoom_in" for event in record.details["trace"])
    assert not any(call["tool"] == "move_to" and call["target"].x == 4 for call in claw.call_history)


@pytest.mark.parametrize("algorithm,reason", [({}, "nbv_configuration_missing"),
                                           ({"nbv": None}, "nbv_configuration_missing"),
                                           ({"nbv": {}}, "nbv_configuration_invalid")])
def test_explicit_broken_algorithm_never_silently_switches_to_static(algorithm, reason):
    claw, item = l1_case()
    record = EvidenceAgent(claw, {"algorithm": algorithm}, [item]).run()[0]
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    assert reason in record.details["reason_codes"]
    assert record.details["view_decisions"] == []
    assert sum(event["tool"] == "move_to" for event in record.details["trace"]) == 1


def test_valid_nbv_keeps_scoring_path_and_declares_actual_selection_method():
    claw, item = l1_case()
    record = EvidenceAgent(claw, mock_algorithm_profile(item), [item]).run()[0]
    assert record.level == EvidenceLevel.L1_APPROACH
    assert record.details["view_decisions"][0]["method"] == "nbv"
    assert record.details["nbv_decisions"][0]["scores"]


def test_fixed_glance_never_uses_static_fallback():
    claw, item = l1_case()
    record = EvidenceAgent(claw, {"inspection_strategy": "fixed_glance"}, [item]).run()[0]
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    assert record.details["view_decisions"] == []
    assert [event["tool"] for event in record.details["trace"]] == ["move_to", "observe"]


def test_quickstart_runs_actual_four_agent_cases_and_writes_trace(tmp_path, capsys):
    path = tmp_path / "demo.jsonl"
    assert quickstart.main(["--log", str(path)]) == 0
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [row["level"] for row in rows] == ["L0_掠过", "L1_抵近", "L2_交叉", "L3_未确认"]
    assert all(row["details"]["trace"] and row["details"]["tool_calls"] == len(row["details"]["trace"]) for row in rows)
    assert rows[2]["confidence"] == pytest.approx(0.94)
    assert rows[2]["details"]["fusion"]["status"] == "ok"
    assert "MOCK ONLY" in capsys.readouterr().out


def test_quickstart_preserves_existing_log_and_reports_failure(tmp_path, capsys):
    path = tmp_path / "previous.jsonl"
    path.write_text("preserved", encoding="utf-8")
    assert quickstart.main(["--log", str(path)]) == 1
    assert path.read_text(encoding="utf-8") == "preserved"
    captured = capsys.readouterr()
    assert "Quickstart passed" not in captured.out


@pytest.mark.parametrize("stage,error", [("check_environment", ImportError("missing dependency")),
                                       ("run_contract_checks", RuntimeError("contract failed"))])
def test_failed_setup_or_contract_does_not_print_success_or_create_log(tmp_path, monkeypatch, capsys, stage, error):
    monkeypatch.setattr(quickstart, "check_environment", lambda: None)

    def fail():
        raise error

    monkeypatch.setattr(quickstart, stage, fail)
    path = tmp_path / "never_created.jsonl"
    assert quickstart.main(["--log", str(path)]) == 1
    assert not path.exists()
    assert "Quickstart passed" not in capsys.readouterr().out


def test_unexpected_agent_outputs_fail_quickstart_and_retain_log(tmp_path, monkeypatch, capsys):
    from src.agent import run as agent_run

    monkeypatch.setattr(quickstart, "check_environment", lambda: None)
    monkeypatch.setattr(quickstart, "run_contract_checks", lambda: None)
    monkeypatch.setattr(agent_run, "run_scenario", lambda *args: [])
    path = tmp_path / "retained.jsonl"
    assert quickstart.main(["--log", str(path)]) == 1
    assert path.exists()
    assert "Quickstart passed" not in capsys.readouterr().out
