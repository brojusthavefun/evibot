# 2026-11-27 音频开工与主动询问候选版

用户开工明确：“V9 按需工具调用已经完成验收”。按实机用户确认记为通过，今天不重复此关；具体 session.json 路径尚待回收，不补造会话 ID、成功率或延迟。

## 对照整体进度

| 项目 | 当前状态 |
|---|---|
| V9 原生按需相机工具 | 用户确认实机验收通过 |
| 巡检主动询问、人的回答转写 | V10.1 需要、否定、未知、两次静音都有新轮结果；清晰度主观反馈尚未单独确认 |
| 队长静态巡检项关联 | 类型与 JSON 契约可用，执行器支持 scene 摘要关联；实际队长调用与业务留档待验收 |
| 统一常驻入口与开机自启 | 前台组合、退出释放和重启前后台问答通过；后续两个 boot 首轮无 PCM 并退出，重启后应答未通过 |
| 最小离线语音 | 固定中文问题和 VAD 已可本地运行；回答 ASR 仍用云端，G5 未通过 |
| 连续对话、打断、性能优化 | 继续后置 |

本地 `origin/main` 已刷新至 `ae278ff`；相对昨日 `5dc4c45` 的新增修改集中在视觉/RKNN 导出、比对与测试，没有修改当前语音接口。没有合并主线，也不把提交标题当作新增实机 NPU 验收记录。

## 新增实现

- `voice_inquiry_executor.py`：先播报问题，再采集回答；单实例忙碌返回 busy，支持匹配 request_id 的取消。请求、照片引用、录音、人的输入转写与结果一起留档；不改队长规则或导航，不自行升级巡检证据。
- `inquiry_probe.py` / `start_inquiry_check.sh`：独立单项入口，不要求唤醒词、不启动相机或运动。复用已编译纯麦克风 overlay、已保存凭据和本地 Silero 资源。
- `omni_transcription.py`：独立输入 ASR，按本轮 committed.item_id 接收输入转写，明确拒绝助手生成文本；不发送 response.create。官方事件允许此组合，当前账号和效果待现场确认。
- 本地固定问题为“您好，请问需要帮助吗？请在提示音后回答。”，由 Windows OneCore Microsoft Huihui 中文音色生成，16 kHz PCM16，左右一致的双声道缓存随包提供，运行播报不调用云端 TTS。问题文本与 WAV 摘要绑定，未缓存的问题明确报错。
- 完全静音不请求云端。有限精确短语返回帮助意向，其余 uncertain/unknown 并保留原话；“不需要帮助”不等于场景安全。技术超时/故障返回 error，取消返回 cancelled，均不编造确认或置信度。
- 主动询问录音加入总预算、取消检查和有界停止；原 V9 普通录音接口维持原调用方式。共享音频服务等待时间纳入该次服务调用的总预算。

## 软件验证与现场边界

全量回归 **539 passed, 1 skipped in 21.29s**；跳过项仍为 Windows 符号链接权限。新增检查覆盖输入 ASR 与助手文本分离、跨录音转写拒绝、断线/超时/取消、静音不联网、匹配取消与 busy、音频摘要、问题缓存文本匹配，以及取消/超时后的停止与订阅释放。

Python 3.10 AST、Bash 语法、独立 zipapp 帮助入口、ZIP CRC 和缓存双声道一致性均通过。V10 的真实播报、人的输入转写与账号权限仍待现场结果；没有把本地测试计为 G3、G4 或 G5 通过。

候选包在开发工作区 `.local/audio_debug/20261127/inquiry-release-v10/inquiry-check-v10.zip`。凭据、模型、录音和离线包不进入 Git，历史 V9 包保留。今天尚未修改机器人厂商文件、启用自启、重启或推送代码。

## 接下来

先按[单项联调说明](proactive_inquiry_check.md)验证明确需要、明确不需要、未知与静音。转写链路通过后，接入统一麦克风调度和队长静态巡检项，再部署统一后台入口、验证不开 SSH 的冷启动。最小离线回答识别继续按 P0 推进；此候选包只提前离线缓存了问题，未实现离线 ASR。

## 22:13 现场失败与 V10.1 修复

用户贴回两次失败记录：

- `wake-chat-20261127_221316-WEf1Ze/inquiries/20261127T141320Z-f63bd685ba65/inquiry.json`
- `wake-chat-20261127_221345-uImsi4/inquiries/20261127T141349Z-211b21841042/inquiry.json`

两次均生成回答录音，并到达输入 ASR 配置检查，错误为 `asr_configuration_not_confirmed`；没有把它解释为静音或人类表示正常。用户随后运行只握手、不上传音频的配置诊断，确认返回中 `turn_detection` 缺失、ASR 字段为 object、模型为正确的 `qwen3-asr-flash-realtime`。

根因是客户端把被省略的已关闭 VAD 字段误判为配置不符。V10.1 修正成功更新后的回显兼容，保留明确非 null/ASR 关闭或不符的拒绝检查，并增加安全配置诊断留档。新增只复查既有失败录音的入口，核对原请求及音频摘要、保留旧失败，避免要求用户反复重录；复查结果不当作新巡检现场证据。真实输入转写与完整新轮仍待现场验收，整体进度不补勾。

