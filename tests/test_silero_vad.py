"""Model pinning, streaming state and hysteresis with a fake ONNX session."""

import hashlib
import sys
from types import SimpleNamespace

import numpy as np
import pytest

from src.robotclaw.audio_io import AudioError
from src.robotclaw import silero_vad as vad


def model(tmp_path, monkeypatch, scores):
    path = tmp_path/'model.onnx'
    data = bytes(2327524)
    path.write_bytes(data)
    monkeypatch.setattr(vad, 'MODEL_SHA256', hashlib.sha256(data).hexdigest())
    calls = []
    probabilities = iter(scores)

    class Session:
        def __init__(self, filename, **kw):
            assert kw['providers'] == ['CPUExecutionProvider']

        def run(self, names, inputs):
            calls.append(inputs)
            assert inputs['input'].shape == (1, 576)
            assert inputs['input'].dtype == np.float32
            assert int(inputs['sr']) == 16000
            return np.array([[next(probabilities)]], dtype=np.float32), inputs['state'] + 1

    monkeypatch.setitem(sys.modules, 'onnxruntime', SimpleNamespace(
        SessionOptions=SimpleNamespace, InferenceSession=Session))
    return vad.SileroClassifier(path), calls


def test_windows_reassemble_without_padding_and_carry_context_and_state(tmp_path, monkeypatch):
    d, calls = model(tmp_path, monkeypatch, [0.8, 0.1])
    raw = np.arange(1024, dtype='<i2').tobytes()
    assert d(raw[:640]) is False and calls == []
    assert d(raw[640:1280]) is True and len(calls) == 1
    assert d(raw[1280:]) is False and len(calls) == 2
    assert np.all(calls[0]['input'][:, :64] == 0)
    np.testing.assert_array_equal(calls[1]['input'][:, :64], calls[0]['input'][:, -64:])
    assert np.all(calls[1]['state'] == 1)
    assert d.statistics()['model_calls'] == 2


def test_probability_hysteresis_does_not_toggle_on_borderline_score(tmp_path, monkeypatch):
    d, calls = model(tmp_path, monkeypatch, [0.6, 0.4, 0.2, 0.4, 0.6])
    assert [d(bytes(1024)) for _ in range(5)] == [True, True, False, False, True]


def test_model_hash_mismatch_fails_before_importing_native_runtime(tmp_path):
    path = tmp_path/'wrong.onnx'
    path.write_bytes(b'wrong')
    with pytest.raises(AudioError, match='vad_model_hash_mismatch'):
        vad.SileroClassifier(path)


def test_invalid_probability_fails_instead_of_falling_back_to_energy(tmp_path, monkeypatch):
    d, _ = model(tmp_path, monkeypatch, [float('nan')])
    with pytest.raises(AudioError, match='vad_inference_failed'):
        d(bytes(1024))


def test_reset_clears_turn_state_and_keeps_loaded_model(tmp_path, monkeypatch):
    d, calls = model(tmp_path, monkeypatch, [0.8, 0.1])
    session = d.session
    assert d(bytes(1280)) is True and len(d.pending) == 256
    d.reset()
    assert d.session is session and d.calls == 0 and not d.active and not d.pending
    assert d(bytes(640)) is False and len(calls) == 1
    assert d(bytes(384)) is False and len(calls) == 2
    assert np.all(calls[1]['state'] == 0) and np.all(calls[1]['input'][:, :64] == 0)
