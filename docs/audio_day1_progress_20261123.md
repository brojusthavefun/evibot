# 音频第一天工作记录与后续安排

事实记录截至 2026-11-23（北京时间）；后续安排日期为 2026-11-24。
范围为队员负责的纯音频录放音、云端转写与语义接入准备。

## 当前状态

**独立音频工具和云端转写客户端已完成本地开发，六麦真实录音尚未通过，真实云端 API 尚未调用。**

- 开发基线：`169655d6e4d9298875e83ff637815b1d45b8a1ae`。
- 功能提交：`353fefba8fc061940b2de72dc8b3431ad7e6aad0`，分支 `codex/audio-day1`。
- 本地新增 23 项音频边界测试，全量测试最终结果为 **290 passed**。
- 代码尚未部署到机器人；当前不包含语义理解、VAD、声源定位或 Agent 接入。

自动测试使用合成音频和模拟云端响应，不代表真实录放音或云端调用验收通过。

## 已完成的代码

| 文件 | 内容 |
| --- | --- |
| `src/robotclaw/audio_io.py` | 按名称选择 ALSA 设备，录制 16 kHz / 单声道 / PCM16 WAV，检查时长、RMS、峰值、削波和 SHA256 |
| `src/robotclaw/cloud_asr.py` | 可配置的 Qwen3-ASR HTTP 客户端，保留原始转写，区分认证、网络、超时和空文本等失败；置信度缺失时保留 null |
| `scripts/audio_day1.py` | 独立 doctor、record、inspect、play、transcribe、listen 入口，保存 WAV 和对应 session.json |
| `tests/test_audio_day1.py` | 音频格式、设备调用、文件完整性、上传绑定、原始转写和失败处理测试 |
| [音频第一天操作说明](audio_day1.md) | 命令、云端配置、失败处理和验收边界 |

本次没有修改 `M260CAudioBackend`、`AskHumanResult`、共享证据规则或运动代码。

## 实机检查与失败证据

命令由现场人员在已认证的 MobaXterm SSH 会话执行，以下结论依据贴回的输出与人工听音反馈。

- 机器人业务目录：`/home/wheeltec/evibot`，初次检查为 `169655d`，未显示 Git 改动。
- Python 3.10.12；arecord、aplay、pactl、parecord 均存在。
- 六麦：`plughw:CARD=L6Microphone,DEV=0`；原生 S16_LE / 单声道 / 16000 Hz。
- USB 扬声器：`plughw:CARD=Device,DEV=0`；PCM 左右音量均为 100%，开关为 on。
- 六麦 PulseAudio 源未静音，音量 100%。现场未发现可见指示灯或实体静音开关。
- `/dev/wheeltec_mic -> ttyACM3`、`/dev/wheeltec_mic_virtual -> ttyACM2` 均存在。已读代码包含串口打开及握手；是否另需启用 USB 录音输出尚未确定。

以下相对路径均位于机器人 `/home/wheeltec/evibot/` 下。原始 WAV 留在设备端，不随代码提交。

| 文件或测试 | 结果 |
| --- | --- |
| `results/audio-day1/20261123_223949/answer.wav` | 5 秒，PCM16 峰值 454、RMS 9.65；未听到清楚语音 |
| `results/audio-day1/near-mic-20261123_225053.wav` | 10 秒，只听到开头“一、二”；第 2 秒后信号迅速接近零 |
| `results/audio-day1/continuity-20261123_225629.wav` | 三段定时说话，回放不完整；原始 WAV 下载到 Windows 后也基本没声音 |
| continuity 的左右声道复制副本 | 仍只听到少量字，未解决问题 |
| `results/audio-day1/pulse-l6-20261123_231154.wav` | 明确指定 ListenGo 源，经 PulseAudio 录到 11.364 秒，每秒峰值最高 33，未听到语音 |
| 固定语音 `speaker-test` | 听到 Front Right；左声道是否正常尚未确认 |

### 系统设置音量条的来源

最后一次检查的 GNOME Settings `Peak detect` 监听流对应：

- Source 1：ES8388 主板音频。
- Source 4：ASTRA S 相机麦克风。
- Source 2：ListenGo 六麦，未发现系统设置的监听流。

因此，系统设置中的音量条跳动尚不能证明六麦拾音正常。Source 编号仅适用于当时状态，重连后应重新枚举；设备空闲时显示 SUSPENDED 本身不说明故障。

原始 WAV 在 Windows 上也近乎静音，排查应先处理采集内容。现有证据尚不能确定是设备模式、初始化还是硬件问题。

## 2026-11-24 推进顺序

### 1. 核对基线和六麦实际输入

重新核对机器人 Git 状态、最新提交和设备名称，保留已有改动。在机器人“设置 → 声音 → 输入”明确选中 **ListenGo Circular 6-Microphone**，靠近说话并观察音量条。保持窗口打开，核对对应监听流：

```bash
LC_ALL=C pactl list short sources
LC_ALL=C pactl list source-outputs | grep -E 'Source Output #|Source:|Mute:|Volume:|application.name|media.name'
```

这一步尚未执行。若六麦仍无有效输入，继续读取厂商麦克风服务、握手和初始化代码，确认模式及 USB 输出控制后再做纯音频测试。源码入口：

`/home/wheeltec/wheeltec_ros2/src/wheeltec_mic/wheeltec_mic_ros2/src/wheeltec_m2n.cpp`

厂商 `base.launch.py` 同时启动底盘、导航、跟随和运动控制，不作为纯音频入口。

可先安排约 45 分钟定位六麦。若仍受阻，可单独验证 ASTRA S 作为临时录音源，并明确记录实际来源；不能将替代设备成功记作六麦通过。

### 2. 部署并验收真实录放音

在版本与现有改动核对后部署独立工具。保存约 10 秒、前中后均有语音的原始 WAV，先确认文件整段可听清，再验证机器人回放。

若 Windows 上清楚而机器人回放异常，再核对单声道及左右声道映射，并按实测结果调整播放实现。保留设备名、WAV、信号检查和人工听音记录；生成文件或命令退出成功不单独算通过。

### 3. 开通并验证云端转写

当前尚未配置云端账号和 API Key。由账号所有者开通百炼服务，核对 `qwen3-asr-flash` 权限和实际请求地址，按 [操作说明](audio_day1.md) 配置。密钥仅在终端隐藏输入，不写入 Git 或聊天。

使用可听清的真实 WAV，验证正常回答、求助回答、否定表达、不确定回答和无回应。保存原始音频、转写、request_id、耗时及失败原因。

### 4. 转写稳定后接语义理解

使用“当前问题 + 原始转写”设计结构化语义结果，保留否定与不确定性；无回应、空文本、超时继续显式记录为未确认，不填固定高置信度。

对照 `AskHumanResult` / `ask_human` 契约，与负责接口和证据规则的队长对齐后按模块集成。语音回答本身不直接等同于人员健康或场景安全结论。

## 完成标准

- 有标明真实输入设备、整段可听清的 WAV，并验证机器人回放。
- 至少一次真实云端转写成功，失败与无回应路径保留证据。
- 有否定、不确定等问答样例及语义接入方案；具备条件时验证语义原型。
- 六麦未解决时单独保留失败状态，临时输入验证另行登记。

ToDesk 和厂商 TTS 架构链接问题继续保持暂缓。
