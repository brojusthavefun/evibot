"""Offline unit and HTTP integration tests for unified task control, preflight, and stop/reset arbitration."""

from argparse import Namespace
import io
import json
from pathlib import Path
import threading
import time
from typing import Any, Dict, Optional, Tuple

import pytest

from scripts.verify_ros2_nav2 import filter_checklist_items, parse_item_ids, run_agent
from src.agent.agent import EvidenceAgent
from src.control import TaskConfig, TaskController, TaskState, build_control_handler, render_report_html
from src.robotclaw.backends import RgbdFrame, VisionOutput
from src.robotclaw.interface import DetectionItem, EvidenceLevel, Pose2D
from src.robotclaw.rknn_vision import RknnVisionBackend
from src.robotclaw.ros2_claw import Ros2RobotClaw
from src.robotclaw.ros2_transport import FakeRos2Transport


REPO_ROOT = Path(__file__).resolve().parents[1]
DORM_CLASSES = [
    "floor_obstacles_clear",
    "floor_obstacle",
    "cup_dry",
    "fallen_cup",
    "water_spill",
    "power_on",
    "power_off",
    "person_lying",
    "corridor_passage_clear",
]


def _make_ready_claw(tmp_path: Path, *, nav_handler=None, detections_fn=None) -> tuple[Ros2RobotClaw, FakeRos2Transport]:
    clock = {"t": 1000.0}
    frame = RgbdFrame(
        rgb=[[[120, 120, 120] for _ in range(8)] for _ in range(8)],
        depth=[[1.2 for _ in range(8)] for _ in range(8)],
        width=8,
        height=8,
        timestamp_s=clock["t"],
        frame_id="camera_color_optical_frame",
        depth_timestamp_s=clock["t"],
        depth_frame_id="camera_color_optical_frame",
    )

    def _sleep(dt: float) -> None:
        clock["t"] += max(0.0, float(dt))
        frame.timestamp_s = clock["t"]
        frame.depth_timestamp_s = clock["t"]
        transport.scan_timestamp_s = clock["t"]

    def _default_nav(target_pose, _timeout_s):
        clock["t"] += 0.2
        frame.timestamp_s = clock["t"]
        frame.depth_timestamp_s = clock["t"]
        transport.scan_timestamp_s = clock["t"]
        return True, None

    transport = FakeRos2Transport(
        ready=True,
        initial_pose=Pose2D(0.0, 0.0, 0.0),
        scan_sectors={"front_min_m": 2.0, "left_min_m": 1.5, "right_min_m": 1.5},
        scan_timestamp_s=clock["t"],
        rgbd_frame=frame,
        battery_voltage=23.4,
        nav_handler=nav_handler or _default_nav,
    )
    dummy_model = tmp_path / "dummy_stage2.rknn"
    dummy_model.write_bytes(b"rknn-dummy")

    def _infer(rgb, depth, target):
        if detections_fn is not None:
            return detections_fn(target)
        label = {
            "floor_obstacles_clear": "floor_obstacles_clear",
            "cup_dry_or_spill": "cup_dry",
            "power_strip_or_kettle": "power_off",
            "corridor_passage_clear": "corridor_passage_clear",
        }.get(target, "floor_obstacles_clear")
        return VisionOutput(
            detections=[DetectionItem(label, 0.92, [0.2, 0.2, 0.8, 0.8], depth=1.2)],
            scene_graph={"target": target, "status": "clear"},
            occlusion=0.04,
            is_valid=True,
        )

    vision = RknnVisionBackend(model_path=dummy_model, class_names=DORM_CLASSES, inference_fn=_infer)
    claw = Ros2RobotClaw(
        profile=REPO_ROOT / "profiles/wheeltec_s100_plus.yaml",
        transport=transport,
        vision_backend=vision,
        clock_fn=lambda: clock["t"],
        sleep_fn=_sleep,
    )
    return claw, transport


