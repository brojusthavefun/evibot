"""Regression checks for truthful navigation, unavailable zoom and run isolation."""

import hashlib
import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from analysis.simulation_guard import master_identity, simulation_guard
from src.robotclaw import sim_claw
from src.robotclaw.interface import EvidenceLevel, EvidenceRecord, Pose2D
from src.sim import run_sim_inspection as runner


def reactive_claw(monkeypatch, waypoints):
    monkeypatch.setattr(sim_claw, "ROS_AVAILABLE", False)
    claw = sim_claw.SimRobotClaw(use_move_base=False)
    monkeypatch.setattr(sim_claw, "ROS_AVAILABLE", True)
    monkeypatch.setattr(sim_claw, "Twist", object, raising=False)
    claw.is_connected = True
    claw.commands = []
    claw.cmd_vel_pub = SimpleNamespace(publish=claw.commands.append)
    monkeypatch.setattr(claw, "_plan_topological_path", lambda start, goal: waypoints)
    return claw


def test_failed_waypoint_stops_route_and_returns_failure(monkeypatch):
    first, final = Pose2D(1, 0, 0), Pose2D(2, 0, 0)
    claw = reactive_claw(monkeypatch, [first, final])
    attempted = []

    def fail(pose, is_final):
        attempted.append(pose)
        return False

    monkeypatch.setattr(claw, "_drive_to_subgoal", fail)
    result = claw.move_to(final)
    assert not result.reached and result.error_message
    assert attempted == [first]
    assert len(claw.commands) == 1


@pytest.mark.parametrize("pose", [Pose2D(9, 0, 0), Pose2D(0, 0, 0.3)])
def test_successful_helper_does_not_hide_bad_final_pose(monkeypatch, pose):
    target = Pose2D(0, 0, 0)
    claw = reactive_claw(monkeypatch, [target])
    claw.current_pose = pose
    monkeypatch.setattr(claw, "_drive_to_subgoal", lambda *args, **kwargs: True)
    assert claw.move_to(target).reached is False


def test_real_arrival_accepts_wrapped_heading(monkeypatch):
    target = Pose2D(0, 0, -3.13)
    claw = reactive_claw(monkeypatch, [target])
    claw.current_pose = Pose2D(0.1, 0.1, 3.13)
    monkeypatch.setattr(claw, "_drive_to_subgoal", lambda *args, **kwargs: True)
    result = claw.move_to(target)
    assert result.reached and result.error_message is None


def test_navigation_exception_still_stops_base(monkeypatch):
    claw = reactive_claw(monkeypatch, [Pose2D(0, 0, 0)])

    def fail(*args, **kwargs):
        raise RuntimeError("controller disconnected")

    monkeypatch.setattr(claw, "_drive_to_subgoal", fail)
    with pytest.raises(RuntimeError, match="disconnected"):
        claw.move_to(Pose2D(0, 0, 0))
    assert len(claw.commands) == 1


@pytest.mark.parametrize("bbox", [[0.25, 0.25, 0.75, 0.75], [0, 0, 1, 1], []])
def test_unimplemented_zoom_cannot_create_normal_evidence(monkeypatch, bbox):
    monkeypatch.setattr(sim_claw, "ROS_AVAILABLE", False)
    result = sim_claw.SimRobotClaw().zoom_in(bbox)
    assert not result.is_valid and not result.detections
    assert result.crop_path is None and result.sharpness == 0
    assert "zoom_detector_unavailable" in result.error_message


def test_agent_cannot_confirm_using_unavailable_sim_zoom(monkeypatch):
    from src.agent.agent import EvidenceAgent
    from src.agent.scenarios import configure_scenario, mock_algorithm_profile
    from src.robotclaw.mock_claw import MockRobotClaw

    monkeypatch.setattr(sim_claw, "ROS_AVAILABLE", False)
    mock = MockRobotClaw()
    item = configure_scenario(mock, "l1")
    item["alt_views"] = []
    mock.zoom_in = sim_claw.SimRobotClaw().zoom_in
    record = EvidenceAgent(mock, mock_algorithm_profile(item), [item]).run()[0]
    assert record.level == EvidenceLevel.L3_UNCONFIRMED
    assert "zoom_insufficient" in record.details["reason_codes"]


