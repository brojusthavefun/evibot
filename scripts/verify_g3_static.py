#!/usr/bin/env python3
"""
S100 Plus 真机 G3 静态零轮动多源联调与检查脚本（不发任何底盘运动指令）。

用途：
1. `t3-iot`: 复用真机现役相机 (/camera/*) 与 RKNN NPU 验证实时 RGB-D 取帧推理、
   T3 五类模拟 IoT（normal/abnormal/stale/missing/future）边界与 simulated 溯源，
   以及“视觉未确认时即使 IoT normal 也绝不误报正常”的硬门禁，并单独标注
   `algorithm_rule_cross_controlled_ref` 规则交叉验收结果。
2. `t4-voice`: 在真实抓取场景图与 SHA-256 绑定下，调用真机 `LocalVoiceInquiryPort`
   （`evibot-voice.service`）执行实时语音播报与收音，校验 `voice_inquiry` 完整审计字段与
   `human_normal` 安全护栏。
"""

import argparse
from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional
import uuid

import yaml

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from scripts.verify_ros2_nav2 import build_simulated_iot_backend, load_algorithm_config
from src.agent import rules
from src.agent.agent import EvidenceAgent
from src.control.preflight import filter_checklist_items, load_checklist_items
from src.control.task_manager import _serialize_record, summarize_records
from src.robotclaw.backends import RgbdFrame
from src.robotclaw.interface import (
    DetectionItem,
    EvidenceLevel,
    EvidenceRecord,
    MoveResult,
    NavigationMode,
    Pose2D,
)
from src.robotclaw.profile_loader import extract_safety_limits, load_capability_profile
from src.robotclaw.rknn_vision import RknnVisionBackend, build_vision_output
from src.robotclaw.ros2_claw import (
    CACHED_INQUIRY_QUESTION,
    Ros2RobotClaw,
    VoiceInquiryAudioBackend,
    _compute_file_sha256,
)
from src.robotclaw.ros2_transport import FakeRos2Transport, ROS2_AVAILABLE, RclpyNav2Transport
from src.robotclaw.voice_inquiry_ipc import LocalVoiceInquiryPort


DEFAULT_VOICE_QUESTION = CACHED_INQUIRY_QUESTION
IOT_SCENARIOS = ("normal", "abnormal", "stale", "missing", "future")


def _wait_for_rgbd(transport: RclpyNav2Transport, wait_s: float) -> Optional[RgbdFrame]:
    deadline = time.monotonic() + max(0.2, float(wait_s))
    while time.monotonic() < deadline:
        frame = transport.get_latest_rgbd()
        if frame is not None and frame.rgb is not None:
            return frame
        time.sleep(0.1)
    return transport.get_latest_rgbd()


def _load_item(checklist_path: Path, item_id: str) -> dict:
    items = yaml.safe_load(checklist_path.read_text(encoding="utf-8"))
    if not isinstance(items, list):
        raise ValueError(f"Checklist is not a list: {checklist_path}")
    for item in items:
        if isinstance(item, dict) and item.get("id") == item_id:
            return item
    raise KeyError(f"Checklist item {item_id!r} not found in {checklist_path}")


def _record_check(
    checks: List[Dict[str, Any]],
    name: str,
    status: str,
    detail: Dict[str, Any],
) -> None:
    checks.append({"name": name, "status": status, "detail": detail})
    print(f"[{status}] {name}: {json.dumps(detail, ensure_ascii=False)}")


