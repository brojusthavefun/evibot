"""Transcribe one human answer with Omni's input ASR, never assistant output.

Protocol references: Model Studio client-events and server-events. A manual
commit starts input transcription; this client never sends response.create.
The ASR-only combination must still be verified with the robot's subscription.
"""

import base64
import json
import math
import socket
import time
import uuid

if __package__:
    from .omni_probe import MAX_EVENT_BYTES, ProbeError, digest, endpoint, validate_api_key
else:
    from omni_probe import MAX_EVENT_BYTES, ProbeError, digest, endpoint, validate_api_key

ASR_MODEL = "qwen3-asr-flash-realtime"


def configuration_summary(session):
    """Allowlist only shapes, fixed enum values and comparisons, never raw config.

    A server config can contain instructions, URLs or credentials. It must not
    be dumped as a debugging shortcut, even when configuration is rejected.
    """
    if not isinstance(session, dict):
        return {"session_object": False}

    def field(obj, name):
        value = obj.get(name)
        result = {"present": name in obj, "kind": (
            "null" if value is None else "object" if isinstance(value, dict) else "other")}
        if isinstance(value, dict):
            result["model_matches_requested"] = value.get("model") == ASR_MODEL
            for key in ("model", "type"):
                item = value.get(key)
                result[key] = item if item is None or item in (
                    ASR_MODEL, "gummy-realtime-v1", "whisper-1",
                    "server_vad", "semantic_vad", "semantic_vad_ec") else "other_value_omitted"
        return result

    result = {"session_object": True,
              **{name: field(session, name) for name in ("turn_detection", "input_audio_transcription")}}
    audio = session.get("audio")
    audio_input = audio.get("input") if isinstance(audio, dict) else None
    if isinstance(audio_input, dict):
        result["audio_input"] = {name: field(audio_input, name) for name in (
            "turn_detection", "transcription", "input_audio_transcription")}
    return result


def transcribe_answer(pcm, workspace, api_key, *, timeout_s=15, cancel_event=None,
                      connector=None, clock=time.monotonic):
    url = endpoint(workspace)
    validate_api_key(api_key)
    if (not isinstance(pcm, bytes) or not 3200 <= len(pcm) <= 960000 or len(pcm) % 2):
        raise ProbeError("asr_requires_pcm16le_mono_16k_0_1_to_30_seconds")
    if type(timeout_s) not in (int, float) or not math.isfinite(timeout_s) or not 0 < timeout_s <= 120:
        raise ProbeError("asr_timeout_invalid")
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
    count = 0
    configuration = None
    any_audio_sent = False
    commit_sent = False

    def remaining():
        if cancel_event is not None and cancel_event.is_set():
            raise ProbeError("inquiry_cancelled")
        budget = deadline - clock()
        if budget <= 0:
            raise ProbeError("inquiry_deadline_exceeded")
        return budget

    def send(event):
        ws.settimeout(min(1, remaining()))
        ws.send(json.dumps({"event_id": "inquiry_" + uuid.uuid4().hex, **event}))

    def receive():
        nonlocal count
        while True:
            ws.settimeout(min(0.2, remaining()))
            try:
                raw = ws.recv()
            except Exception as exc:
                if isinstance(exc, (TimeoutError, socket.timeout)) or type(exc).__name__ == "WebSocketTimeoutException":
                    continue
                raise
            count += 1
            if count > 4096:
                raise ProbeError("asr_too_many_server_events")
            if not raw:
                raise ProbeError("asr_connection_closed_before_transcript")
            if len(raw) > MAX_EVENT_BYTES:
                raise ProbeError("asr_server_event_too_large")
            try:
                event = json.loads(raw)
            except (ValueError, UnicodeError):
                raise ProbeError("asr_invalid_server_event") from None
            if not isinstance(event, dict) or not isinstance(event.get("type"), str):
                raise ProbeError("asr_invalid_server_event")
            if event["type"] == "error":
                raise ProbeError("asr_server_error_check_permission_and_configuration")
            return event

    def wait_for(kind):
        while True:
            event = receive()
            if event["type"] == kind:
                return event

    try:
        ws = connector(url, header=["Authorization: Bearer " + api_key],
                       timeout=min(5, remaining()), redirect_limit=0)
        wait_for("session.created")
        send({"type": "session.update", "session": {
            "modalities": ["text"], "turn_detection": None,
            "input_audio_transcription": {"model": ASR_MODEL},
            "audio": {"input": {"format": {"type": "pcm", "sample_rate": 16000,
                "sample_format": "s16le", "channels": 1,
                "packing": "interleaved", "channel_layout": "mono"}}},
        }})
        updated = wait_for("session.updated")
        session = updated.get("session")
        configuration = configuration_summary(session)
        # The Beijing 3.8 endpoint omits turn_detection after acknowledging our
        # explicit null update (observed on 2026-11-27). An explicit non-null
        # detector still contradicts manual commit and must be rejected.
        if (not isinstance(session, dict) or session.get("turn_detection") is not None
                or not isinstance(session.get("input_audio_transcription"), dict)
                or session["input_audio_transcription"].get("model") != ASR_MODEL):
            raise ProbeError("asr_configuration_not_confirmed")
        for offset in range(0, len(pcm), 3200):
            any_audio_sent = True
            send({"type": "input_audio_buffer.append",
                  "audio": base64.b64encode(pcm[offset:offset+3200]).decode("ascii")})
        commit_sent = True
        send({"type": "input_audio_buffer.commit"})
        item_id = None
        pending = []
        while True:
            event = receive()
            kind = event["type"]
            if kind == "input_audio_buffer.committed":
                if item_id is not None or not isinstance(event.get("item_id"), str) or not 0 < len(event["item_id"]) <= 256:
                    raise ProbeError("asr_committed_item_invalid")
                item_id = event["item_id"]
            elif kind in {"conversation.item.input_audio_transcription.completed",
                          "conversation.item.input_audio_transcription.failed"}:
                pending.append(event)
                if len(pending) > 16:
                    raise ProbeError("asr_too_many_transcript_items")
            if item_id is None:
                continue
            for final in pending:
                # Reject unrelated items instead of binding another person's answer.
                if final.get("item_id") != item_id or final.get("content_index") != 0:
                    raise ProbeError("asr_transcript_item_mismatch")
                if final["type"].endswith(".failed"):
                    raise ProbeError("asr_input_transcription_failed")
                text = final.get("transcript")
                if not isinstance(text, str) or len(text) > 4000:
                    raise ProbeError("asr_transcript_invalid")
                remaining()
                return {"transcript": text.strip(), "confidence": None,
                        "source": "conversation.item.input_audio_transcription.completed",
                        "model": ASR_MODEL, "item_id": item_id,
                        "sent_pcm_sha256": digest(pcm),
                        "elapsed_ms": round((clock()-started)*1000, 3),
                        "configuration": configuration,
                        "assistant_response_requested": False}
    except ProbeError as exc:
        if configuration is not None:
            exc.asr_diagnostics = {"configuration": configuration,
                                   "audio_upload_attempted": any_audio_sent,
                                   "input_commit_attempted": commit_sent}
        raise
    except Exception as exc:
        if getattr(exc, "status_code", None) in (401, 403):
            code = "asr_authentication_or_permission_failed"
        elif isinstance(exc, (TimeoutError, socket.timeout)) or type(exc).__name__ == "WebSocketTimeoutException":
            code = "asr_transport_timeout"
        else:
            code = "asr_transport_failed"
        raise ProbeError(code) from None
    finally:
        if ws is not None:
            try:
                ws.close(timeout=0)
            except Exception:
                pass
