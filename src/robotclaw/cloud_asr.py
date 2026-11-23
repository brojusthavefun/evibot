"""Qwen-ASR short WAV transcription via its documented chat-completions API.

Reference: https://help.aliyun.com/zh/model-studio/qwen-asr-api-reference
This module transcribes speech only. It makes no normal/hazard decision.
"""

import base64
import json
import math
import os
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .audio_io import AudioError, inspect_wav


@dataclass(frozen=True)
class AsrResult:
    status: str
    transcript: Optional[str] = None
    confidence: Optional[float] = None  # API does not provide calibrated ASR confidence.
    model: Optional[str] = None
    request_id: Optional[str] = None
    elapsed_ms: float = 0.0
    error_code: Optional[str] = None


@dataclass(frozen=True)
class AsrConfig:
    endpoint: str
    api_key: str = field(repr=False)
    model: str = "qwen3-asr-flash"
    language: str = "zh"
    timeout_s: float = 30.0

    @classmethod
    def from_environment(cls):
        try:
            timeout_s = float(os.environ.get("EVIBOT_ASR_TIMEOUT_S", "30"))
        except ValueError as exc:
            raise AudioError("asr_timeout_invalid") from exc
        config = cls(
            endpoint=os.environ.get("EVIBOT_ASR_ENDPOINT", ""),
            api_key=os.environ.get("DASHSCOPE_API_KEY", ""),
            model=os.environ.get("EVIBOT_ASR_MODEL", "qwen3-asr-flash"),
            language=os.environ.get("EVIBOT_ASR_LANGUAGE", "zh"),
            timeout_s=timeout_s,
        )
        config.validate()
        return config

    def validate(self):
        try:
            url = urllib.parse.urlsplit(self.endpoint)
            valid_url = (url.scheme == "https" and url.hostname and not url.username
                         and not url.password and not url.query and not url.fragment
                         and url.path.endswith("/chat/completions")
                         and "{" not in self.endpoint and "}" not in self.endpoint)
        except ValueError:
            valid_url = False
        if not valid_url:
            raise AudioError("asr_endpoint_invalid_or_missing")
        if not self.api_key or any(c.isspace() for c in self.api_key):
            raise AudioError("asr_api_key_invalid_or_missing")
        if not self.model.strip():
            raise AudioError("asr_model_missing")
        if not math.isfinite(self.timeout_s) or not 0 < self.timeout_s <= 120:
            raise AudioError("asr_timeout_invalid")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Do not forward the audio or Authorization header to a different endpoint.
        return None


class QwenAsrClient:
    def __init__(self, config, opener=None):
        config.validate()
        self.config = config
        self._opener = opener or urllib.request.build_opener(_NoRedirect())

    def transcribe(self, path, expected_sha256=None):
        start = time.monotonic()

        def result(status, **fields):
            return AsrResult(status, model=self.config.model,
                             elapsed_ms=(time.monotonic() - start) * 1000, **fields)

        try:
            info = inspect_wav(path)
            if expected_sha256 is not None and info.sha256 != expected_sha256:
                raise AudioError("audio_changed_before_upload")
            if (info.sample_rate, info.channels, info.sample_width) != (16000, 1, 2):
                raise AudioError("asr_requires_16khz_mono_pcm_s16_wav")
            if info.rms == 0:
                return result("no_transcript", error_code="audio_digital_silence")
            raw = Path(path).read_bytes()
            # The request must use the same bytes whose format/quality was inspected.
            import hashlib
            if hashlib.sha256(raw).hexdigest() != info.sha256:
                raise AudioError("audio_changed_before_upload")
            payload = {
                "model": self.config.model,
                "messages": [{"role": "user", "content": [{"type": "input_audio", "input_audio": {
                    "data": "data:audio/wav;base64," + base64.b64encode(raw).decode("ascii"),
                }}]}],
                "stream": False,
                "asr_options": {"enable_itn": False},
            }
            if self.config.language:
                payload["asr_options"]["language"] = self.config.language
            request = urllib.request.Request(
                self.config.endpoint, data=json.dumps(payload).encode("utf-8"), method="POST",
                headers={"Authorization": "Bearer " + self.config.api_key,
                         "Content-Type": "application/json"},
            )
            # No automatic retry: one recording corresponds to one billable request.
            with self._opener.open(request, timeout=self.config.timeout_s) as response:
                content = response.read(65537)
            if len(content) > 65536:
                raise AudioError("asr_response_too_large")
            body = json.loads(content)
            choice = body["choices"][0]
            if choice.get("finish_reason") != "stop":
                raise AudioError("asr_response_incomplete")
            text = choice["message"]["content"]
            if not isinstance(text, str):
                raise AudioError("asr_response_invalid")
            if not text.strip():
                return result("no_transcript", error_code="asr_empty_transcript")
            request_id = body.get("id")
            if not isinstance(request_id, str):
                request_id = None
            elif self.config.api_key in request_id:
                request_id = None
            return result("transcribed", transcript=text, request_id=request_id)
        except AudioError as exc:
            return result("error", error_code=str(exc))
        except urllib.error.HTTPError as exc:
            if exc.code in (401, 403):
                code = "asr_auth_failed"
            elif exc.code == 429:
                code = "asr_rate_limited"
            else:
                code = "asr_http_" + str(exc.code)
            # Never include response bodies, URLs, headers or credential-bearing exceptions.
            return result("error", error_code=code)
        except (TimeoutError, socket.timeout):
            return result("error", error_code="asr_timeout")
        except urllib.error.URLError as exc:
            code = "asr_timeout" if isinstance(exc.reason, (TimeoutError, socket.timeout)) else "asr_network_error"
            return result("error", error_code=code)
        except (KeyError, IndexError, AttributeError, TypeError, ValueError, UnicodeError):
            return result("error", error_code="asr_response_invalid")
        except OSError:
            return result("error", error_code="asr_io_error")
