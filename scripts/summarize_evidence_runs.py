#!/usr/bin/env python3
"""Offline stdlib-only summarizer for EviBot TaskController report.json runs."""

from __future__ import annotations

import argparse
from collections import Counter
import glob
import json
import math
from pathlib import Path
import re
import sys
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple


LEVEL_L0 = "L0_掠过"
LEVEL_L1 = "L1_抵近"
LEVEL_L2 = "L2_交叉"
LEVEL_L3 = "L3_未确认"
CANONICAL_LEVELS = (LEVEL_L0, LEVEL_L1, LEVEL_L2, LEVEL_L3)
_SHORT_LEVEL_MAP = {
    "L0": LEVEL_L0,
    "L1": LEVEL_L1,
    "L2": LEVEL_L2,
    "L3": LEVEL_L3,
}


def _normalize_level(raw: Any) -> str:
    text = str(raw or "").strip()
    if text in CANONICAL_LEVELS:
        return text
    return _SHORT_LEVEL_MAP.get(text, text)


def _natural_item_key(item_id: str) -> Tuple[Any, ...]:
    parts = re.split(r"(\d+)", str(item_id))
    key: List[Any] = []
    for part in parts:
        if not part:
            continue
        if part.isdigit():
            key.append((0, int(part), ""))
        else:
            key.append((1, 0, part))
    return tuple(key)


def _is_finite_number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def _collect_from_directory(directory: Path) -> List[Path]:
    direct = directory / "report.json"
    if direct.is_file():
        return [direct]
    return sorted(p for p in directory.glob("*/report.json") if p.is_file())


def resolve_report_paths(inputs: Sequence[str]) -> List[Path]:
    """Resolve explicit files, directories containing report.json, and glob patterns."""
    resolved: List[Path] = []
    seen = set()

    def _add(candidate: Path) -> None:
        norm = candidate.resolve()
        if norm not in seen and candidate.is_file():
            seen.add(norm)
            resolved.append(candidate)

    for raw in inputs:
        if not raw or not str(raw).strip():
            continue
        text = str(raw).strip()
        path = Path(text)
        if path.is_file():
            _add(path)
            continue
        if path.is_dir():
            for found in _collect_from_directory(path):
                _add(found)
            continue

        matches = sorted(glob.glob(text, recursive=True))
        for match_str in matches:
            match_path = Path(match_str)
            if match_path.is_file():
                _add(match_path)
            elif match_path.is_dir():
                for found in _collect_from_directory(match_path):
                    _add(found)

    return resolved


def _is_record_iot_simulated(details: Dict[str, Any]) -> bool:
    if details.get("iot_simulated"):
        return True
    queries = details.get("iot_queries")
    if isinstance(queries, list):
        return any(isinstance(q, dict) and bool(q.get("simulated")) for q in queries)
    return False


def _empty_level_counts() -> Dict[str, int]:
    return {level: 0 for level in CANONICAL_LEVELS}


