"""
讯飞 M260C 环形 6 麦语音交互与 DOA 声源定位骨架（USB 免驱 ALSA 声卡）。

设计约束：
1. 延迟导入音频库 / 调用系统 `arecord` / `aplay`，宿主机无声卡时可安全导入与测试。
2. M260C 到货后需在实机执行 `arecord -l` 确认 `alsa_device` 并接入真实 DOA 读取通道
   （串口/USB HID/ROS 2 节点话题）。
"""

import math
import shutil
import subprocess
from typing import Callable, Optional, Tuple

from .backends import AudioInteractionBackend


def parse_doa_to_relative_yaw(
    doa_deg: float,
    mic_zero_offset_deg: float = 0.0,
    deadband_deg: float = 12.0,
) -> float:
    """
    将 M260C 360° DOA 方位角转换为差速底盘相对旋转角（弧度, [-pi, pi]）。

    - 正数表示逆时针左转，负数表示顺时针右转。
    - 考虑到 M260C 标称 DOA 精度 ±10°，落在 `deadband_deg` 内时不触发冗余旋转。
    """
    if not math.isfinite(doa_deg) or not math.isfinite(mic_zero_offset_deg):
        raise ValueError("DOA angle must be finite")
    relative_deg = ((float(doa_deg) - float(mic_zero_offset_deg) + 180.0) % 360.0) - 180.0
    if abs(relative_deg) <= deadband_deg:
        return 0.0
    return math.radians(relative_deg)


class M260CAudioBackend(AudioInteractionBackend):
    """
    讯飞 M260C 环形 6 麦阵列 + ALSA 语音交互后端骨架。

    支持注入 `doa_reader` / `tts_speaker` / `asr_listener` 回调用于离线单测与联调；
    未配置 ALSA 设备与推理回调时，诚实降级为不可用状态 (`no_response=True`)。
    """

    def __init__(
        self,
        alsa_device: Optional[str] = None,
        mic_zero_offset_deg: float = 0.0,
        doa_deadband_deg: float = 12.0,
        doa_reader: Optional[Callable[[], Optional[float]]] = None,
        tts_speaker: Optional[Callable[[str], bool]] = None,
        asr_listener: Optional[Callable[[float], Tuple[Optional[str], float, bool]]] = None,
    ):
        self.alsa_device = alsa_device
        self.mic_zero_offset_deg = mic_zero_offset_deg
        self.doa_deadband_deg = doa_deadband_deg
        self._doa_reader = doa_reader
        self._tts_speaker = tts_speaker
        self._asr_listener = asr_listener
        self.last_error: Optional[str] = None

    def is_ready(self) -> bool:
        if self._asr_listener is not None:
            return True
        if not self.alsa_device:
            return False
        return shutil.which("arecord") is not None

    def get_doa_angle(self) -> Optional[float]:
        """读取当前声源相对机器人正前方的偏航角 (rad)，不可用返回 None。"""
        if self._doa_reader is None:
            return None
        raw_deg = self._doa_reader()
        if raw_deg is None or not math.isfinite(float(raw_deg)):
            return None
        return parse_doa_to_relative_yaw(
            float(raw_deg),
            mic_zero_offset_deg=self.mic_zero_offset_deg,
            deadband_deg=self.doa_deadband_deg,
        )

    def speak(self, text: str) -> bool:
        if self._tts_speaker is not None:
            return bool(self._tts_speaker(text))
        # TODO(S100Plus实物到货后补齐): 接入离线 TTS (如 espeak-ng/piper) + aplay 播报至机载扬声器
        if not self.alsa_device:
            self.last_error = "audio_device_unconfigured"
            return False
        return False

    def listen(self, timeout_s: float) -> Tuple[Optional[str], float, bool, Optional[str]]:
        if self._asr_listener is not None:
            answer, confidence, no_response = self._asr_listener(timeout_s)
            return answer, float(confidence), bool(no_response), None

        if not self.alsa_device:
            self.last_error = "audio_device_unconfigured"
            return None, 0.0, True, "audio_device_unconfigured"

        if shutil.which("arecord") is None:
            self.last_error = "alsa_arecord_unavailable"
            return None, 0.0, True, "alsa_arecord_unavailable"

        # 预留 ALSA 真实录音校验入口；待 M260C 到货后接入本地 ASR / 关键词识别引擎
        try:
            duration = max(1, int(math.ceil(timeout_s)))
            cmd = [
                "arecord",
                "-D",
                self.alsa_device,
                "-f",
                "S16_LE",
                "-r",
                "16000",
                "-c",
                "1",
                "-d",
                str(duration),
                "-t",
                "raw",
                "/dev/null",
            ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=duration + 2)
            if proc.returncode != 0:
                msg = f"alsa_capture_failed:{proc.returncode}"
                self.last_error = msg
                return None, 0.0, True, msg
        except (OSError, subprocess.SubprocessError) as exc:
            msg = f"alsa_capture_error:{exc}"
            self.last_error = msg
            return None, 0.0, True, msg

        self.last_error = "asr_backend_pending_hardware"
        return None, 0.0, True, "asr_backend_pending_hardware"
