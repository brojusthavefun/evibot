#!/usr/bin/env python3
"""Run one inspection with exclusive local control and complete, non-overwriting export."""

import argparse
import hashlib
import os
import sys
import time
import uuid
from dataclasses import asdict
from pathlib import Path

import yaml

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from analysis.export_run import export_run
from analysis.run_batch import STRATEGIES, revision_metadata
from analysis.simulation_guard import simulation_guard
from src.agent.agent import EvidenceAgent
from src.robotclaw.sim_claw import SimRobotClaw


def _scene_state(claw):
    result = {}
    for name, pose in getattr(claw, "model_states_cache", {}).items():
        result[name] = {
            "position": {axis: getattr(pose.position, axis) for axis in ("x", "y", "z")},
            "orientation": {axis: getattr(pose.orientation, axis) for axis in ("x", "y", "z", "w")},
        }
    return result


def run_simulation_inspection(strategy="evidence", seed=0, output_dir=None,
                              world_file=None, allow_offline=False):
    if strategy not in STRATEGIES or not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        raise ValueError("Provide a known strategy and nonnegative integer seed")
    output = Path(output_dir) if output_dir is not None else WORKSPACE_ROOT / "results/analysis_review/raw_runs"
    export_path = output / "sim_s{}_{}.json".format(seed, strategy)
    if export_path.exists():
        raise FileExistsError("Existing run preserved; choose a fresh --output directory: " + str(export_path))
    checklist = yaml.safe_load((WORKSPACE_ROOT / "data/checklist_12.yaml").read_text(encoding="utf-8"))
    profile = yaml.safe_load((WORKSPACE_ROOT / "profiles/turtlebot3_waffle.yaml").read_text(encoding="utf-8"))
    truth_path = WORKSPACE_ROOT / "data/ground_truth.yaml"
    truth = yaml.safe_load(truth_path.read_text(encoding="utf-8")) if truth_path.exists() else None
    profile["inspection_strategy"] = strategy
    world = Path(world_file) if world_file is not None else WORKSPACE_ROOT / "src/sim/worlds/evibot_house.world"

    with simulation_guard() as control:
        # Capture code before execution, not after an uncontrolled development interval.
        source = revision_metadata()
        claw = SimRobotClaw(use_move_base=True)
        connected = bool(claw.is_connected)
        if not connected and not allow_offline:
            raise RuntimeError("ROS/Gazebo is not connected; use --allow-offline only for declared offline checks")
        if connected and not world.is_file():
            raise FileNotFoundError("Provide the actual world file with --world-file: " + str(world))
        world_hash = hashlib.sha256(world.read_bytes()).hexdigest() if world.is_file() else None
        execution = {
            **control, "run_session_id": uuid.uuid4().hex,
            "initial_robot_pose": asdict(claw.current_pose),
            "initial_scene_models": _scene_state(claw),
            "reset_verified": False,
            "sensor_sources": {"observe": "gazebo_geometry_with_scripted_state" if connected else "scripted",
                               "zoom_in": "unavailable", "query_iot": "scripted", "ask_human": "scripted"},
        }
        execution["started_at_unix"] = time.time()
        start = time.monotonic()
        records = EvidenceAgent(claw, profile, checklist).run()
        duration = time.monotonic() - start
        execution["finished_at_unix"] = time.time()
        rows = []
        for record in records:
            row = asdict(record)
            # Preserve an explicitly supplied outcome; never infer it from the final level.
            if "resolved_as_false_alarm" in row["details"]:
                outcome = row["details"]["resolved_as_false_alarm"]
                if not isinstance(outcome, bool):
                    raise ValueError("Alarm outcome must be an explicit boolean")
                row["resolved_as_false_alarm"] = outcome
            rows.append(row)
        document = export_run(
            export_path, rows, mode="ros_gazebo" if connected else "offline",
            strategy=strategy, seed=seed,
            scenario={"checklist": checklist, "layout_seed": seed,
                      "world": world.name, "world_sha256": world_hash},
            profile=profile, truth=truth, source=source, duration_s=duration, execution=execution,
        )
    print("Mode: {}. Strategy: {}. Raw run: {}".format(document["mode"], strategy, export_path))
    for name, metric in document["metrics"].items():
        print("{}: {} ({})".format(name, metric["value"], metric["status"]))
    print("Seed labels do not change the layout. Reset the scene between policies; preserve external reset evidence.")
    return document


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--strategy", choices=STRATEGIES, default="evidence")
    parser.add_argument("--seed", type=int, default=0, help="Layout label; does not randomize Gazebo")
    parser.add_argument("--output", type=Path, help="Fresh batch directory; existing files are preserved")
    parser.add_argument("--world-file", type=Path, help="Actual world file used by Gazebo")
    parser.add_argument("--allow-offline", action="store_true")
    args = parser.parse_args()
    try:
        run_simulation_inspection(args.strategy, args.seed, args.output, args.world_file, args.allow_offline)
    except (ValueError, OSError, RuntimeError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
