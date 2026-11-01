"""Check D4 submission materials without certifying physical experiment validity."""

import argparse
import hashlib
import json
import math
import sys
from collections import Counter
from pathlib import Path

from .analyze_batch import group_runs, load_runs
from .run_batch import fingerprint, revision_metadata, write_json


REQUIRED_LAYOUTS = 3
EXPECTED_ITEMS = 12


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def sha256(value):
    return isinstance(value, str) and len(value) == 64 and all(char in "0123456789abcdef" for char in value)


def layout_identity(run):
    """Use recorded world content/geometry, never seed or human layout labels."""
    scenario = run.get("scenario")
    if not isinstance(scenario, dict):
        return None
    world = scenario.get("world_sha256")
    if world is not None and not sha256(world):
        return None
    state = scenario.get("layout_state")
    geometry = None
    if state is not None:
        models = state.get("models") if isinstance(state, dict) else None
        if not isinstance(models, dict) or not models:
            return None
        geometry = {}
        for name, pose in models.items():
            if (not isinstance(name, str) or not name.strip() or not isinstance(pose, dict)
                    or not all(finite(pose.get(key)) for key in ("x", "y", "yaw"))
                    or ("z" in pose and not finite(pose["z"]))):
                return None
            geometry[name] = {key: float(pose.get(key, 0.0)) for key in ("x", "y", "z", "yaw")}
    if world is None and geometry is None:
        return None
    return fingerprint({"world_sha256": world, "geometry": geometry})


def reference_status(reference, root):
    """Only hash files below the explicit evidence root, including resolved symlinks."""
    if not isinstance(reference, dict) or not isinstance(reference.get("path"), str) or not sha256(reference.get("sha256")):
        return "missing_or_invalid_reference"
    relative = Path(reference["path"])
    if relative.is_absolute():
        return "absolute_reference_not_allowed"
    path = (root / relative).resolve()
    try:
        path.relative_to(root)
    except ValueError:
        return "reference_outside_evidence_root"
    if not path.is_file():
        return "evidence_file_missing"
    digest = hashlib.sha256()
    try:
        with path.open("rb") as stream:
            for block in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(block)
    except OSError:
        return "evidence_file_unreadable"
    return "ok" if digest.hexdigest() == reference["sha256"] else "evidence_hash_mismatch"


def load_evidence(path):
    if path is None:
        return {}, None
    path = Path(path).resolve()
    document = json.loads(path.read_text(encoding="utf-8-sig"))
    if (not isinstance(document, dict) or not isinstance(document.get("runs"), dict)
            or any(not isinstance(value, dict) for value in document["runs"].values())):
        raise ValueError("Evidence manifest must contain a runs object keyed by run_id")
    return document["runs"], path.parent


def check_group(group, runs, evidence, evidence_root, ambiguous_ids=()):
    issues = []
    notes = []

    def issue(code, message, run=None):
        value = {"code": code, "message": message}
        if run is not None:
            value.update({"run_id": run["run_id"], "seed": run["seed"], "strategy": run["strategy"]})
        issues.append(value)

    if group["mode"] != "ros_gazebo":
        issue("not_simulation", "本组模式不是 ros_gazebo，不能用于本次仿真交付审核")
    if group["pairing"]["status"] != "paired":
        issue("metadata_not_paired", "; ".join(group["pairing"]["issues"]))
    pairs = {}
    intervals = []
    for run in runs:
        if run["run_id"] in ambiguous_ids:
            issue("ambiguous_run_id", "跨组重复run_id不能唯一关联旁路材料，请分组分别检查", run)
        runtime = run.get("source", {}).get("python_version")
        if not isinstance(runtime, str) or not runtime.strip() or runtime == "unspecified":
            issue("runtime_version_missing", "缺少明确的Python运行时版本", run)
        pairs.setdefault(run["seed"], {})[run["strategy"]] = run
        scenario = run.get("scenario")
        scenario = scenario if isinstance(scenario, dict) else {}
        checklist = scenario.get("checklist")
        ids = [record["item_id"] for record in run["records"]]
        if (len(ids) != EXPECTED_ITEMS or not isinstance(checklist, list)
                or not all(isinstance(item, dict) for item in checklist)
                or [item.get("id") for item in checklist] != ids):
            issue("task_manifest_mismatch", "需要正式12项清单，且顺序与运行记录一致", run)
        if layout_identity(run) is None:
            issue("layout_content_missing", "缺少有效 world_sha256 或显式布局几何；seed标签不能替代布局", run)
        execution = run.get("execution")
        execution = execution if isinstance(execution, dict) else {}
        start, end = execution.get("started_at_unix"), execution.get("finished_at_unix")
        if not finite(start) or not finite(end) or start <= 0 or end <= start:
            issue("execution_interval_missing", "缺少有效的运行起止时间，无法核对串行执行", run)
        else:
            intervals.append((start, end, run))
        pose = execution.get("initial_robot_pose")
        if not isinstance(pose, dict) or not all(finite(pose.get(key)) for key in ("x", "y", "theta")):
            issue("initial_pose_missing", "缺少有效初始机器人位姿", run)
        for name, code, label in (("reset", "reset_evidence_missing", "复位"),
                                  ("world_load", "world_load_evidence_missing", "实际世界加载")):
            references = evidence.get(run["run_id"], {})
            status = (reference_status(references.get(name), evidence_root)
                      if evidence_root is not None else "missing_manifest")
            if status != "ok":
                issue(code, "{}材料未通过文件校验：{}".format(label, status), run)
        for name, metric in run["metrics"].items():
            if metric["status"] not in ("ok", "no_applicable_items"):
                issue("metric_missing", "{}：{}".format(name, metric["status"]), run)
            elif metric["status"] == "no_applicable_items":
                notes.append({"run_id": run["run_id"], "metric": name,
                              "message": "无适用样本，保留不可计算状态，不补零"})

    layouts = {}
    for seed, pair in sorted(pairs.items()):
        if set(pair) != {"fixed_glance", "evidence"}:
            continue
        a, b = pair["fixed_glance"], pair["evidence"]
        identity = layout_identity(a)
        comparable = (identity is not None and identity == layout_identity(b)
                      and a.get("scenario_fingerprint") == b.get("scenario_fingerprint")
                      and a.get("truth") == b.get("truth")
                      and [r["item_id"] for r in a["records"]] == [r["item_id"] for r in b["records"]])
        if comparable:
            layouts.setdefault(identity, []).append(seed)
        else:
            issue("layout_pair_mismatch", "seed={} 的两策略没有相同、可核对的场景内容".format(seed))
    if len(layouts) < REQUIRED_LAYOUTS:
        issue("insufficient_distinct_layouts", "本组仅有 {} 种成对记录布局，要求至少 {} 种".format(len(layouts), REQUIRED_LAYOUTS))
    for seeds in layouts.values():
        if len(seeds) > 1:
            notes.append({"seeds": seeds, "message": "这些种子记录相同世界/布局，只计一种布局"})
    ordered = sorted(intervals, key=lambda value: value[0])
    for index, (start, end, run) in enumerate(ordered):
        for other_start, other_end, other in ordered[index + 1:]:
            overlap = min(end, other_end) - max(start, other_start)
            if overlap > 0:
                issue("overlapping_runs", "运行 {} 与 {} 时间重叠 {:.3f}s；本项目按串行交付核对".format(
                    run["run_id"], other["run_id"], overlap))
    return {"group_id": group["group_id"], "mode": group["mode"],
            "algorithm_version": group["algorithm_version"], "seeds": group["seeds"],
            "recorded_paired_layouts": len(layouts), "required_layouts": REQUIRED_LAYOUTS,
            "status": "needs_data" if issues else "ready_for_review", "issues": issues, "notes": notes,
            "run_ids": [run["run_id"] for run in runs]}


