# 第 8 章 决赛真机分级验收（G0–G5）、40 例实测评估与诚实交付边界

本章汇总轮趣 S100 Plus（RK3588S）真机从安全门槛（G0）到系统级冻结（G5）的完整实测数据、40/45 静态目标级用例统计、3 次独立断网冷启动验证、与初赛预估目标的闭环对照，以及严谨的诚实边界披露与决赛赛场 30 分钟快速部署流程。

---

## 8.1 G0–G4 分阶段真机安全与功能验收结果总览

依据 [`docs/分工清单.md`](分工清单.md) 定义的阶段门槛，团队按“先安全制动、后单项导航、再 NPU 视觉、最后多源联调与统一控制”的顺序完成全部 G0–G4 真机验收：

| 阶段门槛 | 核心验收内容 | 真机实测量化证据与通过结论 |
| :--- | :--- | :--- |
| **G0 运动与传感安全** | 里程计精度；全速制动滑行；360° 原地转角；手柄硬件抢占；5 类传感失效闭锁；Nav2 超时取消 | • `0.25 m/s` 地面实测位移 `0.4790 m` vs `/odom_combined 0.4735 m`（误差 `< 1%`）<br/>• `0.40 m/s` 停稳滑行 `7.9–9.3 cm / 0.559 s`；`360°` 原地转 `/odom_combined = 363.62°`（滑行 `3.51°`）<br/>• PS2 无线手柄 `< 0.25 s` 抢占反转，松手速度锁死 `0.000 m/s`<br/>• `lidar_front_blocked:0.24m`、`depth_all_zero_or_blind`、`depth_frame_stale`、`lidar_scan_stale`、`lidar_scan_unavailable` **5 类失效全部原地拒发车**<br/>• Nav2 `0.25 m/s` 超时取消（`3.062 s`）无崩溃，滑行 `5.66 cm / 0.574 s` 归零 |
| **G1 单项闭环与标定** | 场地 SLAM 建图；ZUPT 陀螺零偏消除；AMCL 到点精确度；未标定预检守卫 | • 构建 [`maps/dorm_map.yaml`](../maps/dorm_map.yaml)（`122×95 @ 0.05 m/pix`）<br/>• ZUPT 消除 `-0.00319 rad/s` 静止零偏（静止 `dyaw = 0.00000`）<br/>• `T2` 自主抵达耗时 `5.182 s`（航向偏差 `1.6°`，`rgbd_skew_s = 0.045 s`）<br/>• 对未标定 `checklist_venue.yaml` 发车请求返回 HTTP `400 (uncalibrated_item_pose)` |
| **G2 视觉与 NPU 加速** | 官方样例 & 自训 `stage2_v6` INT8 NPU；Astra S 有效域；上下文防干扰 | • 官方 `resnet18` `p50=4.22 ms / p95=4.85 ms`；自训 `stage2_v6` NPU 纯推理 **`p50=27.77–29.35 ms`**、端到端 **`45.66–49.52 ms`**<br/>• 实测标定 `[0.40, 2.00] m` 深度有效域（超域仅用 RGB 识别）<br/>• 非当前目标检测框隔离至 `context_detections`，消除跨类别 NMS 与背景误触发 |
| **G3 多源交叉与主动取证** | 静态 `T3 IoT` / `T4 voice`；动态 Step 2B（`T1/T2/T3/T5`）；无云台差速对中重拍；低盲区悬空物刹停 | • `verify_g3_static` `T3: PASS=12, FAIL=0, SKIP=1`；`T4: PASS=2, FAIL=0, SKIP=1`（`scene_verified=True`）<br/>• 动态实车 `T1` L0 早停（`0.9045`）、`T2` 沿 `cup_side_right` 换位后置信度由 `0.8560` 升至 **`0.9233` 达成 `L1_抵近`**、`T3` IoT 正常但视觉冲突触发 `visual_conflict` 一票否决收敛 `L3`、`T5` 退至备选视点达成 **`L1_抵近`（`0.916`）**<br/>• `edge_recenter` 实车触发 `T1` 左转 `+19.51°`、`T2` 右转 `-24.21°`（置信度 `0.4587 → 0.6597`）<br/>• 面对低于 `N10P` 扫描面（`0.146 m`）的悬垂衣物（`0.443 m`）与白拖鞋（`0.50 m`），触发 `safety_aborted:depth_obstacle_too_close` 实车刹停 |
| **G4 统一控制与离线 UI** | 非阻塞控制后端；运行中急停锁存；多目标串联实车闭环与单文件 HTML 导出 | • 禁用反向 DNS 后服务冷启动 **`0.206 s`**<br/>• 行驶中调用 `POST /api/stop` **`0.1291 s`** 退出 Nav2 并锁存 `stopped`，`reset()` 回 `idle` 不自动续跑<br/>• 多项串联真机巡检 `run_20261129_195127_b1d493` 总耗时 **`91.657 s`**，导出零外网单文件 HTML **`3,730,342 B`**（内嵌 `7` 张现场 PNG） |

