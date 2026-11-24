#!/usr/bin/env python3
"""
EviBot 分组 RGB-D 原始数据集与现场样本采集工具（用于 S100 Plus / Astra S）。

功能：
1. 订阅 ROS 2 `/camera/color/image_raw` 与 `/camera/depth/image_raw`（`depth_align=true`），
   以及当前 `/odom_combined` 与 `/scan` 扇区；
2. 强制跳过时间戳未更新的重复缓存帧，并校验 RGB-D 时差 (`<= max_rgbd_skew_s`) 与对齐 `frame_id`；
3. 按 `group/target/condition` 分组保存真实 RGB PNG、16-bit 深度 PNG (`_depth_mm.png`) 及 `manifest.jsonl` 元数据，
   确保训练/验证/测试划分时同一组/相近连续帧不会跨集泄漏。
"""

import argparse
from dataclasses import asdict
import json
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Optional

WORKSPACE_ROOT = Path(__file__).resolve().parents[1]
if str(WORKSPACE_ROOT) not in sys.path:
    sys.path.insert(0, str(WORKSPACE_ROOT))

from src.robotclaw.backends import DepthSafetyEstimator
from src.robotclaw.profile_loader import extract_safety_limits, load_capability_profile
from src.robotclaw.ros2_claw import _compute_file_sha256, _encode_rgb_png_bytes, _resolve_git_commit, _write_depth_capture
from src.robotclaw.ros2_transport import ROS2_AVAILABLE, RclpyNav2Transport


