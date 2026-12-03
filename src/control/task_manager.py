"""统一任务控制管理器：负责启动预检、多 ID 串联巡检、非阻塞急停与复位状态仲裁。"""

from dataclasses import asdict, dataclass, field
from enum import Enum
import hashlib
import json
import math
import os
import re
import subprocess
from pathlib import Path
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import uuid

from src.agent.agent import EvidenceAgent, snapshot
from src.robotclaw.backends import AudioInteractionBackend, IotBackend, UnavailableIotBackend
from src.robotclaw.interface import EvidenceLevel, EvidenceRecord, NavigationMode, Pose2D
from src.robotclaw.ros2_claw import (
    Ros2RobotClaw,
    VoiceInquiryAudioBackend,
    _compute_file_sha256,
)
from src.robotclaw.voice_inquiry_ipc import LocalVoiceInquiryPort
from . import extras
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


def _local_ip() -> str:
    try:
        import socket
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            s.connect(("8.8.8.8", 80))
            return s.getsockname()[0]
        finally:
            s.close()
    except OSError:
        return "127.0.0.1"


def _hostname() -> str:
    try:
        import socket
        return socket.gethostname()
    except OSError:
        return "unknown"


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
        self._voice_alert_lock = threading.Lock()
        self._manual_nav: Dict[str, Any] = {"active": False}
        self._announce_cfg = {"quiet_from": 22, "quiet_to": 7, "quiet_min_priority": "high"}
        self._announces: list = []
        self._last_seen_item: Optional[str] = None
        self._notify = self._load_notify()
        self._power = self._load_power_guard()
        self._power_state: Dict[str, Any] = {"level": "normal", "last_action": None, "last_action_at_s": None}
        self._reversing = False
        self._paused: Dict[str, Any] = {"active": False, "remaining": [], "completed": 0,
                                        "total": 0, "parent_run_id": None, "paused_at_s": None}
        self._site = self._load_site()
        self._schedule = self._load_schedule()
        self._schedule_thread = threading.Thread(target=self._schedule_loop,
                                                 name="schedule", daemon=True)
        self._schedule_thread.start()
        threading.Thread(target=self._guard_loop, name="power-guard", daemon=True).start()
        threading.Thread(target=self._help_watch_loop, name="help-watch", daemon=True).start()

    def _results_root(self) -> Path:
        out_dir = self.base_config.output_dir
        if not out_dir.is_absolute():
            out_dir = self.base_config.workspace_root / out_dir
        if out_dir.name == "runs":
            return out_dir.parent
        return self.base_config.workspace_root / "results"

    def _voice_alert_root(self) -> Path:
        return self._results_root() / "voice-alerts"

    @staticmethod
    def _voice_alert_payload(payload: Dict[str, Any]) -> Dict[str, Any]:
        allowed = {"event_id", "session_id", "request_id", "item_id", "transcript", "help_state", "scene"}
        if not isinstance(payload, dict) or set(payload) - allowed:
            raise ValueError("voice_alert_fields_invalid")
        normalized = {}
        for key, limit in (("event_id", 128), ("session_id", 128), ("request_id", 128),
                           ("item_id", 128), ("transcript", 8000)):
            value = payload.get(key, "")
            if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 and not (key == "transcript" and c in "\n\t") for c in value):
                raise ValueError("voice_alert_" + key + "_invalid")
            if key in ("event_id", "transcript") and not value.strip():
                raise ValueError("voice_alert_" + key + "_required")
            try:
                value.encode("utf-8")
            except UnicodeError:
                raise ValueError("voice_alert_" + key + "_invalid") from None
            normalized[key] = value
        if payload.get("help_state") != "needs_help":
            raise ValueError("voice_alert_requires_explicit_help")
        normalized["help_state"] = "needs_help"
        scene = payload.get("scene")
        if scene is not None:
            if not isinstance(scene, dict) or set(scene) - {"capture_id", "image_sha256", "captured_at_s"}:
                raise ValueError("voice_alert_scene_reference_invalid")
            capture_id = scene.get("capture_id", "")
            digest = scene.get("image_sha256", "")
            captured = scene.get("captured_at_s")
            if (not isinstance(capture_id, str) or not 0 < len(capture_id) <= 128
                    or any(ord(c) < 32 for c in capture_id)
                    or not isinstance(digest, str) or len(digest) != 64
                    or any(c not in "0123456789abcdef" for c in digest)
                    or type(captured) not in (int, float) or not math.isfinite(captured) or captured <= 0):
                raise ValueError("voice_alert_scene_reference_invalid")
            try:
                capture_id.encode("utf-8")
            except UnicodeError:
                raise ValueError("voice_alert_scene_reference_invalid") from None
            normalized["scene"] = {"capture_id": capture_id, "image_sha256": digest, "captured_at_s": captured}
        else:
            normalized["scene"] = None
        return normalized

    def _voice_alert_path(self, event_id: str) -> Path:
        name = hashlib.sha256(event_id.encode("utf-8")).hexdigest() + ".json"
        return self._voice_alert_root() / name

    @staticmethod
    def _sync_voice_alert_directory(directory: Path) -> None:
        if os.name == "posix":
            directory_fd = os.open(str(directory), os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)

    @staticmethod
    def _voice_alert_receipt(record: Dict[str, Any], duplicate: bool = False) -> Dict[str, Any]:
        return {"ok": True, "status": "accepted", "accepted": True, "durable": True,
                "event_id": record["event_id"], "alert_id": record["alert_id"],
                "received_at_s": record["received_at_s"], "duplicate": duplicate,
                "payload_sha256": record["payload_sha256"],
                "meaning": "website_recorded_only",
                "staff_acknowledged": bool(record.get("staff_acknowledged"))}

    @classmethod
    def _read_voice_alert(cls, path: Path) -> Dict[str, Any]:
        if path.is_symlink() or path.stat().st_size > 65536:
            raise ValueError("voice_alert_record_invalid")
        record = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(record, dict) or record.get("schema_version") != "voice-help-alert-v1":
            raise ValueError("voice_alert_record_invalid")
        normalized = cls._voice_alert_payload({key: record.get(key) for key in (
            "event_id", "session_id", "request_id", "item_id", "transcript", "help_state", "scene")})
        digest = hashlib.sha256(json.dumps(normalized, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")).hexdigest()
        if (record.get("payload_sha256") != digest or not isinstance(record.get("alert_id"), str)
                or not record["alert_id"] or type(record.get("received_at_s")) not in (int, float)
                or not math.isfinite(record["received_at_s"])):
            raise ValueError("voice_alert_record_invalid")
        return record

    def accept_voice_alert(self, payload: Dict[str, Any]) -> ControlActionResult:
        try:
            normalized = self._voice_alert_payload(payload)
        except ValueError as exc:
            return ControlActionResult(False, 400, {"ok": False, "accepted": False, "durable": False, "error": str(exc)})
        canonical = json.dumps(normalized, ensure_ascii=False, sort_keys=True, allow_nan=False).encode("utf-8")
        payload_digest = hashlib.sha256(canonical).hexdigest()
        with self._voice_alert_lock:
            target = self._voice_alert_path(normalized["event_id"])
            pending = target.with_name("." + target.name + "." + uuid.uuid4().hex + ".tmp")
            try:
                if target.exists():
                    record = self._read_voice_alert(target)
                    if record.get("payload_sha256") != payload_digest:
                        return ControlActionResult(False, 409, {"ok": False, "accepted": False, "durable": False,
                            "error": "voice_alert_event_id_conflict", "event_id": normalized["event_id"]})
                    self._sync_voice_alert_directory(target.parent)
                    return ControlActionResult(True, 200, self._voice_alert_receipt(record, duplicate=True))
                target.parent.mkdir(parents=True, exist_ok=True)
                record = {**normalized, "schema_version": "voice-help-alert-v1", "alert_id": uuid.uuid4().hex,
                          "received_at_s": self._clock_fn(), "payload_sha256": payload_digest,
                          "staff_acknowledged": False}
                raw = json.dumps(record, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
                with pending.open("xb") as stream:
                    os.chmod(pending, 0o600)
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(pending, target)
                self._sync_voice_alert_directory(target.parent)
                self._announce("已向网页端推送求助信息", "high", kind="alert")
                try:
                    self._push_alert(record)
                except Exception:  # noqa: BLE001
                    pass
                return ControlActionResult(True, 201, self._voice_alert_receipt(record))
            except (OSError, ValueError, KeyError, TypeError):
                return ControlActionResult(False, 503, {"ok": False, "accepted": False, "durable": False,
                    "event_id": normalized["event_id"], "error": "voice_alert_storage_unconfirmed"})
            finally:
                try:
                    pending.unlink(missing_ok=True)
                except OSError:
                    pass

    def get_voice_alert(self, event_id: str) -> Optional[Dict[str, Any]]:
        if not isinstance(event_id, str) or not 0 < len(event_id) <= 128:
            return None
        with self._voice_alert_lock:
            try:
                record = self._read_voice_alert(self._voice_alert_path(event_id))
                if record.get("event_id") != event_id:
                    return None
                self._sync_voice_alert_directory(self._voice_alert_root())
                return self._voice_alert_receipt(record, duplicate=True)
            except (OSError, ValueError, KeyError, TypeError):
                return None

    def _push_alert(self, record: Dict[str, Any]) -> None:
        text = record.get("transcript") or ""
        room = record.get("item_id") or ""
        self._push("**【巡检求助】** %s\n> %s\n网页已记录，待值班确认。" % (room or "现场", text[:300]))

    def list_voice_alerts(self, limit: int = 20) -> List[Dict[str, Any]]:
        with self._voice_alert_lock:
            records = []
            maximum = max(1, min(int(limit), 100))
            candidates = []
            for file in self._voice_alert_root().glob("*.json"):
                try:
                    candidates.append((file.stat().st_mtime_ns, file))
                except OSError:
                    continue
            # Status polling reads a bounded number of event bodies; old files remain auditable.
            for _, file in sorted(candidates, key=lambda entry: entry[0], reverse=True)[:maximum * 2]:
                try:
                    records.append(self._read_voice_alert(file))
                except (OSError, ValueError, TypeError):
                    continue
            records.sort(key=lambda r: r.get("received_at_s", 0), reverse=True)
            return records[:maximum]

    def acknowledge_voice_alert(self, event_id: str) -> ControlActionResult:
        """Mark one stored alert as seen by staff. Idempotent."""
        if not isinstance(event_id, str) or not 0 < len(event_id) <= 128:
            return ControlActionResult(False, 400, {"ok": False, "error": "voice_alert_event_id_invalid"})
        with self._voice_alert_lock:
            target = self._voice_alert_path(event_id)
            try:
                if not target.exists():
                    return ControlActionResult(False, 404, {"ok": False, "error": "voice_alert_not_found"})
                record = self._read_voice_alert(target)
                if record.get("event_id") != event_id:
                    return ControlActionResult(False, 404, {"ok": False, "error": "voice_alert_not_found"})
                if record.get("staff_acknowledged"):
                    return ControlActionResult(True, 200, {**self._voice_alert_receipt(record, True),
                                                           "already": True})
                record["staff_acknowledged"] = True
                record["acknowledged_at_s"] = self._clock_fn()
                raw = json.dumps(record, ensure_ascii=False, allow_nan=False, indent=2).encode("utf-8")
                pending = target.with_name("." + target.name + "." + uuid.uuid4().hex + ".tmp")
                try:
                    with pending.open("xb") as stream:
                        os.chmod(pending, 0o600)
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    os.replace(pending, target)
                    self._sync_voice_alert_directory(target.parent)
                finally:
                    try:
                        pending.unlink(missing_ok=True)
                    except OSError:
                        pass
                return ControlActionResult(True, 200, self._voice_alert_receipt(record))
            except (OSError, ValueError, KeyError, TypeError):
                return ControlActionResult(False, 503, {"ok": False, "error": "voice_alert_storage_unconfirmed"})

    def _auto_return_home(self) -> bool:
        """巡检结束后回窝：默认关闭，需在站点设置中开启 `auto_return_home`。"""
        if not (self._site or {}).get("auto_return_home"):
            return False
        home = self.get_home_pose().get("home")
        if not home:
            return False
        try:
            goal = Pose2D(float(home["x"]), float(home["y"]), float(home["theta"]))
        except (KeyError, TypeError, ValueError):
            return False
        res = self.goto_home()
        return bool(res.get("ok"))

    def _reverse_out(self, max_distance: float = 0.60, target_front: float = 0.55) -> bool:
        """贴障碍时低速倒车，直到前方净空达到目标值。

        不走 move_to，避免被前向安全检查挡住（前方有墙时连倒车都会被拒）。
        没有后向雷达，因此限速 0.08 m/s、限距 max_distance、限时 8 s，并先查左右净空。
        """
        import math
        scan = self.claw.transport.get_latest_scan_sectors() or {}
        for side in ("left_min_m", "right_min_m"):
            value = scan.get(side)
            if isinstance(value, (int, float)) and value < 0.20:
                return False
        start = self.claw.transport.get_latest_pose()
        if start is None:
            return False
        self._announce("倒车请注意", "high", kind="reverse")
        self._reversing = True
        beep_stop = self._beep_loop(0.45)
        clear_hits = 0
        try:
            for _ in range(120):
                if self._stop_latched or self.claw.is_stop_requested():
                    break
                now = self.claw.transport.get_latest_pose()
                if now is None:
                    break
                travelled = math.hypot(now.x - start.x, now.y - start.y)
                front = (self.claw.transport.get_latest_scan_sectors() or {}).get("front_min_m")
                if isinstance(front, (int, float)) and front >= target_front and travelled > 0.05:
                    clear_hits += 1
                    if clear_hits >= 3:      # 连续三次采样都够，避免单帧噪声
                        return True
                else:
                    clear_hits = 0
                if travelled >= max_distance:
                    break
                self.claw.transport.publish_cmd_vel(-0.06, 0.0)
                time.sleep(0.1)
        finally:
            self._reversing = False
            beep_stop.set()
            self.claw.transport.publish_cmd_vel(0.0, 0.0)
        front = (self.claw.transport.get_latest_scan_sectors() or {}).get("front_min_m")
        return bool(isinstance(front, (int, float)) and front >= target_front * 0.9)

    def demo_reverse(self, seconds: float = 5.0) -> Dict[str, Any]:
        """演示用：不判断障碍，直接低速倒车固定时长，用于展示屏幕与滴声。"""
        if self._state == TaskState.RUNNING or self._manual_nav.get("active"):
            return {"ok": False, "error": "busy"}
        scan = self.claw.transport.get_latest_scan_sectors() or {}
        for side in ("left_min_m", "right_min_m"):
            value = scan.get(side)
            if isinstance(value, (int, float)) and value < 0.25:
                return {"ok": False, "error": "side_blocked"}

        def worker():
            self._reversing = True
            beep_stop = self._beep_loop(0.45, max_seconds=seconds + 2)
            self._announce("倒车请注意", "high", kind="reverse")
            start = self.claw.transport.get_latest_pose()
            try:
                deadline = time.time() + seconds
                while time.time() < deadline and not self._stop_latched and not self.claw.is_stop_requested():
                    self.claw.transport.publish_cmd_vel(-0.06, 0.0)
                    time.sleep(0.1)
            finally:
                self.claw.transport.publish_cmd_vel(0.0, 0.0)
                self._reversing = False
                beep_stop.set()
                end = self.claw.transport.get_latest_pose()
                moved = 0.0
                if start and end:
                    import math
                    moved = math.hypot(end.x - start.x, end.y - start.y)
                self._manual_nav.update({"item_id": "demo_reverse", "name": "演示倒车",
                                         "backed_off": True, "reverse_moved_m": round(moved, 2),
                                         "front_after_m": (self.claw.transport.get_latest_scan_sectors() or {}).get("front_min_m")})
        threading.Thread(target=worker, name="demo-reverse", daemon=True).start()
        return {"ok": True, "seconds": seconds}

    def _reverse_into_home(self, distance: float = 0.60) -> bool:
        """直线倒车入位：只倒固定短距，带侧向净空、急停与超时保护。"""
        import math
        scan = self.claw.transport.get_latest_scan_sectors() or {}
        for side in ("left_min_m", "right_min_m"):
            value = scan.get(side)
            if isinstance(value, (int, float)) and value < 0.18:
                return False
        start = self.claw.transport.get_latest_pose()
        if start is None:
            return False
        self._announce("倒车请注意", "high", kind="reverse")
        self._say("reverse")
        self._reversing = True
        beep_stop = self._beep_loop(0.45, max_seconds=distance / 0.05 + 4)
        try:
            deadline = time.time() + distance / 0.05 + 3.0
            while time.time() < deadline and not self._stop_latched and not self.claw.is_stop_requested():
                now = self.claw.transport.get_latest_pose()
                if now is None:
                    break
                if math.hypot(now.x - start.x, now.y - start.y) >= distance:
                    break
                scan = self.claw.transport.get_latest_scan_sectors() or {}
                left, right = scan.get("left_min_m"), scan.get("right_min_m")
                if isinstance(left, (int, float)) and left < 0.15:
                    break
                if isinstance(right, (int, float)) and right < 0.15:
                    break
                self.claw.transport.publish_cmd_vel(-0.05, 0.0)
                time.sleep(0.1)
        finally:
            self._reversing = False
            beep_stop.set()
            self.claw.transport.publish_cmd_vel(0.0, 0.0)
        end = self.claw.transport.get_latest_pose()
        moved = math.hypot(end.x - start.x, end.y - start.y) if end else 0.0
        self._manual_nav.update({"backed_off": True, "reverse_moved_m": round(moved, 2)})
        return moved >= distance * 0.6

    def goto_home(self) -> Dict[str, Any]:
        """回窝：导航到窝点位姿（不做前置点、不做倒车）。"""
        home = self.get_home_pose().get("home")
        if not home:
            return {"ok": False, "error": "home_not_set"}
        goal = Pose2D(float(home["x"]), float(home["y"]), float(home["theta"]))
        res = self._goto_pose(goal, "home", "窝点", blocking=True)
        front = (self.claw.transport.get_latest_scan_sectors() or {}).get("front_min_m")
        self._manual_nav.update({"aligned": False, "front_after_m": front, "backed_off": False})
        if self._manual_nav.get("reached"):
            self._announce("已回到窝点", "mid", kind="home")
            self._say("home")
        return res

    def _goto_pose(self, goal: Pose2D, item_id: str, name: str, *, blocking: bool = False) -> Dict[str, Any]:
        if self._manual_nav.get("active"):
            return {"ok": False, "error": "manual_nav_busy"}
        if self._state == TaskState.RUNNING or self._starting:
            return {"ok": False, "error": "inspection_running"}
        self._manual_nav = {"active": True, "item_id": item_id, "name": name,
                            "target": {"x": goal.x, "y": goal.y, "theta": goal.theta},
                            "started_at_s": self._clock_fn(), "result": None}

        def worker():
            try:
                res = self.claw.move_to(goal, NavigationMode.CAREFUL)
                self._manual_nav.update({
                    "active": False, "reached": bool(getattr(res, "reached", False)),
                    "error": getattr(res, "error_message", None),
                    "final_pose": {"x": res.final_pose.x, "y": res.final_pose.y, "theta": res.final_pose.theta}
                    if getattr(res, "final_pose", None) else None,
                    "finished_at_s": self._clock_fn()})
            except Exception as exc:  # noqa: BLE001
                self._manual_nav.update({"active": False, "reached": False,
                                         "error": "manual_nav_failed:%s" % type(exc).__name__,
                                         "finished_at_s": self._clock_fn()})
        if blocking:
            worker()
        else:
            threading.Thread(target=worker, name="manual-nav", daemon=True).start()
        return {"ok": True, "item_id": item_id, "target": self._manual_nav["target"]}

    def goto_pose(self, pose: Any) -> Dict[str, Any]:
        """导航到任意位姿（现场调试用）。"""
        if not isinstance(pose, dict):
            return {"ok": False, "error": "pose_invalid"}
        try:
            goal = Pose2D(float(pose["x"]), float(pose["y"]), float(pose.get("theta", 0.0)))
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "error": "pose_invalid"}
        return self._goto_pose(goal, "pose", "指定点")

    def goto_item(self, item_id: Any) -> Dict[str, Any]:
        """Manually navigate to one checklist item's pose (no evidence collection)."""
        if self._manual_nav.get("active"):
            return {"ok": False, "error": "manual_nav_busy"}
        if self._state == TaskState.RUNNING or self._starting:
            return {"ok": False, "error": "inspection_running"}
        items, err = load_checklist_items(self.base_config.checklist_path)
        if err:
            return {"ok": False, "error": err}
        target = next((it for it in items if it.get("id") == item_id), None)
        if target is None:
            return {"ok": False, "error": "item_not_found"}
        pose = target.get("pose") or {}
        try:
            goal = Pose2D(float(pose["x"]), float(pose["y"]), float(pose["theta"]))
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "error": "item_pose_invalid"}

        return self._goto_pose(goal, item_id, target.get("name") or item_id)

    # ---------------------------------------------------------- 对话求助监听

    HELP_KEYWORDS = ("需要帮助", "帮帮我", "救救我", "救命", "起不来", "摔", "摔倒",
                     "不舒服", "难受", "疼", "动不了", "叫救护车", "头晕")

    def _help_seen_path(self) -> Path:
        return self._results_root() / ".help_seen.json"

    def _load_help_seen(self) -> set:
        try:
            data = json.loads(self._help_seen_path().read_text(encoding="utf-8"))
            return set(data) if isinstance(data, list) else set()
        except (OSError, ValueError):
            return set()

    def _save_help_seen(self, seen: set) -> None:
        try:
            extras.atomic_write(self._help_seen_path(),
                                json.dumps(sorted(seen)[-500:], ensure_ascii=False).encode("utf-8"))
        except OSError:
            pass

    def _help_watch_loop(self) -> None:
        """扫描语音会话记录，识别到求助就写网页告警（只在本地判断，不调用外部服务）。"""
        seen = self._load_help_seen()
        root = self._results_root() / "audio-day1"
        while True:
            time.sleep(3.0)
            try:
                for path in root.glob("wake-chat-*/dialogues/chat/*/dialogue.json"):
                    if not path.is_file():
                        continue
                    try:
                        data = json.loads(path.read_text(encoding="utf-8"))
                    except (OSError, ValueError):
                        continue
                    for index, turn in enumerate(data.get("turns") or []):
                        text = str(turn.get("human_transcript") or "").strip()
                        if not text or not any(k in text for k in self.HELP_KEYWORDS):
                            continue
                        key = "%s#%d" % (path.parent.name, index)
                        if key in seen:
                            continue
                        seen.add(key)
                        self._save_help_seen(seen)
                        record = {
                            "event_id": "chat-" + key,
                            "item_id": "voice_chat",
                            "transcript": text[:500],
                            "help_state": "needs_help",
                        }
                        try:
                            self.accept_voice_alert(record)
                        except Exception:  # noqa: BLE001
                            pass
            except Exception:  # noqa: BLE001
                pass

    # ---------------------------------------------------------- 提示音

    def _beep_path(self) -> Path:
        return self._results_root() / "beep.wav"

    def _ensure_beep(self) -> Optional[Path]:
        """生成 880 Hz / 150 ms 提示音（不依赖外部文件）。"""
        path = self._beep_path()
        if path.is_file():
            return path
        try:
            import math
            import struct
            import wave
            path.parent.mkdir(parents=True, exist_ok=True)
            rate, dur = 16000, 0.15
            frames = bytearray()
            for i in range(int(rate * dur)):
                env = min(1.0, i / (rate * 0.01), (rate * dur - i) / (rate * 0.03))
                frames += struct.pack("<h", int(12000 * env * math.sin(2 * math.pi * 880 * i / rate)))
            with wave.open(str(path), "wb") as wav:
                wav.setnchannels(1); wav.setsampwidth(2); wav.setframerate(rate)
                wav.writeframes(bytes(frames))
            return path
        except (OSError, ValueError):
            return None

    def _start_alarm(self, interval: float = 1.0) -> None:
        """急停/中断报警滴声，直到复位或重新开始。"""
        if getattr(self, "_alarm_stop", None):
            return
        self._alarm_stop = self._beep_loop(interval, max_seconds=1800)

    def _stop_alarm(self) -> None:
        ev = getattr(self, "_alarm_stop", None)
        if ev:
            ev.set()
        self._alarm_stop = None

    def _stop_all_beeps(self) -> None:
        for ev in list(getattr(self, "_beep_stops", [])):
            ev.set()
        self._beep_stops = []

    def _say(self, name: str) -> bool:
        """播放预生成的语音提示（预录音频，运行时不联网）。"""
        key = str(name or "").strip()
        if not re.fullmatch(r"[a-zA-Z0-9_-]{1,32}", key):
            return False
        path = self._results_root() / "announce" / f"{key}.wav"
        if not path.is_file():
            return False

        def run() -> None:
            try:
                subprocess.run(
                    ["aplay", "-q", str(path)],
                    timeout=8.0,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
            except (OSError, subprocess.SubprocessError):
                pass

        threading.Thread(target=run, name=f"say-{key}", daemon=True).start()
        return True

    def _beep_loop(self, interval: float = 0.45, max_seconds: float = 15.0) -> threading.Event:
        """持续滴声，带硬上限，避免忘记停止时一直响。"""
        stop = threading.Event()
        deadline = time.time() + max_seconds
        self._beep_stops = getattr(self, "_beep_stops", [])
        self._beep_stops.append(stop)

        def run():
            path = self._ensure_beep()
            if path is None:
                return
            while not stop.is_set() and time.time() < deadline:
                try:
                    subprocess.run(["aplay", "-q", str(path)], timeout=2.0,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except (OSError, subprocess.SubprocessError):
                    return
                stop.wait(interval)

        threading.Thread(target=run, name="beep-loop", daemon=True).start()
        return stop

    def _motion_beep_loop(self) -> None:
        """巡检中仅在真实移动时滴声；静止（拍照/问询）自动静音。"""
        import math
        while self._state == TaskState.RUNNING:
            a = self.claw.transport.get_latest_pose()
            time.sleep(0.9)
            b = self.claw.transport.get_latest_pose()
            if a is None or b is None:
                continue
            if self._state != TaskState.RUNNING:
                break
            if math.hypot(b.x - a.x, b.y - a.y) > 0.03:
                self._beep(1)

    def _beep(self, times: int = 1) -> None:
        """短提示音；失败静默，不影响主流程。"""
        path = self._ensure_beep()
        if path is None:
            return
        def run():
            for _ in range(max(1, times)):
                try:
                    subprocess.run(["aplay", "-q", str(path)], timeout=2.0,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                except (OSError, subprocess.SubprocessError):
                    return
                time.sleep(0.28)
        threading.Thread(target=run, name="beep", daemon=True).start()

    # ---------------------------------------------------------- 巡检播报

    PRIORITY_RANK = {"low": 1, "mid": 2, "high": 3}

    def _in_quiet_hours(self) -> bool:
        try:
            hour = time.localtime().tm_hour
        except (OSError, ValueError):
            return False
        start = int(self._announce_cfg.get("quiet_from", 22))
        end = int(self._announce_cfg.get("quiet_to", 7))
        return (hour >= start or hour < end) if start > end else (start <= hour < end)

    def _announce(self, text: str, priority: str = "mid", *, kind: str = "state") -> None:
        quiet = self._in_quiet_hours()
        min_rank = self.PRIORITY_RANK.get(str(self._announce_cfg.get("quiet_min_priority", "high")), 3)
        suppressed = quiet and self.PRIORITY_RANK.get(priority, 2) < min_rank
        entry = {"text": text, "priority": priority, "kind": kind,
                 "at_s": self._clock_fn(), "quiet": quiet, "suppressed": suppressed}
        self._announces.append(entry)
        if len(self._announces) > 30:
            del self._announces[:-30]

    def get_announces(self, since_s: Optional[float] = None) -> Dict[str, Any]:
        items = self._announces
        if since_s:
            items = [a for a in items if a.get("at_s", 0) >= since_s]
        return {"ok": True, "announces": list(items)}

    # ---------------------------------------------------------- 通知配置

    # ---------------------------------------------------------- 变化检测

    CAPTURE_RE = re.compile(r"^(?P<target>.+?)_\d{8}_\d{6}_\d{4}_rgb\.png$")

    def _run_report(self, run_dir: Path) -> Optional[Dict[str, Any]]:
        path = run_dir / "report.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return data if isinstance(data, dict) else None

    def _capture_of(self, record: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        details = record.get("details") or {}
        cap = details.get("capture")
        if isinstance(cap, dict) and cap.get("rgb_path"):
            return cap
        for step in (details.get("trace") or []):
            result = step.get("result") or {}
            cap = result.get("capture")
            if isinstance(cap, dict) and cap.get("rgb_path"):
                return cap
        return None

    def _runs_sorted(self) -> List[Path]:
        root = self._results_root() / "runs"
        dirs = [d for d in root.glob("run_*") if d.is_dir()]
        def key(d: Path) -> float:
            rep = self._run_report(d) or {}
            return float(rep.get("started_at") or 0)
        return sorted(dirs, key=key)

    def build_changes(self, run_id: Optional[str] = None) -> Dict[str, Any]:
        runs = self._runs_sorted()
        if not runs:
            return {"ok": True, "run_id": None, "changes": []}
        if run_id:
            current_idx = next((i for i, d in enumerate(runs) if d.name == run_id), None)
            if current_idx is None:
                return {"ok": False, "error": "run_not_found"}
        else:
            current_idx = len(runs) - 1
        current = runs[current_idx]
        report = self._run_report(current) or {}
        previous_runs = runs[:current_idx][::-1]

        prev_index: Dict[str, Dict[str, Any]] = {}
        for prev in previous_runs:
            prev_report = self._run_report(prev) or {}
            for record in prev_report.get("records") or []:
                cap = self._capture_of(record)
                if not cap:
                    continue
                m = self.CAPTURE_RE.match(Path(cap.get("rgb_path", "")).name)
                if not m:
                    continue
                prev_index.setdefault(m.group("target"), {"run": prev.name, "capture": cap})

        changes = []
        for record in report.get("records") or []:
            cap = self._capture_of(record)
            if not cap:
                continue
            m = self.CAPTURE_RE.match(Path(cap.get("rgb_path", "")).name)
            if not m:
                continue
            target = m.group("target")
            prev = prev_index.get(target)
            if not prev:
                continue
            pose_a = (prev["capture"].get("pose") or {})
            pose_b = (cap.get("pose") or {})
            if pose_a and pose_b:
                dist = ((pose_a.get("x", 0) - pose_b.get("x", 0)) ** 2 +
                        (pose_a.get("y", 0) - pose_b.get("y", 0)) ** 2) ** 0.5
                if dist > 0.3:
                    changes.append({"target": target, "item_id": record.get("item_id"),
                                    "status": "pose_mismatch", "distance_m": round(dist, 2)})
                    continue
            diff = extras.diff_images(Path(prev["capture"]["rgb_path"]), Path(cap["rgb_path"]))
            if diff and diff.get("bbox"):
                box = diff["bbox"]
                area = max(0.0, (box[2] - box[0]) * (box[3] - box[1]))
                if area > 0.6:
                    changes.append({"target": target, "item_id": record.get("item_id"),
                                    "status": "pose_mismatch",
                                    "distance_m": round(area * 100, 1),
                                    "note": "diff_area_too_large"})
                    continue
            if diff is None:
                changes.append({"target": target, "item_id": record.get("item_id"),
                                "status": "diff_unavailable"})
                continue
            changes.append({"target": target, "item_id": record.get("item_id"),
                            "status": "ok", "level": diff.get("level"),
                            "changed_ratio": diff.get("changed_ratio"),
                            "bbox": diff.get("bbox"),
                            "before": prev["capture"]["rgb_path"],
                            "after": cap["rgb_path"],
                            "before_run": prev["run"]})

        out = {"ok": True, "run_id": current.name, "changes": changes}
        path = self._results_root() / "changes" / (current.name + ".json")
        extras.atomic_write(path, json.dumps(out, ensure_ascii=False, indent=2).encode("utf-8"))
        return out

    def daily_report(self, day: Optional[str] = None) -> Dict[str, Any]:
        """汇总当天巡检与求助，生成单文件 HTML。"""
        day = day or time.strftime("%Y-%m-%d")
        runs_root = self._results_root() / "runs"
        runs, points, abnormal = 0, 0, 0
        report_files = []
        for path in sorted(runs_root.glob("run_*/report.json")):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            started = data.get("started_at") or 0
            if time.strftime("%Y-%m-%d", time.localtime(started)) != day:
                continue
            runs += 1
            summary = data.get("summary") or {}
            points += int(summary.get("total_items") or 0)
            abnormal += int(summary.get("l3_count") or 0)
            report_files.append((path, data))

        alerts = []
        for record in self.list_voice_alerts(limit=50):
            received = record.get("received_at_s") or 0
            if time.strftime("%Y-%m-%d", time.localtime(received)) == day:
                alerts.append(record)

        change_rows = []
        today_runs = [path.parent.name for path, _ in report_files][-3:]
        for rid in today_runs:
            try:
                result = self.build_changes(rid)
            except Exception:  # noqa: BLE001
                continue
            for item in result.get("changes") or []:
                if item.get("status") == "pose_mismatch":
                    why = ("画面差异过大，可能不在同一位置" if item.get("note") == "diff_area_too_large"
                           else "两次巡检位置差 %.2f m" % (item.get("distance_m") or 0))
                    change_rows.append(
                        '<div class="row"><div class="t">%s · 未做比较</div>'
                        '<div class="d">%s</div></div>'
                        % (item.get("item_id") or item.get("target"), why))
                    continue
                if item.get("status") != "ok" or item.get("level") == "none":
                    continue
                before = extras.thumb_data_uri(Path(item["before"]))
                after = extras.thumb_data_uri(Path(item["after"]))
                imgs = ""
                if before and after:
                    imgs = ('<div style="display:flex;gap:8px;margin-top:8px">'
                            '<img src="%s" style="width:132px;border-radius:8px">'
                            '<img src="%s" style="width:132px;border-radius:8px"></div>' % (before, after))
                change_rows.append(
                    '<div class="row%s"><div class="t">%s · %s</div>'
                    '<div class="d">变化面积 %.1f%%，与 %s 那轮相比</div>%s</div>'
                    % (" warn" if item.get("level") == "high" else "",
                       item.get("item_id") or item.get("target"),
                       "明显变化" if item.get("level") == "high" else "轻微变化",
                       (item.get("changed_ratio") or 0) * 100, item.get("before_run", ""), imgs))

        changes = change_rows
        for record in alerts:
            changes.append('<div class="row warn"><div class="t">求助 · %s</div><div class="d">%s</div></div>'
                           % (record.get("item_id") or "现场", (record.get("transcript") or "")[:120]))

        html = extras.render_daily(day=day, runs=runs, points=points, abnormal=abnormal,
                                   alerts=len(alerts), changes=changes, alert_lines=[])
        out = self._results_root() / "daily" / ("%s.html" % day)
        ok = extras.atomic_write(out, html.encode("utf-8"))
        return {"ok": ok, "day": day, "path": str(out), "runs": runs,
                "points": points, "abnormal": abnormal, "alerts": len(alerts)}

    def _notify_path(self) -> Path:
        return self._results_root() / "notify.json"

    def _load_notify(self) -> Dict[str, Any]:
        default = {"enabled": False, "webhook": "", "min_interval_s": 60, "last_push_at_s": None}
        try:
            data = json.loads(self._notify_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default
        if not isinstance(data, dict):
            return default
        out = dict(default)
        for key in ("enabled", "webhook", "min_interval_s", "last_push_at_s"):
            if key in data:
                out[key] = data[key]
        return out

    def get_notify(self) -> Dict[str, Any]:
        safe = dict(self._notify)
        safe["webhook_set"] = bool(safe.get("webhook"))
        safe["webhook"] = ""
        return {"ok": True, "notify": safe}

    def set_notify(self, payload: Any) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            return {"ok": False, "error": "notify_invalid"}
        if "webhook" in payload:
            hook = str(payload.get("webhook") or "").strip()
            if hook and not hook.startswith("https://"):
                return {"ok": False, "error": "webhook_invalid"}
            self._notify["webhook"] = hook
        if "enabled" in payload:
            self._notify["enabled"] = bool(payload.get("enabled"))
        try:
            path = self._notify_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self._notify, ensure_ascii=False, indent=2), encoding="utf-8")
        except OSError:
            return {"ok": False, "error": "notify_storage_unconfirmed"}
        return {"ok": True, **self.get_notify()}

    def _push(self, markdown: str) -> Dict[str, Any]:
        if not (self._notify.get("enabled") and self._notify.get("webhook")):
            return {"ok": False, "error": "notify_disabled"}
        now = self._clock_fn()
        last = self._notify.get("last_push_at_s") or 0
        if now - float(last) < float(self._notify.get("min_interval_s") or 60):
            return {"ok": False, "error": "notify_rate_limited"}
        res = extras.post_wecom(self._notify["webhook"], markdown)
        if res.get("ok"):
            self._notify["last_push_at_s"] = now
            try:
                self._notify_path().write_text(json.dumps(self._notify, ensure_ascii=False, indent=2),
                                               encoding="utf-8")
            except OSError:
                pass
        return res

    def test_notify(self) -> Dict[str, Any]:
        return self._push("**【EviBot 测试】** 通知通道已连通。")

    # ---------------------------------------------------------- 电量守护

    def _power_path(self) -> Path:
        return self._results_root() / "power_guard.json"

    def _load_power_guard(self) -> Dict[str, Any]:
        default = {"enabled": True, "warn_v": 23.4, "return_v": 22.8, "stop_v": 22.2}
        try:
            data = json.loads(self._power_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default
        if not isinstance(data, dict):
            return default
        out = dict(default)
        out.update({k: data[k] for k in ("enabled", "warn_v", "return_v", "stop_v") if k in data})
        return out

    def set_power_guard(self, payload: Any) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            return {"ok": False, "error": "power_guard_invalid"}
        current = dict(self._power)
        for key in ("warn_v", "return_v", "stop_v"):
            if key in payload:
                try:
                    current[key] = round(float(payload[key]), 2)
                except (TypeError, ValueError):
                    return {"ok": False, "error": "power_guard_%s_invalid" % key}
        if "enabled" in payload:
            current["enabled"] = bool(payload["enabled"])
        stop, ret, warn = current["stop_v"], current["return_v"], current["warn_v"]
        if not (5.0 < stop < ret < warn <= 30.0):
            return {"ok": False, "error": "power_guard_order_invalid"}
        with self._voice_alert_lock:
            self._power = current
            try:
                path = self._power_path()
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(self._power, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                return {"ok": False, "error": "power_guard_storage_unconfirmed"}
        return {"ok": True, "power_guard": dict(self._power)}

    def get_power_guard(self) -> Dict[str, Any]:
        return {"ok": True, "power_guard": dict(self._power), "state": dict(self._power_state)}

    def _guard_loop(self) -> None:
        while True:
            time.sleep(3.0)
            try:
                self._guard_tick()
            except Exception:  # noqa: BLE001
                pass

    def _guard_tick(self) -> None:
        if not self._power.get("enabled"):
            return
        battery = self.claw.get_battery_status() or {}
        v = battery.get("voltage_v")
        if not isinstance(v, (int, float)):
            return
        return_v = float(self._power.get("return_v", 22.8))
        if self._state != TaskState.RUNNING or self._manual_nav.get("active"):
            self._power_state["level"] = "warn" if v < float(self._power.get("warn_v", 23.4)) else "normal"
            return
        if v < return_v:
            # 连续两次偏低才算数，避免行驶中的瞬时压降误触发
            time.sleep(2.0)
            v2 = (self.claw.get_battery_status() or {}).get("voltage_v")
            if not isinstance(v2, (int, float)) or v2 >= return_v:
                self._power_state["level"] = "warn"
                return
            self._power_state.update({"level": "return", "last_action": "pause_and_return_home",
                                      "last_action_at_s": self._clock_fn()})
            self.pause()
            time.sleep(1.0)
            # 暂停会下发停止请求，返航前必须解除，否则 move_to 立即返回 operator_stop_requested
            try:
                self.claw.clear_stop()
            except Exception:  # noqa: BLE001
                pass
            with self._lock:
                self._stop_latched = False
                self._stop_reason = None
            self._push("**【电量不足】** 电压 %.1f V，已中止巡检并返航。" % v2)
            threading.Thread(target=self.goto_home, name="power-return", daemon=True).start()

    def _site_path(self) -> Path:
        return self._results_root() / "site.json"

    def _default_site(self) -> Dict[str, Any]:
        return {"name": "宿舍巡检",
                "rooms": {"T1": "过道", "T2": "餐桌旁", "T3": "墙角", "T4": "桌边", "T5": "门口"},
                "checklist_path": str(self.base_config.checklist_path) if self.base_config.checklist_path else "data/checklist_dorm.yaml",
                "map_path": str(self.base_config.map_path) if self.base_config.map_path else "maps/dorm_map.yaml"}

    def _load_site(self) -> Dict[str, Any]:
        default = self._default_site()
        try:
            data = json.loads(self._site_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default
        if not isinstance(data, dict):
            return default
        out = dict(default)
        for key in ("name", "rooms", "checklist_path", "map_path"):
            if key in data and data[key]:
                out[key] = data[key]
        for key in ("demo_mode", "auto_return_home"):
            if isinstance(data.get(key), bool):
                out[key] = data[key]
        if not isinstance(out["rooms"], dict):
            out["rooms"] = default["rooms"]
        return out

    def get_site(self) -> Dict[str, Any]:
        return {"ok": True, "site": dict(self._site)}

    def set_site(self, payload: Any) -> Dict[str, Any]:
        if not isinstance(payload, dict):
            return {"ok": False, "error": "site_invalid"}
        with self._voice_alert_lock:
            for key in ("name", "checklist_path", "map_path"):
                if key in payload:
                    value = str(payload.get(key) or "").strip()
                    if not value:
                        return {"ok": False, "error": "site_%s_invalid" % key}
                    self._site[key] = value[:64]
            if isinstance(payload.get("demo_mode"), bool):
                self._site["demo_mode"] = payload["demo_mode"]
            if isinstance(payload.get("auto_return_home"), bool):
                self._site["auto_return_home"] = payload["auto_return_home"]
            if isinstance(payload.get("rooms"), dict):
                rooms = {}
                for k, v in payload["rooms"].items():
                    if isinstance(k, str) and isinstance(v, str) and v.strip():
                        rooms[k[:16]] = v.strip()[:24]
                if rooms:
                    self._site["rooms"] = rooms
            try:
                path = self._site_path()
                path.parent.mkdir(parents=True, exist_ok=True)
                pending = path.with_name("." + path.name + ".tmp")
                pending.write_text(json.dumps(self._site, ensure_ascii=False, indent=2), encoding="utf-8")
                os.replace(pending, path)
            except OSError:
                return {"ok": False, "error": "site_storage_unconfirmed"}
        return {"ok": True, "site": dict(self._site)}

    def _schedule_path(self) -> Path:
        return self._results_root() / "schedule.json"

    def _load_schedule(self) -> Dict[str, Any]:
        default = {"enabled": False, "interval_minutes": 60, "next_run_at_s": None, "last_run": None}
        try:
            data = json.loads(self._schedule_path().read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return default
        if not isinstance(data, dict):
            return default
        out = dict(default)
        out.update({k: data[k] for k in ("enabled", "interval_minutes", "next_run_at_s", "last_run") if k in data})
        return out

    def _save_schedule(self) -> None:
        try:
            path = self._schedule_path()
            path.parent.mkdir(parents=True, exist_ok=True)
            pending = path.with_name("." + path.name + ".tmp")
            pending.write_text(json.dumps(self._schedule, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(pending, path)
        except OSError:
            pass

    def get_schedule(self) -> Dict[str, Any]:
        return {"ok": True, "schedule": dict(self._schedule)}

    def set_schedule(self, enabled: Any, interval_minutes: Any) -> Dict[str, Any]:
        try:
            minutes = int(interval_minutes)
        except (TypeError, ValueError):
            return {"ok": False, "error": "interval_invalid"}
        if minutes < 1 or minutes > 24 * 60:
            return {"ok": False, "error": "interval_invalid"}
        with self._voice_alert_lock:
            self._schedule["interval_minutes"] = minutes
            self._schedule["enabled"] = bool(enabled)
            self._schedule["next_run_at_s"] = (self._clock_fn() + minutes * 60) if enabled else None
            self._save_schedule()
        return {"ok": True, "schedule": dict(self._schedule)}

    def _schedule_loop(self) -> None:
        while True:
            time.sleep(2.0)
            try:
                self._schedule_tick()
            except Exception:  # noqa: BLE001
                pass

    def _schedule_tick(self) -> None:
        sch = self._schedule
        if not sch.get("enabled"):
            return
        now = self._clock_fn()
        nxt = sch.get("next_run_at_s")
        if nxt is None:
            sch["next_run_at_s"] = now + sch["interval_minutes"] * 60
            self._save_schedule()
            return
        if now < nxt:
            return
        if self._state != TaskState.IDLE or self._manual_nav.get("active"):
            # 忙：顺延一分钟再试，不叠加多轮
            sch["next_run_at_s"] = now + 60
            self._save_schedule()
            return
        payload = {
            "checklist_path": str(self.base_config.checklist_path) if self.base_config.checklist_path else None,
            "strategy": self.base_config.strategy,
            "item_ids": list(self.base_config.item_ids) or None,
            "iot_scenario": self.base_config.iot_scenario,
            "voice_port": self.base_config.voice_port,
        }
        res = self.start({k: v for k, v in payload.items() if v is not None})
        sch = self._schedule
        sch["last_run"] = {
            "at_s": now,
            "ok": bool(getattr(res, "ok", False)),
            "run_id": ((getattr(res, "payload", {}) or {}).get("run_id")),
            "trigger": "schedule",
        }
        sch["next_run_at_s"] = now + sch["interval_minutes"] * 60
        self._save_schedule()

    def _home_pose_path(self) -> Path:
        return self._results_root() / "home_pose.json"

    def get_home_pose(self) -> Dict[str, Any]:
        path = self._home_pose_path()
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError
        except (OSError, ValueError):
            return {"ok": True, "home": None}
        return {"ok": True, "home": data}

    def set_home_pose(self, pose: Any, force: bool = False) -> Dict[str, Any]:
        if not isinstance(pose, dict):
            return {"ok": False, "error": "pose_invalid"}
        try:
            values = [float(pose[k]) for k in ("x", "y", "theta")]
        except (KeyError, TypeError, ValueError):
            return {"ok": False, "error": "pose_invalid"}
        if any(v != v or abs(v) > 1e4 for v in values):
            return {"ok": False, "error": "pose_invalid"}
        try:
            src = self.claw.transport.get_pose_source()
        except AttributeError:
            src = {"source": "unknown", "ready": True}
        if not force and isinstance(src, dict) and not src.get("ready", True):
            return {
                "ok": False,
                "error": "localization_not_ready",
                "pose_source": src,
                "message": "定位尚未就绪（当前坐标来自%s），请等 AMCL 收敛后再设窝点" % (src.get("source") or "无数据"),
            }
        if not force:
            front = (self.claw.transport.get_latest_scan_sectors() or {}).get("front_min_m")
            if isinstance(front, (int, float)) and front < 0.55:
                return {"ok": False, "error": "home_too_close",
                        "front_m": round(float(front), 2),
                        "message": "当前位置前方仅 %.2f m，机器人无法精确到达该点（安全距离 0.45 m），请退到前方 ≥0.55 m 再设" % front}
        record = {"x": round(values[0], 3), "y": round(values[1], 3),
                  "theta": round(values[2], 3), "saved_at_s": self._clock_fn()}
        path = self._home_pose_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            pending = path.with_name("." + path.name + ".tmp")
            pending.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            os.replace(pending, path)
        except OSError:
            return {"ok": False, "error": "home_storage_unconfirmed"}
        return {"ok": True, "home": record}

    RUN_ID_RE = re.compile(r"run_[0-9]{8}_[0-9]{6}_[0-9a-f]{6}")

    def _run_dir(self, run_id: Any) -> Optional[Path]:
        if not isinstance(run_id, str) or not self.RUN_ID_RE.fullmatch(run_id):
            return None
        root = self._results_root() / "runs" / run_id
        return root if root.is_dir() else None

    def get_run_acks(self, run_id: Any) -> Dict[str, Any]:
        run_dir = self._run_dir(run_id)
        if run_dir is None:
            return {"ok": False, "error": "run_not_found"}
        path = run_dir / "item_acks.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except (OSError, ValueError):
            data = {}
        return {"ok": True, "run_id": run_id, "acks": data if isinstance(data, dict) else {}}

    def acknowledge_run_item(self, run_id: Any, item_id: Any) -> Dict[str, Any]:
        run_dir = self._run_dir(run_id)
        if run_dir is None:
            return {"ok": False, "error": "run_not_found"}
        if not isinstance(item_id, str) or not 0 < len(item_id) <= 32:
            return {"ok": False, "error": "item_id_invalid"}
        path = run_dir / "item_acks.json"
        with self._voice_alert_lock:
            try:
                data = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
                if not isinstance(data, dict):
                    data = {}
                if data.get(item_id):
                    return {"ok": True, "run_id": run_id, "item_id": item_id,
                            "already": True, "acked_at_s": data[item_id]}
                data[item_id] = self._clock_fn()
                raw = json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")
                pending = path.with_name("." + path.name + ".tmp")
                with pending.open("wb") as stream:
                    stream.write(raw)
                    stream.flush()
                    os.fsync(stream.fileno())
                os.replace(pending, path)
                return {"ok": True, "run_id": run_id, "item_id": item_id, "acked_at_s": data[item_id]}
            except (OSError, ValueError, TypeError):
                return {"ok": False, "error": "ack_storage_unconfirmed"}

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
                # 只对“暂停”放行：暂停是中途收工，不是急停
                # 急停/操作员停止仍必须显式复位（G4）
                if self._stop_reason != "user_pause":
                    return ControlActionResult(
                        ok=False,
                        http_status=409,
                        payload={"ok": False, "error": "stop_latched_reset_required",
                                 "status": self._status_locked()},
                    )
                self._stop_latched = False
                self._stop_reason = None
                try:
                    self.claw.clear_stop()
                except Exception:  # noqa: BLE001
                    pass
                if self._state == TaskState.STOPPED:
                    self._state = TaskState.IDLE
            scan = self.claw.transport.get_latest_scan_sectors() or {}
            front = scan.get("front_min_m")
            if isinstance(front, (int, float)) and front < 0.5:
                return ControlActionResult(
                    ok=False,
                    http_status=409,
                    payload={"ok": False, "error": "blocked_front",
                             "message": "前方 %.2f m 有障碍，请先移开或后退" % front,
                             "status": self._status_locked()},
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
                self._stop_alarm()
                self._announce("开始巡检，请注意避让", "mid", kind="start")
                self._say("start")
                self._beep(1)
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

            if stopped and self._stop_reason == "user_pause":
                done_ids = [rec.get("item_id") for rec in serialized_records if rec.get("item_id")]
                planned = list(run_meta.get("item_ids") or [])
                remaining = [i for i in planned if i not in done_ids]
                self._paused = {"active": bool(remaining), "remaining": remaining,
                                "completed": len(done_ids), "total": len(planned) or len(done_ids),
                                "parent_run_id": run_id, "paused_at_s": self._clock_fn()}

            self._stop_all_beeps()
            if final_state == TaskState.COMPLETED and not stopped:
                self._announce("巡检完成", "mid", kind="done")
                self._say("done")
                self._auto_return_home()
            elif stopped:
                self._announce("巡检已停止", "mid", kind="stop")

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
        self._start_alarm(1.0)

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

    def pause(self) -> ControlActionResult:
        """暂停巡检：保留已完成项，稍后可从剩余项继续。"""
        with self._lock:
            if self._state != TaskState.RUNNING:
                return ControlActionResult(False, 409, {"ok": False, "error": "not_running"})
            self._stop_reason = "user_pause"
        self._announce("已暂停，可随时继续", "mid", kind="pause")
        return self.stop(reason="user_pause")

    def resume(self) -> ControlActionResult:
        """从暂停处继续未完成的点位。"""
        paused = dict(self._paused)
        if not paused.get("active") or not paused.get("remaining"):
            return ControlActionResult(False, 409, {"ok": False, "error": "nothing_to_resume"})
        self.reset()
        payload = {"item_ids": list(paused["remaining"])}
        res = self.start(payload)
        if getattr(res, "ok", False):
            with self._lock:
                self._paused = {"active": False, "remaining": [], "completed": paused.get("completed", 0),
                                "total": paused.get("total", 0), "parent_run_id": paused.get("parent_run_id"),
                                "paused_at_s": paused.get("paused_at_s")}
        return res

    def reset(self) -> ControlActionResult:
        """显式复位：解除停止锁存并回到 IDLE，绝不自动启动或续跑任务。"""
        self._stop_alarm()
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

    def _announce_item_change_locked(self) -> None:
        if self._state != TaskState.RUNNING:
            self._last_seen_item = None
            return
        current = getattr(self.claw, "_active_item_id", None)
        if current and current != self._last_seen_item:
            self._last_seen_item = current
            self._announce("到达 %s。" % current, "low", kind="arrive")

    def _status_locked(self) -> Dict[str, Any]:
        self._announce_item_change_locked()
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
            "manual_nav": dict(self._manual_nav),
            "schedule": dict(self._schedule),
            "paused": dict(self._paused),
            "reversing": bool(getattr(self, "_reversing", False)),
            "pose_source": (
                self.claw.transport.get_pose_source()
                if hasattr(self.claw.transport, "get_pose_source")
                else None
            ),
            "alarm": bool(getattr(self, "_alarm_stop", None)),
            "power_guard": dict(self._power),
            "power_state": dict(self._power_state),
            "announces": list(self._announces[-10:]),
            "announce_cfg": dict(self._announce_cfg),
            "site": dict(self._site),
            "host": {"ip": _local_ip(), "hostname": _hostname()},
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
            "voice_alerts": self.list_voice_alerts(limit=5),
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