---

## 8.2 决赛靶标（T1–T5）40/40 静态真机目标级实测分析

按照 `5 项 × 3 条件（正常 / 异常 / 遮挡）× 3 回合 = 45 例` 的严格验收方案，团队在 [`docs/evidence/target_cases_20261201.md`](evidence/target_cases_20261201.md) 完成了全部 **40/40 静态 `[S]` 真机实测**（保留余下 5 例须底盘真实位移的 `[M]` 用例待双人动车窗口执行），并通过 [`scripts/summarize_evidence_runs.py`](../scripts/summarize_evidence_runs.py) 对 40 份规范 `report.json` 自动汇总（总耗时 `159.035 s`，单轮均值 `3.976 s`，`iot_simulated_count=9`，`voice_inquiry_count=9`）：

| 巡检靶标（`target_id` / 最低要求） | 已测 / 计划 | 结论分布 (`L0 / L1 / L2 / L3`) | 异常线索 (`abnormal_clues`) | 错误确认正常 | 关键工程现象与严谨核查 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`T1` 地面散落物**（`floor_obstacles`, `L0`） | `9 / 9` | `4 / 0 / 0 / 5` | `visual_conflict`×2、`visual_abnormal_detected`×1 | **`1` (`T1-A2`)** | 正常地面 `3/3 L0`（`100%`）；遮挡 `3/3` 全守 `L3`；**`T1-A2` 如实记 1 例漏检**（`~2 m` 远距白拖鞋紧贴白踢脚线，子阈值响应仅 `0.0181`，因缺乏同类低对比远距训练样本被 `absence_verified` 放行） |
| **`T2` 倾倒一次性水杯**（`fallen_cup`, `L1`） | `7 / 9` | `0 / 3 / 0 / 4` | `visual_abnormal_detected`×1 | `0` | 正常直立干杯 `3/3 L1`（`100%`）；倒地与过曝逆光 `4/4 L3` 零误放行（`T2-O1/O2 [M]` 椅腿遮挡换位待动车） |
| **`T3` 便携电器功耗交叉**（`heater_appliance`, `L2`） | `9 / 9` | `0 / 0 / 0 / 9` | — | `0` | 在 `power_off` 测试集 `AP50=0.332` 漏检约束下，即使注入 `--iot-scenario normal`，安全护栏严格禁止仅凭 IoT 结案，9 例全部诚实收敛 `L3_未确认` |
| **`T4` 卧床人员卧姿核查**（`person_lying`, `L2`, `belief_pomdp`） | **`9 / 9`** | `0 / 0 / 3 / 6` | `human_requests_help`×3 | **`0`** | **全量 100% 达标**：清醒拒绝帮助（`"不需要。"`）`3/3 L2_交叉 (conf=0.927)`；求助 `3/3 L3 + human_requests_help`；30s 静默/被子遮盖/背对沉默 `3/3 L3 + human_no_response` |
| **`T5` 通道净空与悬空阻断**（`corridor_passage`, `L1`） | `6 / 9` | `0 / 2 / 0 / 4` | `visual_abnormal_detected`×2 | `0` | 修复 `ZoomResult` `scene_graph=None` 规则 bug（`9165644`）后 `T5-N1/N2` 过 `L1`（`0.987 / 0.989`）；`T5-N3` 实测因低纹理地面 `sharpness=0.2585` 保守停 `L3`（在 `8b94e81` 室内清晰度标定回放中已提升至 `0.9087`）；`O1–O3` 守在 `L3`（另据实记 `T5-O1` 首轮 `0.9 m` 露出地面墙面曾过 `L1`，`A1–A3 [M]` 待动车） |
| **静态验收小计** | **`40 / 45`** | **`4 / 5 / 3 / 28`** | **`9` 项带明确线索** | **`1 / 40`** | 除如实保留 `T1-A2` 极端低对比边界外，其余 39 例未出现任何无证据虚假安全结案 |

