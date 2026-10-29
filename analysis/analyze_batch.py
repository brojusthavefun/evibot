"""Read external runs, validate paired comparisons, and produce auditable reports."""

import argparse
import json
from collections import Counter
from copy import deepcopy
from pathlib import Path

from .export_run import MODES
from .metrics import METRIC_NAMES, aggregate_runs, evaluate_records
from .run_batch import STRATEGIES, fingerprint, revision_metadata, write_csv, write_json


def load_runs(inputs):
    files = []
    explicit = set()
    for name in inputs:
        path = Path(name).resolve()
        if path.is_dir():
            files.extend(sorted(path.glob("*.json")))
        elif path.is_file():
            files.append(path)
            explicit.add(path)
        else:
            raise ValueError("Input not found: " + str(path))
    runs = []
    for path in dict.fromkeys(files):
        document = json.loads(path.read_text(encoding="utf-8-sig"))
        if not isinstance(document, dict) or not isinstance(document.get("records"), list):
            if path in explicit:
                raise ValueError("Expected a complete run object: " + str(path))
            continue
        if (document.get("mode") not in MODES or document.get("strategy") not in STRATEGIES
                or not isinstance(document.get("seed"), int) or isinstance(document.get("seed"), bool)
                or document["seed"] < 0):
            raise ValueError("Run needs mode/strategy/nonnegative seed; use export_run for " + str(path))
        if any(not isinstance(record, dict) or not isinstance(record.get("details", {}), dict)
               for record in document["records"]):
            raise ValueError("Invalid evidence record shape: " + str(path))
        versions = {record.get("details", {}).get("algorithm_version") for record in document["records"]}
        versions.discard(None)
        if document.get("algorithm_version"):
            versions.add(document["algorithm_version"])
        if len(versions) != 1 or not all(isinstance(value, str) and value.strip() for value in versions):
            raise ValueError("Missing or mixed algorithm versions: " + str(path))
        run = deepcopy(document)
        run["algorithm_version"] = next(iter(versions))
        run["source_file"] = str(path)
        run["run_id"] = run.get("run_id") or path.stem
        if not isinstance(run["run_id"], str):
            raise ValueError("Run id must be text")
        if not isinstance(run.get("source", {}), dict):
            raise ValueError("Source metadata must be an object")
        if run.get("truth") is not None and (not isinstance(run["truth"], dict)
                or not all(isinstance(value, dict) for value in run["truth"].values())):
            raise ValueError("Truth must be an object of item labels")
        for field in ("configuration_fingerprint", "scenario_fingerprint"):
            if run.get(field) is not None and (not isinstance(run[field], str)
                    or len(run[field]) != 64 or any(char not in "0123456789abcdef" for char in run[field])):
                raise ValueError("Expected SHA-256 fingerprint: " + field)
        run["metrics"] = evaluate_records(run["records"], run.get("truth"))
        # If export carries the payload, verify fingerprints rather than trusting labels.
        for field in ("scenario", "configuration"):
            if field in run and fingerprint(run[field]) != run.get(field + "_fingerprint"):
                raise ValueError("Fingerprint mismatch: " + field + " in " + str(path))
        runs.append(run)
    if not runs:
        raise ValueError("No complete run objects found")
    identities = [(run["mode"], run["algorithm_version"], run.get("configuration_fingerprint"),
                   source_identity(run), run["run_id"]) for run in runs]
    if len(set(identities)) != len(runs):
        raise ValueError("Duplicate run ids")
    return runs


def source_identity(run):
    source = run.get("source") or {}
    if source.get("source_fingerprint"):
        value = source["source_fingerprint"]
        if not isinstance(value, str) or len(value) != 64 or any(char not in "0123456789abcdef" for char in value):
            raise ValueError("Invalid source fingerprint")
        return fingerprint({"code": value, "python": source.get("python_version", "unspecified")})
    if source.get("source_dirty") is False and source.get("git_revision"):
        revision = source["git_revision"]
        if not isinstance(revision, str) or not revision.strip():
            raise ValueError("Invalid Git revision metadata")
        return fingerprint({"revision": revision, "python": source.get("python_version", "unspecified")})
    return None


