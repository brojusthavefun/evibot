from copy import deepcopy

import pytest

from analysis.metrics import aggregate_runs
from analysis.run_batch import build_manifest, run_manifest
from src.agent.agent import EvidenceAgent
from src.agent.fusion import bayesian_update, combine_masses
from src.agent.nbv import action_cost, entropy, information_gain
from src.agent.scenarios import configure_scenario, mock_algorithm_profile
from src.robotclaw.interface import DetectionItem, MoveResult, ObserveResult, Pose2D
from src.robotclaw.mock_claw import MockRobotClaw


def _build_scenario(name):
    claw = MockRobotClaw()
    item = configure_scenario(claw, name)
    return claw, item, mock_algorithm_profile(item)


def run(claw, item, profile):
    records = EvidenceAgent(claw, profile, [item]).run()
    assert len(records) == len(claw.emitted_evidences) == 1
    return records[0]


def normal_observation(confidence):
    return ObserveResult([DetectionItem("normal", confidence, [0, 0, 1, 1])], {}, 0.01)


@pytest.mark.parametrize("confidence,level", [(0.8999, "L3_未确认"), (0.9, "L1_抵近"), (0.95, "L1_抵近")])
def test_l1_uses_chapter_table_threshold(confidence, level):
    claw, item, profile = _build_scenario("l1")
    claw.observe_sequences["front_door"][1] = normal_observation(confidence)
    record = run(claw, item, profile)
    assert record.level == level
    assert record.details["thresholds"]["L1"] == 0.90


@pytest.mark.parametrize("confidence,level", [(0.9199, "L3_未确认"), (0.92, "L2_交叉"), (0.95, "L2_交叉")])
def test_l2_applies_fused_belief_threshold_without_adding_to_visual_score(confidence, level):
    claw, item, profile = _build_scenario("l2")
    model = profile["algorithm"]["fusion"]["normal_masses"]
    model["visual"] = {"normal": confidence, "hazard": 0, "unknown": 1 - confidence}
    model["gas_sensor_kitchen"] = {"normal": 0, "hazard": 0, "unknown": 1}
    record = run(claw, item, profile)
    assert record.level == level
    assert record.details["fusion"]["confidence"] == pytest.approx(confidence)


def test_missing_fusion_calibration_cannot_be_guessed_from_detection_confidence():
    claw, item, profile = _build_scenario("l2")
    del profile["algorithm"]["fusion"]
    record = run(claw, item, profile)
    assert record.level == "L3_未确认"
    assert "fusion_configuration_missing" in record.details["reason_codes"]


def test_missing_nbv_model_does_not_silently_follow_view_order():
    claw, item, profile = _build_scenario("l1")
    del profile["algorithm"]["nbv"]
    record = run(claw, item, profile)
    assert record.level == "L3_未确认"
    assert "nbv_configuration_missing" in record.details["reason_codes"]
    assert sum(event["tool"] == "move_to" for event in record.details["trace"]) == 1


def test_total_budget_includes_initial_observation_and_failed_views_and_blocks_extra_zoom():
    claw, item, profile = _build_scenario("l1")
    item["alt_views"] = [{"pose": {"x": x, "y": 0.5, "theta": 0}, "label": "v" + str(x)}
                         for x in (2, 3, 4)]
    profile = mock_algorithm_profile(item)
    for x in (2, 3):
        claw.preset_moves["{:.2f},0.50".format(x)] = MoveResult(False, 1, Pose2D(1, 0.5, 0))
    record = run(claw, item, profile)
    assert record.details["budget"] == {"used": 3, "limit": 3}
    assert record.details["approach_attempts"] == 2
    assert not any(event["tool"] == "zoom_in" for event in record.details["trace"])
    assert len(record.details["nbv_decisions"]) == 2
    assert len({decision["selected_view"] for decision in record.details["nbv_decisions"]}) == 2


def test_local_zoom_consumes_one_shared_budget_slot():
    claw, item, profile = _build_scenario("l2")
    record = run(claw, item, profile)
    assert record.details["budget"] == {"used": 2, "limit": 3}
    assert record.details["trace"][-1]["budget_used"] == 2


def test_escalation_ticket_has_item_reasons_budget_and_trace_references():
    claw, item, profile = _build_scenario("l3")
    record = run(claw, item, profile)
    ticket = record.details["escalation_ticket"]
    assert ticket["item_id"] == item["id"]
    assert ticket["status"] == "needs_human_review"
    assert "minimum_requires_l3" in ticket["reason_codes"]
    assert ticket["budget"]["used"] <= 3
    assert ticket["evidence_steps"] == list(range(1, len(record.details["trace"]) + 1))


def test_entropy_known_values_and_no_information_observation():
    assert entropy({"normal": 0.5, "hazard": 0.5}) == 1
    assert entropy({"normal": 1, "hazard": 0}) == 0
    assert information_gain({"normal": 0.5, "hazard": 0.5}, [
        {"probability": 1, "posterior": {"normal": 0.5, "hazard": 0.5}}]) == 0


def test_information_gain_known_symmetric_channel():
    gain = information_gain({"normal": 0.5, "hazard": 0.5}, [
        {"probability": 0.5, "posterior": {"normal": 0.9, "hazard": 0.1}},
        {"probability": 0.5, "posterior": {"normal": 0.1, "hazard": 0.9}}])
    assert gain == pytest.approx(0.5310044064)


def test_inconsistent_predicted_posteriors_are_rejected():
    with pytest.raises(ValueError, match="marginals"):
        information_gain({"normal": 0.5, "hazard": 0.5}, [
            {"probability": 1, "posterior": {"normal": 0.9, "hazard": 0.1}}])


