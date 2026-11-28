#!/usr/bin/env python3
"""
ROS 2 Humble (Nav2 + Gazebo / S100 Plus 真机) 端到端联调与冒烟脚本。

示例：
  # 1. Gazebo 无头出帧 + 传感器/RGB-D 解码冒烟（不发导航目标）
  python3 scripts/verify_ros2_nav2.py --profile profiles/tb3_waffle_ros2_sim.yaml --mode smoke

  # 2. 带导航目标与缩放清晰度测试
  python3 scripts/verify_ros2_nav2.py --profile profiles/tb3_waffle_ros2_sim.yaml \\
      --mode smoke --nav-goal 0.5 0.0 0.0

  # 3. 挂载真实 .onnx / .rknn 模型并驱动 EvidenceAgent 运行单项巡检
  python3 scripts/verify_ros2_nav2.py --profile profiles/wheeltec_s100_plus.yaml \\
      --mode agent --item-id A1 --model-path models/evibot.rknn
"""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time
from typing import List, Optional

import yaml

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from src.agent.agent import EvidenceAgent
from src.robotclaw.backends import InMemoryIotBackend, IotBackend
from src.robotclaw.interface import (
    EvidenceLevel,
    EvidenceRecord,
    NavigationMode,
    Pose2D,
)
from src.robotclaw.profile_loader import extract_safety_limits, load_capability_profile
from src.robotclaw.rknn_vision import RknnVisionBackend, compute_laplacian_sharpness, crop_normalized_roi
from src.robotclaw.ros2_claw import Ros2RobotClaw, VoiceInquiryAudioBackend, _compute_file_sha256
from src.robotclaw.ros2_transport import ROS2_AVAILABLE, RclpyNav2Transport
from src.robotclaw.voice_inquiry_ipc import LocalVoiceInquiryPort


def _wait_for_sensors(transport: RclpyNav2Transport, wait_s: float) -> None:
    deadline = time.monotonic() + max(0.2, wait_s)
    while time.monotonic() < deadline:
        pose = transport.get_latest_pose()
        scan = transport.get_latest_scan_sectors()
        rgbd = transport.get_latest_rgbd()
        if (
            pose is not None
            and scan is not None
            and rgbd is not None
            and getattr(rgbd, "rgb", None) is not None
            and getattr(rgbd, "depth", None) is not None
        ):
            return
        time.sleep(0.1)


def _summarize_rgbd(claw: Ros2RobotClaw) -> None:
    rgbd = claw.transport.get_latest_rgbd()
    if rgbd is None:
        print("[RGB-D] 未收到图像帧 (rgbd=None)")
        return
    rgb_shape = getattr(rgbd.rgb, "shape", None)
    depth_shape = getattr(rgbd.depth, "shape", None)
    skew_ms = (
        round((rgbd.timestamp_s - rgbd.depth_timestamp_s) * 1000.0, 2)
        if rgbd.depth_timestamp_s is not None
        else None
    )
    print(
        f"[RGB-D] rgb_shape={rgb_shape}, encoding={rgbd.encoding}, depth_shape={depth_shape}, "
        f"frame_id={rgbd.frame_id}, depth_frame_id={rgbd.depth_frame_id}, skew_ms={skew_ms}"
    )
    if rgbd.depth is not None:
        assessment = claw.depth_estimator.assess(rgbd.depth)
        print(
            f"[Depth] min_dist={assessment.min_distance_m}, valid_ratio={assessment.valid_ratio:.2f}, "
            f"occlusion={assessment.estimated_occlusion:.2f}, safe={assessment.safe_for_approach}"
        )
    roi = crop_normalized_roi(rgbd.rgb, [0.25, 0.25, 0.75, 0.75])
    if roi is not None:
        sharpness = compute_laplacian_sharpness(roi)
        print(f"[Zoom/ROI] center_50%_sharpness={sharpness:.3f}")


