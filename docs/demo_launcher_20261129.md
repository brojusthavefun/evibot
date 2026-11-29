# 演示统一入口与云语音生命周期（2026-11-29）

基于队长车端 `407b875`，直接启动既有 `scripts/evibot_control_server.py`；不替换控制器、融合或导航。新增入口只负责进程所有权和收尾，没有 `/api/start` 或自动巡检行为。开机自启不在本轮验收范围。

## 默认模拟演示

在完整业务源码根目录执行：

```bash
python3 scripts/start_demo.py
```

打开输出的 `http://127.0.0.1:8088/?demo_mode=simulated`。默认使用队长 `--fake` 后端，完全不查询或启动真实语音/音频设备。URL 中的 demo_mode 是启动器声明，不代表现场验证；没有该参数的页面不得自行推断来源。启动后仅待命，只有用户点击开始才调用队长控制接口。

测试/浏览器验收可选择独立端口与结果目录：

```bash
python3 scripts/start_demo.py --port 18088 --runtime-dir results/demo-test -- --output-dir results/demo-test-runs
```

## 真机联网演示

答辩用单一入口（仅在现场明确运行，不由测试自动执行）：

```bash
bash scripts/start_demo_robot.sh
```

它显式 source ROS 与工作空间环境，再用下面已核实路径 exec 真实模式。队长模型/类别参数原样跟在 `--` 后，例如 `bash scripts/start_demo_robot.sh -- --model-path 实际模型路径 --class-names 实际类别列表`；不猜测模型路径。`EVIBOT_DEMO_ROS_SETUP`、`EVIBOT_DEMO_WS_SETUP`、`EVIBOT_DEMO_PYTHON`、`EVIBOT_DEMO_VOICE_ENTRY/RELEASE/OVERLAY/ASSETS` 支持现场覆盖相应路径。脚本的 `"$@"` 完整保留含空格的参数。

先由队长按原流程准备 ROS、相机/Nav2 等现有运行栈，并加载环境；本入口不会启动厂商 base.launch.py、跟随、motion_control 或第二套相机驱动。下面只使控制后台与语音待命，不发运动目标：

```bash
source /opt/ros/humble/setup.bash
source /home/wheeltec/wheeltec_ros2/install/setup.bash
cd /home/wheeltec/evibot
python3 scripts/start_demo.py --real \
  --voice-entry /home/wheeltec/evibot/audio_debug/voice-autostart-v11/start_voice_service.sh \
  --voice-release /home/wheeltec/evibot/audio_debug/voice-controller-v11 \
  --voice-overlay /home/wheeltec/evibot/audio_debug/mic-stream-20261125_225923-R3HJJA/overlay \
  --voice-assets /home/wheeltec/evibot/audio_debug/vad-test-v4
```

上述四个路径已由同轮只读核对实际存在，但入口不把“路径存在”当作版本或音频验收。队长已验证的 `--model-path`、`--class-names`、`--item-id`、`--strategy` 等控制器参数通过最后的 `--` 原样传入，不能省略必需模型/清单配置来绕过预检。host/port/fake/voice-port 由启动器唯一管理，禁止尾部参数覆盖。

真机模式明确配置既有 `--voice-port local_ipc`。若同用户已有 IPC 或系统语音服务 active/activating，则复用、不另开麦克风，退出也不停止该服务；仅 active 而 IPC 不可用时仍显示未就绪，不据此重启。若没有既有语音且配置完整，调用原 `start_voice_service.sh` 启动一个自有进程组。配置缺失/路径错误/子进程失败时保留控制 UI，语音单独报告失败，不自动重试旧录音。

`--real` 仅支持机器人 Linux。云 ASR/回答需要联网；`/api/health.voice_ready` 仅表示 IPC 可用。它不证明 PCM 恢复、云请求成功或 G5 离线通过。本轮未启动真实音频程序或调用云端。

## 所有权、停止与证据

- 同一 `runtime-dir` 的启动器用内核文件锁排斥；锁持有到清理完成。已有控制端口则拒绝启动，绝不接管既有后端或向其发送停止。
- 新后端必须存活，且自己的私有日志出现成功绑定监听端口的标记，才可查询其健康和发退出停止；不能借别人的健康响应冒充启动成功。
- Ctrl+C/SIGTERM 先向自有后端提交 `/api/stop`，轮询 `state=stopped` 且 `stop_latched=true`，再退出自有后端和语音进程组。POSIX 包括组长已退出后的自有子孙进程；已有外部语音服务不在清理范围。
- 这里只确认控制器停止状态，**不称为实测物理停车**。停止请求失败或未确认会留错误、返回非零；后续仍需现场按既有安全流程核查。
- 每次产生新的 `results/demo-runtime/<时间>-<随机值>/`：`runtime.json` 保存模式、owned/reused、IPC/后端状态、退出码和停止结果，`backend.log`/`voice.log` 保存各自输出。配置与 runtime 不保存 API Key；不打印服务 Environment 内容。
- URL 模式标记、`runtime.json` 和 UI 来源展示是审计信息，不能将模拟结果记为真实巡检证据。

## 本地验证与交付边界

`tests/test_demo_launcher.py` 覆盖默认 fake 零硬件查询、重复锁、端口冲突、未确认自有绑定不查询其他 API、复用语音、语音配置失败但 UI 可用、控制器状态停止确认、清理顺序和失败退出码。还启动实际队长 fake 后端子进程，确认初始 idle/无 active_run、停止锁存及进程退出。

开发机结果：14 passed、1 skipped（Windows 不执行 POSIX 进程组专用测试），3.23 秒。POSIX 组行为须主代理在机器人/Linux 再验；本地结果不替代真人录音、云请求或物理停车测试。主代理仍须独立验收。
