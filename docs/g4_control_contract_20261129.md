# 2026-11-29 G4 车端控制与报告契约核查

本核查读取机器人 `/home/wheeltec/evibot` 的 HEAD `407b87577ef45297d041ba0bf2dcebbb7a8fb534`（修复控制 HTTPServer 离线反向 DNS 阻塞）。本地音频分支仍为 `78eb269`，不能用旧本地树判断控制台未实现。本支路没有启动、停止服务或打开任何硬件。

## 现有实现与基线

- 队长已有 `scripts/evibot_control_server.py`、`src/control/task_manager.py`、`preflight.py`、`http_server.py`、`report_html.py` 和本地静态控制台 `static/index.html`、`app.js`、`styles.css`。
- 静态页面已有任务配置、点位选择、预检/启动/停止/复位、硬件状态、照片、报告历史、L0–L3 汇总、模拟 IoT 和 HTML/JSON 导出。**不要重新开发一套控制后端或页面。**
- 可复核源码基线：外层工作区 `.local/g4-20261129/source.zip`，解压在 `.local/g4-20261129/main/`。压缩包 4,390,149 bytes，SHA256 `048da2a2912f5a45b5f38ff4267af78cd1f71be13a6b486c0103f3f53ebdb6ec`，来自 `git archive HEAD`，不含 `.git` 或未跟踪运行结果。车端存档 `/home/wheeltec/evibot/results/g4-20261129-reference-o1npGX/source.zip`。此存档是本支路唯一车端写入，得到主代理明确派工；没有覆盖源码。
- 核查前 tracked 树约 7.08 MB；最大文件为已有初赛 PDF，未发现跟踪的私钥、`.env`、secret/credential 命名文件。下载后重新核验哈希一致。

## HTTP 接口

默认监听 `0.0.0.0:8088`。静态页面从控制后端同源获取，全部 API 为现有 `InspectionHttpServer`，不另造控制入口。

| 方法/路径 | 返回/作用 |
| --- | --- |
| GET `/`、`/index.html` | 本地 `static/index.html`（缺失时才用简页） |
| GET `/static/styles.css`、`/static/app.js` | 仅两条固定资源路由 |
| GET `/api/health` | `ok,state,stop_latched,robot_id,transport_ready,vision_ready,voice_ready` |
| GET `/api/status` | 见下方状态契约 |
| GET `/api/reports?limit=20` | `{ok:true,reports:[摘要...]}` |
| GET `/api/report?run_id=...` | `{ok:true,report:{...}}`；不传 ID 时取当前/最近报告 |
| GET `/api/reports/{run_id}` | 同一报告 JSON 包装，缺失 404 |
| GET `/api/reports/{run_id}/html` | `render_report_html(report,embed_images=True)` 输出 HTML |
| GET `/api/capture?path=...` | 受限于 output/results 根目录的 PNG/JPG/JPEG 文件；拒绝越界 |
| POST `/api/preflight` | 校验配置/传感器，失败保持不发车 |
| POST `/api/start` | 通过预检后创建后台任务，202 `{ok:true,run_id,status}` |
| POST `/api/stop` | 请求体 `{reason:"..."}`，200 `{ok:true,status}`；不得当成实物停车确认 |
| POST `/api/reset` | 解除停止锁存、返回 idle，不自动启动；任务未停止时 409 |

配置字段沿用 `TaskConfig`：`checklist_path,map_path,algorithm_config_path,model_path,class_names,conf_threshold,strategy,item_ids,voice_port,voice_question,voice_timeout_s,iot_scenario,iot_device_id,iot_metric,iot_value`。`strategy` 只允许 evidence/belief_pomdp/fixed_glance；`voice_port` 为 none/local_ipc；IoT 为 none/normal/abnormal/stale/missing/future。

## 状态与停止语义

状态枚举：`idle,running,stopping,stopped,completed,failed`。`/api/status` 顶层字段：

```text
state,stop_latched,stop_reason,current_item_id,active_run,
preflight_errors,last_error,transport_ready,vision_ready,voice_ready,
battery,pose,scan_sectors,last_capture,default_config,
available_checklists,recent_runs
```

没有 `current_run_id`，应读取 `active_run.run_id`；当前已完成项/总项数为 `active_run.completed_items/total_items`。`active_run` 为空合法。状态中没有完整 `records`，需另取 `/api/report`。

