#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EviBot 决赛技术方案报告总装与导出工具
将决赛版封面与第 1 章至第 8 章（含工程附录）顺序合并，并生成 HTML 与高清 PDF 文件。
"""

import argparse
import html
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import markdown

CHAPTERS = [
    ("docs/chapter0_finals_cover.md", "封面与全书目录导航（决赛真机落地版）"),
    ("docs/chapter1_overview.md", "第 1 章 课题概述与方案立论"),
    ("docs/chapter2_scenarios_and_requirements.md", "第 2 章 家庭巡检场景建模与可验证需求定义"),
    ("docs/chapter3_system_architecture.md", "第 3 章 系统总体架构设计"),
    ("docs/chapter4_robotclaw_components.md", "第 4 章 RobotClaw 工具层组件与能力抽象设计"),
    ("docs/chapter5_algorithm_design.md", "第 5 章 算法设计：证据驱动的主动巡检与视点决策"),
    ("docs/chapter6_implementation_and_validation.md", "第 6 章 初赛仿真系统实现与对比验证基线"),
    ("docs/chapter7_finals_hardware_and_adaptation.md", "第 7 章 决赛真机硬件落地、ROS 2 迁移与 RK3588S NPU 系统实现"),
    ("docs/chapter8_finals_validation_and_delivery.md", "第 8 章 决赛真机分级验收（G0–G5）、45 例实测、成对对照与赛场交付方案"),
]

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>__DOC_TITLE__</title>

<!-- KaTeX for Math Rendering -->
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.8/dist/katex.min.css">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.8/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.8/dist/contrib/auto-render.min.js"></script>

<!-- Mermaid for Architecture Diagrams -->
<script src="https://cdn.jsdelivr.net/npm/mermaid@10.4.0/dist/mermaid.min.js"></script>

<style>
@page {
    size: A4 portrait;
    margin: 20mm 16mm 20mm 16mm;
    @bottom-center {
        content: counter(page);
        font-size: 9pt;
        color: #666;
    }
}

body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "WenQuanYi Micro Hei", sans-serif;
    font-size: 10pt;
    line-height: 1.6;
    color: #24292e;
    background-color: #fff;
    margin: 0 auto;
    padding: 6px;
    max-width: 900px;
}

/* Chapter Page Breaks */
.chapter-container {
    page-break-before: always;
}
.chapter-container:first-child {
    page-break-before: avoid;
}

/* Headings */
h1 {
    font-size: 18pt;
    font-weight: 700;
    color: #0d1117;
    border-bottom: 2px solid #0969da;
    padding-bottom: 6px;
    margin-top: 18px;
    margin-bottom: 14px;
    page-break-after: avoid;
}

h2 {
    font-size: 14pt;
    font-weight: 600;
    color: #1f2328;
    border-bottom: 1px solid #d0d7de;
    padding-bottom: 5px;
    margin-top: 16px;
    margin-bottom: 10px;
    page-break-after: avoid;
}

h3 {
    font-size: 12pt;
    font-weight: 600;
    color: #1f2328;
    margin-top: 14px;
    margin-bottom: 6px;
    page-break-after: avoid;
}

h4 {
    font-size: 10.5pt;
    font-weight: 600;
    color: #24292f;
    margin-top: 10px;
    margin-bottom: 5px;
    page-break-after: avoid;
}

p {
    margin-top: 0;
    margin-bottom: 8px;
    text-align: justify;
}

/* Tables */
table {
    border-collapse: collapse;
    width: 100%;
    margin: 10px 0;
    font-size: 9pt;
    line-height: 1.45;
    page-break-inside: avoid;
}

th, td {
    border: 1px solid #d0d7de;
    padding: 6px 8px;
    text-align: left;
    vertical-align: top;
}

th {
    background-color: #f6f8fa;
    font-weight: 600;
    color: #24292f;
}

tr:nth-child(even) td {
    background-color: #fcfdfe;
}

/* Code & Pre */
pre {
    background-color: #f6f8fa;
    border: 1px solid #e1e4e8;
    border-radius: 6px;
    padding: 10px 12px;
    overflow-x: auto;
    font-size: 8.5pt;
    line-height: 1.42;
    font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, Courier, monospace;
    page-break-inside: avoid;
    margin: 10px 0;
}

code {
    font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, Courier, monospace;
    font-size: 8.8pt;
    background-color: rgba(175, 184, 193, 0.2);
    padding: 0.15em 0.35em;
    border-radius: 4px;
}

pre code {
    background-color: transparent;
    padding: 0;
    border-radius: 0;
}

/* Callouts / Blockquotes */
blockquote {
    margin: 10px 0;
    padding: 8px 14px;
    color: #3b434b;
    background-color: #f6f8fa;
    border-left: 4px solid #0969da;
    border-radius: 0 4px 4px 0;
    page-break-inside: avoid;
}

.alert-tip {
    border-left-color: #1a7f37;
    background-color: #dafbe133;
}

.alert-note {
    border-left-color: #0969da;
    background-color: #ddf4ff33;
}

.alert-important {
    border-left-color: #8250df;
    background-color: #fbefff33;
}

.alert-caution {
    border-left-color: #cf222e;
    background-color: #ffebe966;
}

/* Images & Diagrams */
img {
    max-width: 92%;
    height: auto;
    display: block;
    margin: 12px auto;
    border-radius: 4px;
    box-shadow: 0 1px 4px rgba(0,0,0,0.1);
}

.mermaid {
    text-align: center;
    margin: 12px auto;
    page-break-inside: avoid;
}

hr {
    height: 1px;
    background-color: #d0d7de;
    border: none;
    margin: 16px 0;
}

/* Links */
a {
    color: #0969da;
    text-decoration: none;
}
a:hover {
    text-decoration: underline;
}

/* Cover styling */
.cover-page {
    text-align: center;
    padding: 6px 0 0 0;
}

.cover-page ul, .cover-page li {
    list-style: none !important;
    list-style-type: none !important;
    text-align: left;
    margin-left: 0;
    padding-left: 0;
}
.cover-page ul ul {
    padding-left: 22px !important;
}
.cover-page ul ul ul {
    padding-left: 44px !important;
}

/* General Body List Styling */
.chapter-container:not(.cover-page) ul,
.chapter-container:not(.cover-page) ol {
    padding-left: 22px;
    margin-top: 4px;
    margin-bottom: 6px;
}
.chapter-container:not(.cover-page) ul ul,
.chapter-container:not(.cover-page) ol ul {
    padding-left: 20px;
    list-style-type: disc;
    margin-top: 3px;
    margin-bottom: 3px;
}
.chapter-container:not(.cover-page) ul ul ul,
.chapter-container:not(.cover-page) ol ul ul {
    padding-left: 18px;
    list-style-type: circle;
}
li {
    margin-bottom: 3px;
    line-height: 1.5;
}
</style>
</head>
<body>

<div class="content-wrapper">
__BODY_CONTENT__
</div>

<script>
document.addEventListener("DOMContentLoaded", function() {
    if (typeof mermaid !== 'undefined') {
        mermaid.initialize({
            startOnLoad: true,
            theme: 'neutral',
            flowchart: { curve: 'linear' },
            fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
        });
    }

    if (typeof renderMathInElement !== 'undefined') {
        renderMathInElement(document.body, {
            delimiters: [
                {left: '$$', right: '$$', display: true},
                {left: '$', right: '$', display: false}
            ],
            ignoredClasses: ["mermaid"],
            throwOnError: false
        });
    }
});
</script>
</body>
</html>
"""


