# 第 7 章 决赛真机硬件落地、ROS 2 迁移与 RK3588S NPU 系统实现

在初赛理论框架（第 1–5 章）与 Gazebo 三房间物理仿真基线（第 6 章）之上，团队在总决赛阶段完成了向物理真机 **轮趣 Wheeltec S100 Plus（Embedfire LubanCat-4 RK3588S）** 的完整工程迁移与全栈落地。本章重点阐述实机硬件约束标定、ROS 1 到 ROS 2 Humble 的跨代适配、Nav2 导航避障联合调优、RK3588S NPU 混合量化视觉引擎，以及无云台主动补盲与非阻塞控制后台实现。

---

## 7.1 轮趣 S100 Plus 真机实测标定与 Capability Profile 对齐

初赛报告中面向假定机型 `wheeltec_s100.yaml` 给出了 `0.30 m` 相机安装高度与 `4` 麦阵列的理论预估；决赛真机到货后，团队结合实物拆检、卷尺实测与厂商 CAD 网格（`S100_diff_robot` STL/URDF）重新标定并落盘为生产硬件档案 [`profiles/wheeltec_s100_plus.yaml`](../profiles/wheeltec_s100_plus.yaml)（`robot_id: wheeltec-s100plus-rk3588`）。

### 7.1.1 实测硬件基准与关键物理约束

| 子系统 | 真机实测与核验配置 | 与初赛预估差异 | 对软件与策略的硬性约束 |
| :--- | :--- | :--- | :--- |
| **主控与算力** | **Embedfire LubanCat-4（RK3588S）**：4×Cortex-A76 + 4×Cortex-A55、8 GB LPDDR4X、**6.0 TOPS INT8 NPU**；Ubuntu 22.04 + **ROS 2 Humble**；RKNPU 驱动 `0.9.8`、`rknn-toolkit-lite2==2.3.2`、`/usr/lib/librknnrt.so` `2.3.2` | 操作系统由 ROS 1 Noetic 升级为 ROS 2 Humble，锁定 `numpy==1.21.5` 系统兼容性 | 端侧 NPU 承载全量 8 类 YOLOv8n 实时检测；底层执行层由 `Ros2RobotClaw` 独立承接 |
| **差速底盘与几何** | 轮趣 **S100 Plus**（WheelBoard C50C + ICM20948 九轴 IMU，4096 线编码器）；CAD 包络 **`0.417 × 0.327 × 0.290 m`**，轮距 `0.2302 m`，轮径 `0.1299 m`；非对称轴心距前缘 `0.0745 m`、**距后缘 `0.3425 m`**（安全足迹 `[-0.36, 0.09] × [-0.18, 0.18]`） | 实机为非对称后悬布局（后摆明显大于前探），原厂 `yaw_goal_tolerance=1.75 rad` 过宽 | 严格 `mobility: differential`（`vy = 0`）；巡检限速 `0.40 m/s`，`CAREFUL` 抵近 `0.25 m/s`；后摆半径按 `0.35 m` 校验；Nav2 强制 `consider_footprint: true`；**PS2 无线手柄直连电控板拥有最高硬件抢占权**（禁用触摸屏 `/dev/input/js0`） |
| **2D 激光雷达** | 雷神 **N10P**（`lsn10p.yaml` 确认为 `N10_P`，`12 Hz`，`0.22°`，`20,000 点/s`，量程 `10 m @10% / 25 m @70%`）；安装高 **`0.1461 m`**，偏移 `[0.0255, 0.0] m`；`0°` 朝正前，后向立柱裁剪盲区 `110°–250°` | 修正厂商 URDF 误标的 `yaw=π` 旋转，补齐后向支架盲区过滤 | **单线雷达无法感知低于或高于 `0.146 m` 的低矮障碍与悬挑桌面**，近距抵近必须由 Astra S 深度图完成 3D 补盲 |
| **深度相机与云台** | **Orbbec Astra S**（`/dev/astra_s`，`640×480 @ 30fps`，标称 FOV `58.4° × 45.5°`）；安装高 **`0.2144 m`**，偏移 `[0.0375, 0.0001] m`；**`pan_tilt: none`**；运行时强制 `depth_align: true` | 实际安装高度低于初赛假定 `0.30 m`，且为 `/dev/astra_s` 单进程独占设备 | 无俯仰云台，垂直视野靠前后调距解决，水平偏移由 `edge_recenter.py` 差速原地自转补偿；相机由 `evibot-voice` 以 `--camera-on-demand --share-camera` 持有，bringup 固定 `launch_camera:=false` 防双节点抢设备 |
| **语音与外放** | 讯飞 **M260C** 环形 **6 麦**免驱声卡（`plughw:4,0`）+ C-Media USB 外放（`plughw:3,0`），10 m 拾音、360° DOA ±10° | 由初赛预估 4 麦升级为实装 6 麦环形阵列 | 采用纯音频本地 socket IPC（`@evibot.voice.inquiry.1000`），严禁启动厂商语音导航/跟随运动控制节点 |
| **电源与回充** | `24V 6000mAh 7S LiFePO4` 电池；充电器 `SJT-999-255280`；**无自动回充模块（`auto_charge: false`）** | 明确 Plus 版无自动回充底座 | 界面与控制后端仅据实展示 `/PowerVoltage` 实时电压，不虚构电量百分比 SOC%；实测 `22.2–22.6 V` 区间电控底层锁止底盘 |

