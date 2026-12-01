# 断网冷启动操作单（G5 需 3 次）

> 昨晚（11/30）做的 3 次冷启动是**联网**状态，只能证明自启链路；G5 要的是**断网**冷启动。
> 这份单子把动作拆到"照着按"的程度，一次约 5 分钟（含重启与记录）。

## 一、每次开始前

| 检查 | 命令/动作 | 通过标准 |
| --- | --- | --- |
| 电量 | 看页面电压或 `ros2 topic echo /PowerVoltage --once` | ≥ 23.5 V；**插着充电器时不要跑任何运动** |
| 无手动栈 | `pgrep -af "bringup_s100_plus\|start_demo.py"` | 无输出（否则先停：`systemctl --user stop evibot-demo`） |
| 单元已启用 | `systemctl --user is-enabled evibot-bringup evibot-demo evibot-voice` | 三行都 `enabled` |

## 二、断网（两种任选）

```bash
# 方式 A：关 Wi-Fi（有网线就先拔网线）
sudo nmcli radio wifi off

# 方式 B：物理拔掉网线 + 关掉手机热点/路由器
```

**必须确认真的断了**（否则这一轮不算数）：

```bash
ip route | grep default          # 期望：无输出
curl -s -m 3 https://www.baidu.com >/dev/null; echo $?   # 期望：非 0
```

## 三、重启并计时

```bash
sudo reboot
```

重启后**不要敲任何启动命令**，等它自己起来。计时用内核时间，不看日志绝对时刻（车端 RTC 不保持，
NTP 校时前写下的日志会带上一轮的旧时间戳，11/30 与 12/01 都踩过）：

```bash
uptime -s                                  # 仅作参考，可能被校时影响
cut -d' ' -f1 /proc/uptime                 # 可信：距离本次上电的秒数
journalctl --user -u evibot-bringup -u evibot-demo -u evibot-voice \
  --no-pager -o short-iso -n 30 | grep -E "ROS 图就绪|演示已待命|设备就绪|Failed"
```

最省事的做法：上电后盯着下面这条，返回 `ok: true` 时立刻记 `/proc/uptime` 的值，那就是"上电→待命"秒数。

```bash
curl -s --noproxy '*' http://127.0.0.1:8088/api/health; cut -d' ' -f1 /proc/uptime
```

## 四、断网下应该看到什么（判据）

| 组件 | 预期 | 说明 |
| --- | --- | --- |
| Nav2 / AMCL / 雷达 | 正常 | 全本地，不依赖外网 |
| 控制后端与页面 | `ok: true`，`state: idle` | 页面是本机静态资源，无 CDN |
| 语音 IPC | `voice_ready: true` | 控制器本地常驻，IPC 走本机 socket |
| **云端 ASR** | **不可用** | 问询会失败：`ask_human` 应如实返回错误并让该项落 `L3`，**绝不能因此结案为正常** |
| 模拟 IoT | 正常 | `simulated` 标记必须出现在 UI/报告里 |

> 若断网时 `ask_human` 仍然返回了正常结论，这是**严重缺陷**（等于凭没听到的声音结案），立即停止该轮并记入失败用例。

## 五、记录表（填满 3 次）

| 轮次 | 日期时间 | 断网方式 | 上电→health ok | 上电→voice ready | bringup/串口读者数 | 断网语音表现 | 结论 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 | 2026-12-01 23:08 | `nmcli radio wifi off`（`route=''`, `curl_rc=6`） | **37.6 s**（脚本打开终端首次查询为 119.7 s） | **34.1 s**（本地 VAD+IPC 就绪） | 1 / 1 | `T4` 实测 `human_unavailable -> L3_未确认`（`person_lying_20261201_230954_0001`，0 误判正常） | **PASS**（`boot_id=49730237...`，`20261201-230822-a0c21681`） |
| 2 | 2026-12-01 23:12 | `nmcli radio wifi off`（`route=''`, `curl_rc=6`） | **37.7 s**（脚本打开终端首次查询为 115.0 s） | **34.5 s**（本地 VAD+IPC 就绪） | 1 / 1 | IPC 待命 `ipc_ready`，未连云端 | **PASS**（`boot_id=650ee1fc...`，`20261201-231227-c204bc48`） |
| 3 | 2026-12-01 23:15 | `nmcli radio wifi off`（`route=''`, `curl_rc=6`） | **37.3 s**（脚本打开终端首次查询为 88.0 s） | **36.6 s**（本地 VAD+IPC 就绪） | 1 / 1 | IPC 待命 `ipc_ready`，未连云端 | **PASS**（`boot_id=52d810f7...`，`20261201-231555-1f930859`） |

> 复核说明：三次 `journalctl --user -b <n> -o short-monotonic` 显示后端分别在内核上电后 **37.57 s**、**37.65 s**、**37.31 s** 报出 `EviBot 演示已待命`（`<= 60 s`），语音服务均在 **34.1–36.6 s** 一次就绪、ROS 2 图在 **32.4–32.7 s** 就绪，`task_auto_started` 均为 `false`。`~/check_cold.sh` 当场打印 `FAIL_OR_WARN` 仅因开机进桌面后再打开终端运行脚本的时刻（88–120 s）超过了脚本内置的 `uptime <= 60` 阈值，原始审计日志见车端 `results/offline_cold_start_20261201.log`。

判据：三次均 ≤ 60 s；三次 `bringup` 与 `wheeltec_robot_node` 各为 1；三次都不出现"无证据却判正常"。

## 六、恢复网络

```bash
sudo nmcli radio wifi on      # 或插回网线
ip route | grep default       # 应恢复
```

再确认时钟已同步（否则下一次冷启动的日志时间戳又会错）：

```bash
timedatectl | grep -E "System clock synchronized|NTP service"
```

## 七、两个坑（都是实测踩过的）

1. **RTC 不保持**：开机前 ~25 s 的日志时间戳是上一轮的旧时间，"上电时刻"只能由 `/proc/uptime` 反推。
2. **别把 resume 当冷启动**：如果只是合盖/待机唤醒，`/proc/uptime` 与日志时间会对不上；判定标准是 `journalctl --list-boots` 里出现新的 boot 条目。
