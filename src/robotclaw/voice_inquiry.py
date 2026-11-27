"""Inspection -> voice contract, independent of ROS, agent rules and motion.

The captain owns when to inquire. The single-owner voice controller owns
speaking/listening; this module defines the exchange without starting hardware.
"""

from dataclasses import asdict, dataclass
import math
from pathlib import PurePosixPath
import re
from typing import Optional, Protocol

SCHEMA_VERSION = "inspection-voice-inquiry-v1"
INQUIRY_STATUSES = {"answered", "uncertain", "no_response", "busy", "cancelled", "error", "not_configured"}
HELP_STATES = {"needs_help", "declined_help", "unknown"}


def _identifier(value):
    return (isinstance(value, str) and 0 < len(value) <= 128
            and not any(ord(c) < 32 for c in value))


@dataclass(frozen=True)
class InquiryScene:
    capture_id: str
    image_path: str
    image_sha256: str
    captured_at_s: float

    def validate(self):
        if not _identifier(self.capture_id):
            raise ValueError("inquiry_capture_id_invalid")
        if (not isinstance(self.image_path, str) or not self.image_path.startswith("/")
                or ".." in PurePosixPath(self.image_path).parts
                or any(ord(c) < 32 for c in self.image_path)):
            raise ValueError("inquiry_image_path_invalid")
        if not isinstance(self.image_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", self.image_sha256):
            raise ValueError("inquiry_image_digest_invalid")
        if (type(self.captured_at_s) not in (int, float) or not math.isfinite(self.captured_at_s)
                or self.captured_at_s <= 0):
            raise ValueError("inquiry_capture_time_invalid")


@dataclass(frozen=True)
class InspectionVoiceRequest:
    request_id: str
    item_id: str
    question: str
    timeout_s: float = 30.0
    scene: Optional[InquiryScene] = None
    reason: str = "inspection_needs_human_confirmation"

    def validate(self):
        if not _identifier(self.request_id) or not _identifier(self.item_id):
            raise ValueError("inquiry_request_identity_invalid")
        if not isinstance(self.question, str) or not 0 < len(self.question.strip()) <= 500:
            raise ValueError("inquiry_question_invalid")
        if type(self.timeout_s) not in (int, float) or not math.isfinite(self.timeout_s) or not 1 <= self.timeout_s <= 120:
            raise ValueError("inquiry_timeout_invalid")
        if not isinstance(self.reason, str) or len(self.reason) > 500:
            raise ValueError("inquiry_reason_invalid")
        if self.scene is not None:
            if not isinstance(self.scene, InquiryScene):
                raise ValueError("inquiry_scene_invalid")
            self.scene.validate()

    def to_dict(self):
        self.validate()
        return {"schema_version": SCHEMA_VERSION, **asdict(self)}

    @classmethod
    def from_dict(cls, payload):
        if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
            raise ValueError("inquiry_schema_invalid")
        values = {k: v for k, v in payload.items() if k != "schema_version"}
        try:
            if values.get("scene") is not None:
                values["scene"] = InquiryScene(**values["scene"])
            request = cls(**values)
        except TypeError:
            raise ValueError("inquiry_fields_invalid") from None
        request.validate()
        return request


@dataclass(frozen=True)
class InspectionVoiceResult:
    request_id: str
    item_id: str
    status: str
    human_transcript: Optional[str] = None
    help_state: str = "unknown"
    transcript_confidence: Optional[float] = None
    audio_path: Optional[str] = None
    audio_sha256: Optional[str] = None
    record_path: Optional[str] = None
    error_code: Optional[str] = None

    def validate_for(self, request):
        request.validate()
        if (self.request_id, self.item_id) != (request.request_id, request.item_id):
            raise ValueError("inquiry_result_does_not_match_request")
        if (not isinstance(self.status, str) or self.status not in INQUIRY_STATUSES
                or not isinstance(self.help_state, str) or self.help_state not in HELP_STATES):
            raise ValueError("inquiry_result_status_invalid")
        if self.status in {"answered", "uncertain"}:
            if not isinstance(self.human_transcript, str) or not self.human_transcript.strip():
                raise ValueError("inquiry_human_transcript_required")
        elif self.human_transcript is not None or self.help_state != "unknown":
            raise ValueError("inquiry_unanswered_cannot_supply_confirmation")
        if self.status == "uncertain" and self.help_state != "unknown":
            raise ValueError("inquiry_uncertain_cannot_supply_confirmation")
        score = self.transcript_confidence
        if score is not None and (type(score) not in (int, float) or not math.isfinite(score) or not 0 <= score <= 1):
            raise ValueError("inquiry_transcript_confidence_invalid")
        if self.audio_sha256 is not None and (not isinstance(self.audio_sha256, str)
                                             or not re.fullmatch(r"[0-9a-f]{64}", self.audio_sha256)):
            raise ValueError("inquiry_audio_digest_invalid")

    def to_dict(self, request):
        self.validate_for(request)
        return {"schema_version": SCHEMA_VERSION, **asdict(self), "inspection_evidence": False}

    @classmethod
    def from_dict(cls, payload, request):
        if (not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION
                or payload.get("inspection_evidence") is not False):
            raise ValueError("inquiry_result_schema_invalid")
        try:
            result = cls(**{k: v for k, v in payload.items()
                            if k not in {"schema_version", "inspection_evidence"}})
        except TypeError:
            raise ValueError("inquiry_result_fields_invalid") from None
        result.validate_for(request)
        return result


class VoiceInquiryPort(Protocol):
    def inquire(self, request: InspectionVoiceRequest) -> InspectionVoiceResult:
        """No wake word; single controller returns busy instead of taking over a turn.

        Invoke from a worker, not a ROS executor/stop handler. timeout_s bounds
        the complete inquiry. A result contains human input, never assistant text.
        """
        ...

    def cancel(self, request_id: str) -> bool:
        """Cancel only the matching inspection inquiry; never another owner's turn."""
        ...


class UnconfiguredVoiceInquiryPort:
    """Explicit reservation: do not imply that active inquiry is already deployed."""

    def inquire(self, request):
        request.validate()
        return InspectionVoiceResult(request.request_id, request.item_id, "not_configured",
                                     error_code="inspection_voice_backend_not_configured")

    def cancel(self, request_id):
        if not _identifier(request_id):
            raise ValueError("inquiry_request_identity_invalid")
        return False