def run_smoke(claw: Ros2RobotClaw, args: argparse.Namespace) -> int:
    _wait_for_sensors(claw.transport, args.wait_s)
    print(f"[Transport] ready={claw.transport.is_ready()}")
    print(f"[Battery] {claw.get_battery_status()}")
    print(f"[Pose] {claw.transport.get_latest_pose()}")
    print(f"[Scan] {claw.transport.get_latest_scan_sectors()}")
    _summarize_rgbd(claw)

    if args.nav_goal is not None:
        gx, gy, gyaw = args.nav_goal
        nav_mode = NavigationMode.FAST if args.nav_fast else NavigationMode.CAREFUL
        print(f"[Nav2] 发送导航目标 ({gx:.2f}, {gy:.2f}, {gyaw:.2f}), mode={nav_mode.value}...")
        move_res = claw.move_to(Pose2D(gx, gy, gyaw), mode=nav_mode)
        print(f"[Nav2] {move_res}")
        if not move_res.reached:
            return 2

    obs = claw.observe(args.target, dwell_ms=650)
    print(f"[Observe] {obs}")
    if obs.is_valid and obs.detections:
        zoom = claw.zoom_in(obs.detections[0].bbox, level=2.0)
        print(f"[Zoom] {zoom}")

    ok = claw.emit_evidence(
        EvidenceRecord(
            item_id="SMOKE",
            level=EvidenceLevel.L0_GLANCE if obs.is_valid else EvidenceLevel.L3_UNCONFIRMED,
            sources=["observe"],
            confidence=obs.detections[0].confidence if obs.detections else 0.0,
            timestamp=time.time(),
            reason="ros2_smoke_check" if obs.is_valid else (obs.error_message or "vision_unavailable"),
        )
    )
    print(f"[Evidence] emitted={ok}")
    return 0


def load_algorithm_config(path: Optional[Path]) -> dict:
    if path is None or not Path(path).is_file():
        return {}
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {}
    return {key: data[key] for key in ("algorithm_version", "nbv", "fusion") if key in data}


def build_simulated_iot_backend(
    scenario: str,
    *,
    device_id: str = "iot_smart_plug_power",
    metric: str = "watt",
    value_override: Optional[float] = None,
    clock_fn=time.time,
) -> Optional[IotBackend]:
    """按 G3 模拟 IoT 规范构建带 `simulated` 溯源标记与全故障注入用例的内存后端。"""
    if scenario == "none":
        return None
    backend = InMemoryIotBackend(max_age_s=10.0, max_future_skew_s=5.0, clock_fn=clock_fn, is_simulated=True)
    now = float(clock_fn())
    if scenario == "missing":
        return backend
    if scenario == "normal":
        val = 5.0 if value_override is None else float(value_override)
        backend.update(device_id, metric, val, timestamp=now)
        return backend
    if scenario == "abnormal":
        val = 850.0 if value_override is None else float(value_override)
        backend.update(device_id, metric, val, timestamp=now)
        return backend
    if scenario == "stale":
        val = 5.0 if value_override is None else float(value_override)
        backend.update(device_id, metric, val, timestamp=now - 60.0)
        return backend
    if scenario == "future":
        val = 5.0 if value_override is None else float(value_override)
        backend.update(device_id, metric, val, timestamp=now + 300.0)
        return backend
    raise ValueError(f"Unsupported simulated IoT scenario: {scenario!r}")


def validate_agent_preflight(
    *,
    map_path: Optional[Path],
    checklist_path: Optional[Path],
    checklist_items: List[dict],
    model_path: Optional[Path],
    class_names: Optional[List[str]],
    vision_ready: bool,
    algorithm: dict,
    pose: object,
    scan: object,
    rgbd: object,
) -> List[str]:
    """G1 正式自主巡检启动前预检：任一必要配置/标定/模型/传感器不就绪即阻断发车。"""
    errors: List[str] = []
    if map_path is None or not Path(map_path).is_file():
        errors.append("map_path_missing_or_not_found")
    if checklist_path is None or not Path(checklist_path).is_file():
        errors.append("checklist_missing_or_not_found")
    elif Path(checklist_path).name == "checklist_12.yaml":
        errors.append("gazebo_default_checklist_forbidden")
    if not checklist_items:
        errors.append("checklist_items_empty")
    else:
        for item in checklist_items:
            coord_status = str(item.get("coord_status") or "").strip()
            if coord_status in ("", "placeholder", "placeholder_pending_slam_map"):
                errors.append(f"uncalibrated_item_pose:{item.get('id', 'unknown')}")
    if model_path is None or not Path(model_path).is_file():
        errors.append("model_path_missing_or_not_found")
    elif not vision_ready:
        errors.append("vision_backend_not_ready")
    if not class_names:
        errors.append("class_names_missing")
    nbv_cfg = algorithm.get("nbv") if isinstance(algorithm, dict) else None
    fusion_cfg = algorithm.get("fusion") if isinstance(algorithm, dict) else None
    if not isinstance(nbv_cfg, dict) or not nbv_cfg or not str(nbv_cfg.get("provenance") or "").strip():
        errors.append("algorithm_nbv_missing_or_no_provenance")
    if not isinstance(fusion_cfg, dict) or not fusion_cfg or not str(fusion_cfg.get("provenance") or "").strip():
        errors.append("algorithm_fusion_missing_or_no_provenance")
    if pose is None:
        errors.append("sensor_pose_missing")
    if scan is None:
        errors.append("sensor_scan_missing")
    if rgbd is None or getattr(rgbd, "rgb", None) is None:
        errors.append("sensor_rgb_missing")
    elif getattr(rgbd, "depth", None) is None:
        errors.append("sensor_depth_missing")
    return errors


