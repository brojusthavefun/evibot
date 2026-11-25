"""Offline Silero v6.2 ONNX adapter; no torch, downloads, audio upload or gain changes.

Model/state contract follows the upstream OnnxWrapper at commit
be95df9152c0d7618fa1edfeb296fc3dae32376f (MIT). The wrapper below is implemented
with NumPy and CPU ONNX Runtime and holds the latest score between 512-sample
model windows while accepting the endpoint policy's 20 ms PCM frames.
"""

import hashlib
import math
from pathlib import Path
import time

from .audio_io import AudioError

MODEL_SHA256 = "1a153a22f4509e292a94e67d6f9b85e8deb25b4988682b7e174c65279d8788e3"


class SileroClassifier:
    name = "silero_v6.2_onnx_cpu"

    def __init__(self, model_path, threshold=0.5, release_threshold=0.35):
        if not (0 < release_threshold <= threshold < 1):
            raise AudioError("vad_probability_threshold_invalid")
        path = Path(model_path)
        try:
            if path.stat().st_size != 2327524 or hashlib.sha256(path.read_bytes()).hexdigest() != MODEL_SHA256:
                raise AudioError("vad_model_hash_mismatch")
        except OSError:
            raise AudioError("vad_model_unreadable") from None
        try:
            import numpy as np
            import onnxruntime as ort
        except ImportError:
            raise AudioError("vad_cpu_runtime_missing") from None
        self.np = np
        options = ort.SessionOptions()
        options.inter_op_num_threads = options.intra_op_num_threads = 1
        try:
            self.session = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"],
                                                sess_options=options)
        except Exception:
            raise AudioError("vad_model_load_failed") from None
        self.threshold, self.release_threshold = threshold, release_threshold
        self.model_sha256 = MODEL_SHA256
        self.reset()

    def reset(self):
        """Clear one turn's recurrent context without reloading the model session."""
        self.pending = bytearray()
        self.state = self.np.zeros((2, 1, 128), dtype=self.np.float32)
        self.context = self.np.zeros((1, 64), dtype=self.np.float32)
        self.active = False
        self.last_probability = 0.0
        self.calls = 0
        self.inference_ms = 0.0
        self.max_inference_ms = 0.0

    def __call__(self, pcm):
        self.pending.extend(pcm)
        while len(self.pending) >= 1024:
            block = bytes(self.pending[:1024])
            del self.pending[:1024]
            samples = self.np.frombuffer(block, dtype="<i2").astype(self.np.float32).reshape(1, 512) / 32768
            audio = self.np.concatenate((self.context, samples), axis=1)
            started = time.perf_counter()
            try:
                score, state = self.session.run(None, {"input": audio, "state": self.state,
                                                       "sr": self.np.array(16000, dtype="int64")})
                probability = float(score.reshape(-1)[0])
                if (not math.isfinite(probability) or not 0 <= probability <= 1
                        or state.shape != (2, 1, 128) or not self.np.isfinite(state).all()):
                    raise ValueError("invalid_model_output")
            except Exception:
                raise AudioError("vad_inference_failed") from None
            elapsed = (time.perf_counter() - started) * 1000
            self.calls += 1
            self.inference_ms += elapsed
            self.max_inference_ms = max(self.max_inference_ms, elapsed)
            self.state = state
            self.context = audio[:, -64:].copy()
            self.last_probability = probability
            self.active = probability >= (self.release_threshold if self.active else self.threshold)
        return self.active

    def statistics(self):
        return {"model_sha256": self.model_sha256, "model_calls": self.calls,
                "inference_total_ms": round(self.inference_ms, 3),
                "inference_max_ms": round(self.max_inference_ms, 3),
                "last_probability": self.last_probability,
                "threshold": self.threshold, "release_threshold": self.release_threshold,
                "score_window_samples": 512, "sample_rate": 16000,
                "provider": "CPUExecutionProvider"}
