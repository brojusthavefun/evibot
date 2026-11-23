"""Standalone ALSA WAV capture/playback. No ROS imports or movement commands."""

import hashlib
import math
import shutil
import struct
import subprocess
import time
import uuid
import wave
from dataclasses import dataclass
from pathlib import Path


DEFAULT_MIC = "plughw:CARD=L6Microphone,DEV=0"
DEFAULT_SPEAKER = "plughw:CARD=Device,DEV=0"
MAX_WAV_BYTES = 10 * 1024 * 1024
MAX_AUDIO_SECONDS = 30


class AudioError(RuntimeError):
    """Stable error codes suitable for logs; never contains credentials."""


@dataclass(frozen=True)
class WavInfo:
    path: str
    sha256: str
    sample_rate: int
    channels: int
    sample_width: int
    frames: int
    duration_s: float
    rms: float
    peak: float
    clipped_ratio: float


def inspect_wav(path):
    path = Path(path).resolve()
    try:
        if path.stat().st_size > MAX_WAV_BYTES:
            raise AudioError("wav_too_large")
        # Inspect exactly the bytes hashed, not a second read of a changing file.
        raw = path.read_bytes()
        if len(raw) > MAX_WAV_BYTES:
            raise AudioError("wav_too_large")
        import io
        with wave.open(io.BytesIO(raw), "rb") as wav:
            rate, channels = wav.getframerate(), wav.getnchannels()
            width, frames = wav.getsampwidth(), wav.getnframes()
            if wav.getcomptype() != "NONE" or width != 2:
                raise AudioError("wav_requires_pcm_s16")
            if not 1 <= channels <= 8 or not 8000 <= rate <= 96000:
                raise AudioError("wav_unsupported_format")
            duration = frames / rate
            if frames <= 0 or duration > MAX_AUDIO_SECONDS:
                raise AudioError("wav_duration_out_of_range")
            pcm = wav.readframes(frames)
    except AudioError:
        raise
    except (OSError, wave.Error, EOFError, ValueError) as exc:
        raise AudioError("wav_unreadable") from exc
    if len(pcm) != frames * channels * width:
        raise AudioError("wav_truncated")
    samples = [sample[0] for sample in struct.iter_unpack("<h", pcm)]
    return WavInfo(
        str(path), hashlib.sha256(raw).hexdigest(), rate, channels, width, frames,
        duration, math.sqrt(sum(v * v for v in samples) / len(samples)) / 32768,
        max(abs(v) for v in samples) / 32768,
        sum(abs(v) >= 32767 for v in samples) / len(samples),
    )


def new_session(output_dir):
    """Allocate a unique directory so an earlier recording is never overwritten."""
    root = Path(output_dir).resolve()
    root.mkdir(parents=True, exist_ok=True)
    session_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime()) + "-" + uuid.uuid4().hex[:12]
    target = root / session_id
    target.mkdir(exist_ok=False)
    return session_id, target


class AlsaWavAudio:
    def __init__(self, mic=DEFAULT_MIC, speaker=DEFAULT_SPEAKER, runner=subprocess.run):
        self.mic = mic
        self.speaker = speaker
        self._run = runner

    def _execute(self, command, timeout_s, code):
        if shutil.which(command[0]) is None:
            raise AudioError(code + "_unavailable")
        try:
            result = self._run(command, capture_output=True, timeout=timeout_s, check=False)
        except subprocess.TimeoutExpired as exc:
            raise AudioError(code + "_timeout") from exc
        except OSError as exc:
            raise AudioError(code + "_failed") from exc
        if result.returncode != 0:
            raise AudioError(code + "_failed")

    def record(self, directory, seconds=5):
        if isinstance(seconds, bool) or not isinstance(seconds, int) or not 1 <= seconds <= MAX_AUDIO_SECONDS:
            raise AudioError("record_seconds_must_be_1_to_30")
        path = Path(directory).resolve() / "audio.wav"
        # Exclusive creation also prevents reuse of a stale answer in the same session.
        with path.open("xb"):
            pass
        started_at = time.time()
        start = time.monotonic()
        self._execute([
            "arecord", "-q", "-D", self.mic, "-t", "wav", "-f", "S16_LE",
            "-r", "16000", "-c", "1", "-d", str(seconds), str(path),
        ], seconds + 5, "alsa_capture")
        info = inspect_wav(path)
        if (info.sample_rate, info.channels, info.sample_width) != (16000, 1, 2):
            raise AudioError("capture_format_mismatch")
        if abs(info.duration_s - seconds) > 0.25:
            raise AudioError("capture_incomplete")
        return info, {"started_at": started_at, "finished_at": time.time(),
                      "elapsed_s": time.monotonic() - start, "device": self.mic}

    def play(self, path):
        info = inspect_wav(path)
        self._execute(["aplay", "-q", "-D", self.speaker, info.path],
                      info.duration_s + 5, "alsa_playback")
        return info
