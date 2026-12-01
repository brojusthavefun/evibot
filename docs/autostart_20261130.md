# EviBot 整机开机自启（G5 离线装配）

> 2026-11-30 落地。目标：断电重上电后，不用敲任何命令就能到「页面待命、可以点开始巡检」的状态；
> 装机后仍然不允许任何自动化流程替人按下开始。

## 一、开机发生什么

| 顺序 | 单元 | 起什么 | 不起什么 |
| --- | --- | --- | --- |
| 1 | `evibot-voice.service`（已有） | 唤醒/问询控制器、M260C 麦克风、按需开相机（`--camera-on-demand --share-camera`） | 底盘、导航、任务 |
| 2 | `evibot-bringup.service` | 底盘串口、N10P 雷达、IMU 滤波、EKF（`/odom_combined`）、TF、Nav2 + AMCL | 相机（`launch_camera:=false`）、任务 |
| 3 | `evibot-demo.service` | 先 `wait_ros_ready.sh` 等 `/scan` `/odom_combined` `/amcl_pose` `/PowerVoltage` 与 `/navigate_to_pose`，再起统一控制后端 + 本地页面 | 巡检任务（`start_demo.py` 只待命，`task_auto_started: false`） |

三者都是 **user 级** systemd 单元（`loginctl` 的 `Linger=yes` 已开，无需登录即启动）。

## 二、为什么 bringup 不碰相机

Astra S 由语音服务的 `camera_only.launch.py` 持有（`/dev/astra_s` 只能被一个进程打开）。
bringup 若再起一个 astra 节点，两边会互相抢设备，结果是**语音和视觉一起失效**。
所以 `start_bringup.sh` 固定 `launch_camera:=false`，相机永远走语音服务那一路。

代价要如实记录：语音服务挂了，视觉取证就没有帧，巡检会如实落 L3（`camera_frame_stale` 一类），
不会假装正常。当前语音单元 drop-in 里是 `Restart=no`，这是语音线待现场验收的取舍，本文件不改它。

## 三、演示默认模型

`start_demo_autostart.sh` 把演示入口钉在冻结版：

| 参数 | 值 |
| --- | --- |
| 模型 | `results/yolo_runs/stage2_v6/stage2_v6_rk3588_int8.rknn`（sha256 `34d5e395…`） |
| 类别顺序 | 与 `rknn_manifest.json` 逐项一致，8 类 |
| 出框阈值 | `0.45`（`--conf-threshold`） |
| 决策策略 | `belief_pomdp`（T4 只有该策略能到 L2） |
| 巡检项 | `T1,T2,T3,T4,T5` |
| 地图/清单 | `maps/dorm_map.yaml` / `data/checklist_dorm.yaml`（到赛场重标后改环境变量） |

以前演示靠命令行手打 `--model-path`，11/30 下午就因此跑成了旧 `stage1_v2`（7 类、无 `person_lying`）。
现在模型路径写死在单元里，`tests/test_autostart_units.py` 会拦住"模型清单换了但单元没改"。

可用环境变量覆盖：`EVIBOT_MODEL_PATH`、`EVIBOT_MAP_PATH`、`EVIBOT_CHECKLIST_PATH`、`EVIBOT_STRATEGY`、`EVIBOT_ITEM_IDS`。

## 四、语音服务必须允许重试

`evibot-voice.service` 的启动脚本在设备未就绪时 `exit 75`、校验未通过时 `exit 2`，脚本自己的提示是"保留错误并由服务稍后重试"。
但候选版 drop-in（`90-g4-tls-candidate.conf`）把 `Restart` 设成了 `no`，于是开机失败后**永久不恢复**：

> 11/30 22:51:02 失败 → 23:02:06 才被重新拉起，中间 11 分钟 `voice_ready=false`，T4 只能落 L3。

正确配置已入库为 `scripts/systemd/evibot-voice-restart.conf`，安装：

