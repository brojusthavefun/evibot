# EviBot 每日开发证据与里程碑日志

> 按 [分工清单.md](分工清单.md)「每日必留证据」与 G0–G5 门槛要求持续追加记录，仅记载实测已验证事实。

---

## 2026-11-21（Day 0：基线确立与 P0 首轮修复）

- **代码基线与计划定稿**：
  - `9657224`：确立双人等容量并行分工（B 版定案）与 G0–G5 门槛（[分工清单.md](分工清单.md)）。
  - `c6ec9f4`：完成首轮 P0 缺陷修复（Nav2 超时取消 `timeout_s`、`/scan` 角度分区、RGB-D 时间差记录、`CAREFUL` 传感缺失闭锁、`rules.human_normal` 否定误判、按类别分组 NMS），车端 `~/evibot` 通过 `python3 -m pytest -q`（`254 passed`）。
  - `a9821ae`：补充 [baseline_and_recovery.md](baseline_and_recovery.md)，并在车端备份出厂 `~/wheeltec_ros2/src`（`/home/wheeltec/backups/wheeltec_ros2_src_factory_20261121.tar.gz`，`507M`，SHA256 `b8eb71ea2d72ad6794127abdd976b721a044af320eda30f7175f12e20a0e3672`）。
- **结构与出厂配置摸底**：
  - 实物照片 + 卷尺初测：轮距 `0.23 m`、车体 `0.41 × 0.33 × 0.29 m`、雷达含轮离地 `0.14–0.15 m`（嵌于中层凹槽，两侧有立柱）、相机离地约 `0.22 m`（可调俯仰铰链支架）。
  - 出厂 `turn_on_wheeltec_robot.launch.py` 默认加载 `brushless_senior_diff`（URDF 轮距 `0.427 m`）而非仓库 `S100_diff_robot.urdf`（`0.230 m`，雷达 `z=0.1184+0.0277=0.1461 m`、相机 `z=0.1867+0.0277=0.2144 m`）；`wheeltec_nav2.launch.py` 默认使用 `param_brushless_senior_diff.yaml`（`vx_max=0.5` 且未配 `speed_filter`）。

---

## 2026-11-22（Day 1：静态通电校验、`depth_align` 验证与训练环境落地）

### 1. 赛规核对与环境约定
- **赛规确认**：队长确认决赛赛规对端侧 **NPU** 与 **EIG/DS 实机实现**均无硬性强制要求；NPU 仍保留为正式工程交付目标，后续多源算法按真实标定条件诚实选型。
- **Linux 测试机约定**：本地 Linux / Gazebo / `rknn-toolkit2` 转换测试统一运行在宿主机 **Ubuntu 22.04 虚拟机**（不使用 WSL）。

### 2. 物理补充测量与静态传感器采集（零轮动）
- **车体轴心偏心实测**：驱动轮轴心距前保险杠 `6–7 cm`、距后保险杠 `34–35 cm`（非对称结构，后摆半径需按 `0.35 m` 约束，纠正出厂 YAML `[-0.28, +0.12]` 的后摆低估风险）。
- **静态 ROS 2 话题实测（新网络 `wheeltec@10.4.199.161`）**：
  - `/PowerVoltage`：`23.153 V`（`std_msgs/msg/Float32`）；
  - `/odom` 与 `/odom_combined` 均正常发布（`frame_id=odom_combined`, `child_frame_id=base_footprint`）；
  - `/scan`（`lsn10p.yaml` 确认 `lidar_name: N10_P`，`frame_id: laser`）：`n=530`，`angle_min=0.0`，`angle_max=6.2832`，`inc=0.679°`；驱动裁剪后方 `110°–250°`，实测 `[-120°, +120°)` 满点数输出，`0°` 确认朝向正前方（`S100_diff_robot.urdf` 的 `yaw=π` 不可直接沿用）；
  - 未对齐原始帧：RGB `640×480 rgb8`（`camera_color_optical_frame`）、Depth `640×480 16UC1`（`camera_depth_optical_frame`），帧间时差 `15.7 ms`，有效点 `53.9%`（`1.57–3.35 m`），平滑地面无回波且存在横向视差错位。
- **开启 `depth_align: true` 空间配准验证（临时只读 launch，未改出厂包）**：
  - RGB 与 Depth 均输出至同一 `camera_color_optical_frame`，时差 `30.3 ms`，门/纸箱/椅腿轮廓与 RGB 像素对齐吻合；
  - 受限于 Astra S 红外视场略窄与地面空洞，整帧有效深度占比 `41.6%`（最近 `1.555 m`，中位 `2.152 m`），在 `0.40–2.00 m` 域下经新版 `DepthSafetyEstimator` 测算 `occlusion=0.050`、`safe_for_approach=True`、`reason=None`（旧版会误判 `0.292 > 0.20` 阻断 L0）。

### 3. 代码合入与测试记录（提交 `c2bf0e8`）
- 合入并推送 `c2bf0e8`：向量化并修正 `DepthSafetyEstimator.assess`、新增运动期间持续传感安全监测（`_check_motion_safety` + `_wait_result_with_safety`）、新增 `/PowerVoltage` 电压读取接口，并更新 `profiles/wheeltec_s100_plus.yaml`（仍保留 `calibration_status: pending_hardware`）。
- 回归结果：车端 `~/evibot` `python3 -m pytest -q` **`259 passed in 9.49s`**。

### 4. 本地 RTX 4050 训练环境落地（`E:\evibot_train`）
- 目录与组件：`E:\evibot_train`（`uv 0.13.9` + `CPython 3.11.18` + `.venv`，实测总占用 `8.95 GB`，E 盘剩余 `439.35 GB`）；已装 `torch==2.14.1+cu126`、`torchvision==0.29.1+cu126`、`ultralytics==8.4.216`、`onnx==1.23.2`、`onnxruntime==1.32.0`、`opencv-python==5.1.0.95`、`matplotlib==3.11.2`、`pytest==9.2.0`。
- GPU 实测：`torch.cuda.is_available() == True`（`NVIDIA GeForce RTX 4050 Laptop GPU`），矩阵乘法验证通过。
- 全量测试：使用 `E:\evibot_train\.venv\Scripts\python.exe -m pytest -q` 在仓库跑通 **`259 passed, 23 subtests passed in 21.10s`**。

