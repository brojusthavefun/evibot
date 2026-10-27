import csv
import json
from copy import deepcopy

import pytest

from analysis.analyze_logs import analyze_file
from analysis.metrics import aggregate_runs, evaluate_records
from analysis.run_batch import STRATEGIES, build_manifest, fingerprint, run_batch, run_manifest
from src.agent.agent import EvidenceAgent
from src.agent.scenarios import configure_scenario
from src.robotclaw.mock_claw import MockRobotClaw


def record(item_id, level, calls=2):
    return {"item_id": item_id, "level": level,
            "details": {"tool_calls": calls, "trace": [{"tool": "observe"}] * calls}}


def test_baseline_uses_only_fixed_move_and_observe_and_honors_minimum():
    claw = MockRobotClaw()
    item = configure_scenario(claw, "l1")
    result = EvidenceAgent(claw, {"inspection_strategy": "fixed_glance"}, [item]).run()[0]
    assert result.level == "L3_未确认"
    assert [call["tool"] for call in claw.call_history] == ["move_to", "observe", "emit_evidence"]
    assert result.details["tool_calls"] == 2


def test_unknown_strategy_is_rejected():
    with pytest.raises(ValueError, match="Unknown inspection strategy"):
        EvidenceAgent(MockRobotClaw(), {"inspection_strategy": "typo"}, [])


def test_unconfirmed_rate_counts_only_truth_positive_intersection():
    records = [record("a", "L3_未确认"), record("b", "L3_未确认"), record("c", "L1_抵近", 4)]
    truth = {"a": {"requires_unconfirmed": True}, "b": {"requires_unconfirmed": False},
             "c": {"requires_unconfirmed": True}}
    metrics = evaluate_records(records, truth)
    assert metrics["explicit_unconfirmed_rate"] == {
        "value": 0.5, "numerator": 1, "denominator": 2, "status": "ok"}
    assert metrics["over_escalation_rate"]["value"] == 1.0
    assert metrics["inspection_coverage_rate"]["value"] == pytest.approx(1 / 3)
    assert metrics["avg_tool_calls"]["value"] == pytest.approx(8 / 3)


def test_no_truth_is_missing_not_zero():
    metrics = evaluate_records([record("a", "L3_未确认")])
    assert metrics["explicit_unconfirmed_rate"]["value"] is None
    assert metrics["explicit_unconfirmed_rate"]["status"] == "missing_ground_truth"
    assert metrics["false_alarm_resolution_rate"]["value"] is None


def test_zero_applicable_items_is_not_a_fake_denominator_of_one():
    metrics = evaluate_records([record("a", "L0_掠过")], {"a": {"requires_unconfirmed": False}})
    assert metrics["explicit_unconfirmed_rate"] == {
        "value": None, "numerator": 0, "denominator": 0, "status": "no_applicable_items"}


def test_alarm_resolution_uses_explicit_annotations_not_l2_count():
    records = [record("a", "L2_交叉"), record("b", "L3_未确认"), record("c", "L2_交叉")]
    records[0]["resolved_as_false_alarm"] = True
    records[1]["resolved_as_false_alarm"] = False
    truth = {"a": {"initial_alarm": True}, "b": {"initial_alarm": True}, "c": {"initial_alarm": False}}
    metric = evaluate_records(records, truth)["false_alarm_resolution_rate"]
    assert metric == {"value": 0.5, "numerator": 1, "denominator": 2, "status": "ok"}


def test_missing_alarm_outcome_is_explicit():
    metric = evaluate_records([record("a", "L2_交叉")], {"a": {"initial_alarm": True}})["false_alarm_resolution_rate"]
    assert metric["value"] is None
    assert metric["status"] == "missing_alarm_outcomes"


def test_unconfirmed_record_cannot_claim_false_alarm_resolved():
    value = record("a", "L3_未确认")
    value["resolved_as_false_alarm"] = True
    with pytest.raises(ValueError, match="requires L2"):
        evaluate_records([value], {"a": {"initial_alarm": True}})


def test_legacy_records_without_trace_do_not_get_estimated_call_count():
    metrics = evaluate_records([{"item_id": "a", "level": "L1_抵近"}])
    assert metrics["avg_tool_calls"]["value"] is None
    assert metrics["avg_tool_calls"]["status"] == "missing_tool_trace"


@pytest.mark.parametrize("records,truth", [
    ([], None), ([record("a", "L0_掠过"), record("a", "L0_掠过")], None),
    ([record("a", "L4")], None), ([record("a", "L0_掠过")], {"b": {}}),
])
def test_invalid_run_is_rejected(records, truth):
    with pytest.raises(ValueError):
        evaluate_records(records, truth)


def test_trace_count_mismatch_is_rejected():
    value = record("a", "L1_抵近")
    value["details"]["tool_calls"] = 999
    with pytest.raises(ValueError, match="disagrees"):
        evaluate_records([value])


