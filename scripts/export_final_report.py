#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
EviBot 初赛技术方案报告总装与导出工具
将 Chapter 0 (封面) 至 Chapter 8 (附录) 顺序合并，并生成 HTML 与 高清 PDF 文件。
"""

import os
import re
import subprocess
import sys
import markdown

CHAPTERS = [
    ("docs/chapter0_cover.md", "封面与队伍申报表"),
    ("docs/chapter1_overview.md", "第 1 章 课题概述与方案立论"),
    ("docs/chapter2_scenarios_and_requirements.md", "第 2 章 家庭巡检场景建模与可验证需求定义"),
    ("docs/chapter3_system_architecture.md", "第 3 章 系统总体架构设计"),
    ("docs/chapter4_robotclaw_components.md", "第 4 章 RobotClaw 工具层组件与能力抽象设计"),
    ("docs/chapter5_algorithm_design.md", "第 5 章 算法设计：证据驱动的主动巡检与视点决策"),
    ("docs/chapter6_implementation_and_validation.md", "第 6 章 系统实现与虚实实验验证"),
    ("docs/chapter7_8_engineering_and_plan.md", "第 7/8 章 工程化迁移、决赛演进与附录")
]

HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>EviBot — 证据驱动的家庭主动巡检机器人 (2026 HEC 实物组初赛技术报告)</title>

<!-- KaTeX for Math Rendering -->
<link rel="stylesheet" href="https://cdn.jsdelivr.net/npm/katex@0.16.8/dist/katex.min.css">
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.8/dist/katex.min.js"></script>
<script defer src="https://cdn.jsdelivr.net/npm/katex@0.16.8/dist/contrib/auto-render.min.js"></script>

<!-- Mermaid for Architecture Diagrams -->
<script src="https://cdn.jsdelivr.net/npm/mermaid@10.4.0/dist/mermaid.min.js"></script>

<style>
@page {
    size: A4 portrait;
    margin: 22mm 18mm 22mm 18mm;
    @bottom-center {
        content: counter(page);
        font-size: 9pt;
        color: #666;
    }
}

body {
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "WenQuanYi Micro Hei", sans-serif;
    font-size: 10.5pt;
    line-height: 1.65;
    color: #24292e;
    background-color: #fff;
    margin: 0 auto;
    padding: 10px;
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
    font-size: 19pt;
    font-weight: 700;
    color: #0d1117;
    border-bottom: 2px solid #0969da;
    padding-bottom: 8px;
    margin-top: 24px;
    margin-bottom: 16px;
    page-break-after: avoid;
}

h2 {
    font-size: 15pt;
    font-weight: 600;
    color: #1f2328;
    border-bottom: 1px solid #d0d7de;
    padding-bottom: 6px;
    margin-top: 20px;
    margin-bottom: 12px;
    page-break-after: avoid;
}

h3 {
    font-size: 12.5pt;
    font-weight: 600;
    color: #1f2328;
    margin-top: 16px;
    margin-bottom: 8px;
    page-break-after: avoid;
}

h4 {
    font-size: 11pt;
    font-weight: 600;
    color: #24292f;
    margin-top: 12px;
    margin-bottom: 6px;
    page-break-after: avoid;
}

p {
    margin-top: 0;
    margin-bottom: 10px;
    text-align: justify;
}

/* Tables */
table {
    border-collapse: collapse;
    width: 100%;
    margin: 14px 0;
    font-size: 9.5pt;
    line-height: 1.5;
    page-break-inside: avoid;
}

th, td {
    border: 1px solid #d0d7de;
    padding: 7px 10px;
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
    padding: 12px 14px;
    overflow-x: auto;
    font-size: 9pt;
    line-height: 1.45;
    font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, Courier, monospace;
    page-break-inside: avoid;
    margin: 12px 0;
}

code {
    font-family: "SFMono-Regular", Consolas, "Liberation Mono", Menlo, Courier, monospace;
    font-size: 9pt;
    background-color: rgba(175, 184, 193, 0.2);
    padding: 0.18em 0.4em;
    border-radius: 4px;
}

pre code {
    background-color: transparent;
    padding: 0;
    border-radius: 0;
}

/* Callouts / Blockquotes */
blockquote {
    margin: 12px 0;
    padding: 8px 16px;
    color: #57606a;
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

/* Images & Diagrams */
img {
    max-width: 95%;
    height: auto;
    display: block;
    margin: 14px auto;
    border-radius: 4px;
    box-shadow: 0 1px 4px rgba(0,0,0,0.1);
}

.mermaid {
    text-align: center;
    margin: 16px auto;
    page-break-inside: avoid;
}

hr {
    height: 1px;
    background-color: #d0d7de;
    border: none;
    margin: 20px 0;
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
    padding: 10px 0 0 0;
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
.chapter-container:not(.cover-page) ul {
    padding-left: 24px;
    margin-top: 6px;
    margin-bottom: 8px;
}
.chapter-container:not(.cover-page) ul ul {
    padding-left: 22px;
    list-style-type: circle;
    margin-top: 3px;
    margin-bottom: 3px;
}
.chapter-container:not(.cover-page) ul ul ul {
    padding-left: 20px;
    list-style-type: square;
}
li {
    margin-bottom: 4px;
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
    // Render Mermaid first
    if (typeof mermaid !== 'undefined') {
        mermaid.initialize({
            startOnLoad: true,
            theme: 'neutral',
            flowchart: { curve: 'linear' },
            fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif'
        });
    }

    // Render KaTeX, strictly ignoring .mermaid elements
    if (typeof renderMathInElement !== 'undefined') {
        renderMathInElement(document.body, {
            delimiters: [
                {left: '$$', right: '$$', display: true},
                {left: '$', right: '$', display: false},
                {left: '\\(', right: '\\)', display: false},
                {left: '\\[', right: '\\]', display: true}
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

def clean_and_prepare_markdown(content: str, chapter_idx: int) -> str:
    # 替换 GitHub style alerts 为 HTML styled blocks
    content = re.sub(r'>\s*\[!TIP\]\s*\n((?:>.*\n?)+)', r'<blockquote class="alert-tip">\1</blockquote>', content)
    content = re.sub(r'>\s*\[!NOTE\]\s*\n((?:>.*\n?)+)', r'<blockquote class="alert-note">\1</blockquote>', content)
    content = re.sub(r'>\s*\[!IMPORTANT\]\s*\n((?:>.*\n?)+)', r'<blockquote class="alert-important">\1</blockquote>', content)
    
    # 清理 blockquote 内部的引用符号
    def clean_quote(m):
        inner = m.group(1)
        cleaned = re.sub(r'^>\s?', '', inner, flags=re.MULTILINE)
        cls = "alert-tip" if "alert-tip" in m.group(0) else ("alert-note" if "alert-note" in m.group(0) else "alert-important")
        return f'<blockquote class="{cls}">\n\n{cleaned}\n\n</blockquote>'

    content = re.sub(r'<blockquote class="([^"]+)">\s*\n((?:>.*\n?)+)</blockquote>', clean_quote, content)

    # 规范化 mermaid 代码块为 <div class="mermaid">
    content = re.sub(r'```mermaid\s*\n(.*?)\n```', r'<div class="mermaid">\n\1\n</div>', content, flags=re.DOTALL)

    return content

def main():
    repo_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    docs_dir = os.path.join(repo_root, "docs")
    
    combined_md_path = os.path.join(docs_dir, "EviBot_完整技术方案报告_初版.md")
    combined_html_path = os.path.join(docs_dir, "EviBot_完整技术方案报告_初版.html")
    combined_pdf_path = os.path.join(docs_dir, "EviBot_完整技术方案报告_初版.pdf")

    print("[1/4] 正在合并 8 大章节文档...")
    full_md_text = ""
    html_sections = []

    md_converter = markdown.Markdown(extensions=[
        'tables',
        'fenced_code',
        'toc',
        'nl2br'
    ])

    for idx, (rel_path, title) in enumerate(CHAPTERS):
        full_path = os.path.join(repo_root, rel_path)
        if not os.path.exists(full_path):
            print(f"警告: 文件不存在 {full_path}")
            continue
        
        with open(full_path, "r", encoding="utf-8") as f:
            chap_content = f.read()

        # 追加到合并 Markdown
        if idx == 0:
            full_md_text += chap_content + "\n\n"
        else:
            full_md_text += f"\n\n---\n\n{chap_content}\n\n"

        # 处理并转换为 HTML
        processed_md = clean_and_prepare_markdown(chap_content, idx)
        rendered_html = md_converter.reset().convert(processed_md)
        
        container_class = "chapter-container cover-page" if idx == 0 else "chapter-container"
        html_sections.append(f'<div class="{container_class}">\n{rendered_html}\n</div>')

    # 写入统一 Markdown
    with open(combined_md_path, "w", encoding="utf-8") as f:
        f.write(full_md_text)
    print(f"      已生成统一 Markdown: {combined_md_path}")

    # 写入 HTML
    print("[2/4] 正在渲染排版 HTML 申报书...")
    full_html = HTML_TEMPLATE.replace("__BODY_CONTENT__", "\n".join(html_sections))
    with open(combined_html_path, "w", encoding="utf-8") as f:
        f.write(full_html)
    print(f"      已生成排版 HTML: {combined_html_path}")

    # 使用 Google Chrome Headless 导出高质量 PDF
    print("[3/4] 正在调用 Chrome Headless 引擎导出高清矢量 PDF...")
    chrome_cmd = [
        "google-chrome",
        "--headless",
        "--disable-gpu",
        "--no-sandbox",
        "--no-pdf-header-footer",
        "--run-all-compositor-stages-before-draw",
        "--virtual-time-budget=6000",
        f"--print-to-pdf={combined_pdf_path}",
        combined_html_path
    ]
    
    try:
        ret = subprocess.run(chrome_cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if ret.returncode == 0 and os.path.exists(combined_pdf_path):
            pdf_size = os.path.getsize(combined_pdf_path) / 1024
            print(f"      成功导出 PDF: {combined_pdf_path} ({pdf_size:.1f} KB)")
        else:
            print(f"      导出 PDF 异常: {ret.stderr.decode('utf-8')}")
    except Exception as e:
        print(f"      调用 Chrome 导出失败: {e}")

    print("[4/4] 全流程完成！")

if __name__ == "__main__":
    main()
