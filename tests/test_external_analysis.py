import json
from copy import deepcopy
from dataclasses import asdict

import pytest

from analysis.analyze_batch import analyze_batch, group_runs, load_runs
from analysis.export_run import export_run
from analysis.run_batch import build_manifest, fingerprint, run_batch, run_manifest
from src.agent.agent import EvidenceAgent
from src.agent.scenarios import configure_scenario, mock_algorithm_profile
from src.robotclaw.mock_claw import MockRobotClaw


def run_doc(seed=0, strategy="evidence"):
    document = run_manifest(build_manifest(seed), strategy)
    document["source"] = {"git_revision": "a" * 40, "source_dirty": False,
                          "source_fingerprint": "b" * 64, "python_version": "3.12.14"}
    document["run_id"] = "seed{}_{}".format(seed, strategy)
    return document


def save(path, document):
    path.write_text(json.dumps(document, ensure_ascii=False), encoding="utf-8")
    return path


def paired_folder(tmp_path, seeds=(0, 1, 2)):
    directory = tmp_path / "inputs"
    directory.mkdir()
    for seed in seeds:
        for strategy in ("fixed_glance", "evidence"):
            save(directory / ("s{}_{}.json".format(seed, strategy)), run_doc(seed, strategy))
    return directory


def test_export_accepts_dataclass_records_and_keeps_trace_and_input_objects(tmp_path):
    claw = MockRobotClaw()
    item = configure_scenario(claw, "l0")
    profile = mock_algorithm_profile(item)
    records = EvidenceAgent(claw, profile, [item]).run()
    before = deepcopy(profile)
    path = tmp_path / "raw" / "run.json"
    document = export_run(path, records, mode="mock", strategy="evidence", seed=0,
                          scenario={"checklist": [item], "layout_seed": 0}, profile=profile)
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["records"][0]["details"]["trace"] == asdict(records[0])["details"]["trace"]
    assert document["mode"] == "mock"
    assert document["configuration_fingerprint"] == fingerprint(profile)
    assert profile == before
    assert saved["source"]["source_fingerprint"]
    with pytest.raises(FileExistsError):
        export_run(path, records, mode="mock", strategy="evidence", seed=0,
                   scenario={"checklist": [item]}, profile=profile)


@pytest.mark.parametrize("change", [{"mode": "guess"}, {"seed": -1}, {"seed": True},
                                    {"strategy": "typo"}, {"duration_s": float("nan")}])
def test_export_rejects_invalid_metadata_before_creating_file(tmp_path, change):
    source = run_doc()
    values = {"mode": "mock", "strategy": "evidence", "seed": 0,
              "scenario": {"layout": 0}, "profile": {}}
    values.update(change)
    path = tmp_path / "invalid.json"
    with pytest.raises(ValueError):
        export_run(path, source["records"], **values)
    assert not path.exists()


def test_export_rejects_incomplete_records_or_wrong_strategy(tmp_path):
    records = run_doc()["records"]
    records[0]["details"].pop("trace")
    with pytest.raises(ValueError, match="trace"):
        export_run(tmp_path / "a.json", records, mode="mock", strategy="evidence", seed=0,
                   scenario={"layout": 0}, profile={})
    with pytest.raises(ValueError, match="Strategy metadata"):
        export_run(tmp_path / "b.json", run_doc()["records"], mode="mock", strategy="evidence", seed=0,
                   scenario={"layout": 0}, profile={"inspection_strategy": "fixed_glance"})


@pytest.mark.parametrize("field,value", [("confidence", 1.5), ("confidence", True),
                                         ("timestamp", 0), ("sources", "camera"), ("reason", None)])
def test_export_rejects_invalid_evidence_fields(tmp_path, field, value):
    records = run_doc()["records"]
    records[0][field] = value
    with pytest.raises(ValueError):
        export_run(tmp_path / "invalid.json", records, mode="mock", strategy="evidence", seed=0,
                   scenario={"layout": 0}, profile={})