### 5. CAD 精确几何提取与 EviBot 专用启动/Nav2 配置落盘
- **官方 CAD (`S100_diff_robot.urdf` + `S100_diff_robot_meshes/*.STL`) + 实物照片对齐结果**：
  - 驱动轮外径 `0.1299 m`（`wheel_radius_m: 0.065`，解决外侧黑色围裙遮挡导致的目测低估）；左右轮距 `0.2302 m`；车体 STL 包络 `0.4170 × 0.3270 m`。
  - 驱动轮轴心（`base_footprint`）距前缘 `0.0745 m`、距后缘 `0.3425 m`；雷达相对轮轴 `x=+0.0255 m, z=0.1461 m`（`0°` 朝正前，`rpy=0`）；Astra S 相对轮轴 `x=+0.0375 m, y=+0.0001 m, z=0.2144 m`（水平不可俯仰，RGB 镜头右偏由 `depth_align: true` 配准消除）。
  - 电源适配器 `SJT-999-255280` 标称输出 `25.55 V == 2.8 A`（7S 磷酸铁锂满电电压）。
- **新增 EviBot 专用 ROS 2 配置与启动入口（不动出厂 `~/wheeltec_ros2/src`）**：
  - 更新 [profiles/wheeltec_s100_plus.yaml](../profiles/wheeltec_s100_plus.yaml)（补齐 `wheel_radius_m: 0.065`、CAD 偏移与安全足迹 `[[-0.36,-0.18],[-0.36,0.18],[0.09,0.18],[0.09,-0.18]]`）。
  - 新增 [config/s100_plus_nav2_params.yaml](../config/s100_plus_nav2_params.yaml)：修正出厂 `param_brushless_senior_diff.yaml` 的 `yaw_goal_tolerance: 1.75`（降至 `0.25`）、`vx_max: 0.5`（限速 `0.40`、`vy_max: 0.0`）、开启 `consider_footprint: true`、切换 `NavfnPlanner` (`use_astar: true`)、补齐 `behavior_server` 与 `velocity_smoother`（`/odom_combined`、限速 `0.40 m/s`），修正 `smoother_server.use_sim_time: false`。
  - 新增 [scripts/bringup_s100_plus.launch.py](../scripts/bringup_s100_plus.launch.py)：显式加载 `S100_diff_robot.urdf` 与轮轴对齐 TF（`base_to_laser` `0°` 朝前）、运行时覆写 Astra S `depth_align=true`，且不启动 `nav2_waypoint_cycle`。

### 6. G0 低速动车、刹车距离与手柄优先权现场实测验收（Step 1–4 全通过）
- **Step 1（零轮动与输入设备核查）**：
  - 排雷 `/dev/input/js0`：`js0` 实测绑定 `SiS HID Touch Controller Mouse`（7 寸触摸屏，`axes=2`，初始 `{-32767, -32767}`），USB 口 `040a:2814` 为 `XING WEI 2.4G` 键鼠复合器；**S100 Plus 标配多模智控手柄实为黄色 LED 常亮 PS2 无线直连底盘电控板**，禁止误用默认 `/dev/input/js0` 的出厂 `wheeltec_joy`。
  - 静态读数：`/PowerVoltage = 23.189 V`，`/odom = (0.0, 0.0, 0.0, 0.0)`；`/sys/kernel/debug/rknpu/version` 需交互 `sudo` 权限待机端终端补读。
- **Step 2（纯手柄点动与物理急停）**：
  - 手柄黄灯 PS2 模式（`START` 激活 + 减速挡）前后点动、左右微转、松手即停与红色物理急停断动力均一次通过。
- **Step 3A（`0.25 m/s` 里程计闭环校验）**：
  - 持续 `2.0 s` 实测：正前 `0°` 激光测距变化 `2.038 m -> 1.559 m`（**真实地面位移 `0.4790 m`**），卷尺地面实测约 **`48 cm`**，`/odom = 0.4767 m`（误差 `-2.3 mm`），`/odom_combined = 0.4735 m`（误差 `-5.5 mm`），验证底盘 `odom_x_scale = 1.0` 准确可靠。
- **Step 3B（`0.40 m/s` 上限真实制动测试，无队列滞后）**：
  - 排空回调队列后实测（`READY v = 23.074 V`）：激光 `0°` 位移 `0.5860 m`（`2.048 -> 1.462 m`），`/odom = 0.5942 m`、`/odom_combined = 0.5889 m`，峰值速度 `0.441 m/s` 后稳态收敛至 `0.393–0.400 m/s`；
  - 发出零速后真实滑行距离 `coast_raw = 0.0793 m`（`7.9 cm`）、`coast_ekf = 0.0933 m`（`9.3 cm`），完全停稳耗时 **`stop_settle_s = 0.559 s`**（为 `ros2_claw.py` `0.28 m` 急停避障距离提供约 3 倍余量）。
- **Step 4（PS2 无线手柄抢占优先权实测）**：
  - ROS 以 `0.20 m/s` 连续 20 Hz 发布 `4.0 s` 期间，起步稳定在 `0.192–0.213 m/s` 后人工回拉手柄，速度在 `< 0.25 s` 内直接反转至 `-0.032 -> -0.300 m/s` 顺从后退；**松开手柄摇杆后至 `4.0 s` 结束，尽管 ROS 仍在持续发 `+0.20 m/s`，车身始终锁死在 `0.000 m/s`**（确认底层 STM32 固件具备真实硬件接管优先权与锁定保护）。
