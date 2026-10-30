"""Portable complete-run export; caller declares the actual execution mode."""

import json
import math
import uuid
from copy import deepcopy
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone
from pathlib import Path

from .metrics import evaluate_records
from .run_batch import STRATEGIES, fingerprint, revision_metadata


MODES = ("mock", "ros_gazebo", "offline", "unknown")


def export_run(path, records, *, mode, strategy, seed, scenario, profile,
               truth=None, source=None, duration_s=None, execution=None):
    if mode not in MODES or strategy not in STRATEGIES:
        raise ValueError("Declare a supported mode and strategy")
    if not isinstance(seed, int) or isinstance(seed, bool) or seed < 0:
        raise ValueError("Seed must be a nonnegative integer")
    if not isinstance(scenario, dict) or not scenario or not isinstance(profile, dict):
        raise ValueError("Scenario identity and actual profile are required")
    rows = [asdict(record) if is_dataclass(record) else deepcopy(record) for record in records]
    if not rows or any(not isinstance(row, dict) or not isinstance(row.get("details"), dict) for row in rows):
        raise ValueError("Complete evidence objects are required")
    versions = {row.get("details", {}).get("algorithm_version") for row in rows}
    if len(versions) != 1 or not all(isinstance(version, str) and version.strip() for version in versions):
        raise ValueError("Every record must identify the same algorithm version")
    for row in rows:
        if not {"item_id", "level", "confidence", "sources", "timestamp", "reason", "details"} <= set(row):
            raise ValueError("Export complete EvidenceRecord fields, including details")
        if not isinstance(row["details"].get("trace"), list):
            raise ValueError("Complete tool trace is required for new exports")
        confidence = row["confidence"]
        timestamp = row["timestamp"]
        if (not isinstance(confidence, (int, float)) or isinstance(confidence, bool)
                or not math.isfinite(confidence) or not 0 <= confidence <= 1):
            raise ValueError("Invalid evidence confidence")
        if (not isinstance(timestamp, (int, float)) or isinstance(timestamp, bool)
                or not math.isfinite(timestamp) or timestamp <= 0):
            raise ValueError("Invalid evidence timestamp")
        if (not isinstance(row["item_id"], str) or not row["item_id"].strip()
                or not isinstance(row["sources"], list) or not all(isinstance(value, str) for value in row["sources"])
                or not isinstance(row["reason"], str)):
            raise ValueError("Invalid evidence identity, sources or reason")
    configuration = deepcopy(profile)
    configured_strategy = configuration.pop("inspection_strategy", strategy)
    if configured_strategy != strategy:
        raise ValueError("Strategy metadata disagrees with the profile")
    metrics = evaluate_records(rows, truth)
    if duration_s is not None:
        if (not isinstance(duration_s, (int, float)) or isinstance(duration_s, bool)
                or not math.isfinite(duration_s) or duration_s < 0):
            raise ValueError("Invalid measured duration")
    source = deepcopy(source) if source is not None else revision_metadata()
    if not isinstance(source, dict):
        raise ValueError("Source metadata must be an object")
    if execution is not None and not isinstance(execution, dict):
        raise ValueError("Execution metadata must be an object")
    document = {"schema_version": 3, "run_id": uuid.uuid4().hex,
                "exported_at": datetime.now(timezone.utc).isoformat(),
                "mode": mode, "strategy": strategy, "seed": seed,
                "algorithm_version": next(iter(versions)),
                "scenario": deepcopy(scenario), "scenario_fingerprint": fingerprint(scenario),
                "configuration": configuration, "configuration_fingerprint": fingerprint(configuration),
                "source": source,
                "duration_s": duration_s, "truth": deepcopy(truth), "records": rows, "metrics": metrics}
    if execution is not None:
        document["execution"] = deepcopy(execution)
    encoded = json.dumps(document, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as stream:
        stream.write(encoded)
    return document
