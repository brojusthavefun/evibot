"""Metrics with explicit denominators and missing-data status."""

import math
import statistics


LEVELS = {"L0_掠过", "L1_抵近", "L2_交叉", "L3_未确认"}
METRIC_NAMES = ("inspection_coverage_rate", "explicit_unconfirmed_rate",
                "false_alarm_resolution_rate", "avg_tool_calls", "over_escalation_rate")


def ratio(numerator, denominator, missing_status=None):
    if missing_status:
        return {"value": None, "numerator": numerator, "denominator": denominator,
                "status": missing_status}
    return {"value": numerator / denominator if denominator else None,
            "numerator": numerator, "denominator": denominator,
            "status": "ok" if denominator else "no_applicable_items"}


def evaluate_records(records, truth=None):
    """Analyze one run. Truth is keyed by item id and is independent of outputs."""
    if not records:
        raise ValueError("A run must contain at least one evidence record")
    ids = [record["item_id"] for record in records]
    if len(set(ids)) != len(ids):
        raise ValueError("Duplicate item ids in one run")
    if any(record.get("level") not in LEVELS for record in records):
        raise ValueError("Unknown evidence level")
    if truth is not None and set(truth) != set(ids):
        raise ValueError("Truth item ids must exactly match the run")
    total = len(records)
    confirmed = sum(record["level"] in ("L1_抵近", "L2_交叉") for record in records)
    result = {"inspection_coverage_rate": ratio(confirmed, total)}
    complete_truth = truth is not None and all(
        isinstance(truth[item_id].get("requires_unconfirmed"), bool) for item_id in ids)
    if complete_truth:
        unresolved = [record for record in records if truth[record["item_id"]]["requires_unconfirmed"]]
        resolvable = [record for record in records if not truth[record["item_id"]]["requires_unconfirmed"]]
        result["explicit_unconfirmed_rate"] = ratio(
            sum(record["level"] == "L3_未确认" for record in unresolved), len(unresolved))
        result["over_escalation_rate"] = ratio(
            sum(record["level"] == "L3_未确认" for record in resolvable), len(resolvable))
    else:
        result["explicit_unconfirmed_rate"] = ratio(None, None, "missing_ground_truth")
        result["over_escalation_rate"] = ratio(None, None, "missing_ground_truth")

    # The task brief defines this as resolved false alarms / all original alarms.
    # L2 by itself does not establish either of these facts.
    if truth is not None and all(isinstance(truth[item_id].get("initial_alarm"), bool) for item_id in ids):
        alarms = [record for record in records if truth[record["item_id"]]["initial_alarm"]]
        if all(isinstance(record.get("resolved_as_false_alarm"), bool) for record in alarms):
            if any(record["resolved_as_false_alarm"] and record["level"] != "L2_交叉" for record in alarms):
                raise ValueError("False-alarm resolution requires L2 cross evidence")
            result["false_alarm_resolution_rate"] = ratio(
                sum(record["resolved_as_false_alarm"] for record in alarms), len(alarms))
        else:
            result["false_alarm_resolution_rate"] = ratio(None, len(alarms), "missing_alarm_outcomes")
    else:
        result["false_alarm_resolution_rate"] = ratio(None, None, "missing_alarm_annotations")

    calls = []
    for record in records:
        details = record.get("details", {})
        trace = details.get("trace")
        if not isinstance(trace, list):
            break
        if any(not isinstance(event, dict) or event.get("tool") not in
               ("move_to", "observe", "zoom_in", "query_iot", "ask_human", "emit_evidence")
               for event in trace):
            raise ValueError("Invalid tool trace")
        count = sum(event["tool"] != "emit_evidence" for event in trace)
        if "tool_calls" in details and details["tool_calls"] != count:
            raise ValueError("Tool count disagrees with trace")
        calls.append(count)
    result["avg_tool_calls"] = (ratio(sum(calls), total) if len(calls) == total
                                else ratio(None, total, "missing_tool_trace"))
    return result


def aggregate_runs(runs):
    """Report population variance across seeds; never fill missing metrics with zero."""
    if not runs:
        raise ValueError("No runs to aggregate")
    groups = {}
    seen = set()
    for run in runs:
        key = (run["mode"], run["strategy"], run.get("algorithm_version", "unspecified"))
        identity = key + (run["seed"],)
        if identity in seen:
            raise ValueError("Duplicate seed for a strategy")
        seen.add(identity)
        groups.setdefault(key, []).append(run)
    output = []
    for (mode, strategy, algorithm_version), group in sorted(groups.items()):
        metrics = {}
        for name in METRIC_NAMES:
            values = [run["metrics"][name]["value"] for run in group
                      if run["metrics"][name]["status"] == "ok"]
            if any(not isinstance(value, (int, float)) or not math.isfinite(value) for value in values):
                raise ValueError("Non-finite metric")
            complete = len(values) == len(group)
            metrics[name] = {
                "mean": statistics.mean(values) if complete else None,
                "variance": statistics.pvariance(values) if complete else None,
                "stddev": statistics.pstdev(values) if complete else None,
                "available_runs": len(values), "total_runs": len(group),
                "status": "ok" if complete else "incomplete",
            }
        output.append({"mode": mode, "strategy": strategy,
                       "algorithm_version": algorithm_version,
                       "seeds": sorted(run["seed"] for run in group), "metrics": metrics})
    return output