class _InMemorySocket:
    """In-memory socket shim for exercising BaseHTTPRequestHandler without OS ports."""

    def __init__(self, raw_request: bytes):
        self._rfile = io.BytesIO(raw_request)
        self.wfile = io.BytesIO()

    def makefile(self, mode: str, *args, **kwargs):
        if "r" in mode:
            return self._rfile
        return self.wfile

    def sendall(self, data: bytes) -> None:
        self.wfile.write(data)

    def close(self) -> None:
        pass


def _dispatch_http(
    handler_cls,
    method: str,
    target: str,
    payload: Optional[Dict[str, Any]] = None,
    *,
    client_ip: str = "127.0.0.1",
    extra_headers: Optional[Dict[str, str]] = None,
) -> Tuple[int, bytes]:
    body = b"" if payload is None else json.dumps(payload).encode("utf-8")
    header_lines = [
        f"{method} {target} HTTP/1.1",
        "Host: 127.0.0.1",
        "Content-Type: application/json",
        f"Content-Length: {len(body)}",
    ]
    for key, val in (extra_headers or {}).items():
        header_lines.append(f"{key}: {val}")
    raw_req = ("\r\n".join(header_lines) + "\r\n\r\n").encode("utf-8") + body
    sock = _InMemorySocket(raw_req)
    handler_cls(sock, (client_ip, 0), None)
    raw_resp = sock.wfile.getvalue()
    head, _, resp_body = raw_resp.partition(b"\r\n\r\n")
    status_line = head.split(b"\r\n", 1)[0].decode("ascii")
    status_code = int(status_line.split(" ", 2)[1])
    return status_code, resp_body


def _http_json(handler_cls, method: str, target: str, payload: Optional[Dict[str, Any]] = None) -> Tuple[int, Dict[str, Any]]:
    status_code, resp_body = _dispatch_http(handler_cls, method, target, payload=payload)
    return status_code, json.loads(resp_body.decode("utf-8"))


def test_parse_and_filter_multi_item_ids(tmp_path):
    assert parse_item_ids(None) == []
    assert parse_item_ids("T1, T3, T1, T5") == ["T1", "T3", "T5"]

    items = [{"id": "T1"}, {"id": "T2"}, {"id": "T3"}]
    selected, missing = filter_checklist_items(items, "T3,T1,T99")
    assert [it["id"] for it in selected] == ["T3", "T1"]
    assert missing == ["T99"]

    claw, transport = _make_ready_claw(tmp_path)
    args = Namespace(
        wait_s=0.0,
        checklist=REPO_ROOT / "data/checklist_dorm.yaml",
        item_id="T1,T99",
        map_path=REPO_ROOT / "maps/dorm_map.yaml",
        model_path=claw.vision_backend.model_path,
        class_names=",".join(DORM_CLASSES),
        algorithm_config=REPO_ROOT / "config/s100_plus_algorithm.yaml",
        strategy="evidence",
    )
    rc = run_agent(claw, args)
    assert rc == 2
    assert transport.nav_goals == []


def test_preflight_blocks_start_on_uncalibrated_or_missing_assets(tmp_path):
    claw, transport = _make_ready_claw(tmp_path)
    cfg = TaskConfig(
        workspace_root=REPO_ROOT,
        profile_path=REPO_ROOT / "profiles/wheeltec_s100_plus.yaml",
        map_path=REPO_ROOT / "maps/dorm_map.yaml",
        checklist_path=REPO_ROOT / "data/checklist_venue.yaml",  # placeholder poses!
        algorithm_config_path=REPO_ROOT / "config/s100_plus_algorithm.yaml",
        model_path=claw.vision_backend.model_path,
        class_names=DORM_CLASSES,
        output_dir=tmp_path / "runs",
        wait_s=0.0,
    )
    ctrl = TaskController(claw, cfg)

    res = ctrl.start()
    assert not res.ok
    assert res.http_status == 400
    assert any(err.startswith("uncalibrated_item_pose:") for err in res.payload["preflight_errors"])
    assert transport.nav_goals == []
    assert ctrl.get_status()["state"] == TaskState.FAILED.value

    # Missing model / gazebo checklist must also block
    res2 = ctrl.start({"checklist_path": "data/checklist_12.yaml", "item_ids": ["T1"]})
    assert not res2.ok
    assert "gazebo_default_checklist_forbidden" in res2.payload["preflight_errors"]
    assert transport.nav_goals == []


