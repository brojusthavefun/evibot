"""统一任务控制管理器：负责启动预检、多 ID 串联巡检、非阻塞急停与复位状态仲裁。"""

from dataclasses import asdict, dataclass, field
from enum import Enum
import json
from pathlib import Path
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from src.agent.agent import EvidenceAgent, snapshot
from src.robotclaw.backends import AudioInteractionBackend, IotBackend, UnavailableIotBackend
from src.robotclaw.interface import EvidenceLevel, EvidenceRecord
from src.robotclaw.ros2_claw import (
    Ros2RobotClaw,
    VoiceInquiryAudioBackend,
    _compute_file_sha256,
)
from src.robotclaw.voice_inquiry_ipc import LocalVoiceInquiryPort
from .preflight import (
    build_simulated_iot_backend,
    filter_checklist_items,
    load_algorithm_config,
    load_checklist_items,
    parse_item_ids,
    validate_agent_preflight,
    wait_for_sensors,
)


VALID_STRATEGIES = ("evidence", "belief_pomdp", "fixed_glance")
VALID_IOT_SCENARIOS = ("none", "normal", "abnormal", "stale", "missing", "future")
VALID_VOICE_PORTS = ("none", "local_ipc")


class TaskState(str, Enum):
    IDLE = "idle"
    RUNNING = "running"
    STOPPING = "stopping"
    STOPPED = "stopped"
    COMPLETED = "completed"
    FAILED = "failed"


@dataclass
class TaskConfig:
    workspace_root: Path
    profile_path: Optional[Path] = None
    map_path: Optional[Path] = None
    checklist_path: Optional[Path] = None
    algorithm_config_path: Optional[Path] = None
    model_path: Optional[Path] = None
    class_names: List[str] = field(default_factory=list)
    conf_threshold: float = 0.50
    strategy: str = "evidence"
    item_ids: List[str] = field(default_factory=list)
    voice_port: str = "none"
    voice_question: Optional[str] = None
    voice_timeout_s: float = 30.0
    iot_scenario: str = "none"
    iot_device_id: str = "iot_smart_plug_power"
    iot_metric: str = "watt"
    iot_value: Optional[float] = None
    output_dir: Path = Path("results/runs")
    wait_s: float = 1.0


@dataclass
class ControlActionResult:
    ok: bool
    http_status: int
    payload: Dict[str, Any]


def _serialize_record(record: EvidenceRecord) -> Dict[str, Any]:
    raw = snapshot(record)
    level = record.level.value if isinstance(record.level, EvidenceLevel) else str(record.level)
    raw["level"] = level
    return raw


def summarize_records(records: List[Dict[str, Any]]) -> Dict[str, Any]:
    levels = {level.value: 0 for level in EvidenceLevel}
    iot_simulated_count = 0
    voice_inquiry_count = 0
    for rec in records:
        level = str(rec.get("level") or "")
        if level in levels:
            levels[level] += 1
        details = rec.get("details") or {}
        if details.get("iot_simulated"):
            iot_simulated_count += 1
        if details.get("voice_inquiry"):
            voice_inquiry_count += 1
    return {
        "total_items": len(records),
        "levels": levels,
        "l0_count": levels[EvidenceLevel.L0_GLANCE.value],
        "l1_count": levels[EvidenceLevel.L1_APPROACH.value],
        "l2_count": levels[EvidenceLevel.L2_CROSS.value],
        "l3_count": levels[EvidenceLevel.L3_UNCONFIRMED.value],
        "iot_simulated_count": iot_simulated_count,
        "voice_inquiry_count": voice_inquiry_count,
    }