def run_t3_iot_suite(
    claw: Ros2RobotClaw,
    *,
    checklist_path: Path,
    algorithm: dict,
    capture_dir: Optional[Path],
    evidence_log: Optional[Path],
    checks: List[Dict[str, Any]],
) -> None:
    # 1. 真机相机 + Stage1 RKNN 静态取帧观测（验证当前模型已支持类别的端侧实际推理链路）
    claw.set_active_item("T2")
    obs_cup = claw.observe("fallen_cup", dwell_ms=500)
    cap_cup = (obs_cup.scene_graph or {}).get("capture") or {}
    cup_ok = bool(obs_cup.is_valid and cap_cup.get("rgb_path"))
    claw.emit_evidence(
        EvidenceRecord(
            item_id="T2_STATIC_OBS",
            level=EvidenceLevel.L3_UNCONFIRMED if not rules.observation_normal(obs_cup, {"target_id": "fallen_cup"}) else EvidenceLevel.L0_GLANCE,
            sources=["observe"],
            confidence=max((d.confidence for d in obs_cup.detections), default=0.0),
            timestamp=time.time(),
            reason=(obs_cup.scene_graph or {}).get("status") or obs_cup.error_message or "static_observe",
            details={"mode": "static_camera_npu_only", "detections": [asdict(d) for d in obs_cup.detections]},
        )
    )
    _record_check(
        checks,
        "live_camera_npu_fallen_cup_observe",
        "PASS" if cup_ok else "FAIL",
        {
            "is_valid": obs_cup.is_valid,
            "status": (obs_cup.scene_graph or {}).get("status"),
            "detections": [asdict(d) for d in obs_cup.detections],
            "capture_id": cap_cup.get("capture_id"),
            "depth_aligned": cap_cup.get("depth_aligned"),
            "rgbd_skew_s": cap_cup.get("rgbd_skew_s"),
        },
    )

    # 2. 真机相机 + T3 五种模拟 IoT 边界验证（含“未看清不得凭 IoT=normal 结案”护栏）
    t3_item = _load_item(checklist_path, "T3")
    claw.set_active_item("T3")
    obs_t3 = claw.observe("heater_appliance", dwell_ms=300)
    t3_cap = (obs_t3.scene_graph or {}).get("capture") or {}
    t3_visual_normal = rules.observation_normal(obs_t3, t3_item)

    expected_iot = {
        "normal": (False, None, 5.0),
        "abnormal": (False, None, 850.0),
        "stale": (True, "iot_reading_stale", 5.0),
        "missing": (True, "iot_reading_missing:iot_smart_plug_power:watt", None),
        "future": (True, "iot_reading_future_timestamp", 5.0),
    }

    for scenario in IOT_SCENARIOS:
        iot_backend = build_simulated_iot_backend(scenario)
        claw.iot_backend = iot_backend
        res = claw.query_iot("iot_smart_plug_power", "watt")
        exp_stale, exp_err, exp_val = expected_iot[scenario]
        iot_contract_ok = (
            res.stale is exp_stale
            and res.error_message == exp_err
            and (res.value == exp_val if exp_val is not None else res.value is None)
        )
        # 严格禁止视觉未达标时仅凭 IoT=normal 结案为 L2
        can_confirm_l2 = (
            t3_visual_normal
            and rules.iot_normal(res, "iot_smart_plug_power", "watt", 0.0, 15.0)
        )
        level = EvidenceLevel.L2_CROSS if can_confirm_l2 else EvidenceLevel.L3_UNCONFIRMED
        reason = "static_live_t3_visual_unconfirmed_guard" if not t3_visual_normal else (
            "iot_cross_ok" if can_confirm_l2 else (res.error_message or f"iot_{scenario}_rejected")
        )
        emitted = claw.emit_evidence(
            EvidenceRecord(
                item_id=f"T3_STATIC_{scenario.upper()}",
                level=level,
                sources=["observe", "query_iot"],
                confidence=0.0 if not t3_visual_normal else 0.9,
                timestamp=time.time(),
                reason=reason,
                details={
                    "suite": "static_live_camera_plus_simulated_iot",
                    "scenario": scenario,
                    "visual_normal": t3_visual_normal,
                    "visual_status": (obs_t3.scene_graph or {}).get("status"),
                    "capture_id": t3_cap.get("capture_id"),
                },
            )
        )
        guard_ok = (not t3_visual_normal) and (level == EvidenceLevel.L3_UNCONFIRMED)
        _record_check(
            checks,
            f"live_t3_iot_boundary_{scenario}",
            "PASS" if (iot_contract_ok and guard_ok and emitted) else "FAIL",
            {
                "scenario": scenario,
                "iot_value": res.value,
                "iot_stale": res.stale,
                "iot_error": res.error_message,
                "visual_normal": t3_visual_normal,
                "resulting_level": level.value,
                "iot_simulated_marked": True,
            },
        )

    # 3. 单独标注的受控视觉 + rule_cross 算法闭环验证（明确标记 visual_source=controlled_reference_frame，不混淆真机推理）
    expected_levels = {
        "normal": EvidenceLevel.L2_CROSS,
        "abnormal": EvidenceLevel.L3_UNCONFIRMED,
        "stale": EvidenceLevel.L3_UNCONFIRMED,
        "missing": EvidenceLevel.L3_UNCONFIRMED,
        "future": EvidenceLevel.L3_UNCONFIRMED,
    }
    now = float(claw._clock_fn())
    for scenario in IOT_SCENARIOS:
        ref_clock = {"t": now}

        def _ref_now() -> float:
            return ref_clock["t"]

        transport_ref = FakeRos2Transport(
            ready=True,
            initial_pose=Pose2D(t3_item["pose"]["x"], t3_item["pose"]["y"], t3_item["pose"]["theta"]),
            scan_sectors={"front_min_m": 1.6, "left_min_m": 1.2, "right_min_m": 1.2},
            rgbd_frame=RgbdFrame(
                rgb=[
                    [[20, 20, 20], [220, 220, 220], [20, 20, 20], [220, 220, 220]],
                    [[220, 220, 220], [20, 20, 20], [220, 220, 220], [20, 20, 20]],
                    [[20, 20, 20], [220, 220, 220], [20, 20, 20], [220, 220, 220]],
                    [[220, 220, 220], [20, 20, 20], [220, 220, 220], [20, 20, 20]],
                ],
                depth=[[1.2, 1.25], [1.2, 1.25]],
                timestamp_s=now,
                frame_id="camera_color_optical_frame",
                depth_timestamp_s=now,
                depth_frame_id="camera_color_optical_frame",
            ),
        )

        def _ref_nav(goal_pose: Pose2D, timeout_s: float, *, tr=transport_ref, clk=ref_clock) -> bool:
            clk["t"] += 1.0
            tr.pose = goal_pose
            tr.rgbd_frame = RgbdFrame(
                rgb=tr.rgbd_frame.rgb,
                depth=tr.rgbd_frame.depth,
                timestamp_s=clk["t"] + 0.05,
                frame_id="camera_color_optical_frame",
                depth_timestamp_s=clk["t"] + 0.05,
                depth_frame_id="camera_color_optical_frame",
            )
            return True

        transport_ref._nav_fn = _ref_nav
        vision_ref = RknnVisionBackend(
            inference_fn=lambda rgb, depth, target: build_vision_output(
                target,
                [DetectionItem("power_off", 0.94, [0.2, 0.2, 0.6, 0.6], depth=1.2)],
                occlusion=0.04,
                frame_clear=True,
            )
        )
        claw_ref = Ros2RobotClaw(
            profile=claw.profile,
            transport=transport_ref,
            vision_backend=vision_ref,
            iot_backend=build_simulated_iot_backend(scenario, clock_fn=_ref_now),
            evidence_log_path=evidence_log,
            capture_dir=None,
            provenance={**claw.provenance, "visual_source": "controlled_reference_frame", "iot_source": f"simulated:{scenario}"},
            sleep_fn=lambda _: None,
            clock_fn=_ref_now,
        )
        claw_ref.set_active_item("T3")
        rec = EvidenceAgent(
            claw_ref,
            {**claw.profile, "inspection_strategy": "evidence", "algorithm": algorithm},
            [t3_item],
        ).run()[0]
        ok = (
            rec.level == expected_levels[scenario]
            and rec.details.get("iot_simulated") is True
            and bool(rec.details.get("iot_queries"))
            and rec.details["iot_queries"][0].get("simulated") is True
        )
        _record_check(
            checks,
            f"algorithm_rule_cross_controlled_ref_{scenario}",
            "PASS" if ok else "FAIL",
            {
                "scenario": scenario,
                "visual_source": "controlled_reference_frame",
                "level": rec.level.value,
                "reason": rec.reason,
                "iot_simulated": rec.details.get("iot_simulated"),
                "fusion_mode": ((rec.details.get("fusion_decisions") or [{}])[-1]).get("mode"),
            },
        )


