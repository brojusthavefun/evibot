#!/usr/bin/env python3
"""
EviBot 统一任务控制后端常驻进程（G4 / G5）。

提供非阻塞 HTTP/JSON 控制面（start / stop / reset / preflight / status / reports / health）：
- 真机模式：连接 ROS 2 Humble + Nav2 + RK3588 NPU + M260C 本地语音 IPC
- `--fake` 离线模式：在无 ROS 2 宿主机上使用 `FakeRos2Transport` 验证完整启动/急停/复位/报告流程
"""

import argparse
from pathlib import Path
import signal
import sys
import threading
import time
from typing import List, Optional

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from src.control import (
    InspectionHttpServer,
    TaskConfig,
    TaskController,
    build_simulated_iot_backend,
    parse_item_ids,
)
from src.robotclaw.backends import RgbdFrame, VisionOutput
from src.robotclaw.interface import DetectionItem, Pose2D
from src.robotclaw.profile_loader import extract_safety_limits, load_capability_profile
from src.robotclaw.rknn_vision import RknnVisionBackend
from src.robotclaw.ros2_claw import Ros2RobotClaw, VoiceInquiryAudioBackend
from src.robotclaw.ros2_transport import FakeRos2Transport, ROS2_AVAILABLE, RclpyNav2Transport
from src.robotclaw.voice_inquiry_ipc import LocalVoiceInquiryPort


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="0.0.0.0", help="HTTP 服务监听地址")
    parser.add_argument("--port", type=int, default=8088, help="HTTP 服务监听端口")
    parser.add_argument(
        "--profile",
        type=Path,
        default=WORKSPACE_ROOT / "profiles/wheeltec_s100_plus.yaml",
        help="Capability Profile YAML 路径",
    )
    parser.add_argument(
        "--map-path",
        type=Path,
        default=WORKSPACE_ROOT / "maps/dorm_map.yaml",
        help="当前真实地图 YAML 路径",
    )
    parser.add_argument(
        "--checklist",
        type=Path,
        default=WORKSPACE_ROOT / "data/checklist_dorm.yaml",
        help="默认巡检清单 YAML 路径",
    )
    parser.add_argument(
        "--algorithm-config",
        type=Path,
        default=WORKSPACE_ROOT / "config/s100_plus_algorithm.yaml",
        help="算法配置 YAML 路径",
    )
    parser.add_argument("--model-path", type=Path, default=None, help="端侧 .rknn / .onnx 模型路径")
    parser.add_argument("--class-names", default="", help="逗号分隔模型类别列表")
    parser.add_argument("--conf-threshold", type=float, default=0.45, help="YOLO 置信度阈值")
    parser.add_argument(
        "--strategy",
        choices=["evidence", "belief_pomdp", "fixed_glance"],
        default="evidence",
        help="默认决策策略",
    )
    parser.add_argument("--item-id", default=None, help="默认巡检项 ID（单个或逗号分隔）")
    parser.add_argument("--voice-port", choices=["none", "local_ipc"], default="none")
    parser.add_argument(
        "--voice-question",
        default=None,
        help="可选覆盖实际播报的问句（须是语音控制器已缓存音频对应的问句）；缺省播报缓存问句「您好，请问需要帮助吗？」",
    )
    parser.add_argument("--voice-timeout-s", type=float, default=30.0)
    parser.add_argument(
        "--iot-scenario",
        choices=["none", "normal", "abnormal", "stale", "missing", "future"],
        default="none",
    )
    parser.add_argument("--iot-device-id", default="iot_smart_plug_power")
    parser.add_argument("--iot-metric", default="watt")
    parser.add_argument("--iot-value", type=float, default=None)
    parser.add_argument("--output-dir", type=Path, default=WORKSPACE_ROOT / "results/runs")
    parser.add_argument("--wait-s", type=float, default=2.0, help="启动等待传感器超时 (s)")
    parser.add_argument("--fake", action="store_true", help="使用 FakeRos2Transport（宿主机离线演示/测试）")
    parser.add_argument(
        "--no-edge-recenter",
        action="store_true",
        help="关闭“检测框贴边 → 按水平 FOV 差速原地转向对中重拍”（默认按 Profile 开启，fixed_glance 自动关闭）",
    )
    return parser


