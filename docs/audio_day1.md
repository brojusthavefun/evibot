# 音频第一天：真实 WAV 录放音与云端转写

本工具独立运行，不需要加载 ROS 环境，不启动底盘、导航、跟随或厂商语音 launch。
适用机器人：Ubuntu 22.04 / Python 3.10，录音 `L6Microphone`、播放 `Device`。
实现只使用 Python 标准库，不安装或替换系统 Python 依赖。

**2026-11-24 实机更新：本机已验证的输入路径是厂商第二串口原始采集，提取第 1 路后可在电脑与机器人清楚回放。USB 单声道输入仍近乎静音。请优先按[六麦串口采集与转换说明](audio_raw_capture.md)操作；下文 `record` / `listen` 仍是 ALSA 路径。**

## 当前交付与验收边界

- `src/robotclaw/audio_io.py`：ALSA 录放音，16 kHz / 单声道 / 16 bit PCM WAV 采集；检查时长、RMS、峰值、削波比例及 SHA256。
- `src/robotclaw/cloud_asr.py`：Qwen-ASR HTTP 客户端，使用本地 WAV 的 Base64 Data URI，保留原始转写；不重试、不编造置信度。
- `scripts/audio_day1.py`：独立操作入口，每次录音/转写创建唯一会话目录与 `session.json`。
- `src/robotclaw/raw_audio.py` 与 `import-raw`：离线归档厂商原始 PCM，提取已选择的单声道，并生成双声道回放副本。
- `tests/test_audio_day1.py`：不连接声卡、ROS 或云端的边界测试。

自动测试通过不代表真机录放音或真实云端转写通过。真实验收须在下表登记；没有日志和人工听音记录时保持待验证。

| 项目 | 状态 | 证据 |
| --- | --- | --- |
| 机器人代码与工具枚举 | 已核对 | 2026-11-23 用户终端输出：`169655d`，Python 3.10.12，arecord/aplay 存在，L6Microphone/Device 可枚举 |
| 本地自动化验证 | 已执行 | Windows 独立开发副本执行新增音频边界测试和原有回归；最终计数见本次交付记录 |
| 实际录音、扬声器回放 | 串口路径已验证一次；USB 路径未通过 | 2026-11-24 原始录音提取第 1 路后，现场确认电脑及机器人回放清楚；见[记录](audio_raw_capture.md) |
| 真实云端转写 | 待验证 | 尚未开通 API；后续记录原始录音、转写、request_id 与耗时 |
| 大模型语义理解与 Agent 接入 | 第二天任务 | 本次只转写，不生成正常/异常结论，不直接转换为 L2 或正常证据 |

`M260CAudioBackend`、`AskHumanResult` 与队长负责的规则/运动代码本次保持现有契约。
ASR 接口未返回可校准置信度，因此会话记录中 `confidence` 为 `null`；第二天需设计语义结果与现有接口的对接，不能把它改成固定高分。

## 1. 机器人检查与录放音

以下命令在机器人已登录的 SSH 终端执行，仓库目录为 `/home/wheeltec/evibot`：

```bash
cd /home/wheeltec/evibot
python3 scripts/audio_day1.py doctor
python3 scripts/audio_day1.py record --seconds 5
```

看到“开始录音”后，在 5 秒内说“我没事，正在休息”。
终端 JSON 的 `audio.path` 是本轮录音路径，`audit_path` 是对应记录。复制 `audio.path` 的实际值，替换下面的 `/实际路径/audio.wav`：

```bash
python3 scripts/audio_day1.py inspect '/实际路径/audio.wav'
python3 scripts/audio_day1.py play '/实际路径/audio.wav'
```

播放结束后由现场人员确认清晰度。`played` 只表示播放命令完成，不代表人已听到声音。
声卡忙时检查是否有其他录音程序占用；只枚举设备不代表设备可以成功打开。
对静音、背景噪声、距离、削波等分别留样；RMS/峰值只是信号质量信息，不能证明有人说话。
30 秒为本工具单段上限。播放文件也要求 16 bit PCM WAV，可使用单声道或立体声预录问题。

默认会话目录 `results/audio-day1/` 已加入 Git 忽略。每次创建唯一目录，不覆盖旧回答；录音失败也会尽量保存错误记录与残留文件。

## 2. 开通与配置云端语音转写

当前接入采用阿里云百炼 `qwen3-asr-flash` 的 OpenAI 兼容 HTTP 协议，不要求安装 OpenAI/DashScope SDK。
这里的协议兼容指接口格式，服务提供方是阿里云。

