"""Local captain-style caller. Never starts a ROS node or opens an audio device."""

import argparse
import json
from pathlib import Path
import sys
import threading
import time
from types import SimpleNamespace
import uuid

SOURCE_PATH = Path(__file__).resolve()
ROOT = SOURCE_PATH.parents[2] if SOURCE_PATH.is_file() else None
if ROOT is not None and (ROOT / "src").is_dir() and str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from src.robotclaw.voice_inquiry import InspectionVoiceRequest, InspectionVoiceResult
from src.robotclaw.voice_controller import VoiceCoordinator
from src.robotclaw.voice_inquiry_executor import HELP_QUESTION
from src.robotclaw.voice_inquiry_ipc import InquiryIpcError, LocalInquiryServer, LocalVoiceInquiryPort, default_address


def ipc_self_check():
    """Verify real Linux binding + same-user checks without hardware or cloud."""
    coordinator = VoiceCoordinator()
    address = default_address()+b".selfcheck."+uuid.uuid4().hex.encode("ascii")
    server = LocalInquiryServer(coordinator, _address=address)
    results = []
    request = InspectionVoiceRequest(uuid.uuid4().hex, "ipc-self-check", HELP_QUESTION, timeout_s=3)
    client = threading.Thread(target=lambda: results.append(LocalVoiceInquiryPort(address).inquire(request)), daemon=True)
    try:
        client.start()
        deadline = time.monotonic()+2
        trigger = None
        while time.monotonic() < deadline and trigger is None:
            trigger = coordinator.take_pending()
            time.sleep(0.01)
        if trigger is None:
            raise InquiryIpcError("voice_ipc_self_check_failed")
        coordinator.run_pending(request.request_id, SimpleNamespace(inquire=lambda req, **kw:
            InspectionVoiceResult(req.request_id, req.item_id, "no_response")))
        client.join(1)
        if client.is_alive() or not results or results[0].status != "no_response":
            raise InquiryIpcError("voice_ipc_self_check_failed")
        print("本机 IPC 自检通过；仅模拟接口结果，未启动硬件、未调用云端。", flush=True)
        return 0
    finally:
        server.close()
        client.join(1)


def main(argv=None):
    parser = argparse.ArgumentParser(description="调用常驻语音控制器：问题/结果通过本机 IPC 传递")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--request", type=Path, help="含真实 item_id/scene 的接口 v1 JSON")
    mode.add_argument("--cancel", metavar="REQUEST_ID")
    mode.add_argument("--status", action="store_true")
    mode.add_argument("--self-check", action="store_true", help="仅检查本机 IPC，不启动硬件或调用云端")
    parser.add_argument("--item-id", default="manual-controller-check")
    args = parser.parse_args(argv)
    try:
        if args.self_check:
            return ipc_self_check()
        port = LocalVoiceInquiryPort()
        if args.status:
            print(json.dumps({"state": port.status()}))
            return 0
        if args.cancel:
            print(json.dumps({"request_id": args.cancel, "cancelled": port.cancel(args.cancel)}))
            return 0
        request = (InspectionVoiceRequest.from_dict(json.loads(args.request.read_text(encoding="utf-8")))
                   if args.request else InspectionVoiceRequest(uuid.uuid4().hex, args.item_id, HELP_QUESTION))
        print("提交询问：" + request.request_id + "；无需唤醒词。", flush=True)
        result = port.inquire(request)
        print(json.dumps(result.to_dict(request), ensure_ascii=False, indent=2), flush=True)
        return 0 if result.status in {"answered", "uncertain", "no_response"} else 2
    except (OSError, ValueError, InquiryIpcError) as exc:
        code = str(exc) if isinstance(exc, InquiryIpcError) else "inquiry_client_configuration_or_io_error"
        print("调用未完成：" + code, flush=True)
        return 2
    except KeyboardInterrupt:
        print("调用已取消；连接关闭会取消对应的待处理询问。", flush=True)
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