- **顺带加固 [src/robotclaw/ros2_transport.py](../src/robotclaw/ros2_transport.py)**：
  - 将 `/odom`、`/amcl_pose`、`/PowerVoltage` 与 `/scan`/相机订阅改为 `depth=1` 最新帧策略，在 `_spin_loop()` 每次 `spin_once(0.05)` 后追加最多 16 次非阻塞排空，并将 RGB/Depth NumPy 解码从 60 fps 回调线程延迟至 `get_latest_rgbd()` 按需执行（跳过超偏斜深度帧），防止 ARM 端订阅队列堆积滞后。

### 7. 待后续继续闭环事项
- [x] 提取驱动轮精确外径（`0.1299 m`）及相机/雷达相对轮轴中心 CAD 偏移，并核对充电器铭牌（`25.55V == 2.8A`）；
- [x] 落地 EviBot 专用启动与 Nav2 限速配置文件（`depth_align: true`、修正 `laser` 无 `yaw=π` TF、`vx_max <= 0.4`、去 `nav2_waypoint_cycle`）；
- [x] 完成 `0.25 / 0.40 m/s` 真实刹车停稳距离（`7.9–9.3 cm` / `0.559 s`）、直行里程计精度（`< 1%`）与 PS2 手柄硬件优先权验收；
- [x] 定稿 `T1–T5` 语义清单（`data/checklist_dorm.yaml`）并评估/接入 `agent.py` POMDP 在线信念更新；
- [x] 在车机终端执行 `sudo cat /sys/kernel/debug/rknpu/version` 记录 RKNPU 驱动版本（`0.9.8`）；
- [x] 在车机安装 `rknn-toolkit-lite2==2.3.2` 与 `/usr/lib/librknnrt.so`（`2.3.2`）并跑通官方 `resnet18_for_rk3588.rknn` 实机 NPU 推理（G2 官方样例门槛前置闭环）；
- [x] 完成 G0 收尾实车验收（`360°` 原地旋转 EKF/雷达角标定、雷达/深度遮挡与断流安全闭锁、`slam_toolbox` + Nav2 `0.25 m/s` 超时取消与停稳距离）；
- [ ] 后续推进 G1/G2/G3：全室 `slam_toolbox` 建图并回填 `T1–T5` 坐标、M260C 纯音频与 `/awake_angle` DOA、首批采图训练及自训 YOLO `.rknn` 推理验证。

---

## 2026-11-23（Day 2：RKNPU 版本确认、`T1–T5` 语义解耦清单与 POMDP 在线信念更新落地）

### 1. RKNPU 驱动版本确认
- 真机执行 `sudo cat /sys/kernel/debug/rknpu/version` 实测确认 RKNPU 驱动版本 **`0.9.8`**，已写入 [profiles/wheeltec_s100_plus.yaml](../profiles/wheeltec_s100_plus.yaml)（`compute.rknpu_driver_version: "0.9.8"`）。

### 2. 宿舍/赛场双清单与 `belief_pomdp` 在线信念更新引擎
- **语义与场地解耦清单**：新增 [data/checklist_dorm.yaml](../data/checklist_dorm.yaml)（宿舍版）与 [data/checklist_venue.yaml](../data/checklist_venue.yaml)（决赛客厅 / 餐桌 / 卧室三区版），统一冻结 `T1–T5` 语义契约（`floor_obstacles` / `fallen_cup` / `heater_appliance` / `person_lying` / `corridor_passage`），待建图后仅替换 `pose`/`alt_views` 实测坐标。
- **POMDP 在线信念更新闭环**：
  - [src/agent/rules.py](../src/agent/rules.py)：新增 `fallen_cup` / `heater_appliance` 正常标签及 `visual_present_ambiguous`（识别观测同构场景的纯视觉存在但不误判为安全）。
  - [src/agent/fusion.py](../src/agent/fusion.py)：新增 `initial_belief`、`visual_observation_likelihood`、`iot_observation_likelihood`、`human_observation_likelihood`（显式标注 `empirical_observation_likelihood_v1`，遮挡 `>=0.20` 帧保持 `0.50/0.50` 零信息增益，严禁累乘洗白）。
  - [src/agent/nbv.py](../src/agent/nbv.py)：新增 `score_pomdp_actions`，基于实时后验 `belief` 构造 Bayes 一致性信道，统一按 `EIG / Cost` 动态排序换视角、局部变焦、IoT 查询与语音问询。
  - [src/agent/agent.py](../src/agent/agent.py) & [scripts/verify_ros2_nav2.py](../scripts/verify_ros2_nav2.py)：所有策略均记录 `belief` 与 `belief_trajectory` 审计轨迹；新增 `--strategy belief_pomdp` 模式，在 `T4`（视觉同构）自动跳过无效绕行直达 `ask_human`、在 `T3` 功率冲突时立即反转报警、在零收益或预算耗尽时理性退出至 `L3_未确认`，原有 `evidence` 与 `fixed_glance` 测试契约全量保持兼容。

### 3. RK3588S NPU 运行时落地与官方样例真实推理（G2 前置闭环）
- **运行时安装（保留系统 ROS 2 依赖版本）**：车机用户态安装 `rknn-toolkit-lite2==2.3.2` + `ruamel.yaml==0.19.1`（保留 `numpy==1.21.5` 与 `cv2==4.5.4`），并在 `/usr/lib/librknnrt.so` 部署官方 `v2.3.2` `aarch64` 运行库（`7,726,232` 字节）。
- **官方 `resnet18_for_rk3588.rknn` 真实 NPU 推理与测速**：
  - `test.py` 输出与官方 `README.md` 期望完全一致：`[812] score:0.999680 class:"space shuttle"`（Top-2 `[404] airliner 0.000249`），运行时日志确认 `librknnrt version: 2.3.2` 与内核 `RKNN Driver Information, version: 0.9.8` 匹配；
  - 预热 5 帧后连续 30 帧真实推理：`load_ms = 10.24 ms`，`init_ms = 82.66 ms`，单帧推理 **`p50 = 4.22 ms`**、**`p95 = 4.85 ms`**（`min = 4.05 ms`、`max = 4.91 ms`）；
  - [src/robotclaw/rknn_vision.py](../src/robotclaw/rknn_vision.py) 实机联调确认 `is_rknn_runtime_available() == True` 且 `RknnVisionBackend.initialize() == True`（`err=None`）。

