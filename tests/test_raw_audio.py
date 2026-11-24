"""Raw slot selection and provenance tested without ROS, hardware or cloud."""

import hashlib
import json
import struct
import wave

import pytest

from scripts import audio_day1
from src.robotclaw.audio_io import AudioError
from src.robotclaw.raw_audio import MAX_RAW_BYTES, import_circle6_raw


def raw_capture(tmp_path, frames=32):
    rows = [(-32768 if i == 0 else i, -20-i, 300+i, -400-i, 500+i,
             32767 if i == 0 else 600+i, 0, -1) for i in range(frames)]
    path = tmp_path / "origin.pcm"
    path.write_bytes(b"".join(struct.pack("<8h", *row) for row in rows))
    output = tmp_path / "converted"
    output.mkdir()
    return path, output, rows


@pytest.mark.parametrize("channel", [1, 6])
def test_raw_import_preserves_signed_samples_and_stereo_duplication(tmp_path, channel):
    path, output, rows = raw_capture(tmp_path)
    original = path.read_bytes()
    result = import_circle6_raw(path, output, channel)
    expected = b"".join(struct.pack("<h", row[channel-1]) for row in rows)
    with wave.open(result.audio.path, "rb") as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, 16000)
        assert w.getnframes() == len(rows)
        assert w.readframes(len(rows)) == expected
    with wave.open(result.playback_audio.path, "rb") as w:
        assert w.getnchannels() == 2 and w.getnframes() == len(rows)
        assert w.readframes(len(rows)) == b"".join(struct.pack("<hh", row[channel-1], row[channel-1]) for row in rows)
    assert path.read_bytes() == original == (output / "source.pcm").read_bytes()
    assert result.raw["sha256"] == hashlib.sha256(original).hexdigest()
    assert result.raw["selected_channel"] == channel
    assert result.raw["physical_channel_mapping"] == "not_calibrated"
    assert result.audio.clipped_ratio == 1 / len(rows)


@pytest.mark.parametrize("channel", [0, 7, -1, True, "1"])
def test_invalid_slots_are_not_silently_selected(tmp_path, channel):
    path, output, _ = raw_capture(tmp_path)
    with pytest.raises(AudioError, match="raw_channel_must_be_1_to_6"):
        import_circle6_raw(path, output, channel)
    assert not list(output.iterdir())


@pytest.mark.parametrize("expected", [0, -1, 31, float("nan"), float("inf"), True])
def test_invalid_expected_duration_is_rejected(tmp_path, expected):
    path, output, _ = raw_capture(tmp_path)
    with pytest.raises(AudioError, match="raw_expected_seconds_invalid"):
        import_circle6_raw(path, output, expected_seconds=expected)
    assert not list(output.iterdir())


@pytest.mark.parametrize("data,code", [(b"", "raw_pcm_empty"), (b"\0" * 17, "raw_pcm_partial_frame"),
                                     (b"RIFF" + b"\0" * 4 + b"WAVE" + b"\0" * 4, "raw_pcm_requires_headerless_input")])
def test_empty_partial_and_container_inputs_are_rejected_before_writing(tmp_path, data, code):
    path, output, _ = raw_capture(tmp_path)
    path.write_bytes(data)
    with pytest.raises(AudioError, match=code):
        import_circle6_raw(path, output)
    assert not list(output.iterdir())


def test_excessive_input_is_rejected_before_archiving(tmp_path):
    path, output, _ = raw_capture(tmp_path)
    with path.open("wb") as f:
        f.truncate(MAX_RAW_BYTES + 16)
    with pytest.raises(AudioError, match="raw_pcm_too_large"):
        import_circle6_raw(path, output)
    assert not list(output.iterdir())


def test_expected_duration_detects_incomplete_capture_and_allows_packet_tail(tmp_path):
    path, output, _ = raw_capture(tmp_path, frames=8000)
    with pytest.raises(AudioError, match="raw_capture_duration_mismatch"):
        import_circle6_raw(path, output, expected_seconds=1)
    assert not list(output.iterdir())
    path.write_bytes(b"\x01\0" * 8 * 16896)
    result = import_circle6_raw(path, output, expected_seconds=1)
    assert result.audio.duration_s == 1.056


def test_existing_output_and_original_cannot_be_overwritten(tmp_path):
    path, output, _ = raw_capture(tmp_path)
    original = path.read_bytes()
    (output / "audio.wav").write_bytes(b"earlier answer")
    with pytest.raises(AudioError, match="raw_output_exists"):
        import_circle6_raw(path, output)
    assert (output / "audio.wav").read_bytes() == b"earlier answer"
    assert path.read_bytes() == original
    assert not (output / "source.pcm").exists()


def test_digital_silence_is_preserved_without_fabricating_speech(tmp_path):
    path, output, _ = raw_capture(tmp_path)
    path.write_bytes(b"\0" * 16 * 32)
    result = import_circle6_raw(path, output)
    assert result.audio.rms == 0 and result.audio.peak == 0


def test_cli_import_is_offline_and_does_not_claim_a_live_answer(tmp_path, monkeypatch, capsys):
    path, _, _ = raw_capture(tmp_path)
    monkeypatch.delenv("DASHSCOPE_API_KEY", raising=False)

    def forbidden(*args, **kwargs):
        raise AssertionError("Offline import must not capture, play or contact a model")

    monkeypatch.setattr(audio_day1, "QwenAsrClient", forbidden)
    monkeypatch.setattr(audio_day1, "AlsaWavAudio", forbidden)
    assert audio_day1.main(["import-raw", str(path), "--output-dir", str(tmp_path / "sessions")]) == 0
    result = json.loads(capsys.readouterr().out)
    audit = json.loads(__import__("pathlib").Path(result["audit_path"]).read_text(encoding="utf-8"))
    assert audit["status"] == "converted" and audit["captured_live"] is False
    assert audit["source"] == "imported_factory_raw"
    assert audit["audio"]["channels"] == 1 and audit["playback_audio"]["channels"] == 2
    assert audit["hardware_acceptance"] == "requires_human_listening"
    assert audit["raw"]["sha256"] == hashlib.sha256(path.read_bytes()).hexdigest()


def test_cli_failure_leaves_an_error_audit_without_a_valid_wav(tmp_path, capsys):
    path, _, _ = raw_capture(tmp_path)
    path.write_bytes(b"broken")
    assert audio_day1.main(["import-raw", str(path), "--output-dir", str(tmp_path / "sessions")]) == 2
    result = json.loads(capsys.readouterr().out)
    assert result["error_code"] == "raw_pcm_partial_frame"
    assert not list((tmp_path / "sessions").rglob("*.wav"))
