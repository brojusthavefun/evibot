"""Single audio ownership and cancellation; hardware stays on its owning worker."""

from types import SimpleNamespace
import threading

import pytest

from src.robotclaw.voice_controller import VoiceCoordinator, CoordinatedBridge
from src.robotclaw.voice_inquiry import InspectionVoiceRequest, InspectionVoiceResult
from src.robotclaw.voice_inquiry_executor import HELP_QUESTION


def req(name="one"):
    return InspectionVoiceRequest(name, "T4", HELP_QUESTION)


def test_wake_busy_and_inquiry_busy_never_steal_or_queue_another_capture():
    controller = VoiceCoordinator()
    assert controller.claim_wake()
    assert controller.submit(req()).status == "busy"
    controller.finish_wake()
    ticket = controller.submit(req())
    assert not controller.claim_wake() and controller.submit(req("two")).status == "busy"
    assert controller.take_pending() == {"source": "inspection_request", "request_id": "one"}
    assert controller.take_pending() is None
    caller = threading.get_ident()
    seen = []

    def inquire(request, **options):
        seen.append((threading.get_ident(), options))
        assert options["cancel_event"] is ticket.cancelled
        return InspectionVoiceResult(request.request_id, request.item_id, "uncertain", human_transcript="不知道")

    result = controller.run_pending("one", SimpleNamespace(inquire=inquire))
    assert seen[0][0] == caller and result.status == "uncertain" and ticket.done.is_set()
    assert controller.state() == "idle" and controller.claim_wake()


def test_cancel_or_expire_before_worker_dispatch_never_asks_question():
    now = [10]
    controller = VoiceCoordinator(clock=lambda: now[0])
    first = controller.submit(req())
    assert not controller.cancel("wrong") and controller.cancel("one")
    assert controller.take_pending() is None
    assert first.done.is_set() and first.result.status == "cancelled"
    second = controller.submit(req("two"))
    now[0] = second.deadline
    assert controller.take_pending() is None and second.result.error_code == "inquiry_deadline_exceeded"
    assert controller.state() == "idle"


def test_active_cancellation_only_sets_current_event_and_keeps_device_busy_until_worker_returns():
    controller = VoiceCoordinator()
    ticket = controller.submit(req())
    controller.take_pending()
    ready, release = threading.Event(), threading.Event()

    def inquire(request, **options):
        ready.set()
        assert release.wait(2)
        assert options["cancel_event"].is_set()
        return InspectionVoiceResult(request.request_id, request.item_id, "cancelled")

    worker = threading.Thread(target=controller.run_pending, args=("one", SimpleNamespace(inquire=inquire)))
    worker.start()
    assert ready.wait(2)
    try:
        assert not controller.cancel("other") and controller.cancel("one")
        assert not ticket.done.is_set() and controller.submit(req("two")).status == "busy"
    finally:
        release.set(); worker.join(2)
    assert ticket.done.is_set() and ticket.result.status == "cancelled" and controller.state() == "idle"


def test_shutdown_cancels_pending_and_rejects_all_new_work():
    controller = VoiceCoordinator()
    ticket = controller.submit(req())
    controller.shutdown()
    assert ticket.done.is_set() and ticket.result.status == "cancelled"
    assert controller.take_pending() is None and not controller.claim_wake()
    assert controller.submit(req("two")).error_code == "voice_controller_stopping"


def test_completed_request_id_is_not_replayed():
    controller = VoiceCoordinator()
    controller.submit(req()); controller.take_pending()
    controller.run_pending("one", SimpleNamespace(inquire=lambda r, **kw:
        InspectionVoiceResult(r.request_id, r.item_id, "no_response")))
    assert controller.submit(req()).error_code == "inquiry_request_already_seen"


def test_simultaneous_wake_and_inquiry_have_exactly_one_owner():
    for _ in range(10):
        controller = VoiceCoordinator()
        barrier = threading.Barrier(3)
        outcomes = {}

        def wake():
            barrier.wait(); outcomes["wake"] = controller.claim_wake()

        def submit():
            barrier.wait(); outcomes["inquiry"] = controller.submit(req())

        workers = [threading.Thread(target=wake), threading.Thread(target=submit)]
        for worker in workers: worker.start()
        barrier.wait()
        for worker in workers: worker.join(2)
        assert outcomes["wake"] != (not isinstance(outcomes["inquiry"], InspectionVoiceResult))


def test_proxy_releases_only_previous_wake_and_delegates_control_polling():
    controller = VoiceCoordinator()
    assert controller.claim_wake()
    seen = []
    bridge = SimpleNamespace(wait_for_wake=lambda timeout, **kw: seen.append(kw) or None, recording=False)
    proxy = CoordinatedBridge(bridge, controller)
    assert proxy.wait_for_wake(None) is None and controller.state() == "idle"
    assert seen[0]["accept_wake"]() is True and not proxy.recording


def test_client_result_deserialization_cannot_promote_evidence_or_mix_identities():
    request = req()
    payload = InspectionVoiceResult(request.request_id, request.item_id, "no_response").to_dict(request)
    assert InspectionVoiceResult.from_dict(payload, request).status == "no_response"
    for field, value in (("request_id", "other"), ("inspection_evidence", True)):
        with pytest.raises(ValueError):
            InspectionVoiceResult.from_dict({**payload, field: value}, request)
