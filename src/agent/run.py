"""Pure Python L0 fixture using the captain's Golden Case 1 observation."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .agent import EvidenceAgent
from src.robotclaw.interface import DetectionItem, ObserveResult
from src.robotclaw.mock_logging import LoggingMockRobotClaw


def run_l0(log_path):
    claw = LoggingMockRobotClaw(log_path)
    claw.preset_observes["front_door"] = ObserveResult(
        detections=[DetectionItem("door_closed", 0.96, [0.1, 0.1, 0.9, 0.9])],
        scene_graph={"door_state": "closed_and_locked"}, occlusion=0.02)
    # A separate fixture: real A1 requires L1, so never lower the official YAML.
    item = {"id": "demo_A1_L0", "target_id": "front_door",
            "pose": {"x": 1.0, "y": 0.5, "theta": 0.0},
            "alt_views": [], "cross_sources": [], "min_level": "L0"}
    return EvidenceAgent(claw, {}, [item]).run()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, default=Path("results/l0_run.jsonl"))
    args = parser.parse_args()
    records = run_l0(args.log)
    print(json.dumps([asdict(record) for record in records], ensure_ascii=False, indent=2))
    print(f"Log: {args.log}")


if __name__ == "__main__":
    main()
