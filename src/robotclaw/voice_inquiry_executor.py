"""Single-owner proactive question executor. ROS/cloud adapters are injected."""

from dataclasses import replace
import hashlib
import json
from pathlib import Path
import re
import threading
import time

from .audio_io import new_session
from .voice_inquiry import InspectionVoiceResult

HELP_QUESTION = "您好，请问需要帮助吗？"


class InquiryError(RuntimeError):
    """Stable local code."""


def help_answer(question, transcript):
    """Accept only finite explicit phrases repeated with one consistent meaning.

    This is a routing hint, not a health/safety conclusion or calibrated score.
    """
    if question != HELP_QUESTION or re.search(r"[?？]", transcript):
        return "unknown"
    # Split before removing whitespace: "不，需要帮助" must not become a decline.
    clauses = [re.sub(r"\s", "", part) for part in re.split(r"[，。！、,.!；;\r\n]+", transcript)]
    clauses = [part for part in clauses if part]
    phrases = {
        "needs_help": ("需要", "需要帮助", "我需要帮助", "是的我需要帮助", "请帮帮我", "帮帮我"),
        "declined_help": ("不需要", "不需要帮助", "我不需要帮助", "不用帮助", "不用了谢谢", "不需要谢谢"),
    }
    for state, allowed in phrases.items():
        # File ASR can omit punctuation, so allow concatenated explicit phrases too.
        pattern = "(?:" + "|".join(re.escape(phrase) for phrase in allowed) + ")+"
        if clauses and all(re.fullmatch(pattern, part) for part in clauses):
            return state
    return "unknown"


