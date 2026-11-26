# 连续本地待机与用户后台服务

2026-11-26 在昨日已验证的唤醒/VAD/Omni 组合上增加显式 `--continuous` 模式。启动后一直在当前终端等待本地唤醒，不因 60 秒空闲或 3 次唤醒退出。VAD 模型只加载一次，各轮清空检测状态；每次唤醒仍对应一个独立问题，没有跨轮对话历史。

## 当前行为

- 空闲只监听本地 `awake_flag`，不创建百炼连接、不上传音频。硬件仍需本地监听唤醒词，并非把麦克风断电。
- 一次 volatile 唤醒订阅跨越整个空闲期，避免周期性销毁/重建形成监听空隙。每 5 秒检查驱动 PID、唤醒发布者和录音服务的本地状态。
- 唤醒后采集本轮新录音，本地 VAD 停止并核对实时流与文件摘要，再向 Omni 请求一次回答。无语音时跳过云端，返回待机。
- 已知暂时性云端错误（请求超时、连接关闭/失败、限流）保留本轮记录并返回本地待机。下一次必须有新唤醒、新录音，绝不重发旧问题。失败请求可能已到服务端，不能把未拿到回答理解为未计费。
- 回答已接收但播放命令失败时保存回答并返回待机，不自动重播或再请求模型。
- 认证/权限/配置问题、录音和数据完整性问题、模型推理错误以及驱动丢失仍会退出并留档。当前没有自动重启麦克风驱动；后台监督恢复另行验收。
- 忙碌期间不监听或排队新唤醒，播报完成后再重新待机。播报打断尚未实现。

有界联调仍保留：不传 `--continuous` 时维持最多 3 轮/每轮 60 秒的原行为。

## 启动

新更新包只含程序和启动脚本，复用昨日的纯麦克风 overlay、模型、独立运行时和已保存 API 配置：

```bash
cd "$HOME/evibot/audio_debug"
unzip -n wake-standby-v6.zip
bash wake-standby-v6/start_wake_assistant.sh --continuous \
  "$HOME/evibot/audio_debug/mic-stream-20261125_225923-R3HJJA/overlay" \
  "$HOME/evibot/audio_debug/vad-test-v4"
```

连续模式要求两个资源目录和本地 VAD，不允许退回能量基线。看到“持续本地待机”后再说“小微小微”，听到短音后提问。该模式没有旧版 900 秒驱动 watchdog；退出依靠主动取消、错误退出和健康检查。

## 停止与进程归属

按 Ctrl+C 停止。Python 在连续模式中先中断当前采集/网络调用并清理 ROS 客户端。启动脚本再用短时本地请求停止原始音频输出，关闭自己创建的驱动；必要时对该驱动 PID 做有界信号升级，不按进程名批量杀其他节点。关停日志是本次目录下的 `shutdown-stop.log`。