```mermaid
flowchart TB
    subgraph L4 ["L4 任务编排、控制后台与离线报告层"]
        Control["src/control/ (HTTP/JSON + 无CDN本地UI)"]
        Report["单文件离线 HTML/JSON 证据报告"]
    end

    subgraph L3 ["L3 证据决策与在线 POMDP 层 (零 ROS 依赖)"]
        Agent["EvidenceAgent (agent.py) + 规则引擎 (rules.py)"]
        POMDP["在线 POMDP / VoI 剪枝 + DS/规则融合 (fusion.py)"]
    end

    subgraph L2 ["L2 RobotClaw 具身工具与硬件能力档案层"]
        Profile["profiles/wheeltec_s100_plus.yaml"]
        ROS2Claw["Ros2RobotClaw (ros2_claw.py)"]
        Recenter["差速对中重拍 (edge_recenter.py)"]
        DepthEst["DepthSafetyEstimator (backends.py)"]
        VoiceIPC["VoiceInquiryAudioBackend (voice_inquiry_ipc.py)"]
    end

    subgraph L1 ["L1 轮趣 S100 Plus 真机执行层 (Ubuntu 22.04 + ROS 2 Humble)"]
        NPU["RK3588S 6 TOPS NPU (RknnVisionBackend, INT8)"]
        Nav2["Nav2 (Navfn + MPPI 0.24m膨胀) + AMCL + EKF + ZUPT"]
        Astra["Orbbec Astra S (evibot-voice独占 D2C对齐)"]
        Mic["讯飞 M260C 6麦 (@evibot.voice.inquiry.1000)"]
    end

    L4 --> L3 --> L2 --> L1
```

---

## 7.2 跨代架构迁移：ROS 1 Noetic → ROS 2 Humble 与 Nav2 工程调优

严格遵守**“决策层不直接依赖 `rclpy`/`rospy`”**的架构红线，[`src/agent/`](../src/agent/agent.py) 核心状态机主循环、[`rules.py`](../src/agent/rules.py) 及 [`fusion.py`](../src/agent/fusion.py) 在跨代迁移过程中保持原契约完整兼容。全部底层驱动差异均收敛至新增的 [`Ros2RobotClaw`](../src/robotclaw/ros2_claw.py)、[`RclpyNav2Transport`](../src/robotclaw/ros2_transport.py) 与启动配置中：

1. **EKF 融合里程计与 ZUPT 零偏抑制（[`scripts/imu_bias_filter.py`](../scripts/imu_bias_filter.py)）**：
   - 真机实测对比原始 `/odom`（360° 原地旋转漂移至 `383.04°`）与 EKF 滤波里程计 `/odom_combined`（`363.62°`，净误差 `< 1%`），确认控制层强制订阅 `/odom_combined`；
   - 针对静止时 IMU 陀螺仪存在的 `-0.00319 rad/s` 零偏飘移，在底盘静止窗口注入 ZUPT（Zero-Velocity Update）滤波节点，实测将静止角速度漂移归零（`dyaw = 0.00000`）。