---

## 8.3 3 次独立断网冷启动与故障恢复实测验证

为严格满足 **G5 离线启动门槛（`<= 60 s` 待命且零外网依赖）**，在未插 24V 充电器（`/PowerVoltage = 24.084 V`）且通过 `sudo nmcli radio wifi off` 彻底断网（`ip route` 无默认网关、`curl_rc = 6`）条件下执行 **3 次连续冷重启**，并以车机 `journalctl --user -b <n> -o short-monotonic` 内核单调时钟核对里程碑耗时（详见 [`docs/evidence/offline_cold_start_sop.md`](evidence/offline_cold_start_sop.md)）：

| 断网冷启动轮次 | 系统内核 `boot_id` / 会话 ID | ROS 2 图就绪 | 语音本地 VAD/IPC 就绪 | 控制后端与 UI 待命 | `bringup` / `wheeltec_robot_node` 进程数 | `task_auto_started` | 断网异常检验结论 |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **第 1 次** | `49730237...` / `20261201-230822-a0c21681` | `32.4 s` | `34.1 s` | **`37.6 s`** | `1 / 1` | `false` | 同步执行断网 `T4` 问询，ASR 无网后安全收口 **`L3_未确认`**（`human_unavailable`，`0` 误判正常） |
| **第 2 次** | `650ee1fc...` / `20261201-231227-c204bc48` | `32.6 s` | `34.5 s` | **`37.7 s`** | `1 / 1` | `false` | 三项单元 `active`，`ipc_ready` 待命 |
| **第 3 次** | `52d810f7...` / `20261201-231555-1f930859` | `32.7 s` | `36.6 s` | **`37.3 s`** | `1 / 1` | `false` | 三项单元 `active`，`ipc_ready` 待命 |

> 注：早期 `11/30` 联网冷启动曾暴露 `evibot-voice` Drop-in `Restart=no` 导致单次异常退出后需人工拉起的问题；修复入库 [`evibot-voice-restart.conf`](../scripts/systemd/evibot-voice-restart.conf)（`Restart=on-failure, RestartSec=10`）后，连续 3 次真断网冷启动均一次通过（稳定 **`37.3–37.7 s`** 就绪），并同时保留离线模式下语音安全降级 `L3`、决赛现场连手机热点开启实时 ASR 识别的双模运行策略。

---

## 8.4 初赛工程预估 vs 决赛真机实测闭环对照

将初赛报告（第 7 章规划阶段）各项预估指标与决赛真机实测结果进行逐一核对：

| 对比维度 | 初赛报告预估 / 基线 | 决赛真机实测结果（S100 Plus / `1d60fc9`） | 达成评估 |
| :--- | :--- | :--- | :--- |
| **上层决策层跨平台修改** | 保持 `src/agent/` 核心策略解耦兼容 | `EvidenceAgent` 全程未引入任何 `rclpy`/`rospy` 依赖，新增 `Ros2RobotClaw` 与 `belief_pomdp`/`edge_recenter` 扩展适配 | **架构解耦完全兑现** |
| **S100 Plus 物理档案对齐** | 假定 `0.30 m` 相机高度、`4` 麦阵列 | CAD + 卷尺实测对齐 `wheeltec_s100_plus.yaml`（`0.2144 m` 高度、`0.3425 m` 后悬、`M260C 6 麦`、`N10P 0.1461 m`） | **完成实物几何标定** |
| **RK3588 NPU 单帧推理耗时** | 估算 `~18–25 ms`、端到端 `< 50 ms` | `stage2_v6` INT8 混合量化实测纯推理 **`27.77–29.35 ms`**，端到端 **`45.66–49.52 ms`** | **端到端达 `< 50 ms` 目标** |
| **全自动回归测试覆盖** | 初赛主线 `217` 项 | 扩展至 PC `385+14+5` 项；S100 Plus 实机 **`398 passed, 4 skipped`**（含 Nav2、RKNN、IPC、UI、冷启动自启与冻结校验） | **规模提升 `+83%` 且双端全绿** |
| **整机上电可用性** | 未规划无登录系统级自启 | 实现 3 单元 systemd 离线自启，3 次断网冷启动 **`37.3–37.7 s`** 待命、`task_auto_started=false` | **超越 G5 `60 s` 目标** |

