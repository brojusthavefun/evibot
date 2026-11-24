#!/usr/bin/env python3
"""One imported WAV -> Qwen Omni reply. Standalone: no ROS or robot control.

Protocol: https://help.aliyun.com/zh/model-studio/realtime
Images: https://help.aliyun.com/zh/model-studio/client-events
"""

import argparse
import base64
import binascii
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

MODEL = "qwen3.8-omni-flash-realtime"
MAX_INPUT_BYTES = 2 * 1024 * 1024
MAX_REPLY_BYTES = 24000 * 2 * 60
MAX_EVENT_BYTES = 1024 * 1024
INSTRUCTIONS = (
    "你是EviBot机器人的语音助手。请用简短、自然的中文回答用户录音中的问题，"
    "尽量在三句话内回答。信息不足时说明不确定，不编造。"
    "只有本轮提供图片时才结合图片回答，没有图片时不能声称看到了现场。"
)


class ProbeError(RuntimeError):
    """A stable code, never an upstream exception or credential."""


def digest(data):
    return hashlib.sha256(data).hexdigest()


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
             clock=time.monotonic):
    url = endpoint(workspace)
    validate_api_key(api_key)
    if not math.isfinite(timeout_s) or not 0 < timeout_s <= 120:
        raise ProbeError("timeout_invalid")
    if connector is None:
        try:
            import websocket
        except ImportError:
            raise ProbeError("install_websocket_client") from None
        connector = websocket.create_connection
    started = clock()
    deadline = started + timeout_s
    ws = None
    events = 0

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
            raise ProbeError("server_error_check_model_permission_and_workspace")
        return event

    def wait_for(kind):
        while receive()["type"] != kind:
            pass

    try:
        ws = connector(url, header=["Authorization: Bearer " + api_key],
                       timeout=min(15, remaining()), redirect_limit=0)
        wait_for("session.created")
        send({"type": "session.update", "session": {
            "modalities": ["text", "audio"], "turn_detection": None,
            "input_audio_transcription": None, "instructions": INSTRUCTIONS,
            "audio": {
                "input": {"format": {"type": "pcm", "sample_rate": 16000,
                    "sample_format": "s16le", "channels": 1,
                    "packing": "interleaved", "channel_layout": "mono"}},
                "output": {"voice": "longanlingxin",
                           "format": {"type": "pcm", "sample_rate": 24000}},
            },
        }})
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
        while True:
            event = receive()
            kind = event["type"]
            if kind == "response.audio.delta":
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
                text = (texts["audio_transcript"] or texts["text"]).strip()
                if not audio or len(audio) % 2 or not text:
                    raise ProbeError("response_missing_text_or_audio")
                usage = response.get("usage", {})
                usage = usage if isinstance(usage, dict) else {}
                return {"pcm": bytes(audio), "text": text.replace(api_key, "[REDACTED]"),
                        "elapsed_ms": round((clock() - started) * 1000, 2),
                        "usage": {k: usage[k] for k in ("input_tokens", "output_tokens", "total_tokens")
                                  if type(usage.get(k)) is int}}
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
