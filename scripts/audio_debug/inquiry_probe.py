"""One static proactive inquiry. No wake word, camera, motion or patrol decision."""

import argparse
import hashlib
import json
from pathlib import Path
import signal
import sys
import uuid
import wave

SOURCE_PATH = Path(__file__).resolve()
ROOT = SOURCE_PATH.parents[2] if SOURCE_PATH.is_file() else None
if ROOT is not None and (ROOT / "src").is_dir() and str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if __package__:
    from .live_endpoint_check import EndpointBridge
    from . import omni_probe as omni
    from .omni_transcription import transcribe_answer
else:
    from live_endpoint_check import EndpointBridge
    import omni_probe as omni
    from omni_transcription import transcribe_answer
from src.robotclaw.silero_vad import SileroClassifier
from src.robotclaw.voice_inquiry import InspectionVoiceRequest
from src.robotclaw.voice_inquiry_executor import HELP_QUESTION, InquiryError, InspectionVoiceExecutor


class CachedQuestion:
    """An exact text/PCM association, never arbitrary text with a stale WAV."""

    def __init__(self, root):
        self.root = Path(root).resolve()

    def __call__(self, question):
        manifest = json.loads((self.root / "manifest.json").read_text(encoding="utf-8"))
        if (manifest.get("schema_version") != "cached-inquiry-prompts-v1"
                or question != manifest.get("question")
                or manifest.get("spoken_text") != question + "请在提示音后回答。"):
            raise InquiryError("inquiry_question_prompt_unavailable")
        name = manifest.get("file")
        if not isinstance(name, str) or Path(name).name != name:
            raise InquiryError("inquiry_prompt_manifest_invalid")
        path = self.root / name
        if path.is_symlink():
            raise InquiryError("inquiry_prompt_symlink_not_allowed")
        with path.open("rb") as f:
            raw = f.read(1024*1024+1)
        if len(raw) > 1024*1024 or hashlib.sha256(raw).hexdigest() != manifest.get("sha256"):
            raise InquiryError("inquiry_prompt_digest_mismatch")
        with wave.open(str(path), "rb") as w:
            duration = w.getnframes()/w.getframerate()
            if (w.getnchannels(), w.getsampwidth(), w.getcomptype()) != (2, 2, "NONE") or not 0 < duration <= 10:
                raise InquiryError("inquiry_prompt_format_invalid")
        return {"path": str(path), "sha256": manifest["sha256"],
                "duration_s": duration, "question": question,
                "spoken_text": manifest["spoken_text"], "source": manifest["source"]}


def answer_transcriber(workspace, api_key):
    def transcribe(audio, **options):
        raw, pcm, info = omni.load_wav(audio["path"])
        if info["sha256"] != audio["sha256"]:
            raise InquiryError("inquiry_answer_digest_mismatch")
        return transcribe_answer(pcm, workspace, api_key, **options)
    return transcribe


def main(argv=None):
    parser = argparse.ArgumentParser(description="巡检主动询问的单项静态联调：无需唤醒词")
    parser.add_argument("--capture-root", required=True, type=Path)
    parser.add_argument("--vad-model", required=True, type=Path)
    parser.add_argument("--prompt-root", required=True, type=Path)
    parser.add_argument("--request", type=Path, help="队长接口 v1 的 JSON；省略时仅为手动音频测试")
    parser.add_argument("--driver-pid", type=int)
    args = parser.parse_args(argv)
    bridge = None
    handlers = {}
    try:
        if args.request:
            request = InspectionVoiceRequest.from_dict(json.loads(args.request.read_text(encoding="utf-8")))
        else:
            request = InspectionVoiceRequest(uuid.uuid4().hex, "manual-audio-check", HELP_QUESTION)
        workspace, api_key = omni.resolve_credentials(allow_prompt=False)
        prompt = CachedQuestion(args.prompt_root)
        prompt(request.question)  # Fail before driver use if the requested question has no prompt.
        classifier = SileroClassifier(args.vad_model)
        bridge = EndpointBridge(args.capture_root)
        bridge.speech_classifier = classifier
        bridge.driver_pid = args.driver_pid
        executor = InspectionVoiceExecutor(args.capture_root / "inquiries", prompt=prompt,
            play=bridge.play_inquiry, record=bridge.record_inquiry,
            transcribe=answer_transcriber(workspace, api_key))
        stopping = False

        def stop(signum, frame):
            nonlocal stopping
            if not stopping:
                stopping = True
                raise KeyboardInterrupt

        for signum in (signal.SIGINT, signal.SIGTERM):
            handlers[signum] = signal.getsignal(signum)
            signal.signal(signum, stop)
        print("即将主动询问，不需要说唤醒词。请听完问题及提示音后回答。", flush=True)
        print("静音不调用云端；有语音时仅请求输入转写，不生成助手回答。", flush=True)
        result = executor.inquire(request)
        print(json.dumps(result.to_dict(request), ensure_ascii=False, indent=2), flush=True)
        return 0 if result.status in {"answered", "uncertain", "no_response"} else (
            130 if result.status == "cancelled" else 2)
    except (Exception, KeyboardInterrupt) as exc:
        code = str(exc) if isinstance(exc, (InquiryError, omni.ProbeError)) else "inquiry_setup_failed"
        print("询问检查未完成，错误代码：" + code, flush=True)
        return 2
    finally:
        if bridge is not None:
            try:
                bridge.close()
            except Exception:
                pass
        for signum, handler in handlers.items():
            signal.signal(signum, handler)


if __name__ == "__main__":
    raise SystemExit(main())
