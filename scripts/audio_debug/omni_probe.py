#!/usr/bin/env python3
"""One imported WAV -> Qwen Omni reply. Standalone: no ROS or robot control.

Protocol: https://help.aliyun.com/zh/model-studio/realtime
Images: https://help.aliyun.com/zh/model-studio/client-events
"""

import argparse
import base64
import binascii
from datetime import datetime, timedelta, timezone
import getpass
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import tempfile
import time
import uuid
import wave

if __package__:
    from .camera_tool import CAMERA_TOOL, TOOL_INSTRUCTIONS, validate_call
else:
    from camera_tool import CAMERA_TOOL, TOOL_INSTRUCTIONS, validate_call

MODEL = "qwen3.8-omni-flash-realtime"
MAX_INPUT_BYTES = 2 * 1024 * 1024
MAX_REPLY_BYTES = 24000 * 2 * 60
MAX_EVENT_BYTES = 1024 * 1024
INSTRUCTIONS = (
    "你是EviBot机器人的语音助手。请用简短、自然的中文回答用户录音中的问题，"
    "尽量在三句话内回答。信息不足时说明不确定，不编造。"
    "只有本轮提供图片时才结合图片回答，没有图片时不能声称看到了现场。"
    "当前未接入网络搜索、定位、网页浏览或机器人动作执行工具。"
    "不要虚构附近商家或声称已经搜索、打开、播放、移动、执行了操作；需要这些能力时说明尚未接入。"
)


