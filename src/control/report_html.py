"""纯本地零外网 CDN 的结构化巡检报告 HTML 导出器（支持离线单文件回查）。"""

import base64
from html import escape
from pathlib import Path
import time
from urllib.parse import urlencode
from typing import Any, Dict, List, Optional


_LEVEL_BADGE = {
    "L0_掠过": ("badge-l0", "L0 掠过"),
    "L1_抵近": ("badge-l1", "L1 抵近"),
    "L2_交叉": ("badge-l2", "L2 交叉"),
    "L3_未确认": ("badge-l3", "L3 未确认（需人工复核）"),
}


def _fmt_time(ts: Any) -> str:
    if not isinstance(ts, (int, float)):
        return "--"
    try:
        return time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(float(ts)))
    except (OSError, ValueError):
        return "--"


def _img_src(rgb_path: Optional[str], *, embed_images: bool) -> Optional[str]:
    if not rgb_path:
        return None
    if embed_images:
        p = Path(rgb_path)
        try:
            if p.is_file() and p.stat().st_size <= 4 * 1024 * 1024:
                b64 = base64.b64encode(p.read_bytes()).decode("ascii")
                mime = "image/jpeg" if p.suffix.lower() in (".jpg", ".jpeg") else "image/png"
                return f"data:{mime};base64,{b64}"
        except OSError:
            pass
    return escape('/api/capture?' + urlencode({'path': rgb_path}), quote=True)


def _render_captures(details: Dict[str, Any], *, embed_images: bool) -> str:
    captures: List[Dict[str, Any]] = []
    raw_list = details.get("captures")
    if isinstance(raw_list, list) and raw_list:
        captures = [c for c in raw_list if isinstance(c, dict)]
    elif isinstance(details.get("capture"), dict):
        captures = [details["capture"]]
    if not captures:
        return '<div class="muted">无现场抓拍图像</div>'

    cards = []
    for cap in captures:
        src = _img_src(cap.get("rgb_path"), embed_images=embed_images)
        cap_id = escape(str(cap.get("capture_id") or "--"))
        depth_m = cap.get("depth_min_m")
        depth_str = f"{float(depth_m):.2f} m" if isinstance(depth_m, (int, float)) else "--"
        occ = cap.get("depth_occlusion")
        occ_str = f"{float(occ):.2f}" if isinstance(occ, (int, float)) else "--"
        skew = cap.get("rgbd_skew_s")
        skew_str = f"{float(skew) * 1000:.1f} ms" if isinstance(skew, (int, float)) else "--"
        img_html = (
            f'<img src="{src}" alt="{cap_id}">'
            if src
            else '<div class="no-img">图片文件不可用</div>'
        )
        cards.append(
            f'<div class="cap-card">{img_html}'
            f'<div class="cap-meta"><div><b>{cap_id}</b></div>'
            f'<div>测距 {depth_str} | 遮挡 {occ_str} | RGB-D 差 {skew_str}</div></div></div>'
        )
    return f'<div class="cap-grid">{"".join(cards)}</div>'


def _render_iot(details: Dict[str, Any]) -> str:
    queries = details.get("iot_queries")
    if not isinstance(queries, list) or not queries:
        return ""
    rows = []
    for q in queries:
        if not isinstance(q, dict):
            continue
        sim_badge = '<span class="tag tag-sim">SIMULATED 模拟</span>' if q.get("simulated") is True else ('<span class="tag">非模拟IoT（来源声明）</span>' if q.get("simulated") is False else '<span class="tag tag-warn">IoT来源未标注</span>')
        invalid = q.get("error_message") or q.get("value") is None
        stale_badge = '<span class="tag tag-warn">STALE 过期</span>' if q.get("stale") else ('<span class="tag tag-warn">无有效读数</span>' if invalid else ('<span class="tag tag-ok">FRESH</span>' if q.get("stale") is False else '<span class="tag tag-warn">时效未核验</span>'))
        dev = escape(f"{q.get('device_id', '--')}.{q.get('metric', '--')}")
        val = escape(str(q.get("value")))
        err = f" ({escape(str(q.get('error_message')))})" if q.get("error_message") else ""
        rows.append(f"<li>{sim_badge} {stale_badge} <code>{dev}</code> = <b>{val}</b>{err}</li>")
    return f'<div class="subblock"><b>IoT 交叉记录：</b><ul>{"".join(rows)}</ul></div>'