def test_nonblocking_stop_cancels_nav_latches_stopped_and_reset_never_autoresumes(tmp_path):
    nav_entered = threading.Event()
    nav_released = threading.Event()
    claw_holder = {}

    def blocking_nav(_pose, _timeout):
        nav_entered.set()
        # Wait until operator stop releases us (simulates Nav2 cancellation)
        nav_released.wait(timeout=3.0)
        return False, "operator_stop_requested"

    claw, transport = _make_ready_claw(tmp_path, nav_handler=blocking_nav)
    original_cancel = transport.cancel_navigation

    def tracking_cancel():
        ok = original_cancel()
        nav_released.set()
        return ok

    transport.cancel_navigation = tracking_cancel
    claw_holder["claw"] = claw

    cfg = TaskConfig(
        workspace_root=REPO_ROOT,
        profile_path=REPO_ROOT / "profiles/wheeltec_s100_plus.yaml",
        map_path=REPO_ROOT / "maps/dorm_map.yaml",
        checklist_path=REPO_ROOT / "data/checklist_dorm.yaml",
        algorithm_config_path=REPO_ROOT / "config/s100_plus_algorithm.yaml",
        model_path=claw.vision_backend.model_path,
        class_names=DORM_CLASSES,
        item_ids=["T1", "T2"],
        output_dir=tmp_path / "runs",
        wait_s=0.0,
    )
    ctrl = TaskController(claw, cfg)
    handler_cls = build_control_handler(ctrl, quiet=True)

    code, start_body = _http_json(handler_cls, "POST", "/api/start", payload={})
    assert code == 202
    assert start_body["ok"] is True
    assert nav_entered.wait(timeout=2.0)

    # Emergency stop must return promptly without blocking and cancel navigation + publish zero vel
    t0 = time.monotonic()
    code, stop_body = _http_json(handler_cls, "POST", "/api/stop", payload={"reason": "manual_estop"})
    elapsed = time.monotonic() - t0
    assert code == 200
    assert elapsed < 1.0
    assert transport.cancel_calls >= 1
    assert (0.0, 0.0) in transport.cmd_vel_history

    # Wait briefly for worker exit -> must settle in STOPPED (never COMPLETED)
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        _, st = _http_json(handler_cls, "GET", "/api/status")
        if st["state"] == TaskState.STOPPED.value:
            break
        time.sleep(0.02)
    assert st["state"] == TaskState.STOPPED.value
    assert st["stop_latched"] is True

    # Only T1 was entered; T2 must never be navigated after stop!
    assert len(transport.nav_goals) == 1

    # Start while STOPPED must be rejected (stop remains latched)
    code, blocked_start = _http_json(handler_cls, "POST", "/api/start", payload={})
    assert code == 409
    assert blocked_start["error"] == "stop_latched_reset_required"
    assert len(transport.nav_goals) == 1

    # Reset clears latch and goes to IDLE, NEVER auto-resumes
    code, reset_body = _http_json(handler_cls, "POST", "/api/reset", payload={})
    assert code == 200
    assert reset_body["status"]["state"] == TaskState.IDLE.value
    assert reset_body["status"]["stop_latched"] is False
    time.sleep(0.05)
    assert len(transport.nav_goals) == 1  # No auto-resume!
    assert ctrl.get_status()["state"] == TaskState.IDLE.value


