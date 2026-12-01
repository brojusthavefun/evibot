#!/usr/bin/env python3
"""生成/校验 EviBot 决赛候选版的冻结清单（代码、模型、阈值、地图、清单、依赖）。

背景：`results/` 不进 git，模型与真机证据只能靠 SHA256 清单冻结（见 docs/分工清单.md G5）。
本脚本把"冻结件"变成可复现的产物：任何一台机器重跑都能得到同一份哈希，赛前可 `--check` 复核
现场模型/地图/清单有没有被临时改动过。

用法::

    # 生成（本地）
    python scripts/freeze_manifest.py --tag 20261130 \\
        --pip-freeze .workbuddy/tmp/pip_freeze_20261130.txt

    # 复核（车端，赛前 1 分钟；.onnx/.pt 不在车上，用 robot 范围）
    python3 scripts/freeze_manifest.py --check docs/freeze/freeze_manifest_20261130.json --scope robot

输出：
    docs/freeze/freeze_manifest_<tag>.json  机器可读，供 --check 使用
    docs/freeze/freeze_manifest_<tag>.md    人读版（答辩/交接用）
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import platform
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

REPO_ROOT = Path(__file__).resolve().parents[1]

#: 冻结件清单：(相对路径, 角色, 是否必须存在)
ARTIFACTS = (
    ("results/yolo_runs/stage2_v6/stage2_v6_rk3588_int8.rknn", "现役 RKNN INT8 模型（车端 NPU 推理）", True),
    ("results/yolo_runs/stage2_v6/stage2_v6_yolov8n.onnx", "冻结 ONNX 参考（NPU 1:1 比对基准）", True),
    ("results/yolo_runs/stage2_v6/stage2_v6_best.pt", "训练权重（再导出用）", False),
    ("results/yolo_runs/stage2_v6/rknn_manifest.json", "RKNN 导出清单（类别顺序/量化/工具版本）", True),
    ("results/yolo_runs/stage2_v6/model_manifest.json", "训练与评测清单（val/test AP、ONNX 一致性）", True),
    ("config/yolo_classes.yaml", "类别与 target_id 契约", True),
    ("config/s100_plus_algorithm.yaml", "融合/NBV 算法配置（rule_cross + heuristic_pose_cost）", True),
    ("config/s100_plus_nav2_params.yaml", "Nav2 参数（限速/控制器/代价地图）", True),
    ("config/s100_plus_ekf.yaml", "EKF 融合参数（/odom_combined 来源）", True),
    ("profiles/wheeltec_s100_plus.yaml", "Capability Profile（外参/限速/话题）", True),
    ("data/checklist_venue.yaml", "决赛场地巡检清单 T1–T5", True),
    ("data/checklist_dorm.yaml", "宿舍实测清单（真机采图与回归用）", True),
    ("maps/dorm_map.yaml", "现役地图元数据", True),
    ("maps/dorm_map.pgm", "现役地图栅格", True),
)

#: 只部署在车端的冻结件（`--scope robot` 只校验这些；.onnx/.pt 留在 PC 用于再导出与比对）
ROBOT_SCOPE = frozenset(
    {
        "results/yolo_runs/stage2_v6/stage2_v6_rk3588_int8.rknn",
        "results/yolo_runs/stage2_v6/rknn_manifest.json",
        "results/yolo_runs/stage2_v6/model_manifest.json",
        "config/yolo_classes.yaml",
        "config/s100_plus_algorithm.yaml",
        "config/s100_plus_nav2_params.yaml",
        "config/s100_plus_ekf.yaml",
        "profiles/wheeltec_s100_plus.yaml",
        "data/checklist_venue.yaml",
        "data/checklist_dorm.yaml",
        "maps/dorm_map.yaml",
        "maps/dorm_map.pgm",
    }
)

#: 冻结提交之后若改动这些目录，视为功能资产漂移（仅 docs/ 或 tests/ 变动不算）
FUNCTIONAL_DIRS = ("src", "config", "data", "profiles", "maps", "scripts")

#: 决策阈值所在模块的常量名（导入取值，避免文档与代码漂移）
THRESHOLD_KEYS = (
    "MAX_OCCLUSION",
    "MIN_VISUAL_CONFIDENCE",
    "MIN_L1_CONFIDENCE",
    "MIN_L2_CONFIDENCE",
    "DS_CONFLICT_LIMIT",
    "MAX_EXPLORATION_BUDGET",
    "MAX_APPROACH_ATTEMPTS",
    "HUMAN_MIN_CONFIDENCE",
    "GAS_NORMAL_PPM",
)

#: 独立测试集 AP50 低于该值即标为弱类别（如实披露，不隐藏）
WEAK_AP50 = 0.60


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _git(*args: str) -> str:
    try:
        out = subprocess.run(
            ["git", *args],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return out.stdout.strip() if out.returncode == 0 else ""


def _is_tracked(rel: str) -> bool:
    try:
        out = subprocess.run(
            ["git", "ls-files", "--error-unmatch", rel],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return out.returncode == 0


def collect_artifacts() -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for rel, role, required in ARTIFACTS:
        path = REPO_ROOT / rel
        row: Dict[str, Any] = {
            "path": rel,
            "role": role,
            "required": required,
            "tracked": _is_tracked(rel),
            "robot_scope": rel in ROBOT_SCOPE,
        }
        if path.is_file():
            row.update(
                {
                    "status": "present",
                    "bytes": path.stat().st_size,
                    "sha256": _sha256(path),
                }
            )
        else:
            row.update(
                {
                    "status": "missing" if required else "absent_optional",
                    "bytes": None,
                    "sha256": None,
                }
            )
        rows.append(row)
    return rows


def collect_thresholds() -> Dict[str, Any]:
    sys.path.insert(0, str(REPO_ROOT))
    values: Dict[str, Any] = {}
    try:
        from src.agent import rules  # noqa: WPS433 - 延迟导入以便无依赖环境生成清单
    except Exception as exc:  # pragma: no cover - 环境缺依赖时如实记录
        return {"error": f"{type(exc).__name__}: {exc}"}
    for key in THRESHOLD_KEYS:
        if hasattr(rules, key):
            values[key] = getattr(rules, key)
    values["algorithm_version"] = getattr(rules, "ALGORITHM_VERSION", None)
    values["spec_reference"] = getattr(rules, "SPEC_REFERENCE", None)
    return values


def collect_decode_confidence() -> Optional[float]:
    """从控制后端 CLI 定义里读出 NPU 解码置信度默认值（避免文档与代码漂移）。"""
    source = REPO_ROOT / "scripts/evibot_control_server.py"
    if not source.is_file():
        return None
    try:
        import ast

        tree = ast.parse(source.read_text(encoding="utf-8"))
    except Exception:
        return None
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if not (isinstance(func, ast.Attribute) and func.attr == "add_argument"):
            continue
        if not node.args or not isinstance(node.args[0], ast.Constant):
            continue
        if node.args[0].value != "--conf-threshold":
            continue
        for keyword in node.keywords:
            if keyword.arg == "default" and isinstance(keyword.value, ast.Constant):
                value = keyword.value.value
                return float(value) if isinstance(value, (int, float)) else None
    return None


def collect_model() -> Dict[str, Any]:
    manifest_path = REPO_ROOT / "results/yolo_runs/stage2_v6/rknn_manifest.json"
    model_manifest_path = REPO_ROOT / "results/yolo_runs/stage2_v6/model_manifest.json"
    info: Dict[str, Any] = {"run": "stage2_v6"}
    if manifest_path.is_file():
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        info.update(
            {
                "class_names": data.get("class_names"),
                "input_size": data.get("input_size"),
                "quantization": data.get("quantization", {}).get("mode"),
                "rknn_sha256": data.get("rknn_sha256"),
                "onnx_sha256": data.get("onnx_sha256"),
                "rknn_toolkit2_version": data.get("rknn_toolkit2_version"),
            }
        )
    else:
        info["error"] = "rknn_manifest.json 缺失"
    if model_manifest_path.is_file():
        data = json.loads(model_manifest_path.read_text(encoding="utf-8"))
        test = data.get("ultralytics_test", {}) or {}
        val = data.get("ultralytics_val", {}) or {}
        eval_test = data.get("onnx_eval_test_conf050", {}) or {}
        per_class = test.get("per_class_ap50", {}) or {}
        gt_test = eval_test.get("gt_boxes_by_class", {}) or {}
        info.update(
            {
                "val_map50": val.get("map50"),
                "test_map50": test.get("map50"),
                "test_per_class_ap50": per_class,
                "test_gt_boxes_by_class": gt_test,
                "weak_classes": {
                    name: value
                    for name, value in per_class.items()
                    if isinstance(value, (int, float)) and value < WEAK_AP50
                },
                "classes_without_test_boxes": [
                    name for name, count in gt_test.items() if not count
                ],
            }
        )
    return info


def collect_scope() -> List[Dict[str, Any]]:
    try:
        import yaml  # noqa: WPS433
    except Exception:
        return []
    path = REPO_ROOT / "data/checklist_venue.yaml"
    if not path.is_file():
        return []
    items = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    scope: List[Dict[str, Any]] = []
    for item in items:
        scope.append(
            {
                "id": item.get("id"),
                "name": item.get("name"),
                "room": item.get("room"),
                "target_id": item.get("target_id"),
                "min_level": item.get("min_level"),
                "cross_sources": item.get("cross_sources") or [],
                "coord_status": item.get("coord_status"),
                "pose": item.get("pose"),
                "alt_views": [v.get("label") for v in (item.get("alt_views") or [])],
            }
        )
    return scope


def collect_open_items(model: Dict[str, Any]) -> List[str]:
    items: List[str] = []
    profile_path = REPO_ROOT / "profiles/wheeltec_s100_plus.yaml"
    try:
        import yaml  # noqa: WPS433

        profile = yaml.safe_load(profile_path.read_text(encoding="utf-8")) or {}
    except Exception:
        profile = {}
    status = profile.get("calibration_status")
    if status and status != "calibrated":
        items.append(f"profile.calibration_status = `{status}`（外参/制动距离未全量标定）")
    low_v = (profile.get("power") or {}).get("low_voltage_warn_v")
    if low_v in (None, "null"):
        items.append("profile.power.low_voltage_warn_v = `null`（待实测放电曲线或确认供方阈值）")

    scope = collect_scope()
    placeholders = [row["id"] for row in scope if str(row.get("coord_status", "")).startswith("placeholder")]
    if placeholders:
        items.append(
            "巡检航点仍为 placeholder（到赛场 SLAM 后重标）：" + "、".join(placeholders)
        )

    for name in model.get("classes_without_test_boxes", []) or []:
        items.append(f"类别 `{name}` 在独立测试集无标注框，视觉判据未经验证")
    weak = model.get("weak_classes") or {}
    if weak:
        detail = "、".join(f"{name}={value:.3f}" for name, value in sorted(weak.items()))
        items.append(f"独立测试集 AP50 低于 {WEAK_AP50:.2f} 的类别：{detail}")

    voice_hint = REPO_ROOT / "audio_debug/voice-controller-v11-tls-adef19bb"
    if not voice_hint.exists():
        items.append("离线 ASR/语音控制器（audio_debug/）不在仓库内，G5 离线语音需车端单独冻结")
    autostart_units = ("evibot-bringup.service", "evibot-demo.service")
    if not all((REPO_ROOT / "scripts/systemd" / name).is_file() for name in autostart_units):
        items.append("整机开机自启未覆盖 ROS/底盘/Nav2/控制后端（缺 scripts/systemd 单元）")
    return items


def collect_dependencies(pip_freeze: Optional[Path]) -> Dict[str, Any]:
    if pip_freeze is None:
        return {"status": "not_provided"}
    if not pip_freeze.is_file():
        return {"status": "missing_file", "path": str(pip_freeze)}
    lines = [
        line.strip()
        for line in pip_freeze.read_text(encoding="utf-8", errors="replace").splitlines()
        if line.strip() and not line.startswith("#")
    ]
    return {
        "status": "captured",
        "source": "车端 python3 -m pip freeze（Ubuntu 22.04 / ROS 2 Humble）",
        "count": len(lines),
        "sha256": hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest(),
        "packages": lines,
    }


def build_manifest(tag: str, pip_freeze: Optional[Path]) -> Dict[str, Any]:
    artifacts = collect_artifacts()
    dirty = _git("status", "--porcelain", "--untracked-files=no")
    model = collect_model()
    model["npu_decode_conf_threshold"] = collect_decode_confidence()
    ahead_raw = _git("rev-list", "--count", "origin/main..HEAD")
    ahead = int(ahead_raw) if ahead_raw.isdigit() else None
    manifest = {
        "schema_version": "evibot_freeze_manifest_v1",
        "tag": tag,
        "generated_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "generator": "scripts/freeze_manifest.py",
        "git": {
            "commit": _git("rev-parse", "HEAD"),
            "short": _git("rev-parse", "--short", "HEAD"),
            "branch": _git("rev-parse", "--abbrev-ref", "HEAD"),
            "subject": _git("log", "-1", "--pretty=%s"),
            "dirty_tracked": bool(dirty),
            "dirty_tracked_files": dirty.splitlines(),
            "remote_origin_main": _git("rev-parse", "--short", "origin/main"),
            "commits_ahead_of_origin": ahead,
        },
        "host": {
            "platform": platform.platform(),
            "python": platform.python_version(),
        },
        "artifacts": artifacts,
        "model": model,
        "thresholds": collect_thresholds(),
        "delivery_scope": collect_scope(),
        "open_items": collect_open_items(model),
        "dependencies": collect_dependencies(pip_freeze),
    }
    if ahead:
        manifest["open_items"].append(
            f"本地提交领先 origin/main {ahead} 个提交（尚未推送），远端暂无该基线备份"
        )
    return manifest


def render_markdown(manifest: Dict[str, Any]) -> str:
    git = manifest["git"]
    model = manifest["model"]
    deps = manifest["dependencies"]
    lines: List[str] = []
    add = lines.append

    add(f"# EviBot 决赛候选版冻结清单 `{manifest['tag']}`")
    add("")
    add(f"> 生成时间：{manifest['generated_at']}　生成脚本：`{manifest['generator']}`")
    add("> 用途：`results/` 不进 git，模型与真机证据以本清单的 SHA256 冻结（分工清单 G5「冻结代码、模型、阈值、地图、清单和依赖」）。")
    add("")
    add("## 一、代码基线")
    add("")
    add("| 项 | 值 |")
    add("| --- | --- |")
    add(f"| 提交 | `{git['commit']}` |")
    add(f"| 分支 | `{git['branch']}` |")
    add(f"| 提交标题 | {git['subject']} |")
    add(f"| 已跟踪文件改动 | {'有（见下）' if git['dirty_tracked'] else '无，工作树干净'} |")
    add(f"| `origin/main`（生成时本地记录） | `{git['remote_origin_main'] or '未获取'}` |")
    add("")
    if git["dirty_tracked"]:
        add("```")
        lines.extend(git["dirty_tracked_files"])
        add("```")
        add("")

    add("## 二、冻结件 SHA256")
    add("")
    add("| 文件 | 角色 | 部署 | 字节 | SHA256 |")
    add("| --- | --- | --- | ---: | --- |")
    for row in manifest["artifacts"]:
        sha = row["sha256"] or "—"
        size = row["bytes"] if row["bytes"] is not None else "—"
        flag = "" if row["status"] == "present" else f"（{row['status']}）"
        where = "车端 + PC" if row.get("robot_scope") else "仅 PC"
        add(f"| `{row['path']}`{flag} | {row['role']} | {where} | {size} | `{sha}` |")
    add("")

    add("## 三、模型")
    add("")
    add("| 项 | 值 |")
    add("| --- | --- |")
    add(f"| 运行集 | `{model.get('run')}` |")
    add(f"| 类别（顺序即输出通道） | {' / '.join(model.get('class_names') or [])} |")
    add(f"| 输入 | {model.get('input_size')} |")
    add(f"| 量化 | `{model.get('quantization')}`（rknn-toolkit2 {model.get('rknn_toolkit2_version')}） |")
    add(f"| mAP50（val / test） | {model.get('val_map50')} / {model.get('test_map50')} |")
    add(
        f"| NPU 解码置信度（CLI 默认） | {model.get('npu_decode_conf_threshold')}"
        "（`scripts/evibot_control_server.py --conf-threshold`，出框门槛） |"
    )
    add(
        f"| 规则确认阈值 | {manifest['thresholds'].get('MIN_VISUAL_CONFIDENCE')}"
        "（`rules.MIN_VISUAL_CONFIDENCE`，结案门槛，与出框门槛是两个量） |"
    )
    add("")

    add("## 四、决策阈值（`src/agent/rules.py` 实际取值）")
    add("")
    add("| 常量 | 值 |")
    add("| --- | --- |")
    for key, value in manifest["thresholds"].items():
        add(f"| `{key}` | `{value}` |")
    add("")

    add("## 五、交付范围（`data/checklist_venue.yaml`）")
    add("")
    add("| 项 | 名称 | 场景 | target_id | 最低等级 | 交叉源 | 坐标状态 |")
    add("| --- | --- | --- | --- | --- | --- | --- |")
    for row in manifest["delivery_scope"]:
        cross = "、".join(row["cross_sources"]) or "—"
        add(
            f"| {row['id']} | {row['name']} | {row['room']} | `{row['target_id']}` | "
            f"{row['min_level']} | {cross} | `{row['coord_status']}` |"
        )
    add("")

    add("## 六、未决项（冻结时已知，不得在答辩中隐去）")
    add("")
    for item in manifest["open_items"]:
        add(f"- {item}")
    add("")

    add("## 七、依赖")
    add("")
    if deps.get("status") == "captured":
        add(
            f"车端 `python3 -m pip freeze` 共 **{deps['count']}** 个包，"
            f"清单 SHA256 `{deps['sha256']}`（全文见 JSON `dependencies.packages`）。"
        )
        add("")
        add("关键运行时：")
        add("")
        wanted = {"numpy", "pyyaml", "pillow", "opencv-python", "pytest", "requests", "websockets"}
        rows_pinned: List[tuple] = []
        for line in deps["packages"]:
            if "==" in line:
                name, version = line.split("==", 1)
            else:
                name, _, rest = line.partition(" @ ")
                name, version = (name, "本地 wheel" if rest else line)
            if name.lower() in wanted or name.lower().startswith("rknn"):
                rows_pinned.append((name, version))
        add("| 包 | 版本 |")
        add("| --- | --- |")
        for name, version in sorted(rows_pinned):
            add(f"| `{name}` | `{version}` |")
    else:
        add(f"未采集（{deps.get('status')}）。")
    add("")

    add("## 八、复核方法")
    add("")
    add("```bash")
    add("# PC：校验全部冻结件（含 .onnx/.pt 再导出源）")
    add(f"python scripts/freeze_manifest.py --check docs/freeze/freeze_manifest_{manifest['tag']}.json")
    add("")
    add("# 车端：只校验部署子集（.onnx/.pt 不在车上）")
    add(f"python3 scripts/freeze_manifest.py --check docs/freeze/freeze_manifest_{manifest['tag']}.json --scope robot")
    add("```")
    add("")
    add("> 两处都会核对：冻结提交之后 `src/config/data/profiles/maps/scripts` 是否被改动（只看 docs/tests 不算漂移）。")
    add("")
    add("> 到赛场重标航点、重跑 SLAM 或替换模型后，必须重新生成本清单并记录变更原因（G5 要求）。")
    add("")
    return "\n".join(lines) + "\n"


def check_manifest(manifest_path: Path, scope: str = "full") -> int:
    expected = json.loads(manifest_path.read_text(encoding="utf-8"))
    problems: List[str] = []
    notes: List[str] = []

    frozen = expected["git"]["commit"]
    head = _git("rev-parse", "HEAD")
    if frozen != head:
        resolved = _git("rev-parse", "--verify", f"{frozen}^{{commit}}")
        if not resolved:
            problems.append(f"无法解析冻结提交 {frozen[:7]}，无法判断代码是否漂移")
        else:
            drift = _git("diff", "--name-only", f"{frozen}..HEAD", "--", *FUNCTIONAL_DIRS)
            if drift:
                problems.append(
                    f"冻结提交 {frozen[:7]} 之后功能资产被改动（当前 {head[:7]}）：\n    "
                    + "\n    ".join(drift.splitlines())
                )
            else:
                notes.append(f"提交已前进到 {head[:7]}，但 src/config/data/profiles/maps/scripts 未变（仅文档/测试提交）")

    rows = expected["artifacts"]
    if scope == "robot":
        rows = [row for row in rows if row.get("robot_scope")]
    for row in rows:
        path = REPO_ROOT / row["path"]
        if not path.is_file():
            if row["status"] == "present":
                problems.append(f"缺失：{row['path']}")
            continue
        actual = _sha256(path)
        if row["sha256"] != actual:
            problems.append(f"哈希不一致：{row['path']}\n  期望 {row['sha256']}\n  实际 {actual}")

    for note in notes:
        print(f"提示：{note}")
    if problems:
        print("冻结校验失败：")
        for problem in problems:
            print(f"  - {problem}")
        return 1
    print(f"冻结校验通过：{manifest_path.name}（{scope} 范围，{len(rows)} 件资产）")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--tag", default=_dt.date.today().strftime("%Y%m%d"), help="清单标签，默认当天日期")
    parser.add_argument("--out-dir", type=Path, default=REPO_ROOT / "docs/freeze", help="输出目录")
    parser.add_argument("--pip-freeze", type=Path, default=None, help="车端 pip freeze 文本文件")
    parser.add_argument("--check", type=Path, default=None, help="按已生成清单逐件复核，不写文件")
    parser.add_argument(
        "--scope",
        choices=("full", "robot"),
        default="full",
        help="full 校验全部冻结件（PC）；robot 只校验部署到车端的子集（.onnx/.pt 留在 PC）",
    )
    args = parser.parse_args(argv)

    if args.check is not None:
        return check_manifest(args.check, scope=args.scope)

    manifest = build_manifest(args.tag, args.pip_freeze)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / f"freeze_manifest_{args.tag}.json"
    md_path = args.out_dir / f"freeze_manifest_{args.tag}.md"
    json_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path.write_text(render_markdown(manifest), encoding="utf-8")

    missing = [row["path"] for row in manifest["artifacts"] if row["status"] == "missing"]
    print(f"已写出 {json_path.relative_to(REPO_ROOT)}")
    print(f"已写出 {md_path.relative_to(REPO_ROOT)}")
    print(f"资产 {len(manifest['artifacts'])} 件，缺失 {len(missing)} 件，未决项 {len(manifest['open_items'])} 条")
    for path in missing:
        print(f"  缺失：{path}")
    return 0 if not missing else 2


if __name__ == "__main__":
    raise SystemExit(main())
