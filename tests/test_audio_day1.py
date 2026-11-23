"""Audio boundaries tested without a microphone, ROS, credentials or external requests."""

import base64
from dataclasses import asdict
import io
import json
import socket
import struct
from types import SimpleNamespace
import urllib.error
import wave

import pytest

from scripts import audio_day1
from src.robotclaw.audio_io import AlsaWavAudio, AudioError, inspect_wav, new_session
from src.robotclaw.cloud_asr import AsrConfig, QwenAsrClient, _NoRedirect


def make_wav(path, seconds=1, rate=16000, channels=1, value=1000):
    with wave.open(str(path), "wb") as out:
        out.setnchannels(channels)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(struct.pack("<h", value) * int(seconds * rate) * channels)
    return path


class FakeOpener:
    def __init__(self, reply=None, error=None):
        self.reply = reply if reply is not None else {
            "id": "request-123", "choices": [{"finish_reason": "stop", "message": {"content": "我并不正常，有点头晕。"}}],
        }
        self.error = error
        self.requests = []

    def open(self, request, timeout):
        self.requests.append((request, timeout))
        if self.error:
            raise self.error
        return io.BytesIO(json.dumps(self.reply, ensure_ascii=False).encode("utf-8"))


def client(opener):
    return QwenAsrClient(AsrConfig("https://test.example/compatible-mode/v1/chat/completions", "test-secret"), opener)


def configure(monkeypatch):
    monkeypatch.setenv("EVIBOT_ASR_ENDPOINT", "https://test.example/compatible-mode/v1/chat/completions")
    monkeypatch.setenv("DASHSCOPE_API_KEY", "test-secret")


def test_recording_has_pcm_format_and_measured_quality(tmp_path):
    info = inspect_wav(make_wav(tmp_path / "voice.wav", value=32767))
    assert (info.sample_rate, info.channels, info.sample_width, info.duration_s) == (16000, 1, 2, 1.0)
    assert info.peak > 0.99 and info.clipped_ratio == 1.0
    assert len(info.sha256) == 64
    broken = tmp_path / "broken.wav"
    broken.write_bytes((tmp_path / "voice.wav").read_bytes()[:-2])
    with pytest.raises(AudioError, match="wav_truncated"):
        inspect_wav(broken)


def test_alsa_capture_uses_named_devices_and_never_reuses_a_recording(tmp_path, monkeypatch):
    monkeypatch.setattr("src.robotclaw.audio_io.shutil.which", lambda _: "/usr/bin/alsa")
    commands = []

    def run(command, **kwargs):
        commands.append(command)
        if command[0] == "arecord":
            make_wav(command[-1], seconds=2)
        return SimpleNamespace(returncode=0)

    first_id, first = new_session(tmp_path)
    second_id, second = new_session(tmp_path)
    assert first_id != second_id and first != second
    audio = AlsaWavAudio(runner=run)
    info, timing = audio.record(first, seconds=2)
    audio.play(info.path)
    assert "plughw:CARD=L6Microphone,DEV=0" in commands[0]
    assert "plughw:CARD=Device,DEV=0" in commands[1]
    assert timing["finished_at"] >= timing["started_at"]
    assert info.frames == 32000
    with pytest.raises(FileExistsError):
        audio.record(first, seconds=2)
    assert len(commands) == 2


def test_capture_failure_does_not_accept_partial_audio(tmp_path, monkeypatch):
    monkeypatch.setattr("src.robotclaw.audio_io.shutil.which", lambda _: "/usr/bin/arecord")
    _, directory = new_session(tmp_path)

    def fail(command, **kwargs):
        make_wav(command[-1])
        return SimpleNamespace(returncode=1)

    with pytest.raises(AudioError, match="alsa_capture_failed"):
        AlsaWavAudio(runner=fail).record(directory, 2)


def test_cloud_payload_preserves_negation_and_never_fabricates_confidence(tmp_path):
    path = make_wav(tmp_path / "answer.wav")
    opener = FakeOpener()
    response = client(opener).transcribe(path)
    request, timeout = opener.requests[0]
    payload = json.loads(request.data)
    data_uri = payload["messages"][0]["content"][0]["input_audio"]["data"]
    assert base64.b64decode(data_uri.split(",", 1)[1]) == path.read_bytes()
    assert payload["asr_options"] == {"enable_itn": False, "language": "zh"}
    assert payload["stream"] is False and timeout == 30
    assert response.transcript == "我并不正常，有点头晕。"
    assert response.confidence is None and response.status == "transcribed"
    assert response.request_id == "request-123"
    assert "test-secret" not in json.dumps(asdict(response))