### 4. G0 收尾全项真机验收与 SLAM/Nav2 启动配置修复（G0 闭环）
- **G0-A 原地 `360°` 旋转航向标定**（`cmd_wz = 0.50 rad/s` 闭环至 EKF `360°`，前方参照箱雷达几何校验）：
  - `/odom_combined`：触发零速 `360.11°`，角滑行 `coast_ekf_deg = 3.51°`，停稳耗时 `0.756 s`，终值 **`363.62°`**；峰值角速度 `0.490 rad/s`，稳态 `0.423 rad/s`；
  - 雷达拟合前方参照箱边线夹角 `12.11° -> 18.57°`（净多转 `+6.46°`，扣除 `3.51°` 停稳滑行后 EKF+IMU 整圈误差约 `~3°` / `< 1%`）；同期未融合 IMU 的原始 `/odom` 累计报 `383.04°`（高估 `+5.5%`），实证采用 `/odom_combined` 正确。
- **G0-B 传感异常安全阻断实车验收**（全程零轮动，`Ros2RobotClaw.move_to` 原地拒发车）：
  - 雷达近障（`front_min = 0.241 m`，相机视距 `1.462 m` 正常）：`CAREFUL`/`FAST` 均返回 `reached=False, error_message='lidar_front_blocked:0.24m'`；
  - 深度盲区/遮挡（雷达前方 `1.666 m` 畅通，手挡 Astra S）：返回 `depth_all_zero_or_blind`（`valid_ratio=0.0, near_blind_ratio=1.0`）；
  - 节点断流/缺失：杀相机等 `> 1.5 s` 返回 `depth_frame_stale`；杀雷达等 `> 1.5 s` 返回 `lidar_scan_stale`；新连无传感器状态返回 `lidar_scan_unavailable`。
- **G0-C `slam_toolbox` + Nav2 真机超时取消与启动修复**：
  - 修复两处真机联调暴露的问题：[scripts/bringup_s100_plus.launch.py](../scripts/bringup_s100_plus.launch.py) 用 `PythonExpression` 规范化 `slam` 为 `'True'/'False'`（规避原厂 `bringup_launch.py` 对小写 `true` 报 `NameError`）；[config/s100_plus_nav2_params.yaml](../config/s100_plus_nav2_params.yaml) 补全 `slam_toolbox:` 段（强制 `odom_frame: odom_combined`、`base_frame: base_footprint`），打通 `/map` 与 `map -> odom_combined -> base_footprint` TF 并成功激活 `/bt_navigator`。
  - 真机实跑 `CAREFUL`（`/speed_limit = 0.25 m/s`）`0.95 m` 目标 + `timeout_s = 3.0 s` 超时取消：`ok=False, err='nav2_navigation_timeout'`（`elapsed=3.062 s` 无崩溃），峰值线速度 **`0.252 m/s`**（严格受限），返参前位移 `0.6748 m`、停稳总位移 `0.7314 m`，取消后真实滑行 **`5.66 cm`**、**`0.574 s`** 后 `/odom_combined` 速度完全归零（`vx=-0.000, wz=-0.000`），前方余距 `1.038 m`。

---

## 2026-11-24（音频队员：本地唤醒与云端问答闭环通过）

- 用户确认：厂商第二串口原始录音、第 1 路提取与机器人回放、新现场提问的 Omni 回答、本地唤醒 `data: 1`、唤醒后问答并返回待机的组合流程均通过。USB 单声道近乎静音的问题未记为修复。
- 实机唤醒日志目录：`/home/wheeltec/evibot/results/audio-day1/wake-20261124_214847-tBWLBe`；其余真实会话日志与分段计时明天回收，不编造重复成功率或延迟数字。
- 新增独立音频工具、凭据复用和故障留档；源码统一在 `scripts/audio_debug/`。密钥保存在机器人用户目录，录音/离线包不提交 Git。夜间源码整理后的全量回归 **382 passed in 17.46s**。
- 当前处于“音频单模块闭环通过，待 `ask_human` 当前语义与多源证据接入”阶段；不据此认定 G3/G5 完成。
- 明日优先：实时 PCM 与本地 VAD 提前结束录音、边接收边播放、长期本地待机及恢复，再推进正常/异常/未知语义与本地 ASR/TTS 评估。用户明确要求随时唤醒，3 轮/60 秒为现阶段测试限制；照片驱动主动询问保留为任务触发入口。
- 详见[当日音频总结与明日安排](audio_progress_20261124.md)。本记录仅补音频工作，不替队长的导航、视觉或 NPU 验收补勾。

---

## 2026-11-25（开工准备与音频耗时记录）