V10.1 全量本地回归 **549 passed, 1 skipped in 34.34s**。新增用例覆盖实际省略字段的回显、明确非 null 的拒绝、诊断脱敏、旧录音请求和摘要校验、旧文件不改写，以及复查不能接受助手文本。Python 3.10 AST、独立复查帮助入口、Bash 语法与 ZIP 完整性通过。候选包为 `.local/audio_debug/20261127/inquiry-release-v10_1/inquiry-check-v10_1.zip`，不覆盖 V10/V9 历史包。

## 22:23 旧录音输入 ASR 复查返回成功

用户运行 V10.1 旧录音复查，结果为 `transcribed_saved_answer`，输入转写为“你能做什么？”，帮助意向保持 `unknown`。这句话没有明确表示需要或不需要帮助，不能当作帮助确认。转写与实际原话的一致性尚未由用户确认。

复用源为 `wake-chat-20261127_221345-uImsi4/inquiries/20261127T141349Z-211b21841042/audio.wav`；复查记录为 `/home/wheeltec/evibot/results/audio-day1/asr-rechecks/20261127T142335Z-9fd9b1c6e310/asr-recheck.json`。返回明确标记 `existing_audio_reused=true`、`inspection_evidence=false`，不计为新现场录音或完整主动询问轮验收。

该结果支持 ASR-only 的配置、提交和输入转写返回已在当前账号跑通。下一步用 V10.1 新录音回答“不需要帮助”，核对问题播报、提示音、完整回答、人的转写和 declined_help 结果；之后再补需要/未知/静音及队长单项关联。G3/G4/G5 仍未整体验收。

## 22:25 新轮否定回答通过

用户运行 V10.1 新询问，返回 `status=answered`、`human_transcript=不需要。`、`help_state=declined_help`、`error_code=null`。这是新录音的一整轮结果，区别于前次旧录音复查；问题清晰度尚未另外收到主观确认。

记录：`/home/wheeltec/evibot/results/audio-day1/wake-chat-20261127_222540-1JmqyU/inquiries/20261127T142544Z-eeb954fe3e45/inquiry.json`。请求 ID 为 `2b4cab2ba6604be68d9d5ca846f7a1de`；回答 WAV 摘要 `39832236718ced4569830db303054854eb6581509bbcc5ee0a62765139ed58e7`。`item_id=manual-audio-check`，未绑定真实巡检场景，`inspection_evidence=false`，不自动计作现场安全或队长整机 G3 验收。

接下来补需要/未知/静音，同时推进同一麦克风控制器的队长调用入口及待机调度；连续对话仍后置。

## 22:27–22:28 需要、未知和静音结果

用户随后贴回四条新的 V10.1 结果，之前的否定结果重复粘贴不重复计数：

| 实际返回原话 | status / help_state | 新记录（位于 results/audio-day1 下） |
|---|---|---|
| 我需要帮助。 | answered / needs_help | wake-chat-20261127_222723-QhLLhf/inquiries/20261127T142727Z-76d2afb59248/inquiry.json |
| 我不知道。 | uncertain / unknown | wake-chat-20261127_222744-abhFyN/inquiries/20261127T142748Z-3bcb716f29f6/inquiry.json |
| null（静音） | no_response / unknown | wake-chat-20261127_222804-RodYqv/inquiries/20261127T142808Z-c01ebcb303ce/inquiry.json |
| null（静音） | no_response / unknown | wake-chat-20261127_222835-ou8BdP/inquiries/20261127T142839Z-28f5f28f4e64/inquiry.json |

四条均 error_code=null、inspection_evidence=false，置信度未虚填。当前实机结果覆盖需要、否定、未知和两次无应答；完整审计 JSON 的 cloud_attempted 字段及主观播报清晰度未单独回收，不编造计费数据或听感评分。

## V11 统一入口候选

新增 `VoiceCoordinator` 统一麦克风所有权、同机同用户 `LocalVoiceInquiryPort`、独立队长调用 CLI 和统一启动入口。RPC 线程只提交/取消，ROS 和音频留在原主工作线程；忙碌拒绝、匹配取消、客户端断开及近期 ID 不重播均有明确处理。不修改队长旧 ask_human/Agent/融合逻辑，也不把 null 置信度映射成高分。

Linux 端使用 abstract Unix socket 与双方用户身份检查；Windows Python 不支持 AF_UNIX，本地通过 socketpair 检查真实消息收发，包内启动前的 IPC 自检将在机器人验证原生绑定与身份检查。相机被占用时复用已有域 0 图像，不另起驱动；新帧检查失败明确报错并返回待机。

V11 仍为前台组合候选，未启用开机自启、未进行冷启动或新接口实机联调。现场操作和队长接入见[统一控制器说明](unified_voice_controller.md)。