def _summarize_single_run(report_path: Path, data: Dict[str, Any]) -> Tuple[Dict[str, Any], List[Dict[str, Any]]]:
    run_id = str(data.get("run_id") or report_path.parent.name or report_path.stem)
    strategy = str(data.get("strategy") or "unknown")
    status = str(data.get("status") or "unknown")
    raw_duration = data.get("duration_s")
    duration_s = round(float(raw_duration), 3) if _is_finite_number(raw_duration) else None

    raw_records = data.get("records")
    records: List[Dict[str, Any]] = [r for r in raw_records if isinstance(r, dict)] if isinstance(raw_records, list) else []
    raw_summary = data.get("summary") if isinstance(data.get("summary"), dict) else {}

    levels = _empty_level_counts()
    other_levels: Counter[str] = Counter()
    reason_codes_counter: Counter[str] = Counter()
    abnormal_clues_counter: Counter[str] = Counter()
    abnormal_clues_record_count = 0
    iot_simulated_count = 0
    voice_inquiry_count = 0

    normalized_records: List[Dict[str, Any]] = []
    if records:
        for rec in records:
            item_id = str(rec.get("item_id") or "unknown")
            level = _normalize_level(rec.get("level"))
            if level in levels:
                levels[level] += 1
            elif level:
                other_levels[level] += 1

            details = rec.get("details") if isinstance(rec.get("details"), dict) else {}
            raw_reasons = details.get("reason_codes")
            reason_codes = [str(code) for code in raw_reasons if str(code).strip()] if isinstance(raw_reasons, list) else []
            for code in reason_codes:
                reason_codes_counter[code] += 1

            raw_clues = details.get("abnormal_clues")
            abnormal_clues = [str(clue) for clue in raw_clues if str(clue).strip()] if isinstance(raw_clues, list) else []
            if abnormal_clues:
                abnormal_clues_record_count += 1
                for clue in abnormal_clues:
                    abnormal_clues_counter[clue] += 1

            iot_sim = _is_record_iot_simulated(details)
            if iot_sim:
                iot_simulated_count += 1

            has_voice = bool(details.get("voice_inquiry"))
            if has_voice:
                voice_inquiry_count += 1

            conf_raw = rec.get("confidence")
            confidence = round(float(conf_raw), 4) if _is_finite_number(conf_raw) else None
            sources = [str(s) for s in (rec.get("sources") or []) if str(s).strip()] if isinstance(rec.get("sources"), list) else []

            normalized_records.append(
                {
                    "run_id": run_id,
                    "strategy": strategy,
                    "item_id": item_id,
                    "level": level,
                    "confidence": confidence,
                    "sources": sources,
                    "reason_codes": reason_codes,
                    "abnormal_clues": abnormal_clues,
                    "iot_simulated": iot_sim,
                    "voice_inquiry": has_voice,
                    "min_level": details.get("min_level"),
                }
            )
        total_items = len(records)
    else:
        summary_levels = raw_summary.get("levels") if isinstance(raw_summary.get("levels"), dict) else {}
        for lvl in CANONICAL_LEVELS:
            val = summary_levels.get(lvl)
            if isinstance(val, int):
                levels[lvl] = val
        if levels[LEVEL_L0] == 0 and isinstance(raw_summary.get("l0_count"), int):
            levels[LEVEL_L0] = raw_summary["l0_count"]
        if levels[LEVEL_L1] == 0 and isinstance(raw_summary.get("l1_count"), int):
            levels[LEVEL_L1] = raw_summary["l1_count"]
        if levels[LEVEL_L2] == 0 and isinstance(raw_summary.get("l2_count"), int):
            levels[LEVEL_L2] = raw_summary["l2_count"]
        if levels[LEVEL_L3] == 0 and isinstance(raw_summary.get("l3_count"), int):
            levels[LEVEL_L3] = raw_summary["l3_count"]
        total_items = int(raw_summary.get("total_items") or sum(levels.values()))
        iot_simulated_count = int(raw_summary.get("iot_simulated_count") or 0)
        voice_inquiry_count = int(raw_summary.get("voice_inquiry_count") or 0)

    run_summary: Dict[str, Any] = {
        "run_id": run_id,
        "path": str(report_path).replace("\\", "/"),
        "strategy": strategy,
        "status": status,
        "duration_s": duration_s,
        "total_items": total_items,
        "levels": levels,
        "l0_count": levels[LEVEL_L0],
        "l1_count": levels[LEVEL_L1],
        "l2_count": levels[LEVEL_L2],
        "l3_count": levels[LEVEL_L3],
        "abnormal_clues_record_count": abnormal_clues_record_count,
        "abnormal_clues_total": sum(abnormal_clues_counter.values()),
        "abnormal_clues_by_code": dict(sorted(abnormal_clues_counter.items())),
        "reason_codes_by_code": dict(sorted(reason_codes_counter.items())),
        "iot_simulated_count": iot_simulated_count,
        "voice_inquiry_count": voice_inquiry_count,
        "stop_requested": bool(data.get("stop_requested", False)),
        "stop_reason": data.get("stop_reason"),
        "error": data.get("error"),
    }
    if other_levels:
        run_summary["other_levels"] = dict(sorted(other_levels.items()))
    return run_summary, normalized_records