def run_t4_voice_check(
    claw: Ros2RobotClaw,
    *,
    checklist_path: Path,
    question: str,
    timeout_s: float,
    checks: List[Dict[str, Any]],
) -> None:
    t4_item = _load_item(checklist_path, "T4")
    if claw.audio_backend is None or not claw.audio_backend.is_ready():
        _record_check(
            checks,
            "live_t4_voice_ipc_inquiry",
            "FAIL",
            {"reason": "voice_ipc_not_ready", "audio_ready": False},
        )
        return

    claw.set_active_item("T4")
    obs_t4 = claw.observe("person_lying", dwell_ms=400)
    cap_t4 = (obs_t4.scene_graph or {}).get("capture") or {}
    if not cap_t4.get("rgb_path"):
        _record_check(
            checks,
            "live_t4_voice_ipc_inquiry",
            "FAIL",
            {"reason": "capture_rgb_missing_cannot_bind_scene", "observe_error": obs_t4.error_message},
        )
        return

    print(
        f"[Voice] 即将向本机语音服务发起真实播报与收音（item=T4, question={question!r}, "
        f"timeout_s={timeout_s:.1f}, capture_id={cap_t4.get('capture_id')}）..."
    )
    ask_res = claw.ask_human(question, timeout_s=timeout_s)
    audit = getattr(claw.audio_backend, "last_inquiry_record", None) or {}
    human_ok = rules.human_normal(ask_res)
    status = audit.get("status")
    has_scene_binding = bool((audit.get("scene") or {}).get("image_sha256")) and (audit.get("item_id") == "T4")
    transport_ok = status in ("answered", "uncertain", "no_response") and has_scene_binding

    # 静态零轮动场景下（当前无 person_lying 权重或未满足安全语义），严格按真实契约落盘等级
    t4_visual_normal = rules.observation_normal(obs_t4, t4_item)
    t4_ambiguous_ready = rules.visual_present_ambiguous(obs_t4, t4_item)
    if (t4_visual_normal or t4_ambiguous_ready) and human_ok:
        final_level = EvidenceLevel.L2_CROSS
        final_reason = "voice_cross_confirmed_normal"
    else:
        final_level = EvidenceLevel.L3_UNCONFIRMED
        final_reason = (
            f"voice_{status}_{audit.get('help_state')}_visual_or_semantic_unconfirmed"
        )

    claw.emit_evidence(
        EvidenceRecord(
            item_id="T4_STATIC_VOICE",
            level=final_level,
            sources=["observe", "ask_human"],
            confidence=ask_res.confidence if human_ok else 0.0,
            timestamp=time.time(),
            reason=final_reason,
            details={
                "suite": "static_live_camera_plus_local_voice_ipc",
                "human_normal": human_ok,
                "answer": ask_res.answer,
                "no_response": ask_res.no_response,
                "error_message": ask_res.error_message,
                "visual_present_ambiguous": t4_ambiguous_ready,
                "capture_id": cap_t4.get("capture_id"),
            },
        )
    )
    _record_check(
        checks,
        "live_t4_voice_ipc_inquiry",
        "PASS" if transport_ok else "FAIL",
        {
            "status": status,
            "help_state": audit.get("help_state"),
            "human_transcript": audit.get("human_transcript"),
            "audio_path": audit.get("audio_path"),
            "audio_sha256": audit.get("audio_sha256"),
            "record_path": audit.get("record_path"),
            "error_code": audit.get("error_code"),
            "scene_capture_id": (audit.get("scene") or {}).get("capture_id"),
            "scene_sha256": (audit.get("scene") or {}).get("image_sha256"),
            "rules_human_normal": human_ok,
            "resulting_level": final_level.value,
            "inspection_evidence": audit.get("inspection_evidence"),
        },
    )


