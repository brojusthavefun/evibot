"""Same-user Linux IPC for the single voice owner; no ROS dependency or TCP port.

An abstract UNIX socket disappears with its owner, avoiding stale socket files
after a crash. SO_PEERCRED verifies the user at both ends. No client retries.
"""

import json
import os
import select
import socket
import struct
import sys
import threading
import time

from .voice_inquiry import InspectionVoiceRequest, InspectionVoiceResult

IPC_SCHEMA = "inspection-voice-ipc-v1"
MAX_WIRE_BYTES = 32768


class InquiryIpcError(RuntimeError):
    pass


def default_address():
    if not sys.platform.startswith("linux"):
        raise InquiryIpcError("voice_ipc_requires_robot_linux")
    return b"\0evibot.voice.inquiry." + str(os.getuid()).encode("ascii")


def same_user(connection):
    if not sys.platform.startswith("linux"):
        return False
    _, uid, _ = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
    return uid == os.getuid()


def read_message(connection, deadline):
    pending = bytearray()
    while True:
        left = deadline - time.monotonic()
        if left <= 0:
            raise InquiryIpcError("inquiry_ipc_timeout")
        connection.settimeout(min(0.2, left))
        try:
            block = connection.recv(4096)
        except socket.timeout:
            continue
        if not block:
            raise InquiryIpcError("inquiry_ipc_connection_closed")
        pending.extend(block)
        if len(pending) > MAX_WIRE_BYTES:
            raise InquiryIpcError("inquiry_ipc_message_too_large")
        if b"\n" in pending:
            line, tail = bytes(pending).split(b"\n", 1)
            if tail:
                raise InquiryIpcError("inquiry_ipc_one_message_per_connection")
            try:
                message = json.loads(line)
            except (ValueError, UnicodeError):
                raise InquiryIpcError("inquiry_ipc_invalid_json") from None
            if not isinstance(message, dict) or message.get("schema_version") != IPC_SCHEMA:
                raise InquiryIpcError("inquiry_ipc_schema_invalid")
            return message


def send_message(connection, payload, timeout_s=1):
    data = json.dumps({"schema_version": IPC_SCHEMA, **payload}, ensure_ascii=False).encode("utf-8")+b"\n"
    if len(data) > MAX_WIRE_BYTES:
        raise InquiryIpcError("inquiry_ipc_message_too_large")
    connection.settimeout(max(0.001, min(1, timeout_s)))
    connection.sendall(data)


class LocalVoiceInquiryPort:
    """Captain adapter: call inquire() on a worker; it never opens audio devices."""

    def __init__(self, address=None, *, _connect=None, _peer_check=same_user):
        self.address = default_address() if address is None else address
        self._connect = _connect
        self._peer_check = _peer_check

    def _rpc(self, payload, timeout_s):
        deadline = time.monotonic()+timeout_s
        connection = None
        try:
            if self._connect is not None:
                connection = self._connect(self.address)
            else:
                connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                connection.settimeout(min(2, timeout_s))
                connection.connect(self.address)
            if not self._peer_check(connection):
                raise InquiryIpcError("voice_ipc_peer_user_mismatch")
            send_message(connection, payload, deadline-time.monotonic())
            result = read_message(connection, deadline)
            if result.get("ok") is not True:
                raise InquiryIpcError("inquiry_ipc_request_rejected")
            return result
        except InquiryIpcError:
            raise
        except (ConnectionRefusedError, FileNotFoundError):
            raise InquiryIpcError("voice_controller_unavailable") from None
        except socket.timeout:
            raise InquiryIpcError("inquiry_ipc_timeout") from None
        except OSError:
            raise InquiryIpcError("inquiry_ipc_transport_failed") from None
        finally:
            # Closing a pending request also cancels it on the server. We do not
            # retry a timed-out inquiry or turn a lost result into confirmation.
            if connection is not None:
                connection.close()

    def inquire(self, request):
        request.validate()
        try:
            payload = self._rpc({"action": "inquire", "request": request.to_dict()}, request.timeout_s)
            return InspectionVoiceResult.from_dict(payload.get("result"), request)
        except (InquiryIpcError, ValueError) as exc:
            code = str(exc) if isinstance(exc, InquiryIpcError) else "inquiry_ipc_result_invalid"
            return InspectionVoiceResult(request.request_id, request.item_id,
                "not_configured" if code == "voice_controller_unavailable" else "error", error_code=code)

    def cancel(self, request_id):
        if not isinstance(request_id, str) or not 0 < len(request_id) <= 128 or any(ord(c) < 32 for c in request_id):
            raise ValueError("inquiry_request_identity_invalid")
        try:
            return self._rpc({"action": "cancel", "request_id": request_id}, 1).get("cancelled") is True
        except InquiryIpcError:
            return False

    def status(self):
        try:
            state = self._rpc({"action": "status"}, 1).get("state")
            return state if state in {"idle", "wake", "inspection", "stopping"} else "unavailable"
        except InquiryIpcError:
            return "unavailable"


