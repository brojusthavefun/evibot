"""Recompute one run from evidence JSON/JSONL without inventing missing truth."""

import argparse
import json
from pathlib import Path

from .metrics import evaluate_records


def analyze_file(path, truth_path=None):
    path = Path(path)
    if path.suffix.lower() == ".jsonl":
        records = [json.loads(line) for line in path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
        document = {}
    else:
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(document, list):
            records, document = document, {}
        else:
            records = document["records"]
    truth = document.get("truth")
    if truth_path is not None:
        truth = json.loads(Path(truth_path).read_text(encoding="utf-8-sig"))
    versions = {record.get("details", {}).get("algorithm_version") for record in records}
    versions.discard(None)
    if document.get("algorithm_version"):
        versions.add(document["algorithm_version"])
    if len(versions) > 1:
        raise ValueError("Mixed algorithm versions in one run")
    return {"schema_version": 1, "mode": document.get("mode", "unknown"),
            "algorithm_version": next(iter(versions)) if versions else "unspecified",
            "strategy": document.get("strategy", "unknown"), "source_file": str(path),
            "total_items": len(records), "metrics": evaluate_records(records, truth)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--truth", type=Path, help="Truth object keyed by exact item ids")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        report = analyze_file(args.input, args.truth)
        encoded = json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        if args.output:
            args.output.parent.mkdir(parents=True, exist_ok=True)
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(encoded)
        print(encoded, end="")
    except (ValueError, KeyError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
