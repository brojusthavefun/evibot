# V11 用户服务与开机自启

2026-11-27：用户实机已完成 V11 原生 IPC 自检、跨终端主动询问 answered/needs_help、同一控制器的静音分支和唤醒普通问答。Ctrl+C 后 fuser 未列出串口占用；Linger=yes，旧 evibot-voice 为 inactive/disabled。下面只为这份已验证程序增加启动与服务部署，**不替换其 pyz、麦克风程序或 VAD 模型**。

**最新状态：重启后完整应答未通过。** 用户先笼统回复“可以都验证过了”，后澄清重启后首次只有提示音、之后完全无提示。两个 boot 日志显示无 PCM、空缓冲保存失败、服务退出 2；当前 failed。新后台在重启前的一轮问答通过，但不能据此认定重启后已可用。故障和明日接续见[11/28 交接](audio_resume_20261128.md)。下面是已部署步骤，不能当作修复步骤重复执行。

## 安装和首次后台验证

把 `voice-autostart-v11.zip` 上传至 `/home/wheeltec/evibot/audio_debug/`。前台 V11 已正常退出，旧服务已停止后执行：

```bash
cd "$HOME/evibot/audio_debug"
unzip -n voice-autostart-v11.zip
python3 voice-autostart-v11/install_unified_voice_service.py --apply
```

安装器先核对现场版本的六个关键文件、overlay 与 VAD 资源，使用机器人原生 systemd-analyze 验证服务语法。仅替换已停止的用户服务文件；原内容、启用状态和摘要保存在 `~/.config/evibot/service-backups/` 的私有独立目录。API Key 不进入服务文件或备份记录，继续读取已有 `~/.config/evibot/omni.json`。安装器不启动、不 enable。

安装成功后明确启用并启动，再等待真实 IPC 接口就绪：

```bash
systemctl --user enable --now evibot-voice
python3 "$HOME/evibot/audio_debug/voice-autostart-v11/wait_voice_ready.py"
```

也可以在解压后使用一个明确执行“安装、启用、启动、等待就绪”的脚本，任一步失败即停止，不继续启用旧配置：

```bash
bash "$HOME/evibot/audio_debug/voice-autostart-v11/enable_voice_service.sh"
```

已确认 Linger=yes，无需再次执行 sudo loginctl。后台使用专用服务入口，避免前台 start_voice_controller.sh 的 is-active 检查把服务自身误判为已有实例。

看到“V11 后台接口已就绪”后，直接“小微小微”问一个普通问题，再用队长同样的本机接口提交一个询问：

```bash
bash "$HOME/evibot/audio_debug/voice-controller-v11/ask_inspection.sh"
```

本步骤只证明当前登录状态下后台可用，不能计为退出 SSH 或冷启动通过。查看日志：

```bash
journalctl --user -u evibot-voice -n 35 --no-pager
```

## 启动行为

- 运行固定路径 `/bin/bash` 和系统 Python，显式加载 ROS/工作空间的原 V11 启动逻辑，不依赖 .bashrc、桌面登录或手动导出变量。
- 启动前核对已验收 V11 文件摘要；等待两个麦克风串口、按名称定位的 USB 扬声器、Astra 别名最多 90 秒。设备未出现时以临时错误退出，由服务稍后重试；配置不符或设备被别的程序占用时明确失败，避免抢设备。
- 就绪后做本机 IPC 自检，再进入原 V11 本地待机。启动与空闲均不请求云端，不要求网络先于服务启动。问题固定播报、唤醒和 VAD 离线；ASR/Omni 问答仍需联网。
- 只启动纯麦克风及 V11 原相机逻辑，不拉起底盘、导航或巡检任务。相机归属沿用 V11：已有占用时复用域 0 图像，空闲时启动纯相机；队长巡检入口须复用该既有相机，联合启动仍需现场验证。
- 沿用用户服务的进程组清理、设备锁和按请求取消。服务停止后不重放旧轮或旧询问。Key 配置和校验失败不自动反复重试。

服务依赖 `voice-controller-v11/`、`voice-autostart-v11/`、已编译的 `mic-stream-20261125_225923-R3HJJA/overlay/` 和 `vad-test-v4/`。本轮不移动这些已验证目录；整理历史包时须保留它们，移动资源后需重新安装服务。

## 退出 SSH 与冷启动验收

1. 首次后台问答与本机询问通过后，关闭全部 SSH 会话，直接在机器人旁说“小微小微”并提问；重新登录后回收日志和状态。
2. 再由用户现场安排一次机器人重新开机。先不登录 SSH、不打开终端、不输入启动命令，直接唤醒，测试普通问题和一个视觉问题。
3. 之后重新登录，检查服务是否 enabled/active、IPC 状态，以及一次队长接口询问、服务停止和串口释放。真实 item_id/照片关联仍由队长静态项单独验收。

当前尚未执行新服务部署、自启 enable、断开 SSH 或重启。这些检查需要实际结果，不能由本地测试数或 is-active 一项代替。

## 停止、禁用与恢复

仅停止（本次开机不再运行，下一次开机仍可按 enabled 配置启动）：

```bash
systemctl --user stop evibot-voice
```

禁用自启并停止：

```bash
systemctl --user disable --now evibot-voice
```

恢复安装前服务文件及原启用状态（本次已核对原状态为 disabled）：

```bash
python3 "$HOME/evibot/audio_debug/voice-autostart-v11/restore_unified_voice_service.py" --apply
```

恢复器先校验当前服务仍为本次安装内容、备份摘要未变化，再停止并恢复；用户后来手改过的文件不会被覆盖。旧程序不自动启动；如需恢复旧后台功能，再明确运行 `systemctl --user start evibot-voice`。备份文件保留，linger 的既有设置保持原状。
