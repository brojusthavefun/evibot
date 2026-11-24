# Qwen Omni 单次语音问答测试

本工具独立于巡检状态机，使用已经录好的 WAV 验证语音输入、云端问答和回答播放。没有 ROS 依赖，不启动摄像头、麦克风或底盘节点。实际云端调用、播放是否清楚，需要用户在机器人上输入密钥后验证。

2026-11-24 人工反馈：用户确认听到了第一次真实调用的模型回答。该次输入是此前保存的录音，尚未核对会话结果目录；这证明一次云端返回与播放可用，不能计作连续监听、多轮对话或摄像头问答已验证。

随后用户确认 `fresh_audio_check.sh` 的新现场录音问答验证成功，提出继续开发并消除每轮重复输入凭据。本轮新增一次性保存配置和本地唤醒事件检查；真实会话日志、具体耗时及唤醒结果仍待回收，不据此宣称识别准确率或多轮交互已验收。

## 准备

- 北京地域的 `qwen3.8-omni-flash-realtime` 调用权限。
- 同一地域、同一业务空间的 API Key 和 Workspace ID。
- Python 3.10+，可选依赖 `websocket-client>=1.8.0,<2.0.0`。
- 已验证清楚的短录音：16 kHz、PCM16、单声道 WAV。也接受此前回放用的左右相同的双声道副本；会检查两路完全相同，再取一路发送，不做增益或重采样。输入限制 0.1–30 秒。