def test_http_multi_id_run_persists_report_and_serves_captures(tmp_path):
    claw, transport = _make_ready_claw(tmp_path)
    cfg = TaskConfig(
        workspace_root=REPO_ROOT,
        profile_path=REPO_ROOT / "profiles/wheeltec_s100_plus.yaml",
        map_path=REPO_ROOT / "maps/dorm_map.yaml",
        checklist_path=REPO_ROOT / "data/checklist_dorm.yaml",
        algorithm_config_path=REPO_ROOT / "config/s100_plus_algorithm.yaml",
        model_path=claw.vision_backend.model_path,
        class_names=DORM_CLASSES,
        output_dir=tmp_path / "runs",
        wait_s=0.0,
    )
    ctrl = TaskController(claw, cfg)
    handler_cls = build_control_handler(ctrl, quiet=True)

    code, health = _http_json(handler_cls, "GET", "/api/health")
    assert code == 200
    assert health["ok"] is True

    code, start_body = _http_json(
        handler_cls,
        "POST",
        "/api/start",
        payload={"item_ids": "T1,T5", "iot_scenario": "normal"},
    )
    assert code == 202
    run_id = start_body["run_id"]

    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        _, st = _http_json(handler_cls, "GET", "/api/status")
        if st["state"] == TaskState.COMPLETED.value:
            break
        time.sleep(0.02)
    assert st["state"] == TaskState.COMPLETED.value

    code, rep_resp = _http_json(handler_cls, "GET", f"/api/reports/{run_id}")
    assert code == 200
    report = rep_resp["report"]
    assert report["run_id"] == run_id
    assert [r["item_id"] for r in report["records"]] == ["T1", "T5"]
    assert report["summary"]["total_items"] == 2
    assert report["records"][0]["details"]["captures"]

    # Capture file served safely over HTTP; path traversal blocked
    cap_path = report["records"][0]["details"]["capture"]["rgb_path"]
    cap_code, cap_bytes = _dispatch_http(handler_cls, "GET", f"/api/capture?path={cap_path}")
    assert cap_code == 200
    assert cap_bytes[:8] == b"\x89PNG\r\n\x1a\n"

    bad_code, _ = _dispatch_http(handler_cls, "GET", f"/api/capture?path={REPO_ROOT / 'AGENTS.md'}")
    assert bad_code == 404


def test_evidence_agent_should_stop_aborts_remaining_items(tmp_path):
    claw, transport = _make_ready_claw(tmp_path)
    stop_flag = {"stopped": False}

    def stop_after_first(target_pose, timeout_s):
        stop_flag["stopped"] = True
        return True, None

    transport.nav_handler = stop_after_first
    items = [
        {"id": "T1", "target": "floor_obstacles_clear", "min_level": "L0", "pose": {"x": 0.1, "y": 0.0, "theta": 0.0}},
        {"id": "T2", "target": "cup_dry_or_spill", "min_level": "L1", "pose": {"x": 0.8, "y": 0.0, "theta": 0.0}},
    ]
    agent = EvidenceAgent(
        claw,
        {**claw.profile, "inspection_strategy": "evidence", "algorithm": {}},
        items,
        should_stop=lambda: stop_flag["stopped"],
    )
    records = agent.run()
    assert len(records) == 1
    assert records[0].item_id == "T1"
    assert records[0].level == EvidenceLevel.L3_UNCONFIRMED
    assert "operator_stop_requested" in records[0].details["reason_codes"]
    assert len(transport.nav_goals) == 1