def _aggregate_group(runs: Iterable[Dict[str, Any]]) -> Dict[str, Any]:
    run_list = list(runs)
    levels = _empty_level_counts()
    abnormal_clues_counter: Counter[str] = Counter()
    reason_codes_counter: Counter[str] = Counter()
    durations: List[float] = []
    total_items = 0
    abnormal_clues_record_count = 0
    iot_simulated_count = 0
    voice_inquiry_count = 0

    for run in run_list:
        total_items += run["total_items"]
        for lvl in CANONICAL_LEVELS:
            levels[lvl] += run["levels"][lvl]
        abnormal_clues_record_count += run["abnormal_clues_record_count"]
        abnormal_clues_counter.update(run["abnormal_clues_by_code"])
        reason_codes_counter.update(run["reason_codes_by_code"])
        iot_simulated_count += run["iot_simulated_count"]
        voice_inquiry_count += run["voice_inquiry_count"]
        if run["duration_s"] is not None:
            durations.append(float(run["duration_s"]))

    return {
        "run_count": len(run_list),
        "total_items": total_items,
        "levels": levels,
        "l0_count": levels[LEVEL_L0],
        "l1_count": levels[LEVEL_L1],
        "l2_count": levels[LEVEL_L2],
        "l3_count": levels[LEVEL_L3],
        "abnormal_clues_record_count": abnormal_clues_record_count,
        "abnormal_clues_total": sum(abnormal_clues_counter.values()),
        "abnormal_clues_by_code": dict(sorted(abnormal_clues_counter.items())),
        "reason_codes_by_code": dict(sorted(reason_codes_counter.items())),
        "iot_simulated_count": iot_simulated_count,
        "voice_inquiry_count": voice_inquiry_count,
        "total_duration_s": round(sum(durations), 3) if durations else None,
        "mean_duration_s": round(sum(durations) / len(durations), 3) if durations else None,
        "min_duration_s": round(min(durations), 3) if durations else None,
        "max_duration_s": round(max(durations), 3) if durations else None,
    }


