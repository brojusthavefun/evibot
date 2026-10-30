"""Paired mock A/B batches. Synthetic inputs are not simulation measurements."""

import argparse
import csv
import hashlib
import json
import random
import subprocess
import platform
from copy import deepcopy
from dataclasses import asdict, replace
from pathlib import Path

from src.agent.agent import EvidenceAgent
from src.agent.rules import ALGORITHM_VERSION, SPEC_REFERENCE
from src.agent.scenarios import SCENARIOS, configure_scenario, mock_algorithm_profile
from src.robotclaw.mock_claw import MockRobotClaw
from .metrics import METRIC_NAMES, aggregate_runs, evaluate_records


STRATEGIES = ("fixed_glance", "evidence")


def build_manifest(seed):
    """Twelve synthetic tasks: three repetitions of the four verified fixtures."""
    rng = random.Random(seed)
    cases = []
    for index, name in enumerate(SCENARIOS * 3):
        available = rng.choice((True, True, False)) if name in ("l1", "l2") else name != "l3"
        cases.append({"item_id": "mock_{:02d}_{}".format(index + 1, name),
                      "scenario": name, "support_available": available,
                      "clear_confidence": rng.choice((0.90, 0.94, 0.98)),
                      "blocked_occlusion": rng.choice((0.35, 0.60, 0.80)),
                      "requires_unconfirmed": not available})
        item = configure_scenario(MockRobotClaw(), name)
        cases[-1]["algorithm_profile"] = mock_algorithm_profile(item)
    return {"schema_version": 2, "mode": "mock", "seed": seed,
            "algorithm_fixture": "chapter5-synthetic-v1",
            "description": "Synthetic fixture variants, not the official twelve-item checklist",
            "cases": cases}


def fingerprint(manifest):
    encoded = json.dumps(manifest, sort_keys=True, ensure_ascii=False, allow_nan=False).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def configure_case(claw, case, seed):
    item = configure_scenario(claw, case["scenario"])
    item["id"] = case["item_id"]
    if case["scenario"] == "l0":
        observation = claw.preset_observes["front_door"]
        observation.detections[0].confidence = case["clear_confidence"]
    elif case["scenario"] == "l1":
        blocked, clear = claw.observe_sequences["front_door"]
        blocked.occlusion = case["blocked_occlusion"]
        clear.detections = deepcopy(clear.detections)
        clear.detections[0].confidence = case["clear_confidence"]
        if not case["support_available"]:
            claw.observe_sequences["front_door"] = [blocked, deepcopy(blocked)]
    elif case["scenario"] == "l2":
        key = "gas_sensor_kitchen:ppm"
        claw.preset_iots[key] = replace(claw.preset_iots[key],
                                        timestamp=1790000000.0 + seed,
                                        stale=not case["support_available"])
    return item


def run_manifest(manifest, strategy):
    if strategy not in STRATEGIES:
        raise ValueError("Unknown strategy: " + strategy)
    if manifest.get("schema_version") != 2 or manifest.get("algorithm_fixture") != "chapter5-synthetic-v1":
        raise ValueError("Manifest algorithm fixture/version does not match current runner")
    records = []
    truth = {}
    for case in manifest["cases"]:
        # Separate scripts prevent one policy's calls from consuming the other's inputs.
        claw = MockRobotClaw()
        item = configure_case(claw, case, manifest["seed"])
        profile = deepcopy(case["algorithm_profile"])
        profile["inspection_strategy"] = strategy
        record = EvidenceAgent(claw, profile, [item]).run()[0]
        records.append(asdict(record))
        truth[item["id"]] = {"requires_unconfirmed": case["requires_unconfirmed"]}
    return {"schema_version": 2, "mode": "mock", "strategy": strategy,
            "algorithm_version": ALGORITHM_VERSION, "spec_reference": SPEC_REFERENCE,
            "seed": manifest["seed"], "scenario_fingerprint": fingerprint(manifest),
            "configuration_fingerprint": fingerprint([case["algorithm_profile"] for case in manifest["cases"]]),
            "truth": truth, "records": records, "metrics": evaluate_records(records, truth)}


