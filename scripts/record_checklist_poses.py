#!/usr/bin/env python3
"""
EviBot 决赛赛场（12/06）“开车按回车”快速采点标定工具。

用途：
1. 轮询本地控制后端 `/api/status` 的实时 AMCL 位姿与雷达净空，拒绝 `odom` 兜底伪标定；
2. 逐条引导录入清单（如 `data/checklist_venue.yaml`）的 `pose`、`alt_views` 与可选 `home_pose`；
3. 实时提示距墙净空（<0.45 m）与多视角间隔过近（<0.25 m）告警；
4. 标定完成后原子写入 YAML 并将 `coord_status` 置为 `amcl_calibrated`，
   支持 `--apply` 直接调用 `scripts/switch_map.py --restart` 并检查 `/api/preflight`。
"""

from __future__ import annotations

import argparse
import json
import math
import os
from pathlib import Path
import subprocess
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.error import URLError
from urllib.request import Request, urlopen

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
MIN_WALL_CLEARANCE_M = 0.45
MIN_SIDE_CLEARANCE_M = 0.35
MIN_ALT_VIEW_SEPARATION_M = 0.25


def fetch_status_http(base_url: str, timeout_s: float = 3.0) -> Dict[str, Any]:
    url = base_url.rstrip("/") + "/api/status"
    try:
        with urlopen(url, timeout=timeout_s) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (URLError, OSError, ValueError) as exc:
        raise RuntimeError(f"无法读取控制后端状态 {url}：{exc}") from exc


def post_json_http(base_url: str, path: str, payload: Dict[str, Any], timeout_s: float = 5.0) -> Tuple[int, Dict[str, Any]]:
    url = base_url.rstrip("/") + path
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urlopen(req, timeout=timeout_s) as resp:
            return int(resp.status), json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raw = getattr(exc, "read", lambda: b"")()
        code = int(getattr(exc, "code", 500) or 500)
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {"ok": False, "error": str(exc)}
        except ValueError:
            data = {"ok": False, "error": str(exc)}
        return code, data


def extract_amcl_pose(status: Dict[str, Any], *, allow_odom: bool = False) -> Tuple[Dict[str, float], List[str]]:
    """校验当前位姿是否来自 AMCL，并返回圆整后的 `{x, y, theta}` 与安全提示列表。"""
    pose = status.get("pose")
    if not isinstance(pose, dict):
        raise ValueError("当前状态无有效位姿 pose（请等待定位栈就绪）")
    for key in ("x", "y", "theta"):
        val = pose.get(key)
        if not isinstance(val, (int, float)) or isinstance(val, bool) or not math.isfinite(float(val)):
            raise ValueError(f"位姿字段 {key} 无效：{val!r}")

    src = status.get("pose_source")
    if isinstance(src, dict):
        ready = bool(src.get("ready"))
        src_name = str(src.get("source") or "unknown")
        if not allow_odom and (not ready or src_name != "amcl"):
            raise ValueError(f"当前定位来源为 {src_name}（ready={ready}），尚非 AMCL 地图坐标，拒绝录点")

    warnings: List[str] = []
    scan = status.get("scan_sectors") or {}
    front = scan.get("front_min_m")
    left = scan.get("left_min_m")
    right = scan.get("right_min_m")
    if isinstance(front, (int, float)) and front < MIN_WALL_CLEARANCE_M:
        warnings.append(f"前方距障碍仅 {front:.2f} m（建议 >= {MIN_WALL_CLEARANCE_M:.2f} m）")
    for side_name, side_val in (("左侧", left), ("右侧", right)):
        if isinstance(side_val, (int, float)) and side_val < MIN_SIDE_CLEARANCE_M:
            warnings.append(f"{side_name}距障碍仅 {side_val:.2f} m（S100 Plus 转向注意后摆扫墙）")

    rounded = {
        "x": round(float(pose["x"]), 3),
        "y": round(float(pose["y"]), 3),
        "theta": round(float(pose["theta"]), 3),
    }
    return rounded, warnings