class ProbeError(RuntimeError):
    """A stable code, never an upstream exception or credential."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


def session_context(now=None):
    """Refresh date per cloud request, including after an overnight local idle."""
    now = datetime.now(timezone.utc) if now is None else now
    if not isinstance(now, datetime) or now.tzinfo is None or now.utcoffset() is None:
        raise ProbeError("context_time_requires_timezone")
    local = now.astimezone(timezone(timedelta(hours=8)))
    weekdays = ("星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日")
    return {"schema_version": "session-context-v1", "time_source": "host_system_clock",
            "timezone": "Asia/Shanghai", "local_datetime": local.isoformat(timespec="seconds"),
            "date": local.date().isoformat(), "weekday": weekdays[local.weekday()],
            "external_tools": []}


def session_instructions(context):
    return (INSTRUCTIONS + "应用提供的本次系统时间为 " + context["local_datetime"] +
            "，" + context["weekday"] + "，时区 Asia/Shanghai。回答今天/现在的日期时间以此为准，"
            "不要用训练记忆中的日期替换；用户明确讨论历史或假设情境时按其情境回答。"
            "这是本机系统时钟，不代表已联网校时。")


def load_wav(path):
    path = Path(path).resolve()
    try:
        with path.open("rb") as f:
            raw = f.read(MAX_INPUT_BYTES + 1)
        if len(raw) > MAX_INPUT_BYTES:
            raise ProbeError("input_too_large")
        with wave.open(io.BytesIO(raw), "rb") as w:
            rate, width, channels, frames = (
                w.getframerate(), w.getsampwidth(), w.getnchannels(), w.getnframes())
            if (rate, width, w.getcomptype()) != (16000, 2, "NONE") or channels not in (1, 2):
                raise ProbeError("input_requires_16khz_pcm16_wav")
            if not 0.1 <= frames / rate <= 30:
                raise ProbeError("input_duration_must_be_0_1_to_30_seconds")
            pcm = w.readframes(frames)
    except (OSError, wave.Error, EOFError, ValueError):
        raise ProbeError("input_unreadable") from None
    if len(pcm) != frames * channels * width:
        raise ProbeError("input_truncated")
    if channels == 2:
        # Accept the identical L/R playback copy made in the hardware diagnosis.
        left = b"".join(pcm[i:i+2] for i in range(0, len(pcm), 4))
        right = b"".join(pcm[i+2:i+4] for i in range(0, len(pcm), 4))
        if left != right:
            raise ProbeError("stereo_requires_identical_left_right")
        pcm = left
    if not any(pcm):
        raise ProbeError("input_digital_silence")
    return raw, pcm, {
        "path": str(path), "sha256": digest(raw), "channels": channels,
        "sample_rate": rate, "sample_width": width, "frames": frames,
        "duration_s": frames / rate, "sent_pcm_sha256": digest(pcm),
        "conversion": "identical_stereo_to_mono" if channels == 2 else "none",
    }


def load_image(path):
    with Path(path).open("rb") as f:
        data = f.read(196609)
    # Realtime API accepts JPEG only, <=256 KiB after Base64 encoding.
    if len(data) > 196608:
        raise ProbeError("image_exceeds_256k_base64")
    if not data.startswith(b"\xff\xd8") or not data.endswith(b"\xff\xd9"):
        raise ProbeError("image_requires_jpeg")
    return data


def endpoint(workspace):
    if not isinstance(workspace, str) or not re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", workspace):
        raise ProbeError("workspace_id_invalid")
    return ("wss://" + workspace + ".cn-beijing.maas.aliyuncs.com"
            "/api-ws/v1/realtime?model=" + MODEL)


def validate_api_key(api_key):
    if (not isinstance(api_key, str) or not 8 <= len(api_key) <= 1024
            or any(c.isspace() or not 33 <= ord(c) <= 126 for c in api_key)):
        raise ProbeError("api_key_invalid_or_missing")


def credentials_file():
    return Path.home() / ".config" / "evibot" / "omni.json"


def check_private_file(info, uid):
    if not stat.S_ISREG(info.st_mode) or info.st_uid != uid or info.st_mode & 0o077:
        raise ProbeError("credentials_file_requires_owner_only_access")


def load_saved_credentials():
    path = credentials_file()
    if path.is_symlink() or path.parent.is_symlink():
        raise ProbeError("credentials_symlink_not_allowed")
    try:
        fd = os.open(str(path), os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except FileNotFoundError:
        return None
    try:
        with os.fdopen(fd, "r", encoding="utf-8") as f:
            if os.name == "posix":
                check_private_file(os.fstat(f.fileno()), os.getuid())
            raw = f.read(8193)
        if len(raw) > 8192:
            raise ProbeError("credentials_file_invalid")
        data = json.loads(raw)
        if (not isinstance(data, dict) or data.get("schema_version") != "omni-credentials-v1"
                or data.get("region") != "cn-beijing"):
            raise ProbeError("credentials_file_invalid")
        workspace, api_key = data.get("workspace_id"), data.get("api_key")
        endpoint(workspace)
        validate_api_key(api_key)
        return workspace, api_key
    except (ValueError, UnicodeError):
        raise ProbeError("credentials_file_invalid") from None


def save_credentials(workspace, api_key):
    endpoint(workspace)
    validate_api_key(api_key)
    path = credentials_file()
    if path.is_symlink() or path.parent.is_symlink():
        raise ProbeError("credentials_symlink_not_allowed")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name == "posix":
        if path.parent.stat().st_uid != os.getuid():
            raise ProbeError("credentials_directory_owner_mismatch")
        path.parent.chmod(0o700)
    pending = None
    try:
        fd, pending = tempfile.mkstemp(prefix=".omni-", suffix=".tmp", dir=str(path.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            if os.name == "posix":
                os.fchmod(f.fileno(), 0o600)
            json.dump({"schema_version": "omni-credentials-v1", "region": "cn-beijing",
                       "workspace_id": workspace, "api_key": api_key}, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(pending, path)
        pending = None
    finally:
        if pending is not None:
            try:
                os.unlink(pending)
            except OSError:
                pass
    return path


def resolve_credentials(allow_prompt=True):
    workspace = os.environ.get("DASHSCOPE_WORKSPACE_ID", "").strip()
    api_key = os.environ.get("DASHSCOPE_API_KEY", "")
    if workspace or api_key:
        # Keep the workspace and key paired; do not mix two account settings.
        if not workspace or not api_key:
            raise ProbeError("credentials_environment_pair_required")
    else:
        saved = load_saved_credentials()
        if saved is not None:
            return saved
        if not allow_prompt:
            raise ProbeError("saved_credentials_missing_run_setup")
        if sys.stdin.isatty():
            workspace = input("请输入北京地域的 Workspace ID：").strip()
            api_key = getpass.getpass("请输入百炼 API Key（输入不显示）：")
    endpoint(workspace)
    validate_api_key(api_key)
    return workspace, api_key


def ask_omni(pcm, workspace, api_key, image=None, connector=None, timeout_s=90,
             clock=time.monotonic, camera_tool=None, on_tool_event=None):
    url = endpoint(workspace)
    validate_api_key(api_key)
    if not math.isfinite(timeout_s) or not 0 < timeout_s <= 120:
        raise ProbeError("timeout_invalid")
    if image is not None and camera_tool is not None:
        raise ProbeError("fixed_image_and_camera_tool_are_exclusive")
    if connector is None:
        try:
            if __package__:
                from .tls_connector import create_connection
            else:
                from tls_connector import create_connection
        except ImportError:
            raise ProbeError("install_websocket_client") from None
        connector = create_connection
    started = clock()
    deadline = started + timeout_s
    ws = None
    events = 0
    tool_trace = []
    usage_rounds = []

    def notify_tool(call, status, **extra):
        item = {**call, "status": status, "elapsed_ms": round((clock()-started)*1000, 3), **extra}
        tool_trace.append(item)
        if on_tool_event is not None:
            try:
                on_tool_event(item)
            except Exception:
                raise ProbeError("camera_tool_audit_failed") from None

    def remaining():
        seconds = deadline - clock()
        if seconds <= 0:
            raise ProbeError("request_timeout")
        return seconds

    def send(event):
        ws.settimeout(remaining())
        ws.send(json.dumps(event, ensure_ascii=False))

    def receive():
        nonlocal events
        events += 1
        if events > 4096:
            raise ProbeError("too_many_server_events")
        ws.settimeout(remaining())
        raw = ws.recv()
        if not raw:
            raise ProbeError("connection_closed_before_completion")
        if len(raw) > MAX_EVENT_BYTES:
            raise ProbeError("server_event_too_large")
        try:
            event = json.loads(raw)
        except (ValueError, UnicodeError):
            raise ProbeError("invalid_server_event") from None
        if not isinstance(event, dict) or not isinstance(event.get("type"), str):
            raise ProbeError("invalid_server_event")
        if event["type"] == "error":
            # Server messages may echo request details: do not persist them.
            error = ProbeError("server_error_check_model_permission_and_workspace")
            detail = event.get("error")
            error.server_detail = {}
            if isinstance(detail, dict):
                for key in ("code", "param"):
                    value = detail.get(key)
                    if (isinstance(value, str) and len(value) <= 256 and api_key not in value
                            and re.fullmatch(r"[A-Za-z0-9_.\[\]-]+", value)):
                        error.server_detail[key] = value
            raise error
        return event

    def wait_for(kind):
        while receive()["type"] != kind:
            pass

    try:
        ws = connector(url, header=["Authorization: Bearer " + api_key],
                       timeout=min(15, remaining()), redirect_limit=0)
        wait_for("session.created")
        context = session_context()
        session = {
            "modalities": ["text", "audio"], "turn_detection": None,
            "input_audio_transcription": None, "instructions": session_instructions(context),
            "audio": {
                "input": {"format": {"type": "pcm", "sample_rate": 16000,
                    "sample_format": "s16le", "channels": 1,
                    "packing": "interleaved", "channel_layout": "mono"}},
                "output": {"voice": "longanlingxin",
                           "format": {"type": "pcm", "sample_rate": 24000}},
            },
        }
        if camera_tool is not None:
            context["external_tools"] = ["take_photo"]
            session["tools"] = [CAMERA_TOOL]
            session["instructions"] += TOOL_INSTRUCTIONS
        send({"type": "session.update", "session": session})
        wait_for("session.updated")
        for offset in range(0, len(pcm), 3200):
            send({"type": "input_audio_buffer.append",
                  "audio": base64.b64encode(pcm[offset:offset+3200]).decode("ascii")})
        if image is not None:
            send({"type": "input_image_buffer.append",
                  "image": base64.b64encode(image).decode("ascii")})
        send({"type": "input_audio_buffer.commit"})
        wait_for("input_audio_buffer.committed")
        send({"type": "response.create"})
        audio = bytearray()
        texts = {"audio_transcript": "", "text": ""}
        pending_calls = {}
        executed_calls = set()
        response_id = None

        def remember_call(payload, incoming_response_id):
            nonlocal response_id
            if camera_tool is None:
                raise ProbeError("unexpected_tool_call")
            if (not isinstance(incoming_response_id, str) or not incoming_response_id
                    or response_id is not None and incoming_response_id != response_id):
                raise ProbeError("camera_tool_response_id_mismatch")
            response_id = incoming_response_id
            try:
                call = validate_call(payload, api_key)
            except ValueError as exc:
                raise ProbeError(str(exc)) from None
            call_id = call["call_id"]
            if call_id in executed_calls:
                raise ProbeError("camera_tool_budget_exhausted")
            if call_id not in pending_calls and pending_calls:
                raise ProbeError("camera_tool_budget_exhausted")
            pending_calls[call_id] = call

        while True:
            event = receive()
            kind = event["type"]
            if kind == "response.created" and camera_tool is not None:
                created = event.get("response")
                created_id = created.get("id") if isinstance(created, dict) else None
                if not isinstance(created_id, str) or not created_id:
                    raise ProbeError("invalid_response_id")
                if response_id is not None and created_id != response_id:
                    raise ProbeError("camera_tool_response_id_mismatch")
                response_id = created_id
            elif kind == "response.function_call_arguments.done":
                remember_call(event, event.get("response_id"))
            elif (kind == "response.output_item.done" and isinstance(event.get("item"), dict)
                  and event["item"].get("type") == "function_call"):
                remember_call(event["item"], event.get("response_id"))
            elif kind == "response.audio.delta":
                try:
                    audio.extend(base64.b64decode(event["delta"], validate=True))
                except (KeyError, TypeError, ValueError, binascii.Error):
                    raise ProbeError("invalid_reply_audio") from None
                if len(audio) > MAX_REPLY_BYTES:
                    raise ProbeError("reply_audio_exceeds_60_seconds")
            elif kind in ("response.audio_transcript.delta", "response.text.delta",
                          "response.audio_transcript.done", "response.text.done"):
                key = "audio_transcript" if "audio_transcript" in kind else "text"
                field = "delta" if kind.endswith(".delta") else (
                    "transcript" if key == "audio_transcript" else "text")
                value = event.get(field)
                if not isinstance(value, str):
                    raise ProbeError("invalid_reply_text")
                texts[key] = texts[key] + value if field == "delta" else value
                if len(texts[key]) > 32768:
                    raise ProbeError("reply_text_too_large")
            elif kind == "response.done":
                response = event.get("response")
                if not isinstance(response, dict) or response.get("status") != "completed":
                    raise ProbeError("response_not_completed")
                if camera_tool is not None and response_id is not None and response.get("id") != response_id:
                    raise ProbeError("camera_tool_response_id_mismatch")
                output = response.get("output", [])
                if not isinstance(output, list):
                    raise ProbeError("invalid_response_output")
                for item in output:
                    if isinstance(item, dict) and item.get("type") == "function_call":
                        remember_call(item, response.get("id"))
                usage = response.get("usage", {})
                usage = usage if isinstance(usage, dict) else {}
                usage_rounds.append({k: usage[k] for k in ("input_tokens", "output_tokens", "total_tokens")
                                     if type(usage.get(k)) is int and usage[k] >= 0})
                if pending_calls:
                    if executed_calls:
                        raise ProbeError("camera_tool_budget_exhausted")
                    call = next(iter(pending_calls.values()))
                    notify_tool(call, "requested")
                    # The camera subprocess has a 12s bound. Do not begin a new
                    # local capture when the connection deadline cannot cover it.
                    if remaining() < 15:
                        raise ProbeError("insufficient_time_for_camera_tool")
                    executed_calls.add(call["call_id"])
                    notify_tool(call, "started")
                    try:
                        photo = camera_tool()
                    except Exception:
                        notify_tool(call, "failed", error_code="camera_tool_failed")
                        raise ProbeError("camera_tool_failed") from None
                    if (not isinstance(photo, bytes) or not photo.startswith(b"\xff\xd8")
                            or not photo.endswith(b"\xff\xd9") or len(photo) > 196608):
                        notify_tool(call, "failed", error_code="camera_tool_image_invalid")
                        raise ProbeError("camera_tool_image_invalid")
                    remaining()
                    notify_tool(call, "captured", image_sha256=digest(photo), image_bytes=len(photo))
                    send({"type": "conversation.item.create", "item": {
                        "type": "function_call_output", "call_id": call["call_id"],
                        "output": json.dumps({"status": "ok", "image_sha256": digest(photo),
                                              "image_delivery": "next_committed_image"})}})
                    # Manual image input must be committed with nonempty audio.
                    # Attach 200ms synthetic silence; do not resend user speech.
                    carrier = b"\0" * 6400
                    send({"type": "input_audio_buffer.append",
                          "audio": base64.b64encode(carrier).decode("ascii")})
                    send({"type": "input_image_buffer.append",
                          "image": base64.b64encode(photo).decode("ascii")})
                    send({"type": "input_audio_buffer.commit"})
                    wait_for("input_audio_buffer.committed")
                    notify_tool(call, "submitted", synthetic_carrier_audio_ms=200,
                                user_audio_resent=False)
                    pending_calls.clear()
                    audio.clear()
                    texts = {"audio_transcript": "", "text": ""}
                    response_id = None
                    send({"type": "response.create"})
                    continue
                text = (texts["audio_transcript"] or texts["text"]).strip()
                if not audio or len(audio) % 2 or not text:
                    raise ProbeError("response_missing_text_or_audio")
                return {"pcm": bytes(audio), "text": text.replace(api_key, "[REDACTED]"),
                        "context": context,
                        "tool_events": tool_trace,
                        "tool_decision": "take_photo" if executed_calls else "direct_answer",
                        "response_count": len(usage_rounds), "usage_by_response": usage_rounds,
                        "elapsed_ms": round((clock() - started) * 1000, 2),
                        "usage": {k: sum(u.get(k, 0) for u in usage_rounds)
                                  for k in ("input_tokens", "output_tokens", "total_tokens")
                                  if any(k in u for u in usage_rounds)}}
    except ProbeError:
        raise
    except (TimeoutError, socket.timeout):
        raise ProbeError("request_timeout") from None
    except Exception as exc:
        status = getattr(exc, "status_code", None)
        code = {401: "authentication_failed", 403: "permission_denied",
                429: "rate_limited"}.get(status, "connection_or_protocol_failed")
        if type(exc).__name__ == "WebSocketTimeoutException":
            code = "request_timeout"
        raise ProbeError(code) from None
    finally:
        if ws is not None:
            try:
                ws.close(timeout=1)
            except Exception:
                pass


def write_wav(path, pcm, channels=1):
    if channels == 2:
        pcm = b"".join(pcm[i:i+2]*2 for i in range(0, len(pcm), 2))
    with Path(path).open("xb") as f:
        with wave.open(f, "wb") as w:
            w.setnchannels(channels)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(pcm)


def save_session(directory, audit):
    pending = directory / "session.json.tmp"
    pending.write_text(json.dumps(audit, ensure_ascii=False, indent=2), encoding="utf-8")
    pending.replace(directory / "session.json")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Omni 单次语音问答；不会启动 ROS 或控制底盘")
    parser.add_argument("--wav", type=Path, help="16kHz PCM16 单声道或左右相同的双声道 WAV")
    parser.add_argument("--setup", action="store_true", help="在机器人上隐藏输入并保存凭据，之后自动读取")
    parser.add_argument("--check-config", action="store_true", help="检查已保存配置，不显示密钥、不调用云端")
    parser.add_argument("--image", type=Path, help="可选：本轮 JPEG；建议 480p/720p、原始大小不超过190KB")
    parser.add_argument("--output-dir", type=Path, default=Path("results/audio-omni"))
    parser.add_argument("--check", action="store_true", help="只检查输入，不联网，也不要求密钥")
    parser.add_argument("--play", action="store_true", help="成功后从机器人 USB 扬声器播放回答")
    args = parser.parse_args(argv)
    if args.setup and args.check_config:
        parser.error("--setup 与 --check-config 请分别执行")
    if (args.setup or args.check_config) and (args.wav or args.image or args.check or args.play):
        parser.error("凭据配置命令不接受录音、图片或播放参数")
    if not args.setup and not args.check_config and args.wav is None:
        parser.error("请指定 --wav，或执行 --setup / --check-config")
    directory = None
    audit = {"schema_version": "omni-probe-v1", "model": MODEL,
             "source": "imported_wav", "captured_live": False,
             "purpose": "qa_connectivity_test", "input_transcription_enabled": False,
             "inspection_evidence": False, "playback_status": "not_requested",
             "status": "started", "created_at": time.time()}
    try:
        if args.setup:
            if os.name != "posix":
                raise ProbeError("setup_requires_linux_robot")
            if not sys.stdin.isatty():
                raise ProbeError("setup_requires_interactive_terminal")
            workspace = input("请输入北京地域的 Workspace ID（保存后自动读取）：").strip()
            endpoint(workspace)
            api_key = getpass.getpass("请输入百炼 API Key（隐藏输入，保存在本机）：")
            saved_path = save_credentials(workspace, api_key)
            print("凭据已保存：" + str(saved_path))
            print("机器人上目录权限为 700、文件权限为 600；以后调用会自动读取。")
            return 0
        if args.check_config:
            saved = load_saved_credentials()
            if saved is None:
                raise ProbeError("saved_credentials_missing_run_setup")
            print("配置检查通过；地域：北京；Workspace ID：" + saved[0])
            print("API Key 已配置（不显示）；本次未联网。")
            return 0
        raw, pcm, info = load_wav(args.wav)
        image = load_image(args.image) if args.image else None
        audit["input_audio"] = info
        if image is not None:
            audit["input_image"] = {"path": str(args.image.resolve()), "sha256": digest(image),
                                    "bytes": len(image), "source": "imported_file"}
        if args.check:
            print(json.dumps({**audit, "status": "input_checked", "network_called": False}, ensure_ascii=False, indent=2))
            return 0
        if args.play and shutil.which("aplay") is None:
            raise ProbeError("aplay_unavailable")
        workspace, api_key = resolve_credentials()
        root = args.output_dir.resolve()
        root.mkdir(parents=True, exist_ok=True)
        directory = root / (time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + uuid.uuid4().hex[:12])
        directory.mkdir(exist_ok=False)
        audit["workspace_id"] = workspace
        (directory / "input.wav").write_bytes(raw)
        if image is not None:
            (directory / "input.jpg").write_bytes(image)
        save_session(directory, audit)
        print("正在调用 Omni，请等待本轮回答……", flush=True)
        reply = ask_omni(pcm, workspace, api_key, image=image)
        write_wav(directory / "reply.wav", reply["pcm"])
        write_wav(directory / "reply-stereo.wav", reply["pcm"], 2)
        (directory / "reply.txt").write_text(reply["text"], encoding="utf-8")
        audit.update(status="answered", reply_text=reply["text"], elapsed_ms=reply["elapsed_ms"],
                     model_context=reply.get("context", {}),
                     usage=reply["usage"], reply_pcm_sha256=digest(reply["pcm"]),
                     reply_audio={"sample_rate": 24000, "channels": 1,
                                  "duration_s": len(reply["pcm"]) / 48000})
        save_session(directory, audit)
        print("模型回答：" + reply["text"], flush=True)
        if args.play:
            try:
                result = subprocess.run(["aplay", "-q", "-D", "plughw:CARD=Device,DEV=0",
                                         str(directory / "reply-stereo.wav")],
                                        timeout=len(reply["pcm"])/48000 + 5, check=False,
                                        capture_output=True)
                audit["playback_status"] = "command_succeeded" if result.returncode == 0 else "failed"
            except (OSError, subprocess.TimeoutExpired):
                audit["playback_status"] = "failed"
            audit["human_listening_confirmation"] = "pending"
        audit["finished_at"] = time.time()
        save_session(directory, audit)
        print("结果目录：" + str(directory))
        if audit["playback_status"] == "failed":
            print("回答已保存，播放失败；可以下载 reply-stereo.wav 检查。")
            return 3
        return 0
    except (ProbeError, OSError, EOFError, KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc, ProbeError) else (
            "cancelled" if isinstance(exc, KeyboardInterrupt) else "local_io_or_input_error")
        audit.update(status="error", error_code=code, finished_at=time.time())
        if directory is not None:
            try:
                save_session(directory, audit)
            except OSError:
                pass
        print("测试未完成，错误代码：" + code)
        if directory is not None:
            print("结果目录：" + str(directory))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
