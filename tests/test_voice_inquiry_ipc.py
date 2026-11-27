"""Real local socket protocol with injected test authentication, never audio/ROS."""

from types import SimpleNamespace
import socket
import threading
import time
import uuid

import pytest

from src.robotclaw.voice_controller import VoiceCoordinator
from src.robotclaw.voice_inquiry import InspectionVoiceRequest, InspectionVoiceResult
from src.robotclaw.voice_inquiry_executor import HELP_QUESTION
from src.robotclaw.voice_inquiry_ipc import LocalInquiryServer, LocalVoiceInquiryPort


@pytest.fixture
def service():
    # This Windows Python has no AF_UNIX. Exercise the real message protocol on
    # socketpair channels; Linux abstract binding + SO_PEERCRED need robot checks.
    controller = VoiceCoordinator()
    server = object.__new__(LocalInquiryServer)
    server.coordinator, server._peer_check = controller, lambda conn: True
    server._closed = threading.Event()
    workers = []

    def connect(address):
        client, accepted = socket.socketpair()

        def serve():
            try:
                server.serve_connection(accepted)
            finally:
                accepted.close()

        worker = threading.Thread(target=serve, daemon=True)
        worker.start(); workers.append(worker)
        return client

    port = LocalVoiceInquiryPort("fixture", _connect=connect, _peer_check=lambda conn: True)
    try:
        yield controller, server, port, connect
    finally:
        server._closed.set(); controller.shutdown()
        for worker in workers: worker.join(3)


def request():
    return InspectionVoiceRequest(uuid.uuid4().hex, "T4", HELP_QUESTION, timeout_s=3)


def take(controller):
    deadline = time.monotonic()+2
    while time.monotonic() < deadline:
        trigger = controller.take_pending()
        if trigger is not None:
            return trigger
        time.sleep(0.01)
    pytest.fail("No ticket delivered")


def test_real_client_returns_matching_result_while_hardware_runs_only_on_main_worker(service):
    controller, server, port, path = service
    assert port.status() == "idle"
    req = request()
    results = []
    client = threading.Thread(target=lambda: results.append(port.inquire(req)))
    client.start()
    trigger = take(controller)
    calls = []

    def inquire(r, **kw):
        calls.append(threading.get_ident())
        return InspectionVoiceResult(r.request_id, r.item_id, "answered", human_transcript="需要帮助",
                                     help_state="needs_help")

    controller.run_pending(trigger["request_id"], SimpleNamespace(inquire=inquire))
    client.join(2)
    assert not client.is_alive() and results[0].help_state == "needs_help"
    assert results[0].request_id == req.request_id and calls == [threading.get_ident()]
    assert port.status() == "idle"


def test_real_client_receives_busy_during_user_question_without_creating_a_ticket(service):
    controller, server, port, path = service
    assert controller.claim_wake()
    assert port.status() == "wake" and port.inquire(request()).status == "busy"
    assert controller.take_pending() is None


def test_real_cancel_connection_only_cancels_matching_pending_request(service):
    controller, server, port, path = service
    req = request()
    results = []
    client = threading.Thread(target=lambda: results.append(port.inquire(req)))
    client.start()
    deadline = time.monotonic()+2
    while controller.state() == "idle" and time.monotonic() < deadline:
        time.sleep(0.01)
    assert not port.cancel("unrelated") and port.cancel(req.request_id)
    assert controller.take_pending() is None
    client.join(2)
    assert not client.is_alive() and results[0].status == "cancelled"


def test_mismatched_peer_is_rejected_without_accepting_work(service):
    controller, server, port, connect = service
    untrusted = LocalVoiceInquiryPort("fixture", _connect=connect, _peer_check=lambda conn: False)
    result = untrusted.inquire(request())
    assert result.status == "error" and result.error_code == "voice_ipc_peer_user_mismatch"
    assert controller.state() == "idle"
