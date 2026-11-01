"""Run deterministic pure Python L0-L3 scenarios and save evidence logs."""

import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .agent import EvidenceAgent
from .scenarios import SCENARIOS, configure_scenario, mock_algorithm_profile
from src.robotclaw.mock_logging import LoggingMockRobotClaw


def run_l0(log_path):
    return run_scenario("l0", log_path)


def run_scenario(name, log_path):
    records = []
    for scenario in SCENARIOS if name == "all" else (name,):
        claw = LoggingMockRobotClaw(log_path)
        item = configure_scenario(claw, scenario)
        records.extend(EvidenceAgent(claw, mock_algorithm_profile(item), [item]).run())
    return records


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=SCENARIOS + ("all",), default="l0")
    parser.add_argument("--log", type=Path)
    parser.add_argument("--summary", action="store_true", help="Print one concise line per record")
    args = parser.parse_args()
    log_path = args.log or Path("results/" + args.scenario + "_run.jsonl")
    records = run_scenario(args.scenario, log_path)
    if args.summary:
        for record in records:
            tools = " -> ".join(event["tool"] for event in record.details["trace"])
            print(f"{record.item_id}: {record.level.value}; {tools}")
    else:
        print(json.dumps([asdict(record) for record in records], ensure_ascii=False, indent=2))
    print(f"Log: {log_path}")


if __name__ == "__main__":
    main()