def convert_markdown_chapter(content: str, chapter_idx: int) -> str:
    # 1. Strip local file:// and internal relative doc/source links while preserving images (![...])
    if chapter_idx == 0:
        content = re.sub(r'(?<!\!)\[([^\]]+)\]\((?:file:///[^)]+|chapter[^)]+\.md)\)', r'<span style="color:#0969da;font-weight:600;">\1</span>', content)
    else:
        content = re.sub(r'(?<!\!)\[([^\]]+)\]\((?:file:///[^)]+|(?:\.\./|evidence/|freeze/|分工清单)[^)]*)\)', r'\1', content)

    # 2. Protect fenced code blocks (including ```mermaid) before math & alert extraction
    code_store = {}
    def save_code(m):
        key = f"@@CODEBLOCK{len(code_store)}@@"
        lang = m.group(1).strip()
        body = m.group(2)
        if lang == "mermaid":
            code_store[key] = f'<div class="mermaid">\n{body}\n</div>'
        else:
            escaped = html.escape(body)
            code_store[key] = f'<pre><code class="language-{lang}">{escaped}</code></pre>'
        return f"\n\n{key}\n\n"

    content = re.sub(r'```([^\n]*)\n(.*?)\n```', save_code, content, flags=re.DOTALL)

    # 3. Protect inline code `...` so $ inside inline code isn't treated as math
    inline_code_store = {}
    def save_inline_code(m):
        key = f"@@INLINECODE{len(inline_code_store)}@@"
        inline_code_store[key] = f"<code>{html.escape(m.group(1))}</code>"
        return key

    content = re.sub(r'`([^`\n]+)`', save_inline_code, content)

    # 4. Protect display math $$...$$ and \[...\] and inline math $...$
    math_store = {}
    def save_display_math(m):
        key = f"@@MATHBLOCK{len(math_store)}@@"
        expr = m.group(1).strip()
        math_store[key] = f"$${html.escape(expr)}$$"
        return key

    def save_inline_math(m):
        key = f"@@MATHINLINE{len(math_store)}@@"
        expr = m.group(1).strip()
        math_store[key] = f"${html.escape(expr)}$"
        return key

    content = re.sub(r'\$\$(.*?)\$\$', save_display_math, content, flags=re.DOTALL)
    content = re.sub(r'\\\[(.*?)\\\]', save_display_math, content, flags=re.DOTALL)
    content = re.sub(r'(?<!\$)\$(?!\$)([^\$\n]+?)(?<!\$)\$(?!\$)', save_inline_math, content)

    # 5. Fix 2- or 3-space indented sub-lists under numbered lists to 4 spaces for python-markdown
    content = re.sub(r'^( {2,3})([\*\-]\s+)', r'    \2', content, flags=re.MULTILINE)
    content = re.sub(r'^( {5,7})([\*\-]\s+)', r'        \2', content, flags=re.MULTILINE)

    # 6. Convert GitHub-style alerts > [!(TIP|NOTE|IMPORTANT|CAUTION|WARNING)] by recursively rendering inner markdown
    md_inner = markdown.Markdown(extensions=['tables', 'fenced_code'])

    def render_alert(m):
        alert_type = m.group(1).lower()
        cls_map = {
            "tip": "alert-tip",
            "note": "alert-note",
            "important": "alert-important",
            "caution": "alert-caution",
            "warning": "alert-caution",
        }
        cls = cls_map.get(alert_type, "alert-note")
        raw_lines = m.group(2).splitlines()
        cleaned_lines = [re.sub(r'^>\s?', '', line) for line in raw_lines]
        inner_md = "\n".join(cleaned_lines)
        inner_md = re.sub(r'^( {2,3})([\*\-]\s+)', r'    \2', inner_md, flags=re.MULTILINE)
        inner_html = md_inner.reset().convert(inner_md)
        key = f"@@CODEBLOCK{len(code_store)}@@"
        code_store[key] = f'<blockquote class="{cls}">\n{inner_html}\n</blockquote>'
        return f"\n\n{key}\n\n"

    content = re.sub(
        r'>\s*\[!(TIP|NOTE|IMPORTANT|CAUTION|WARNING)\]\s*\n((?:>.*\n?)+)',
        render_alert,
        content,
        flags=re.IGNORECASE
    )

    # 7. Convert main chapter markdown
    md_main = markdown.Markdown(extensions=['tables', 'fenced_code', 'toc'])
    rendered_html = md_main.reset().convert(content)

    # 8. Restore blocks, inline code, and math
    for key, val in code_store.items():
        rendered_html = rendered_html.replace(f"<p>{key}</p>", val).replace(key, val)
    for key, val in inline_code_store.items():
        rendered_html = rendered_html.replace(key, val)
    for key, val in math_store.items():
        rendered_html = rendered_html.replace(key, val)

    return rendered_html