def test_offline_ui_static_assets_have_zero_external_cdns_and_report_html_renders(tmp_path):
    claw, _ = _make_ready_claw(tmp_path)
    cfg = TaskConfig(
        workspace_root=REPO_ROOT,
        profile_path=REPO_ROOT / "profiles/wheeltec_s100_plus.yaml",
        map_path=REPO_ROOT / "maps/dorm_map.yaml",
        checklist_path=REPO_ROOT / "data/checklist_dorm.yaml",
        algorithm_config_path=REPO_ROOT / "config/s100_plus_algorithm.yaml",
        model_path=claw.vision_backend.model_path,
        class_names=DORM_CLASSES,
        output_dir=tmp_path / "runs",
        wait_s=0.0,
    )
    ctrl = TaskController(claw, cfg)
    handler_cls = build_control_handler(ctrl, quiet=True)

    for route in (
        "/",
        "/ui",
        "/debug",
        "/index.html",
        "/screen",
        "/static/user.html",
        "/static/screen.html",
        "/static/styles.css",
        "/static/app.js",
    ):
        code, body = _dispatch_http(handler_cls, "GET", route)
        assert code == 200
        text = body.decode("utf-8")
        assert "http://" not in text
        assert "https://" not in text

    # Status must expose checklist previews and default_config without SOC fabrication,
    # and the debug dashboard at /debug & /index.html keeps the 4-bar battery icon.
    for debug_route in ("/debug", "/index.html"):
        _, debug_html = _dispatch_http(handler_cls, "GET", debug_route)
        debug_text = debug_html.decode("utf-8")
        assert 'id="battery-icon"' in debug_text
        assert 'id="battery-tier"' in debug_text
        assert 'id="battery-val"' in debug_text
    _, st = _http_json(handler_cls, "GET", "/api/status")
    checklists = {c["name"]: c for c in st["available_checklists"]}
    assert "checklist_dorm.yaml" in checklists
    assert [it["id"] for it in checklists["checklist_dorm.yaml"]["items"]] == ["T1", "T2", "T3", "T4", "T5"]
    assert "soc" not in st["battery"]

    # Run T3 with simulated IoT and inspect exported standalone HTML report
    code, start_body = _http_json(
        handler_cls,
        "POST",
        "/api/start",
        payload={"item_ids": "T1,T3", "iot_scenario": "normal"},
    )
    assert code == 202
    run_id = start_body["run_id"]
    deadline = time.monotonic() + 3.0
    while time.monotonic() < deadline:
        _, cur = _http_json(handler_cls, "GET", "/api/status")
        if cur["state"] == TaskState.COMPLETED.value:
            break
        time.sleep(0.02)
    assert cur["state"] == TaskState.COMPLETED.value

    html_code, html_bytes = _dispatch_http(handler_cls, "GET", f"/api/reports/{run_id}/html")
    assert html_code == 200
    html_text = html_bytes.decode("utf-8")
    assert "http://" not in html_text
    assert "https://" not in html_text
    assert "data:image/png;base64," in html_text
    assert run_id in html_text

    # Verify XSS escaping + SIMULATED IoT & voice display in standalone renderer
    crafted = {
        "run_id": "run_test_xss",
        "status": "completed",
        "strategy": "evidence",
        "summary": {"total_items": 1, "l0_count": 0, "l1_count": 0, "l2_count": 0, "l3_count": 1, "iot_simulated_count": 1},
        "records": [
            {
                "item_id": "T4",
                "level": "L3_未确认",
                "confidence": 0.0,
                "reason": "<script>alert(1)</script>",
                "details": {
                    "abnormal_clues": ["visual_conflict"],
                    "reason_codes": ["visual_conflict"],
                    "iot_queries": [{"device_id": "plug", "metric": "watt", "value": 5.0, "stale": False, "simulated": True}],
                    "voice_inquiry": {"status": "answered", "prompt": "需要帮助吗", "transcript": "正常"},
                },
            }
        ],
    }
    rendered = render_report_html(crafted, embed_images=False)
    assert "<script>" not in rendered
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in rendered
    assert "SIMULATED 模拟" in rendered
    assert "需要帮助吗" in rendered


def test_simulated_live_iot_remains_fresh_across_long_multi_item_runs():
    from src.control.preflight import build_simulated_iot_backend

    clock = {"t": 1000.0}
    live_normal = build_simulated_iot_backend("normal", clock_fn=lambda: clock["t"])
    live_abnormal = build_simulated_iot_backend("abnormal", clock_fn=lambda: clock["t"])
    stale_backend = build_simulated_iot_backend("stale", clock_fn=lambda: clock["t"])

    clock["t"] += 120.0  # Simulate 2-minute multi-item patrol before reaching T3
    res_n = live_normal.query("iot_smart_plug_power", "watt")
    res_a = live_abnormal.query("iot_smart_plug_power", "watt")
    res_s = stale_backend.query("iot_smart_plug_power", "watt")

    assert res_n.stale is False and res_n.error_message is None and res_n.value == 5.0
    assert res_a.stale is False and res_a.error_message is None and res_a.value == 850.0
    assert res_s.stale is True and res_s.error_message == "iot_reading_stale"


