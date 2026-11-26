# 音频调试工具统一入口

本目录保存纯音频联调代码，核心库仍位于 `src/robotclaw/`，原始录音和密钥不放在这里。厂商 `wheeltec_ros2` 源码不由这些工具覆盖。

| 文件 | 用途 |
| --- | --- |
| `omni_probe.py` | 单次云端语音问答、可选 JPEG、一次性凭据配置 |
| `wake_assistant.py` | 本地唤醒后采集新录音、请求一次回答并返回待机 |
| `mic_bridge.py` | 唤醒、录音服务及播放共用的纯麦克风 ROS 适配，延迟导入 ROS |
| `fresh_audio_check.sh` | 新现场录音与回放，打印后续问答命令 |
| `wake_word_check.sh` | 仅检查本地 `awake_flag=1` |
| `start_wake_assistant.sh` | 独立、隔离且有界的唤醒问答联调入口 |
| `install_voice_service.py` | 预览/安装用户后台服务，拒绝覆盖冲突文件，不隐式启动或启用开机自启 |
| `camera_only.launch.py` | 独立 Astra 相机组件，复用安装参数并运行时开启 D2C，不启动底盘 |
| `camera_snapshot.py` | 保存请求后新发布的单张 RGB/JPEG、时间和摘要，不调用云端 |
| `start_camera_check.sh` | 临时启动纯相机、拍一张照片并关闭自建相机进程组 |
| `vision_capture.py` | 本轮新照片子进程、时间/路径/摘要核对，隔离相机与音频 Python 依赖 |
| `start_vision_assistant.sh` | 暂停旧后台语音后使用的静态照片+语音前台联调入口 |
| `camera_tool.py` | 唯一拍照工具定义及完整工具请求的本地校验 |
| `start_tool_assistant.sh` | Qwen 原生按需拍照工具联调，普通问题可以直接回答 |
| `organize_robot_files.py` | 预览/迁移机器人家目录中已知音频调试文件 |
| `build_release.py` | 从源码与本地依赖生成离线 `.pyz`，拒绝覆盖历史包 |
| `prepare_mic_stream.py` | 保存厂商原文件并生成独立纯麦克风编译目录 |
| `endpoint_probe.py` | 已保存八路 PCM 的本地停录策略回放 |
| `live_endpoint_check.py` | 实时帧、提前停止、完整性和回放检查，无云端请求 |
| `start_endpoint_check.sh` | 独立编译并运行一次本地停录检查 |
| `setup_local_vad.sh` | 从随包 ARM64 离线依赖安装本地 VAD 独立 runtime |

开发工作区的样本、分析、依赖和历史离线包已集中到 `.local/audio_debug/20261124/`，这些内容不提交 Git。机器人录音继续保留在 `~/evibot/results/audio-day1/`，云端单次结果在 `results/audio-omni/`，以保护今天已经留存的证据路径。

## 机器人文件归档

独立 SSH 不能复用用户的 MobaXterm 密码会话；2026-11-24 晚的只读连接尝试未通过独立认证，因此机器人上的文件**尚未实际迁移**。无需今晚继续操作。明天在已登录的终端，上传这个独立脚本或更新本分支后执行：

```bash
python3 scripts/audio_debug/organize_robot_files.py
python3 scripts/audio_debug/organize_robot_files.py --apply
```

第一条仅预览。执行迁移时只处理显式列出的音频文件，集中到 `~/evibot/audio_debug/`；目标已有同名文件则在开始前停止，不覆盖。保留原始字节、摘要与迁移日志，并为三个历史 `.pyz` 保留家目录兼容链接，旧启动脚本仍可找到它们。不会移动凭据、照片、录音或厂商工作空间。

整理后优先从统一目录启动：

```bash
bash "$HOME/evibot/audio_debug/start_wake_assistant.sh"
```

11 月 24 日的联调版为定长录音、最多 3 轮、待机 60 秒；手机式长期待机、动态结束录音和播报打断已经登记，当前尚未实现。

11 月 25 日源码增加了 `session.json` 中的 `timing_schema` 和 `timings_ms`。成功或失败的阶段均用单调时钟计时，覆盖 `capture_and_import`、`cloud_request`、`reply_files`、`playback_command` 和 `wake_to_finished`；失败阶段另记 `failed_phase`。`wake_to_finished` 从控制器接到本地唤醒后开始，排除空闲等待。

采集计时包含提示音、录音等待和文件转换；云端请求计时包含上传、模型处理与完整回答接收；播放计时是播放命令及尾部等待。它们不能分别当作“说完至回答延迟”“首音频延迟”或实际声学起播时间。新增计时尚需部署新包后采集，昨天的历史包和日志不自动具有这些字段。交付倒排与今晚任务见[12 月 3 日晚安排](../../docs/delivery_plan_20261125.md)。

## 从源码重建离线包

11 月 25 日新增的实时 PCM/提前停录验证与现场操作见[本地停录检查](../../docs/audio_endpoint_check.md)。该入口待车端构建与听音验证，当前使用能量门限基线；训练过的本地语音 VAD、唤醒问答接入、长期常驻仍未验收。新包可用 `--prepare-mic-stream`、`--endpoint-check`、`--live-endpoint-check` 进入各工具，历史默认唤醒入口保持定长行为。

在业务仓库根目录，先把 `requirements-omni.txt` 的依赖安装到一个独立本地目录，再明确指定输出路径：

```bash
python3 -m pip install --target /实际本地依赖目录 -r requirements-omni.txt
python3 scripts/audio_debug/build_release.py --deps /实际本地依赖目录 --output /新的输出目录/omni_wake_assistant.pyz
```

打包器不联网、不读取配置，带入依赖许可证、记录源码和程序摘要，并检查 Python 3.10 语法。历史已验收包独立保留；重建成功仅表示打包与离线检查完成。

11 月 25 日后续已完成 `start_wake_assistant.sh overlay目录 VAD资源目录` 的动态录音模式；共用单次 VAD 检查的实时帧、停止与完整性检查，每轮重置检测状态，复用加载的模型。单次 VAD 现场体验及两次问答加一次无语音不调用云端的组合均已通过。前台连续待机、后台服务和开机启动尚未实现，见[收工总结](../../docs/audio_progress_20261125.md)。

11 月 26 日源码增加 `start_wake_assistant.sh --continuous overlay目录 VAD资源目录`：前台连续本地待机、限定错误恢复及关停清理，443 项本地测试通过，真机验证待回收。后台服务与开机启动仍未部署；见[连续待机说明](../../docs/continuous_voice.md)。

后续 V6 现场确认四轮回答、246.82 秒空闲后唤醒、Ctrl+C 停止与串口释放通过。V7 准备了用户后台服务安装器、服务停止顺序与每轮时钟/能力上下文；后台运行、SSH 断开和开机自启仍未验收。更新包操作见[连续待机说明](../../docs/continuous_voice.md)。

后续 V7 修复 WorkingDirectory 后已完成一次后台唤醒问答，用户还确认单张相机照片正常。V8 静态同轮照片问答的操作与验收见[新照片与语音联调](../../docs/voice_vision_check.md)；主动询问、输入转写与业务报告仍在后续步骤。

V8 固定每轮拍照的现场识图已通过。V9 改为模型原生 Function Calling 选择 take_photo，参见[按需工具调用](../../docs/on_demand_camera_tools.md)。巡检主动询问另留[队长接入契约](../../docs/inspection_voice_interface.md)，执行器尚未接通。
