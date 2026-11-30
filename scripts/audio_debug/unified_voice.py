"""Wire the validated inquiry executor into the existing wake loop."""

import os

if __package__:
    from .inquiry_probe import CachedQuestion, answer_transcriber
    from .mic_bridge import WakeError
else:
    from inquiry_probe import CachedQuestion, answer_transcriber
    from mic_bridge import WakeError
from src.robotclaw.voice_controller import CoordinatedBridge, VoiceCoordinator
from src.robotclaw.voice_inquiry_executor import HELP_QUESTION, InspectionVoiceExecutor
from src.robotclaw.voice_inquiry_ipc import InquiryIpcError, LocalInquiryServer


def barge_in_enabled():
    """并行处理默认开启：录音与播报同时进行，VAD 命中即停播。

    设 EVIBOT_INQUIRY_BARGE_IN=0/false/off 可退回「先播完再录音」的串行行为。
    """
    raw = os.environ.get("EVIBOT_INQUIRY_BARGE_IN", "1").strip().lower()
    return raw not in {"0", "false", "no", "off"}


def attach_inquiries(bridge, capture_root, prompt_root, workspace, api_key, *, stopping=lambda: False, say=print):
    prompt = CachedQuestion(prompt_root)
    prompt(HELP_QUESTION)
    coordinator = VoiceCoordinator()
    executor = InspectionVoiceExecutor(capture_root / "inquiries", prompt=prompt,
        play=bridge.play_inquiry, record=bridge.record_inquiry,
        transcribe=answer_transcriber(workspace, api_key),
        barge_in=barge_in_enabled())
    try:
        server = LocalInquiryServer(coordinator)
    except InquiryIpcError as exc:
        raise WakeError(str(exc)) from None
    except OSError:
        raise WakeError("voice_controller_ipc_unavailable_or_in_use") from None

    def handle(trigger):
        say("收到巡检询问：" + trigger["request_id"] + "；听完问题和提示音后回答。")
        result = coordinator.run_pending(trigger["request_id"], executor)
        say("巡检询问结束：" + result.status + " / " + result.help_state + "；记录：" + str(result.record_path))
        if stopping():
            raise KeyboardInterrupt
        if bridge.recording:
            coordinator.shutdown()
            raise WakeError("inquiry_capture_not_safely_stopped")

    return CoordinatedBridge(bridge, coordinator), handle, server
