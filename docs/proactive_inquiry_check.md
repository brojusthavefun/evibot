# 主动询问单项联调 V10

2026-11-27：V9 按需拍照已由用户确认实机验收通过。此候选包推进下一关：机器人不等唤醒词，主动问一个问题，保存人的回答及转写。**V10 尚待现场验证**，还不是统一后台服务，也没有启用开机自启。

## V10.1：修正配置回显检查

首版 V10 两次现场结果均为 `asr_configuration_not_confirmed`，有回答录音留档，但尚未获得输入转写。配置诊断已确认北京接口在成功处理显式 `turn_detection:null` 更新后，省略返回中的此字段；`input_audio_transcription.model` 则正确回显 `qwen3-asr-flash-realtime`。原客户端要求字段必须存在，导致在上传录音之前误判退出。

V10.1 兼容已确认的省略字段格式和显式 null，仍拒绝明确非 null 的 VAD 配置、缺失/关闭/错误模型的 ASR 配置。附带脱敏配置摘要，不记录完整会话、指令或密钥。修复软件测试通过不等于转写已现场通过。

11/27 22:23 用户已贴回旧录音复查成功结果：`transcribed_saved_answer`，转写“你能做什么？”，意向 `unknown`；这是已保存录音的输入 ASR 返回，准确性待与原话核对，新的完整询问轮仍待验收。

可以先用旧录音复查，不启动麦克风、相机或播放程序。将 `inquiry-check-v10_1.zip` 上传到 `~/evibot/audio_debug/` 后：

```bash
cd "$HOME/evibot/audio_debug"
unzip -n inquiry-check-v10_1.zip
bash inquiry-check-v10_1/recheck_saved_answer.sh
```

该命令只选取最近一条 `asr_configuration_not_confirmed`、现场采集/流摘要校验通过且有语音的失败记录。发送前再次核对 request_id/item_id、原目录和 WAV 摘要；本次仅明确请求一次输入转写，不自动重试。也可给脚本传入指定 `inquiry.json` 绝对路径。新结果写入 `results/audio-day1/asr-rechecks/`，保留原失败记录和录音，并明确 `existing_audio_reused=true`、`captured_live_this_run=false`，不伪装为新巡检回答。

复查成功后，再运行 `bash inquiry-check-v10_1/start_inquiry_check.sh` 验证新的一整轮主动询问；须先退出旧前台和停止旧语音服务，避免双占麦克风。

## 先验证这一条链路

固定问题为“您好，请问需要帮助吗？”，随后播报“请在提示音后回答。”。问题 WAV 已在 Windows 本地用 Microsoft Huihui 中文音色生成，左右声道一致，随包缓存；运行时播报不调用 TTS 服务。manifest 绑定问题文字、音频摘要与来源，不拿同一个音频冒充任意问题。

提示音后使用已验收的第二串口实时 PCM、第 1 槽位和本地 Silero VAD 录音。无人说话时返回 `no_response`，不请求云端。有语音时使用已保存的北京 Omni 凭据，仅启用输入 ASR，并提交本轮录音；不发送 `response.create`，不产生或播放模型回答。此 ASR-only 协议组合依据百炼[客户端事件](https://help.aliyun.com/zh/model-studio/client-events)与[服务端事件](https://help.aliyun.com/zh/model-studio/server-events)，实际账号权限和转写效果仍待验证。

输入转写只接受当前 `committed.item_id` 对应的 `conversation.item.input_audio_transcription.completed`，拒绝助手输出或其他录音的转写。空转写、断网、权限、设备与超时均为 `error`，不解释为人说“不需要”。没有校准分数，`transcript_confidence=null`。

## 现场命令

把 `inquiry-check-v10.zip` 上传到机器人 `/home/wheeltec/evibot/audio_debug/`。如果 V9 仍在前台，先 Ctrl+C 正常退出；同一时刻只能有一个程序拥有麦克风。

```bash
cd "$HOME/evibot/audio_debug"
unzip -n inquiry-check-v10.zip
systemctl --user stop evibot-voice
bash inquiry-check-v10/start_inquiry_check.sh
```

不需要说“小微小微”。听完问题及提示音后回答“我不需要帮助，谢谢”，然后安静等待结果。此候选包只问一次后退出；重复最后一行可测试“我需要帮助”、含糊回答和完全静音。第一次无需重新编译或输入密钥，不启动相机、底盘或导航。

默认 `item_id=manual-audio-check`，不伪装为真实巡检。正式单项关联时，把队长接口 v1 的 JSON 保存为文件，再运行：

```bash
bash inquiry-check-v10/start_inquiry_check.sh /绝对路径/inquiry-request.json
```

照片由队长已存在的 `scene` 字段引用，执行前校验原图摘要、时间不能在未来，并记录年龄；音频侧不另行拍照，不把旧照片宣称为当前新帧，也不自行决定照片是否足够新。问题暂时只支持缓存的精确文本，其他问题返回 `inquiry_question_prompt_unavailable`，需增加匹配的缓存后再接。

结果写在本次目录的 `inquiries/<唯一ID>/inquiry.json`，包含请求、现场照片引用、问题 WAV、真实采集与 VAD、人的输入转写和返回值。原始八路 PCM、单路回答 WAV、摘要均保留。`inspection_evidence=false`，是否提升为巡检证据由队长融合与验收。

## 本轮通过标准

| 用例 | 预期 |
|---|---|
| 明确需要帮助 | 保存原话，精确短语可返回 needs_help；不执行动作 |
| 明确不需要帮助 | 保存原话，精确短语可返回 declined_help；不等同现场安全 |
| 含糊、矛盾或未列入短语 | uncertain / unknown，保留原话供队长判断 |
| 完全静音 | no_response，无云端请求 |
| 播报/录音/转写失败或总超时 | error + 明确错误码，不能当无应答或确认 |
| Ctrl+C | 保存 cancelled，先停止本次录音，再释放所启动的进程 |

当前有限短语解析刻意保守，例如“不需要，谢谢”可匹配，“我没事”仍为 unknown；后续依据真实回答补规则。识别不准确时以录音核对，不用模型生成的总结覆盖人的原话。

默认总预算 30 秒，含问题、录音、输入转写与清理。采集预留约 3 秒停止/落盘，取消时仍会做有界停止请求；这不是硬实时保证。端口在同一执行器繁忙时返回 busy，`cancel(request_id)` 只取消匹配请求。此候选入口为独立单项验证，**尚未实现跨进程队长调用和 V9 共同待机调度**，不能同时起两套麦克风。

测试退出后，如要恢复旧后台语音：

```bash
systemctl --user start evibot-voice
```

该服务仍可能指向历史 V7，应以实际 unit 为准；不把恢复命令称为 V9/V10 已部署。下一关是单控制器调度与队长静态交接，再做统一服务、冷启动和最小离线回答识别。当前只有固定问题与 VAD 离线，回答转写仍需联网。
