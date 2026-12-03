"""纯标准库多线程 HTTP/JSON 控制服务（零外部依赖，离线可用）。"""

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import re
import ipaddress
import mimetypes
from pathlib import Path
import socketserver
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import parse_qs, unquote, urlparse

from . import extras
from .report_html import render_report_html
from .task_manager import TaskController


STATIC_DIR = Path(__file__).resolve().parent / "static"
STATIC_FILES: Dict[str, Tuple[str, str]] = {
    "/static/user.html": ("user.html", "text/html; charset=utf-8"),
    "/static/demo.html": ("demo.html", "text/html; charset=utf-8"),
    "/static/screen.html": ("screen.html", "text/html; charset=utf-8"),
    "/static/index.html": ("index.html", "text/html; charset=utf-8"),
    "/static/styles.css": ("styles.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
}


DEFAULT_MINIMAL_HTML = """<!doctype html>
<html lang="zh-CN">
<head><meta charset="utf-8"><title>EviBot Control API</title></head>
<body>
  <h1>EviBot Task Control Backend</h1>
  <p>JSON API: <code>/api/health</code>, <code>/api/status</code>, <code>/api/preflight</code>, <code>/api/start</code>, <code>/api/stop</code>, <code>/api/reset</code>, <code>/api/reports</code>, <code>/api/report</code></p>
</body>
</html>
"""


def _safe_resolve_capture(
    raw_path: str,
    allowed_roots: Tuple[Path, ...],
) -> Optional[Path]:
    if not raw_path:
        return None
    candidate = Path(unquote(raw_path))
    if not candidate.is_absolute():
        candidate = allowed_roots[0] / candidate
    try:
        resolved = candidate.resolve(strict=True)
    except OSError:
        return None
    if resolved.suffix.lower() not in (".png", ".jpg", ".jpeg"):
        return None
    for root in allowed_roots:
        try:
            resolved.relative_to(root.resolve())
            return resolved
        except ValueError:
            continue
    return None


def build_control_handler(
    controller: TaskController,
    *,
    ui_html_provider: Optional[Callable[[], str]] = None,
    quiet: bool = False,
):
    out_dir = controller.base_config.output_dir
    if not out_dir.is_absolute():
        out_dir = controller.base_config.workspace_root / out_dir
    results_dir = controller.base_config.workspace_root / "results"
    allowed_capture_roots = (out_dir, results_dir)

    class ControlRequestHandler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def address_string(self) -> str:
            # 绕过默认反向 DNS 查询，保证离线/断网环境下响应不阻塞
            return str(self.client_address[0])

        def log_message(self, format: str, *args: Any) -> None:
            if quiet:
                return
            if args and isinstance(args[0], str) and any(
                poll in args[0] for poll in ("GET /api/status ", "GET /api/health ", "GET /api/report ")
            ):
                return
            super().log_message(format, *args)

        def _send_bytes(self, status_code: int, content_type: str, body: bytes) -> None:
            try:
                self.send_response(status_code)
                self.send_header("Content-Type", content_type)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def _send_json(self, status_code: int, payload: Dict[str, Any]) -> None:
            raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
            self._send_bytes(status_code, "application/json; charset=utf-8", raw)

        def _read_json_body(self) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
            raw_len = self.headers.get("Content-Length")
            if not raw_len:
                return {}, None
            try:
                length = int(raw_len)
            except ValueError:
                return None, "invalid_content_length"
            if length <= 0:
                return {}, None
            if length > 1024 * 1024:
                return None, "payload_too_large"
            raw = self.rfile.read(length)
            if not raw.strip():
                return {}, None
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                return None, "invalid_json"
            if not isinstance(parsed, dict):
                return None, "json_body_must_be_object"
            return parsed, None

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path

            if path in ("/", "/ui"):
                if ui_html_provider is not None:
                    page = ui_html_provider()
                else:
                    user_file = STATIC_DIR / "user.html"
                    page = user_file.read_text(encoding="utf-8") if user_file.is_file() else DEFAULT_MINIMAL_HTML
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", page.encode("utf-8"))
                return

            if path == "/ui":
                user_file = STATIC_DIR / "user.html"
                page = user_file.read_text(encoding="utf-8") if user_file.is_file() else DEFAULT_MINIMAL_HTML
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", page.encode("utf-8"))
                return

            if path == "/index.html":
                if ui_html_provider is not None:
                    html = ui_html_provider()
                else:
                    index_file = STATIC_DIR / "index.html"
                    html = index_file.read_text(encoding="utf-8") if index_file.is_file() else DEFAULT_MINIMAL_HTML
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html.encode("utf-8"))
                return

            if path in STATIC_FILES:
                rel_name, mime_type = STATIC_FILES[path]
                asset = STATIC_DIR / rel_name
                if not asset.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "static_asset_not_found"})
                    return
                self._send_bytes(HTTPStatus.OK, mime_type, asset.read_bytes())
                return

            if path == "/api/health":
                self._send_json(HTTPStatus.OK, controller.get_health())
                return

            if path == "/api/status":
                self._send_json(HTTPStatus.OK, controller.get_status())
                return

            if path == "/screen":
                page = (Path(__file__).resolve().parent / "static" / "screen.html").read_bytes()
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", page)
                return

            if path == "/demo":
                demo_file = STATIC_DIR / "demo.html"
                if not demo_file.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "demo_page_not_found"})
                    return
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", demo_file.read_bytes())
                return

            if path == "/debug":
                page = (Path(__file__).resolve().parent / "static" / "index.html").read_bytes()
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", page)
                return

            if path == "/api/voice-alerts":
                qs = parse_qs(parsed.query)
                event_id = qs.get("event_id", [None])[0]
                if event_id is not None:
                    receipt = controller.get_voice_alert(event_id)
                    self._send_json(HTTPStatus.OK if receipt is not None else HTTPStatus.NOT_FOUND,
                                    receipt or {"ok": False, "accepted": False, "durable": False,
                                                "event_id": event_id, "error": "voice_alert_not_found"})
                else:
                    self._send_json(HTTPStatus.OK, {"ok": True, "alerts": controller.list_voice_alerts()})
                return

            if path == "/api/reports":
                qs = parse_qs(parsed.query)
                try:
                    limit = int(qs.get("limit", ["20"])[0])
                except ValueError:
                    limit = 20
                self._send_json(HTTPStatus.OK, {"ok": True, "reports": controller.list_reports(limit=limit)})
                return

            if path == "/api/report":
                qs = parse_qs(parsed.query)
                run_id = qs.get("run_id", [None])[0]
                report = controller.get_report(run_id=run_id)
                if report is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "report_not_found"})
                    return
                self._send_json(HTTPStatus.OK, {"ok": True, "report": report})
                return

            if path.startswith("/api/reports/"):
                tail = unquote(path[len("/api/reports/"):]).strip("/")
                if not tail:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "missing_run_id"})
                    return
                if tail.endswith("/html"):
                    run_id = tail[:-5].strip("/")
                    report = controller.get_report(run_id=run_id)
                    if report is None:
                        self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "report_not_found"})
                        return
                    html = render_report_html(report, embed_images=True)
                    self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html.encode("utf-8"))
                    return
                report = controller.get_report(run_id=tail)
                if report is None:
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "report_not_found"})
                    return
                self._send_json(HTTPStatus.OK, {"ok": True, "report": report})
                return

            if path == "/api/notify":
                self._send_json(HTTPStatus.OK, controller.get_notify())
                return

            if path == "/api/announces":
                qs = parse_qs(parsed.query)
                try:
                    since = float(qs.get("since", ["0"])[0])
                except ValueError:
                    since = 0.0
                self._send_json(HTTPStatus.OK, controller.get_announces(since or None))
                return

            if path == "/api/power-guard":
                self._send_json(HTTPStatus.OK, controller.get_power_guard())
                return

            if path == "/api/changes":
                qs = parse_qs(parsed.query)
                res = controller.build_changes((qs.get("run_id", [""])[0] or "").strip() or None)
                self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.NOT_FOUND, res)
                return

            if path == "/api/daily":
                qs = parse_qs(parsed.query)
                res = controller.daily_report((qs.get("day", [""])[0] or "").strip() or None)
                if not res.get("ok"):
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, res)
                    return
                page = Path(res["path"]).read_bytes()
                self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", page)
                return

            if path == "/api/qr":
                qs = parse_qs(parsed.query)
                text = (qs.get("text", [""])[0] or "").strip()
                run_id = (qs.get("run_id", [""])[0] or "").strip()
                if run_id:
                    host = self.headers.get("Host") or "127.0.0.1:8088"
                    text = "http://%s/api/reports/%s/html" % (host, run_id)
                if not text:
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "text_required"})
                    return
                png = extras.qr_png(text[:512])
                if png is None:
                    self._send_json(HTTPStatus.SERVICE_UNAVAILABLE,
                                    {"ok": False, "error": "qr_unavailable"})
                    return
                self._send_bytes(HTTPStatus.OK, "image/png", png)
                return

            if path == "/api/site":
                self._send_json(HTTPStatus.OK, controller.get_site())
                return

            if path == "/api/schedule":
                self._send_json(HTTPStatus.OK, controller.get_schedule())
                return

            if path == "/api/home-pose":
                self._send_json(HTTPStatus.OK, controller.get_home_pose())
                return

            if path == "/api/run-acks":
                qs = parse_qs(parsed.query)
                res = controller.get_run_acks((qs.get("run_id", [""])[0] or "").strip())
                self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.NOT_FOUND, res)
                return

            if path == "/api/captures":
                qs = parse_qs(parsed.query)
                run_id = (qs.get("run_id", [""])[0] or "").strip()
                if not re.fullmatch(r"run_[0-9]{8}_[0-9]{6}_[0-9a-f]{6}", run_id or ""):
                    self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": "run_id_invalid"})
                    return
                run_dir = results_dir / "runs" / run_id / "captures"
                try:
                    files = sorted(run_dir.glob("*_rgb.png"), key=lambda f: f.stat().st_mtime)
                except OSError:
                    files = []
                if not files:
                    self._send_json(HTTPStatus.OK, {"ok": True, "run_id": run_id, "count": 0, "latest": None})
                    return
                latest = files[-1]
                self._send_json(HTTPStatus.OK, {"ok": True, "run_id": run_id,
                                                "count": len(files), "latest": str(latest),
                                                "mtime": latest.stat().st_mtime})
                return

            if path == "/api/capture":
                qs = parse_qs(parsed.query)
                raw_target = qs.get("path", [""])[0]
                resolved = _safe_resolve_capture(raw_target, allowed_capture_roots)
                if resolved is None or not resolved.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "capture_not_found"})
                    return
                mime, _ = mimetypes.guess_type(str(resolved))
                self._send_bytes(HTTPStatus.OK, mime or "application/octet-stream", resolved.read_bytes())
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not_found"})

        def do_POST(self) -> None:
            parsed = urlparse(self.path)
            path = parsed.path
            if path == "/api/voice-alerts":
                # A robot-side backend writes these events; browser pages are read-only.
                # Keep this additive endpoint narrower than the existing control routes.
                try:
                    local_writer = ipaddress.ip_address(self.client_address[0]).is_loopback
                    request_host = urlparse("http://" + self.headers.get("Host", "")).hostname
                except ValueError:
                    local_writer, request_host = False, None
                if (not local_writer or request_host not in {"localhost", "127.0.0.1", "::1"}
                        or self.headers.get("Origin") is not None
                        or self.headers.get("Sec-Fetch-Site") is not None):
                    self.close_connection = True
                    self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "voice_alert_local_writer_required"})
                    return
            body, err = self._read_json_body()
            if err is not None:
                self._send_json(HTTPStatus.BAD_REQUEST, {"ok": False, "error": err})
                return

            if path == "/api/power-guard/set":
                res = controller.set_power_guard(body or {})
                self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
                return

            if path == "/api/notify":
                res = controller.set_notify(body or {})
                self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
                return

            if path == "/api/notify/test":
                self._send_json(HTTPStatus.OK, controller.test_notify())
                return

            if path == "/api/site":
                res = controller.set_site(body or {})
                status_code = HTTPStatus.OK if res.get("ok") else (
                    HTTPStatus.CONFLICT if res.get("error") == "home_too_close" else HTTPStatus.BAD_REQUEST)
                self._send_json(status_code, res)
                return

            if path == "/api/schedule":
                payload = body or {}
                res = controller.set_schedule(payload.get("enabled"), payload.get("interval_minutes"))
                self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
                return

            if path == "/api/home-pose":
                payload = body or {}
                res = controller.set_home_pose(payload.get("pose"), bool(payload.get("force")))
                self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
                return

            if path == "/api/run-acks":
                body = body or {}
                res = controller.acknowledge_run_item(body.get("run_id"), body.get("item_id"))
                self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.BAD_REQUEST, res)
                return

            if path == "/api/voice-alerts/ack":
                res = controller.acknowledge_voice_alert((body or {}).get("event_id"))
                self._send_json(res.http_status, res.payload)
                return

            if path == "/api/voice-alerts":
                res = controller.accept_voice_alert(body or {})
                self._send_json(res.http_status, res.payload)
                return

            if path == "/api/preflight":
                res = controller.preflight(body)
                self._send_json(res.http_status, res.payload)
                return

            if path == "/api/goto":
                payload = body or {}
                if payload.get("pose"):
                    res = controller.goto_pose(payload.get("pose"))
                elif payload.get("home"):
                    res = controller.goto_home()
                else:
                    res = controller.goto_item(payload.get("item_id"))
                self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.CONFLICT, res)
                return

            if path == "/api/start":
                res = controller.start(body)
                self._send_json(res.http_status, res.payload)
                return

            if path == "/api/demo/reverse":
                res = controller.demo_reverse(float((body or {}).get("seconds", 5.0)))
                self._send_json(HTTPStatus.OK if res.get("ok") else HTTPStatus.CONFLICT, res)
                return

            if path == "/api/demo/help":
                record = {
                    "event_id": f"demo-{int(controller._clock_fn())}",
                    "item_id": "demo",
                    "transcript": "演示：有人需要帮助",
                    "help_state": "needs_help",
                }
                res = controller.accept_voice_alert(record)
                self._send_json(HTTPStatus.OK if res.ok else res.http_status, res.payload)
                return

            if path == "/api/say":
                name = str((body or {}).get("name") or "")
                site = {}
                try:
                    site = (controller.get_site() or {}).get("site") or {}
                except Exception:  # noqa: BLE001
                    site = {}
                client_ip = str(self.client_address[0])
                if client_ip not in ("127.0.0.1", "::1") and not site.get("demo_mode"):
                    self._send_json(HTTPStatus.FORBIDDEN, {"ok": False, "error": "local_only"})
                    return
                ok = controller._say(name)
                self._send_json(HTTPStatus.OK if ok else HTTPStatus.NOT_FOUND, {"ok": ok, "name": name})
                return

            if path == "/api/screen/exit":
                import subprocess
                subprocess.Popen(["systemctl", "--user", "stop", "evibot-screen"],
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                self._send_json(HTTPStatus.OK, {"ok": True, "message": "已退出大屏，回到桌面"})
                return

            if path == "/api/beep/stop":
                controller._stop_all_beeps()
                self._send_json(HTTPStatus.OK, {"ok": True})
                return

            if path == "/api/pause":
                res = controller.pause()
                self._send_json(res.http_status, res.payload)
                return

            if path == "/api/resume":
                res = controller.resume()
                self._send_json(res.http_status, res.payload)
                return

            if path == "/api/stop":
                reason = str((body or {}).get("reason") or "operator_stop")
                res = controller.stop(reason=reason)
                self._send_json(res.http_status, res.payload)
                return

            if path == "/api/reset":
                res = controller.reset()
                self._send_json(res.http_status, res.payload)
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"ok": False, "error": "not_found"})

    return ControlRequestHandler


class InspectionHttpServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True

    def server_bind(self) -> None:
        # 绕过 HTTPServer.server_bind 的 socket.getfqdn()，避免离线主机反向 DNS 阻塞启动
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host or "localhost")
        self.server_port = int(port)

    def __init__(
        self,
        server_address: Tuple[str, int],
        controller: TaskController,
        *,
        ui_html_provider: Optional[Callable[[], str]] = None,
        quiet: bool = False,
    ):
        self.controller = controller
        handler_cls = build_control_handler(
            controller,
            ui_html_provider=ui_html_provider,
            quiet=quiet,
        )
        super().__init__(server_address, handler_cls)
