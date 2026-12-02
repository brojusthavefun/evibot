"""tests/test_depth_obstacle_scan.py - 3D 深度障碍投影节点单元测试（含纯数学几何与真实深度样本验证）。"""

from pathlib import Path
import sys

import numpy as np

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

from depth_obstacle_scan import DepthObstacleConfig, compute_depth_obstacle_scan  # noqa: E402

FX = FY = 570.3422
CX, CY = 319.5, 239.5
CFG = DepthObstacleConfig()


def _flat_floor_depth(h: int = 480, w: int = 640, cam_h: float = 0.2144) -> np.ndarray:
    """构造无障碍平坦地面深度图（mm，uint16）：下半幅满足 z_base = 0，上半幅远墙 2.8m。"""
    arr = np.zeros((h, w), dtype=np.uint16)
    ys = np.arange(h, dtype=np.float32)
    # 远景背景墙 2.8m (> max_range_m=1.85m)
    arr[:240, :] = 2800
    for v in range(255, h):
        y_cam_norm = (v - CY) / FY
        d = cam_h / y_cam_norm
        if 0.45 <= d <= 2.8:
            arr[v, :] = int(round(d * 1000.0))
        elif d > 2.8:
            arr[v, :] = 2800
    return arr


def _project_box(
    arr: np.ndarray,
    *,
    x_center: float,
    y_center: float,
    half_width: float,
    z_min: float,
    z_max: float,
    cam_h: float = 0.2144,
    cam_x: float = 0.0375,
) -> None:
    d = x_center - cam_x
    u_min = int(round(CX - (y_center + half_width) * FX / d))
    u_max = int(round(CX - (y_center - half_width) * FX / d))
    v_top = int(round(CY + (cam_h - z_max) * FY / d))
    v_bot = int(round(CY + (cam_h - z_min) * FY / d))
    u0, u1 = max(0, u_min), min(arr.shape[1] - 1, u_max)
    v0, v1 = max(0, v_top), min(arr.shape[0] - 1, v_bot)
    if u1 >= u0 and v1 >= v0:
        arr[v0:v1 + 1, u0:u1 + 1] = int(round(d * 1000.0))


def test_clear_floor_produces_zero_false_obstacles_and_clears_via_inf():
    arr = _flat_floor_depth()
    ranges = compute_depth_obstacle_scan(arr, fx=FX, fy=FY, cx=CX, cy=CY, config=CFG)
    assert ranges.shape == (CFG.num_bins,)
    assert not np.any(np.isfinite(ranges)), f"空地面不应误标障碍: {ranges[np.isfinite(ranges)]}"
    assert np.all(np.isinf(ranges)), "已知远墙/地面净空箱应输出 +inf 供 raytrace 清理"


def test_detects_random_obstacle_sizes_cup_slipper_and_overhang():
    # 1) 8cm 高小纸杯放正前方 1.10m
    arr_cup = _flat_floor_depth()
    _project_box(arr_cup, x_center=1.10, y_center=0.0, half_width=0.045, z_min=0.0, z_max=0.085)
    r_cup = compute_depth_obstacle_scan(arr_cup, fx=FX, fy=FY, cx=CX, cy=CY, config=CFG)
    mid = CFG.num_bins // 2
    assert np.isfinite(r_cup[mid]) and 1.00 <= r_cup[mid] <= 1.20
    # 两侧未放障碍处仍为 +inf 清空
    assert np.isinf(r_cup[5]) and np.isinf(r_cup[-6])

    # 2) 5.5cm 矮拖鞋放偏左 0.85m
    arr_slip = _flat_floor_depth()
    _project_box(arr_slip, x_center=0.85, y_center=0.22, half_width=0.06, z_min=0.0, z_max=0.055)
    r_slip = compute_depth_obstacle_scan(arr_slip, fx=FX, fy=FY, cx=CX, cy=CY, config=CFG)
    finite_idx = np.where(np.isfinite(r_slip))[0]
    assert finite_idx.size >= 1
    assert np.all(finite_idx > mid), "偏左(y>0)障碍应落在正角侧分箱"
    assert 0.80 <= float(np.min(r_slip[finite_idx])) <= 0.95

    # 3) 离地 0.35m~0.55m 悬空桌角/椅背（单线雷达 0.146m 完全打不到）
    arr_overhang = _flat_floor_depth()
    _project_box(arr_overhang, x_center=1.30, y_center=-0.10, half_width=0.12, z_min=0.35, z_max=0.55)
    r_over = compute_depth_obstacle_scan(arr_overhang, fx=FX, fy=FY, cx=CX, cy=CY, config=CFG)
    finite_over = r_over[np.isfinite(r_over)]
    assert finite_over.size >= 2 and 1.20 <= float(np.min(finite_over)) <= 1.40


def test_ignores_high_overhang_above_robot_and_single_speckle():
    arr = _flat_floor_depth()
    # 高于机身(0.75m~0.95m)的悬挂物不标障（1.6m处落在图像顶部有效行内）
    _project_box(arr, x_center=1.60, y_center=0.0, half_width=0.20, z_min=0.75, z_max=0.95)
    # 单个孤立飞点噪声不标障
    arr[200, 320] = 900
    ranges = compute_depth_obstacle_scan(arr, fx=FX, fy=FY, cx=CX, cy=CY, config=CFG)
    assert not np.any(np.isfinite(ranges))


def test_all_zero_blind_frame_emits_nan_without_clearing():
    blind = np.zeros((480, 640), dtype=np.uint16)
    ranges = compute_depth_obstacle_scan(blind, fx=FX, fy=FY, cx=CX, cy=CY, config=CFG)
    assert np.all(np.isnan(ranges)), "全零盲区必须输出 NaN（既不误标也不擦除近距已见障碍）"


def test_real_astra_capture_cup_detected_when_present():
    sample = REPO_ROOT / "results/rgbd_captures/g05_fallen_cup_abnormal/g05_fallen_cup_abnormal_20261125_224005_0001_depth_mm.png"
    if not sample.is_file():
        return
    from PIL import Image

    arr = np.array(Image.open(sample), dtype=np.uint16)
    ranges = compute_depth_obstacle_scan(arr, fx=FX, fy=FY, cx=CX, cy=CY, config=CFG)
    assert np.any(np.isfinite(ranges)), "真实倒杯深度图应产生有效避障扫描点"