def test_complete_external_batch_is_paired_and_recomputed(tmp_path):
    directory = paired_folder(tmp_path)
    path = directory / "s0_evidence.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    payload["metrics"]["inspection_coverage_rate"]["value"] = 999
    save(path, payload)
    result = analyze_batch([directory], tmp_path / "analysis")
    assert len(result["groups"]) == 1
    group = result["groups"][0]
    assert group["pairing"] == {"status": "paired", "issues": []}
    assert group["seeds"] == [0, 1, 2]
    assert all(run["metrics"]["inspection_coverage_rate"]["value"] <= 1 for run in group["runs"])
    assert (tmp_path / "analysis" / "metrics.csv").exists()
    report = (tmp_path / "analysis" / "report.md").read_text(encoding="utf-8")
    assert "MOCK" in report and "missing_alarm_annotations" in report
    assert group["unconfirmed_reason_counts"]


def test_incomplete_pair_is_not_reported_as_valid_comparison(tmp_path):
    path = save(tmp_path / "only.json", run_doc())
    group = analyze_batch([path], tmp_path / "out")["groups"][0]
    assert group["pairing"]["status"] == "incomplete"
    assert "missing one policy" in group["pairing"]["issues"][0]


@pytest.mark.parametrize("field,value", [("scenario_fingerprint", "c" * 64),
                                         ("truth", None)])
def test_different_inputs_or_truth_block_pairing(tmp_path, field, value):
    a = run_doc(strategy="fixed_glance")
    b = run_doc()
    b[field] = value
    files = [save(tmp_path / "a.json", a), save(tmp_path / "b.json", b)]
    group = group_runs(load_runs(files))[0]
    assert group["pairing"]["status"] == "incomplete"
    assert group["pairing"]["issues"]


def test_different_item_order_blocks_pairing(tmp_path):
    a = run_doc(strategy="fixed_glance")
    b = run_doc()
    b["records"].reverse()
    group = group_runs(load_runs([save(tmp_path / "a.json", a), save(tmp_path / "b.json", b)]))[0]
    assert any("item order" in issue for issue in group["pairing"]["issues"])


@pytest.mark.parametrize("field,value", [("mode", "offline"), ("algorithm_version", "other-version"),
                                         ("configuration_fingerprint", "d" * 64)])
def test_different_modes_versions_and_configurations_form_separate_groups(tmp_path, field, value):
    a = run_doc(strategy="fixed_glance")
    b = run_doc()
    b[field] = value
    if field == "algorithm_version":
        for record in b["records"]:
            record["details"][field] = value
    groups = group_runs(load_runs([save(tmp_path / "a.json", a), save(tmp_path / "b.json", b)]))
    assert len(groups) == 2
    assert all(group["pairing"]["status"] == "incomplete" for group in groups)


def test_unknown_mode_or_unfingerprinted_dirty_source_remains_unverified(tmp_path):
    a = run_doc()
    a["mode"] = "unknown"
    b = run_doc(strategy="fixed_glance")
    b["source"] = {"git_revision": "a" * 40, "source_dirty": True}
    groups = group_runs(load_runs([save(tmp_path / "a.json", a), save(tmp_path / "b.json", b)]))
    assert all(group["pairing"]["status"] == "unverified" for group in groups)
    a["mode"] = "mock"
    a["source"] = {"git_revision": "a" * 40, "source_dirty": False, "python_version": "3.8.10"}
    b["source"] = {"git_revision": "a" * 40, "source_dirty": False, "python_version": "3.12.14"}
    separate_runtimes = group_runs(load_runs([save(tmp_path / "a.json", a), save(tmp_path / "b.json", b)]))
    assert len(separate_runtimes) == 2


