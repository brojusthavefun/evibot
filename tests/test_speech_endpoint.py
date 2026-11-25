"""Endpoint behavior under pauses, false starts and split transport payloads."""

import struct

import pytest

from scripts.audio_debug.endpoint_probe import replay
from src.robotclaw.audio_io import AudioError
from src.robotclaw.speech_endpoint import (
    Circle6Stream, EndpointConfig, EnergyClassifier, SpeechEndpointer,
)


def pcm(ms, level=0):
    return struct.pack("<h", level) * (16 * ms)


def detector():
    return SpeechEndpointer(EnergyClassifier())


def test_short_answer_stops_after_trailing_silence():
    d = detector()
    assert d.feed(pcm(500) + pcm(800, 1000) + pcm(1180)) is None
    decision = d.feed(pcm(20))
    assert decision == {"reason": "end_silence", "decision_audio_ms": 2500,
                        "speech_confirmed": True, "voiced_ms": 800,
                        "first_voice_ms": 500, "last_voice_end_ms": 1300}


def test_pause_inside_sentence_does_not_cut_second_half():
    d = detector()
    assert d.feed(pcm(500) + pcm(600, 1000) + pcm(700)) is None
    assert d.feed(pcm(800, 1000)) is None
    decision = d.feed(pcm(1200))
    assert decision["decision_audio_ms"] == 3800
    assert decision["voiced_ms"] == 1400 and decision["last_voice_end_ms"] == 2600


def test_long_speech_can_exceed_old_eight_second_window_but_has_hard_limit():
    d = detector()
    assert d.feed(pcm(500) + pcm(10000, 1000)) is None
    decision = d.feed(pcm(4500, 1000))
    assert decision["reason"] == "max_duration" and decision["decision_audio_ms"] == 15000


def test_ready_tone_alone_is_not_speech():
    d = detector()
    decision = d.feed(pcm(150, 2500) + pcm(4850))
    assert decision["reason"] == "no_speech" and not decision["speech_confirmed"]
    assert decision["voiced_ms"] == 0


def test_short_noise_burst_does_not_end_turn_as_speech():
    d = detector()
    decision = d.feed(pcm(500) + pcm(40, 1000) + pcm(4460))
    assert decision["reason"] == "no_speech" and not decision["speech_confirmed"]


def test_noise_above_energy_threshold_is_explicit_baseline_limitation():
    d = detector()
    # Energy alone cannot distinguish sustained noise from speech.
    assert d.feed(pcm(500) + pcm(400, 500) + pcm(1200))["reason"] == "end_silence"
    assert d.classifier.name == "energy_rms_baseline_v1"


def test_chunks_can_split_samples_without_changing_decision():
    raw = pcm(500) + pcm(680, 1000) + pcm(1200)
    expected = detector().feed(raw)
    d = detector()
    for i in range(0, len(raw), 137):
        d.feed(raw[i:i+137])
    assert d.decision == expected
    assert d.feed(pcm(5000, 1000)) == expected


def test_partial_frame_never_becomes_fake_silence_and_no_data_does_not_advance():
    d = detector()
    assert d.feed(pcm(500) + pcm(400, 1000) + pcm(1199)) is None
    before = d.snapshot()
    assert d.feed(b"") is None and d.snapshot() == before
    assert d.feed(pcm(1))["reason"] == "end_silence"


@pytest.mark.parametrize("kwargs", [
    {"frame_ms": 10}, {"ignore_initial_ms": 501}, {"min_speech_ms": True},
    {"end_silence_ms": 0}, {"start_timeout_ms": 200}, {"max_duration_ms": 31000},
])
def test_invalid_timing_configuration_rejected(kwargs):
    with pytest.raises(AudioError, match="endpoint_timing_invalid"):
        EndpointConfig(**kwargs)


def test_classifier_contract_is_boolean():
    d = SpeechEndpointer(lambda block: 1)
    with pytest.raises(AudioError, match="endpoint_classifier_must_return_bool"):
        d.feed(pcm(520))


def test_circle6_demux_reassembles_frames_split_across_serial_payloads():
    frames = [struct.pack("<8h", *range(i, i+8)) for i in range(40)]
    raw = b"".join(frames)
    s = Circle6Stream(channel=2)
    result = b"".join(s.feed(raw[i:i+23]) for i in range(0, len(raw), 23))
    s.finish()
    assert result == b"".join(struct.pack("<h", i+1) for i in range(40))
    assert s.frames == 40


def test_circle6_demux_refuses_incomplete_frame():
    s = Circle6Stream()
    s.feed(b"\0" * 15)
    with pytest.raises(AudioError, match="raw_pcm_partial_frame"):
        s.finish()


def test_replay_is_bound_to_full_original_file_and_does_not_operate_hardware(tmp_path):
    mono = pcm(500) + pcm(600, 1000) + pcm(2000)
    source = tmp_path / "source.pcm"
    source.write_bytes(b"".join(mono[i:i+2] + b"\0"*14 for i in range(0, len(mono), 2)))
    result = replay(source)
    assert result["source_bytes"] == len(mono) * 8
    assert result["source_duration_s"] == 3.1
    assert result["decision"]["decision_audio_ms"] == 2300
    assert not any(result[k] for k in ("cloud_called", "captured_live", "hardware_stop_verified"))
    assert len(list(tmp_path.iterdir())) == 1


def test_replay_cannot_claim_an_endpoint_after_the_recording_ends(tmp_path):
    source = tmp_path / "source.pcm"
    source.write_bytes(struct.pack("<8h", *([1000]*8)) * 16000)
    result = replay(source)
    assert result["decision"] is None and result["observed_audio_ms"] == 1000
