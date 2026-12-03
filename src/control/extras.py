"""可选能力：企业微信推送、二维码、抓拍差分、日报。

全部为"可用则用、缺依赖则降级"的实现，不引入新依赖，
车端没有 PIL / qrcode 时也能正常启动。
"""

from __future__ import annotations

import io
import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

TIMEOUT_S = 8.0


# ---------------------------------------------------------------- 企业微信

def post_wecom(webhook: str, markdown: str, timeout: float = TIMEOUT_S) -> Dict[str, Any]:
    """向企微群机器人推送 markdown。失败返回 ok=False，不抛异常。"""
    if not isinstance(webhook, str) or not webhook.startswith("https://"):
        return {"ok": False, "error": "webhook_invalid"}
    body = json.dumps({"msgtype": "markdown", "markdown": {"content": markdown[:3800]}},
                      ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(webhook, data=body, method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8") or "{}")
        if payload.get("errcode") == 0:
            return {"ok": True}
        return {"ok": False, "error": "wecom_errcode_%s" % payload.get("errcode"),
                "message": str(payload.get("errmsg"))[:120]}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return {"ok": False, "error": "wecom_%s" % type(exc).__name__}


# ---------------------------------------------------------------- 二维码

def qr_png(text: str) -> Optional[bytes]:
    """生成二维码 PNG；优先用 qrcode 库，其次 qrencode 命令，都没有返回 None。"""
    try:
        import qrcode  # type: ignore
        img = qrcode.make(text)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:  # noqa: BLE001
        pass
    try:
        import subprocess
        import tempfile
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            name = tmp.name
        proc = subprocess.run(["qrencode", "-o", name, "-s", "6", "-m", "2", text[:512]],
                              capture_output=True, timeout=5)
        if proc.returncode == 0:
            data = Path(name).read_bytes()
            Path(name).unlink(missing_ok=True)
            return data
        Path(name).unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass
    return None


# ---------------------------------------------------------------- 抓拍差分

def diff_images(old_path: Path, new_path: Path, *, min_ratio: float = 0.004) -> Optional[Dict[str, Any]]:
    """同视角两图的粗略差分；无 PIL 或尺寸不一致时返回 None。"""
    try:
        from PIL import Image, ImageChops
    except ImportError:
        return None
    try:
        a = Image.open(old_path).convert("L").resize((320, 240))
        b = Image.open(new_path).convert("L").resize((320, 240))
    except OSError:
        return None
    try:
        delta = ImageChops.difference(a, b)
        hist = delta.histogram()
        total = float(sum(hist)) or 1.0
        changed = sum(hist[32:]) / total          # 灰度差 >32 视为变化
        if changed < min_ratio:
            return {"changed_ratio": round(changed, 4), "bbox": None, "level": "none"}
        mask = delta.point(lambda v: 255 if v > 32 else 0)
        bbox = mask.getbbox()
        norm = None
        if bbox:
            norm = [round(bbox[0] / 320.0, 3), round(bbox[1] / 240.0, 3),
                    round(bbox[2] / 320.0, 3), round(bbox[3] / 240.0, 3)]
        return {"changed_ratio": round(changed, 4), "bbox": norm,
                "level": "high" if changed > 0.08 else "low"}
    except Exception:  # noqa: BLE001
        return None


def compare_captures(previous: List[Path], current: List[Path], *,
                     max_pose_delta_m: float = 0.3) -> Optional[Dict[str, Any]]:
    """取最近的一张做比较；调用方负责同点位、同视角的筛选。"""
    if not previous or not current:
        return None
    return diff_images(Path(previous[-1]), Path(current[-1]))


# ---------------------------------------------------------------- 日报

DAILY_TEMPLATE = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>{title}</title>
<style>
body{{font:16px/1.7 "Noto Sans SC","PingFang SC",sans-serif;color:#16202b;background:#f5f7fa;margin:0;padding:24px}}
.wrap{{max-width:820px;margin:0 auto;background:#fff;border:1px solid #e3e8ef;border-radius:16px;padding:28px}}
h1{{font-size:22px;margin:0 0 4px}}
.sub{{color:#68737f;font-size:13px;margin-bottom:20px}}
.nums{{display:flex;gap:12px;flex-wrap:wrap;margin:18px 0}}
.num{{flex:1;min-width:120px;background:#f7f9fc;border:1px solid #e3e8ef;border-radius:12px;padding:14px}}
.num b{{display:block;font-size:26px}}
.num span{{color:#68737f;font-size:13px}}
h2{{font-size:15px;color:#68737f;margin:24px 0 10px;font-weight:600}}
.row{{border-left:3px solid #1f6feb;background:#f7f9fc;padding:10px 14px;border-radius:8px;margin-bottom:8px}}
.row.warn{{border-color:#c4321d;background:#fff7f5}}
.row .t{{font-weight:600}}
.row .d{{color:#68737f;font-size:13px}}
.empty{{color:#68737f}}
</style></head><body><div class="wrap">
<h1>{title}</h1>
<div class="sub">{subtitle}</div>
<div class="nums">{nums}</div>
<h2>变化与异常</h2>{changes}
<h2>求助记录</h2>{alerts}
<h2>本轮说明</h2><div class="sub">{note}</div>
</div></body></html>
"""


def render_daily(*, day: str, runs: int, points: int, abnormal: int, alerts: int,
                 changes: List[str], alert_lines: List[str], note: str = "") -> str:
    def num(value, label):
        return '<div class="num"><b>%s</b><span>%s</span></div>' % (value, label)

    nums = "".join([num(runs, "巡检次数"), num(points, "点位"), num(abnormal, "待确认"),
                    num(alerts, "求助")])
    change_html = "".join(changes) or '<div class="empty">今天没有明显变化</div>'
    alert_html = "".join(alert_lines) or '<div class="empty">今天没有求助</div>'
    return DAILY_TEMPLATE.format(title="%s 巡检日报" % day, subtitle="EviBot 自动汇总",
                                 nums=nums, changes=change_html, alerts=alert_html,
                                 note=note or "由车端本地生成，图片与数据均不出本机。")


def thumb_data_uri(path: Path, size: int = 240) -> str:
    """把图片缩成缩略图并转 data URI；失败返回空串。"""
    try:
        import base64
        from PIL import Image
    except ImportError:
        return ""
    try:
        img = Image.open(path).convert("RGB")
        img.thumbnail((size, size))
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=70)
        return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    except Exception:  # noqa: BLE001
        return ""


def atomic_write(path: Path, data: bytes) -> bool:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        pending = path.with_name("." + path.name + ".tmp")
        with pending.open("wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, path)
        return True
    except OSError:
        return False