def _aggregate_per_item(all_records: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    by_item: Dict[str, List[Dict[str, Any]]] = {}
    for rec in all_records:
        by_item.setdefault(rec["item_id"], []).append(rec)

    result: Dict[str, Any] = {}
    for item_id in sorted(by_item.keys(), key=_natural_item_key):
        recs = by_item[item_id]
        levels = _empty_level_counts()
        clues_counter: Counter[str] = Counter()
        reasons_counter: Counter[str] = Counter()
        clues_rec_count = 0
        iot_sim_count = 0

        by_strategy_raw: Dict[str, List[Dict[str, Any]]] = {}
        for rec in recs:
            lvl = rec["level"]
            if lvl in levels:
                levels[lvl] += 1
            if rec["abnormal_clues"]:
                clues_rec_count += 1
                clues_counter.update(rec["abnormal_clues"])
            reasons_counter.update(rec["reason_codes"])
            if rec["iot_simulated"]:
                iot_sim_count += 1
            by_strategy_raw.setdefault(rec["strategy"], []).append(rec)

        by_strategy: Dict[str, Any] = {}
        for strategy in sorted(by_strategy_raw.keys()):
            s_recs = by_strategy_raw[strategy]
            s_levels = _empty_level_counts()
            s_clues: Counter[str] = Counter()
            s_reasons: Counter[str] = Counter()
            s_clues_recs = 0
            s_iot_sim = 0
            for rec in s_recs:
                if rec["level"] in s_levels:
                    s_levels[rec["level"]] += 1
                if rec["abnormal_clues"]:
                    s_clues_recs += 1
                    s_clues.update(rec["abnormal_clues"])
                s_reasons.update(rec["reason_codes"])
                if rec["iot_simulated"]:
                    s_iot_sim += 1
            by_strategy[strategy] = {
                "observations": len(s_recs),
                "levels": s_levels,
                "l0_count": s_levels[LEVEL_L0],
                "l1_count": s_levels[LEVEL_L1],
                "l2_count": s_levels[LEVEL_L2],
                "l3_count": s_levels[LEVEL_L3],
                "abnormal_clues_record_count": s_clues_recs,
                "abnormal_clues_by_code": dict(sorted(s_clues.items())),
                "reason_codes_by_code": dict(sorted(s_reasons.items())),
                "iot_simulated_count": s_iot_sim,
                "entries": [
                    {
                        "run_id": r["run_id"],
                        "level": r["level"],
                        "confidence": r["confidence"],
                        "abnormal_clues": r["abnormal_clues"],
                        "reason_codes": r["reason_codes"],
                        "iot_simulated": r["iot_simulated"],
                    }
                    for r in s_recs
                ],
            }

        result[item_id] = {
            "total_observations": len(recs),
            "levels": levels,
            "l0_count": levels[LEVEL_L0],
            "l1_count": levels[LEVEL_L1],
            "l2_count": levels[LEVEL_L2],
            "l3_count": levels[LEVEL_L3],
            "abnormal_clues_record_count": clues_rec_count,
            "abnormal_clues_by_code": dict(sorted(clues_counter.items())),
            "reason_codes_by_code": dict(sorted(reasons_counter.items())),
            "iot_simulated_count": iot_sim_count,
            "by_strategy": by_strategy,
        }
    return result


def summarize_reports(report_paths: Sequence[Path]) -> Dict[str, Any]:
    """Load and aggregate multiple report.json files."""
    if not report_paths:
        raise ValueError("No report.json files found to summarize")

    run_summaries: List[Dict[str, Any]] = []
    all_records: List[Dict[str, Any]] = []

    for path in report_paths:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError(f"Expected JSON object in {path}")
        run_summary, records = _summarize_single_run(path, raw)
        run_summaries.append(run_summary)
        all_records.extend(records)

    by_strategy_runs: Dict[str, List[Dict[str, Any]]] = {}
    for run in run_summaries:
        by_strategy_runs.setdefault(run["strategy"], []).append(run)

    by_strategy = {
        strategy: _aggregate_group(by_strategy_runs[strategy])
        for strategy in sorted(by_strategy_runs.keys())
    }

    return {
        "schema_version": "evibot_run_summary_v1",
        "totals": _aggregate_group(run_summaries),
        "by_strategy": by_strategy,
        "per_item": _aggregate_per_item(all_records),
        "runs": run_summaries,
    }


def _fmt_counter(counts: Dict[str, int]) -> str:
    if not counts:
        return "—"
    return ", ".join(f"`{k}`×{v}" for k, v in counts.items())


def _fmt_duration(val: Optional[float]) -> str:
    return f"{val:.3f} s" if val is not None else "—"


def render_markdown(summary: Dict[str, Any]) -> str:
    """Render a human-readable Markdown report from summarize_reports() output."""
    totals = summary["totals"]
    lines: List[str] = [
        "# EviBot 巡检实验离线汇总报告",
        "",
        f"- 汇总运行数：**{totals['run_count']}**，累计检查项：**{totals['total_items']}**",
        f"- 证据等级分布：`L0={totals['l0_count']}` / `L1={totals['l1_count']}` / `L2={totals['l2_count']}` / `L3={totals['l3_count']}`",
        f"- 异常线索（`abnormal_clues`）：**{totals['abnormal_clues_record_count']}** 条记录（共 {totals['abnormal_clues_total']} 次线索）：{_fmt_counter(totals['abnormal_clues_by_code'])}",
        f"- 模拟 IoT 标记（`iot_simulated_count`）：**{totals['iot_simulated_count']}**；语音问询（`voice_inquiry_count`）：**{totals['voice_inquiry_count']}**",
        f"- 总耗时 / 单轮均值：{_fmt_duration(totals['total_duration_s'])} / {_fmt_duration(totals['mean_duration_s'])}",
        "",
        "## 一、按策略对比（Strategy Summary）",
        "",
        "| 策略 | 运行数 | 总项数 | L0 | L1 | L2 | L3 | `abnormal_clues` 项数 | `iot_simulated_count` | 总耗时 | 均值耗时 |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for strategy, sdata in summary["by_strategy"].items():
        lines.append(
            f"| `{strategy}` | {sdata['run_count']} | {sdata['total_items']} | "
            f"{sdata['l0_count']} | {sdata['l1_count']} | {sdata['l2_count']} | {sdata['l3_count']} | "
            f"{sdata['abnormal_clues_record_count']} | {sdata['iot_simulated_count']} | "
            f"{_fmt_duration(sdata['total_duration_s'])} | {_fmt_duration(sdata['mean_duration_s'])} |"
        )

    lines.extend([
        "",
        "## 二、逐次运行明细（Runs）",
        "",
        "| `run_id` | 策略 | 状态 | 耗时 `duration_s` | L0 | L1 | L2 | L3 | `abnormal_clues` | `iot_simulated_count` | `reason_codes` |",
        "| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |",
    ])
    for run in summary["runs"]:
        lines.append(
            f"| `{run['run_id']}` | `{run['strategy']}` | `{run['status']}` | "
            f"{_fmt_duration(run['duration_s'])} | {run['l0_count']} | {run['l1_count']} | "
            f"{run['l2_count']} | {run['l3_count']} | "
            f"{run['abnormal_clues_record_count']} ({_fmt_counter(run['abnormal_clues_by_code'])}) | "
            f"{run['iot_simulated_count']} | {_fmt_counter(run['reason_codes_by_code'])} |"
        )

    lines.extend([
        "",
        "## 三、逐项策略对比（Per-Item Comparison）",
        "",
        "| `item_id` | 策略 | 次数 | L0 | L1 | L2 | L3 | `abnormal_clues` | `iot_simulated` | `reason_codes` |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |",
    ])
    for item_id, idata in summary["per_item"].items():
        for strategy, sdata in idata["by_strategy"].items():
            lines.append(
                f"| `{item_id}` | `{strategy}` | {sdata['observations']} | "
                f"{sdata['l0_count']} | {sdata['l1_count']} | {sdata['l2_count']} | {sdata['l3_count']} | "
                f"{sdata['abnormal_clues_record_count']} ({_fmt_counter(sdata['abnormal_clues_by_code'])}) | "
                f"{sdata['iot_simulated_count']} | {_fmt_counter(sdata['reason_codes_by_code'])} |"
            )

    lines.extend([
        "",
        "## 四、`reason_codes` 全局频次",
        "",
        _fmt_counter(totals["reason_codes_by_code"]),
    ])
    return "\n".join(lines) + "\n"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Summarize EviBot report.json runs into JSON and Markdown (stdlib-only)."
    )
    parser.add_argument(
        "--inputs",
        nargs="+",
        required=True,
        help="Report JSON files, glob patterns, or directories containing report.json",
    )
    parser.add_argument(
        "--format",
        choices=("both", "json", "markdown"),
        default="both",
        help="Stdout output format (default: both)",
    )
    parser.add_argument("--json-out", type=Path, default=None, help="Optional path to write JSON summary")
    parser.add_argument("--md-out", type=Path, default=None, help="Optional path to write Markdown summary")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    paths = resolve_report_paths(args.inputs)
    if not paths:
        print("Error: no report.json files matched --inputs", file=sys.stderr)
        return 2

    try:
        summary = summarize_reports(paths)
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        print(f"Error summarizing reports: {exc}", file=sys.stderr)
        return 1

    json_text = json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    md_text = render_markdown(summary)

    if args.json_out is not None:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        with args.json_out.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(json_text)
    if args.md_out is not None:
        args.md_out.parent.mkdir(parents=True, exist_ok=True)
        with args.md_out.open("w", encoding="utf-8", newline="\n") as fh:
            fh.write(md_text)

    if args.format == "json":
        sys.stdout.write(json_text)
    elif args.format == "markdown":
        sys.stdout.write(md_text)
    else:
        sys.stdout.write(md_text)
        sys.stdout.write("\n## JSON Summary\n\n```json\n")
        sys.stdout.write(json_text)
        sys.stdout.write("```\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