def _pose_distance(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    return math.hypot(float(a["x"]) - float(b["x"]), float(a["y"]) - float(b["y"]))


def _write_checklist_atomic(path: Path, items: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    content = yaml.safe_dump(items, allow_unicode=True, sort_keys=False, default_flow_style=False)
    tmp.write_text(content, encoding="utf-8", newline="\n")
    os.replace(tmp, path)


def record_checklist_interactive(
    checklist_path: Path,
    *,
    status_fetcher: Callable[[], Dict[str, Any]],
    input_fn: Callable[[str], str] = input,
    output_fn: Callable[[str], None] = print,
    allow_odom: bool = False,
    item_filter: Optional[List[str]] = None,
    dry_run: bool = False,
) -> Dict[str, Any]:
    """交互式逐项采集 `pose` 与 `alt_views`，全部标定完将 `coord_status` 升为 `amcl_calibrated`。"""
    raw_items = yaml.safe_load(checklist_path.read_text(encoding="utf-8"))
    if not isinstance(raw_items, list):
        raise ValueError(f"巡检清单格式无效（应为 YAML 列表）：{checklist_path}")

    wanted = set(item_filter) if item_filter else None
    updated_ids: List[str] = []
    aborted = False

    for item in raw_items:
        item_id = str(item.get("id") or "")
        if wanted is not None and item_id not in wanted:
            continue
        name = str(item.get("name") or "")
        room = str(item.get("room") or "")
        target_id = str(item.get("target_id") or "")

        output_fn(f"\n=== [{item_id}] {name}（room={room}, target={target_id}） ===")
        item_recorded = False
        while True:
            try:
                st = status_fetcher()
                pose, warns = extract_amcl_pose(st, allow_odom=allow_odom)
                warn_text = (" | ⚠️ " + "；".join(warns)) if warns else ""
                preview = f"({pose['x']:.3f}, {pose['y']:.3f}, {pose['theta']:.3f}){warn_text}"
            except Exception as exc:  # noqa: BLE001
                pose, warns = None, []
                preview = f"[不可用: {exc}]"

            ans = input_fn(
                f"  主视角 [Enter=录入当前 {preview} / s=跳过保留原值 / r=刷新 / q=保存退出]: "
            ).strip().lower()
            if ans == "r":
                continue
            if ans == "q":
                aborted = True
                break
            if ans == "s":
                break
            if ans == "":
                if pose is None:
                    output_fn("  [拒绝录入] 当前尚无可用 AMCL 位姿，请重试或输入 s 跳过。")
                    continue
                item["pose"] = pose
                item_recorded = True
                output_fn(f"  已录入 {item_id} 主视角：{pose}")
                break
            output_fn("  无效输入，请按 Enter、s、r 或 q。")

        if aborted:
            break

        alt_views = item.get("alt_views") or []
        for idx, view in enumerate(alt_views):
            label = str((view or {}).get("label") or f"alt_{idx}")
            while True:
                try:
                    st = status_fetcher()
                    pose, warns = extract_amcl_pose(st, allow_odom=allow_odom)
                    if isinstance(item.get("pose"), dict):
                        dist = _pose_distance(item["pose"], pose)
                        if dist < MIN_ALT_VIEW_SEPARATION_M:
                            warns.append(f"距主视角仅 {dist:.2f} m（小于 {MIN_ALT_VIEW_SEPARATION_M:.2f} m 可能被 Nav2 容差跳过）")
                    warn_text = (" | ⚠️ " + "；".join(warns)) if warns else ""
                    preview = f"({pose['x']:.3f}, {pose['y']:.3f}, {pose['theta']:.3f}){warn_text}"
                except Exception as exc:  # noqa: BLE001
                    pose = None
                    preview = f"[不可用: {exc}]"

                ans = input_fn(
                    f"  备选视角 {idx + 1}/{len(alt_views)} ({label}) [Enter=录入 {preview} / s=跳过 / r=刷新 / q=保存退出]: "
                ).strip().lower()
                if ans == "r":
                    continue
                if ans == "q":
                    aborted = True
                    break
                if ans == "s":
                    break
                if ans == "":
                    if pose is None:
                        output_fn("  [拒绝录入] 当前尚无可用 AMCL 位姿。")
                        continue
                    view["pose"] = pose
                    item_recorded = True
                    output_fn(f"  已录入 {item_id}.{label}：{pose}")
                    break
                output_fn("  无效输入，请按 Enter、s、r 或 q。")
            if aborted:
                break

        if item_recorded:
            item["coord_status"] = "amcl_calibrated"
            updated_ids.append(item_id)
        if aborted:
            break

    if updated_ids and not dry_run:
        _write_checklist_atomic(checklist_path, raw_items)
        output_fn(f"\n已原子写入 {checklist_path}（更新并标定：{', '.join(updated_ids)}）")
    elif dry_run:
        output_fn(f"\n[dry-run] 模拟标定完成（未落盘）：{', '.join(updated_ids) or '无改动'}")
    else:
        output_fn("\n未修改任何点位。")

    return {
        "checklist_path": str(checklist_path),
        "updated_ids": updated_ids,
        "aborted": aborted,
        "items": raw_items,
    }


def _resolve_repo_path(raw: str) -> Path:
    p = Path(raw)
    return p.resolve() if p.is_absolute() else (REPO_ROOT / p).resolve()


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8088", help="控制后端地址（默认 http://127.0.0.1:8088）")
    parser.add_argument("--checklist", default="data/checklist_venue.yaml", help="要写入的巡检清单 YAML")
    parser.add_argument("--map", dest="map_path", default="maps/venue_map.yaml", help="对应场地地图 YAML（配合 --apply 使用）")
    parser.add_argument("--items", default=None, help="仅重标指定逗号分隔条目，如 T1,T2")
    parser.add_argument("--allow-odom", action="store_true", help="调试用：允许在仅 odom 无 AMCL 时录入坐标")
    parser.add_argument("--set-home", action="store_true", help="录完点位后顺便询问设置当前位姿为窝点 /api/home-pose")
    parser.add_argument("--apply", action="store_true", help="录完后自动调用 switch_map.py --restart 并核对 /api/preflight")
    parser.add_argument("--dry-run", action="store_true", help="仅走完整交互流程但不写盘也不重启")
    args = parser.parse_args(argv)

    checklist_path = _resolve_repo_path(args.checklist)
    map_path = _resolve_repo_path(args.map_path)
    if not checklist_path.is_file():
        print(f"[Error] 巡检清单不存在：{checklist_path}", file=sys.stderr)
        return 2

    item_filter = [part.strip() for part in args.items.split(",") if part.strip()] if args.items else None
    result = record_checklist_interactive(
        checklist_path,
        status_fetcher=lambda: fetch_status_http(args.url),
        allow_odom=args.allow_odom,
        item_filter=item_filter,
        dry_run=args.dry_run,
    )

    if args.set_home and not args.dry_run:
        ans = input("\n是否将机器人当前位置设为窝点 (/api/home-pose)？[y/N]: ").strip().lower()
        if ans == "y":
            st = fetch_status_http(args.url)
            pose, _ = extract_amcl_pose(st, allow_odom=args.allow_odom)
            code, resp = post_json_http(args.url, "/api/home-pose", {"pose": pose})
            print(f"/api/home-pose -> HTTP {code}: {resp}")

    if args.apply and result["updated_ids"] and not args.dry_run:
        switch_cmd = [
            sys.executable,
            str(REPO_ROOT / "scripts/switch_map.py"),
            "custom",
            "--map",
            str(map_path),
            "--checklist",
            str(checklist_path),
            "--restart",
        ]
        proc = subprocess.run(switch_cmd)
        if proc.returncode != 0:
            return proc.returncode
        code, pre = post_json_http(args.url, "/api/preflight", {})
        print(f"/api/preflight -> HTTP {code}: {pre}")
        return 0 if code == 200 and pre.get("ok") else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