```bash
install -D -m 0644 scripts/systemd/evibot-voice-restart.conf \
  ~/.config/systemd/user/evibot-voice.service.d/90-g4-tls-candidate.conf
systemctl --user daemon-reload
systemctl --user restart evibot-voice.service
systemctl --user show evibot-voice -p Restart -p RestartUSec   # on-failure / 10s
```

## 五、安装与验证

```bash
cd ~/evibot
bash scripts/systemd/install_autostart.sh      # 只 enable，不 start
systemctl --user list-unit-files | grep evibot  # 三个单元都 enabled
```

单元内容改了以后重跑同一条命令即可（幂等）。

**单步验证（不停现有栈时不要做，会起第二套 Nav2）**：

```bash
# 先确认没有手动栈在跑
pgrep -af bringup_s100_plus || echo "无手动栈"
systemctl --user start evibot-bringup.service
journalctl --user -u evibot-bringup -f      # 另开一个窗口看
systemctl --user start evibot-demo.service
journalctl --user -u evibot-demo -n 50
```

`evibot-demo` 起来后 `results/demo-runtime/<时间戳>-<随机>/runtime.json` 里应有
`"task_auto_started": false` 与 `backend.ready: true`。

## 六、冷启动验收（G5 需要 3 次）

```bash
# 每次：记录上电到 ready 的秒数（目标 ≤ 60s）
systemctl --user stop evibot-demo evibot-bringup   # 或直接断电
# 上电后计时，直到：
curl -s http://127.0.0.1:8088/api/health
journalctl --user -u evibot-bringup -u evibot-demo --since "-2min" | tail -40
```

每次都要留：`journalctl` 片段、`runtime.json`、`/api/health` 返回、ready 耗时。

2026-11-30 的三次实测记录见 [evidence/cold_start_20261130.md](evidence/cold_start_20261130.md)：
41–44s 到页面待命（含语音），三次均 `task_auto_started: false`；但那三次**不是断网状态**，
断网冷启动仍需另做——操作单见 [evidence/offline_cold_start_sop.md](evidence/offline_cold_start_sop.md)。

## 七、回滚

```bash
systemctl --user disable --now evibot-demo.service evibot-bringup.service
# 恢复手动入口（与自启等价，只是人手触发）
bash audio_debug/agent-start_ros.sh          # 或 tmux new -d -s evi_ros 'bash audio_debug/agent-start_ros.sh'
bash scripts/start_demo_robot.sh -- --model-path results/yolo_runs/stage2_v6/stage2_v6_rk3588_int8.rknn ...
```

## 八、已知限制

1. 相机单点：语音服务不在，视觉就没有帧（见第二节）。
2. 语音服务的重试已改成 `on-failure/10s`，但第一次失败仍要等约 10s 才重试；设备（`/dev/astra_s`、`/dev/wheeltec_mic`）就绪慢时，从开机到 `voice_ready=true` 可能到 60–90s。含语音的完整巡检不要在上电后 1 分钟内开跑。
3. 地图/航点仍是宿舍图，`data/checklist_venue.yaml` 的 T1–T5 坐标还是 placeholder；到赛场 SLAM 后要改 `EVIBOT_MAP_PATH` 与清单路径，再重跑 `scripts/freeze_manifest.py` 出新清单。
4. `wait_ros_ready.sh` 只证明图里有这几条话题和 action，不证明底盘真的能走；首轮巡检仍要守"一人操作、一人持手柄"。
5. 车端 RTC 不保持：开机后前 ~25 s 的日志时间戳仍是上一轮的旧时间，**计时只能用 `/proc/uptime`**；`journalctl --list-boots` 用来区分"真重启"与"待机唤醒"（12/01 中午就遇到过一次误判）。
6. 45 个目标级用例在宿舍图执行，赛场（12/06 当天才能进，客餐厅 + 卧室两区）只做现场重标与每项冒烟；记录表见 [evidence/target_cases_20261201.md](evidence/target_cases_20261201.md)。