- 用户提出可能将交付提前到 12 月 3 日晚；新增[交付倒排与今晚安排](delivery_plan_20261125.md)，拟将功能冻结提前到 11 月 30 日晚，12 月 1–2 日验收和整理材料，3 日留作修复与交付缓冲。
- 本地唤醒问答增加采集及转换、云端请求、回答落盘、播放命令和本轮总耗时记录，采用单调时钟；失败阶段保留耗时，不自动重试。此计时尚不能提供说话结束至实际起播的声学延迟。
- 新增用例验证空闲时间不计入本轮延迟，以及失败请求仅调用一次且保留阶段计时。全量离线回归 **384 passed in 34.10s**；重建的独立程序包通过 Python 3.10 语法和帮助入口检查。
- 新包位于开发工作区 `.local/audio_debug/20261125/current-source-release/`，没有覆盖昨天已验收的历史包。新计时代码尚未部署或进行真机验证。
- 用户已连接 MobaXterm，车端 Git 状态和实时音频源码检查待回收；本轮尚未修改厂商源码、执行 ROS 构建或启动硬件程序。动态结束录音、常驻待机、流式播放和业务接入维持待验收状态。
- 随后用户贴回车端状态：`main` 位于 `02ea08f`，相对车端当前 `origin/main` 引用领先 2 个提交（该远端引用的新鲜度未核实），`results/audio-day1/` 与 `results/audio-omni/` 为未跟踪目录。最新提交标题为新增分组 YOLO 数据集划分脚本及 Day 3 记录；实际数据和训练结果仍待读取。现有内容保持原状。
- 首轮检查指定的 `wheeltec_m2n.cpp`，录音相关关键字仅匹配 797–803 行发布器，尚未找到 `get_audio_data` 的实现。将继续核对实际安装前缀、头文件和其他源码；此结果不代表已证明设备没有实时 PCM 能力。
- 用户随后贴回包级源码检索：两个 ROS 包分别解析到 `~/wheeltec_ros2/install/wheeltec_mic_ros2` 和 `~/wheeltec_ros2/install/wheeltec_mic_msg`；录音服务位于 `wheeltec_mic_ros2/src/ros2_service_m2n.cpp`（37–39 行注册，199 行回调，388 行 `startAudioReceiving`，502 行构造 `origin_*.pcm` 文件路径），声明在 `include/wheeltec_m2n.h`。已定位对应源码，不能由此前单文件检索推断安装/源码版本不一致。下一步读取完整接收、缓存、停止与保存实现，再选择实时出口。
- 用户再次确认在线地址为 `10.4.199.161`，并贴回接收、缓存、开始/停止、保存代码与 CMake/package.xml。已确认当前只缓存后落盘，无实时音频发布；停止请求校验旧开始请求 ID 的问题也在当前代码中存在。
- 准备独立纯麦克风 overlay：保存原字节/摘要/差异，复制三个源文件，增加默认关闭的实时 PCM 调试话题，并修正当前命令确认编号。独立目录只编译 `wheeltec_m2n`，使用现有安装依赖；未直接改写车端厂商源码或安装目录。
- 增加本地增量停录策略、已存 PCM 回放与单次实时检查，采用能量门限基线，仍需训练 VAD/现场噪声评估。停止后核对实时流与唯一新文件的完整字节摘要，再回放。新增测试覆盖断流停止清理、缺帧拒收及源码副本隔离。详见[实时 PCM 与提前停录检查](audio_endpoint_check.md)。
- 11 月 24 日 5.056 秒连续说话原始样本的离线回放摘要与原记录一致；样本没有足够尾部安静，结果为 `decision=null`，未把它计为实机提前停录成功。本次新增车端构建、真实停录及人耳回放均待执行；定长唤醒问答稳定版保留。
- 本地全量回归 **412 passed in 26.94s**，Bash 语法和 Python 3.10 AST 检查通过；独立程序包的三个新帮助入口及历史 PCM 回放通过。备份目录另加 `COLCON_IGNORE`，避免备份的 package.xml 被发现为待编译包；相关隔离测试已覆盖。车端构建与现场录放音仍待用户执行。
- 22:43 用户执行独立构建，在 ament 解析 package.xml 时因 `dev@localhost` 无效邮箱失败，尚未启动麦克风节点。已修正生成器邮箱，加入真实 `catkin_pkg` 清单预检与开发依赖；新增回归复现旧邮箱错误、校验新清单，并验证错误清单不会创建输出。相关测试 **12 passed in 0.95s**。已验证可原字节备份旧离线包后仅替换该字段，无需重新上传；待用户重新构建，不能把本次修复记为 ARM64 构建或提前停录通过。
- 22:48 用户确认旧包邮箱修复完成，并在 ARM64 机器人独立构建成功：`evibot_mic_stream` 15.2 秒，汇总 1 package finished / 15.6 秒；编译目录 `audio_debug/mic-stream-20261125_224845-nvsVc8/overlay`。随后停在设备信息检查，输出“设备信息请求未成功”，尚未进入录音；本次日志目录为 `results/audio-day1/endpoint-20261125_224902-k1y5v9/`。需回收 device.log 和 driver.log 后判断服务回复与串口握手情况；实时帧、提前停录及听音仍待验证。
- 随后回收日志：设备信息服务返回 `success=False, Timeout - No response from device`；两个串口打开，主机收到握手 ID 5687 并发送确认，但版本查询期间未记录设备 JSON 回复。末尾 SIGINT 与脚本失败后关闭自建节点的清理逻辑一致。用户再次发送命令后报告“这一次可以了”；具体停录原因、时长和回放结果待回收，暂不将整个动态录音记为通过。
- 本地启动脚本增加可复用已编译 overlay 的入口，以及启动等待后最多两次只读版本查询，逐次保存回复并要求出现版本内容；录音和云端请求不自动重试。语法与三个模拟回复场景通过（首次成功、超时后成功、无版本内容不放行）。新启动脚本尚未部署，不能将用户重跑成功归因于该修改，也未据此认定超时根因。
- 22:59 用户贴回本地停录及回放结果：7.616 秒、238 包、1,949,696 字节，实时/文件 SHA-256 一致；能量基线最后有声 6.4 秒、尾静音 1.2 秒，`end_silence` 于 7.6 秒触发。停止 ACK 约 20.8 ms，至保存约 73.3 ms。用户反馈一句话后停录偏慢、背景噪声多、指令至提示音慢；记录为实时链路和停录机制已跑通，噪声条件下的体验仍未验收，回放完整性尚未得到明确确认。
- 已准备可选固定版本 Silero ONNX CPU VAD、独立 ARM64/Python 3.10 离线依赖与新阶段计时，复用已有编译产物以省去每轮 15.6 秒编译。Windows CPU 已完成真实模型静音与历史样本回放；机器人上新模型效果/耗时仍待实测。VAD 不会改变录音字节，是否额外去噪需现场样本对比。
- 新增模型适配、停录计时后的全量回归 **419 passed in 29.85s**；Python 3.10 AST、两个 Bash 语法检查、打包后真实 Windows CPU 回放与归档 CRC/摘要通过。已生成约 35.4 MB 的 `vad-test-v4.zip`，包含固定模型、许可证及离线 ARM64 wheelhouse，离线依赖解析通过。运行时只为音频客户端进程使用包内依赖。ARM64 上模型导入、噪声测试、复用编译后提示音等待均待用户操作回收。
- 23:16 用户贴回新版运行记录：明确使用本地 Silero、复用 `mic-stream-20261125_225923-R3HJJA/overlay`，首次版本查询成功；`endpoint-20261125_231600-R7Add4` 下录音 **3.360 秒**，`end_silence`，实时/落盘摘要一致，运行到回放。用户反馈背景声干扰减少、停止及时，记为本地 VAD 首轮现场体验通过；两次录音内容与环境不构成受控对照，不计算提速比例或准确率。
- 继续准备唤醒后 VAD 录音再请求 Omni 的组合：提取共用 ROS 麦克风适配，模型一次加载、逐轮重置；VAD 无语音时返回待机不请求云端，检测来源或完整性缺失时停止。新增软件回归覆盖状态重置、门限基线不代替神经 VAD、背景声不上传和分段计时保留。组合的新车端运行仍待验收，3 轮/60 秒限制保持；常驻与业务 `ask_human` 未记为完成。
- 新组合软件全量回归 **428 passed in 30.64s**；新启动脚本 Bash 语法、独立程序包入口和真实 Windows CPU 回放通过，已生成小型 `wake-vad-v5.zip` 更新包。新包复用已有模型、原生依赖和 C++ overlay，仅传新程序及脚本。下一轮现场验收为两次不同问题及一次唤醒后不说话；尚未补勾组合链路的真机通过。
- 23:26 用户完成组合验收：根目录 `wake-chat-20261125_232631-BSKS7D`，前两轮分别在 `turns/20261125T152639Z-260fc9dc26cb/` 与 `turns/20261125T152742Z-be0942d27298/` 完成不同问题的回答与播放，并回到本地待机；第三轮无有效语音，日志明确未请求云端，随后按 3 轮上限正常退出。组合链路这三个用例记为通过。
- 用户要求今日结束。此后仅整理记录、总结、版本和推送；连续待机仅做过代码查看，没有实现或部署。明日优先常驻及恢复、VAD 补测、`ask_human` 当前语义与最小离线语音路径，详见[今日收工总结](audio_progress_20261125.md)。

