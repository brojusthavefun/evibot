"""Single microphone ownership shared by local wake and inspection requests.

Network threads can submit/cancel; only the main audio worker takes a ticket
and runs hardware. No ROS or cloud imports, no persistent/replayed work queue.
"""

from collections import deque
from dataclasses import dataclass, field
import threading
import time

from .voice_inquiry import InspectionVoiceResult


@dataclass
class InquiryTicket:
    request: object
    deadline: float
    cancelled: threading.Event = field(default_factory=threading.Event)
    done: threading.Event = field(default_factory=threading.Event)
    started: bool = False
    result: object = None


class VoiceCoordinator:
    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._lock = threading.Lock()
        self._owner = None
        self._ticket = None
        self._closing = False
        self._seen = deque(maxlen=512)

    def state(self):
        with self._lock:
            return "stopping" if self._closing else self._owner or "idle"

    def claim_wake(self):
        with self._lock:
            if self._closing or self._owner is not None:
                return False
            self._owner = "wake"
            return True

    def finish_wake(self):
        with self._lock:
            if self._owner == "wake":
                self._owner = None

    def submit(self, request):
        request.validate()
        with self._lock:
            if self._closing:
                return InspectionVoiceResult(request.request_id, request.item_id, "error",
                                             error_code="voice_controller_stopping")
            if request.request_id in self._seen:
                return InspectionVoiceResult(request.request_id, request.item_id, "error",
                                             error_code="inquiry_request_already_seen")
            if self._owner is not None:
                return InspectionVoiceResult(request.request_id, request.item_id, "busy")
            ticket = InquiryTicket(request, self.clock()+request.timeout_s)
            self._seen.append(request.request_id)
            self._ticket, self._owner = ticket, "inspection"
            return ticket

    def take_pending(self):
        with self._lock:
            ticket = self._ticket
            if ticket is None or ticket.started or self._closing:
                return None
            if ticket.cancelled.is_set() or self.clock() >= ticket.deadline:
                ticket.result = InspectionVoiceResult(ticket.request.request_id, ticket.request.item_id,
                    "cancelled" if ticket.cancelled.is_set() else "error",
                    error_code="inquiry_cancelled" if ticket.cancelled.is_set() else "inquiry_deadline_exceeded")
                ticket.done.set()
                self._ticket = self._owner = None
                return None
            ticket.started = True
            return {"source": "inspection_request", "request_id": ticket.request.request_id}

    def run_pending(self, request_id, executor):
        """Called on the audio worker only, after destroying the wake subscription."""
        with self._lock:
            ticket = self._ticket
            if ticket is None or not ticket.started or ticket.request.request_id != request_id:
                raise ValueError("inquiry_ticket_does_not_match")
        try:
            result = executor.inquire(ticket.request, deadline=ticket.deadline, cancel_event=ticket.cancelled)
            result.validate_for(ticket.request)
        except BaseException:
            # Do not strand the waiting client on shutdown or adapter failure.
            result = InspectionVoiceResult(ticket.request.request_id, ticket.request.item_id, "error",
                                           error_code="inquiry_worker_failed")
            raise
        finally:
            with self._lock:
                ticket.result = result
                ticket.done.set()
                self._ticket = self._owner = None
        return result

    def cancel(self, request_id):
        with self._lock:
            if self._ticket is None or self._ticket.request.request_id != request_id:
                return False
            self._ticket.cancelled.set()
            return True

    def shutdown(self):
        with self._lock:
            self._closing = True
            if self._ticket is not None:
                ticket = self._ticket
                ticket.cancelled.set()
                if not ticket.started:
                    ticket.result = InspectionVoiceResult(ticket.request.request_id, ticket.request.item_id,
                                                         "cancelled", error_code="voice_controller_stopping")
                    ticket.done.set()
                    self._ticket = self._owner = None


class CoordinatedBridge:
    """All hardware calls still run through the one validated ROS bridge."""

    def __init__(self, bridge, coordinator):
        self.bridge, self.coordinator = bridge, coordinator

    def __getattr__(self, name):
        return getattr(self.bridge, name)

    def wait_for_wake(self, timeout_s):
        self.coordinator.finish_wake()
        return self.bridge.wait_for_wake(timeout_s, idle_poll=self.coordinator.take_pending,
                                         accept_wake=self.coordinator.claim_wake)