参考：[Omni 官方最小问答示例](https://help.aliyun.com/zh/model-studio/realtime)、[客户端事件及图片限制](https://help.aliyun.com/zh/model-studio/client-events)。使用 Workspace ID 组成的 WSS 地址，程序固定连接北京地域；不使用文本接口的 `/chat/completions`。

## 在机器人上运行

如果收到已打包的 `omni_probe.pyz`，其中已带 `websocket-client==1.9.2` 和许可证文件。只需把它传到 `/home/wheeltec/evibot/scripts/`，在下方命令中把 `omni_probe.py` 换成 `omni_probe.pyz` 即可，无需另行安装依赖。该离线包保存在开发机已忽略的 `.local/audio_debug/20261124/omni-probe-release/`，不包含密钥和录音。

支持保存凭据的新版离线程序命名为 `omni_assistant.pyz`，开发机目录为 `.local/audio_debug/20261124/omni-probe-v2/`。它与旧版 `omni_probe.pyz` 可并存；以下涉及 Python 源码的命令，也可改为 `python3 "$HOME/omni_assistant.pyz" ...`。旧包不会自动读取新版配置，后续问答应使用新版程序。

把 `scripts/audio_debug/omni_probe.py` 单独传到 `/home/wheeltec/evibot/scripts/audio_debug/omni_probe.py`，即可运行，不必更新其他业务代码。若目标已有同名脚本，先保留旧文件再更新。

在机器人已登录的 SSH 终端安装依赖：

```bash
cd /home/wheeltec/evibot
python3 -m pip install --user 'websocket-client>=1.8.0,<2.0.0'
```

先用 2026-11-24 人工确认清楚的双声道副本检查输入。此命令不联网、不读取密钥、不上传文件：

```bash
audio_test_dir="$HOME/evibot/results/audio-day1/m2n-20261124_195309"
python3 scripts/audio_debug/omni_probe.py --wav "$audio_test_dir/mic_channel01_stereo.wav" --check
```

确认 `status` 为 `input_checked`，再进行一次真实调用：

```bash
python3 scripts/audio_debug/omni_probe.py --wav "$audio_test_dir/mic_channel01_stereo.wav" --play
```

尚无配置时，程序提示输入 Workspace ID 和隐藏输入 API Key，密钥仅供当前进程使用。粘贴时没有字符或星号显示属于正常行为。需要跨进程复用时，使用下面明确保存的配置命令；不要将真实密钥放入命令行参数、源码或 Git。

程序使用 Manual 模式，确认会话配置后上传录音，确认音频已提交后再请求一次回答；不自动重试。总请求超时 90 秒。输出为 24 kHz PCM16，最多保存 60 秒回答；播放使用左右相同的双声道 WAV 和 `plughw:CARD=Device,DEV=0`。

## 只配置一次，之后自动读取

在机器人上以 `wheeltec` 用户运行，不使用 sudo：

```bash
python3 "$HOME/omni_assistant.pyz" --setup
python3 "$HOME/omni_assistant.pyz" --check-config
```

`--setup` 隐藏输入并原子保存到 `~/.config/evibot/omni.json`。Linux 目录权限设为 `700`，文件权限设为 `600`；配置位于业务仓库之外，不进入 Git、录音或会话结果目录。这是操作系统权限保护，文件内容并未加密。更新配置仍使用同一命令；写入失败时保留原配置，不留下临时密钥副本。此持久保存是根据用户明确提出的复用需求新增的行为。

`--check-config` 仅检查文件权限、所有者及字段格式，不打印密钥、不调用云端，也不证明 Key 在云端仍有效。程序读取时拒绝权限过宽、非本人所有、符号链接或格式损坏的配置文件。保存配置的 CLI 仅支持 Linux/机器人，Windows 不保存真实密钥。

完整的 `DASHSCOPE_WORKSPACE_ID` / `DASHSCOPE_API_KEY` 环境变量对优先于文件；只设置其中一个会报错，避免混用两个账号或空间。其后优先使用保存的配置，均不存在时才临时提示输入。普通录音格式检查 `--check` 不读取凭据。

## 输出与验证

每次实际调用创建一个新的 `results/audio-omni/<时间-随机标识>/` 目录，保存：

- `input.wav`：上传来源文件的逐字节副本；双声道输入另记实际发送的单路 PCM 摘要。
- `reply.txt`：模型回答文字。
- `reply.wav` / `reply-stereo.wav`：模型回答音频及机器人播放用副本。
- `session.json`：输入文件哈希、转换方式、模型、业务空间、用量、耗时、回答与播放命令状态。不会保存 Authorization 头或完整上游报错。

本轮默认关闭输入语音转写，因此 `reply.txt` 是回答文字，不是用户录音的 ASR 原文。结果标记 `captured_live=false`、`purpose=qa_connectivity_test`、`inspection_evidence=false`，不会自动转成巡检证据或 `ask_human` 的已确认结果。播放命令成功也需人工确认确实听清。

验收时记录：是否收到中文回答、机器人能否清楚播放、结果目录，以及回答是否针对录音内容。已有录音只用于连通性测试；后续再录一段真实问题测试理解能力。

## 用一段全新的现场提问复核

独立辅助脚本 `scripts/audio_debug/fresh_audio_check.sh` 可传到机器人的 `/home/wheeltec/`。运行 `bash "$HOME/fresh_audio_check.sh"` 后，会检查串口占用，创建唯一的新目录，只启动隔离的 `wheeltec_m2n`，确认设备信息后请求 8 秒原始录音。看到“请现在说话”后，说“你好，请用一句话介绍一下你自己”。

脚本显式停止录音并结束自己启动的节点，只从本次唯一目录读取原始文件，检查八路帧和请求时长，提取已验证的第 1 路，并回放左右相同的副本。原始数据、服务日志、单声道提问与 `capture.json` 均保留。它不读取密钥、不调用云端，不会选择历史文件替代新录音。

听清新问题后，复制脚本最后打印的 `python3 ... --wav ...question.wav --play` 命令，再独立发起一次云端问答。新脚本优先选用已存在的 `~/omni_assistant.pyz`，否则使用旧版 `~/omni_probe.pyz`。若串口占用，先核对用户之前启动的麦克风测试程序；脚本不会停止其他进程。用户已确认首次新录音问答流程通过；新增的程序入口选择仍需部署后复核。Windows 仅做 Bash 语法和嵌入的音频转换检查。

## 下一步：只检查本地唤醒

把 `scripts/audio_debug/wake_word_check.sh` 传到机器人 `/home/wheeltec/`，运行：

```bash
bash "$HOME/wake_word_check.sh"
```

脚本检查串口占用、启动隔离的纯麦克风节点并核对设备信息，然后在 `/audio_probe/awake_flag` 上最多等待 60 秒，过滤并只接收一条 `data: 1`。监听使用 ROS2 Humble 官方支持的 `ros2 topic echo --once --filter`，类型为 `std_msgs/msg/Int8`。等待时按屏幕提示说“小微小微”；这是出厂日志提示词，若设备已更改唤醒词应使用当前实际词，不会通过这个检查修改设备配置。

本检查不加载云端客户端、不读取 Key、不请求原始音频输出、不上传音频、不自动转向。退出时只停止自己启动的进程，厂商麦克风节点由 watchdog 限制为 100 秒。结果与日志放在唯一的 `results/audio-day1/wake-.../` 目录。成功输出本地唤醒事件并生成 `result.json`；超时或失败时需回收本次 `driver.log` 与 `wake.log`。

2026-11-24 用户贴回完整日志，确认收到 `data: 1`，本次结果目录为 `/home/wheeltec/evibot/results/audio-day1/wake-20261124_214847-tBWLBe`。随后用户确认[唤醒后问答组合流程](wake_assistant.md)也验证通过。长期准确率、延迟分布、常驻服务与照片主动询问仍需后续验收。

## 后续交互需求（2026-11-24 确认，尚未实现）

两个触发入口汇合到同一会话管理层：

1. **人主动唤醒**：本地唤醒词检测 → 打开有时限的语音交互窗口 → 回答 → 超时或结束后关闭云端会话。麦克风/阵列要保持本地待机才能识别唤醒词，本地监听本身不产生云端音频输入 Token。待机时不向百炼持续上传音频；云端 VAD 负责已激活会话的轮次检测，不能代替本地唤醒开关。已收到一次实机本地唤醒事件，唤醒准确率与重复触发仍需继续测试，暂不修改设备唤醒词。
2. **机器人主动询问**：视觉或任务层提供照片、拍摄时间、巡检项及待核实问题，经触发规则决定是否发问；可让多模态模型辅助生成简短问题。语音层播报后开启有时限的应答窗口，用户无需先说唤醒词。把照片引用、实际播报问题、用户回答录音和后续转写关联留档。超时无人回答保持未确认，并使用次数预算/冷却避免重复打扰和重复调用。

唤醒词与系统提示词分开配置：前者由本地设备/检测器触发，后者约束模型角色、提问方式、简洁程度和不确定性表达。具体待机功耗、唤醒准确率、会话窗口、摄像头触发规则和费用需要后续实测。当前单轮文件问答工具不会自行实现上述会话逻辑。

## 后续添加一张图片

在同一次录音请求中可追加 `--image /绝对路径/snapshot.jpg`。脚本先发送音频，再发送图片，最后一起提交。它不会自行采集摄像头画面；图片由视觉模块或人工提供，输入副本及哈希会一并留档。

官方 Realtime 事件当前只接受 JPEG，Base64 后不超过 256 KiB，建议原图不超过 190 KB、分辨率 480p/720p，最高不超过 1080p。脚本检查 JPEG 文件头/尾和字节大小；图像解码、分辨率与场景对应关系仍需调用方确认。尚未进行真实图片问答测试。

## 错误代码

| 代码 | 下一步 |
|---|---|
| `input_unreadable` | 核对录音绝对路径，检查是否已传到该机器。 |
| `input_requires_16khz_pcm16_wav` | 提供符合格式的 WAV；原始 8 路 PCM 要先按已验证布局转换。 |
| `stereo_requires_identical_left_right` | 改用原始单声道文件，或已验证左右相同的回放副本。 |
| `workspace_id_invalid` | 只输入业务空间 ID，不是完整 URL、APP ID 或业务空间名称。 |
| `install_websocket_client` | 在执行该脚本的 Python 环境中安装依赖。 |
| `authentication_failed` / `permission_denied` | 核对北京地域、Key 归属业务空间和模型权限。 |
| `server_error_check_model_permission_and_workspace` | 核对模型权限、空间与账户状态；不会回显上游敏感详情。 |
| `request_timeout` / `connection_or_protocol_failed` | 检查机器人访问百炼的网络；保持 TLS 证书验证开启。 |
| `response_not_completed` / `response_missing_text_or_audio` | 本轮未获得完整回答，不计为成功。 |

本地验证使用模拟 WebSocket 检查事件顺序、错误处理、超时、音频完整性和文件留档；不代表已验证真实云端服务。后续实测通过后再单独记录结果。