## 2026-11-26（音频：连续本地待机与恢复原型）

- 从已推送基线 `01c36a3` 开始，工作树干净。用户确认已通过 MobaXterm 连接 `10.4.199.161`；独立 SSH 认证未建立，实机步骤仍由已登录终端执行。
- 回收昨日三轮完整摘要：两轮 `answered`、一次 `skipped_no_speech`，第三轮目录为 `20261125T152819Z-e18133855507`。云端请求分别 5.189/6.679 秒，静音轮 5 秒检测后无云端调用；本次读取未显示串口占用。计时解释和逐轮字段见本地归档，不以两次样本计算统计性能。
- 成功更新 `origin/main` 引用到 `9f14af2`；增量文件和提交说明集中于导航标定、数据集工具及交付计划，没有音频接口改动。最新主线日志正文因 TLS/partial-clone blob 拉取失败尚未完整核对，本轮未合并主线或覆盖队友代码。
- 新增显式连续模式：同一空闲订阅不因 60 秒/3 轮退出，空闲不请求云端；已知暂时性云端错误或回答播放失败后返回本地待机，等待新的唤醒、新录音，不重放旧请求。认证、麦克风、模型或完整性错误仍退出留档。
- 连续模式复用已编译纯麦克风程序与本地 VAD，移除该模式的 900 秒 watchdog，加入驱动 PID/ROS 状态检查及取消时本地停止录音/关闭自建驱动的清理。后台、开机自启、SSH 断开后持续运行和播报打断未部署。
- 全量本地回归 **443 passed in 41.76s**，Bash 语法检查通过；[前台连续待机](continuous_voice.md)待实机验收超过 60 秒、超过 3 轮和 Ctrl+C 后串口释放。
- 随后用户完成 V6 前台验收：`wake-chat-20261126_204413-NVoiI3` 四轮 answered，轮间空闲 19.36/3.76/246.82 秒，第四轮后继续待机。Ctrl+C 后停止服务请求 success=True，fuser 无串口占用。前台持续唤醒与取消清理通过；真实网络恢复未验收。
- 同批回答出现日期错误和无定位/搜索工具却声称推荐附近商家或搜索的问题。新增逐请求本机时间上下文（Asia/Shanghai）和未接入工具的明确指令，逐轮保存上下文；机器人读到时间为 `2026-11-26T20:52:54+08:00`。改动不等于联网校时或事实正确性保证，需现场验证。
- 用户检查确认用户服务管理器 running、Linger=no；此前 `^[[200~` 报错是输入带控制字符，不能认定 systemctl 不存在。准备 V7 用户服务安装器，仅安装不自动启动或开机启用；改进 TERM 时客户端先清理、驱动后关闭的顺序。后台服务、SSH 断开、停止释放和开机启动仍按各自用例验收。
- V7 本地全量回归 **450 passed, 1 skipped in 33.19s**（跳过项为 Windows 无符号链接权限），真实 Bash 模拟子进程验证 TERM 关停顺序，Bash 语法检查、Python 3.10 AST 和打包入口检查通过。小型后台验收包已生成，复用现有模型/独立 runtime/纯麦克风编译产物；未在机器人安装或启用服务。
- 21:08 用户执行 V7 安装后的 start，systemd 拒绝启动：WorkingDirectory 的双引号被保留在路径中，报 path is not absolute。此前本地模拟未调用真实 systemd 解析器，不能替代服务语法验证。生成器改为 `WorkingDirectory=%h`（启动命令和资源均已使用绝对路径），安装前增加机器人 `systemd-analyze --user verify` 预检；原 V7 历史包保留。用户端将备份已有单元、仅修复该配置行，再验证/刷新/启动，后台问答仍待验收。
- 21:11 用户完成单元原地修复并通过真实 verify，服务启动后在 `wake-chat-20261126_211125-eqtEUo` 完成唤醒、VAD 录音、云端问答，正确回答 2026-11-26 星期四；用户确认“ok”。后台问答首轮与日期上下文通过，SSH 断开和 systemctl stop 后释放串口仍待测。用户要求后置连续多轮对话，先贯通整体。
- 已刷新并读取主线 `5dc4c45` 的 Day 5 记录及正式分工：12 月 3 日晚交付、11 月 30 日晚冻结已被采纳；G1 真实 T2 到点新帧有验收，主线已完成 142 帧标注、Stage-1 v2 训练及 10 张 ONNX/PyTorch 类别对齐。自训模型在 NPU 上运行及 G3/G4/G5 整体链路仍需各自验收。本轮只读取，未合并或修改队长文件。
- 开始准备静态照片与语音集成。当前域未发现相机图像话题；用户核实 `/dev/astra_s` 存在，已安装 astra_camera 的纯相机 launch 与 640×480 参数，原参数 `depth_align=false`。新增独立纯相机入口使用已有 component 并在运行时开启对齐，不覆盖厂商配置；单张 RGB 保存请求后新帧的时间、JPEG 摘要与路径，暂不调用云端、不形成巡检证据。9 项字节布局/新鲜度测试通过，真实相机启动、JPEG 编码与图片内容待现场验证。
- 用户随后确认单张拍照“是的没问题”，记为真实相机启动和当前照片内容人工通过；尚未回收具体图片路径与摘要，不填写虚构 capture_id。
- 准备 V8 同轮新照片问答：有效语音经 VAD 停录后，在相机域 0 请求新帧；独立系统 Python 子进程隔离音频 ONNX/NumPy 运行时，检查本轮目录、时间与完整 JPEG 摘要，再与录音发送到同一次 Omni 请求。无唤醒/无语音不拍照不上传，照片失败不降级成无图回答。前台联调前先停止现有用户服务，避免双程序抢占麦克风；旧后台服务配置保留。相关 78 项软件测试通过，真实照片+语音结果待验收，连续对话和主动询问未补勾。
- V8 全量本地回归 **472 passed, 1 skipped in 35.98s**（Windows 符号链接权限跳过），两个启动脚本语法、Python 3.10 AST、打包入口与归档完整性通过。已生成约 162 KB 的独立现场包，真实两次画面变化问答及静音用例仍待回收。
- 随后用户贴回 V8 现场结果：首跑 `wake-chat-20261126_214237-3lWxsi` 首轮完成，下一轮在录音提示前报 `alsa_playback_failed` 并退出；重跑 `wake-chat-20261126_214423-dfrmqZ` 连续两轮完成照片描述与播放，用户确认画面描述准确。固定顺序的真实照片+语音问答通过；偶发提示音播放失败待查，未将其解释为模型/拍照问题或认定具体 ALSA 根因。用户询问是否模型自主决定拍照，已核实当前每次有效语音后固定拍照，尚未启用工具调用。
- 用户明确将下一步改为原生按需工具调用，并要求预留队长巡检发现场景后主动询问是否需要帮助的接口。已实现 V9：首请求仅发送语音和唯一 take_photo 工具定义，模型选择直接回答或工具调用；校验完整空参数和响应身份，等 Response 完成再抓取新图并回填，同一会话续答。每轮最多一次，拒绝未知/重复调用；不使用本地关键词代替模型决策。图像提交采用 200 ms 人工静音载体，不重发用户语音，单独留档。服务器协议和模型真实选择仍待现场验收。
- 新建独立 `src/robotclaw/voice_inquiry.py` 与[队长接入契约](inspection_voice_interface.md)，约定 request_id/item_id/问题/照片/总超时与 answered/uncertain/no_response/busy/cancelled/error/not_configured 结果、按请求取消。保留人的原话与录音引用，不用模型回复充当人的回答，不虚填置信度；当前仅预留类型和校验，未接主动播报/收听执行器，未改队长巡检/规则/导航。
- 补充 ALSA 播放返回码/错误输出与接口错误 code/param 的脱敏记录；提示音失败且已安全停录时持续模式返回待机，未安全停止时退出，不重发录音。V9 全量本地回归 **513 passed, 1 skipped in 36.81s**，Bash 语法检查通过。现场“问日期不拍照、问眼前物品调用一次 take_photo”仍待验证，详见[按需工具说明](on_demand_camera_tools.md)。
- 按用户要求整理[11 月 26 日工作总结与进度对照](audio_progress_20261126.md)，刷新主线后仍为 `5dc4c45`。对照明确：连续待机、后台首轮及固定照片问答有实机记录，V9 待上机，主动询问执行器和离线语音未完成；连续对话后置。更新交付计划的当前状态及 11/27 建议安排，本次未执行新实机测试、提交或推送。
- 用户随后要求把开机自启列入明天清单，并按“先完成整体进度，后续再优化”排序后推送。新增[11/27 优先级清单](audio_tasks_20261127.md)：P0 依次为 V9 实机、主动询问与人的原话、队长单项联调、统一自启入口、最小离线语音及交接；P1 为影响闭环的 VAD/ALSA/启停稳定性，P2 为连续对话、打断、流式播放和性能体验。自启验收明确无需 SSH/命令、能唤醒及继续问答/按需工具、巡检询问接口就绪，并复用巡检相机避免重复占用。今天仅记录与归档，不启用自启、不重启机器人；按用户要求提交并推送音频分支。