def test_product_routes_power_guard_home_pause_and_voice_alerts(tmp_path):
    claw, transport = _make_ready_claw(tmp_path)
    cfg = TaskConfig(
        workspace_root=REPO_ROOT,
        profile_path=REPO_ROOT / "profiles/wheeltec_s100_plus.yaml",
        map_path=REPO_ROOT / "maps/dorm_map.yaml",
        checklist_path=REPO_ROOT / "data/checklist_dorm.yaml",
        algorithm_config_path=REPO_ROOT / "config/s100_plus_algorithm.yaml",
        model_path=claw.vision_backend.model_path,
        class_names=DORM_CLASSES,
        output_dir=tmp_path / "runs",
        wait_s=0.0,
    )
    ctrl = TaskController(claw, cfg)
    handler_cls = build_control_handler(ctrl, quiet=True)

    # Power guard threshold validation & isolated persistence under tmp_path
    code, bad_pg = _http_json(handler_cls, "POST", "/api/power-guard/set", {"stop_v": 24.0, "return_v": 23.0, "warn_v": 23.4})
    assert code == 400 and bad_pg["error"] == "power_guard_order_invalid"
    code, ok_pg = _http_json(handler_cls, "POST", "/api/power-guard/set", {"stop_v": 21.8, "return_v": 22.5, "warn_v": 23.2})
    assert code == 200 and ok_pg["power_guard"]["return_v"] == 22.5
    assert (tmp_path / "power_guard.json").is_file()

    # Home pose near obstacle rejected unless forced
    transport.scan_sectors = {"front_min_m": 0.40, "left_min_m": 1.5, "right_min_m": 1.5}
    code, close_home = _http_json(handler_cls, "POST", "/api/home-pose", {"pose": {"x": 0.0, "y": 0.0, "theta": 0.0}})
    assert code == 400 and close_home["error"] == "home_too_close"
    transport.scan_sectors = {"front_min_m": 1.80, "left_min_m": 1.5, "right_min_m": 1.5}
    code, saved_home = _http_json(handler_cls, "POST", "/api/home-pose", {"pose": {"x": 0.0, "y": 0.0, "theta": 0.0}})
    assert code == 200 and saved_home["home"]["x"] == 0.0

    # Voice alerts require loopback without browser Origin header
    code, raw_forbid = _dispatch_http(
        handler_cls,
        "POST",
        "/api/voice-alerts",
        payload={"event_id": "evt_remote", "transcript": "救命", "help_state": "needs_help"},
        client_ip="192.168.1.50",
    )
    assert code == 403 and json.loads(raw_forbid)["error"] == "voice_alert_local_writer_required"

    code, raw_ok = _dispatch_http(
        handler_cls,
        "POST",
        "/api/voice-alerts",
        payload={"event_id": "evt_local_1", "item_id": "T5", "transcript": "我需要帮助", "help_state": "needs_help"},
    )
    assert code == 201 and json.loads(raw_ok)["accepted"] is True
    code, ack = _http_json(handler_cls, "POST", "/api/voice-alerts/ack", {"event_id": "evt_local_1"})
    assert code == 200 and ack["ok"] is True

    # Pause -> start auto-resumes without 409, while operator_stop still enforces 409
    nav_gate = threading.Event()
    orig_nav = transport.nav_handler

    def gated_nav(pose, timeout_s):
        nav_gate.wait(timeout=2.0)
        return orig_nav(pose, timeout_s)

    transport.nav_handler = gated_nav
    code, _ = _http_json(handler_cls, "POST", "/api/start", {"item_ids": "T1,T2"})
    assert code == 202
    code, paused = _http_json(handler_cls, "POST", "/api/pause")
    assert code == 200
    nav_gate.set()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        _, st = _http_json(handler_cls, "GET", "/api/status")
        if st["state"] == TaskState.STOPPED.value:
            break
        time.sleep(0.02)
    assert st["stop_reason"] == "user_pause"
    code, resumed_start = _http_json(handler_cls, "POST", "/api/start", {"item_ids": "T2"})
    assert code == 202 and resumed_start["ok"] is True
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        _, st = _http_json(handler_cls, "GET", "/api/status")
        if st["state"] == TaskState.COMPLETED.value:
            break
        time.sleep(0.02)
    assert st["state"] == TaskState.COMPLETED.value