官方资料：

- [Qwen-ASR 输入输出与调用示例](https://help.aliyun.com/zh/model-studio/qwen-asr-api-reference)
- [获取 API Key](https://help.aliyun.com/zh/model-studio/get-api-key)

由账号所有者在百炼控制台开通模型服务并创建所选地域的 API Key。
复制该业务空间提供的完整 `chat/completions` HTTPS 请求地址；模型权限、地址地域与 API Key 须匹配。
按当前官方文档，北京业务空间的地址形式如下（将 `你的WorkspaceId` 换成控制台实际值）：

```bash
export EVIBOT_ASR_ENDPOINT='https://你的WorkspaceId.cn-beijing.maas.aliyuncs.com/compatible-mode/v1/chat/completions'
export EVIBOT_ASR_MODEL='qwen3-asr-flash'
export EVIBOT_ASR_LANGUAGE='zh'
export EVIBOT_ASR_TIMEOUT_S='30'
```

在同一 SSH 终端用隐藏输入配置密钥：

```bash
read -rsp '百炼 API Key（输入不回显）: ' DASHSCOPE_API_KEY
export DASHSCOPE_API_KEY
printf '\n'
```

不要把密钥写进命令参数、聊天、源码、截图或提交记录。以上变量仅对当前终端及其子进程有效。
程序只报告是否已配置，不输出密钥；不会记录认证头、音频 Base64 请求体或云端原始错误响应。
正常转写日志含原始文字与录音路径，应作为本地项目证据保留。

## 3. 转写已有录音

使用前一节真实录音路径：

```bash
python3 scripts/audio_day1.py transcribe --wav '/实际路径/audio.wav' --question '您是否需要帮助？'
```

这条命令会把该 WAV 发送到所配置的云端服务，可能产生账号调用费用。
工具会复制原始录音到新会话，校验摘要，再上传。`question` 只记录于本地审计，不作为 ASR 的预期答案提示。
成功输出 `status: transcribed`、原始 `transcript`、请求 ID 和耗时。
`enable_itn` 关闭，转写不经过关键词改写、LLM 润色或正常/异常分类。
纯数字静音在本地拒绝上传；有噪声不等于有回应，第二天仍须补现场问答有效性判断。

可选：在固定问题的预录 WAV 准备好后，完成“播报→录音→转写”：

```bash
python3 scripts/audio_day1.py listen --seconds 5 --question '您是否需要帮助？' --prompt-wav '/实际路径/question.wav'
```

只有播放命令成功结束，才开始本轮录音。现场需先确认预录 WAV 与所填问题文字相符。
未传 `--prompt-wav` 时只录音并转写，`prompt_status: not_played`，不能称为已完成机器人提问。
云端配置缺失时 `listen` 会在播报/录音前失败；离线采集使用 `record`。

## 4. 结果与失败处理

| 状态/错误 | 含义 | 下一步 |
| --- | --- | --- |
| `recorded` / 退出 0 | WAV 已录制并检查 | 人工回放验收 |
| `transcribed` / 退出 0 | 云端返回完整转写 | 对照原始录音核对，尚未做语义判定 |
| `no_transcript` / 退出 3 | 数字静音或云端返回空文本 | 保留录音，本轮无可用转写 |
| `error` / 退出 2 | 工具、设备、文件、配置或云端失败 | 按 `error_code` 排查，不当作正常回答 |
| `asr_auth_failed` | 认证/权限失败 | 核对 Key、地域和模型开通情况 |
| `asr_timeout` / `asr_network_error` | 超时或网络失败 | 检查热点联网，保留当前录音，手工决定是否重试 |
| `asr_rate_limited` | 云端限流 | 稍后手动重试，不自动重复计费 |
| `asr_response_incomplete` | 生成未正常结束 | 拒绝使用不完整转写 |

HTTP 使用配置的 socket 超时，不承诺整条音频链路在同样时间内结束。
目前是固定时长录音，不包含 VAD、流式抢话、声源定位、人声来源鉴别或自动转向。
第二天再接大模型语义理解与会话有效性校验；床上人员健康状况不由一句回答推断。

## 5. 离线测试

```bash
python3 -m pytest -q tests/test_audio_day1.py
```

测试中的 WAV 和云端响应均为合成/注入数据，只验证程序边界，不计入真实录音或 API 成功次数。
