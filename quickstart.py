#!/usr/bin/env python3
"""Check the local setup and run the actual Agent on four synthetic mock cases."""

import argparse
import sys
import unittest
import uuid
from pathlib import Path

WORKSPACE_ROOT = Path(__file__).resolve().parent
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))


def check_environment():
    if sys.version_info < (3, 8):
        raise RuntimeError("Python 3.8+ is required; use Python 3.10+ for a new development environment")
    import yaml

    print("Python {}.{}.{}; PyYAML {}".format(*sys.version_info[:3], yaml.__version__))
    for name in ("turtlebot3_waffle.yaml", "wheeltec_s100.yaml"):
        path = WORKSPACE_ROOT / "profiles" / name
        profile = yaml.safe_load(path.read_text(encoding="utf-8"))
        if not isinstance(profile, dict) or not profile.get("robot_id") or not profile.get("mobility"):
            raise ValueError("Invalid capability profile: " + name)
        print("Profile: {} ({})".format(name, profile["robot_id"]))


def run_contract_checks():
    loader = unittest.TestLoader()
    suite = unittest.TestSuite(loader.discover(str(WORKSPACE_ROOT / "tests"), pattern=pattern)
                               for pattern in ("test_contract.py", "test_golden_cases.py"))
    result = unittest.TextTestRunner(verbosity=1).run(suite)
    if not result.wasSuccessful() or result.testsRun == 0:
        raise RuntimeError("Contract/Golden Case checks failed")
    print("Contract/Golden Case checks passed: {}".format(result.testsRun))


def demonstrate_evidence_pipeline(log_path):
    from src.agent.run import run_scenario
    from src.robotclaw.interface import EvidenceLevel

    log_path = Path(log_path)
    log_path.parent.mkdir(parents=True, exist_ok=True)
    # Reserve a fresh log before the existing append-only runner writes to it.
    with log_path.open("x", encoding="utf-8"):
        pass
    records = run_scenario("all", log_path)
    expected = [EvidenceLevel.L0_GLANCE, EvidenceLevel.L1_APPROACH,
                EvidenceLevel.L2_CROSS, EvidenceLevel.L3_UNCONFIRMED]
    if [record.level for record in records] != expected:
        raise RuntimeError("Unexpected Agent outputs; inspect the retained log: " + str(log_path))
    for record in records:
        tools = " -> ".join(event["tool"] for event in record.details["trace"])
        print("{}: {}; confidence={:.4f}; {}".format(record.item_id, record.level.value, record.confidence, tools))
    return records


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--log", type=Path, help="New JSONL file; existing files are preserved")
    args = parser.parse_args(argv)
    log_path = args.log if args.log is not None else WORKSPACE_ROOT / "results" / ("quickstart_" + uuid.uuid4().hex + ".jsonl")
    try:
        if log_path.exists():
            raise FileExistsError("Log exists; choose a new --log path: " + str(log_path))
        check_environment()
        run_contract_checks()
        print("MOCK ONLY: synthetic scenarios and calibration fixtures; not Gazebo or hardware results.")
        demonstrate_evidence_pipeline(log_path)
    except (ImportError, OSError, ValueError, RuntimeError) as exc:
        print("Quickstart failed: {}".format(exc), file=sys.stderr)
        return 1
    print("Quickstart passed. Complete Agent trace: " + str(log_path))
    return 0


if __name__ == "__main__":
    sys.exit(main())