最终 V11 本地回归 **565 passed, 1 skipped in 33.73s**，唯一跳过仍为 Windows 符号链接权限。包含原子所有权竞争、真实 socketpair 协议、busy/取消、取消完成前不释放设备、旧 ID 不重播、停止后拒绝新请求、ROS 唤醒订阅在询问前销毁、相机工具失败后不重放语音，以及真实 Bash 子进程关闭继承的设备锁而父进程保留锁。Python 3.10 AST、Bash 语法、独立客户端帮助与归档完整性通过。

交付候选为开发工作区 `.local/audio_debug/20261127/controller-release-v11-final/voice-controller-v11.zip`（365469 字节，SHA256 `c09d200370a94955b59f621dac2cf622d7f9ec3a030ce18a1ae8511b47763bd3`）。此前未交付的构建保留，不覆盖 V9/V10.1 已验收包。仍未替换或 enable 机器人用户服务，未执行重启。

## 22:51–22:52 V11 组合实机通过

用户贴回原生 Linux IPC 自检成功，以及同一进程的跨终端询问、静音轮和普通唤醒问答。根目录为 `/home/wheeltec/evibot/results/audio-day1/wake-chat-20261127_225109-k3RIhf`。

- 客户端请求 `232ba6e34c74405a9437468129a8d555` 与服务端记录一致，item_id 为 manual-controller-check，返回 answered、原话“我需要帮助。”、needs_help、error_code=null。
- 询问记录 `inquiries/20261127T145208Z-7628398500a4/inquiry.json`，回答摘要 `33f8a50acc67bc173cd515c3eb89c0818bcd21a78e034203a6c587ddd0c32727`；仍为 inspection_evidence=false，不是实际 T4 场景验收。
- 之后一轮未检测到有效语音返回本地待机；再一次唤醒完成直接回答，未调用拍照工具，记录为 `turns/20261127T145240Z-a09bd34c25c1/session.json`。同一次 V11 启动中的新视觉问题、busy 和取消用例尚未验收。
- Ctrl+C 后用户 fuser 查询未列出两个串口占用；Linger=yes，旧服务 inactive/disabled，FragmentPath 为 `/home/wheeltec/.config/systemd/user/evibot-voice.service`。因此无需重复 sudo enable-linger。

## 自启部署准备

新增独立服务辅助包，核对冻结的 V11 六个关键文件、overlay 和 VAD 资源，不替换已验收 pyz。专用服务入口避免前台 is-active 自检误判自身，等待两个串口、按名称定位的扬声器与相机，设备未就绪时以临时错误交给服务重试；启动与空闲不连接模型。

安装前使用机器人原生 systemd parser，备份旧文件及其启用状态并原子替换；安装器仅安装和 daemon-reload。明确的 enable_voice_service.sh 执行安装、enable --now 与真实 IPC 就绪检查，任一步失败即停止。恢复器只恢复仍匹配本次摘要的服务，保留后续用户手改的文件；备份目录私有。原 API 配置继续使用，不放进 unit。

本地全量 **573 passed, 1 skipped in 34.42s**，发布前安装/回退定向 **9 passed in 0.66s**；Python 3.10 AST、Bash 语法和独立安装帮助通过。真实 systemd 验证将在机器人安装前执行，当前尚未部署新服务、enable、自主重启或完成断开 SSH/冷启动验收。操作见[自启说明](voice_autostart_v11.md)。

## 先前简要反馈（重启后通过的判断已撤回）

在提供安装包和后台、全关 SSH、重新开机后的验证步骤后，用户回复“可以都验证过了”。按本轮明确安排，将新服务后台运行、关闭全部 SSH 后仍可唤醒、重新开机后无需启动命令即可唤醒记为用户确认通过，不重复测试。

本次为简要实机确认，未附新增 journal/session.json、具体次数、开机就绪耗时、断电方式或重启后的单独视觉/巡检询问结果；不编造这些细分记录，不等同于交付计划的多次独立断电冷启动或整个 G4/G5。断网情况下的语音回答仍未验证，真实巡检项、照片、人的回答与报告关联仍需与队长静态闭环。

## 收工更正：重启后应答失败，明天继续修

用户随后明确澄清：重新开机后第一次唤醒有录音提示音，没有回答；再次唤醒连提示音也没有。当前服务 failed，退出 2，NRestarts=0。因此撤回此前对“重新开机后应答通过”的判断；只保留前台组合与重启前后台已发生的成功记录。

两次 boot 的日志均显示开始命令有 success，但约 3 秒内未收到音频、STOP 后保存报空缓冲，最终以 mic_audio_service_rejected 退出。失败尚未到达模型请求阶段。两条串口别名经 USB 身份核对未发现互换。已经定位故障范围，真实无数据原因未证明，也未部署修复。

最后现场目录为 `wake-chat-20261127_232516-FZcA4k`，轮次 `20261127T152651Z-452d5154ddee`。完整 boot ID、端口身份、异常覆盖问题、原版本/资源路径和明日对照方案写入[11/28 接续记录](audio_resume_20261128.md)。用户要求今天停止修复、总结并 push；本次只做交接与归档，不再启动机器人或推进离线模型。G3 真实场景关联、G4 完整自启应答和 G5 离线均未整体验收。