def check_experiments(inputs, output, evidence_file=None):
    output = Path(output)
    if output.exists():
        raise FileExistsError("Output exists; choose a fresh review directory")
    runs = load_runs(inputs)
    groups = group_runs(runs)
    evidence, evidence_root = load_evidence(evidence_file)
    by_file = {run["source_file"]: run for run in runs}
    ambiguous_ids = {value for value, count in Counter(run["run_id"] for run in runs).items() if count > 1}
    checks = [check_group(group, [by_file[run["source_file"]] for run in group["runs"]], evidence, evidence_root, ambiguous_ids)
              for group in groups]
    result = {"schema_version": 1, "status": "ready_for_review" if all(
        group["status"] == "ready_for_review" for group in checks) else "needs_data",
        "required_layouts_per_cohort": REQUIRED_LAYOUTS, "groups": checks,
        "review_scope": "Recorded materials only; file hashes do not certify physical reset, sensor accuracy, or experimental validity",
        "analysis_source": revision_metadata(),
        "inputs": [{"run_id": run["run_id"], "path": run["source_file"],
                    "sha256": hashlib.sha256(Path(run["source_file"]).read_bytes()).hexdigest()} for run in runs],
        "evidence_manifest": {"path": str(Path(evidence_file).resolve()),
                              "sha256": hashlib.sha256(Path(evidence_file).read_bytes()).hexdigest()} if evidence_file is not None else None}
    lines = ["# D4 实验材料接收检查", "", "总体状态：**{}**。".format(result["status"]), "",
             "本工具只核对记录与材料。ready_for_review 表示材料可交人工审核，不代表物理实验验收通过。",
             "每个代码/配置/运行模式组独立要求至少3种成对布局；不跨组凑数量。复位与世界加载文件需人工审阅内容。", ""]
    for group in checks:
        lines.extend(["## {} · {} · {}".format(group["group_id"], group["mode"], group["status"]), "",
                      "种子：{}；成对记录布局：{}/{}。".format(group["seeds"], group["recorded_paired_layouts"], REQUIRED_LAYOUTS), "",
                      "### 待补与待核对", ""])
        lines.extend(["- `{}`：{}{}".format(item["code"], item.get("run_id", ""),
                       " — " + item["message"]) for item in group["issues"]] or ["材料检查未发现缺项；仍需人工审核。"])
        lines.extend(["", "### 统计说明", ""])
        lines.extend(["- " + item["message"] for item in group["notes"]] or ["无额外说明。"])
        lines.append("")
    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "checks.json", result)
    (output / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--evidence", type=Path, help="Sidecar manifest; references are relative to its directory")
    args = parser.parse_args()
    try:
        result = check_experiments(args.inputs, args.output, args.evidence)
    except (ValueError, OSError, KeyError, TypeError) as exc:
        parser.error(str(exc))
    print("{}: {}".format(result["status"], args.output / "report.md"))
    return 0 if result["status"] == "ready_for_review" else 1


if __name__ == "__main__":
    sys.exit(main())
