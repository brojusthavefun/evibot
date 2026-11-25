"""Local, incremental end-of-utterance policy; no ROS or cloud dependencies.

The included energy classifier is a provisional signal gate, not a trained
speech model. A speech classifier can replace it without changing the timing
policy. Timings use consumed PCM samples, not the speed of an offline replay.
"""

from dataclasses import asdict, dataclass
import math
import struct

from .audio_io import AudioError
from .raw_audio import FRAME_BYTES, RAW_CHANNELS, SAMPLE_RATE


class Circle6Stream:
    """Extract one tested slot across arbitrary serial payload boundaries."""

    def __init__(self, channel=1):
        if isinstance(channel, bool) or not isinstance(channel, int) or not 1 <= channel <= 6:
            raise AudioError("raw_channel_must_be_1_to_6")
        self.channel = channel
        self.pending = bytearray()
        self.frames = 0

    def feed(self, raw):
        self.pending.extend(raw)
        length = len(self.pending) // FRAME_BYTES * FRAME_BYTES
        block = bytes(self.pending[:length])
        del self.pending[:length]
        self.frames += length // FRAME_BYTES
        offset = (self.channel - 1) * 2
        return b"".join(block[i:i+2] for i in range(offset, length, RAW_CHANNELS * 2))

    def finish(self):
        if self.pending:
            raise AudioError("raw_pcm_partial_frame")


@dataclass(frozen=True)
class EndpointConfig:
    frame_ms: int = 20
    ignore_initial_ms: int = 500
    min_speech_ms: int = 300
    end_silence_ms: int = 1200
    start_timeout_ms: int = 5000
    max_duration_ms: int = 15000

    def __post_init__(self):
        values = asdict(self)
        if any(isinstance(v, bool) or not isinstance(v, int) for v in values.values()):
            raise AudioError("endpoint_timing_invalid")
        if self.frame_ms != 20 or self.ignore_initial_ms < 0:
            raise AudioError("endpoint_timing_invalid")
        if any(v <= 0 or v % self.frame_ms for k, v in values.items() if k != "ignore_initial_ms"):
            raise AudioError("endpoint_timing_invalid")
        if self.ignore_initial_ms % self.frame_ms:
            raise AudioError("endpoint_timing_invalid")
        if not (self.ignore_initial_ms + self.min_speech_ms < self.start_timeout_ms
                <= self.max_duration_ms <= 30000):
            raise AudioError("endpoint_timing_invalid")


class EnergyClassifier:
    """Uncalibrated PCM16 RMS baseline. Noise can also exceed this threshold."""

    name = "energy_rms_baseline_v1"

    def __init__(self, threshold=120):
        if (isinstance(threshold, bool) or not isinstance(threshold, (int, float))
                or not math.isfinite(threshold) or threshold <= 0):
            raise AudioError("endpoint_threshold_invalid")
        self.threshold = threshold

    def __call__(self, pcm):
        samples = tuple(v[0] for v in struct.iter_unpack("<h", pcm))
        return math.sqrt(sum(v*v for v in samples) / len(samples)) >= self.threshold


class SpeechEndpointer:
    """Require speech, tolerate a pause, then stop on silence or a hard limit.

    A partial final frame is buffered, never padded into artificial silence.
    Once a decision is made, later input cannot change it. A transport must
    separately impose a wall-clock timeout when no PCM arrives at all.
    """

    def __init__(self, classifier, config=None):
        self.config = config or EndpointConfig()
        self.classifier = classifier
        self.frame_bytes = SAMPLE_RATE * self.config.frame_ms // 1000 * 2
        self.pending = bytearray()
        self.elapsed_ms = 0
        self.voiced_ms = 0
        self.first_voice_ms = None
        self.last_voice_end_ms = None
        self.speech_confirmed = False
        self.decision = None

    def feed(self, pcm):
        if self.decision is not None:
            return self.decision
        self.pending.extend(pcm)
        while len(self.pending) >= self.frame_bytes:
            block = bytes(self.pending[:self.frame_bytes])
            del self.pending[:self.frame_bytes]
            self.elapsed_ms += self.config.frame_ms
            if self.elapsed_ms > self.config.ignore_initial_ms:
                voiced = self.classifier(block)
                if not isinstance(voiced, bool):
                    raise AudioError("endpoint_classifier_must_return_bool")
                if voiced:
                    if self.first_voice_ms is None:
                        self.first_voice_ms = self.elapsed_ms - self.config.frame_ms
                    self.voiced_ms += self.config.frame_ms
                    self.last_voice_end_ms = self.elapsed_ms
                    self.speech_confirmed = self.voiced_ms >= self.config.min_speech_ms
                elif (self.last_voice_end_ms is not None
                      and self.elapsed_ms - self.last_voice_end_ms >= self.config.end_silence_ms):
                    if self.speech_confirmed:
                        return self._stop("end_silence")
                    # A click/short noise burst does not establish a speech turn.
                    self.voiced_ms = 0
                    self.first_voice_ms = self.last_voice_end_ms = None
            if self.elapsed_ms >= self.config.max_duration_ms:
                return self._stop("max_duration")
            if not self.speech_confirmed and self.elapsed_ms >= self.config.start_timeout_ms:
                return self._stop("no_speech")
        return None

    def _stop(self, reason):
        self.decision = {"reason": reason, "decision_audio_ms": self.elapsed_ms,
                         "speech_confirmed": self.speech_confirmed,
                         "voiced_ms": self.voiced_ms, "first_voice_ms": self.first_voice_ms,
                         "last_voice_end_ms": self.last_voice_end_ms}
        self.pending.clear()
        return self.decision

    def snapshot(self):
        return {"decision": self.decision, "observed_audio_ms": self.elapsed_ms,
                "speech_confirmed": self.speech_confirmed,
                "voiced_ms": self.voiced_ms, "partial_frame_bytes": len(self.pending)}
