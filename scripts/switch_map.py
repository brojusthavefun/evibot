#!/usr/bin/env python3
"""
EviBot 决赛赛场一键切图与清单切换工具（dorm / venue / custom / status / reset）。

用途：
1. 在写入 systemd user drop-in 前先校验地图 YAML 与关联 `.pgm/.png` 图像存在性、
   巡检清单 YAML 合法性及 `coord_status` 是否已完成 AMCL 标定（防止预检拒发车）；
2. 原子写入 `~/.config/systemd/user/evibot-bringup.service.d/50-active-map.conf` 与
   `evibot-demo.service.d/50-active-map.conf`，确保带电自启与重启后地图/清单一致；
3. 可选 `--restart` 按 `stop demo -> restart bringup -> start demo` 安全顺序生效，
   并提示刷新 `scripts/freeze_manifest.py` 哈希与核对 AMCL `(0, 0, 0)` 原点。
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Dict, List, Optional, Tuple

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
DROPIN_NAME = "50-active-map.conf"
BRINGUP_UNIT = "evibot-bringup.service"
DEMO_UNIT = "evibot-demo.service"
UNCONFIGURED_COORD_STATUSES = ("", "placeholder", "placeholder_pending_slam_map")

PRESETS: Dict[str, Tuple[str, str]] = {
    "dorm": ("maps/dorm_map.yaml", "data/checklist_dorm.yaml"),
    "venue": ("maps/venue_map.yaml", "data/checklist_venue.yaml"),
}


@dataclass(frozen=True)
class ValidationReport:
    map_path: Path
    map_image_path: Path
    checklist_path: Path
    item_count: int
    uncalibrated_ids: Tuple[str, ...]
    map_sha256: str
    checklist_sha256: str


def _repo_root() -> Path:
    env_repo = os.environ.get("EVIBOT_REPO", "").strip()
    return Path(env_repo).resolve() if env_repo else REPO_ROOT


def _systemd_user_dir() -> Path:
    xdg = os.environ.get("XDG_CONFIG_HOME", "").strip()
    base = Path(xdg) if xdg else (Path.home() / ".config")
    return base / "systemd/user"


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _resolve_repo_path(raw: str, repo_root: Path) -> Path:
    p = Path(raw)
    if p.is_absolute():
        return p.resolve()
    return (repo_root / p).resolve()


def validate_map_and_checklist(
    map_path: Path,
    checklist_path: Path,
) -> ValidationReport:
    """严格校验地图 YAML、地图栅格文件、清单结构与 coord_status 标定状态。"""
    if not map_path.is_file():
        raise FileNotFoundError(f"地图配置文件不存在：{map_path}")
    try:
        map_data = yaml.safe_load(map_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"地图 YAML 解析失败：{exc}") from exc
    if not isinstance(map_data, dict):
        raise ValueError(f"地图 YAML 必须为字典结构：{map_path}")

    raw_image = str(map_data.get("image") or "").strip()
    if not raw_image:
        raise ValueError(f"地图 YAML 缺少 `image` 字段：{map_path}")
    image_path = Path(raw_image)
    if not image_path.is_absolute():
        image_path = (map_path.parent / image_path).resolve()
    if not image_path.is_file():
        raise FileNotFoundError(f"地图栅格图像不存在：{image_path}（来自 {map_path}）")

    if "resolution" not in map_data or "origin" not in map_data:
        raise ValueError(f"地图 YAML 缺少 `resolution` 或 `origin` 字段：{map_path}")

    if not checklist_path.is_file():
        raise FileNotFoundError(f"巡检清单文件不存在：{checklist_path}")
    if checklist_path.name == "checklist_12.yaml":
        raise ValueError("禁止在真机上切换至 Gazebo 仿真清单 checklist_12.yaml")
    try:
        items = yaml.safe_load(checklist_path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ValueError(f"巡检清单 YAML 解析失败：{exc}") from exc
    if not isinstance(items, list) or not items:
        raise ValueError(f"巡检清单必须为非空列表：{checklist_path}")

    uncalibrated: List[str] = []
    for idx, item in enumerate(items):
        if not isinstance(item, dict):
            raise ValueError(f"巡检清单第 {idx + 1} 项格式非法")
        item_id = str(item.get("id") or "").strip()
        target_id = str(item.get("target_id") or "").strip()
        if not item_id or not target_id:
            raise ValueError(f"巡检清单第 {idx + 1} 项缺少 id 或 target_id")
        pose = item.get("pose")
        if not isinstance(pose, dict) or any(k not in pose for k in ("x", "y", "theta")):
            raise ValueError(f"巡检项 {item_id} 缺少完整 pose(x, y, theta)")
        for axis in ("x", "y", "theta"):
            float(pose[axis])
        for view in item.get("alt_views") or []:
            vpose = (view or {}).get("pose") if isinstance(view, dict) else None
            if not isinstance(vpose, dict) or any(k not in vpose for k in ("x", "y", "theta")):
                raise ValueError(f"巡检项 {item_id} 存在非法的 alt_views.pose")
        coord_status = str(item.get("coord_status") or "").strip()
        if coord_status in UNCONFIGURED_COORD_STATUSES:
            uncalibrated.append(item_id)

    return ValidationReport(
        map_path=map_path,
        map_image_path=image_path,
        checklist_path=checklist_path,
        item_count=len(items),
        uncalibrated_ids=tuple(uncalibrated),
        map_sha256=_sha256_file(map_path),
        checklist_sha256=_sha256_file(checklist_path),
    )


def render_bringup_dropin(map_path: Path, preset: str) -> str:
    return (
        f"# Managed by scripts/switch_map.py (preset={preset})\n"
        "[Service]\n"
        f'Environment="EVIBOT_MAP_PATH={map_path}"\n'
    )


def render_demo_dropin(map_path: Path, checklist_path: Path, preset: str) -> str:
    return (
        f"# Managed by scripts/switch_map.py (preset={preset})\n"
        "[Service]\n"
        f'Environment="EVIBOT_MAP_PATH={map_path}"\n'
        f'Environment="EVIBOT_CHECKLIST_PATH={checklist_path}"\n'
    )


def _read_dropin_env(dropin_path: Path) -> Dict[str, str]:
    result: Dict[str, str] = {}
    if not dropin_path.is_file():
        return result
    for line in dropin_path.read_text(encoding="utf-8").splitlines():
        m = re.match(r'^\s*Environment\s*=\s*"?([^"\n]+)"?\s*$', line)
        if not m or "=" not in m.group(1):
            continue
        k, v = m.group(1).split("=", 1)
        result[k.strip()] = v.strip().strip('"').strip("'")
    return result


def _run_systemctl(args: List[str], *, dry_run: bool) -> int:
    if dry_run:
        print(f"[dry-run] systemctl --user {' '.join(args)}")
        return 0
    systemctl = shutil.which("systemctl")
    if not systemctl:
        print("[Warn] 当前环境未找到 systemctl（如非车机 Linux，已跳过 daemon-reload/restart）。", file=sys.stderr)
        return 0
    env = dict(os.environ)
    if os.name != "nt" and not env.get("XDG_RUNTIME_DIR") and hasattr(os, "getuid"):
        env["XDG_RUNTIME_DIR"] = f"/run/user/{os.getuid()}"
    proc = subprocess.run([systemctl, "--user", *args], env=env, capture_output=True, text=True)
    if proc.returncode != 0:
        msg = (proc.stderr or proc.stdout or "").strip()
        print(f"[Error] systemctl --user {' '.join(args)} 失败 (rc={proc.returncode}): {msg}", file=sys.stderr)
    return proc.returncode


def _write_text_atomic(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp")
    tmp.write_text(content, encoding="utf-8", newline="\n")
    tmp.replace(path)


def _cmd_status(repo_root: Path, unit_dir: Path) -> int:
    bringup_dropin = unit_dir / f"{BRINGUP_UNIT}.d/{DROPIN_NAME}"
    demo_dropin = unit_dir / f"{DEMO_UNIT}.d/{DROPIN_NAME}"
    bringup_env = _read_dropin_env(bringup_dropin)
    demo_env = _read_dropin_env(demo_dropin)

    default_map = (repo_root / PRESETS["dorm"][0]).resolve()
    default_checklist = (repo_root / PRESETS["dorm"][1]).resolve()

    active_map = Path(demo_env.get("EVIBOT_MAP_PATH") or bringup_env.get("EVIBOT_MAP_PATH") or default_map)
    active_checklist = Path(demo_env.get("EVIBOT_CHECKLIST_PATH") or default_checklist)

    mode = "override(drop-in)" if (bringup_dropin.is_file() or demo_dropin.is_file()) else "default(dorm)"
    print(f"当前配置模式：{mode}")
    print(f"  bringup drop-in : {bringup_dropin} ({'存在' if bringup_dropin.is_file() else '未设置'})")
    print(f"  demo drop-in    : {demo_dropin} ({'存在' if demo_dropin.is_file() else '未设置'})")
    print(f"  生效地图 YAML   : {active_map}")
    print(f"  生效巡检清单    : {active_checklist}")

    if bringup_env.get("EVIBOT_MAP_PATH") and demo_env.get("EVIBOT_MAP_PATH"):
        if Path(bringup_env["EVIBOT_MAP_PATH"]) != Path(demo_env["EVIBOT_MAP_PATH"]):
            print("[WARN] bringup 与 demo 的 EVIBOT_MAP_PATH 不一致！请重新运行 switch_map.py 对齐。", file=sys.stderr)

    try:
        rep = validate_map_and_checklist(active_map, active_checklist)
    except Exception as exc:
        print(f"[WARN] 当前地图/清单校验失败：{exc}", file=sys.stderr)
        return 1

    print(f"  地图栅格图像    : {rep.map_image_path}")
    print(f"  巡检项数量      : {rep.item_count}")
    if rep.uncalibrated_ids:
        print(f"  [WARN] 未标定项 : {','.join(rep.uncalibrated_ids)} (预检将阻断自主发车)")
    else:
        print("  coord_status    : 全部已标定")
    print(f"  地图 SHA256     : {rep.map_sha256[:12]}")
    print(f"  清单 SHA256     : {rep.checklist_sha256[:12]}")
    return 0


def _cmd_reset(unit_dir: Path, *, restart: bool, dry_run: bool) -> int:
    bringup_dropin = unit_dir / f"{BRINGUP_UNIT}.d/{DROPIN_NAME}"
    demo_dropin = unit_dir / f"{DEMO_UNIT}.d/{DROPIN_NAME}"
    for path in (bringup_dropin, demo_dropin):
        if dry_run:
            print(f"[dry-run] remove if exists: {path}")
        elif path.is_file():
            path.unlink()
            print(f"已移除 drop-in：{path}")
        else:
            print(f"未设置（无需移除）：{path}")

    rc = _run_systemctl(["daemon-reload"], dry_run=dry_run)
    if rc != 0:
        return rc
    if restart:
        for cmd in (["stop", DEMO_UNIT], ["restart", BRINGUP_UNIT], ["start", DEMO_UNIT]):
            rc = _run_systemctl(cmd, dry_run=dry_run)
            if rc != 0:
                return rc
    else:
        print(f"已恢复默认宿舍配置（重启服务生效：systemctl --user stop {DEMO_UNIT} && systemctl --user restart {BRINGUP_UNIT} && systemctl --user start {DEMO_UNIT}）。")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "target",
        nargs="?",
        default=None,
        choices=("status", "dorm", "venue", "custom", "reset"),
        help="切换目标预设（status/dorm/venue/custom/reset）；不填且提供 --map/--checklist 时按 custom 处理",
    )
    parser.add_argument("--map", dest="map_path", default=None, help="自定义地图 YAML 路径（相对仓库根或绝对路径）")
    parser.add_argument("--checklist", dest="checklist_path", default=None, help="自定义巡检清单 YAML 路径")
    parser.add_argument(
        "--allow-uncalibrated",
        action="store_true",
        help="允许切换仍含 placeholder coord_status 的清单（仅用于先拉起 Nav2 采坐标，预检仍会阻断发车）",
    )
    parser.add_argument(
        "--restart",
        action="store_true",
        help="切换后依次执行 stop evibot-demo -> restart evibot-bringup -> start evibot-demo 立即生效",
    )
    parser.add_argument("--dry-run", action="store_true", help="仅校验并打印将要写入的 drop-in 内容与命令，不落盘")
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    repo_root = _repo_root()
    unit_dir = _systemd_user_dir()

    target = args.target
    if target is None:
        target = "custom" if (args.map_path or args.checklist_path) else "status"

    if target == "status":
        return _cmd_status(repo_root, unit_dir)
    if target == "reset":
        return _cmd_reset(unit_dir, restart=args.restart, dry_run=args.dry_run)

    if target in PRESETS:
        default_map_rel, default_chk_rel = PRESETS[target]
        raw_map = args.map_path or default_map_rel
        raw_chk = args.checklist_path or default_chk_rel
    else:
        if not args.map_path or not args.checklist_path:
            print("[Error] 使用 custom 模式必须同时指定 --map 与 --checklist。", file=sys.stderr)
            return 2
        raw_map = args.map_path
        raw_chk = args.checklist_path

    map_path = _resolve_repo_path(raw_map, repo_root)
    checklist_path = _resolve_repo_path(raw_chk, repo_root)

    try:
        report = validate_map_and_checklist(map_path, checklist_path)
    except Exception as exc:
        print(f"[Error] 切换前校验失败（未修改任何服务配置）：{exc}", file=sys.stderr)
        return 2

    if report.uncalibrated_ids:
        uncal = ", ".join(report.uncalibrated_ids)
        if not args.allow_uncalibrated:
            print(
                f"[Error] 清单 {report.checklist_path} 仍有未标定条目（coord_status 为 placeholder）：{uncal}。\n"
                "请先将实测 AMCL 位姿填入并将 coord_status 改为 `amcl_calibrated`；\n"
                "若仅需先拉起新地图的 Nav2 以便推车标点，请显式追加 `--allow-uncalibrated`。",
                file=sys.stderr,
            )
            return 2
        print(
            f"[WARN] 清单含未标定条目（{uncal}），已按 --allow-uncalibrated 放行；"
            "标定完成前控制后端预检将继续拒绝发车。",
            file=sys.stderr,
        )

    bringup_dropin = unit_dir / f"{BRINGUP_UNIT}.d/{DROPIN_NAME}"
    demo_dropin = unit_dir / f"{DEMO_UNIT}.d/{DROPIN_NAME}"
    bringup_content = render_bringup_dropin(report.map_path, target)
    demo_content = render_demo_dropin(report.map_path, report.checklist_path, target)

    if args.dry_run:
        print(f"[dry-run] 校验通过：{report.map_path} (img={report.map_image_path.name}) + {report.checklist_path} ({report.item_count} 项)")
        print(f"--- {bringup_dropin} ---\n{bringup_content.strip()}")
        print(f"--- {demo_dropin} ---\n{demo_content.strip()}")
    else:
        _write_text_atomic(bringup_dropin, bringup_content)
        _write_text_atomic(demo_dropin, demo_content)
        print(f"已切换地图配置 [{target}]：")
        print(f"  地图 : {report.map_path} (SHA256={report.map_sha256[:12]})")
        print(f"  清单 : {report.checklist_path} ({report.item_count} 项, SHA256={report.checklist_sha256[:12]})")
        print(f"  已写 : {bringup_dropin}")
        print(f"  已写 : {demo_dropin}")

    rc = _run_systemctl(["daemon-reload"], dry_run=args.dry_run)
    if rc != 0:
        return rc

    if args.restart:
        for cmd in (["stop", DEMO_UNIT], ["restart", BRINGUP_UNIT], ["start", DEMO_UNIT]):
            rc = _run_systemctl(cmd, dry_run=args.dry_run)
            if rc != 0:
                return rc
        print("服务已重启；发车前请核对：(1) 车辆摆在建图原点 (0,0,0)；(2) /api/preflight 全绿；(3) 拔充电器且电压 >= 23.5V。")
    else:
        print(
            "\n下一步使切图生效：\n"
            f"  systemctl --user stop {DEMO_UNIT} && systemctl --user restart {BRINGUP_UNIT} && systemctl --user start {DEMO_UNIT}\n"
            "赛场切图完成后请刷新冻结清单校验：python3 scripts/freeze_manifest.py --tag 20261206 --pip-freeze <pip_freeze_txt>"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
