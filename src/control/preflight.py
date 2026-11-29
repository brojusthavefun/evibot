"""启动预检、清单过滤、算法配置加载与模拟 IoT 构造（供 CLI 与控制后端共用）。"""

from pathlib import Path
import time
from typing import Any, Callable, Dict, List, Optional, Tuple

import yaml

from src.robotclaw.backends import InMemoryIotBackend, IotBackend


def parse_item_ids(raw_item_id: Optional[str]) -> List[str]:
    """解析单个或逗号分隔的多巡检项 ID（保序去重），如 `T1` 或 `T1,T2,T3,T5`。"""
    if not raw_item_id:
        return []
    return list(dict.fromkeys(part.strip() for part in str(raw_item_id).split(",") if part.strip()))


def filter_checklist_items(
    checklist: List[dict],
    raw_item_id: Optional[str],
) -> Tuple[List[dict], List[str]]:
    """按给定单/多巡检项 ID 过滤清单，返回 `(匹配项列表, 未命中 ID 列表)`。"""
    requested = parse_item_ids(raw_item_id)
    if not requested:
        return list(checklist), []
    by_id = {str(item.get("id")): item for item in checklist if item.get("id") is not None}
    selected = [by_id[item_id] for item_id in requested if item_id in by_id]
    missing = [item_id for item_id in requested if item_id not in by_id]
    return selected, missing


def load_checklist_items(checklist_path: Optional[Path]) -> Tuple[List[dict], Optional[str]]:
    """读取巡检清单 YAML，返回 `(items, load_error)`。"""
    if checklist_path is None or not Path(checklist_path).is_file():
        return [], "checklist_missing_or_not_found"
    try:
        loaded = yaml.safe_load(Path(checklist_path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        return [], f"checklist_parse_error:{exc}"
    if not isinstance(loaded, list):
        return [], "checklist_invalid_format"
    return loaded, None


def load_algorithm_config(path: Optional[Path]) -> dict:
    if path is None or not Path(path).is_file():
        return {}
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        return {}
    return {key: data[key] for key in ("algorithm_version", "nbv", "fusion") if key in data}


class _LiveSimulatedIotBackend(InMemoryIotBackend):
    """正常/异常模拟 IoT 在长时多项巡检期间持续刷新当前时间戳，避免误判为过期。"""

    def query(self, device_id: str, metric: str):
        entry = self._readings.get((device_id, metric))
        if entry is not None:
            value, _ = entry
            self.update(device_id, metric, value, timestamp=float(self._clock_fn()))
        return super().query(device_id, metric)


def build_simulated_iot_backend(
    scenario: str,
    *,
    device_id: str = "iot_smart_plug_power",
    metric: str = "watt",
    value_override: Optional[float] = None,
    clock_fn: Callable[[], float] = time.time,
) -> Optional[IotBackend]:
    """按 G3 模拟 IoT 规范构建带 `simulated` 溯源标记与全故障注入用例的内存后端。"""
    if scenario == "none":
        return None
    backend_cls = _LiveSimulatedIotBackend if scenario in ("normal", "abnormal") else InMemoryIotBackend
    backend = backend_cls(max_age_s=10.0, max_future_skew_s=5.0, clock_fn=clock_fn, is_simulated=True)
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
    """G1/G4 正式自主巡检启动前预检：任一必要配置/标定/模型/传感器不就绪即阻断发车。"""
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


def wait_for_sensors(transport: Any, wait_s: float) -> None:
    """等待底盘位姿、雷达扇区与完整 RGB-D 帧同时就绪。"""
    deadline = time.monotonic() + max(0.0, float(wait_s))
    while True:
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
        if time.monotonic() >= deadline:
            return
        time.sleep(0.1)