class InspectionVoiceExecutor:
    """Invoke on its owning worker; cancel() is safe from a different thread.

    The shared controller must arbitrate user-chat versus inquiry ownership.
    This instance rejects concurrent inquiries, but does not start any driver.
    """

    def __init__(self, output_root, *, prompt, play, record, transcribe,
                 barge_in=False, clock=time.monotonic, wall_clock=time.time):
        self.output_root = Path(output_root)
        self.prompt, self.play, self.record, self.transcribe = prompt, play, record, transcribe
        self.barge_in = bool(barge_in)
        self.clock, self.wall_clock = clock, wall_clock
        self._guard = threading.Lock()
        self._active = None

    def cancel(self, request_id):
        with self._guard:
            if self._active is None or self._active[0] != request_id:
                return False
            self._active[1].set()
            return True

    def inquire(self, request, *, deadline=None, cancel_event=None):
        request.validate()
        with self._guard:
            if self._active is not None:
                return InspectionVoiceResult(request.request_id, request.item_id, "busy")
            cancelled = cancel_event if cancel_event is not None else threading.Event()
            self._active = (request.request_id, cancelled)
        started = self.clock()
        deadline = min(started + request.timeout_s, deadline) if deadline is not None else started + request.timeout_s
        record_path = None
        audio = {}
        audit = {"schema_version": "inspection-voice-execution-v1", "request": request.to_dict(),
                 "started_at": self.wall_clock(), "cloud_attempted": False,
                 "cloud_completed": False, "inspection_evidence": False, "timings_ms": {}}

        def check(reserve=0):
            if cancelled.is_set():
                raise InquiryError("inquiry_cancelled")
            budget = deadline - self.clock()
            if budget <= reserve:
                raise InquiryError("inquiry_deadline_exceeded")
            return budget

        def mark(name, before):
            audit["timings_ms"][name] = round((self.clock()-before)*1000, 3)

        try:
            _, folder = new_session(self.output_root)
            record_path = folder / "inquiry.json"
            # Snapshot association is validated locally, never sent as audio evidence.
            if request.scene is not None:
                check()
                scene_path = Path(request.scene.image_path)
                with scene_path.open("rb") as f:
                    image = f.read(10*1024*1024+1)
                if len(image) > 10*1024*1024 or hashlib.sha256(image).hexdigest() != request.scene.image_sha256:
                    raise InquiryError("inquiry_scene_digest_mismatch")
                if request.scene.captured_at_s > self.wall_clock() + 1:
                    raise InquiryError("inquiry_scene_time_in_future")
                audit["scene_verified"] = True
                audit["scene_age_s"] = self.wall_clock() - request.scene.captured_at_s
                # No freshness threshold is invented; captain decides whether to re-observe.
            check()
            prompt = self.prompt(request.question)
            audit["question_prompt"] = prompt
            # Budget includes local playback, capture, ASR and cleanup.
            check(prompt["duration_s"] + 7)
            before = self.clock()
            if not self.barge_in:
                self.play(prompt["path"], timeout_s=min(check(), prompt["duration_s"]+2),
                          cancel_event=cancelled)
                mark("question_playback", before)
                check(3)
                before = self.clock()
                capture = self.record(folder, deadline=deadline, cancel_event=cancelled)
            else:
                # Barge-in: capture runs first, prompt plays concurrently, and the
                # first confirmed speech onset aborts local playback only.
                onset = threading.Event()
                captured = {}
                failures = []

                def _capture_while_playing():
                    try:
                        captured["result"] = self.record(
                            folder, deadline=deadline, cancel_event=cancelled,
                            on_speech_onset=lambda info=None: onset.set())
                    except BaseException as exc:  # re-raised on the owning worker
                        failures.append(exc)

                worker = threading.Thread(target=_capture_while_playing,
                                          name="inquiry-barge-in-capture", daemon=True)
                worker.start()
                playback = {}
                try:
                    playback = self.play(
                        prompt["path"], timeout_s=min(check(), prompt["duration_s"]+2),
                        cancel_event=cancelled, abort_event=onset) or {}
                finally:
                    remaining = max(0.0, deadline - self.clock())
                    worker.join(timeout=remaining if remaining else 0.0)
                mark("question_playback", before)
                if failures:
                    raise failures[0]
                if "result" not in captured:
                    raise InquiryError("inquiry_capture_incomplete")
                audit["barge_in"] = {
                    "enabled": True,
                    "triggered": bool(onset.is_set()),
                    "prompt_duration_s": prompt["duration_s"],
                    "played_ms": playback.get("played_ms"),
                }
                capture = captured["result"]
            audit["capture"] = capture
            audio = capture["audio"]
            mark("capture", before)
            check()
            if not capture.get("stream_matches_saved_capture") or not capture.get("captured_live"):
                raise InquiryError("inquiry_requires_verified_live_capture")
            decision = capture.get("endpoint", {})
            if not decision.get("speech_confirmed"):
                if decision.get("reason") != "no_speech":
                    raise InquiryError("inquiry_capture_decision_invalid")
                result = InspectionVoiceResult(request.request_id, request.item_id, "no_response")
            else:
                check()
                before = self.clock()
                audit["cloud_attempted"] = True
                transcription = self.transcribe(audio, timeout_s=check(), cancel_event=cancelled)
                mark("input_transcription", before)
                check()
                if (transcription.get("source") != "conversation.item.input_audio_transcription.completed"
                        or transcription.get("assistant_response_requested") is not False):
                    raise InquiryError("inquiry_requires_human_input_transcript")
                audit["cloud_completed"] = True
                audit["input_transcription"] = transcription
                text = transcription.get("transcript")
                if not isinstance(text, str) or not text.strip():
                    raise InquiryError("inquiry_speech_transcript_empty")
                state = help_answer(request.question, text)
                result = InspectionVoiceResult(request.request_id, request.item_id,
                    "answered" if state != "unknown" else "uncertain", human_transcript=text,
                    help_state=state)
        except BaseException as exc:
            if isinstance(exc, (KeyboardInterrupt, SystemExit)):
                code = "inquiry_cancelled"
            elif isinstance(exc, InquiryError) or type(exc).__name__ in {"ProbeError", "WakeError", "AudioError"}:
                code = str(exc)
            else:
                code = "inquiry_local_io_or_adapter_error"
            if type(exc).__name__ == "ProbeError" and getattr(exc, "asr_diagnostics", None) is not None:
                audit["asr_diagnostics"] = exc.asr_diagnostics
            if type(exc).__name__ == "WakeError" and getattr(exc, "capture_diagnostics", None) is not None:
                audit["capture_diagnostics"] = exc.capture_diagnostics
            status = "cancelled" if code == "inquiry_cancelled" else "error"
            result = InspectionVoiceResult(request.request_id, request.item_id, status, error_code=code)
        finally:
            with self._guard:
                self._active = None
        result = replace(result, audio_path=audio.get("path"), audio_sha256=audio.get("sha256"),
                         record_path=str(record_path) if record_path else None)
        audit.update(result=result.to_dict(request), finished_at=self.wall_clock(),
                     elapsed_ms=round((self.clock()-started)*1000, 3))
        if record_path is not None:
            try:
                with record_path.open("x", encoding="utf-8") as f:
                    json.dump(audit, f, ensure_ascii=False, indent=2)
            except OSError:
                result = replace(result, status="error", human_transcript=None, help_state="unknown",
                                 error_code="inquiry_record_write_failed")
        return result
