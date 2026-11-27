"""Rechecking a previous capture must preserve identity and never fabricate a new turn."""

import json
import wave

import pytest

from scripts.audio_debug.omni_probe import ProbeError, digest, load_wav
from scripts.audio_debug.transcribe_saved_answer import latest_config_failure, load_failed_answer, recheck
from src.robotclaw.voice_inquiry import InspectionVoiceRequest
from src.robotclaw.voice_inquiry_executor import HELP_QUESTION


def saved_failure(tmp_path):
    folder = tmp_path/"wake-chat-old"/"inquiries"/"turn-a"
    folder.mkdir(parents=True)
    audio = folder/"audio.wav"
    with wave.open(str(audio), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(16000)
        w.writeframes(b"\x01\0"*1600)
    request = InspectionVoiceRequest("old-request", "T4", HELP_QUESTION)
    record = {"schema_version": "inspection-voice-execution-v1", "request": request.to_dict(),
              "capture": {"captured_live": True, "stream_matches_saved_capture": True,
                  "endpoint": {"speech_confirmed": True}, "audio": {
                      "path": str(audio), "sha256": digest(audio.read_bytes())}},
              "result": {"request_id": request.request_id, "item_id": request.item_id,
                  "status": "error", "error_code": "asr_configuration_not_confirmed",
                  "audio_sha256": digest(audio.read_bytes())}}
    path = folder/"inquiry.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    return path, audio, record


def test_verified_previous_answer_is_reused_once_without_rewriting_original_or_new_capture(tmp_path):
    path, audio, record = saved_failure(tmp_path)
    before = path.read_bytes(), audio.read_bytes()
    calls = []

    def transcribe(pcm, **kw):
        calls.append(pcm)
        return {"transcript": "不需要帮助。", "source": "conversation.item.input_audio_transcription.completed",
                "assistant_response_requested": False, "sent_pcm_sha256": digest(pcm)}

    assert latest_config_failure(tmp_path) == path
    assert recheck(path, tmp_path/"rechecks", transcribe) == 0
    assert calls == [load_wav(audio)[1]]
    assert before == (path.read_bytes(), audio.read_bytes())
    audit = json.loads(next((tmp_path/"rechecks").glob("*/asr-recheck.json")).read_text(encoding="utf-8"))
    assert audit["source_request"]["request_id"] == "old-request"
    assert audit["human_transcript"] == "不需要帮助。" and audit["help_state"] == "declined_help"
    assert audit["existing_audio_reused"] and not audit["captured_live_this_run"] and not audit["inspection_evidence"]
    assert "result" not in audit  # It is a diagnostic record, not a new inquiry result.


@pytest.mark.parametrize("change", ["wave", "identity", "not_verified"])
def test_mismatched_source_is_rejected_before_upload(tmp_path, change):
    path, audio, record = saved_failure(tmp_path)
    if change == "wave":
        audio.write_bytes(audio.read_bytes()+b"changed")
    else:
        if change == "identity":
            record["result"]["request_id"] = "other-request"
        else:
            record["capture"]["stream_matches_saved_capture"] = False
        path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ProbeError):
        recheck(path, tmp_path/"output", lambda *a, **kw: pytest.fail("uploaded"))


def test_assistant_text_cannot_pass_as_input_transcript_during_recheck(tmp_path):
    path, audio, record = saved_failure(tmp_path)
    assert recheck(path, tmp_path/"rechecks", lambda pcm, **kw: {
        "transcript": "不需要帮助", "source": "response.text.done",
        "assistant_response_requested": True, "sent_pcm_sha256": digest(pcm)}) == 2
    audit = json.loads(next((tmp_path/"rechecks").glob("*/asr-recheck.json")).read_text(encoding="utf-8"))
    assert audit["status"] == "error" and "human_transcript" not in audit