def test_duplicate_runs_or_duplicate_policy_seed_are_rejected(tmp_path):
    a = run_doc()
    first = save(tmp_path / "a.json", a)
    with pytest.raises(ValueError, match="Duplicate run ids"):
        load_runs([first, save(tmp_path / "b.json", a)])
    a["run_id"] = "different_export_same_seed"
    with pytest.raises(ValueError, match="Duplicate strategy/seed"):
        group_runs(load_runs([first, save(tmp_path / "c.json", a)]))


def test_export_payload_fingerprint_is_checked(tmp_path):
    a = run_doc()
    a["scenario"] = {"tampered_layout": True}
    with pytest.raises(ValueError, match="Fingerprint mismatch"):
        load_runs([save(tmp_path / "a.json", a)])


def test_summary_and_scenario_json_are_skipped_in_directory_scan(tmp_path):
    directory = paired_folder(tmp_path, (0,))
    save(directory / "summary.json", {"strategies": []})
    save(directory / "scenario_0.json", build_manifest(0))
    assert len(load_runs([directory])) == 2


def test_analysis_does_not_overwrite_or_modify_inputs(tmp_path):
    directory = paired_folder(tmp_path, (0,))
    before = {path: path.read_bytes() for path in directory.glob("*.json")}
    output = tmp_path / "out"
    analyze_batch([directory], output)
    with pytest.raises(FileExistsError):
        analyze_batch([directory], output)
    assert all(path.read_bytes() == content for path, content in before.items())


def test_fresh_mock_runner_produces_pairable_metadata(tmp_path):
    directory = tmp_path / "batch"
    run_batch([0, 1, 2], directory)
    groups = group_runs(load_runs([directory]))
    assert len(groups) == 1
    assert groups[0]["pairing"]["status"] == "paired"


def test_plots_are_created_for_complete_group_and_label_mock(tmp_path):
    pytest.importorskip("matplotlib")
    directory = paired_folder(tmp_path, (0,))
    output = tmp_path / "out"
    summary = analyze_batch([directory], output, plots=True)
    figures = summary["groups"][0]["figures"]
    assert len(figures) == 2
    assert all((output / figure).read_bytes().startswith(b"\x89PNG") for figure in figures)


def test_missing_metrics_draw_no_fake_zero_points(tmp_path):
    pytest.importorskip("matplotlib")
    import matplotlib.pyplot as plt
    from analysis.plot_results import metric_axis
    group = {"pairing": {"status": "paired"}, "strategies": [
        {"strategy": strategy, "metrics": {"avg_tool_calls": {"status": "incomplete"}}}
        for strategy in ("fixed_glance", "evidence")], "runs": []}
    figure, axis = plt.subplots()
    metric_axis(axis, group, "avg_tool_calls", "Calls")
    assert not axis.lines and not axis.collections
    assert sum(text.get_text() == "Unavailable" for text in axis.texts) == 2
    plt.close(figure)


def test_tool_call_chart_range_contains_cost_values():
    pytest.importorskip("matplotlib")
    import matplotlib.pyplot as plt
    from analysis.plot_results import metric_axis
    group = group_runs([run_doc(strategy="fixed_glance"), run_doc()])[0]
    figure, axis = plt.subplots()
    metric_axis(axis, group, "avg_tool_calls", "Calls")
    assert axis.get_ylim()[1] > 4
    plt.close(figure)


def test_rate_chart_does_not_clip_standard_deviation_at_zero():
    pytest.importorskip("matplotlib")
    import matplotlib.pyplot as plt
    from analysis.plot_results import metric_axis
    group = group_runs([run_doc(strategy="fixed_glance"), run_doc()])[0]
    for strategy in group["strategies"]:
        if strategy["strategy"] == "evidence":
            metric = strategy["metrics"]["inspection_coverage_rate"]
            metric["mean"], metric["stddev"] = 1 / 3, (2 ** 0.5) / 3
    figure, axis = plt.subplots()
    metric_axis(axis, group, "inspection_coverage_rate", "Coverage", True)
    assert axis.get_ylim()[0] < (1 - 2 ** 0.5) / 3
    plt.close(figure)