def group_runs(runs):
    cohorts = {}
    for run in runs:
        identity = source_identity(run)
        configuration = run.get("configuration_fingerprint")
        verified = bool(identity and configuration and run.get("scenario_fingerprint")
                        and run["mode"] != "unknown")
        key = (run["mode"], run["algorithm_version"], configuration, identity,
               None if verified else run["run_id"])
        cohorts.setdefault(key, []).append(run)
    groups = []
    for key, group in cohorts.items():
        by_seed = {}
        issues = []
        verified = key[-1] is None
        if not verified:
            issues.append("Missing comparable source/configuration/scenario metadata, or unknown mode")
        for run in group:
            pair = by_seed.setdefault(run["seed"], {})
            if run["strategy"] in pair:
                raise ValueError("Duplicate strategy/seed within one cohort")
            pair[run["strategy"]] = run
        for seed, pair in sorted(by_seed.items()):
            if set(pair) != set(STRATEGIES):
                issues.append("Seed {} is missing one policy".format(seed))
                continue
            a, b = (pair[strategy] for strategy in STRATEGIES)
            if a["scenario_fingerprint"] != b["scenario_fingerprint"]:
                issues.append("Seed {} has different scenario inputs".format(seed))
            if [record["item_id"] for record in a["records"]] != [record["item_id"] for record in b["records"]]:
                issues.append("Seed {} has different item order".format(seed))
            if a.get("truth") != b.get("truth"):
                issues.append("Seed {} has different ground truth".format(seed))
        reasons = Counter(code for run in group for record in run["records"]
                          if record["level"] == "L3_未确认"
                          for code in record.get("details", {}).get("reason_codes", []))
        compact = [{field: run.get(field) for field in
                    ("run_id", "source_file", "strategy", "seed", "scenario_fingerprint", "metrics")}
                   for run in group]
        groups.append({"group_id": fingerprint(list(key))[:12], "mode": key[0],
                       "algorithm_version": key[1], "configuration_fingerprint": key[2],
                       "source_identity": key[3], "seeds": sorted(by_seed),
                       "pairing": {"status": "paired" if not issues else "incomplete" if verified else "unverified",
                                   "issues": issues},
                       "strategies": aggregate_runs(group), "runs": compact,
                       "unconfirmed_reason_counts": dict(reasons.most_common())})
    return sorted(groups, key=lambda group: (group["mode"], group["algorithm_version"], group["group_id"]))


def write_report(path, summary):
    lines = ["# 多轮实验分析报告", "", "指标由原始记录重新计算，不采用文件内既有汇总值。",
             "mock 为合成验证，offline 为离线推演，unknown 不能认定为仿真实测；运行模式由数据提供者声明。",
             "误差线为所给种子的总体标准差，不是置信区间。", ""]
    for group in summary["groups"]:
        lines.extend(["## {} · {} · {}".format(group["group_id"], group["mode"], group["algorithm_version"]), "",
                      "配对状态：**{}**；种子：{}。".format(group["pairing"]["status"], group["seeds"]), ""])
        if group["mode"] == "mock":
            lines.extend(["**本组仅为 MOCK 合成验证，不代表 Gazebo 或真实机器人效果。**", ""])
        for issue in group["pairing"]["issues"]:
            lines.append("- " + issue)
        lines.extend(["", "| 指标 | 策略 | 均值 | 总体方差 | 有效轮数 |", "|---|---|---:|---:|---:|"])
        for strategy in group["strategies"]:
            for name, metric in strategy["metrics"].items():
                mean = "不可计算" if metric["mean"] is None else "{:.6g}".format(metric["mean"])
                variance = "—" if metric["variance"] is None else "{:.6g}".format(metric["variance"])
                lines.append("| {} | {} | {} | {} | {}/{} |".format(
                    name, strategy["strategy"], mean, variance, metric["available_runs"], metric["total_runs"]))
        lines.extend(["", "### 缺失指标及原因", ""])
        missing = [(run, name, metric) for run in group["runs"] for name, metric in run["metrics"].items()
                   if metric["status"] != "ok"]
        lines.extend(["- {} / {}：{}".format(run["run_id"], name, metric["status"])
                      for run, name, metric in missing] or ["无缺失指标。"])
        lines.extend(["", "### 未确认原因", "", "同一项可能有多个原因，下列计数不互斥。", ""])
        lines.extend(["- `{}`：{}".format(code, count) for code, count in group["unconfirmed_reason_counts"].items()]
                     or ["无可用 reason_codes，或没有 L3 项。"])
        for figure in group.get("figures", []):
            lines.extend(["", "![{}]({})".format(Path(figure).stem, figure)])
        lines.extend(["", "### 原始记录", ""])
        lines.extend(["- {}：{}".format(run["run_id"], run["source_file"]) for run in group["runs"]])
        lines.append("")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def analyze_batch(inputs, output, plots=False):
    output = Path(output)
    if output.exists():
        raise FileExistsError("Output already exists; choose a new directory")
    groups = group_runs(load_runs(inputs))
    renderer = None
    if plots:
        from .plot_results import render_group
        renderer = render_group
    summary = {"schema_version": 3, "groups": groups,
               "analysis_source": revision_metadata(), "plots_requested": plots,
               "variance_definition": "population variance across seeds"}
    output.mkdir(parents=True, exist_ok=False)
    rows = []
    for group in groups:
        if renderer:
            directory = output / group["group_id"]
            group["figures"] = [path.relative_to(output).as_posix() for path in renderer(group, directory)]
        for run in group["runs"]:
            for name in METRIC_NAMES:
                rows.append({"group_id": group["group_id"], "mode": group["mode"],
                             "algorithm_version": group["algorithm_version"],
                             "run_id": run["run_id"], "strategy": run["strategy"], "seed": run["seed"],
                             "metric": name, **run["metrics"][name]})
    write_csv(output / "metrics.csv", list(rows[0]), rows)
    write_json(output / "summary.json", summary)
    write_report(output / "report.md", summary)
    return summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--plots", action="store_true")
    args = parser.parse_args()
    try:
        result = analyze_batch(args.inputs, args.output, args.plots)
    except (ValueError, KeyError, OSError, ImportError) as exc:
        parser.error(str(exc))
    print("Groups: {}. Report: {}".format(len(result["groups"]), args.output / "report.md"))


if __name__ == "__main__":
    main()
