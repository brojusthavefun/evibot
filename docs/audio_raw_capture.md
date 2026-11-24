# 六麦串口采集、声道提取与机器人回放

2026-11-24 实机验证：厂商第二串口能够采集原始数据；提取第 1 路后，现场人员确认电脑和机器人扬声器均能清楚播放。原 USB 声卡单声道仍近乎静音，不能把本次结果记作 USB 输入故障已修复。

## 已验证的范围

- 设备回复：`UART_REAL, circle6:1.9.6.f8ef651@master engine:circle6.1004`。
- 录音服务：厂商 `wheeltec_m2n` 的 `get_audio_data`，控制口 `/dev/wheeltec_mic`，数据口 `/dev/wheeltec_mic_virtual`。
- 5 秒请求得到 1,294,336 字节无文件头数据。按 16 kHz、PCM16 小端、8 路交错排列解码，得到 80,896 帧，即 5.056 秒。
- 前 6 个声道槽有明显信号，RMS 约 1246–1351；后两个约 1.3，其用途尚未核对。编号不是实体麦克风方向，物理映射未标定。
- 第 1 路已人工确认是本人声音、语速正常、整段可听清；其左右声道复制副本也通过机器人 `Device` 扬声器回放。第 2–6 路尚未逐路听音验收，独立重复录制也仍需验证。
- 只提取样本和复制声道，没有增益、重采样、降噪或滤波。

原始样本位置：

`/home/wheeltec/evibot/results/audio-day1/m2n-20261124_195309/origin_20261124_195340.pcm`

样本 SHA256：`74284ccb706a6b9dc2f1658189b89ec6a871fcb65a5e44b29a899545db936421`。

音频和原始日志留在本地/设备结果目录，不随源码提交。

## 1. 启动独立麦克风节点

以下命令要求当前分支的脚本已部署到机器人。先核对业务仓库改动和版本，再按文件或分支更新，不覆盖厂商工作空间。

终端 A：

```bash
cd /home/wheeltec/evibot
bash scripts/mic_array_node.sh
```

脚本检查两个串口是否可读写、是否被占用，创建唯一输出目录，只启动已安装的 `wheeltec_m2n`。它使用 ROS 域 77、localhost 和 `/audio_probe` 命名空间，不启动厂商 base、voice_control、导航、跟随或 motion_control。节点 15 分钟后退出，可按 Ctrl+C 停止。

脚本打印的目录保存本次 `driver.log` 和新录音。保留终端 A，终端 B 负责服务调用。

## 2. 采集新的原始音频

终端 B 执行，看到提示后持续说话直至结束：

```bash
source /opt/ros/humble/setup.bash
source /home/wheeltec/wheeltec_ros2/install/setup.bash
printf '请持续说话，直到提示采集结束。\n'
ROS_DOMAIN_ID=77 ROS_LOCALHOST_ONLY=1 timeout 15s ros2 service call /audio_probe/get_audio_data wheeltec_mic_msg/srv/GetAudioData '{mode: 1, duration_sec: 5}'
sleep 7
ROS_DOMAIN_ID=77 ROS_LOCALHOST_ONLY=1 timeout 15s ros2 service call /audio_probe/get_audio_data wheeltec_mic_msg/srv/GetAudioData '{mode: 0, duration_sec: 0}'
printf '采集结束。\n'
```

读取终端 A 的“音频保存成功”路径，确认文件位于**本次新建目录**。服务 success 不能代替文件和听音检查。厂商代码保存后清零字节计数，所以停止回复 `file_size=0` 不等于实际文件为空。

自动停止检查依赖音频包到达，故上面的显式 mode=0 停止仍保留。停止请求完成后再结束节点。已观察到厂商停止确认日志可能提前引用上一条请求 ID，本次未修改该实现；保留日志，并结合实际文件验收。

## 3. 导入并生成两种 WAV

在业务目录运行，替换为本轮实际 PCM 路径：

```bash
python3 scripts/audio_day1.py import-raw '/实际目录/origin_时间.pcm' --channel 1 --expected-seconds 5
```

这条命令不联网、不加载 ROS、不启动节点，也不播放声音。它只适用于上述已验证的 circle6 八路格式，不自动猜测任意 PCM 的编码或声道数。

每次创建唯一会话目录，包含：

| 文件 | 用途 |
| --- | --- |
| `source.pcm` | 原始字节归档，保留 SHA256；输入文件不修改 |
| `audio.wav` | 所选声道槽，16 kHz / 单声道 / PCM16，供后续模型输入 |
| `playback.wav` | 同一信号复制到左右声道，供机器人回放 |
| `session.json` | 来源、布局、声道选择、时长、质量、摘要和错误记录 |

`--channel` 可选 1–6，默认使用已人工确认的第 1 路。工具限制单段不超过 30 秒，并检查完整原始帧；传入 `--expected-seconds` 时容许 0.25 秒采集尾部偏差，不静默剪掉内容。

输出 `converted` 只表示转换完成，不证明有人回答。`captured_live: false` 表明这是文件导入，导入时间不作为采集时间；不能把旧文件当作当前问答的新回应。

## 4. 回放和后续模型调用

使用 JSON 返回的实际路径：

```bash
python3 scripts/audio_day1.py play '/实际会话目录/playback.wav'
```

现场确认整段是否清楚。只需重新播放已保存样本时，麦克风节点可以关闭。

模型联调使用 `audio.wav` 单声道版本。已配置现有 Qwen-ASR 客户端时，可执行：

```bash
python3 scripts/audio_day1.py transcribe --wav '/实际会话目录/audio.wav'
```

该命令会上传音频并调用云端服务。完整语音大模型问答、语音回答生成和语义判定仍是后续接入，不能由本次录放音成功推定完成。

当前 `record` / `listen` 命令仍走原 ALSA 输入，尚未改成串口自动采集。使用本机已验证路径时按“厂商采集 → import-raw → play / 模型输入”执行。

## 验证边界

`src/robotclaw/raw_audio.py` 仅使用 Python 标准库。离线测试验证声道提取、符号/幅度保留、双声道一致性、原始文件与审计、错误及覆盖保护；设备实际采集仍由机器人上的厂商节点完成。

2026-11-24 本地验证：新增原始转换测试 22 项，同步主线 `7cba06e` 后全量回归 **315 passed**。新命令实际导入上述真实 PCM 后，`audio.wav` 和 `playback.wav` 均与人工试听通过的样本逐字节一致；原始文件未修改，Bash 启动脚本语法检查通过。新命令和启动脚本尚未部署到机器人，不将本地验证计作它们的真机执行成功。

启动脚本封装了本次实机成功的命令并增加串口检查，脚本本身需部署后再做一次新会话验证。Windows 不运行 ROS 构建或硬件测试。