def _atomic_write_json(path: Path, data: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_name(f".{path.name}.{uuid.uuid4().hex[:8]}.tmp")
    tmp_path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8")
    tmp_path.replace(path)


class TaskController:
    """
    独立任务控制核心：
    - 持有唯一 `Ros2RobotClaw` 控制入口与停止/复位仲裁态
    - 长时 `EvidenceAgent.run()` 在后台线程执行，绝不阻塞 `stop` 与 `status`
    - 停止后锁定 `STOPPED`，复位显式清理锁存态且绝不自动续跑
    """

    def __init__(
        self,
        claw: Ros2RobotClaw,
        base_config: TaskConfig,
        *,
        clock_fn: Callable[[], float] = time.time,
        audio_backend_factory: Optional[Callable[[str, Optional[str], float], AudioInteractionBackend]] = None,
        iot_backend_factory: Optional[Callable[[TaskConfig], Optional[IotBackend]]] = None,
    ):
        self.claw = claw
        self.base_config = base_config
        self._clock_fn = clock_fn
        self._audio_backend_factory = audio_backend_factory
        self._iot_backend_factory = iot_backend_factory

        self._lock = threading.Lock()
        self._state = TaskState.IDLE
        self._starting = False
        self._stop_latched = bool(claw.is_stop_requested())
        if self._stop_latched:
            self._state = TaskState.STOPPED
        self._stop_reason: Optional[str] = None
        self._last_preflight_errors: List[str] = []
        self._last_error: Optional[str] = None

        self._worker_thread: Optional[threading.Thread] = None
        self._active_run: Optional[Dict[str, Any]] = None
        self._active_item_start_idx: int = 0
        self._last_report: Optional[Dict[str, Any]] = None

    def _resolve_workspace_path(self, raw_path: Optional[Any]) -> Optional[Path]:
        if raw_path is None or str(raw_path).strip() == "":
            return None
        candidate = Path(str(raw_path).strip())
        if not candidate.is_absolute():
            candidate = self.base_config.workspace_root / candidate
        return candidate

    def _build_run_config(self, overrides: Optional[Dict[str, Any]]) -> Tuple[Optional[TaskConfig], List[str]]:
        opts = overrides or {}
        if not isinstance(opts, dict):
            return None, ["invalid_request_body"]

        errors: List[str] = []
        cfg = TaskConfig(
            workspace_root=self.base_config.workspace_root,
            profile_path=self.base_config.profile_path,
            map_path=self.base_config.map_path,
            checklist_path=self.base_config.checklist_path,
            algorithm_config_path=self.base_config.algorithm_config_path,
            model_path=self.base_config.model_path,
            class_names=list(self.base_config.class_names),
            conf_threshold=float(self.base_config.conf_threshold),
            strategy=self.base_config.strategy,
            item_ids=list(self.base_config.item_ids),
            voice_port=self.base_config.voice_port,
            voice_question=self.base_config.voice_question,
            voice_timeout_s=float(self.base_config.voice_timeout_s),
            iot_scenario=self.base_config.iot_scenario,
            iot_device_id=self.base_config.iot_device_id,
            iot_metric=self.base_config.iot_metric,
            iot_value=self.base_config.iot_value,
            output_dir=self.base_config.output_dir,
            wait_s=float(self.base_config.wait_s),
        )

        if "checklist_path" in opts and opts["checklist_path"] is not None:
            resolved = self._resolve_workspace_path(opts["checklist_path"])
            if resolved is not None:
                cfg.checklist_path = resolved
        if "map_path" in opts and opts["map_path"] is not None:
            resolved = self._resolve_workspace_path(opts["map_path"])
            if resolved is not None:
                cfg.map_path = resolved
        if "algorithm_config_path" in opts and opts["algorithm_config_path"] is not None:
            resolved = self._resolve_workspace_path(opts["algorithm_config_path"])
            if resolved is not None:
                cfg.algorithm_config_path = resolved

        if "item_ids" in opts and opts["item_ids"] is not None:
            raw_ids = opts["item_ids"]
            if isinstance(raw_ids, list):
                cfg.item_ids = parse_item_ids(",".join(str(x) for x in raw_ids))
            else:
                cfg.item_ids = parse_item_ids(str(raw_ids))
        elif "item_id" in opts:
            cfg.item_ids = parse_item_ids(opts["item_id"])

        if "strategy" in opts and opts["strategy"] is not None:
            cfg.strategy = str(opts["strategy"]).strip()
        if cfg.strategy not in VALID_STRATEGIES:
            errors.append(f"invalid_strategy:{cfg.strategy}")

        if "iot_scenario" in opts and opts["iot_scenario"] is not None:
            cfg.iot_scenario = str(opts["iot_scenario"]).strip()
        if cfg.iot_scenario not in VALID_IOT_SCENARIOS:
            errors.append(f"invalid_iot_scenario:{cfg.iot_scenario}")
        if "iot_device_id" in opts and opts["iot_device_id"]:
            cfg.iot_device_id = str(opts["iot_device_id"]).strip()
        if "iot_metric" in opts and opts["iot_metric"]:
            cfg.iot_metric = str(opts["iot_metric"]).strip()
        if "iot_value" in opts:
            val = opts["iot_value"]
            if val is None or str(val).strip() == "":
                cfg.iot_value = None
            else:
                try:
                    cfg.iot_value = float(val)
                except (TypeError, ValueError):
                    errors.append("invalid_iot_value")

        if "voice_port" in opts and opts["voice_port"] is not None:
            cfg.voice_port = str(opts["voice_port"]).strip()
        if cfg.voice_port not in VALID_VOICE_PORTS:
            errors.append(f"invalid_voice_port:{cfg.voice_port}")
        if "voice_question" in opts:
            q = opts["voice_question"]
            cfg.voice_question = str(q).strip() if q is not None and str(q).strip() else None

        if "class_names" in opts and opts["class_names"] is not None:
            raw_cls = opts["class_names"]
            if isinstance(raw_cls, list):
                cfg.class_names = [str(c).strip() for c in raw_cls if str(c).strip()]
            else:
                cfg.class_names = [c.strip() for c in str(raw_cls).split(",") if c.strip()]

        return cfg, errors

    def _evaluate_preflight(
        self,
        cfg: TaskConfig,
        *,
        wait_sensors: bool,
    ) -> Tuple[List[dict], dict, List[str]]:
        if wait_sensors and cfg.wait_s > 0.0:
            wait_for_sensors(self.claw.transport, cfg.wait_s)

        raw_checklist, load_err = load_checklist_items(cfg.checklist_path)
        item_arg = ",".join(cfg.item_ids) if cfg.item_ids else None
        checklist, missing_ids = filter_checklist_items(raw_checklist, item_arg)
        algorithm = load_algorithm_config(cfg.algorithm_config_path)

        errors: List[str] = []
        if not self.claw.transport.is_ready():
            errors.append("ros2_transport_disconnected")
        if load_err is not None:
            errors.append(load_err)

        errors.extend(
            validate_agent_preflight(
                map_path=cfg.map_path,
                checklist_path=cfg.checklist_path,
                checklist_items=checklist,
                model_path=cfg.model_path,
                class_names=cfg.class_names,
                vision_ready=self.claw.vision_backend.is_ready(),
                algorithm=algorithm,
                pose=self.claw.transport.get_latest_pose(),
                scan=self.claw.transport.get_latest_scan_sectors(),
                rgbd=self.claw.transport.get_latest_rgbd(),
            )
        )
        for missing_id in missing_ids:
            errors.append(f"unknown_item_id:{missing_id}")
        # 去重保序
        dedup_errors = list(dict.fromkeys(errors))
        return checklist, algorithm, dedup_errors

    def preflight(self, overrides: Optional[Dict[str, Any]] = None) -> ControlActionResult:
        cfg, cfg_errors = self._build_run_config(overrides)
        if cfg_errors or cfg is None:
            return ControlActionResult(
                ok=False,
                http_status=400,
                payload={"ok": False, "errors": cfg_errors},
            )
        checklist, _, errors = self._evaluate_preflight(cfg, wait_sensors=False)
        if self._stop_latched or self.claw.is_stop_requested():
            errors = ["stop_latched_reset_required"] + [e for e in errors if e != "stop_latched_reset_required"]
        return ControlActionResult(
            ok=len(errors) == 0,
            http_status=200 if not errors else 400,
            payload={
                "ok": len(errors) == 0,
                "errors": errors,
                "selected_item_ids": [str(item.get("id")) for item in checklist],
                "checklist_path": str(cfg.checklist_path) if cfg.checklist_path else None,
                "strategy": cfg.strategy,
            },
        )

    def _apply_run_backends(self, cfg: TaskConfig, overrides: Optional[Dict[str, Any]]) -> None:
        opts = overrides or {}
        if self._iot_backend_factory is not None:
            backend = self._iot_backend_factory(cfg)
            self.claw.iot_backend = backend or UnavailableIotBackend()
        elif "iot_scenario" in opts or cfg.iot_scenario != "none":
            backend = build_simulated_iot_backend(
                cfg.iot_scenario,
                device_id=cfg.iot_device_id,
                metric=cfg.iot_metric,
                value_override=cfg.iot_value,
                clock_fn=self._clock_fn,
            )
            self.claw.iot_backend = backend or UnavailableIotBackend()

        if self._audio_backend_factory is not None:
            self.claw.audio_backend = self._audio_backend_factory(
                cfg.voice_port, cfg.voice_question, cfg.voice_timeout_s
            )
        elif "voice_port" in opts:
            if cfg.voice_port == "local_ipc":
                self.claw.audio_backend = VoiceInquiryAudioBackend(
                    LocalVoiceInquiryPort(),
                    prompt_override=cfg.voice_question,
                    min_timeout_s=cfg.voice_timeout_s,
                )

    def start(self, overrides: Optional[Dict[str, Any]] = None) -> ControlActionResult:
        with self._lock:
            if self._starting or self._state in (TaskState.RUNNING, TaskState.STOPPING):
                return ControlActionResult(
                    ok=False,
                    http_status=409,
                    payload={"ok": False, "error": "task_already_active", "status": self._status_locked()},
                )
            if self._stop_latched or self._state == TaskState.STOPPED or self.claw.is_stop_requested():
                return ControlActionResult(
                    ok=False,
                    http_status=409,
                    payload={
                        "ok": False,
                        "error": "stop_latched_reset_required",
                        "status": self._status_locked(),
                    },
                )
            self._starting = True

        try:
            cfg, cfg_errors = self._build_run_config(overrides)
            if cfg_errors or cfg is None:
                with self._lock:
                    self._last_preflight_errors = list(cfg_errors)
                    self._last_error = "invalid_start_parameters"
                    self._state = TaskState.FAILED
                return ControlActionResult(
                    ok=False,
                    http_status=400,
                    payload={"ok": False, "error": "invalid_start_parameters", "preflight_errors": cfg_errors},
                )

            checklist, algorithm, preflight_errors = self._evaluate_preflight(cfg, wait_sensors=True)
            with self._lock:
                # 在预检等待传感器期间可能收到了急停指令
                if self._stop_latched or self.claw.is_stop_requested():
                    return ControlActionResult(
                        ok=False,
                        http_status=409,
                        payload={
                            "ok": False,
                            "error": "stop_latched_reset_required",
                            "status": self._status_locked(),
                        },
                    )
                if preflight_errors:
                    self._last_preflight_errors = list(preflight_errors)
                    self._last_error = "preflight_failed"
                    self._state = TaskState.FAILED
                    return ControlActionResult(
                        ok=False,
                        http_status=400,
                        payload={
                            "ok": False,
                            "error": "preflight_failed",
                            "preflight_errors": preflight_errors,
                            "status": self._status_locked(),
                        },
                    )

                run_id = f"run_{time.strftime('%Y%m%d_%H%M%S', time.localtime(self._clock_fn()))}_{uuid.uuid4().hex[:6]}"
                out_dir = cfg.output_dir if cfg.output_dir.is_absolute() else (cfg.workspace_root / cfg.output_dir)
                run_dir = out_dir / run_id
                run_dir.mkdir(parents=True, exist_ok=True)
                evidence_log_path = run_dir / "evidence.jsonl"
                capture_dir = run_dir / "captures"
                report_path = run_dir / "report.json"

                self._apply_run_backends(cfg, overrides)
                self.claw.evidence_log_path = evidence_log_path
                self.claw.capture_dir = capture_dir
                iot_source = f"simulated:{cfg.iot_scenario}" if cfg.iot_scenario != "none" else (
                    "simulated" if getattr(self.claw.iot_backend, "is_simulated", False) else "configured_or_unavailable"
                )
                self.claw.provenance.update({
                    "run_id": run_id,
                    "mode": "agent",
                    "strategy": cfg.strategy,
                    "profile_path": str(cfg.profile_path) if cfg.profile_path else self.claw.provenance.get("profile_path"),
                    "map_path": str(cfg.map_path) if cfg.map_path else None,
                    "map_sha256": _compute_file_sha256(cfg.map_path),
                    "checklist_path": str(cfg.checklist_path) if cfg.checklist_path else None,
                    "checklist_sha256": _compute_file_sha256(cfg.checklist_path),
                    "algorithm_config_path": str(cfg.algorithm_config_path) if cfg.algorithm_config_path else None,
                    "algorithm_config_sha256": _compute_file_sha256(cfg.algorithm_config_path),
                    "voice_port": cfg.voice_port,
                    "iot_source": iot_source,
                })

                started_at = float(self._clock_fn())
                selected_ids = [str(item.get("id")) for item in checklist]
                self._last_preflight_errors = []
                self._last_error = None
                self._stop_reason = None
                self._state = TaskState.RUNNING
                self._active_item_start_idx = len(self.claw.emitted_evidences)
                self._active_run = {
                    "run_id": run_id,
                    "started_at": started_at,
                    "finished_at": None,
                    "strategy": cfg.strategy,
                    "checklist_path": str(cfg.checklist_path) if cfg.checklist_path else None,
                    "map_path": str(cfg.map_path) if cfg.map_path else None,
                    "item_ids": selected_ids,
                    "iot_source": iot_source,
                    "voice_port": cfg.voice_port,
                    "run_dir": str(run_dir),
                    "evidence_log_path": str(evidence_log_path),
                    "capture_dir": str(capture_dir),
                    "report_path": str(report_path),
                }

                if hasattr(self.claw, "set_edge_recenter_enabled"):
                    self.claw.set_edge_recenter_enabled(False if cfg.strategy == "fixed_glance" else None)

                agent_profile = {
                    **self.claw.profile,
                    "inspection_strategy": cfg.strategy,
                    "algorithm": algorithm,
                }
                worker = threading.Thread(
                    target=self._run_worker,
                    args=(run_id, agent_profile, checklist, report_path),
                    name=f"evibot-task-{run_id}",
                    daemon=True,
                )
                self._worker_thread = worker
                worker.start()
                return ControlActionResult(
                    ok=True,
                    http_status=202,
                    payload={"ok": True, "run_id": run_id, "status": self._status_locked()},
                )
        finally:
            with self._lock:
                self._starting = False

    def _run_worker(
        self,
        run_id: str,
        agent_profile: Dict[str, Any],
        checklist: List[dict],
        report_path: Path,
    ) -> None:
        error_msg: Optional[str] = None
        records: List[EvidenceRecord] = []
        try:
            agent = EvidenceAgent(
                self.claw,
                agent_profile,
                checklist,
                should_stop=self.claw.is_stop_requested,
            )
            records = agent.run()
        except Exception as exc:
            error_msg = f"{type(exc).__name__}:{exc}"
        finally:
            # 若已触发停止，确保底盘停稳并取消残留活跃项
            if self.claw.is_stop_requested() or self._stop_latched:
                self.claw.transport.publish_cmd_vel(0.0, 0.0)
            self.claw.set_active_item(None)

            finished_at = float(self._clock_fn())
            with self._lock:
                run_meta = dict(self._active_run or {"run_id": run_id, "started_at": finished_at})
                run_meta["finished_at"] = finished_at
                stopped = bool(self._stop_latched or self.claw.is_stop_requested())
                if stopped:
                    final_state = TaskState.STOPPED
                elif error_msg is not None:
                    final_state = TaskState.FAILED
                else:
                    final_state = TaskState.COMPLETED

                serialized_records = [_serialize_record(rec) for rec in records]
                report_data = {
                    "run_id": run_id,
                    "status": final_state.value,
                    "started_at": run_meta.get("started_at"),
                    "finished_at": finished_at,
                    "duration_s": round(max(0.0, finished_at - float(run_meta.get("started_at", finished_at))), 3),
                    "strategy": run_meta.get("strategy"),
                    "checklist_path": run_meta.get("checklist_path"),
                    "map_path": run_meta.get("map_path"),
                    "item_ids": run_meta.get("item_ids", []),
                    "stop_requested": stopped,
                    "stop_reason": self._stop_reason if stopped else None,
                    "error": error_msg,
                    "provenance": dict(self.claw.provenance),
                    "summary": summarize_records(serialized_records),
                    "records": serialized_records,
                }
                self._last_report = report_data
                self._last_error = error_msg
                self._active_run = run_meta
                self._state = final_state

            try:
                _atomic_write_json(report_path, report_data)
            except OSError:
                pass

    def stop(self, reason: str = "operator_stop") -> ControlActionResult:
        """非阻塞急停：立刻取消 Nav2 目标并发送零速，停止后锁定为 STOPPED 直到显式复位。"""
        with self._lock:
            self._stop_latched = True
            self._stop_reason = str(reason or "operator_stop")
            if self._state == TaskState.RUNNING:
                self._state = TaskState.STOPPING
            elif self._state != TaskState.STOPPING:
                self._state = TaskState.STOPPED

        # 绝不持锁执行硬件取消/零速发布，保证高并发下瞬时可达
        self.claw.request_stop()

        with self._lock:
            worker = self._worker_thread
        if worker is not None and worker.is_alive():
            worker.join(timeout=0.05)

        with self._lock:
            return ControlActionResult(
                ok=True,
                http_status=200,
                payload={"ok": True, "status": self._status_locked()},
            )

    def reset(self) -> ControlActionResult:
        """显式复位：解除停止锁存并回到 IDLE，绝不自动启动或续跑任务。"""
        with self._lock:
            if self._state == TaskState.RUNNING or self._starting:
                return ControlActionResult(
                    ok=False,
                    http_status=409,
                    payload={"ok": False, "error": "task_running_stop_first", "status": self._status_locked()},
                )
            worker = self._worker_thread

        if worker is not None and worker.is_alive():
            worker.join(timeout=2.0)

        with self._lock:
            if self._worker_thread is not None and self._worker_thread.is_alive():
                return ControlActionResult(
                    ok=False,
                    http_status=409,
                    payload={"ok": False, "error": "task_still_stopping", "status": self._status_locked()},
                )
            self._stop_latched = False
            self._stop_reason = None
            self._last_preflight_errors = []
            self._last_error = None
            self._active_run = None
            self._worker_thread = None
            self.claw.clear_stop()
            self.claw.set_active_item(None)
            self._state = TaskState.IDLE
            return ControlActionResult(
                ok=True,
                http_status=200,
                payload={"ok": True, "status": self._status_locked()},
            )

    def _relative_or_str(self, path: Optional[Path]) -> Optional[str]:
        if path is None:
            return None
        try:
            return str(Path(path).resolve().relative_to(self.base_config.workspace_root.resolve())).replace("\\", "/")
        except ValueError:
            return str(path)

    def _list_available_checklists(self) -> List[Dict[str, Any]]:
        data_dir = self.base_config.workspace_root / "data"
        if not data_dir.is_dir():
            return []
        entries: List[Dict[str, Any]] = []
        for path in sorted(data_dir.glob("checklist_*.yaml")):
            if path.name == "checklist_12.yaml":
                continue
            items, err = load_checklist_items(path)
            item_summaries = []
            if err is None:
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    item_summaries.append({
                        "id": str(it.get("id") or ""),
                        "target_id": str(it.get("target_id") or it.get("target") or ""),
                        "min_level": str(it.get("min_level") or ""),
                        "coord_status": str(it.get("coord_status") or ""),
                    })
            entries.append({
                "name": path.name,
                "path": f"data/{path.name}",
                "items": item_summaries,
            })
        return entries

    def _live_records_locked(self) -> List[Dict[str, Any]]:
        if self._active_run is None:
            if self._last_report is not None:
                return list(self._last_report.get("records") or [])
            return []
        if self._state in (TaskState.RUNNING, TaskState.STOPPING):
            slice_recs = list(self.claw.emitted_evidences[self._active_item_start_idx:])
            return [_serialize_record(rec) for rec in slice_recs]
        if self._last_report is not None and self._last_report.get("run_id") == self._active_run.get("run_id"):
            return list(self._last_report.get("records") or [])
        return []

    def _status_locked(self) -> Dict[str, Any]:
        pose = self.claw.transport.get_latest_pose()
        scan = self.claw.transport.get_latest_scan_sectors()
        battery = self.claw.get_battery_status()
        live_records = self._live_records_locked()
        active_run = dict(self._active_run) if self._active_run is not None else None
        if active_run is not None:
            active_run["completed_items"] = len(live_records)
            active_run["total_items"] = len(active_run.get("item_ids") or [])
            active_run["summary"] = summarize_records(live_records)
        return {
            "state": self._state.value,
            "stop_latched": bool(self._stop_latched or self.claw.is_stop_requested()),
            "stop_reason": self._stop_reason,
            "current_item_id": self.claw._active_item_id,
            "active_run": active_run,
            "preflight_errors": list(self._last_preflight_errors),
            "last_error": self._last_error,
            "transport_ready": bool(self.claw.transport.is_ready()),
            "vision_ready": bool(self.claw.vision_backend.is_ready()),
            "voice_ready": bool(self.claw.audio_backend.is_ready()),
            "battery": battery,
            "pose": asdict(pose) if pose is not None else None,
            "scan_sectors": scan,
            "last_capture": dict(self.claw._last_capture_meta) if self.claw._last_capture_meta else None,
            "default_config": {
                "checklist_path": self._relative_or_str(self.base_config.checklist_path),
                "map_path": self._relative_or_str(self.base_config.map_path),
                "strategy": self.base_config.strategy,
                "item_ids": list(self.base_config.item_ids),
                "iot_scenario": self.base_config.iot_scenario,
                "voice_port": self.base_config.voice_port,
            },
            "available_checklists": self._list_available_checklists(),
            "recent_runs": self.list_reports(limit=10),
        }

    def get_status(self) -> Dict[str, Any]:
        with self._lock:
            return self._status_locked()

    def get_health(self) -> Dict[str, Any]:
        with self._lock:
            return {
                "ok": True,
                "state": self._state.value,
                "stop_latched": bool(self._stop_latched or self.claw.is_stop_requested()),
                "robot_id": self.claw.limits.robot_id,
                "transport_ready": bool(self.claw.transport.is_ready()),
                "vision_ready": bool(self.claw.vision_backend.is_ready()),
                "voice_ready": bool(self.claw.audio_backend.is_ready()),
            }

    def list_reports(self, limit: int = 20) -> List[Dict[str, Any]]:
        out_dir = (
            self.base_config.output_dir
            if self.base_config.output_dir.is_absolute()
            else (self.base_config.workspace_root / self.base_config.output_dir)
        )
        if not out_dir.is_dir():
            return []
        reports: List[Dict[str, Any]] = []
        for report_file in sorted(out_dir.glob("*/report.json"), reverse=True):
            try:
                data = json.loads(report_file.read_text(encoding="utf-8"))
                reports.append({
                    "run_id": data.get("run_id") or report_file.parent.name,
                    "status": data.get("status"),
                    "started_at": data.get("started_at"),
                    "finished_at": data.get("finished_at"),
                    "duration_s": data.get("duration_s"),
                    "strategy": data.get("strategy"),
                    "item_ids": data.get("item_ids", []),
                    "stop_requested": data.get("stop_requested", False),
                    "summary": data.get("summary", {}),
                })
            except (OSError, json.JSONDecodeError):
                continue
            if len(reports) >= max(1, int(limit)):
                break
        return reports

    def get_report(self, run_id: Optional[str] = None) -> Optional[Dict[str, Any]]:
        with self._lock:
            if run_id is None:
                if self._active_run is not None and self._state in (TaskState.RUNNING, TaskState.STOPPING):
                    records = self._live_records_locked()
                    return {
                        "run_id": self._active_run["run_id"],
                        "status": self._state.value,
                        "started_at": self._active_run.get("started_at"),
                        "finished_at": None,
                        "duration_s": round(max(0.0, self._clock_fn() - float(self._active_run["started_at"])), 3),
                        "strategy": self._active_run.get("strategy"),
                        "checklist_path": self._active_run.get("checklist_path"),
                        "map_path": self._active_run.get("map_path"),
                        "item_ids": self._active_run.get("item_ids", []),
                        "stop_requested": bool(self._stop_latched or self.claw.is_stop_requested()),
                        "stop_reason": self._stop_reason,
                        "error": self._last_error,
                        "provenance": dict(self.claw.provenance),
                        "summary": summarize_records(records),
                        "records": records,
                    }
                if self._last_report is not None:
                    return dict(self._last_report)

        out_dir = (
            self.base_config.output_dir
            if self.base_config.output_dir.is_absolute()
            else (self.base_config.workspace_root / self.base_config.output_dir)
        )
        if not out_dir.is_dir():
            return None
        if run_id:
            safe_id = Path(run_id).name
            target = out_dir / safe_id / "report.json"
            if not target.is_file():
                return None
            return json.loads(target.read_text(encoding="utf-8"))
        for report_file in sorted(out_dir.glob("*/report.json"), reverse=True):
            try:
                return json.loads(report_file.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
        return None
