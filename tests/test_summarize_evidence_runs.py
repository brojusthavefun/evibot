"""Unit tests for scripts/summarize_evidence_runs.py."""

from __future__ import annotations

import json
from pathlib import Path
import sys

import pytest

from scripts import summarize_evidence_runs as ser


def _make_report(
    run_id: str,
    strategy: str,
    duration_s: float,
    records: list[dict],
    *,
    status: str = "completed",
) -> dict:
    levels = {
        "L0_掠过": sum(1 for r in records if r["level"] == "L0_掠过"),
        "L1_抵近": sum(1 for r in records if r["level"] == "L1_抵近"),
        "L2_交叉": sum(1 for r in records if r["level"] == "L2_交叉"),
        "L3_未确认": sum(1 for r in records if r["level"] == "L3_未确认"),
    }
    return {
        "run_id": run_id,
        "status": status,
        "started_at": 1000.0,
        "finished_at": 1000.0 + duration_s,
        "duration_s": duration_s,
        "strategy": strategy,
        "checklist_path": "data/checklist_dorm.yaml",
        "map_path": "maps/dorm_map.yaml",
        "item_ids": [r["item_id"] for r in records],
        "stop_requested": False,
        "stop_reason": None,
        "error": None,
        "provenance": {"run_id": run_id, "strategy": strategy},
        "summary": {
            "total_items": len(records),
            "levels": levels,
            "l0_count": levels["L0_掠过"],
            "l1_count": levels["L1_抵近"],
            "l2_count": levels["L2_交叉"],
            "l3_count": levels["L3_未确认"],
            "iot_simulated_count": sum(1 for r in records if r.get("details", {}).get("iot_simulated")),
            "voice_inquiry_count": sum(1 for r in records if r.get("details", {}).get("voice_inquiry")),
        },
        "records": records,
    }


def _sample_runs(tmp_path: Path) -> tuple[Path, Path]:
    run1_dir = tmp_path / "runs" / "run_fg_1"
    run2_dir = tmp_path / "runs" / "run_pomdp_1"
    run1_dir.mkdir(parents=True)
    run2_dir.mkdir(parents=True)

    fg_report = _make_report(
        "run_fg_1",
        "fixed_glance",
        18.25,
        [
            {
                "item_id": "T1",
                "level": "L0_掠过",
                "sources": ["observe"],
                "confidence": 0.91,
                "timestamp": 1005.0,
                "reason": "视野清晰且状态正常，L0 结案",
                "details": {"reason_codes": [], "abnormal_clues": []},
            },
            {
                "item_id": "T2",
                "level": "L3_未确认",
                "sources": ["observe"],
                "confidence": 0.0,
                "timestamp": 1010.0,
                "reason": "策略禁用验证",
                "details": {
                    "reason_codes": ["visual_insufficient", "verification_disabled_by_strategy"],
                    "abnormal_clues": ["visual_abnormal_detected"],
                },
            },
            {
                "item_id": "T4",
                "level": "L3_未确认",
                "sources": ["observe"],
                "confidence": 0.0,
                "timestamp": 1018.0,
                "reason": "策略禁用验证",
                "details": {
                    "reason_codes": ["verification_disabled_by_strategy"],
                    "abnormal_clues": [],
                },
            },
        ],
    )
    pomdp_report = _make_report(
        "run_pomdp_1",
        "belief_pomdp",
        42.75,
        [
            {
                "item_id": "T1",
                "level": "L0_掠过",
                "sources": ["observe"],
                "confidence": 0.93,
                "timestamp": 1025.0,
                "reason": "POMDP 在线信念直接越过 L0 门槛",
                "details": {"reason_codes": [], "abnormal_clues": []},
            },
            {
                "item_id": "T2",
                "level": "L1_抵近",
                "sources": ["observe"],
                "confidence": 0.92,
                "timestamp": 1035.0,
                "reason": "POMDP 在线信念更新越过 L1 门槛",
                "details": {"reason_codes": ["visual_insufficient"], "abnormal_clues": []},
            },
            {
                "item_id": "T3",
                "level": "L3_未确认",
                "sources": ["observe", "query_iot"],
                "confidence": 0.0,
                "timestamp": 1045.0,
                "reason": "发现异常线索（visual_conflict），升级人工处置",
                "details": {
                    "reason_codes": ["visual_conflict"],
                    "abnormal_clues": ["visual_conflict"],
                    "iot_queries": [{"device_id": "iot_smart_plug_power", "metric": "watt", "value": 5.0, "simulated": True}],
                },
            },
            {
                "item_id": "T4",
                "level": "L2_交叉",
                "sources": ["observe", "ask_human"],
                "confidence": 0.927,
                "timestamp": 1060.0,
                "reason": "POMDP 多模态在线信念更新越过 L2 门槛，人员应答「不需要帮助。」",
                "details": {
                    "reason_codes": [],
                    "abnormal_clues": [],
                    "voice_inquiry": {"status": "answered", "transcript": "不需要帮助。"},
                },
            },
        ],
    )

    p1 = run1_dir / "report.json"
    p2 = run2_dir / "report.json"
    p1.write_text(json.dumps(fg_report, ensure_ascii=False), encoding="utf-8")
    p2.write_text(json.dumps(pomdp_report, ensure_ascii=False), encoding="utf-8")
    return p1, p2


