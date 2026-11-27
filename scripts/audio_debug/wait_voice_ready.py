"""Observe service + real IPC readiness without waking/recording/cloud calls."""

import argparse
from pathlib import Path
import subprocess
import sys
import time


def main(argv=None):
    parser = argparse.ArgumentParser(description="等待 V11 后台接口就绪；不调用模型")
    parser.add_argument("--release", type=Path, default=Path.home()/"evibot/audio_debug/voice-controller-v11")
    args = parser.parse_args(argv)
    sys.path.insert(0, str(args.release/"mic_endpoint_probe.pyz"))
    from src.robotclaw.voice_inquiry_ipc import LocalVoiceInquiryPort
    port = LocalVoiceInquiryPort()
    started = time.monotonic()
    deadline = started+180
    report_at = started+15
    print("正在等待后台 IPC 就绪；本次不录音、不调用云端。", flush=True)
    while time.monotonic() < deadline:
        manager = subprocess.run(["systemctl", "--user", "is-active", "evibot-voice"],
                                 capture_output=True, text=True, timeout=3)
        if manager.stdout.strip() == "active":
            state = port.status()
            if state in {"idle", "wake", "inspection"}:
                print("V11 后台接口已就绪："+state+"；现在可以直接唤醒或提交询问。", flush=True)
                return 0
        elif manager.stdout.strip() in {"failed", "inactive"}:
            break
        if time.monotonic() >= report_at:
            print("服务仍在启动，已等待约 {} 秒。".format(int(time.monotonic()-started)), flush=True)
            report_at = time.monotonic()+15
        time.sleep(1)
    print("尚未确认接口就绪，请执行：journalctl --user -u evibot-voice -n 35 --no-pager", flush=True)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