---

## 2026-11-27（音频：V9 验收确认与主动询问候选版）

- 用户开工明确 V9 按需工具调用已完成实机验收，记为通过，不重复此关；会话路径尚待回收，不补造细节。
- 刷新 `origin/main=ae278ff`，新增修改集中于视觉/RKNN，没有改动当前语音接口；未合并主线。
- 完成单项主动询问执行器和 V10 候选包：本地缓存中文问题 → 本地 VAD 回答录音 → 当前录音的输入 ASR → 绑定请求、照片引用、人的原话、音频摘要及返回值。输入 ASR 不发送 response.create，不使用模型回复替代人类原话；静音不联网，故障/超时/取消与帮助意向分别记录。
- 增加单实例 busy、按 request_id 取消、采集预算与有界停止。仅为独立单项联调，不启动相机、导航或运动，跨进程队长调用、统一待机调度与开机自启仍待接。
- 全量本地回归 **539 passed, 1 skipped in 21.29s**，Python 3.10 AST、Bash 语法、独立入口和 ZIP 完整性通过。真实主动播报与转写尚待现场验证，G3/G4/G5 不补勾。详见[当日记录](audio_progress_20261127.md)与[单项操作](proactive_inquiry_check.md)。
- 22:13 用户两次 V10 结果均到达 ASR 配置检查后失败，`asr_configuration_not_confirmed`，保留回答 WAV 与失败 JSON。随后只握手诊断确认 ASR 模型正确回显、已关闭的 turn_detection 被服务端省略；原客户端要求该字段存在导致误判。V10.1 修正省略/null 兼容，仍拒绝显式非 null 或 ASR 配置不符，增加安全诊断与核对旧请求/音频摘要的单次旧录音复查入口。回归 **549 passed, 1 skipped in 34.34s**；真实输入转写与新完整询问轮仍待验收，没有将修复包计为现场成功。
- 22:23 用户贴回 V10.1 旧录音复查成功：`transcribed_saved_answer`，人的输入转写为“你能做什么？”，帮助意向 unknown。记录在 `results/audio-day1/asr-rechecks/20261127T142335Z-9fd9b1c6e310/asr-recheck.json`；明确复用旧录音且 inspection_evidence=false。ASR-only 接口返回已跑通，准确性待与原话核对；下一步新轮回答“不需要帮助”，验证完整询问与结果关联，不把旧录音复查当作 G3 新现场验收。
- 22:25 用户贴回 V10.1 新询问否定用例成功：answered，输入原话“不需要。”，declined_help，error_code=null。记录为 `wake-chat-20261127_222540-1JmqyU/inquiries/20261127T142544Z-eeb954fe3e45/inquiry.json`；仍为 manual-audio-check、inspection_evidence=false。需要/未知/静音、问题清晰度及队长真实场景关联分别待验收，继续接单控制器调用入口，不据此宣称 G3/G4/G5 已整体完成。
- 22:27–22:28 用户补回“我需要帮助。” answered/needs_help、“我不知道。” uncertain/unknown、两次静音 no_response/unknown。记录与原始摘要见[当天总结](audio_progress_20261127.md)，重复粘贴的否定结果不重复计数。四类均有新轮结果；主观清晰度与完整审计 cloud_attempted 字段未单独回收，不编造听感或计费数据。
- 新增 V11 前台统一控制器候选：本地唤醒/V9 按需工具与巡检询问共用单一麦克风，IPC 线程不调用 ROS/声卡；原子所有权、busy、匹配取消、客户端断开及近期 ID 不重播。Linux 同机同用户 Unix socket 由启动前自检验证，Windows 用 socketpair 做真实协议检查。增加启动设备锁并关闭子进程继承，避免重复启动或残留锁。队长旧 ask_human/Agent/融合未改，真实照片关联、组合部署、自启及离线回答仍待各自验收。操作见[统一入口](unified_voice_controller.md)。
- V11 最终全量本地回归 **565 passed, 1 skipped in 33.73s**，独立客户端入口、Python 3.10 AST、Bash 语法与 ZIP 完整性通过。`voice-controller-v11.zip` 候选已生成，待机器人启动前 IPC 自检及同进程询问/唤醒组合验证；本次不自动设置自启，也没有将本地协议测试当成 Linux 内核或整机验收。
- 22:51–22:52 用户贴回 V11 原生 IPC 自检和同进程组合成功：跨终端请求 `232ba6e34c74405a9437468129a8d555` returned answered/needs_help，随后一轮静音不请求、一次唤醒直接问答完成。根目录 `wake-chat-20261127_225109-k3RIhf`，仍为 manual-controller-check，不补 G3 场景验收。Ctrl+C 后 fuser 无麦克风占用；Linger=yes，旧服务 inactive/disabled。新视觉问题、busy、取消和真实照片关联仍待验收。
- 已准备冻结 V11 的自启辅助包，使用专用服务入口、设备等待、原生 systemd 检查、私有备份和按摘要回退；安装/启用为明确命令，不替换已验收应用与 Key 配置。本地回归 573 passed、1 skipped，发布前定向 9 passed；实际后台部署、退出 SSH 和冷启动尚待用户执行。详见[自启说明](voice_autostart_v11.md)。
- 随后用户回复“可以都验证过了”：按本轮安排将新后台运行、关闭全部 SSH 后仍可唤醒、重新开机后无需启动命令即可唤醒记为用户确认通过，不再重复此关。未提供新增日志、次数、耗时或断电方式，不据此补重启后视觉、真实巡检场景、多次独立断电冷启动或 G5 离线通过。
- **收工撤回重启后应答通过的判断。** 用户随后澄清首次唤醒有提示音无回答、之后无提示；服务 failed/退出 2/NRestarts=0。两个 boot（a310f08e…、38f56652…）都开始 ACK 成功但没有 PCM，STOP ACK 成功后因缓冲为空返回失败，掩盖首包超时并导致进程退出。未到云端请求；串口 USB 身份正确，真正无数据原因待查。用户要求今日停止修复并总结 push，故没有部署补丁或继续离线模型。明天从[接续记录](audio_resume_20261128.md)继续，先修此问题，再推进真实巡检关联和离线交付。