def _find_headless_browser() -> str | None:
    for name in ("google-chrome", "chromium", "chromium-browser", "chrome", "msedge"):
        found = shutil.which(name)
        if found:
            return found
    for win_path in (
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ):
        if os.path.exists(win_path):
            return win_path
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description="EviBot 决赛技术方案报告总装与导出工具")
    parser.add_argument(
        "--stem",
        default="EviBot_完整技术方案报告_决赛版",
        help="输出文件名前缀（默认：EviBot_完整技术方案报告_决赛版）",
    )
    args = parser.parse_args(argv)

    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    docs_dir = os.path.join(repo_root, "docs")

    chapters = CHAPTERS
    stem = args.stem
    doc_title = "EviBot — 证据驱动的家庭主动巡检机器人 (2026 HEC 实物组总决赛技术报告)"

    combined_md_path = os.path.join(docs_dir, f"{stem}.md")
    combined_html_path = os.path.join(docs_dir, f"{stem}.html")
    combined_pdf_path = os.path.join(docs_dir, f"{stem}.pdf")

    print(f"[1/4] 正在合并 {len(chapters)} 大章节文档...")
    full_md_text = ""
    html_sections = []

    for idx, (rel_path, title) in enumerate(chapters):
        full_path = os.path.join(repo_root, rel_path)
        if not os.path.exists(full_path):
            print(f"警告: 文件不存在 {full_path}")
            continue
        
        with open(full_path, "r", encoding="utf-8") as f:
            chap_content = f.read()

        if idx == 0:
            full_md_text += chap_content + "\n\n"
        else:
            full_md_text += f"\n\n---\n\n{chap_content}\n\n"

        rendered_html = convert_markdown_chapter(chap_content, idx)
        container_class = "chapter-container cover-page" if idx == 0 else "chapter-container"
        html_sections.append(f'<div class="{container_class}">\n{rendered_html}\n</div>')

    with open(combined_md_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(full_md_text)
    print(f"      已生成统一 Markdown: {combined_md_path}")

    print("[2/4] 正在渲染排版 HTML 报告...")
    full_html = (
        HTML_TEMPLATE
        .replace("__DOC_TITLE__", doc_title)
        .replace("__BODY_CONTENT__", "\n".join(html_sections))
    )
    with open(combined_html_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(full_html)
    print(f"      已生成排版 HTML: {combined_html_path}")

    print("[3/4] 正在调用浏览器 Headless 引擎导出高清矢量 PDF...")
    browser_bin = _find_headless_browser()
    if not browser_bin:
        print("      跳过 PDF 导出: 未检测到 Chrome/Edge 可执行文件")
        print("[4/4] 报告文本与 HTML 生成完成！")
        return

    chrome_cmd = [
        browser_bin,
        "--headless",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=8000",
        f"--print-to-pdf={combined_pdf_path}",
        Path(combined_html_path).resolve().as_uri(),
    ]
    
    try:
        ret = subprocess.run(chrome_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=60)
        if ret.returncode == 0 and os.path.exists(combined_pdf_path):
            pdf_size = os.path.getsize(combined_pdf_path) / 1024
            print(f"      成功导出 PDF: {combined_pdf_path} ({pdf_size:.1f} KB)")
        else:
            print(f"      导出 PDF 异常: {ret.stderr.decode('utf-8', errors='replace')}")
    except Exception as e:
        print(f"      调用浏览器导出失败: {e}")

    print("[4/4] 全流程完成！")

if __name__ == "__main__":
    main()
