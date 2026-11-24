"""Import the circle6 raw layout verified on 2026-11-24; no ROS or cloud calls.

The tested stream has eight interleaved PCM16 LE slots at 16 kHz. Slots 1-6
contain microphone signals; their physical angles are not calibrated. This is
an explicit device-layout selection, not automatic raw audio format detection.
"""

import array
from dataclasses import dataclass
import hashlib
import math
from pathlib import Path
import sys
import wave

from .audio_io import AudioError, MAX_AUDIO_SECONDS, WavInfo, inspect_wav

RAW_CHANNELS = 8
SAMPLE_RATE = 16000
FRAME_BYTES = RAW_CHANNELS * 2
MAX_RAW_BYTES = MAX_AUDIO_SECONDS * SAMPLE_RATE * FRAME_BYTES


@dataclass(frozen=True)
class RawAudioImport:
    raw: dict
    audio: WavInfo
    playback_audio: WavInfo


def _little_endian_bytes(samples):
    if sys.byteorder == "little":
        return samples.tobytes()
    result = array.array("h", samples)
    result.byteswap()
    return result.tobytes()


def _write_wav(path, pcm, channels):
    with path.open("xb") as stream:
        with wave.open(stream, "wb") as out:
            out.setnchannels(channels)
            out.setsampwidth(2)
            out.setframerate(SAMPLE_RATE)
            out.writeframes(pcm)


def import_circle6_raw(path, directory, channel=1, expected_seconds=None):
    """Archive a stopped capture and extract one explicit slot without changing gain."""
    if isinstance(channel, bool) or not isinstance(channel, int) or not 1 <= channel <= 6:
        raise AudioError("raw_channel_must_be_1_to_6")
    if expected_seconds is not None:
        if (isinstance(expected_seconds, bool) or not isinstance(expected_seconds, (int, float))
                or not math.isfinite(expected_seconds) or not 0 < expected_seconds <= MAX_AUDIO_SECONDS):
            raise AudioError("raw_expected_seconds_invalid")
    source = Path(path).resolve()
    try:
        if not source.is_file():
            raise AudioError("raw_pcm_unreadable")
        if source.stat().st_size > MAX_RAW_BYTES:
            raise AudioError("raw_pcm_too_large")
        with source.open("rb") as stream:
            raw = stream.read(MAX_RAW_BYTES + 1)
    except OSError as exc:
        raise AudioError("raw_pcm_unreadable") from exc
    if len(raw) > MAX_RAW_BYTES:
        raise AudioError("raw_pcm_too_large")
    if not raw:
        raise AudioError("raw_pcm_empty")
    if raw[:4] == b"RIFF" and raw[8:12] == b"WAVE":
        raise AudioError("raw_pcm_requires_headerless_input")
    if len(raw) % FRAME_BYTES:
        raise AudioError("raw_pcm_partial_frame")
    frames = len(raw) // FRAME_BYTES
    duration = frames / SAMPLE_RATE
    if expected_seconds is not None and abs(duration - expected_seconds) > 0.25:
        raise AudioError("raw_capture_duration_mismatch")

    directory = Path(directory).resolve()
    if not directory.is_dir():
        raise AudioError("raw_output_directory_missing")
    archive, mono_path, playback_path = (directory / name for name in ("source.pcm", "audio.wav", "playback.wav"))
    if any(target.exists() for target in (archive, mono_path, playback_path)):
        raise AudioError("raw_output_exists")
    samples = array.array("h", raw)
    if sys.byteorder != "little":
        samples.byteswap()
    mono = samples[channel - 1::RAW_CHANNELS]
    stereo = array.array("h", [0]) * (frames * 2)
    stereo[0::2] = mono
    stereo[1::2] = mono
    try:
        with archive.open("xb") as stream:
            stream.write(raw)
        _write_wav(mono_path, _little_endian_bytes(mono), 1)
        _write_wav(playback_path, _little_endian_bytes(stereo), 2)
    except FileExistsError as exc:
        raise AudioError("raw_output_exists") from exc
    except OSError as exc:
        raise AudioError("raw_output_write_failed") from exc

    return RawAudioImport(
        raw={"source_path": str(source), "path": str(archive),
             "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw),
             "layout": "circle6-8ch-pcm16le-16000", "channels": RAW_CHANNELS,
             "sample_width": 2, "sample_rate": SAMPLE_RATE, "frames": frames,
             "duration_s": duration, "expected_seconds": expected_seconds,
             "selected_channel": channel, "physical_channel_mapping": "not_calibrated",
             "processing": "channel_extraction_and_stereo_duplication_without_gain_or_resampling"},
        audio=inspect_wav(mono_path),
        playback_audio=inspect_wav(playback_path),
    )