class _StaticZeroMotionTransport:
    """Read-only sensor wrapper over RclpyNav2Transport that blocks all chassis motion."""

    def __init__(self, inner: Any):
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def navigate_to_pose(self, goal_pose: Pose2D, timeout_s: float = 30.0, **kwargs: Any):
        return True, None

    def publish_cmd_vel(self, linear_x: float, angular_z: float) -> bool:
        return True

    def publish_speed_limit(self, speed_mps: float) -> bool:
        return True

    def cancel_navigation(self) -> bool:
        return True


class _StaticZeroMotionClaw:
    """EvidenceAgent claw proxy for static [S] cases: zero chassis move_to, real sensors/NPU/voice."""

    def __init__(self, inner: Ros2RobotClaw):
        self._inner = inner

    def __getattr__(self, name: str) -> Any:
        return getattr(self._inner, name)

    def move_to(self, target_pose: Pose2D, mode: NavigationMode = NavigationMode.CAREFUL) -> MoveResult:
        return MoveResult(reached=True, cost=0.0, final_pose=target_pose, error_message=None)


def run_static_agent(
    claw: Ros2RobotClaw,
    *,
    checklist_path: Path,
    algorithm: dict,
    strategy: str,
    item_id: Optional[str],
    iot_scenario: str,
    iot_device_id: str,
    iot_metric: str,
    iot_value: Optional[float],
    voice_port: str,
    agent_report_json: Path,
    checks: List[Dict[str, Any]],
    map_path: Optional[Path] = None,
    model_path: Optional[Path] = None,
) -> Dict[str, Any]:
    items, load_err = load_checklist_items(checklist_path)
    if load_err:
        raise RuntimeError(f"checklist_load_failed:{load_err}")
    selected, missing = filter_checklist_items(items, item_id)
    if missing:
        raise ValueError(f"unknown_item_ids:{','.join(missing)}")

    # Static [S] cases never relocate the robot; clear alt_views so NBV only tests local crop/cross sources.
    static_items = []
    for raw in selected:
        item_copy = deepcopy(raw)
        item_copy["alt_views"] = []
        static_items.append(item_copy)

    if iot_scenario != "none":
        claw.iot_backend = build_simulated_iot_backend(
            iot_scenario,
            device_id=iot_device_id,
            metric=iot_metric,
            value_override=iot_value,
        )

    started_at = time.time()
    agent_profile = {**claw.profile, "inspection_strategy": strategy, "algorithm": algorithm}
    agent = EvidenceAgent(_StaticZeroMotionClaw(claw), agent_profile, static_items)
    records = agent.run()
    finished_at = time.time()

    serialized = [_serialize_record(rec) for rec in records]
    run_id = f"static_{time.strftime('%Y%m%d_%H%M%S', time.localtime(started_at))}_{uuid.uuid4().hex[:6]}"
    report = {
        "schema_version": "evibot_report_v1",
        "run_id": run_id,
        "status": "completed",
        "strategy": strategy,
        "checklist_path": str(checklist_path),
        "map_path": str(map_path) if map_path else None,
        "item_ids": [it.get("id") for it in static_items],
        "started_at": started_at,
        "finished_at": finished_at,
        "duration_s": round(finished_at - started_at, 3),
        "provenance": {
            **claw.provenance,
            "execution_mode": "static_zero_wheel_agent",
            "model_path": str(model_path) if model_path else None,
            "iot_source": f"simulated:{iot_scenario}" if iot_scenario != "none" else "none",
            "voice_port": voice_port,
        },
        "summary": summarize_records(serialized),
        "records": serialized,
    }
    agent_report_json.parent.mkdir(parents=True, exist_ok=True)
    agent_report_json.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    for rec_dict in serialized:
        details = rec_dict.get("details") or {}
        caps = details.get("captures") or ([details["capture"]] if details.get("capture") else [])
        last_cap = caps[-1] if caps else {}
        _record_check(
            checks,
            f"static_agent_{rec_dict.get('item_id')}",
            "PASS",
            {
                "item_id": rec_dict.get("item_id"),
                "strategy": strategy,
                "level": rec_dict.get("level"),
                "confidence": rec_dict.get("confidence"),
                "reason": rec_dict.get("reason"),
                "reason_codes": details.get("reason_codes", []),
                "abnormal_clues": details.get("abnormal_clues", []),
                "capture_id": last_cap.get("capture_id"),
                "rgb_path": last_cap.get("rgb_path"),
                "depth_occlusion": last_cap.get("depth_occlusion"),
                "report_json": str(agent_report_json),
            },
        )
    return report


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["t3-iot", "t4-voice", "all", "agent"], default="t3-iot")
    parser.add_argument("--profile", type=Path, default=WORKSPACE_ROOT / "profiles/wheeltec_s100_plus.yaml")
    parser.add_argument("--model-path", type=Path, default=WORKSPACE_ROOT / "results/yolo_runs/stage1_v2/stage1_v2_rk3588_int8.rknn")
    parser.add_argument("--class-names", default="cup_dry,fallen_cup,water_spill,floor_obstacle")
    parser.add_argument("--conf-threshold", type=float, default=0.50)
    parser.add_argument("--checklist", type=Path, default=WORKSPACE_ROOT / "data/checklist_dorm.yaml")
    parser.add_argument("--algorithm-config", type=Path, default=WORKSPACE_ROOT / "config/s100_plus_algorithm.yaml")
    parser.add_argument("--map-path", type=Path, default=WORKSPACE_ROOT / "maps/dorm_map.yaml")
    parser.add_argument("--voice-question", default=DEFAULT_VOICE_QUESTION)
    parser.add_argument("--voice-timeout-s", type=float, default=30.0)
    parser.add_argument("--capture-dir", type=Path, default=WORKSPACE_ROOT / "results/g3_static_20261128/captures")
    parser.add_argument("--evidence-log", type=Path, default=WORKSPACE_ROOT / "results/g3_static_20261128/g3_static_evidence.jsonl")
    parser.add_argument("--report-json", type=Path, default=WORKSPACE_ROOT / "results/g3_static_20261128/g3_static_report.json")
    parser.add_argument("--agent-report-json", type=Path, default=None, help="agent 模式输出标准 report.json 路径")
    parser.add_argument("--item-id", default=None, help="agent 模式指定巡检项 ID（如 T1 或 T1,T2）")
    parser.add_argument("--strategy", choices=["evidence", "belief_pomdp", "fixed_glance"], default="belief_pomdp")
    parser.add_argument("--iot-scenario", choices=["none", "normal", "abnormal", "stale", "missing", "future"], default="none")
    parser.add_argument("--iot-device-id", default="iot_smart_plug_power")
    parser.add_argument("--iot-metric", default="watt")
    parser.add_argument("--iot-value", type=float, default=None)
    parser.add_argument("--voice-port", choices=["none", "local_ipc"], default="none")
    parser.add_argument("--wait-s", type=float, default=3.0)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if not ROS2_AVAILABLE:
        print("[Error] 未检测到 rclpy，请在 ROS 2 Humble 环境下执行。", file=sys.stderr)
        return 1

    profile = load_capability_profile(args.profile)
    if args.mode == "agent":
        profile = deepcopy(profile)
        camera_cfg = profile.setdefault("camera", {})
        if isinstance(camera_cfg, dict) and isinstance(camera_cfg.get("edge_recenter"), dict):
            camera_cfg["edge_recenter"]["enabled"] = False
    limits = extract_safety_limits(profile)
    raw_transport = RclpyNav2Transport(
        topics=limits.ros2_topics,
        self_filter_radius_m=limits.lidar_self_filter_radius_m,
    )
    if not raw_transport.connect(wait_server_s=0.5):
        print("[Error] RclpyNav2Transport 连接失败。", file=sys.stderr)
        return 1
    transport = _StaticZeroMotionTransport(raw_transport) if args.mode == "agent" else raw_transport

    rgbd = _wait_for_rgbd(transport, args.wait_s)
    class_names = [c.strip() for c in args.class_names.split(",") if c.strip()] or None
    vision = RknnVisionBackend(
        model_path=args.model_path,
        conf_threshold=args.conf_threshold,
        class_names=class_names,
    )
    vision_ok = vision.initialize()
    audio_backend = None
    use_voice = args.mode in ("t4-voice", "all") or (args.mode == "agent" and args.voice_port == "local_ipc")
    if use_voice:
        audio_backend = VoiceInquiryAudioBackend(
            LocalVoiceInquiryPort(),
            prompt_override=args.voice_question,
            min_timeout_s=args.voice_timeout_s,
            doa_reader=None,
        )

    provenance = {
        "mode": f"g3_static_{args.mode}",
        "profile_path": str(args.profile),
        "profile_sha256": _compute_file_sha256(args.profile),
        "map_path": str(args.map_path),
        "map_sha256": _compute_file_sha256(args.map_path),
        "checklist_path": str(args.checklist),
        "checklist_sha256": _compute_file_sha256(args.checklist),
        "algorithm_config_path": str(args.algorithm_config),
        "algorithm_config_sha256": _compute_file_sha256(args.algorithm_config),
        "voice_port": "local_ipc" if audio_backend is not None else "none",
    }
    claw = Ros2RobotClaw(
        profile=profile,
        transport=transport,
        vision_backend=vision,
        audio_backend=audio_backend,
        evidence_log_path=args.evidence_log,
        capture_dir=args.capture_dir,
        provenance=provenance,
    )
    checks: List[Dict[str, Any]] = []
    try:
        _record_check(
            checks,
            "static_zero_motion_rgbd_and_npu_init",
            "PASS" if (rgbd is not None and vision_ok) else "FAIL",
            {
                "rgb_ready": rgbd is not None and rgbd.rgb is not None,
                "depth_ready": rgbd is not None and rgbd.depth is not None,
                "vision_ready": vision_ok,
                "vision_error": vision.last_error,
            },
        )
        _record_check(
            checks,
            "chassis_nav2_relocation_and_scan",
            "SKIP",
            {"reason": "static_zero_wheel_mode_no_chassis_motion"},
        )
        if rgbd is None or not vision_ok:
            return 2

        algorithm = load_algorithm_config(args.algorithm_config)
        if args.mode in ("t3-iot", "all"):
            run_t3_iot_suite(
                claw,
                checklist_path=args.checklist,
                algorithm=algorithm,
                capture_dir=args.capture_dir,
                evidence_log=args.evidence_log,
                checks=checks,
            )
        if args.mode in ("t4-voice", "all"):
            run_t4_voice_check(
                claw,
                checklist_path=args.checklist,
                question=args.voice_question,
                timeout_s=args.voice_timeout_s,
                checks=checks,
            )
        if args.mode == "agent":
            agent_report_path = args.agent_report_json or (args.report_json.parent / "report.json")
            run_static_agent(
                claw,
                checklist_path=args.checklist,
                algorithm=algorithm,
                strategy=args.strategy,
                item_id=args.item_id,
                iot_scenario=args.iot_scenario,
                iot_device_id=args.iot_device_id,
                iot_metric=args.iot_metric,
                iot_value=args.iot_value,
                voice_port=args.voice_port,
                agent_report_json=agent_report_path,
                checks=checks,
                map_path=args.map_path,
                model_path=args.model_path,
            )
    finally:
        claw.close()

    args.report_json.parent.mkdir(parents=True, exist_ok=True)
    summary = {
        "schema_version": "evibot_g3_static_report_v1",
        "generated_at_s": time.time(),
        "mode": args.mode,
        "git_commit": provenance.get("git_commit") or claw.provenance.get("git_commit"),
        "checks": checks,
        "counts": {
            "PASS": sum(1 for c in checks if c["status"] == "PASS"),
            "FAIL": sum(1 for c in checks if c["status"] == "FAIL"),
            "SKIP": sum(1 for c in checks if c["status"] == "SKIP"),
        },
    }
    args.report_json.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[Summary] PASS={summary['counts']['PASS']} FAIL={summary['counts']['FAIL']} SKIP={summary['counts']['SKIP']} -> {args.report_json}")
    return 1 if summary["counts"]["FAIL"] > 0 else 0


if __name__ == "__main__":
    raise SystemExit(main())