def test_unknown_tool_in_trace_is_rejected():
    value = record("a", "L1_抵近", 1)
    value["details"]["trace"] = [{"tool": "invented_tool"}]
    with pytest.raises(ValueError, match="Invalid tool trace"):
        evaluate_records([value])


def test_same_seed_replays_same_manifest_and_different_seed_changes_inputs():
    assert build_manifest(42) == build_manifest(42)
    assert fingerprint(build_manifest(42)) != fingerprint(build_manifest(43))


def test_paired_policies_use_identical_truth_and_manifest_without_consuming_scripts():
    manifest = build_manifest(0)
    original = deepcopy(manifest)
    baseline = run_manifest(manifest, "fixed_glance")
    evidence = run_manifest(manifest, "evidence")
    replay = run_manifest(manifest, "evidence")
    assert manifest == original
    assert baseline["scenario_fingerprint"] == evidence["scenario_fingerprint"]
    assert baseline["truth"] == evidence["truth"]
    assert evidence["metrics"] == replay["metrics"]
    assert [row["level"] for row in evidence["records"]] == [row["level"] for row in replay["records"]]
    assert baseline["metrics"]["avg_tool_calls"]["value"] == 2
    assert evidence["metrics"]["over_escalation_rate"]["value"] == 0


def test_population_variance_is_over_seeds():
    first = run_manifest(build_manifest(0), "evidence")
    second = deepcopy(first)
    second["seed"] = 1
    first["metrics"]["inspection_coverage_rate"]["value"] = 0.25
    second["metrics"]["inspection_coverage_rate"]["value"] = 0.75
    result = aggregate_runs([first, second])[0]["metrics"]
    assert result["inspection_coverage_rate"]["mean"] == 0.5
    assert result["inspection_coverage_rate"]["variance"] == 0.0625
    assert result["false_alarm_resolution_rate"]["mean"] is None


def test_duplicate_seed_in_strategy_is_rejected():
    value = run_manifest(build_manifest(0), "evidence")
    with pytest.raises(ValueError, match="Duplicate seed"):
        aggregate_runs([value, value])


def test_batch_writes_72_rows_and_does_not_overwrite(tmp_path):
    output = tmp_path / "batch"
    result = run_batch([0, 1, 2], output)
    assert result["mode"] == "mock"
    assert {entry["strategy"] for entry in result["strategies"]} == set(STRATEGIES)
    with (output / "items.csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 72
    assert all(row["mode"] == "mock" for row in rows)
    assert {"budget_used", "budget_limit", "nbv_decisions", "ds_conflict", "fused_confidence"} <= set(rows[0])
    assert all(row["algorithm_version"] == "chapter5-table-v1" for row in rows)
    assert all(int(row["budget_used"]) <= 3 for row in rows)
    assert len(list(output.glob("mock_s*.json"))) == 6
    assert len(list(output.glob("scenario_*.json"))) == 3
    assert json.loads((output / "summary.json").read_text(encoding="utf-8"))["source"]["source_dirty"] in (True, False, None)
    previous = (output / "summary.json").read_bytes()
    with pytest.raises(FileExistsError):
        run_batch([0, 1, 2], output)
    assert (output / "summary.json").read_bytes() == previous


@pytest.mark.parametrize("seeds", [[], [0, 0]])
def test_batch_rejects_empty_or_duplicate_seeds(tmp_path, seeds):
    with pytest.raises(ValueError):
        run_batch(seeds, tmp_path / "unused")
    assert not (tmp_path / "unused").exists()


def test_legacy_metric_file_is_recomputed_without_changing_original(tmp_path):
    path = tmp_path / "legacy.json"
    document = {"metrics": {"explicit_unconfirmed_rate": 7.0}, "records": [record("a", "L3_未确认")]}
    path.write_text(json.dumps(document), encoding="utf-8")
    previous = path.read_bytes()
    result = analyze_file(path)
    assert result["mode"] == "unknown"
    assert result["metrics"]["explicit_unconfirmed_rate"]["value"] is None
    assert path.read_bytes() == previous


def test_analyzer_reads_jsonl_and_external_truth(tmp_path):
    path = tmp_path / "run.jsonl"
    truth = tmp_path / "truth.json"
    value = record("a", "L3_未确认")
    value["details"]["algorithm_version"] = "chapter5-table-v1"
    path.write_text(json.dumps(value) + "\n", encoding="utf-8")
    truth.write_text(json.dumps({"a": {"requires_unconfirmed": True}}), encoding="utf-8")
    result = analyze_file(path, truth)
    assert result["metrics"]["explicit_unconfirmed_rate"]["value"] == 1.0
    assert result["algorithm_version"] == "chapter5-table-v1"
