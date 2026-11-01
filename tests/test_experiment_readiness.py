"""Synthetic submission fixtures only; none are ROS/Gazebo measurements."""

import hashlib
import json
from copy import deepcopy
from pathlib import Path

import pytest

from analysis.check_experiments import check_experiments, layout_identity, reference_status
from analysis.run_batch import build_manifest, fingerprint, run_manifest


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    return path


def submission(tmp_path, seeds=(0, 1, 2), same_world=False):
    directory = tmp_path / "submission"
    raw = directory / "raw"
    proofs = directory / "proofs"
    raw.mkdir(parents=True)
    proofs.mkdir()
    evidence = {"runs": {}}
    for index, seed in enumerate(seeds):
        for policy_index, strategy in enumerate(("fixed_glance", "evidence")):
            run = run_manifest(build_manifest(seed), strategy)
            run["mode"] = "ros_gazebo"  # A test label, not actual simulation execution.
            run["run_id"] = "fixture_s{}_{}".format(seed, strategy)
            run["source"] = {"source_fingerprint": "a" * 64, "python_version": "test-runtime"}
            world = "world0" if same_world else "world" + str(seed)
            run["scenario"] = {"layout_seed": seed, "world": "scene.world",
                               "world_sha256": hashlib.sha256(world.encode()).hexdigest(),
                               "checklist": [{"id": record["item_id"]} for record in run["records"]]}
            run["scenario_fingerprint"] = fingerprint(run["scenario"])
            for truth in run["truth"].values():
                truth["initial_alarm"] = False
            start = 1793363377.0 + 20 * index + 5 * policy_index
            run["execution"] = {"started_at_unix": start, "finished_at_unix": start + 2,
                                "initial_robot_pose": {"x": 0.0, "y": 0.0, "theta": 0.0},
                                "reset_verified": False}
            refs = {}
            for kind in ("reset", "world_load"):
                path = proofs / (run["run_id"] + "_" + kind + ".txt")
                path.write_text("Synthetic proof fixture: " + run["run_id"], encoding="utf-8")
                refs[kind] = {"path": path.relative_to(directory).as_posix(),
                              "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}
            evidence["runs"][run["run_id"]] = refs
            save(raw / (run["run_id"] + ".json"), run)
    manifest = save(directory / "evidence.json", evidence)
    return raw, manifest


def change_run(path, function):
    run = json.loads(path.read_text(encoding="utf-8"))
    function(run)
    if "scenario" in run:
        run["scenario_fingerprint"] = fingerprint(run["scenario"])
    save(path, run)


def codes(result):
    return {issue["code"] for group in result["groups"] for issue in group["issues"]}


def test_three_complete_recorded_worlds_are_ready_for_human_review(tmp_path):
    raw, evidence = submission(tmp_path)
    before = {path: path.read_bytes() for path in raw.glob("*.json")}
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert result["status"] == "ready_for_review"
    assert result["groups"][0]["recorded_paired_layouts"] == 3
    assert result["groups"][0]["notes"]  # Zero alarm denominator is not a fake zero metric.
    assert "physical" in result["review_scope"]
    assert len(result["inputs"]) == 6 and result["evidence_manifest"]["sha256"]
    assert all(path.read_bytes() == content for path, content in before.items())
    assert (tmp_path / "review/report.md").is_file()


def test_one_real_pair_is_not_a_complete_three_layout_delivery(tmp_path):
    raw, evidence = submission(tmp_path, (0,))
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert result["status"] == "needs_data"
    assert "insufficient_distinct_layouts" in codes(result)


def test_changing_seed_labels_alone_does_not_create_layouts(tmp_path):
    raw, evidence = submission(tmp_path, same_world=True)
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert result["groups"][0]["recorded_paired_layouts"] == 1
    assert result["status"] == "needs_data"


def test_same_world_with_explicit_different_geometry_can_be_reviewed(tmp_path):
    raw, evidence = submission(tmp_path, same_world=True)
    for path in raw.glob("*.json"):
        def update(run):
            run["scenario"]["layout_state"] = {"models": {"obstacle_box": {
                "x": float(run["seed"]), "y": 1.0, "yaw": 0.0}}}
        change_run(path, update)
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert result["status"] == "ready_for_review"


@pytest.mark.parametrize("change,expected", [
    (lambda run: run["execution"].pop("started_at_unix"), "execution_interval_missing"),
    (lambda run: run["execution"].update(started_at_unix=True), "execution_interval_missing"),
    (lambda run: run["execution"].update(finished_at_unix=0), "execution_interval_missing"),
    (lambda run: run["execution"].update(initial_robot_pose={"x": 0}), "initial_pose_missing"),
    (lambda run: run["scenario"].pop("world_sha256"), "layout_content_missing"),
    (lambda run: run["scenario"].update(checklist=[]), "task_manifest_mismatch"),
])
def test_missing_or_invalid_execution_materials_block_readiness(tmp_path, change, expected):
    raw, evidence = submission(tmp_path)
    change_run(next(raw.glob("*.json")), change)
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert expected in codes(result) and result["status"] == "needs_data"


def test_overlapping_policies_are_flagged(tmp_path):
    raw, evidence = submission(tmp_path)
    first = json.loads((raw / "fixture_s0_fixed_glance.json").read_text(encoding="utf-8"))
    change_run(raw / "fixture_s0_evidence.json", lambda run: run.update(execution=first["execution"]))
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert "overlapping_runs" in codes(result)


def test_reset_flag_without_referenced_materials_is_insufficient(tmp_path):
    raw, evidence = submission(tmp_path)
    for path in raw.glob("*.json"):
        change_run(path, lambda run: run["execution"].update(reset_verified=True))
    result = check_experiments([raw], tmp_path / "review")
    assert {"reset_evidence_missing", "world_load_evidence_missing"} <= codes(result)


def test_tampered_proof_is_not_accepted(tmp_path):
    raw, evidence = submission(tmp_path)
    proof = next((evidence.parent / "proofs").glob("*reset.txt"))
    proof.write_text("changed after manifest", encoding="utf-8")
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert "reset_evidence_missing" in codes(result)
    assert any("evidence_hash_mismatch" in item["message"] for item in result["groups"][0]["issues"])


def test_proof_paths_cannot_escape_manifest_directory(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside.txt"
    outside.write_text("not an allowed proof", encoding="utf-8")
    reference = {"path": "../outside.txt", "sha256": hashlib.sha256(outside.read_bytes()).hexdigest()}
    assert reference_status(reference, root.resolve()) == "reference_outside_evidence_root"
    reference["path"] = str(outside.resolve())
    assert reference_status(reference, root.resolve()) == "absolute_reference_not_allowed"


def test_alarm_label_without_outcome_remains_a_missing_metric(tmp_path):
    raw, evidence = submission(tmp_path)
    for path in raw.glob("*.json"):
        change_run(path, lambda run: run["truth"][run["records"][0]["item_id"]].update(initial_alarm=True))
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert "metric_missing" in codes(result)
    assert any("missing_alarm_outcomes" in item["message"] for item in result["groups"][0]["issues"])


def test_versions_are_not_combined_to_make_three_layouts(tmp_path):
    raw, evidence = submission(tmp_path)
    for path in raw.glob("fixture_s2_*.json"):
        def update(run):
            run["algorithm_version"] = "second-version"
            for record in run["records"]:
                record["details"]["algorithm_version"] = "second-version"
        change_run(path, update)
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert len(result["groups"]) == 2
    assert all(group["status"] == "needs_data" for group in result["groups"])


def test_mock_data_cannot_pass_simulation_submission_check(tmp_path):
    raw, evidence = submission(tmp_path)
    for path in raw.glob("*.json"):
        change_run(path, lambda run: run.update(mode="mock"))
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert "not_simulation" in codes(result)


def test_output_overwrite_and_invalid_manifest_are_rejected(tmp_path):
    raw, evidence = submission(tmp_path)
    output = tmp_path / "review"
    check_experiments([raw], output, evidence)
    with pytest.raises(FileExistsError):
        check_experiments([raw], output, evidence)
    save(evidence, {"runs": []})
    with pytest.raises(ValueError, match="runs object"):
        check_experiments([raw], tmp_path / "bad", evidence)
    assert not (tmp_path / "bad").exists()


def test_layout_identity_ignores_seed_and_rejects_bad_geometry():
    run = {"scenario": {"layout_seed": 0, "world_sha256": "a" * 64}}
    changed = deepcopy(run)
    changed["scenario"].update(layout_seed=1, world="renamed.world")
    assert layout_identity(run) == layout_identity(changed)
    changed["scenario"]["layout_state"] = {"models": {"box": {"x": True, "y": 1, "yaw": 0}}}
    assert layout_identity(changed) is None


def test_missing_runtime_blocks_readiness_even_if_metadata_pairing_succeeds(tmp_path):
    raw, evidence = submission(tmp_path)
    for path in raw.glob("*.json"):
        change_run(path, lambda run: run["source"].pop("python_version"))
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert "runtime_version_missing" in codes(result)
    assert result["status"] == "needs_data"


def test_same_run_id_in_different_code_groups_cannot_reuse_sidecar_implicitly(tmp_path):
    raw, evidence = submission(tmp_path)
    original = json.loads((raw / "fixture_s0_evidence.json").read_text(encoding="utf-8"))
    other = deepcopy(original)
    other["source"]["source_fingerprint"] = "b" * 64
    save(raw / "other_code_same_id.json", other)
    result = check_experiments([raw], tmp_path / "review", evidence)
    assert "ambiguous_run_id" in codes(result)
    assert result["status"] == "needs_data"