class LocalInquiryServer:
    """Only submits/cancels tickets. ROS and playback stay on the main worker."""

    def __init__(self, coordinator, *, _address=None, _peer_check=same_user):
        self.coordinator, self._peer_check = coordinator, _peer_check
        self.address = default_address() if _address is None else _address
        self._closed = threading.Event()
        self._slots = threading.BoundedSemaphore(4)
        self._listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            self._listener.bind(self.address)
            self._listener.listen(8)
            self._listener.settimeout(0.2)
        except BaseException:
            self._listener.close()
            raise
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def _serve(self):
        while not self._closed.is_set():
            try:
                connection, _ = self._listener.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            if not self._slots.acquire(blocking=False):
                connection.close()
                continue
            threading.Thread(target=self._worker, args=(connection,), daemon=True).start()

    def _worker(self, connection):
        try:
            self.serve_connection(connection)
        finally:
            connection.close()
            self._slots.release()

    def serve_connection(self, connection):
        ticket = None
        try:
            if not self._peer_check(connection):
                return
            message = read_message(connection, time.monotonic()+2)
            action = message.get("action")
            if action == "status":
                send_message(connection, {"ok": True, "state": self.coordinator.state()})
            elif action == "cancel":
                request_id = message.get("request_id")
                if not isinstance(request_id, str) or not 0 < len(request_id) <= 128:
                    raise ValueError("inquiry_request_identity_invalid")
                send_message(connection, {"ok": True, "cancelled": self.coordinator.cancel(request_id)})
            elif action == "inquire":
                request = InspectionVoiceRequest.from_dict(message.get("request"))
                submitted = self.coordinator.submit(request)
                if isinstance(submitted, InspectionVoiceResult):
                    send_message(connection, {"ok": True, "result": submitted.to_dict(request)})
                    return
                ticket = submitted
                while not ticket.done.wait(0.05):
                    if self._closed.is_set() or time.monotonic() >= ticket.deadline:
                        self.coordinator.cancel(request.request_id)
                        return
                    readable, _, _ = select.select([connection], [], [], 0)
                    if readable:
                        # Client EOF, timeout, or extra unexpected bytes: cancel
                        # the same ticket, never somebody else's wake/chat turn.
                        self.coordinator.cancel(request.request_id)
                        return
                send_message(connection, {"ok": True, "result": ticket.result.to_dict(request)})
            else:
                raise ValueError("inquiry_ipc_action_invalid")
        except (OSError, ValueError, InquiryIpcError):
            if ticket is not None:
                self.coordinator.cancel(ticket.request.request_id)
            try:
                send_message(connection, {"ok": False, "error_code": "inquiry_ipc_invalid_request"})
            except (OSError, InquiryIpcError):
                pass

    def close(self):
        self._closed.set()
        self.coordinator.shutdown()
        self._listener.close()
        self._thread.join(timeout=1)
