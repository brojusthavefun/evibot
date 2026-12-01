"""Actual adapter fields must survive UI/report rendering without inventing evidence."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from src.control.report_html import render_report_html


ROOT = Path(__file__).resolve().parents[1]


def report(voice, **details):
    return {"run_id": "run-a", "status": "completed", "records": [{
        "item_id": "T4", "level": "L3_未确认", "reason": "需人工复核",
        "details": {"voice_inquiry": voice, **details}}]}


@pytest.mark.parametrize("state,text", [("needs_help", "需要帮助，需要帮助。"),
    ("declined_help", "不需要，谢谢。"), ("unknown", "我不知道")])
def test_actual_human_transcript_question_and_bindings_render(state, text):
    html = render_report_html(report({"status": "answered", "help_state": state,
        "human_transcript": text, "dispatched_question": "请问需要帮助吗？",
        "requested_question": "旧问题", "answer": "模型答复不得出现",
        "transcript_confidence": None, "request_id": "request-a", "item_id": "T4",
        "audio_sha256": "audiohash", "scene": {"capture_id": "capture-a", "image_sha256": "imagehash"}}))
    for value in [text, state, "请问需要帮助吗？", "request-a", "capture-a", "audiohash", "imagehash",
                  "未提供（未校准）", "拒绝帮助不等同现场安全"]:
        assert value in html
    assert "模型答复不得出现" not in html and "旧问题" not in html


@pytest.mark.parametrize("status", ["no_response", "error", "busy", "uncertain"])
def test_generated_answers_are_never_used_as_human_input(status):
    html = render_report_html(report({"status": status, "human_transcript": None,
        "answer": "伪造安全", "transcript": "旧转写", "error_code": "capture_failed"}))
    assert "未取得可核验的人声转写" in html
    assert "伪造安全" not in html and "旧转写" not in html
    assert "capture_failed" in html and status in html


def test_untrusted_text_is_escaped_and_missing_iot_is_not_fresh():
    html = render_report_html(report({"human_transcript": '<img onerror="oops">',
        "request_id": "<script>bad</script>"}, iot_queries=[{"simulated": True,
        "device_id": "plug", "metric": "watt", "value": None, "error_message": "iot_reading_missing"}]))
    assert '<img onerror="oops">' not in html and "&lt;img" in html
    assert "<script>bad" not in html
    assert "SIMULATED 模拟" in html and "iot_reading_missing" in html and "无有效读数" in html
    assert "FRESH" not in html


def test_picture_fallback_encodes_filename_and_offline_embeds_available_image(tmp_path):
    image = tmp_path / "图 & a.png"
    image.write_bytes(b"png-fixture")
    payload = report({}, captures=[{"capture_id": "cap-a", "rgb_path": str(image)}])
    html = render_report_html(payload, embed_images=True)
    assert "data:image/png;base64," in html
    assert "https://" not in html and 'src="/static' not in html
    fallback = render_report_html(payload, embed_images=False)
    assert "%26" in fallback and "path=" in fallback


@pytest.mark.parametrize("mode,marker", [("simulated", "SIMULATED"), ("real_cloud", "真机云语音配置"), ("invalid", "运行模式未核验")])
def test_browser_behavior_with_real_app_functions(tmp_path, mode, marker):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node unavailable; browser behavior must be verified separately")
    harness = r'''
const fs = require('fs'), vm = require('vm'), assert = require('assert');
class Element {
  constructor(id='') { this.id=id; this.children=[]; this.attrs={}; this.dataset={}; this.value=''; this.disabled=false; this.events={}; this.classes=new Set();
    this.classList={add:(...a)=>a.forEach(x=>this.classes.add(x)),remove:(...a)=>a.forEach(x=>this.classes.delete(x)),contains:x=>this.classes.has(x),toggle:(x,b)=>{if(b)this.classes.add(x);else this.classes.delete(x);}}; }
  get firstChild(){return this.children[0];} get options(){return this.children;}
  set textContent(x){this._text=String(x);this.children=[];} get textContent(){return (this._text||'')+this.children.map(x=>x.textContent).join(' ');}
  appendChild(x){this.children.push(x);return x;} removeChild(x){this.children.splice(this.children.indexOf(x),1);}
  setAttribute(k,v){this.attrs[k]=v;} removeAttribute(k){delete this.attrs[k];delete this[k];}
  addEventListener(k,v){this.events[k]=v;} get parentElement(){return this;}
}
const elements=new Map(), el=id=>{if(!elements.has(id))elements.set(id,new Element(id));return elements.get(id);};
let fetcher=async()=>{throw Error('offline');};
const context={document:{getElementById:el,createElement:()=>new Element()},AbortController,URLSearchParams,location:{search:'?demo_mode='+process.argv[3]},
  setTimeout:()=>1, clearTimeout:()=>{}, fetch:(...args)=>fetcher(...args), console};
context.globalThis=context; vm.createContext(context);
let source=fs.readFileSync(process.argv[2],'utf8');
source=source.replace('  pollLoop();','  globalThis.testAPI={renderReport, renderStatus, pollOnce, refreshReport, state};');
vm.runInContext(source,context); const t=context.testAPI;
const status={state:'idle',default_config:{voice_port:'local_ipc'},voice_ready:true,available_checklists:[],recent_runs:[]};
const payload={run_id:'a',records:[{item_id:'T4',level:'L3_未确认',details:{abnormal_clues:['human_requests_help'],reason_codes:['human_requests_help','pomdp_hazard_or_source_failed'],voice_inquiry:{status:'answered',human_transcript:'原始人声',answer:'MODEL_REPLY',dispatched_question:'本轮问题',help_state:'declined_help',transcript_confidence:null,request_id:'req-1'},iot_queries:[{simulated:true,value:null,error_message:'missing'}]}}]};
(async()=>{
 assert(el('source-mode').textContent.includes(process.argv[4]));
 t.renderStatus(status);t.renderReport(payload);
 assert(el('records-container').textContent.includes('异常线索: human_requests_help'));
 assert(el('records-container').textContent.includes('pomdp_hazard_or_source_failed'));
 assert(el('records-container').textContent.includes('原始人声'));
 assert(el('records-container').textContent.includes('req-1'));
 assert(!el('records-container').textContent.includes('MODEL_REPLY'));
 assert(el('records-container').textContent.includes('未提供（未校准）'));
 assert(!el('records-container').textContent.includes('FRESH'));
 assert(el('voice-mode').textContent.includes('云识别需联网'));
 await t.pollOnce();
 assert(el('control-connection').textContent.includes('失败'));
 assert(!el('light-voice').classList.contains('ready'));
 assert(el('btn-start').disabled && !el('btn-stop').disabled);
 assert(!el('records-container').textContent.includes('原始人声'));
 assert(!el('btn-export-html').href);
 t.renderStatus(status);
 let release, starts=0;
 fetcher=(url)=>{if(url==='/api/start'){starts++;return new Promise(r=>release=()=>r({status:202,json:async()=>({ok:true,run_id:'b'})}));}
   if(url==='/api/stop')return Promise.resolve({status:200,json:async()=>({ok:true,status:{...status,state:'stopped',stop_latched:true}})});
   return Promise.resolve({status:404,json:async()=>({ok:false})});};
 const start=el('btn-start').events.click();
 await el('btn-start').events.click();assert.equal(starts,1);
 await el('btn-stop').events.click();assert(el('alert-box').textContent.includes('已锁存停止'));
 release();await start;assert(el('btn-start').disabled);
 // A missing selected history report must clear previous report, never retain it.
 t.state.pinnedRunId='missing';t.renderReport(payload);await t.refreshReport();
 assert(!el('records-container').textContent.includes('原始人声'));
 // An older history request arriving later cannot overwrite a newer selection.
 let oldRelease;t.state.pinnedRunId='old';
 fetcher=()=>new Promise(r=>oldRelease=()=>r({status:200,json:async()=>({ok:true,report:payload})}));
 const old=t.refreshReport();t.state.pinnedRunId='new';oldRelease();await old;
 assert(!el('records-container').textContent.includes('原始人声'));
 console.log('UI behavior assertions passed');
})().catch(e=>{console.error(e);process.exitCode=1;});
'''
    script = tmp_path / "ui-behavior.cjs"
    script.write_text(harness, encoding="utf-8")
    result = subprocess.run([node, str(script), str(ROOT / "src/control/static/app.js"), mode, marker],
                            capture_output=True, text=True, encoding="utf-8", timeout=15)
    assert result.returncode == 0, result.stdout + result.stderr


def test_missing_iot_source_flag_and_freshness_are_explicitly_unknown():
    html = render_report_html(report({}, iot_queries=[{"device_id": "plug", "value": 5.0}]))
    assert "IoT来源未标注" in html and "时效未核验" in html
    assert "FRESH" not in html and "非模拟IoT" not in html


def test_abnormal_clues_render_distinct_from_plain_unconfirmed():
    html_with_clue = render_report_html(
        report(
            {},
            abnormal_clues=["visual_abnormal_detected"],
            reason_codes=["visual_abnormal_detected", "no_alternate_views"],
        )
    )
    assert "异常线索：" in html_with_clue
    assert '<span class="tag tag-warn">visual_abnormal_detected</span>' in html_with_clue
    assert "no_alternate_views" in html_with_clue

    html_plain = render_report_html(report({}, abnormal_clues=[], reason_codes=["visual_insufficient"]))
    assert '<b>异常线索：</b><span class="muted">无</span>' in html_plain