def _render_voice(details: Dict[str, Any]) -> str:
    voice = details.get("voice_inquiry")
    if not isinstance(voice, dict) or not voice:
        return ""
    question = escape(str(voice.get("dispatched_question") or voice.get("requested_question") or voice.get("prompt") or voice.get("question") or "--"))
    # Never substitute a generated answer for the adapter's human input.
    answer = escape(str(voice.get("human_transcript") or "（未取得可核验的人声转写）"))
    status = escape(str(voice.get("status") or ("no_response" if voice.get("no_response") else "answered")))
    audio_file = voice.get("audio_path") or voice.get("wav_path")
    audio_str = f" | 录音: <code>{escape(str(audio_file))}</code>" if audio_file else ""
    help_state = escape(str(voice.get("help_state") or "unknown"))
    confidence = voice.get("transcript_confidence")
    confidence_str = escape(str(confidence)) if confidence is not None else "未提供（未校准）"
    scene = voice.get("scene") or {}
    binding = " | ".join(f"{k}: {escape(str(v))}" for k, v in {
        "request_id": voice.get("request_id"), "item_id": voice.get("item_id"),
        "capture_id": scene.get("capture_id"), "image_sha256": scene.get("image_sha256"),
        "audio_sha256": voice.get("audio_sha256"), "record_path": voice.get("record_path"),
        "error_code": voice.get("error_code"),
    }.items() if v is not None)
    return (
        '<div class="subblock"><b>语音问询记录：</b>'
        f'<div>状态: <span class="tag">{status}</span> | 播报: "{question}" | 收音回答: "<b>{answer}</b>"{audio_str}</div>'
        f'<div>帮助意图: {help_state} | 转写置信度: {confidence_str}；拒绝帮助不等同现场安全。</div>'
        f'<div class="muted">{binding}</div>'
        "</div>"
    )