2. **Nav2 MPPI 差速运动学与膨胀半径联合调优（[`config/s100_plus_nav2_params.yaml`](../config/s100_plus_nav2_params.yaml)）**：
   - **修正出厂参数隐患**：将原厂 `yaw_goal_tolerance = 1.75 rad (100°)` 收紧至 `0.25 rad (~14°)` 以满足 `58.4°` 相机正对取证需求；规划器由适用阿克曼底盘的 `DUBIN` 替换为支持差速原地自转的 `NavfnPlanner (A*)` 与 `MPPIController`；开启 `consider_footprint: true` 覆盖 `0.3425 m` 后悬；补充 `velocity_smoother` 锁定线速度上限 `0.40 m/s`、`vy = 0.0`、`wz = 1.0 rad/s`。
   - **消除室内绕障“易停难绕”问题（提交 `8b94e81`）**：分析现场多次中途刹停的真实日志后发现，原有局部/全局代价地图 `inflation_radius = 0.32 / 0.30 m` 叠加保守的代价权重，导致室内过道稍有偏移余量即被判阻塞。在保留内切圆半径 `0.18 m` 与非对称真实足迹的前提下，将双层 `inflation_radius` 统一下调至 **`0.24 m`**，同步提升 `cost_scaling_factor`（`3.5 → 5.5`，`ObstaclesCritic` 调至 `6.0`），并将 `collision_margin_distance` 由 `0.12` 收紧为 `0.08`、`critical_weight` 由 `35.0` 调至 `22.0`、`PathAlignCritic.cost_weight` 由 `20.0` 调至 `14.0`，鼓励 MPPI 在安全净空内主动平滑转向绕过低矮或边缘障碍。
3. **开机自启与双相机抢占隔离（[`scripts/systemd/`](../scripts/systemd/start_bringup.sh)）**：
   - 建立三个 user 级 systemd 服务（`Linger=yes`）：`evibot-voice.service`（音频 IPC 与 `/dev/astra_s` 相机发布）、`evibot-bringup.service`（底盘 + N10P + EKF + Nav2，`launch_camera:=false`）以及 `evibot-demo.service`（等待 ROS 2 图就绪后拉起控制后端，只待命、`task_auto_started: false`）。
   - 加入重复拉起互斥守卫、`KillSignal=SIGINT` / `KillMode=mixed`（保证停机先向后端发出 `/api/stop` 锁存确认）以及语音掉线 `Restart=on-failure` 自动重试策略（[`evibot-voice-restart.conf`](../scripts/systemd/evibot-voice-restart.conf)）。

---

## 7.3 RK3588S NPU 端侧视觉感知与 `hybrid_head` INT8 混合量化

围绕赛题真实环境低机位目标（[`config/yolo_classes.yaml`](../config/yolo_classes.yaml)），团队采集并构建了纯真机 D2C 对齐 RGB-D 数据集，完成训练、混合量化排雷与 S100 Plus 实机 NPU 部署。

### 7.3.1 防泄漏数据集构建与 RTX 4050 全量训练（`stage2_v6`）

- **严格按组划分防泄漏（[`scripts/prepare_yolo_dataset.py`](../scripts/prepare_yolo_dataset.py)）**：累计 S100 Plus 实采 **46 组 222 帧**，严格按 `(scene, target, condition, group)` 整组切分（`seed=1`，校验 **`zero_group_leakage = True`**），保证相邻视频帧永不跨集泄漏：`train = 118`（含 50 张校准候选源）、`val = 56`（含 10 张空背景）、`test = 48`（含 5 张空背景）。
- **8 个输出类别契约**：`0: cup_dry`、`1: fallen_cup`、`2: water_spill`、`3: floor_obstacle`、`4: power_off`、`5: power_on`、`6: person_lying`、`7: passage_blocked`。
- **训练结果（[`results/yolo_runs/stage2_v6/model_manifest.json`](../results/yolo_runs/stage2_v6/model_manifest.json)）**：在 NVIDIA RTX 4050 上以 `640×640 RGB letterbox`（`pad=114`）训练 YOLOv8n `160 epochs`（耗时 `502.74 s`）：
  - **`ultralytics_val`（56 张）**：`mAP50 = 0.9129`、`mAP50-95 = 0.6277`、`P = 0.9096`、`R = 0.8422`（其中 `cup_dry=0.995`、`water_spill=0.995`、`power_off=0.995`、`power_on=0.995`、`person_lying=0.995`、`floor_obstacle=0.8626`、`fallen_cup=0.553`）。
  - **`ultralytics_test`（48 张）**：`mAP50 = 0.7829`、`mAP50-95 = 0.5107`、`P = 0.8068`、`R = 0.7797`（`cup_dry=0.995`、`fallen_cup=0.995`、`water_spill=0.995`、`person_lying=0.995`、`floor_obstacle=0.6711`、`power_off=0.3317`、`power_on=0.4975`，`passage_blocked` 在独立测试集 GT 为 `0` 框）。