def _build_fake_claw(args: argparse.Namespace, profile: dict, class_names: List[str]) -> Ros2RobotClaw:
    now = time.time()
    frame = RgbdFrame(
        rgb=[[[120, 120, 120] for _ in range(16)] for _ in range(16)],
        depth=[[1.2 for _ in range(16)] for _ in range(16)],
        width=16,
        height=16,
        timestamp_s=now,
        frame_id="camera_color_optical_frame",
        depth_timestamp_s=now,
        depth_frame_id="camera_color_optical_frame",
    )
    transport = FakeRos2Transport(
        ready=True,
        initial_pose=Pose2D(0.0, 0.0, 0.0),
        scan_sectors={"front_min_m": 2.0, "left_min_m": 1.5, "right_min_m": 1.5},
        scan_timestamp_s=now,
        rgbd_frame=frame,
        battery_voltage=23.5,
    )

    def _fake_nav(_pose: Pose2D, _timeout_s: float):
        time.sleep(0.15)
        now_tick = time.time()
        frame.timestamp_s = now_tick
        frame.depth_timestamp_s = now_tick
        transport.scan_timestamp_s = now_tick
        return True, None

    def _live_rgbd():
        now_tick = time.time()
        frame.timestamp_s = now_tick
        frame.depth_timestamp_s = now_tick
        transport.scan_timestamp_s = now_tick
        return frame

    transport.get_latest_rgbd = _live_rgbd
    transport.nav_handler = _fake_nav
    target_labels = {
        "floor_obstacles_clear": "floor_obstacles_clear",
        "cup_dry_or_spill": "cup_dry",
        "power_strip_or_kettle": "power_off",
        "person_lying": "person_lying",
        "corridor_passage_clear": "corridor_passage_clear",
    }
    vision = RknnVisionBackend(
        model_path=args.model_path,
        conf_threshold=args.conf_threshold,
        class_names=class_names or None,
        inference_fn=lambda rgb, depth, target: VisionOutput(
            detections=[
                DetectionItem(
                    target_labels.get(target or "", "floor_obstacles_clear"),
                    0.90,
                    [0.2, 0.2, 0.8, 0.8],
                    depth=1.2,
                )
            ],
            scene_graph={"target": target, "status": "clear"},
            occlusion=0.05,
            is_valid=True,
        ),
    )
    return Ros2RobotClaw(
        profile=profile,
        transport=transport,
        vision_backend=vision,
        iot_backend=build_simulated_iot_backend(
            args.iot_scenario,
            device_id=args.iot_device_id,
            metric=args.iot_metric,
            value_override=args.iot_value,
        ),
        clock_fn=time.time,
        sleep_fn=time.sleep,
    )


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    profile = load_capability_profile(args.profile)
    class_names = [c.strip() for c in args.class_names.split(",") if c.strip()]

    if args.fake:
        claw = _build_fake_claw(args, profile, class_names)
    else:
        if not ROS2_AVAILABLE:
            print(
                "[Error] 当前环境未检测到 rclpy，请先 `source /opt/ros/humble/setup.bash` 或传入 `--fake`。",
                file=sys.stderr,
            )
            return 1
        limits = extract_safety_limits(profile)
        transport = RclpyNav2Transport(
            topics=limits.ros2_topics,
            self_filter_radius_m=limits.lidar_self_filter_radius_m,
        )
        if not transport.connect(wait_server_s=5.0):
            print("[Error] RclpyNav2Transport 连接失败。", file=sys.stderr)
            return 1

        vision = RknnVisionBackend(
            model_path=args.model_path,
            conf_threshold=args.conf_threshold,
            class_names=class_names or None,
        )
        if args.model_path is not None:
            ok = vision.initialize()
            print(f"[Vision] model={args.model_path}, conf={args.conf_threshold}, init={ok}, err={vision.last_error}")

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
        claw = Ros2RobotClaw(
            profile=profile,
            transport=transport,
            vision_backend=vision,
            audio_backend=audio_backend,
            iot_backend=iot_backend,
            edge_recenter=False if args.no_edge_recenter else None,
        )

    config = TaskConfig(
        workspace_root=WORKSPACE_ROOT,
        profile_path=args.profile,
        map_path=args.map_path,
        checklist_path=args.checklist,
        algorithm_config_path=args.algorithm_config,
        model_path=args.model_path,
        class_names=class_names,
        conf_threshold=args.conf_threshold,
        strategy=args.strategy,
        item_ids=parse_item_ids(args.item_id),
        voice_port=args.voice_port,
        voice_question=args.voice_question,
        voice_timeout_s=args.voice_timeout_s,
        iot_scenario=args.iot_scenario,
        iot_device_id=args.iot_device_id,
        iot_metric=args.iot_metric,
        iot_value=args.iot_value,
        output_dir=args.output_dir,
        wait_s=args.wait_s,
    )
    controller = TaskController(claw, config)
    server = InspectionHttpServer((args.host, args.port), controller)

    stop_once = threading.Event()

    def _shutdown_handler(signum, _frame):
        if not stop_once.is_set():
            stop_once.set()
            controller.stop(reason=f"signal:{signum}")
            threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGINT, _shutdown_handler)
    signal.signal(signal.SIGTERM, _shutdown_handler)

    actual_host, actual_port = server.server_address
    print(f"[ControlServer] listening on http://{actual_host}:{actual_port} (fake={args.fake})")
    try:
        server.serve_forever()
    finally:
        controller.stop(reason="server_shutdown")
        server.server_close()
        claw.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