def render_report_html(report: Dict[str, Any], *, embed_images: bool = True) -> str:
    """将 `report.json` 字典渲染为零外网依赖的单文件 HTML 报告。"""
    run_id = escape(str(report.get("run_id") or "--"))
    status = escape(str(report.get("status") or "--"))
    strategy = escape(str(report.get("strategy") or "--"))
    summary = report.get("summary") or {}
    prov = report.get("provenance") or {}
    records = report.get("records") or []

    record_blocks = []
    for rec in records:
        if not isinstance(rec, dict):
            continue
        item_id = escape(str(rec.get("item_id") or "--"))
        level = str(rec.get("level") or "")
        badge_cls, badge_text = _LEVEL_BADGE.get(level, ("badge-l3", escape(level or "--")))
        conf = rec.get("confidence")
        conf_str = f"{float(conf):.2f}" if isinstance(conf, (int, float)) else "--"
        reason = escape(str(rec.get("reason") or "--"))
        details = rec.get("details") or {}
        raw_clues = details.get("abnormal_clues")
        clues = [str(c) for c in raw_clues if isinstance(c, str) and c] if isinstance(raw_clues, list) else []
        clues_html = (
            "".join(f'<span class="tag tag-warn">{escape(c)}</span>' for c in clues)
            if clues
            else '<span class="muted">无</span>'
        )
        codes = details.get("reason_codes") or []
        codes_html = "".join(f'<span class="tag">{escape(str(c))}</span>' for c in codes) or '<span class="muted">无</span>'
        tools = " -> ".join(
            escape(str(ev.get("tool")))
            for ev in (details.get("trace") or [])
            if isinstance(ev, dict) and ev.get("tool")
        ) or "--"
        record_blocks.append(
            f"""
            <section class="record">
              <div class="record-head">
                <h3>{item_id}</h3>
                <span class="badge {badge_cls}">{badge_text}</span>
                <span class="meta">置信度: {conf_str} | 时间: {_fmt_time(rec.get("timestamp"))}</span>
              </div>
              <p class="reason"><b>判定结论：</b>{reason}</p>
              <div class="subblock"><b>异常线索：</b>{clues_html}</div>
              <div class="subblock"><b>原因码：</b>{codes_html}</div>
              <div class="subblock"><b>工具链轨迹：</b><code>{tools}</code></div>
              {_render_iot(details)}
              {_render_voice(details)}
              {_render_captures(details, embed_images=embed_images)}
            </section>
            """
        )

    return f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>EviBot 巡检报告 - {run_id}</title>
  <style>
    body {{ font-family: "Segoe UI", "PingFang SC", "Microsoft YaHei", sans-serif; font-size: 16px; margin: 24px; color: #1f2937; background: #f8fafc; }}
    .wrap {{ max-width: 1080px; margin: 0 auto; }}
    .card {{ background: #fff; border: 1px solid #cbd5e1; border-radius: 10px; padding: 16px 20px; margin-bottom: 16px; }}
    h1 {{ margin: 0 0 8px 0; font-size: 22px; }}
    .kpis {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(140px, 1fr)); gap: 10px; margin-top: 12px; }}
    .kpi {{ background: #f1f5f9; border-radius: 8px; padding: 10px 12px; }}
    .kpi .v {{ font-size: 20px; font-weight: 700; }}
    .record {{ background: #fff; border: 1px solid #cbd5e1; border-radius: 10px; padding: 16px; margin-bottom: 14px; }}
    .record-head {{ display: flex; flex-wrap: wrap; gap: 10px; align-items: center; margin-bottom: 8px; }}
    .record-head h3 {{ margin: 0; font-size: 18px; }}
    .badge {{ padding: 3px 10px; border-radius: 999px; font-size: 14px; font-weight: 700; color: #fff; }}
    .badge-l0 {{ background: #16a34a; }}
    .badge-l1 {{ background: #0284c7; }}
    .badge-l2 {{ background: #7c3aed; }}
    .badge-l3 {{ background: #dc2626; }}
    .tag {{ display: inline-block; background: #e2e8f0; color: #0f172a; padding: 2px 7px; border-radius: 5px; font-size: 14px; margin-right: 4px; }}
    .tag-sim {{ background: #fef3c7; color: #92400e; border: 1px solid #f59e0b; font-weight: 700; }}
    .tag-ok {{ background: #dcfce7; color: #166534; }}
    .tag-warn {{ background: #fee2e2; color: #991b1b; }}
    .subblock {{ margin: 8px 0; font-size: 14px; }}
    .cap-grid {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 12px; margin-top: 10px; }}
    .cap-card {{ border: 1px solid #e2e8f0; border-radius: 8px; overflow: hidden; background: #f8fafc; }}
    .cap-card img {{ width: 100%; height: 165px; object-fit: cover; display: block; }}
    .cap-meta {{ padding: 8px; font-size: 14px; color: #334155; }}
    .muted {{ color: #64748b; font-size: 14px; }}
    .subblock, .muted {{ overflow-wrap: anywhere; }}
    code {{ background: #f1f5f9; padding: 2px 5px; border-radius: 4px; }}
  </style>
</head>
<body>
  <div class="wrap">
    <div class="card">
      <h1>EviBot 证据驱动主动巡检报告</h1>
      <p><b>运行模式未核验：请结合本轮启动日志核对模拟/实机来源；本报告不单独证明实机验收通过。</b></p>
      <div class="muted">
        运行 ID: <code>{run_id}</code> | 状态: <b>{status}</b> | 策略: <b>{strategy}</b> |
        开始: {_fmt_time(report.get("started_at"))} | 耗时: {escape(str(report.get("duration_s", "--")))}s
      </div>
      <div class="kpis">
        <div class="kpi"><div>总项数</div><div class="v">{int(summary.get("total_items", 0))}</div></div>
        <div class="kpi"><div>L0 掠过</div><div class="v">{int(summary.get("l0_count", 0))}</div></div>
        <div class="kpi"><div>L1 抵近</div><div class="v">{int(summary.get("l1_count", 0))}</div></div>
        <div class="kpi"><div>L2 交叉</div><div class="v">{int(summary.get("l2_count", 0))}</div></div>
        <div class="kpi"><div>L3 未确认</div><div class="v">{int(summary.get("l3_count", 0))}</div></div>
        <div class="kpi"><div>模拟 IoT 项</div><div class="v">{int(summary.get("iot_simulated_count", 0))}</div></div>
      </div>
      <div class="subblock" style="margin-top: 12px;">
        <b>版本与配置溯源：</b>
        清单: <code>{escape(str(report.get("checklist_path") or "--"))}</code> |
        地图: <code>{escape(str(report.get("map_path") or "--"))}</code> |
        模型: <code>{escape(str(prov.get("model_path") or "--"))}</code> |
        IoT 来源: <code>{escape(str(prov.get("iot_source") or "--"))}</code> |
        语音: <code>{escape(str(prov.get("voice_port") or "--"))}</code>（本地 IPC 不代表离线 ASR；云识别需联网） |
        Git: <code>{escape(str(prov.get("git_commit") or "--"))}</code>
      </div>
    </div>
    {"".join(record_blocks) if record_blocks else '<div class="card muted">本轮无巡检记录。</div>'}
  </div>
</body>
</html>
"""