def run_agent(claw: Ros2RobotClaw, args: argparse.Namespace) -> int:
    _wait_for_sensors(claw.transport, args.wait_s)
    checklist_path = Path(args.checklist)
    checklist: List[dict] = []
    if checklist_path.is_file():
        loaded = yaml.safe_load(checklist_path.read_text(encoding="utf-8"))
        if isinstance(loaded, list):
            checklist = loaded
    if args.item_id:
        checklist = [item for item in checklist if item.get("id") == args.item_id]

    class_names = [c.strip() for c in args.class_names.split(",") if c.strip()] or None
    algorithm = load_algorithm_config(getattr(args, "algorithm_config", None))
    rgbd = claw.transport.get_latest_rgbd()
    preflight_errors = validate_agent_preflight(
        map_path=args.map_path,
        checklist_path=checklist_path,
        checklist_items=checklist,
        model_path=args.model_path,
        class_names=class_names,
        vision_ready=claw.vision_backend.is_ready(),
        algorithm=algorithm,
        pose=claw.transport.get_latest_pose(),
        scan=claw.transport.get_latest_scan_sectors(),
        rgbd=rgbd,
    )
    if preflight_errors:
        print("[Preflight] FAIL: " + "; ".join(preflight_errors), file=sys.stderr)
        return 2

    if args.item_id:
        claw.set_active_item(args.item_id)
    agent_profile = {
        **claw.profile,
        "inspection_strategy": args.strategy,
        "algorithm": algorithm,
    }
    records = EvidenceAgent(claw, agent_profile, checklist).run()
    print(f"[Agent] 完成 {len(records)} 项巡检：")
    for rec in records:
        print(" ", json.dumps(asdict(rec), ensure_ascii=False))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile",
        type=Path,
        default=WORKSPACE_ROOT / "profiles/wheeltec_s100_plus.yaml",
        help="Capability Profile YAML 路径",
    )
    parser.add_argument("--mode", choices=["smoke", "agent"], default="smoke")
    parser.add_argument("--wait-s", type=float, default=5.0, help="等待传感器首帧超时 (s)")
    parser.add_argument("--nav-goal", type=float, nargs=3, metavar=("X", "Y", "YAW"))
    parser.add_argument("--nav-fast", action="store_true", help="smoke 模式下使用 FAST 导航")
    parser.add_argument("--target", default="front_door", help="smoke 模式 observe 目标名")
    parser.add_argument("--model-path", type=Path, default=None, help="端侧 .rknn 或 .onnx 模型路径")
    parser.add_argument("--class-names", default="", help="逗号分隔的模型类别列表")
    parser.add_argument("--conf-threshold", type=float, default=0.50, help="端侧 YOLO 检测置信度阈值")
    parser.add_argument(
        "--checklist",
        type=Path,
        default=WORKSPACE_ROOT / "data/checklist_dorm.yaml",
        help="agent 模式真实地图巡检清单 YAML",
    )
    parser.add_argument(
        "--algorithm-config",
        type=Path,
        default=WORKSPACE_ROOT / "config/s100_plus_algorithm.yaml",
        help="agent 模式算法配置 YAML（nbv / fusion 方案与溯源）",
    )
    parser.add_argument("--item-id", default=None, help="agent 模式仅运行指定巡检项 (如 A1/T1)")
    parser.add_argument(
        "--strategy",
        choices=["evidence", "belief_pomdp", "fixed_glance"],
        default="evidence",
        help="agent 模式决策策略",
    )
    parser.add_argument(
        "--voice-port",
        choices=["none", "local_ipc"],
        default="none",
        help="接入单主控本机语音 IPC（需已运行 evibot-voice.service）",
    )
    parser.add_argument(
        "--voice-question",
        default=None,
        help="可选覆盖语音播报问题（如对齐预缓存固定音频：您好，请问需要帮助吗？请在提示音后回答。）",
    )
    parser.add_argument("--voice-timeout-s", type=float, default=30.0, help="主动语音问询总超时预算 (s)")
    parser.add_argument(
        "--iot-scenario",
        choices=["none", "normal", "abnormal", "stale", "missing", "future"],
        default="none",
        help="注入带 simulated 标记的模拟 IoT 测试场景",
    )
    parser.add_argument("--iot-device-id", default="iot_smart_plug_power", help="模拟 IoT 设备 ID")
    parser.add_argument("--iot-metric", default="watt", help="模拟 IoT 指标名")
    parser.add_argument("--iot-value", type=float, default=None, help="覆盖模拟 IoT 数值")
    parser.add_argument("--evidence-log", type=Path, default=None, help="证据落盘 JSONL 路径")
    parser.add_argument("--capture-dir", type=Path, default=None, help="实际取证 RGB/Depth 图片保存目录")
    parser.add_argument("--map-path", type=Path, default=None, help="当前使用的真实地图 YAML 路径（写入溯源记录）")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if not ROS2_AVAILABLE:
        print("[Error] 当前环境未检测到 rclpy，请在 Ubuntu 22.04 + `source /opt/ros/humble/setup.bash` 下运行。", file=sys.stderr)
        return 1

    profile = load_capability_profile(args.profile)
    limits = extract_safety_limits(profile)
    transport = RclpyNav2Transport(
        topics=limits.ros2_topics,
        self_filter_radius_m=limits.lidar_self_filter_radius_m,
    )
    if not transport.connect(wait_server_s=5.0):
        print("[Error] RclpyNav2Transport 连接失败。", file=sys.stderr)
        return 1

    class_names = [c.strip() for c in args.class_names.split(",") if c.strip()] or None
    vision = RknnVisionBackend(
        model_path=args.model_path,
        conf_threshold=args.conf_threshold,
        class_names=class_names,
    )
    if args.model_path is not None:
        ok = vision.initialize()
        print(f"[Vision] model={args.model_path}, conf={args.conf_threshold}, init={ok}, error={vision.last_error}")

    audio_backend = None
    if args.voice_port == "local_ipc":
        audio_backend = VoiceInquiryAudioBackend(
            LocalVoiceInquiryPort(),
            prompt_override=args.voice_question,
            min_timeout_s=args.voice_timeout_s,
        )
        print(f"[Voice] port=local_ipc, ready={audio_backend.is_ready()}")

    iot_backend = build_simulated_iot_backend(
        args.iot_scenario,
        device_id=args.iot_device_id,
        metric=args.iot_metric,
        value_override=args.iot_value,
    )
    if iot_backend is not None:
        print(f"[IoT] simulated_scenario={args.iot_scenario}, device={args.iot_device_id}:{args.iot_metric}")

    provenance = {
        "mode": args.mode,
        "strategy": args.strategy if args.mode == "agent" else "smoke",
        "profile_path": str(args.profile),
        "profile_sha256": _compute_file_sha256(args.profile),
        "map_path": str(args.map_path) if args.map_path is not None else None,
        "map_sha256": _compute_file_sha256(args.map_path),
        "checklist_path": str(args.checklist) if args.mode == "agent" else None,
        "checklist_sha256": _compute_file_sha256(args.checklist) if args.mode == "agent" else None,
        "algorithm_config_path": str(args.algorithm_config) if args.mode == "agent" else None,
        "algorithm_config_sha256": _compute_file_sha256(args.algorithm_config) if args.mode == "agent" else None,
        "voice_port": args.voice_port,
        "iot_source": f"simulated:{args.iot_scenario}" if args.iot_scenario != "none" else "unconfigured",
    }
    claw = Ros2RobotClaw(
        profile=profile,
        transport=transport,
        vision_backend=vision,
        audio_backend=audio_backend,
        iot_backend=iot_backend,
        evidence_log_path=args.evidence_log,
        capture_dir=args.capture_dir,
        provenance=provenance,
    )
    try:
        if args.mode == "agent":
            return run_agent(claw, args)
        return run_smoke(claw, args)
    finally:
        claw.close()


if __name__ == "__main__":
    raise SystemExit(main())