@pytest.mark.parametrize("coefficients", [{}, {"alpha": -1, "beta": 1, "gamma": 1, "settle_s": 1},
                                         {"alpha": 0, "beta": 0, "gamma": 0, "settle_s": 0}])
def test_invalid_or_zero_cost_is_not_patched_with_an_invented_epsilon(coefficients):
    with pytest.raises((ValueError, KeyError)):
        action_cost(Pose2D(0, 0, 0), Pose2D(1, 0, 0), coefficients)


def test_nbv_selects_better_utility_instead_of_first_list_entry():
    claw, item, profile = _build_scenario("l1")
    near = item["alt_views"][0]
    far = {"label": "far", "pose": {"x": 5, "y": 0.5, "theta": 0}}
    item["alt_views"] = [far, near]
    profile = mock_algorithm_profile(item)
    result = run(claw, item, profile)
    decision = result.details["nbv_decisions"][0]
    assert decision["selected_view"] == "door_front"
    assert [entry["view_id"] for entry in decision["scores"]] == ["far", "door_front"]
    assert decision["scores"][1]["score"] > decision["scores"][0]["score"]


def test_no_positive_information_gain_skips_candidate_move():
    claw, item, profile = _build_scenario("l1")
    for prediction in profile["algorithm"]["nbv"]["rounds"]:
        prediction["predictions"]["door_front"] = [
            {"probability": 1, "posterior": {"normal": 0.5, "hazard": 0.5}}]
    record = run(claw, item, profile)
    assert record.level == "L3_未确认"
    assert "no_positive_information_gain" in record.details["reason_codes"]
    assert record.details["approach_attempts"] == 0


def test_missing_later_round_model_is_recorded_without_guessing_a_new_prior():
    claw, item, profile = _build_scenario("l1")
    item["alt_views"].append({"label": "second", "pose": {"x": 2, "y": 0.5, "theta": 0}})
    profile = mock_algorithm_profile(item)
    profile["algorithm"]["nbv"]["rounds"] = profile["algorithm"]["nbv"]["rounds"][:1]
    claw.preset_moves["1.20,0.50"] = MoveResult(False, 1, Pose2D(1, 0.5, 0))
    record = run(claw, item, profile)
    assert record.level == "L3_未确认"
    assert "nbv_configuration_invalid" in record.details["reason_codes"]


@pytest.mark.parametrize("conflict,status", [(0.3499, "ok"), (0.35, "conflict"), (1.0, "conflict")])
def test_ds_conflict_boundary_and_total_conflict_do_not_divide_by_zero(conflict, status):
    result = combine_masses({"normal": 1, "hazard": 0, "unknown": 0},
                            {"normal": 0, "hazard": conflict, "unknown": 1 - conflict})
    assert result["status"] == status
    assert result["conflict"] == pytest.approx(conflict)
    if status == "conflict":
        assert result["combined"] is None


def test_ds_complementary_sources_reduce_unknown_mass():
    result = combine_masses({"normal": 0.8, "hazard": 0, "unknown": 0.2},
                            {"normal": 0.7, "hazard": 0, "unknown": 0.3})
    assert result["conflict"] == 0
    assert result["combined"] == pytest.approx({"normal": 0.94, "hazard": 0, "unknown": 0.06})


@pytest.mark.parametrize("mass", [{"normal": 0.8, "hazard": 0, "unknown": 0.3},
                                 {"normal": float("nan"), "hazard": 0, "unknown": 0},
                                 {"normal": -0.1, "hazard": 0, "unknown": 1.1}])
def test_invalid_masses_are_rejected(mass):
    with pytest.raises(ValueError):
        combine_masses(mass, {"normal": 0, "hazard": 0, "unknown": 1})


def test_agent_uses_ds_conflict_to_escalate():
    claw, item, profile = _build_scenario("l2")
    masses = profile["algorithm"]["fusion"]["normal_masses"]
    masses["visual"] = {"normal": 1, "hazard": 0, "unknown": 0}
    masses["gas_sensor_kitchen"] = {"normal": 0, "hazard": 0.35, "unknown": 0.65}
    result = run(claw, item, profile)
    assert result.level == "L3_未确认"
    assert result.confidence == 0
    assert "ds_conflict_limit_reached" in result.details["reason_codes"]


def test_independence_assumption_cannot_be_omitted():
    claw, item, profile = _build_scenario("l2")
    profile["algorithm"]["fusion"]["independent_sources"] = False
    result = run(claw, item, profile)
    assert result.level == "L3_未确认"
    assert "fusion_configuration_invalid" in result.details["reason_codes"]


def test_bayesian_update_uses_given_likelihood_and_rejects_impossible_observation():
    result = bayesian_update({"normal": 0.5, "hazard": 0.5}, {"normal": 0.2, "hazard": 0.8})
    assert result == pytest.approx({"normal": 0.2, "hazard": 0.8})
    with pytest.raises(ValueError, match="zero probability"):
        bayesian_update({"normal": 0.5, "hazard": 0.5}, {"normal": 0, "hazard": 0})


def test_aggregation_separates_algorithm_versions():
    current = run_manifest(build_manifest(0), "evidence")
    old = deepcopy(current)
    old["algorithm_version"] = "old-prototype"
    result = aggregate_runs([current, old])
    assert {group["algorithm_version"] for group in result} == {"old-prototype", "chapter5-table-v1"}


def test_old_mock_manifest_must_not_be_silently_reinterpreted():
    manifest = build_manifest(0)
    manifest["schema_version"] = 1
    with pytest.raises(ValueError, match="does not match"):
        run_manifest(manifest, "evidence")