def guard_child(directory, uri="http://127.0.0.1:11311", crash=False):
    script = """
import os, sys
from analysis.simulation_guard import simulation_guard
try:
    with simulation_guard(sys.argv[2], sys.argv[1]):
        print('acquired', flush=True)
        if sys.argv[3] == 'crash':
            os._exit(0)
except RuntimeError:
    sys.exit(23)
"""
    return subprocess.run([sys.executable, "-c", script, str(directory), uri, "crash" if crash else "normal"],
                          cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True, timeout=15)


def test_second_process_is_blocked_for_same_master_then_allowed(tmp_path):
    with simulation_guard("http://localhost:11311/", tmp_path):
        assert guard_child(tmp_path).returncode == 23
        assert guard_child(tmp_path, "http://localhost:11312").returncode == 0
    assert guard_child(tmp_path).returncode == 0


def test_os_releases_lock_after_process_exit(tmp_path):
    result = guard_child(tmp_path, crash=True)
    assert result.returncode == 0 and "acquired" in result.stdout
    with simulation_guard("http://localhost:11311", tmp_path):
        pass


def test_guard_releases_when_inspection_raises(tmp_path):
    with pytest.raises(ValueError):
        with simulation_guard(directory=tmp_path):
            raise ValueError("inspection failed")
    with simulation_guard(directory=tmp_path):
        pass


@pytest.mark.parametrize("uri", ["ftp://localhost:11311", "http://user:secret@localhost:11311", "localhost"])
def test_guard_rejects_ambiguous_master_addresses(uri):
    with pytest.raises(ValueError):
        master_identity(uri)


def inspection_fixture(tmp_path, monkeypatch, connected=True):
    root = tmp_path / "workspace"
    (root / "data").mkdir(parents=True)
    (root / "profiles").mkdir()
    checklist = [{"id": name} for name in ("alarm", "required", "extra")]
    truth = {"alarm": {"requires_unconfirmed": False, "initial_alarm": True},
             "required": {"requires_unconfirmed": True, "initial_alarm": False},
             "extra": {"requires_unconfirmed": False, "initial_alarm": False}}
    for path, value in [(root / "data/checklist_12.yaml", checklist),
                        (root / "data/ground_truth.yaml", truth),
                        (root / "profiles/turtlebot3_waffle.yaml", {})]:
        path.write_text(json.dumps(value), encoding="utf-8")
    world = root / "actual.world"
    world.write_text("<sdf version='1.6'><world name='test'/></sdf>", encoding="utf-8")
    records = [EvidenceRecord(item_id=name, level=level, sources=["observe"], confidence=0.94,
                              timestamp=1793363377.0, reason="fixture",
                              details={"algorithm_version": "safety-regression-v1", "tool_calls": 2,
                                       "trace": [{"tool": "move_to"}, {"tool": "observe"}]})
               for name, level in (("alarm", EvidenceLevel.L2_CROSS), ("required", EvidenceLevel.L1_APPROACH),
                                   ("extra", EvidenceLevel.L3_UNCONFIRMED))]
    state = {"calls": []}

    def make_claw(**kwargs):
        state["calls"].append("connect")
        return SimpleNamespace(is_connected=connected, current_pose=Pose2D(0, 0, 0), model_states_cache={})

    class Agent:
        def __init__(self, *args):
            state["calls"].append("agent")

        def run(self):
            return records

    def source():
        state["calls"].append("source")
        return {"source_fingerprint": "a" * 64, "python_version": "test", "source_dirty": True}

    monkeypatch.setattr(runner, "WORKSPACE_ROOT", root)
    monkeypatch.setattr(runner, "SimRobotClaw", make_claw)
    monkeypatch.setattr(runner, "EvidenceAgent", Agent)
    monkeypatch.setattr(runner, "revision_metadata", source)
    monkeypatch.setattr(runner, "simulation_guard", lambda: simulation_guard(directory=tmp_path / "locks"))
    return root, world, records, state