驱动直接使用已编译的纯麦克风可执行文件，在独立会话中运行；脚本明确关闭 job control，保存其 PID。该安排使终端取消时可先完成录音停止，再关闭驱动。相关进程语义依据 [util-linux setsid 文档](https://github.com/util-linux/util-linux/blob/master/sys-utils/setsid.1.adoc)。Linux 上的取消清理仍须现场核对。

以上 V6 为前台连续模式。它已通过下述现场用例；后台运行使用后文 V7 用户服务，二者不可同时占用串口。

## 本轮现场用例

1. 进入待机后闲置至少 75 秒，再唤醒提问；确认没有空闲退出。
2. 完成至少 4 次唤醒；可用两次提问加两次唤醒后静音，静音轮不请求云端，第四轮后仍待机。
3. 按 Ctrl+C 退出，运行 `fuser -v /dev/wheeltec_mic /dev/wheeltec_mic_virtual` 核对串口是否释放，保留关停日志。
4. 网络失败恢复用例单独安排：不要为了测试中断当前 SSH 链路。软件模拟已覆盖故障后等待新唤醒，真实断网恢复尚未验收。

用例通过后回收本次根目录、`chat.log`、逐轮 `session.json` 和 `shutdown-stop.log`。这些记录继续标记 `inspection_evidence=false`，不作为 `ask_human` 的业务结论。

## 昨日计时基线与本地验证

11 月 26 日回收昨日三轮审计：两轮云端请求为 5188.657 / 6679.080 ms，播放命令为 4621.192 / 15436.073 ms；第三轮 5000 ms 判定无语音，`cloud_attempted=false`、`cloud_completed=false`。样本仅两次，不计算 p50/p95。

`ready_tone_command` 的 644–712 ms 包含播放命令和 300 ms 保护尾音；`first_audio_from_start` 是客户端首次回调时间，提示音播放期间可能已有排队数据，不能据此断言设备首帧延迟。各阶段总时间也包含用户开始说话前的等待及完整播报长度。

新增模拟测试覆盖 75 秒后同一订阅唤醒、超过 3 轮、静音不上传、暂时性云端失败不重放、认证/完整性错误退出、驱动丢失和取消清理顺序。V6 全量本地回归 **443 passed in 41.76s**，Bash 语法检查通过。

## 11 月 26 日现场通过的范围

用户运行 `wake-standby-v6`，日志根目录为 `results/audio-day1/wake-chat-20261126_204413-NVoiI3`。四轮均为 `answered`，最后一轮完成后仍回到待机：

| 轮次目录 | 上轮结束至本次唤醒的空闲秒数 |
|---|---:|
| `20261126T124439Z-3552ed8d4bc9` | 首轮 |
| `20261126T124521Z-daa3a42b4d17` | 19.36 |
| `20261126T124545Z-51013a958bc3` | 3.76 |
| `20261126T125009Z-04d6601ba35b` | 246.82 |

Ctrl+C 后 `shutdown-stop.log` 的停止请求返回 `success=True`，`fuser -v /dev/wheeltec_mic /dev/wheeltec_mic_virtual` 无占用输出。机器人时钟为 `2026-11-26T20:52:54+08:00`。据此认定超过 3 轮、超过 60 秒空闲及退出释放串口通过；没有据此认定真实网络故障恢复通过。

同批回答出现错误日期、无定位却给附近商家、无工具却声称搜索等问题。V7 每次请求刷新上海时区的本机时间，保存 `model_context`，并在指令中明确没有搜索、定位、浏览或运动执行工具。这是上下文与能力约束，仍需现场检查回答，不能据此保证事实正确或认定系统已联网校时。

## V7 用户后台服务：待现场验收

现场已确认 `systemctl --user is-system-running` 为 `running`，`Linger=no`。服务使用已保存凭据和原有资源；新包不带凭据、模型或机器人厂商源码，不重新编译。安装器默认预览，`--apply` 只写用户服务与刷新管理器，不启动、不设开机自启、不修改 linger；不同的同名服务文件或链接会被拒绝覆盖。

将 `wake-background-v7.zip` 上传至 `~/evibot/audio_debug/` 后，在机器人执行：

```bash
cd "$HOME/evibot/audio_debug"
unzip -n wake-background-v7.zip
python3 wake-background-v7/install_voice_service.py --apply
```

安装器默认路径就是已验收的 overlay 和 `vad-test-v4`；若路径不同，可用 `--overlay`、`--assets` 显式指定。服务单元使用绝对路径，不能在安装后移动/删除该更新目录。

开启用户管理器退出登录后保留，再启动本次服务：

```bash
sudo loginctl enable-linger wheeltec
systemctl --user start evibot-voice
journalctl --user -u evibot-voice -n 25 --no-pager
```

linger 会使用户管理器在退出登录后继续运行，并在开机时启动管理器；本步骤没有 enable 语音单元，语音服务本身尚不自动开机启动。依据 [systemd 249 loginctl](https://www.freedesktop.org/software/systemd/man/249/loginctl.html)。本次不重启机器人。

看到“持续本地待机”后，先完成一次唤醒问答。随后断开 MobaXterm SSH，等待至少 75 秒，再唤醒；重新登录后检查 `systemctl --user is-active evibot-voice` 与日志，回收是否实际听到回答的反馈。机器人桌面可能仍有登录会话，不能仅凭断开 SSH 就证明“最后一个会话退出”；另需确认 `Linger=yes`。

停止与检查：

```bash
systemctl --user stop evibot-voice
fuser -v /dev/wheeltec_mic /dev/wheeltec_mic_virtual
```

脚本保存自己启动的 Python 与麦克风 PID，停止时先让 Python 退出采集，再发短时本地停止请求，最后关闭自建驱动。异步子进程配合 Bash `wait` 避免前台管道使 TERM 清理延后。Python 首次信号开始清理，后续信号不再次打断清理。单元 `KillMode=mixed` 先 TERM 主脚本，超时才清理剩余进程；与 [systemd 249 进程停止语义](https://www.freedesktop.org/software/systemd/man/249/systemd.kill.html) 一致。没有按名称批量杀进程。

`Restart=on-failure` 监督意外崩溃，限频为 60 秒内 3 次；明确的检查/配置/设备错误退出码 2/3 不自动重启。重启后等待新唤醒，不重试旧录音。SSH 断开、systemctl stop 或意外崩溃尚未现场验收。开机自启、USB 重连、播报打断和流式播放仍未启用。

21:08 的首次启动因 `WorkingDirectory` 引号问题被 systemd 拒绝，未启动业务进程。用户备份单元并改成 `WorkingDirectory=%h`，`systemd-analyze --user verify` 通过后启动成功：21:11:28 进入本地待机，21:11:38 唤醒、21:11:42 请求回答、21:11:45 回答“今天是2026年11月26日，星期四”，用户确认成功。本次根目录为 `results/audio-day1/wake-chat-20261126_211125-eqtEUo`。后台启动、唤醒问答与这次日期上下文通过，不能据此补勾断开 SSH、开机启动或关停释放。

用户随后决定连续多轮对话后置，优先跑通照片、主动问询、巡检项和报告链路；连续待机能力保留。

用户另要求 11/27 推进开机无需命令即可唤醒和继续任务的统一自启入口；当前尚未 enable 或冷启动验收。具体要求、设备归属与优先级见[明日任务清单](audio_tasks_20261127.md)。