### 7.3.2 解决 YOLOv8 纯 INT8 坍缩与 S100 Plus 实机 NPU 测速对齐

- **混合量化策略（`hybrid_head_int8_fp16_tail`，[`scripts/export_rknn_stage1.py`](../scripts/export_rknn_stage1.py)）**：
  在早期试验中发现，若对 YOLOv8n 整网启用纯 INT8 量化，检测头将 `[0..640]` 像素坐标与 `[0..1]` 类别概率合并在同一张量尺度下（`scale=2.99`），导致类别概率直接坍缩归零。团队通过 Ubuntu 22.04 `rknn-toolkit2 2.3.2` 对接 50 张**仅来自 `train` 集**的校准图（`train_only_verified: true`），采用主干/Neck `asymmetric_quantized-8` + 将 `/model.22` 检测头及特征拼接共 **38 个尾层张量保留 `float16`** 的混合量化方案，导出 **`stage2_v6_rk3588_int8.rknn`**（`5,018,819 B`，SHA256 `34d5e395...`）。
- **真机 NPU 与车端 ONNX 冻结输入同源比对（[`scripts/compare_onnx_rknn.py`](../scripts/compare_onnx_rknn.py)，`conf=0.45`, `warmup=5`）**：

| 评测环境与数据集 | Top-1 一致率 | 语义状态一致率 | 匹配框数 / Mean IoU | Mean Abs Conf Diff | 模型纯推理耗时 (`p50 / p95 / mean`) | 端到端链路耗时 (`p50 / p95 / mean`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| VM 模拟器 `val`（56 张） | `53/56 (94.64%)` | `55/56 (98.21%)` | `76` / `0.9758` | `0.0212` | `928.17 / 941.03 / 926.54 ms` | `964.63 / 978.47 / 962.48 ms` |
| VM 模拟器 `test`（48 张） | `44/48 (91.67%)` | `45/48 (93.75%)` | `59` / `0.9793` | `0.0291` | `904.52 / 928.15 / 905.50 ms` | `938.55 / 962.63 / 940.08 ms` |
| **S100 Plus 实机 NPU `val`（56 张）** | `51/56 (91.07%)` | **`53/56 (94.64%)`** | `74` / `0.977` (min `0.9043`) | `0.0194` | **`28.131 / 29.262 / 28.207 ms`** | **`48.155 / 50.455 / 48.241 ms`** |
| 车端 CPU ONNX 对照 `val` | — | — | — | — | `80.593 / 125.507 / 81.573 ms` | `131.401 / 183.255 / 130.255 ms` |
| **S100 Plus 实机 NPU `test`（48 张）** | `41/48 (85.42%)` | **`43/48 (89.58%)`** | `57` / `0.9802` (min `0.882`) | `0.0296` | **`27.769 / 29.250 / 27.878 ms`** | **`45.655 / 47.156 / 45.496 ms`** |
| 车端 CPU ONNX 对照 `test` | — | — | — | — | `72.608 / 113.542 / 74.071 ms` | `117.046 / 172.734 / 121.399 ms` |

> 注：在 `8b94e81` 提交接入新清晰度标定后复测 `stage2_v6_rk3588_int8.rknn`（warmup 3 + 20 帧），NPU 内核延迟 **`p50 = 29.35 ms / p95 = 30.14 ms`**，含预处理与后处理完整 `detect` 耗时 **`p50 = 49.52 ms / p95 = 61.60 ms`**，较车端 CPU ONNX 加速 **2.4–2.9 倍**。

---

## 7.4 无云台主动补盲、`belief_pomdp` 在线决策、正交线索与离线控制后端

1. **Astra S 有效深度域与前向安全走廊校验（[`src/robotclaw/backends.py`](../src/robotclaw/backends.py) & [`ros2_claw.py`](../src/robotclaw/ros2_claw.py)）**：
   - 基于 13 组实采 16-bit 深度图标定，发现大于 `2.2 m` 场景出现大量远距拖尾像素，故将 `DepthSafetyEstimator` 有效测距严格限定在 **`[0.40, 2.00] m`**，超域帧仅保留 RGB 识别并显式标为深度不可用。
   - 针对真机 **18/23 次导航途中误刹停**的根因诊断（Astra S 距地仅 `0.2144 m`、半垂直视场 `22.75°`，地面下沿与相机视锥几何交点恰好落在 `0.511 m`，加之侧边过道瞬时像素引发全帧最小值触发 `< 0.50 m`），新增 **`assess_navigation_clearance(depth, min_clearance_m)`**：导航巡航与避障阶段仅检查图像**前向安全走廊 ROI（行 `15%–80%`、列 `22%–78%`）**并要求聚集有效像素达到 `max(15, 0.8% × ROI像素)`，行车门限按速度自适应放宽至 `0.42 m (CAREFUL)` / `0.36 m (FAST)`；同时保留全帧 `near_blind_ratio >= 0.35` 贴脸防遮挡，且 `observe()` 取证阶段仍维持完整深度质量评估。
2. **无云台差速对中重拍（[`src/robotclaw/edge_recenter.py`](../src/robotclaw/edge_recenter.py)）**：
   - 针对 S100 Plus 无云台特性，当目标边界框紧贴左右边缘（`edge_margin_ratio <= 0.06`）且非横跨大目标时，基于 Astra S 水平视场角 `58.4°` 针孔模型反解偏转角（`3°–29.2°`），触发激光侧面净空检查后原地差速转向对中并停稳 `300 ms` 重拍。
3. **在线 `belief_pomdp` 与室内画质标定（[`src/agent/rules.py`](../src/agent/rules.py) & [`rknn_vision.py`](../src/robotclaw/rknn_vision.py)）**：
   - 在实机中启用 `belief_pomdp` 在线信度更新：对 `T4`（`visual_disambiguates: false`，`L0` 已看清人员平躺），在线信息价值（VoI）计算换视角视觉增益约为 `0`，自动剪枝无效绕路并直接推进 `ask_human`；
   - 修复实机 `T5` 联调发现的两项缺陷（提交 `9165644`）：① 允许 `ZoomResult`（`scene_graph=None`）匹配 `<target>_clear/_normal`，消除 `zoom_in` 清晰结论在 `fusion.py` 被反向记成高危冲突的问题；② `_normal_visual_confidence()` 由 `min` 改为取最佳正常视图 `max`，避免无深度上限 `0.87` 的变焦帧锁死 `0.90` 的 L1 门槛；
   - 根据实机 `T5-N3` 低纹理门板/地面场景实测数据，在 [`rknn_vision.py`](../src/robotclaw/rknn_vision.py#L556-L590) 中将 `assess_visual_frame_quality()` 的室内模糊底线由 `0.35` 标定至 **`0.24`**（同时严格保留无深度帧最高 `< 0.87` 上限，不放行模糊/贴近遮挡帧）。
4. **`L3_未确认` 与 `abnormal_clues` 正交解耦（提交 `953ddbe`）**：
   - 明确 **`L3_未确认 = “未能确认正常 → 升级人工”`**，而“是否观测到危险线索”由独立正交字段 `details.abnormal_clues`（集合包含 `human_requests_help`、`human_reports_abnormal`、`visual_conflict`、`visual_abnormal_detected`）在控制 UI 与 HTML 报告的「异常线索」独立区块展示，防止“带着明确求助或局部异常线索收敛 L3”被误解为漏检或无异样。
5. **非阻塞任务控制后端与纯本地离线 UI（[`src/control/`](../src/control/http_server.py)）**：
   - `EvidenceAgent` 运行于独立后台线程，禁用反向 DNS 阻塞后服务端冷启动耗时 **`0.206 s`**；巡检中触发 `POST /api/stop` 后 **`0.1291 s`** 取消 Nav2 目标并锁存 `stopped` 状态（`reset()` 后回 `idle` 绝不自动续跑）；集成零外网 CDN 静态控制台与支持内嵌 `data:image/png;base64,...` 现场原图的单文件离线 HTML 报告导出引擎（[`report_html.py`](../src/control/report_html.py)）。