def test_demo_routes_pose_source_and_site_flags(tmp_path, monkeypatch):
    claw, transport = _make_ready_claw(tmp_path)
    cfg = TaskConfig(
        workspace_root=REPO_ROOT,
        profile_path=REPO_ROOT / "profiles/wheeltec_s100_plus.yaml",
        map_path=REPO_ROOT / "maps/dorm_map.yaml",
        checklist_path=REPO_ROOT / "data/checklist_dorm.yaml",
        algorithm_config_path=REPO_ROOT / "config/s100_plus_algorithm.yaml",
        model_path=claw.vision_backend.model_path,
        class_names=DORM_CLASSES,
        output_dir=tmp_path / "runs",
        wait_s=0.0,
    )
    ctrl = TaskController(claw, cfg)
    handler_cls = build_control_handler(ctrl, quiet=True)

    # /demo, /ui, /debug all resolve without 404
    for route, text_marker in [("/demo", "功能演示台"), ("/ui", "Evibot"), ("/debug", "EviBot")]:
        code, raw = _dispatch_http(handler_cls, "GET", route)
        assert code == 200 and text_marker in raw.decode("utf-8")

    # /api/demo/help injects a demo help alert
    code, demo_help = _http_json(handler_cls, "POST", "/api/demo/help", {})
    assert code == 200 and demo_help["accepted"] is True

    # /api/say enforces local-only unless demo_mode=True and blocks path traversal
    announce_dir = tmp_path / "announce"
    announce_dir.mkdir(parents=True, exist_ok=True)
    (announce_dir / "start.wav").write_bytes(b"RIFFdemo")
    launched = []
    monkeypatch.setattr("src.control.task_manager.subprocess.run", lambda cmd, **kw: launched.append(cmd))

    code, forbid_say = _dispatch_http(
        handler_cls,
        "POST",
        "/api/say",
        payload={"name": "start"},
        client_ip="192.168.1.88",
    )
    assert code == 403 and json.loads(forbid_say)["error"] == "local_only"

    code, trav_say = _http_json(handler_cls, "POST", "/api/say", {"name": "../beep"})
    assert code == 404 and trav_say["ok"] is False

    code, site_ok = _http_json(
        handler_cls,
        "POST",
        "/api/site",
        {"demo_mode": True, "auto_return_home": True},
    )
    assert code == 200 and site_ok["site"]["demo_mode"] is True and site_ok["site"]["auto_return_home"] is True
    assert ctrl._load_site()["demo_mode"] is True and ctrl._load_site()["auto_return_home"] is True

    code, remote_ok = _dispatch_http(
        handler_cls,
        "POST",
        "/api/say",
        payload={"name": "start"},
        client_ip="192.168.1.88",
    )
    assert code == 200 and json.loads(remote_ok)["ok"] is True

    # set_home_pose respects get_pose_source() readiness unless force=True
    transport.get_pose_source = lambda: {"source": "odom", "age_s": 0.1, "ready": False}
    _, st = _http_json(handler_cls, "GET", "/api/status")
    assert st["pose_source"]["source"] == "odom" and st["pose_source"]["ready"] is False
    code, blocked_home = _http_json(handler_cls, "POST", "/api/home-pose", {"pose": {"x": 0.0, "y": 0.0, "theta": 0.0}})
    assert code == 400 and blocked_home["error"] == "localization_not_ready"
    code, forced_home = _http_json(
        handler_cls,
        "POST",
        "/api/home-pose",
        {"pose": {"x": 0.0, "y": 0.0, "theta": 0.0}, "force": True},
    )
    assert code == 200 and forced_home["ok"] is True