def save_grouped_rgbd_sample(
    out_dir: Path,
    frame: Any,
    *,
    scene: str,
    target: str,
    condition: str,
    group: str,
    seq: int,
    depth_estimator: DepthSafetyEstimator,
    pose: Any = None,
    scan_sectors: Optional[Dict[str, float]] = None,
    profile_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """保存单组已校验的 RGB-D 图片与可追溯元数据。"""
    group_dir = out_dir / f"{group}_{target}_{condition}"
    group_dir.mkdir(parents=True, exist_ok=True)
    ts_str = time.strftime("%Y%m%d_%H%M%S", time.localtime(frame.timestamp_s))
    capture_id = f"{group}_{target}_{condition}_{ts_str}_{seq:04d}"
    stem = group_dir / capture_id

    png_bytes = _encode_rgb_png_bytes(frame.rgb)
    if png_bytes is None:
        raise ValueError("RGB 帧编码 PNG 失败")
    rgb_path = Path(f"{stem}_rgb.png")
    rgb_path.write_bytes(png_bytes)

    depth_path_str = _write_depth_capture(frame.depth, stem)
    assessment = depth_estimator.assess(frame.depth) if frame.depth is not None else None
    skew_s = (
        round(float(frame.timestamp_s - frame.depth_timestamp_s), 6)
        if frame.depth_timestamp_s is not None
        else None
    )
    record: Dict[str, Any] = {
        "capture_id": capture_id,
        "group": group,
        "scene": scene,
        "target": target,
        "condition": condition,
        "timestamp_s": float(frame.timestamp_s),
        "depth_timestamp_s": float(frame.depth_timestamp_s) if frame.depth_timestamp_s is not None else None,
        "rgbd_skew_s": skew_s,
        "rgb_frame_id": frame.frame_id,
        "depth_frame_id": getattr(frame, "depth_frame_id", None),
        "depth_aligned": bool(frame.frame_id and getattr(frame, "depth_frame_id", None) == frame.frame_id),
        "rgb_path": str(rgb_path),
        "depth_path": depth_path_str,
        "depth_min_m": assessment.min_distance_m if assessment is not None else None,
        "depth_valid_ratio": round(float(assessment.valid_ratio), 4) if assessment is not None else None,
        "depth_occlusion": round(float(assessment.estimated_occlusion), 4) if assessment is not None else None,
        "pose": asdict(pose) if pose is not None else None,
        "scan_sectors": scan_sectors,
        "git_commit": _resolve_git_commit(),
        "profile_path": str(profile_path) if profile_path is not None else None,
        "profile_sha256": _compute_file_sha256(profile_path),
    }
    manifest_path = out_dir / "manifest.jsonl"
    with manifest_path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(record, ensure_ascii=False, allow_nan=False) + "\n")
    return record


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--profile",
        type=Path,
        default=WORKSPACE_ROOT / "profiles/wheeltec_s100_plus.yaml",
    )
    parser.add_argument("--out-dir", type=Path, default=WORKSPACE_ROOT / "results/rgbd_captures")
    parser.add_argument("--scene", required=True, help="场景名，如 dorm_floor / dorm_desk")
    parser.add_argument("--target", required=True, help="靶标 target_id，如 fallen_cup / floor_obstacles")
    parser.add_argument("--condition", choices=["normal", "abnormal", "occluded"], required=True)
    parser.add_argument("--group", required=True, help="采集布置/批次编号，如 g01（用于按组划分数据集）")
    parser.add_argument("--count", type=int, default=5, help="本组采集帧数")
    parser.add_argument("--interval-s", type=float, default=1.0, help="相邻采样间隔 (s)")
    parser.add_argument("--max-skew-s", type=float, default=0.5, help="允许最大 RGB-D 时间差 (s)")
    parser.add_argument("--wait-s", type=float, default=6.0, help="等待首帧超时 (s)")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not ROS2_AVAILABLE:
        print("[Error] 未检测到 rclpy，请在车机 Ubuntu 22.04 ROS 2 Humble 环境下运行。", file=sys.stderr)
        return 1

    profile = load_capability_profile(args.profile)
    limits = extract_safety_limits(profile)
    depth_align_required = bool((profile.get("camera") or {}).get("depth_align_required", False))
    transport = RclpyNav2Transport(
        topics=limits.ros2_topics,
        self_filter_radius_m=limits.lidar_self_filter_radius_m,
        max_rgbd_skew_s=args.max_skew_s,
    )
    if not transport.connect(wait_server_s=1.0):
        print("[Error] RclpyNav2Transport 连接失败。", file=sys.stderr)
        return 1

    estimator = DepthSafetyEstimator(
        min_range_m=limits.camera_min_range_m,
        max_range_m=limits.camera_max_range_m,
    )
    saved = 0
    last_ts = -1.0
    try:
        deadline = time.monotonic() + max(0.5, args.wait_s)
        while saved < args.count:
            frame = transport.get_latest_rgbd()
            if frame is None or frame.timestamp_s <= last_ts or frame.depth is None:
                if time.monotonic() >= deadline:
                    print(f"[Error] 超时未获取有效对齐新帧（已保存 {saved}/{args.count}）。", file=sys.stderr)
                    return 2
                time.sleep(0.05)
                continue

            if depth_align_required and frame.depth_frame_id and frame.frame_id and frame.depth_frame_id != frame.frame_id:
                print(
                    f"[Warn] 跳过未对齐帧 rgb={frame.frame_id} vs depth={frame.depth_frame_id}",
                    file=sys.stderr,
                )
                last_ts = frame.timestamp_s
                time.sleep(0.1)
                continue

            saved += 1
            last_ts = frame.timestamp_s
            rec = save_grouped_rgbd_sample(
                args.out_dir,
                frame,
                scene=args.scene,
                target=args.target,
                condition=args.condition,
                group=args.group,
                seq=saved,
                depth_estimator=estimator,
                pose=transport.get_latest_pose(),
                scan_sectors=transport.get_latest_scan_sectors(),
                profile_path=args.profile,
            )
            print(
                f"[{saved}/{args.count}] {rec['capture_id']} skew={rec['rgbd_skew_s']}s "
                f"min_d={rec['depth_min_m']} -> {rec['rgb_path']}"
            )
            if saved < args.count:
                time.sleep(max(0.1, args.interval_s))
                deadline = time.monotonic() + max(2.0, args.wait_s)
        return 0
    finally:
        transport.close()


if __name__ == "__main__":
    raise SystemExit(main())
