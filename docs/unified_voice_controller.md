# 统一语音控制器 V11

2026-11-27：V9 按需工具由用户确认通过，V10.1 的“不需要”“我需要帮助”“我不知道”和两次静音均有新轮实机结果。V11 将这两套能力接到同一个麦克风控制器，原生 Linux IPC 与跨终端询问后继续唤醒问答已通过实机测试。

**收工状态：服务已部署并能随开机启动，但重启后完整应答失败。** 两个 boot 的首次采集均有开始确认却无 PCM，空缓冲保存失败后服务退出 2；后续唤醒因此无反应。重启前后台一轮问答通过，不能代替重启后的验收。明天从[故障接续记录](audio_resume_20261128.md)继续，今天未部署修复。新视觉问题、busy/取消与真实巡检场景关联仍待补验；部署与恢复说明见[用户服务文档](voice_autostart_v11.md)。

## 运行和所有权

纯麦克风 C++ 节点和实时 PCM 仍只有一份，VAD 模型只加载一份。空闲时接收本地“小微小微”或队长询问；一旦一个请求获得所有权，另一类请求不抢设备。正在录音、请求云端或播报时，巡检调用返回 busy，不排队、不在旧轮结束后偷偷重播。询问期间的唤醒词不积压到下一轮。

统一启动器在打开串口前持有当前用户运行目录中的 flock 锁，防止两次同时启动都通过 fuser 检查；进程释放后锁自动释放。已有不使用该锁的历史程序仍通过串口占用检查拒绝，测试前须正常退出旧版。

队长通过 `LocalVoiceInquiryPort` 提交已有 `InspectionVoiceRequest`，无需导入 ROS、初始化音频或复制调试脚本。IPC 线程只校验、提交和取消，真正的播报/录音仍在唯一音频工作线程执行。客户端超时或断开取消对应请求；取消正在处理的请求后，必须等原工作线程清理完才重新空闲。

接口使用同机同用户 Linux abstract Unix socket，双方均校验 SO_PEERCRED 用户 ID；不开放 TCP/HTTP 端口，不传递 API Key。进程退出时 socket 随内核引用释放，不遗留待重播的请求文件。单次消息限 32 KiB，最多 4 个处理连接，近期 512 个已接收 request_id 不重复执行；调用端仍须每次生成唯一 ID，不自动重试。依据：[Python socket 文档](https://docs.python.org/3.10/library/socket.html)、[Linux unix(7)](https://man7.org/linux/man-pages/man7/unix.7.html)。

## 现场先做前台联调

上传 `voice-controller-v11.zip` 到 `/home/wheeltec/evibot/audio_debug/`。退出之前的前台 V9/V10，并停止旧后台语音。第一个已登录终端：

```bash
cd "$HOME/evibot/audio_debug"
unzip -n voice-controller-v11.zip
systemctl --user stop evibot-voice
bash voice-controller-v11/start_voice_controller.sh
```

启动前会自动执行本机 IPC 自检：用单独地址和明确模拟结果验证真实绑定、用户身份校验及收发，不开麦克风、不调用模型。自检成功不代替真实询问验收。然后启动控制器，看到“队长主动询问接口已就绪”后保持此终端运行。

第二个已登录终端，用队长同样的调用路径提交一个手动问题：

```bash
bash "$HOME/evibot/audio_debug/voice-controller-v11/ask_inspection.sh"
```

无需唤醒，听完问题和提示音后说“我需要帮助”。第二终端应得到 request_id 匹配的 answered/needs_help 和录音记录；第一终端应返回持续待机。随后说“小微小微”问一个普通问题和一个视觉问题，验证 IPC 询问与 V9 问答在同一个进程先后工作。再在问答忙碌时从第二终端调用，预期 busy，无额外播报/录音。

状态与取消：

```bash
bash "$HOME/evibot/audio_debug/voice-controller-v11/ask_inspection.sh" --status
bash "$HOME/evibot/audio_debug/voice-controller-v11/ask_inspection.sh" --cancel 实际请求ID
```

客户端 Ctrl+C 会关闭本次连接，服务端取消对应询问；服务端 Ctrl+C 会先清理本次录音，再关闭接口和自己启动的驱动。不会停止队长已启动的相机。原 V10.1 单项测试及历史包保留，失败时可退出 V11 后回到原路径。

## 相机共享

普通问题仍不抓拍或上传照片。相机空闲时，V11 可启动已验证的纯相机入口；若 `/dev/astra_s` 已被占用，则复用域 0 `/camera/color/image_raw`，不启动第二个 USB 驱动，不杀已有进程。占用本身不能证明图像可用，工具真正调用时仍检查新帧、时间和摘要；没有有效图像就明确失败，安全停录后回到待机，不重发原录音。生产部署时应由队长统一启动相机并提供这一话题。

## 队长接入

在 RobotClaw 音频适配层使用以下代码，`request` 应来自真实巡检项及已有照片记录：

```python
from src.robotclaw.voice_inquiry_ipc import LocalVoiceInquiryPort

port = LocalVoiceInquiryPort()  # 同一机器人、同一 wheeltec 用户；ROS 域无需相同
# 由工作线程调用，不阻塞 ROS executor 或停止接口：
# result = port.inquire(request)
# result.validate_for(request)
```

接口、照片和问题构造见 [v1 契约](inspection_voice_interface.md)。也可以把完整请求 JSON 交给 CLI：`ask_inspection.sh --request /绝对路径/request.json`。手动默认 item_id 为 manual-controller-check，不冒充真实 T4。照片只关联原引用并验证摘要，不替队长生成场景或运动。

现有 `Ros2RobotClaw.ask_human(question, timeout_s=5)` 的老适配器缺少 request_id/item_id/scene，且要求浮点置信度，**不能直接把新接口的 null 置信度硬填为高分**。本次未修改队长 Agent、融合规则或导航；由队长适配层明确传入请求并按业务处理 unknown/no_response。固定问题暂时仅支持“您好，请问需要帮助吗？”，其他文本必须增加对应缓存，不能偷偷换题。

## 验收边界

- 本地检查覆盖真实序列化通道、所有权竞争、忙碌、匹配取消、超时和旧请求不重播；Windows 测试使用 socketpair，机器人端自检才能确认 Linux abstract socket 与真实 SO_PEERCRED。
- 前台组合与重启前后台问答通过；新服务已安装并启用，重启后采集故障尚未修复，完整开机应答验收未通过。
- ASR 仍用云端；只有唤醒、问题缓存和 VAD 离线。最小离线回答识别和整机 G3/G4/G5 仍需各自验收。
- 所有询问返回 inspection_evidence=false，declined_help 不自动升级为场景安全。