---

## 8.5 已知诚实边界、待补动态实验与决赛现场 30 分钟快速部署方案

本着嵌入式工程实事求是的原则，在提交冻结清单（[`docs/freeze/freeze_manifest_20261130.md`](freeze/freeze_manifest_20261130.md)）与本报告中如实披露当前未决项与现场预案：

### 8.5.1 当前诚实边界与剩余待补项

1. **视觉模型边界**：① `T1-A2`（`~2 m` 远距白拖鞋贴纯白踢脚线低对比度漏检 `subthreshold=0.0181`）保留为 `stage2_v6` 已知能力边界，现场演示优先使用对比明确的标准测试道具并由 `L1` 抵近兜底；② `power_off (AP50=0.332)`、`power_on (AP50=0.497)` 远距指示灯弱类及 `passage_blocked (test GT=0)` 依赖 `L1` 抵近、深度防撞与 `rule_cross` 护栏保障零误报正常。
2. **硬件档案待补标定项**：[`wheeltec_s100_plus.yaml`](../profiles/wheeltec_s100_plus.yaml) 中 `calibration_status` 保持 `pending_hardware`（全速域外参复核与 `7S LiFePO4` `low_voltage_warn_v` 负载放电阈值待系统性标定，目前控制台严格展示实时 `/PowerVoltage` 且 `>= 23.5 V` 方可发车）。
3. **动态验收余项（待双人动车窗口执行）**：① 目标级 45 例中剩余 5 例 `[M]`（`T2-O1/O2` 餐椅腿遮挡、`T5-A1/A2/A3` 门口纸箱与悬空椅背）；② [`paired_experiments_20261201.md`](evidence/paired_experiments_20261201.md) 规范下的 **3 对（6 次）`fixed_glance` vs `belief_pomdp` 成对对照实验**与 **3 次生产策略完整巡检**；③ 已合入 `8b94e81` 的 `0.24 m` Nav2 膨胀半径与前向深度走廊校验在实车多障碍绕行中的连续压测。
4. **语音线上/离线边界**：纯离线本地声学已具备 VAD+IPC 断网自启能力（`34.1–36.6 s` 就绪），但高精度 ASR 仍调用外部云端接口（纯断网下安全触发 `human_unavailable → L3_未确认`）；决赛现场若需展示 `T4` 语音交互闭环（`L2_交叉`），将通过连接手机热点确保实时 ASR 可用。

### 8.5.2 决赛赛场（`12/06`）30 分钟现场快速部署规程

针对赛场仅允许比赛当天入场（实景分区为**客餐厅 + 卧室**）的约束，现场不重新训练模型，严格按以下 5 步完成 30 分钟内可跑通闭环：

1. **SLAM 建图与原点十字线锁定（10 min）**：停用自启服务后运行 2D SLAM 导出赛场地图（如 `maps/venue_map.yaml`），**在地面用胶带标出建图原点 `(0, 0, 0)`**（匹配 `amcl` `set_initial_pose: True`）。
2. **更新 `data/checklist_venue.yaml` 与校验预检字段（10 min）**：手推或遥控车至 `T1–T5` 观测点与 `alt_views`，读取 `/amcl_pose` 填入坐标（确保距墙 `>= 0.45 m`、无云台目标 `1.5–2.0 m` 居中偏左），并将全部条目的 `coord_status` 由 `placeholder_pending_slam_map` 改为 **`amcl_calibrated`**（否则 [`src/control/preflight.py`](../src/control/preflight.py) 将拒发车），保持语义契约字段零修改。
3. **切换环境变量与重启自启栈（3 min）**：通过 `EVIBOT_MAP_PATH` 与 `EVIBOT_CHECKLIST_PATH` 指向赛场地图与清单后重启 `evibot-bringup` 与 `evibot-demo`，确认 `/api/preflight` 三灯全绿。
4. **手机热点连接与电压安全核对（2 min）**：核对拔掉充电器后电压 `>= 23.5 V`；接入手机热点并以单句语音验证 `T4` 通路。
5. **双人护航单轮冒烟与哈希锁定（5 min）**：持 PS2 手柄护航跑通 1 轮现场 `T1–T5`（含导出单文件 HTML 报告），随后执行 `python3 scripts/freeze_manifest.py --tag 20261206` 刷新现场地图与清单 SHA256 指纹供答辩查验。