@pytest.mark.parametrize("case,code", [
    ("silence", "audio_digital_silence"),
    ("rate", "asr_requires_16khz_mono_pcm_s16_wav"),
    ("changed", "audio_changed_before_upload"),
])
def test_bad_or_changed_audio_is_not_uploaded(tmp_path, case, code):
    path = make_wav(tmp_path / "answer.wav", rate=8000 if case == "rate" else 16000,
                    value=0 if case == "silence" else 1000)
    opener = FakeOpener()
    response = client(opener).transcribe(path, expected_sha256="old-hash" if case == "changed" else None)
    assert response.error_code == code and response.transcript is None
    assert opener.requests == []


@pytest.mark.parametrize("error,code", [
    (socket.timeout(), "asr_timeout"),
    (urllib.error.URLError(socket.timeout()), "asr_timeout"),
    (urllib.error.URLError("secret must not appear"), "asr_network_error"),
    (urllib.error.HTTPError("https://secret", 401, "secret", {}, None), "asr_auth_failed"),
    (urllib.error.HTTPError("https://secret", 429, "secret", {}, None), "asr_rate_limited"),
    (urllib.error.HTTPError("https://secret", 503, "secret", {}, None), "asr_http_503"),
])
def test_network_errors_remain_distinct_and_do_not_leak_credentials(tmp_path, error, code):
    opener = FakeOpener(error=error)
    response = client(opener).transcribe(make_wav(tmp_path / "voice.wav"))
    assert response.status == "error" and response.error_code == code
    assert response.transcript is None and response.confidence is None
    assert "secret" not in json.dumps(asdict(response))
    assert len(opener.requests) == 1


@pytest.mark.parametrize("reply,code", [
    ({}, "asr_response_invalid"),
    ({"choices": []}, "asr_response_invalid"),
    ({"choices": [None]}, "asr_response_invalid"),
    ({"choices": [{"finish_reason": "length", "message": {"content": "正常"}}]}, "asr_response_incomplete"),
    ({"choices": [{"finish_reason": "stop", "message": {"content": " "}}]}, "asr_empty_transcript"),
    ({"choices": [{"finish_reason": "stop", "message": {"content": None}}]}, "asr_response_invalid"),
])
def test_invalid_and_empty_responses_never_become_a_valid_answer(tmp_path, reply, code):
    response = client(FakeOpener(reply=reply)).transcribe(make_wav(tmp_path / "voice.wav"))
    assert response.error_code == code and response.transcript is None


def test_cloud_configuration_requires_https_and_keeps_keys_out_of_repr(monkeypatch):
    configure(monkeypatch)
    assert "test-secret" not in repr(AsrConfig.from_environment())
    monkeypatch.setenv("EVIBOT_ASR_ENDPOINT", "http://test.example/chat/completions")
    with pytest.raises(AudioError, match="asr_endpoint_invalid"):
        AsrConfig.from_environment()
    assert _NoRedirect().redirect_request(None, None, 302, None, None, "https://other.example") is None


def test_transcription_audit_binds_original_audio_question_and_request(tmp_path, monkeypatch, capsys):
    configure(monkeypatch)
    path = make_wav(tmp_path / "original.wav")
    monkeypatch.setattr(audio_day1, "QwenAsrClient", lambda config: client(FakeOpener()))
    assert audio_day1.main(["transcribe", "--wav", str(path), "--question", "需要帮助吗？",
                            "--output-dir", str(tmp_path / "sessions")]) == 0
    output = json.loads(capsys.readouterr().out)
    audit = json.loads(__import__("pathlib").Path(output["audit_path"]).read_text(encoding="utf-8"))
    assert audit["question"] == "需要帮助吗？" and audit["source"] == "imported_wav"
    assert audit["audio"]["sha256"] == inspect_wav(path).sha256
    assert audit["asr"]["request_id"] == "request-123"
    assert audit["semantic_interpretation"] == "not_implemented_day1"
    assert "test-secret" not in json.dumps(audit)


def test_missing_cloud_credentials_prevents_capture(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("EVIBOT_ASR_ENDPOINT", raising=False)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)
    assert audio_day1.main(["listen", "--output-dir", str(tmp_path)]) == 2
    output = json.loads(capsys.readouterr().out)
    assert output["status"] == "error" and "audio" not in output
    assert not list(tmp_path.rglob("*.wav"))


def test_prompt_playback_failure_blocks_recording_and_cloud_upload(tmp_path, monkeypatch, capsys):
    configure(monkeypatch)
    calls = []

    class FailedPlayer:
        def __init__(self, **kwargs):
            pass

        def play(self, path):
            calls.append("play")
            raise AudioError("alsa_playback_failed")

        def record(self, *args):
            raise AssertionError("must not record after a failed prompt")

    monkeypatch.setattr(audio_day1, "AlsaWavAudio", FailedPlayer)
    assert audio_day1.main(["listen", "--question", "需要帮助吗？", "--prompt-wav", "prompt.wav",
                            "--output-dir", str(tmp_path)]) == 2
    assert calls == ["play"]
    output = json.loads(capsys.readouterr().out)
    assert output["error_code"] == "alsa_playback_failed" and output["prompt_status"] == "not_played"