def revision_metadata():
    root = Path(__file__).resolve().parents[1]
    digest = hashlib.sha256()
    for folder in (root / "src", root / "analysis"):
        for path in sorted(folder.rglob("*.py")):
            digest.update(path.relative_to(root).as_posix().encode("utf-8") + b"\0")
            digest.update(path.read_bytes() + b"\0")
    metadata = {"source_fingerprint": digest.hexdigest(), "python_version": platform.python_version()}
    try:
        revision = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root,
                                           stderr=subprocess.DEVNULL, text=True).strip()
        status = subprocess.check_output(["git", "status", "--porcelain"], cwd=root,
                                         stderr=subprocess.DEVNULL, text=True)
        return {**metadata, "git_revision": revision, "source_dirty": bool(status.strip())}
    except (OSError, subprocess.CalledProcessError):
        return {**metadata, "git_revision": None, "source_dirty": None}


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def write_csv(path, fields, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def run_batch(seeds, output):
    if not seeds or len(seeds) != len(set(seeds)):
        raise ValueError("Provide one or more distinct seeds")
    output = Path(output)
    if output.exists():
        raise FileExistsError("Output already exists; choose a new directory: " + str(output))
    source = revision_metadata()
    manifests = [build_manifest(seed) for seed in seeds]
    runs = [run_manifest(manifest, strategy) for manifest in manifests for strategy in STRATEGIES]
    summary = {"schema_version": 2, "mode": "mock", "source": source,
               "algorithm_version": ALGORITHM_VERSION, "spec_reference": SPEC_REFERENCE,
               "variance_definition": "population variance across the supplied seeds",
               "notes": ["Synthetic mock inputs; not ROS/Gazebo or competition results",
                         "Both policies honor minimum evidence levels and explicitly retain uncertainty",
                         "Alarm metric unavailable without explicit alarm annotations/outcomes"],
               "strategies": aggregate_runs(runs)}
    output.mkdir(parents=True, exist_ok=False)
    item_rows = []
    metric_rows = []
    for manifest in manifests:
        write_json(output / ("scenario_" + str(manifest["seed"]) + ".json"), manifest)
    for run in runs:
        run_id = "mock_s{}_{}".format(run["seed"], run["strategy"])
        run["source"] = source
        run["run_id"] = run_id
        write_json(output / (run_id + ".json"), run)
        for record in run["records"]:
            fusion_details = record["details"]["fusion"] or {}
            item_rows.append({"run_id": run_id, "mode": "mock", "seed": run["seed"],
                              "algorithm_version": ALGORITHM_VERSION,
                              "strategy": run["strategy"], "scenario_fingerprint": run["scenario_fingerprint"],
                              "item_id": record["item_id"], "level": record["level"],
                              "confidence": record["confidence"],
                              "requires_unconfirmed": run["truth"][record["item_id"]]["requires_unconfirmed"],
                              "tool_calls": record["details"]["tool_calls"],
                              "budget_used": record["details"]["budget"]["used"],
                              "budget_limit": record["details"]["budget"]["limit"],
                              "fused_confidence": fusion_details.get("confidence"),
                              "ds_conflict": max((step["conflict"] for step in fusion_details.get("steps", [])), default=None),
                              "nbv_decisions": json.dumps(record["details"]["nbv_decisions"], ensure_ascii=False),
                              "fusion": json.dumps(record["details"]["fusion"], ensure_ascii=False),
                              "reason_codes": json.dumps(record["details"]["reason_codes"], ensure_ascii=False)})
        for name in METRIC_NAMES:
            metric_rows.append({"run_id": run_id, "mode": "mock", "seed": run["seed"],
                                "algorithm_version": ALGORITHM_VERSION,
                                "strategy": run["strategy"], "metric": name, **run["metrics"][name]})
    write_csv(output / "items.csv", list(item_rows[0]), item_rows)
    write_csv(output / "metrics.csv", list(metric_rows[0]), metric_rows)
    write_json(output / "summary.json", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--seeds", nargs="+", type=int, default=[0, 1, 2])
    parser.add_argument("--output", type=Path, default=Path("results/mock_batch"))
    args = parser.parse_args()
    try:
        summary = run_batch(args.seeds, args.output)
    except (ValueError, FileExistsError) as exc:
        parser.error(str(exc))
    print("MOCK ONLY: paired policies, {} seeds, 12 synthetic tasks per run".format(len(args.seeds)))
    for strategy in summary["strategies"]:
        print(strategy["strategy"])
        for name, metric in strategy["metrics"].items():
            print("  {}: mean={}, variance={}, status={}".format(
                name, metric["mean"], metric["variance"], metric["status"]))
    print("Output: " + str(args.output))


if __name__ == "__main__":
    main()