- start 在预检时也会检查停止锁存。已经 running/stopping 返回 409 `task_already_active`；停止锁存时返回 409 `stop_latched_reset_required`。预检失败返回 400 `preflight_failed`，不发车。
- stop 设置锁存并调用 `claw.request_stop()`，工作线程最多等待 0.05 秒即返回；响应状态仍可为 stopping。接口没有 `parking_confirmed` 等字段，收到成功响应不证明车轮已停止。
- reset 在 running/starting 时返回 409 `task_running_stop_first`；等线程至多 2 秒仍存活则 409 `task_still_stopping`。成功仅回 idle，不会续跑。
- `voice_ready` 只来自 `audio_backend.is_ready()`，是当前本地后端可用性，**不代表真实 PCM、云端 ASR 连通性或正确应答已验收**。

## 报告与实际语音字段

报告主要字段：`run_id,status,started_at,finished_at,duration_s,strategy,checklist_path,map_path,item_ids,stop_requested,stop_reason,error,provenance,summary,records`。运行中报告 `finished_at=null`。每条记录沿用 `EvidenceRecord`：`item_id,level,sources,confidence,timestamp,reason,details`。

`details` 现场关联：

- `capture` 或 `captures[]`：`rgb_path,capture_id,depth_min_m,depth_occlusion,rgbd_skew_s` 等；图片通过 `/api/capture` 获取，路径须 URL 编码。
- `iot_queries[]`：`device_id,metric,value,simulated,stale,error_message` 等；`details.iot_simulated` 和 `provenance.iot_source` 也保留模拟来源。
- `voice_inquiry` 是 `VoiceInquiryAudioBackend` 在 `ros2_claw.py` 中创建的审计对象。**真实字段**为 `schema_version,request_id,item_id,requested_question,dispatched_question,timeout_s,scene,status,help_state,human_transcript,transcript_confidence,audio_path,audio_sha256,record_path,error_code,inspection_evidence`；未校准策略还可能有 `confidence_source`。

当前 UI 和报告 HTML 却读取 `transcript/answer`、`prompt/question`，导致实际 `human_transcript` 和问题文本显示缺失。这是本轮必须修复的展示契约缺口，需保留旧字段兼容，而非修改融合规则。应优先显示实际播报 `dispatched_question`，必要时另外展示 requested_question。`transcript_confidence=null` 不应显示为校准分数；`declined_help` 不代表现场安全。

## 今天真实缺口与边界

1. 演示一键入口尚缺语音后台同启/单实例/清理/日志，已有控制脚本支持 `--voice-port local_ipc`，可复用，不改任务控制逻辑。
2. 上述语音审计字段与 UI/报告不一致，需修兼容及明确求助/拒绝/未知状态。
3. 现有 selector 将 local_ipc 称为“M260C 本地离线 IPC”，应区分本地传输与云端识别；联网演示不计为 G5 离线通过。
4. 现有本地 HTML 和报告导出均已避免 CDN；旧 `scripts/export_final_report.py` 是初赛章节导出器，不应作为今天巡检报告实现的替代品。
5. 真实麦克风零 PCM 是独立现场阻塞；当前没有为核查再次采集，不宣称手动启动即可修复。完整机器人运动/停车及现场语音验收与 `--fake` 软件验证分开。

现有 `tests/test_control_backend.py` 覆盖预检阻断、非阻塞停止锁存、reset 不续跑、HTTP 多项运行/报告/照片、should_stop、零 CDN 静态资源和 HTML 渲染。本核查未运行这些测试，交主代理独立验收。

## 本轮最新语音进程只读状态

`systemctl --user show evibot-voice.service` 已显示 active/running、enabled，PID 1154，服务启动时间 11/28 22:42:55；`ss -xln` 显示 `@evibot.voice.inquiry.1000` 正在 LISTEN。这更新了上轮 failed 的进程状态，但本轮没有新 PCM 采样或真实应答，不能据此记为收音恢复。

服务实际入口为 `/home/wheeltec/evibot/audio_debug/voice-autostart-v11/start_voice_service.sh`，传入的三个目录均已只读确认存在：`voice-controller-v11`、`mic-stream-20261125_225923-R3HJJA/overlay`、`vad-test-v4`。演示入口应识别并复用这份已运行的后台，不能并行再开麦克风，退出时也不能清理不属于自己的后台。状态摘要与基线摘要另存 `.local/g4-20261129/reference-manifest.json`。
