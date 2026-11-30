# 冷启动验收记录（2026-11-30）

> 目的：G5「至少 3 次独立冷启动、记录启动至 ready 耗时，目标 60s 内」。
> 方法：**不掐秒表**——用机器人自己的 `/proc/uptime` 与 `journalctl -o short-iso` 时间戳，
> 以 `uptime -s`（内核启动时刻）为 0 点，逐项相减。任何人拿下面的命令都能复算。

## 一、三次结果

| # | 上电时刻 | bringup/voice 单元起 | 语音设备就绪 | `/api/health` ok | 页面待命 | 结论 |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 22:50:45 | +16s（22:51:01） | ❌ 失败，11 分钟后才起 | **+39.1s**（uptime 39.12） | +39s（22:51:24） | 栈达标，语音掉队 |
| 2 | 23:07:56 | +16s（23:08:12） | +18s（23:08:14） | 见下 | **+44s**（23:08:40） | 通过 |
| 3 | 23:10:53 | +15s（23:11:08） | +16s（23:11:09） | 见下 | **+41s**（23:11:34） | 通过 |

第 1 次与第 2/3 次的差别来自一次修复，不是随机波动：

- 第 1 次 `evibot-voice` 在 22:51:02 `exit 2`，drop-in 里 `Restart=no` 让它**不再重试**，
  直到 23:02:06 才被重新拉起。期间 `voice_ready=false`（`/api/health` 里可见），T4 只能落 L3。
- 修复：`Restart=on-failure` + `RestartSec=10` + `[Unit] StartLimitIntervalSec=0`
  （入库 `scripts/systemd/evibot-voice-restart.conf`，见 `docs/autostart_20261130.md` 第四节）。

## 二、每轮的机器状态

三次在待命时刻都是同一形态，可作为"健康基线"：

```text
UNITS: voice=active bringup=active demo=active
PROCS: bringup=1 chassis=1          # 只有一套导航栈、一个底盘串口读者
HEALTH: {"ok": true, "state": "idle", "stop_latched": false,
         "transport_ready": true, "vision_ready": true, "voice_ready": true}
```

demo 会话（`start_demo.py` 的审计目录）：

| 轮次 | 会话目录 | task_auto_started | backend.ready | voice.ipc_ready |
| --- | --- | --- | --- | --- |
| 1 | `results/demo-runtime/20261130-225119-a4a87cf0` | false | true | true |
| 2 | `results/demo-runtime/20261130-230837-e3ed9acc` | false | true | true |
| 3 | `results/demo-runtime/20261130-231127-e2764ade` | false | true | true |

三次都是**只待命、未自动开跑**（`task_auto_started: false`），符合 G4「开始/停止由人按下」。

第 1、2 轮的停止路径另有 `stop.confirmed: true`（`systemctl --user stop evibot-demo`，
`KillMode=mixed` 修复后实测），第 3 轮在记录时仍在待命、未停止。

## 三、复算命令

```bash
ssh wheeltec@10.4.199.161
uptime -s                       # 本轮 0 点
journalctl --user -u evibot-bringup -u evibot-demo -u evibot-voice \
  --no-pager -o short-iso --since "$(uptime -s)" \
  | grep -E "Started EviBot|ROS 图就绪|演示已待命|设备就绪|Failed"
curl -s --noproxy '*' http://127.0.0.1:8088/api/health
```

## 四、这三次**不算**什么（别扩大解释）

1. **不是断网冷启动**：三次都在校园网可用的状态下做的。语音仍走云端 ASR，
   真正断网时 `voice_ready` 虽为 true、但问询会失败并如实落 L3——G5 要求的"断网冷启动"
   要等离线 ASR 就位后另做 ≥3 次，并单独记录降级行为。
2. **不是完整巡检**：只证明"上电→页面待命"，没有跑完三场景巡检。
   G5 的"3 次生产策略完整巡检"是另一组实验，需要人在场、按安全铁律执行。
3. 第 1 次的语音故障是**一次真实缺陷**，不是环境噪声；修复后只验证了配置生效，
   cycle 2/3 的语音都一次成功，`Restart=on-failure` 尚未被真实失败触发过。