def test_runner_uses_truth_intersection_and_does_not_infer_alarm_resolution(tmp_path, monkeypatch):
    root, world, records, state = inspection_fixture(tmp_path, monkeypatch)
    (root / "results").mkdir()
    legacy = root / "results/metrics.json"
    legacy.write_text("existing captain data", encoding="utf-8")
    result = runner.run_simulation_inspection(output_dir=root / "new_batch", world_file=world)
    assert result["metrics"]["explicit_unconfirmed_rate"]["value"] == 0
    assert result["metrics"]["over_escalation_rate"]["value"] == 0.5
    assert result["metrics"]["avg_tool_calls"]["value"] == 2
    assert result["metrics"]["false_alarm_resolution_rate"]["status"] == "missing_alarm_outcomes"
    assert legacy.read_text(encoding="utf-8") == "existing captain data"
    assert state["calls"] == ["source", "connect", "agent"]
    assert result["scenario"]["world_sha256"] == hashlib.sha256(world.read_bytes()).hexdigest()
    assert result["execution"]["host_local_lock"] and not result["execution"]["reset_verified"]
    assert result["execution"]["sensor_sources"]["query_iot"] == "scripted"
    assert result["execution"]["initial_robot_pose"] == {"x": 0, "y": 0, "theta": 0}
    assert "resolved_as_false_alarm" not in result["records"][0]


def test_runner_preserves_explicit_alarm_outcome(tmp_path, monkeypatch):
    root, world, records, state = inspection_fixture(tmp_path, monkeypatch)
    records[0].details["resolved_as_false_alarm"] = True
    result = runner.run_simulation_inspection(output_dir=root / "raw", world_file=world)
    assert result["metrics"]["false_alarm_resolution_rate"]["value"] == 1


def test_existing_output_is_rejected_before_robot_connection(tmp_path, monkeypatch):
    root, world, records, state = inspection_fixture(tmp_path, monkeypatch)
    output = root / "raw"
    output.mkdir()
    path = output / "sim_s0_evidence.json"
    path.write_text("preserved", encoding="utf-8")
    with pytest.raises(FileExistsError):
        runner.run_simulation_inspection(output_dir=output, world_file=world)
    assert path.read_text(encoding="utf-8") == "preserved"
    assert not state["calls"]


def test_disconnected_runner_fails_instead_of_silently_claiming_simulation(tmp_path, monkeypatch):
    root, world, records, state = inspection_fixture(tmp_path, monkeypatch, connected=False)
    with pytest.raises(RuntimeError, match="not connected"):
        runner.run_simulation_inspection(output_dir=root / "raw", world_file=world)
    assert "agent" not in state["calls"]
    result = runner.run_simulation_inspection(output_dir=root / "offline", allow_offline=True)
    assert result["mode"] == "offline"
    assert result["scenario"]["world_sha256"] is None


def test_connected_runner_requires_actual_world_before_running_agent(tmp_path, monkeypatch):
    root, world, records, state = inspection_fixture(tmp_path, monkeypatch)
    with pytest.raises(FileNotFoundError, match="world"):
        runner.run_simulation_inspection(output_dir=root / "raw", world_file=root / "missing.world")
    assert "agent" not in state["calls"]


def test_export_retains_execution_metadata_without_folding_it_into_scenario(tmp_path, monkeypatch):
    from analysis.export_run import export_run

    root, world, records, state = inspection_fixture(tmp_path, monkeypatch)
    execution = {"initial_robot_pose": {"x": 1}, "reset_verified": False}
    result = export_run(root / "export.json", records, mode="offline", strategy="evidence", seed=0,
                        scenario={"layout": 0}, profile={}, execution=execution)
    execution["initial_robot_pose"]["x"] = 99
    assert result["execution"]["initial_robot_pose"]["x"] == 1
    assert result["scenario"] == {"layout": 0}
    with pytest.raises(ValueError, match="Execution"):
        export_run(root / "invalid.json", records, mode="offline", strategy="evidence", seed=0,
                   scenario={"layout": 0}, profile={}, execution=[])
    assert not (root / "invalid.json").exists()