def test_resolve_report_paths_files_dirs_and_globs(tmp_path):
    p1, p2 = _sample_runs(tmp_path)

    by_files = ser.resolve_report_paths([str(p1), str(p2), str(p1)])
    assert by_files == [p1, p2]

    by_dirs = ser.resolve_report_paths([str(p1.parent), str(p2.parent)])
    assert by_dirs == [p1, p2]

    by_parent = ser.resolve_report_paths([str(tmp_path / "runs")])
    assert by_parent == [p1, p2]

    by_glob = ser.resolve_report_paths([str(tmp_path / "runs" / "*" / "report.json")])
    assert by_glob == [p1, p2]


def test_summarize_reports_counts_and_per_item(tmp_path):
    p1, p2 = _sample_runs(tmp_path)
    summary = ser.summarize_reports([p1, p2])

    totals = summary["totals"]
    assert totals["run_count"] == 2
    assert totals["total_items"] == 7
    assert totals["l0_count"] == 2
    assert totals["l1_count"] == 1
    assert totals["l2_count"] == 1
    assert totals["l3_count"] == 3
    assert totals["abnormal_clues_record_count"] == 2
    assert totals["abnormal_clues_total"] == 2
    assert totals["abnormal_clues_by_code"] == {
        "visual_abnormal_detected": 1,
        "visual_conflict": 1,
    }
    assert totals["reason_codes_by_code"] == {
        "verification_disabled_by_strategy": 2,
        "visual_conflict": 1,
        "visual_insufficient": 2,
    }
    # T3 uses details.iot_queries[*].simulated without explicit details.iot_simulated
    assert totals["iot_simulated_count"] == 1
    assert totals["voice_inquiry_count"] == 1
    assert totals["total_duration_s"] == 61.0
    assert totals["mean_duration_s"] == 30.5

    fg = summary["by_strategy"]["fixed_glance"]
    assert fg["l0_count"] == 1
    assert fg["l3_count"] == 2
    assert fg["duration_s" if "duration_s" in fg else "mean_duration_s"] == 18.25

    pomdp = summary["by_strategy"]["belief_pomdp"]
    assert pomdp["l0_count"] == 1
    assert pomdp["l1_count"] == 1
    assert pomdp["l2_count"] == 1
    assert pomdp["l3_count"] == 1
    assert pomdp["iot_simulated_count"] == 1

    per_item = summary["per_item"]
    assert list(per_item.keys()) == ["T1", "T2", "T3", "T4"]
    assert per_item["T4"]["by_strategy"]["fixed_glance"]["l3_count"] == 1
    assert per_item["T4"]["by_strategy"]["belief_pomdp"]["l2_count"] == 1


def test_cli_outputs_both_and_writes_lf_files(tmp_path, capsys):
    p1, p2 = _sample_runs(tmp_path)
    json_out = tmp_path / "out" / "summary.json"
    md_out = tmp_path / "out" / "summary.md"

    rc = ser.main([
        "--inputs", str(p1.parent), str(p2),
        "--json-out", str(json_out),
        "--md-out", str(md_out),
    ])
    assert rc == 0

    captured = capsys.readouterr()
    assert "# EviBot 巡检实验离线汇总报告" in captured.out
    assert "## JSON Summary" in captured.out
    assert '"belief_pomdp"' in captured.out
    assert "T4" in captured.out

    assert b"\r\n" not in json_out.read_bytes()
    assert b"\r\n" not in md_out.read_bytes()

    parsed = json.loads(json_out.read_text(encoding="utf-8"))
    assert parsed["totals"]["run_count"] == 2

    rc_json = ser.main(["--inputs", str(p1), "--format", "json"])
    assert rc_json == 0
    out_json = capsys.readouterr().out
    assert json.loads(out_json)["totals"]["run_count"] == 1

    rc_missing = ser.main(["--inputs", str(tmp_path / "does_not_exist" / "*.json")])
    assert rc_missing == 2


def test_script_uses_stdlib_only():
    src = (Path(__file__).resolve().parents[1] / "scripts" / "summarize_evidence_runs.py").read_text(encoding="utf-8")
    for forbidden in ("import yaml", "import numpy", "import cv2", "import torch", "import rclpy", "import rospy"):
        assert forbidden not in src
    assert set(ser.__name__.split("."))  # module imported cleanly
    assert "argparse" in sys.modules