---

## 附录：决赛真机工程目录结构与运行环境清单

### A.1 决赛核心模块与脚本总表

```text
evibot/
├── config/
│   ├── s100_plus_nav2_params.yaml     # S100 Plus MPPI / Navfn / AMCL 参数（0.24 m 膨胀与足迹保护）
│   ├── s100_plus_algorithm.yaml       # 在线 POMDP / NBV 与多源规则权重配置
│   └── yolo_classes.yaml              # 8 类端侧检测契约与防泄漏分组规范
├── data/
│   ├── checklist_dorm.yaml            # 宿舍真机标定清单（40/40 静态验收地图基准）
│   └── checklist_venue.yaml           # 决赛隔板场地清单模板（进场 SLAM 后仅改坐标与 coord_status）
├── profiles/
│   └── wheeltec_s100_plus.yaml        # S100 Plus 真机实测 Capability Profile（0.2144 m / M260C / N10P）
├── src/
│   ├── agent/                         # 硬件无关核心：EvidenceAgent / rules.py / nbv.py / fusion.py
│   ├── robotclaw/
│   │   ├── ros2_claw.py               # Ros2RobotClaw + VoiceInquiryAudioBackend
│   │   ├── ros2_transport.py          # RclpyNav2Transport（/scan /odom_combined /amcl_pose /Nav2）
│   │   ├── rknn_vision.py             # RK3588S NPU INT8 推理 + 室内清晰度底线（0.24）
│   │   ├── edge_recenter.py           # 无云台差速原地对中重拍模块
│   │   ├── backends.py                # DepthSafetyEstimator（[0.40, 2.00]m + 前向导航走廊校验）
│   │   └── voice_inquiry*.py          # 讯飞 M260C 6麦纯音频问询契约与本地 IPC
│   └── control/                       # 非阻塞任务调度后端、启动预检、离线静态 UI 与单文件 HTML 报告
├── scripts/
│   ├── systemd/                       # evibot-bringup / evibot-demo / evibot-voice-restart.conf
│   ├── bringup_s100_plus.launch.py    # 真机底层启动（launch_camera:=false, ZUPT IMU 接入）
│   ├── verify_g3_static.py            # 零轮动真机静态验收脚本（--mode agent / t3-iot / t4-voice）
│   ├── summarize_evidence_runs.py     # 多轮次 report.json 指标统计汇总器
│   └── freeze_manifest.py             # 双范围（PC 14 件 / 车端 12 件）SHA256 + 依赖版本冻结校验工具
└── docs/
    ├── evidence/                      # target_cases / paired_experiments / cold_start / offline_sop
    └── freeze/                        # freeze_manifest_20261130.{md,json}
```

### A.2 决赛真机软硬件基线版本

| 组件类别 | 版本 / 型号记录 | 用途与溯源说明 |
| :--- | :--- | :--- |
| **真机计算平台** | Embedfire LubanCat-4（RK3588S, 8 GB RAM） | 运行 Ubuntu 22.04 + ROS 2 Humble + RKNPU Driver `0.9.8` |
| **端侧 NPU 引擎** | `rknn-toolkit2==2.3.2`（PC/VM 导出） / `rknn-toolkit-lite2==2.3.2` / `librknnrt 2.3.2` | 部署 `stage2_v6_rk3588_int8.rknn`（50 张训练集校准，38 尾部 FP16 层） |
| **真机依赖环境** | Python 3.10 + `numpy==1.21.5` + `173` 个已冻结车端 Pip 包 | 记录于 `docs/freeze/freeze_manifest_20261130.json` |
| **真机回归验证** | `python3 -m pytest -q`：**`398 passed, 4 skipped`**（基线 `1d60fc9`） | 与 PC 端回归（`385+14+5` 项）共同构成跨平台提交闸门 |
