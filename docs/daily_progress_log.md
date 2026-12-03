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

## 2026-11-24（Day 3：G1 溯源抓拍、宿舍 SLAM 建图、IMU 零偏 ZUPT 与 11/25 算法方案定案）

### 1. G1 软件前置能力、语音否定边界与成组 RGB-D 采集工具（`7cba06e`）
- **帧新鲜度、对齐校验与拍照溯源**：
  - [src/robotclaw/backends.py](../src/robotclaw/backends.py) 与 [src/robotclaw/ros2_transport.py](../src/robotclaw/ros2_transport.py) 为 `RgbdFrame` 新增 `depth_frame_id` 传递；
  - [src/robotclaw/ros2_claw.py](../src/robotclaw/ros2_claw.py) 新增运动完成时间戳 `_last_move_completed_at` 拦截旧帧（`camera_frame_not_fresh`）、`depth_align_required` 坐标系对齐校验（`rgbd_frame_misaligned`），以及每次取证自动持久化 `_rgb.png` / `_depth_mm.png`（含 `capture_id`、`rgbd_skew_s`、`depth_aligned`、地图/清单/配置 SHA256 与 Git Commit 溯源，无模型时亦落盘原始证据）。
- **语音否定/含糊边界补强**：[src/agent/rules.py](../src/agent/rules.py) 与 [tests/test_rules_human.py](../tests/test_rules_human.py) 新增 `"不大正常"`、`"不够安全"`、`"不敢说安全"`、`"未确认安全"`、`"说不清"`、`"正常吧"`、`"不对劲"` 等 11 条否定/含糊守卫单测。
- **成组原始 RGB-D 采集工具**：新增 [scripts/capture_rgbd.py](../scripts/capture_rgbd.py)，支持按 `scene/target/condition/group` 成组采集并写入 `manifest.jsonl`。

### 2. 宿舍真实环境 SLAM 建图与首批原始 RGB-D 采图（真机实测）
- **建图成果**：在 `slam:=True` 下完成宿舍区真实环境建图并保存 [maps/dorm_map.yaml](../maps/dorm_map.yaml) 与 [maps/dorm_map.pgm](../maps/dorm_map.pgm)（`122 × 95 @ 0.05 m/pix`，`origin: [-3.44, -2.46, 0]`）。
- **首批成组 RGB-D 样本**：实机采集 4 组共 **12 帧** D2C 对齐原始 RGB-D 样本存放在机载 `~/evibot/results/rgbd_captures/`（已加入 `.gitignore` 避免大文件入库），验证低矮白色拖鞋在 `0.146 m` 高 N10P 雷达下不可见、但可被 Astra S 深度相机稳定测距（`0.559 m` – `1.746 m`）。

### 3. IMU 零偏漂移根因定位与 ZUPT 滤波 + MPPI 调优（`99720af` / `31981a5` / `0ead881` / `8c20893`）
- **静止漂移根因与 ZUPT 修复**：排查定位漂移发现原厂 `/imu/data_raw` 存在约 `-0.00319 rad/s` 陀螺 Z 轴零偏，导致 EKF（`imu0` 开 `yaw: true`）静止每分钟累积约 `-11°` 偏航并干扰 AMCL；新增 [scripts/imu_bias_filter.py](../scripts/imu_bias_filter.py) 与 [config/s100_plus_ekf.yaml](../config/s100_plus_ekf.yaml)，配合 `/amcl_pose` 的 `TRANSIENT_LOCAL` QoS 修复，实机静止零偏漂移验证 `dyaw = 0.00000`。
- **RK3588S MPPI 与 `T2` 单点受控到达**：将 MPPI 采样调优为 `600 × 32` 适配 RK3588S 20 Hz 算力、收窄 `GoalAngleCritic.threshold_to_consider: 0.22` 与 `yaw_goal_tolerance: 0.14`；在 `slam:=False`（AMCL）下标定真实 `T2`（`fallen_cup`）坐标 `(1.053, 0.111, 1.320)` 写入 [data/checklist_dorm.yaml](../data/checklist_dorm.yaml)。
- **G1 受控单点导航取证实跑记录（`0ead881`）**：`verify_ros2_nav2.py --mode smoke --nav-goal 1.053 0.111 1.250` 成功自主导航到达（`reached=True, cost=5.837 s, final_pose=(1.057, 0.123, 0.881)`），获取运动后新帧 `fallen_cup_20261124_210050_0001`（`rgbd_skew_s = -0.007827 s, depth_aligned=True`）并正确记录 `L3_未确认 / vision_backend_unavailable`；随后收紧 `yaw_goal_tolerance` 至 `0.14` 并将到点静止稳帧等待 `dwell_ms` 提至 `650 ms`（`8c20893`），复测时发现底盘受急停复位及电池电压降至 `22.861 V`（7S LiFePO4 欠压区间）影响锁止且机载随后离线，转入离线推进与充电收尾。

### 4. `11/25` 算法配置方案定案、G1 自主巡检预检与视觉类别契约冻结（离线完成）
- **算法方案与多源边界**：新增 [config/s100_plus_algorithm.yaml](../config/s100_plus_algorithm.yaml) 并在 [src/agent/agent.py](../src/agent/agent.py) 实现 `fusion.mode: "rule_cross"`（不虚构 DS mock 概率 mass，与 DS 冲突分开验收，保留视觉置信度门槛 `0.92`）与 `nbv.mode: "heuristic_pose_cost"`（如实声明为启发式位姿/转向/稳帧代价排序，不冒充已验证实机 EIG）。
- **G1 自主巡检启动预检守卫**：[scripts/verify_ros2_nav2.py](../scripts/verify_ros2_nav2.py) 默认清单改为 [data/checklist_dorm.yaml](../data/checklist_dorm.yaml) 并新增 `validate_agent_preflight`，在地图、模型、类别、算法溯源、实机标定（拒绝 `placeholder_pending_slam_map` / Gazebo `checklist_12.yaml`）或任一传感器缺失时原地拒发车（返回退出码 `2`）。
- **视觉正常标签、类别规范与真机预检验证（`1d91d51`）**：[src/robotclaw/rknn_vision.py](../src/robotclaw/rknn_vision.py) 补齐 `TARGET_NORMAL_LABELS["fallen_cup"] = "cup_dry"`；新增 [config/yolo_classes.yaml](../config/yolo_classes.yaml) 冻结 Stage-1/Stage-2 类别；[tests/test_algorithm_config.py](../tests/test_algorithm_config.py) 覆盖全部新增约束，车机同步 `1d91d51` 后实跑 `python3 -m pytest -q` 通过 `276` 项（`8.96 s`），并在真机传感器在线下实测 `--mode agent --item-id T1` 零轮动触发 `[Preflight] FAIL: uncalibrated_item_pose:T1; model_path_missing_or_not_found; class_names_missing`。

### 5. 充电期静止采样扩容与防泄漏数据划分工具收尾
- **正常态样本补齐与回传**：插电充电（`/PowerVoltage` 从 `22.861 V` 回升至 `24.146 V`）期间零轮动补采 `g02_fallen_cup_normal`（5 帧，直立纸杯）与 `g04_floor_obstacles_normal`（5 帧，有桌椅无前景散落物过道），全天累计 **6 组共 22 帧** D2C 对齐 RGB-D 原始样本并已同步回传至本地 `results/rgbd_captures/`。
- **防泄漏数据集划分脚本**：新增 [scripts/prepare_yolo_dataset.py](../scripts/prepare_yolo_dataset.py) 与 [tests/test_dataset_prep.py](../tests/test_dataset_prep.py)，严格以 `(scene, target, condition, group)` 整组切分 `train/val/test`（`zero_group_leakage: true`）并生成 `data.yaml` 与 `split_manifest.json`；收尾已优雅停机释放车机全部 ROS 进程，次日满电后继续 `T2` 居中复测、`T1/T3/T4/T5` 标定及补充采样。

---

## 2026-11-25（Day 4：运动链路根因排障、`T1–T5` 全点位 `AMCL` 标定与 `G1` 居中验收闭环）

### 1. 手柄正常而 ROS `/cmd_vel` 失效排障与恢复
- **根因排查**：先用纯串口帧直驱 `/dev/wheeltec_controller` 验证 STM32 C50C 正常响应并运动（`Flag_Stop=1, vx=160 mm/s`），再用独立启动的 `wheeltec_robot_node` 发布 `/cmd_vel` 实测移动 `6.74 cm`，同时捕获 `[RTPS_TRANSPORT_SHM Error] Failed init_port fastrtps_port7411: open_and_lock_file failed`。定位原因为此前多次重启遗留的陈旧 ROS 后台节点与 `/dev/shm/fastrtps_*` 共享内存锁冲突干扰了 DDS 话题投递。
- **修复验证**：彻底清理残留进程与 `/dev/shm/fastrtps_*` 后用 `setsid -f` 重启干净 `AMCL + Nav2` 定位栈，运动控制恢复正常。

### 2. `3D` 悬空防碰撞实测与 `T1–T5` 全清单 `AMCL` 实测标定
- **悬空衣物安全刹停实证**：首轮发车执行 `T2` 时，椅子侧垂下的灰色衣物高于 `0.146 m` 单线雷达扫描面（雷达报 `front_min_m = 0.583 m`），Astra S 深度相机在 `0.443 m`（`< 0.50 m` 安全线）实时触发 `safety_aborted:depth_obstacle_too_close:0.44m` 原地刹停，实机验证了单线雷达+深度相机互补防撞红线。
- **全清单 `T1–T5` `AMCL` 实机标定**：在 `slam:=False`（`maps/dorm_map.yaml`）下完成全部 5 个真实靶标观察位标定并写入 [data/checklist_dorm.yaml](../data/checklist_dorm.yaml)（`coord_status` 全量为 `amcl_calibrated`）及 [config/s100_plus_algorithm.yaml](../config/s100_plus_algorithm.yaml)：
  - `T1`（过道散落物 `floor_obstacles`）：`(0.119, -0.135, 1.634)`
  - `T2`（倾倒水杯 `fallen_cup`）：`(0.841, -0.175, 1.312)`
  - `T3`（带灯排插 `heater_appliance`）：`(-0.669, 0.007, -1.565)`
  - `T4`（桌面人员 `person_lying`）：`(1.144, 0.045, -1.493)`
  - `T5`（门口通道 `corridor_passage`）：`(-1.870, -0.413, -2.415)`

### 3. `G1` 自主导航 `T2` 居中稳帧验收与全目标 RGB-D 数据集扩充（`G2` 深度域实测）
- **G1 自主到达与居中取证闭环**：关停物理手柄后从过道起点 `(0.025, -0.218, -0.117)` 自主发车 `CAREFUL (0.25 m/s)` 导航至 `T2 (0.841, -0.175, 1.312)`，耗时 **`5.182 s`** 到达 `(0.843, -0.163, 1.173)`，`650 ms` 稳帧后终值姿态 `(0.843, -0.164, 1.340)`（航向偏差仅 `1.6°`）；获取新帧 `fallen_cup_20261125_230634_0001`（`rgbd_skew_s = 0.045 s, depth_aligned=True, depth_min_m = 0.845 m, occlusion = 0.0044`），目视确认倒地黄色纸杯清晰居中无模糊。
- **全目标 RGB-D 采集扩充**：今晚新增 **7 组共 35 帧**对齐 RGB-D（`g05_fallen_cup_abnormal`、`g06_floor_obstacles_abnormal`、`g07_heater_appliance_abnormal` 亮红灯、`g08_heater_appliance_normal` 灭灯、`g09_person_lying_normal`、`g10_corridor_passage_normal`、`g11_fallen_cup_occluded` 含杯口深色水渍 + 拖鞋半遮挡），累计 **13 组 57 帧**已全部回传本地并由 [scripts/prepare_yolo_dataset.py](../scripts/prepare_yolo_dataset.py) 切分完毕（`train=41 / val=8 / test=8, zero_group_leakage=True`）。
- **Astra S 深度有效域实测（G2）**：基于 13 组实采 16-bit 深度图统计，`0.4–2.0 m` 近中距靶标场景（`g01_fallen_cup`、`g06`、`g07`、`g11`）有效深度占比 `0.455–0.504`（`min = 0.531–0.900 m, p50 = 1.168–1.438 m`）；面向 `> 2.2 m` 远距过道/门口场景（`g01_floor_obstacles`、`g10`）时 `0.4–2.0 m` 有效占比降至 `0.058–0.295` 且出现 `23,121–43,531` 个 `> 4.0 m` 远距拖尾像素（最高 `7.13–9.51 m`），实证将 `DepthSafetyEstimator(0.4, 2.0)` 严格限定在 `0.4–2.0 m` 有效域、超域场景仅作 RGB 识别并标记深度不可用。
- **安全收尾**：全部车端 ROS 节点与 `/dev/shm/fastrtps_*` 已优雅停机清理。

---

## 2026-11-26（Day 5：数据扩采与 142 帧精标、防泄漏分层升级、RTX 4050 首版训练与 ONNX 对齐）

### 1. 排期对齐与数据集工程加固（`9e472fc` / `4325fba` / `9f14af2`）
- **排期更新**：采纳队员 `delivery_plan_20261125.md` 提案更新 [分工清单.md](分工清单.md)，按 **12 月 3 日晚交付 / 11 月 30 日晚冻结候选版** 倒排推进。
- **消除增量分裂残留与类别分层失衡**：修复 [scripts/prepare_yolo_dataset.py](../scripts/prepare_yolo_dataset.py) `--copy-images` 重跑时未清旧文件导致 13 张跨集重叠残留的缺陷，新增旁路 `_rgb.txt` 标签同步、未标注样本核查，以及按组内真实标注类别签名分层分配（保证全类别覆盖 `train/val/test` 且 `zero_group_leakage=True`）；新增本地快速标注工具 [scripts/annotate_yolo.py](../scripts/annotate_yolo.py)。

### 2. 真机 RGB-D 扩采（累计 30 组 142 帧）与全量标注
- **车端补采收齐**：在 `depth_align=true` 下补采 **17 组共 85 帧**（`g12–g16` 纯泼水、`g17–g19` 直立黄杯/黑保温杯、`g20–g21` 倒地与半遮挡远距对照、`g22–g24` 运动鞋/背包/低矮双盒障碍、`g25–g26` 空过道正常负样本、`g27–g28` 堵门与关门 Stage-2 备采），全库达 **30 组 142 帧**并全部回传至本地 `results/rgbd_captures/`，车端 ROS 进程与临时压缩包已全部清理（`ALL_STOPPED`）。
- **全量人工精标与切分**：完成 **142/142** 张 Stage-1 边界框与明确空背景标注（`unlabeled=0`），按类签名分层切分为 **`train=86 / val=28 / test=28`**（`train`：`cup_dry` 15 / `fallen_cup` 20 / `water_spill` 20 / `floor_obstacle` 66 / 空背景 10；`val`：`5/5/5/15` + 空背景 5；`test`：`10/3/5/20` + 空背景 5）。

### 3. RTX 4050 Stage-1 YOLOv8n 训练、排障迭代与 ONNX 一致性校验（`eb9f179`）
- **脚本与基线排查（`v1 -> v2`）**：新增 [scripts/train_yolo_stage1.py](../scripts/train_yolo_stage1.py)（训练产出纳入 `.gitignore` `results/yolo_runs/`）。首版 `stage1_v1`（74 轮早停，`val mAP50=0.742` / `test mAP50=0.603`）经逐组盘查发现两处问题：① `g12` 5 帧纯泼水误存为空标签污染了 `water_spill`；② Ultralytics 默认 `erasing=0.4` 擦除了低对比度水渍；③ 初始一致性对比给 `.predict()` 误传了 RGB 顺序导致虚报 `0.0`。
- **`stage1_v2` 训练与验证实测（`epochs=120`, `amp=False`, `erasing=0.0`, `train_elapsed_s=371.23 s`）**：
  - **`val`（28 张）**：`mAP50` 由 `0.742` 跃升至 **`0.961`**（`mAP50-95=0.694`，`cup_dry=0.995`、`fallen_cup=0.962`、`water_spill=0.995`、`floor_obstacle=0.892`）；
  - **独立冻结 `test`（28 张）**：`mAP50` 由 `0.603` 提升至 **`0.779`**（`P=0.958`、`R=0.688`，`cup_dry=0.995`、`fallen_cup=0.995`、`floor_obstacle=0.745`、`water_spill=0.381` 在 `conf>=0.50` 下仍偏保守），5 张空背景 **`0` 误报**；
  - **ONNX 导出与端侧接口验证**：导出静态 `opset=12` `stage1_v2_yolov8n.onnx`（`(1, 8, 8400)`），通过 [RknnVisionBackend](../src/robotclaw/rknn_vision.py) 在 10 张 `val` 图上与 PyTorch `.pt` 对比实现 **`10/10 (100%)`** Top-1 类别一致（本机 CPU ONNX 延迟 `p50=62.70–66.33 ms`、`p95=85.85–97.26 ms`），并生成仅来自 `train` 集的 50 张 RKNN INT8 校准图清单 `calib_images_train_only.txt`。
- **全量回归验证**：`E:\evibot_train\.venv\Scripts\python.exe -m pytest -q` 通过 **`280 passed, 34 subtests passed in 22.54s`**。

---

## 2026-11-27（Day 6：视觉语义与遮挡修复、RK3588 混合量化导出及 S100 Plus NPU 实测）

### 1. 视觉语义安全门控、跨靶标隔离与真实画面遮挡估计（`7478a66`）
- **修复 [src/robotclaw/rknn_vision.py](../src/robotclaw/rknn_vision.py) 三处语义/遮挡缺陷**：
  - 新增 `ABSENCE_IS_CLEAR_TARGETS`（仅 `floor_obstacles` 与 `corridor_passage` 允许在“无检出且画面清晰、深度遮挡 `< 0.20`”时输出 `<target>_clear`；需要实体确认的靶标或被遮挡/暗帧一律输出 `not_detected` / `occluded`，严禁把暗镜头/遮挡伪装为安全）；
  - 新增 `_partition_detections_for_target` 将异靶标背景框隔离至 `scene_graph["context_detections"]`（避免 `T1` 拍到 `cup_dry` 或 `T2` 拍到 `floor_obstacle` 污染当前目标判据）；
  - 新增 `assess_visual_frame_quality` 与 `_max_subthreshold_hazard_score`，融合亮度均值/方差、Laplacian 清晰度及 `DepthSafetyEstimator` 遮挡率替代原硬编码 `0.05/0.15`，并对存在 `>= 0.25` 亚阈值风险分数的画面封顶 `clear_confidence < 0.85`。
- **PC 离线端到端回归（[tests/test_backends_fallback.py](../tests/test_backends_fallback.py)）**：接入真实 `stage1_v2_yolov8n.onnx` + [config/s100_plus_algorithm.yaml](../config/s100_plus_algorithm.yaml) + [data/checklist_dorm.yaml](../data/checklist_dorm.yaml) 实测 `T1 g25/g26 -> L0_掠过`、`T1 g07 -> L3_未确认`、`T1 g19 -> L0_掠过`、`T5 g10 -> L1_抵近`、`T2 g01 -> L3_未确认` 及全暗遮挡帧 `status="occluded", occlusion=0.85`。

### 2. Ubuntu 22.04 虚拟机 RKNN 混合量化导出与模拟器对齐（`b68ff8f` / `6bb0a90` / `ae278ff`）
- **排障与导出工具链**：在宿主机为 VirtualBox `evibot-humble` 开启 `AVX/AVX2`（临时关闭 `VirtualMachinePlatform` 与 VBS）解决 `rknn-toolkit2 2.3.2` `libcpputils2.so::sum_p_n` `Illegal instruction`；新增 [scripts/export_rknn_stage1.py](../scripts/export_rknn_stage1.py)、[scripts/compare_onnx_rknn.py](../scripts/compare_onnx_rknn.py) 与 [tests/test_rknn_export_and_parity.py](../tests/test_rknn_export_and_parity.py)。
- **解决 YOLOv8 纯 INT8 量化坍缩**：纯 INT8 将 `[0..640]` 坐标与 `[0..1]` 类别概率合并量化（`scale=2.99`）导致概率全归零；切换为 **`hybrid_head`**（主干/Neck `asymmetric_quantized-8`，仅 `/model.22` 检测头尾部及 `output0-rs`/`output0` 共 39 个张量保留 `float16`），使用 50 张仅来自 `train` 集的 640×640 letterbox PNG 校准生成 `stage1_v2_rk3588_int8.rknn`（`sha256: 2802084ed4e01334019e65404c38b12a1fb7534819f49586299d2e9d90305837`）及 `rknn_manifest.json`（`rknn_toolkit2_version: 2.3.2`, `train_only_verified: true`）。
- **VM 模拟器对齐（`rknn_toolkit2_simulator:hybrid_head`, `conf=0.45`）**：
  - `val`（28 张）：Top-1 与语义状态一致率均为 **`26/28 (92.86%)`**，22 个匹配框 `mean_iou=0.9841`（`min=0.944`）、`mean_abs_conf_diff=0.0071`（2 例漂移均为 `g16` ONNX 漏检而 RKNN 检出 `water_spill`）；
  - `test`（28 张）：Top-1 与语义状态一致率均为 **`28/28 (100.0%)`**，27 个匹配框 `mean_iou=0.98`（`min=0.9481`）、`mean_abs_conf_diff=0.031`。

### 3. S100 Plus 真机 RK3588 NPU 部署实测与 L1 路线几何复核（`44d2124`）
- **无 `onnxruntime` 板端冻结比对方案**：车端未装 `onnxruntime`，在 [scripts/compare_onnx_rknn.py](../scripts/compare_onnx_rknn.py) 新增 `--dump-onnx-ref` / `--onnx-ref-json` 支持从 PC 导出冻结 ONNX 参考输出至真机执行 1:1 `--runtime npu` 实测。
- **S100 Plus 真机 NPU 实测（`rknnlite_npu`, `rknn-toolkit-lite2 2.3.2`, `librknnrt 2.3.2`, `RKNN Driver 0.9.8`, `warmup=5`, `conf=0.45`）**：
  - **`val`（28 张）**：Top-1 与状态一致率 **`26/28 (92.86%)`**，22 框 `mean_iou=0.9857`（`min=0.9604`）、`mean_abs_conf_diff=0.0059`（2 例漂移仍为 `g16` NPU 检出 `water_spill`）；NPU 纯推理 **`p50=28.513 ms / p95=30.247 ms / mean=28.934 ms`**，含前后处理+深度端到端 **`p50=44.577 ms / p95=47.127 ms / mean=45.465 ms`**；
  - **`test`（28 张）**：Top-1 与状态一致率 **`28/28 (100.0%)`**，26 框 `mean_iou=0.9763`（`min=0.9174`）、`mean_abs_conf_diff=0.0326`（仅 `g19` 边界框数差异，双方均为 `cup_dry / clear`）；NPU 纯推理 **`p50=28.830 ms / p95=29.975 ms / mean=28.651 ms`**，端到端 **`p50=45.590 ms / p95=46.791 ms / mean=45.262 ms`**；
  - **`RknnVisionBackend` 生产类真机加载冒烟**：`g01` → `anomaly_detected`（`fallen_cup=0.934`）、`g02` → `anomaly_detected`（`floor_obstacle=0.952/0.926`, `depth=0.853 m`）、`g19` → `clear`（`cup_dry=0.69/0.479`, `depth=1.0 m`）。
- **L1 备选视点地图净空核查与回归验证**：在 [maps/dorm_map.pgm](../maps/dorm_map.pgm)（`122×95 @ 0.05 m/pix`）核对 [data/checklist_dorm.yaml](../data/checklist_dorm.yaml) 全部 `T1–T5` 主位姿与 L1 `alt_views`，所有点均位于已知自由栅格（`px=254`、`0.25 m` 半径内障碍与未知像素均为 `0`，`T1 main` 距墙 `0.354 m`，`T2–T5` 主位姿及 `alt_views` 距墙 `0.652–0.791 m`）；实车 L1 移动取新帧联调按排程于 `11/28` 执行。
- **双端全量回归**：宿主机 `E:\evibot_train\.venv\Scripts\python.exe -m pytest -q` 通过 **`289 passed, 34 subtests passed in 23.43s`**；S100 Plus 车端 `python3 -m pytest -q` 通过 **`288 passed, 1 skipped in 10.23s`**（缺失 `.onnx` 的离线 E2E 用例安全跳过）。

---

## 2026-11-28（Day 7：G3 多源契约合入、静态零轮动 `T3` IoT 与 `T4` 真实语音 IPC 联调）

### 1. 多源契约接入与 `T4` 融合阈值修正（`9102709`）
- **语音 IPC 与跨模态 Adapter 落地**：从队友分支 `origin/codex/audio-day1`（`78eb269`）正式合入 [src/robotclaw/voice_inquiry.py](../src/robotclaw/voice_inquiry.py)、[src/robotclaw/voice_inquiry_ipc.py](../src/robotclaw/voice_inquiry_ipc.py) 与 [tests/test_voice_inquiry_port.py](../tests/test_voice_inquiry_port.py)；在 [src/robotclaw/ros2_claw.py](../src/robotclaw/ros2_claw.py) 新增 `VoiceInquiryAudioBackend`（单次原子 IPC 播报+收音、POSIX 真机原图 SHA-256 绑定、`needs_help`/`uncertain`/`no_response`/`busy`/`error` 归零拦截）、`Ros2RobotClaw.set_active_item()` 与逐条 `iot_queries`/`iot_simulated`/`voice_inquiry` 溯源落盘。
- **IoT 与 POMDP 边界修复**：在 [src/robotclaw/backends.py](../src/robotclaw/backends.py) 补齐 `InMemoryIotBackend` 未来时间戳与 `NaN` 校验（`max_future_skew_s=5.0`, `iot_reading_future_timestamp`, `is_simulated=True`）；在 [src/agent/fusion.py](../src/agent/fusion.py) 修复 `T4`（`prior_normal=0.40`）在 `belief_pomdp` 下肯定回答似然 `0.94` 仅得后验 `0.9126 < 0.92` 的数学阈值缺陷（调至 `0.95` 得 `0.927 >= 0.92`，不伪造 `AskHumanResult` 置信度）。
- **联调脚本与离线回归**：在 [scripts/verify_ros2_nav2.py](../scripts/verify_ros2_nav2.py) 接通 `build_simulated_iot_backend` 及 `--conf-threshold`/`--voice-port`/`--iot-scenario` 等 CLI 参数；新增零轮动静态检查脚本 [scripts/verify_g3_static.py](../scripts/verify_g3_static.py) 与 [tests/test_g3_multisource_integration.py](../tests/test_g3_multisource_integration.py)。宿主机 `pytest -q` 通过 **`312 passed, 34 subtests passed in 22.25s`**。

### 2. S100 Plus 真机静态零轮动相机 + NPU + `T3` 模拟 IoT 联调
- **现役服务兼容环境确认**：真机 `evibot-voice.service` 在 `ROS_DOMAIN_ID=0, ROS_LOCALHOST_ONLY=1` 下通过 `camera_only.launch.py` 占用 `/dev/astra_s` 发布 `/camera/color/image_raw` 与 `/camera/depth/image_raw`（`640×480 @ 30Hz, depth_align=True`），`@evibot.voice.inquiry.1000` 状态 `idle`（后续拉起底盘/Nav2 须传 `launch_camera:=false` 并保持同域以免双驱动冲突）。
- **真实相机 + RKNN 静态出帧冒烟**：`verify_ros2_nav2.py --mode smoke` 挂 `stage1_v2_rk3588_int8.rknn` 成功在真机跑通真实 RGB-D 采集与 NPU 推理（`fallen_cup_20261128_154601_0001`, `depth_aligned=True`, `rgbd_skew_s=-0.004575`）。
- **`verify_g3_static.py --mode t3-iot` 实测（`PASS=12, FAIL=0, SKIP=1`）**：
  - 真机相机 `fallen_cup` 观测对齐正常（`rgbd_skew_s=-0.002466`），底盘/雷达显式标注 `SKIP (static_zero_wheel_mode_no_chassis_motion)`；
  - `T3` 真机相机未检出 `heater_appliance` 时注入 5 类模拟 IoT（`normal / abnormal / stale / missing / future`），全部正确识别故障边界并标注 `iot_simulated=True`，即使 `iot=normal` 也因视觉未确认而全部收口 **`L3_未确认`**（未出现仅凭 IoT 结案）；
  - 单独隔离标注 `visual_source=controlled_reference_frame` 下完成 [config/s100_plus_algorithm.yaml](../config/s100_plus_algorithm.yaml)（`rule_cross`）5 场景闭环核验：`normal -> L2_交叉`，`abnormal/stale/missing/future -> L3_未确认`。

### 3. S100 Plus 真机 `T4` 真实语音 IPC 交互实测（三轮闭环）
在 `verify_g3_static.py --mode t4-voice` 下复用实机 `evibot-voice.service` 完成三轮真实图像 SHA-256 绑定（`scene_verified=True`）与播报/麦克风收音全链路验证（每轮 `PASS=2, FAIL=0, SKIP=1`）：
1. **静默超时保护**（`20261128T075448Z-5be97483bc7e`）：播报 `6.47 s` + `5.0 s` 收音（`ch0–ch5` 底噪峰值 `0.048–0.076`, `voiced_ms=0`）→ 返回 `status="no_response"`, `help_state="unknown"` → 收口 **`L3_未确认`**。
2. **重复句未知语义拦截**（`20261128T075751Z-2a1f59c0542c`）：提示音后人声回答（`voiced_ms=1400`, `rms=0.0461`, `peak=0.5899`, ASR `"需要帮助，需要帮助。"`）→ V11 返回 `status="uncertain"`, `help_state="unknown"` → `rules.human_normal=False` → 收口 **`L3_未确认`**。
3. **单句“不需要帮助”安全防线实证**（`20261128T075941Z-0a9ff6eef559`）：人声回答（`voiced_ms=960`, `rms=0.0214`, `peak=0.2630`, ASR `"不需要帮助。"`）→ V11 精确匹配返回 `status="answered"`, `help_state="declined_help"`，`rules.human_normal` 因无正常确认语义仍拦截为 `False` → 收口 **`L3_未确认`**。

### 4. G3 联调暴露问题、范围锁定与下一步（待双人安全窗口执行 `Step 2B`）
- **暴露的联调对齐项**：① `help_answer()` 精确单句白名单与 `rules.human_normal()` 正常词集合存在交集差异，需与队友约定跨模块安全语义或复合问答策略；② 当前语音输入 ASR 使用云端 `qwen3-asr-flash-realtime`（`cloud_attempted=true`），需在 `11/30` 冻结 `G5` 离线版前配齐纯离线 ASR/兜底路径；③ 当前 `stage1_v2` 未包含 `heater_appliance`/`person_lying` 类别，真机静态暂以 `L3_未确认` 如实记录。
- **G3 交付范围与次步**：继续以 [data/checklist_dorm.yaml](../data/checklist_dorm.yaml) `T1–T5` 推进（若 `11/30` 冻结前 `stage2` 未齐备则按分工清单第七节收缩为 `T1/T2/T5/T4` 等 3–5 项实模覆盖目标）；**下一步**待双人安全窗口就位（检查电池电压、拔充电线、持物理手柄急停）后，带 `launch_camera:=false` 拉起底盘/雷达/Nav2 执行 **`Step 2B`（`T1` L0、`T2` L1 真实底盘换位+动作后新帧录像与 `T3` `rule_cross` 实车联动）**。

### 5. Stage-2 补采（`g29–g42`）、`stage2_v4` 训练收敛与 S100 Plus RK3588 NPU 真机部署
- **增量采集与数据集规范化（[scripts/prepare_yolo_dataset.py](../scripts/prepare_yolo_dataset.py)、[scripts/train_yolo_stage1.py](../scripts/train_yolo_stage1.py)、[tests/test_dataset_prep.py](../tests/test_dataset_prep.py)）**：
  - S100 Plus 真机新采 `g29–g42` 共 **14 组 / 70 帧**（覆盖 `power_on`、`power_off`、`person_lying` 及 `corridor_passage` 正常/异常场景），累计真机库 **44 组 / 212 帧**；
  - 经 `stage2_v1`–`stage2_v3` 消融定位并清理两类标签冲突：① 剔除引发全背景误报的关闭木门 `g28` 与大面积背景镂空框 `g38`；② 利用 [src/robotclaw/rknn_vision.py](../src/robotclaw/rknn_vision.py) `TARGET_SPECIFIC_LABELS["corridor_passage"]` 原生兼容特性，将门口阻挡纸箱（`g27/g39/g42`）统一收归 `3: floor_obstacle` 并补全 `g07/g08/g30/g31/g32` 同型左侧纸箱紧框标注，消除正负样本特征打架；
  - 新增 `--exclude-groups`、`n == 2` 小桶 `train` + `val`/`test` 交替配平及 `--stage {stage1,stage2}`、`--hsv-h`/`--scale` CLI；有效数据集共 **42 组 / 202 帧**（`train=101 (10 bg) / val=53 (10 bg) / test=48 (5 bg)`，`zero_leakage=True`）。
- **`stage2_v4` ONNX 评测结果（[results/yolo_runs/stage2_v4/model_manifest.json](../results/yolo_runs/stage2_v4/model_manifest.json)）**：
  - `val`：**`mAP50=0.9489`**（`mAP50-95=0.6525`, `empty_fp=0/10`；`cup_dry=0.995, fallen_cup=0.995, water_spill=0.995, floor_obstacle=0.7144, power_off=0.995, power_on=0.9617, person_lying=0.9859`）；
  - `test`：**`mAP50=0.7038`**（`empty_fp=0/5`, `top1_parity=1.0`）；远距（约 `1.25 m`）下插排红色指示灯仅 2–3 px 引起的 `power_on`/`power_off` 混淆，按状态机设计交由 `L1` 主动抵近与 `L2 iot_query` 交叉核实解决。
- **VM RKNN `hybrid_head` INT8 导出与模拟器对齐（`rknn-toolkit2 2.3.2`）**：
  - 导出 `stage2_v4_rk3588_int8.rknn`（`rknn_sha256: c2acf34a16014d52425af18f14a1d0b177474553b2595639ea0729bf135e03d5`，50 张仅训练集 640×640 校准图，保留 38 个尾层 `float16`）；
  - VM 模拟器（`conf=0.45`）：`val`（53 张）语义状态 **`53/53 (100%)`** / Top-1 **`51/53 (96.23%)`**（`mean_iou=0.9858, mean_abs_conf_diff=0.0162`）；`test`（48 张）语义状态与 Top-1 **`46/48 (95.83%)`**（`mean_iou=0.9609, mean_abs_conf_diff=0.02`）。
- **S100 Plus 真机 RK3588 NPU 部署实测（`rknnlite_npu`, `librknnrt 2.3.2`, `RKNN Driver 0.9.8`, `conf=0.45`）**：
  - **`val`（53 张）**：语义状态一致率 **`53/53 (100.0%)`**、Top-1 **`51/53 (96.23%)`**（54 框 `mean_iou=0.9854, min=0.9152, mean_abs_conf_diff=0.0148, max=0.0993`）；NPU 纯推理 **`p50=28.405 ms / p95=29.846 ms / mean=28.346 ms`**，端到端 **`p50=45.339 ms / p95=46.944 ms / mean=45.17 ms`**；
  - **`test`（48 张）**：语义状态与 Top-1 一致率 **`45/48 (93.75%)`**（43 框 `mean_iou=0.963, min=0.7061, mean_abs_conf_diff=0.0188, max=0.1035`；仅 `g19` `cup_dry` 在 `0.45` 阈值边界存在 3 帧跳变）；NPU 纯推理 **`p50=28.459 ms / p95=30.312 ms / mean=28.648 ms`**，端到端 **`p50=45.625 ms / p95=47.453 ms / mean=45.713 ms`**；车端同步保留 `stage1_v2_rk3588_int8.rknn` 作为 Stage-1 基线。

### 6. Step 2B 实车 Nav2 动态联调（单人监护：`T1 / T2 / T3 / T5` + `stage2_v4` NPU 闭环）
- **环境与修复**：以 `ROS_DOMAIN_ID=0 ROS_LOCALHOST_ONLY=1` 配合 `launch_camera:=false launch_nav2:=true map:=maps/dorm_map.yaml` 拉起 [bringup_s100_plus.launch.py](../scripts/bringup_s100_plus.launch.py)（`/PowerVoltage=22.72–22.76 V`、`[lifecycle_manager_navigation]: Managed nodes are active`，全程兼容 `evibot-voice.service`）；修复 [scripts/verify_ros2_nav2.py](../scripts/verify_ros2_nav2.py) `_wait_for_sensors` 首帧未等 `rgbd.depth` 对齐即退出的竞态，并将 [data/checklist_dorm.yaml](../data/checklist_dorm.yaml) `T3` `plug_close_front` 从 `y=-0.150` 调整为 `y=-0.350`（越过 Nav2 `0.20 m` 到达容差，经 [dorm_map.pgm](../maps/dorm_map.pgm) 核查 `0.25 m` 邻域全为自由栅格 `px=254`）。
- **四项实车自主巡检结果（均留存 `results/g3_step2b_20261128/` 现场 RGB-D 抓拍与 JSONL 证据）**：
  - **`T1`（`floor_obstacles`）**：① 现场白拖鞋触发异常 **`floor_obstacle=0.9438`**（`depth=1.009 m`）→ `zoom_in (0.7163)` → `hazard=0.9770` 收口 `L3_未确认`；② 移走拖鞋后 Nav2 到位 `(0.175, -0.121, 1.633)`，**`floor_obstacles_clear=0.9045` → `[L0_掠过]`** 早停结案。
  - **`T2`（`fallen_cup`）**：① 正立水杯在 `L0`（`(0.804, -0.185)`）检出 `cup_dry=0.8560`（低于 `L1` 0.90 门限），NBV `heuristic_pose_cost` 选中 **`cup_side_right`** 并以 `CAREFUL` 真机转至 `(0.806, -0.179, 1.530)` 拍回新帧（`bbox` 由 `x1=0.301` 移至 `0.590`，`rgbd_skew_s=0.0009 s`），置信度升至 **`cup_dry=0.9233` → `[L1_抵近]`**；② 水杯放倒后 `L0` 检出 `fallen_cup=0.8994`，`L1` 重拍检出 **`fallen_cup=0.9165`**（`depth=1.258 m`）并穷尽备选视点后收敛 **`[L3_未确认]`**。
  - **`T3`（`heater_appliance + simulated IoT`）**：① 途经右前方低矮拖鞋（低于 `N10P` 14.6 cm 扫描面，`/scan` 显示 `1.073 m`）时被 Astra S 深度与 `floor_obstacle` 触发 **`safety_aborted:depth_obstacle_too_close:0.50m`** 原地刹停；② `plug_close_front (y=-0.350)` 实际前推至 `0.877 m` 近距清晰帧，`stage2_v4` 在新视角下将断电排插误判为 `power_on=0.8706`，此时模拟 IoT 虽给出 `5.0 W (normal)`，`rule_cross` 仍触发 **`visual_conflict`** 一票否决并严谨收口 **`[L3_未确认]`**。
  - **`T5`（`corridor_passage`）**：① 门口畅通时 `L0` 贴近深色门板检出 `floor_obstacle=0.7402`，NBV 退后至 **`passage_offset_check`**（`(-1.735, -0.217)`）拍全门洞，检出 **`corridor_passage_clear=0.916` → `[L1_抵近]`**；② 门前放置纸箱后 `L0` 检出 `floor_obstacle=0.5103`，`L1` `passage_offset_check` 复核 **`floor_obstacle=0.7163`（`depth=1.277 m`）**，收敛 **`[L3_未确认]`** 人工复核工单。
- **收工核查与遗留项**：已优雅退出车端底盘/雷达/Nav2 进程（保留 `evibot-voice.service` 常驻）；**`T4`（`person_lying` + `ask_human_voice` 实车联动）** 因单人现场受限暂留待双人安全窗口与队友离线语音齐备后补全，同时后续可补强“贴边目标按水平 FOV 自动原地转向对中”。

---

## Day 8（2026-11-29）：G4 统一任务控制后端、离线 UI 与真机闭环验证

### 1. 统一任务控制后端与非阻塞急停/复位仲裁
- 新增控制层模块 [src/control/](../src/control/__init__.py)（[preflight.py](../src/control/preflight.py)、[task_manager.py](../src/control/task_manager.py)、[http_server.py](../src/control/http_server.py)、[report_html.py](../src/control/report_html.py)）与独立守护入口 [evibot_control_server.py](../scripts/evibot_control_server.py)：
  - `EvidenceAgent.run()` 在后台线程异步执行，控制接口支持 `/api/health`、`/api/status`、`/api/preflight`、`/api/start`、`/api/stop`、`/api/reset`、`/api/reports`、`/api/report`、`/api/reports/<run_id>`、`/api/reports/<run_id>/html` 及 `/api/capture`；
  - `validate_agent_preflight` + 多 ID 解析（`T1,T2,T3,T5`）抽离共享，未标定清单（如 `checklist_venue.yaml`）、Gazebo 清单或缺失模型/传感器预检返回 `400` 拒发车；
  - [ros2_transport.py](../src/robotclaw/ros2_transport.py) 与 [ros2_claw.py](../src/robotclaw/ros2_claw.py) 接入 `cancel_navigation()`、`request_stop()` / `clear_stop()`；[agent.py](../src/agent/agent.py) 增加纯 Python `should_stop` 回调与 `set_active_item` 切换；停止后锁存 `stopped`，`reset()` 回 `idle` 绝不自动续跑；
  - 实测解决离线主机 `HTTPServer.server_bind()` / `address_string()` 反向 DNS 阻塞问题，将车端控制服务冷启动由阻塞 15 s+ 优化至 **`0.206 s`**。

### 2. 纯本地离线控制台与单文件报告导出
- 新增零外网 CDN 静态前端（[index.html](../src/control/static/index.html)、[styles.css](../src/control/static/styles.css)、[app.js](../src/control/static/app.js)），适配 PC 与车端 7 寸触摸屏，展示真实电压 `voltage_v`、三路就绪灯、激光扇区净空、清单与点位多选、实时抓拍预览及历史报告回查（含 `L0–L3` 结论、原因码、`SIMULATED` 模拟 IoT 标记、语音记录及 `data:image/png;base64,...` 离线单文件 HTML 导出）。

### 3. S100 Plus 实车 G4 联调结果（`ROS_DOMAIN_ID=0 ROS_LOCALHOST_ONLY=1`, `/PowerVoltage=22.47–22.73 V`）
- **预检拒发车**：`POST /api/preflight` 与 `POST /api/start` 对未标定 `data/checklist_venue.yaml` 均返回 `400`（`uncalibrated_item_pose:T1..T5`），底盘零发车。
- **运行中急停与复位不续跑（`run_20261129_195048_b1441d`）**：启动 `T2,T5` 巡检并在行驶至 `(0.417, -0.033, -0.201)` 时调用 `POST /api/stop`，**`0.1291 s`** 响应退出 Nav2 并锁存 `stopped`（`T2` 收口 `L3_未确认: operator_stop_requested`）；此后 `POST /api/start` 返回 `409 stop_latched_reset_required`，`POST /api/reset` 回到 `idle` 并观测 2 秒保持静止不续跑。
- **`T1,T2,T3,T5` 多项串联真机联调（`run_20261129_195127_b1d493`，总耗时 `91.657 s`，导出离线 HTML `3,730,342 B` 内嵌 `7` 张现场 PNG）**：
  - `T1`（过道拖鞋）：`floor_obstacle=0.9438` 贴左边（`u=0.17`）自动触发 [edge_recenter.py](../src/robotclaw/edge_recenter.py) 原地左转 `+19.51°` 对中重拍（`0.9233`, 框居中 `[0.3225, 0.5656, 0.5838, 0.7406]`）→ `L3_未确认`；
  - `T2`（倾倒水杯）：`fallen_cup=0.4587` 贴右边（`u=0.90`）原地右转 `-24.21°` 对中重拍置信度升至 **`0.6597`**（居中 `[0.5988, 0.594, 0.6668, 0.6747]`），后续备选视点 `nav2_navigation_timeout` → `L3_未确认`；
  - `T3`（亮灯排插 + 模拟 `abnormal` IoT）：暴露 `build_simulated_iot_backend` 在 89 s 长巡检下因 `max_age_s=10s` 触发 `iot_reading_stale` 的实测问题，已通过 `_LiveSimulatedIotBackend` 修复为跨多项巡检持续保持实时时间戳；
  - `T5`：赴点途经近障触发 `safety_aborted:depth_obstacle_too_close:0.49m` 安全中止 → `L3_未确认`；
  - 已优雅关闭车端底盘/雷达/Nav2 与 8089 控制测试进程（保留 `evibot-voice.service` 待机）。

### 4. 回归测试
- 新增 [test_control_backend.py](../tests/test_control_backend.py) 覆盖多 ID 过滤、预检拒发车、非阻塞急停与复位不续跑、HTTP 报告与抓拍安全访问、零外网静态资源检查及长时模拟 IoT 时效刷新；PC 全量 `pytest -q`：**`320 passed, 34 subtests passed in 32.11s`**。

### 5. `T4` 扩采标注、`stage2_v6` 重训与 S100 Plus 实机 NPU 部署
- **电池排障、零轮动 `T4` 补采与语音问询**：Round 3/4/6 排查确认底盘零位移源于 `22.23–22.58 V` 欠压区间下底层 `Flag_Stop=0` 锁止（非 `/dev/shm/fastrtps_*` 软件锁，已一并清理孤立 SHM 文件）；插电充回 **`23.827 V`** 期间零轮动补采 `g43–g46`（桌面+地面、仰卧+侧卧、条纹+黑衣共 `4` 组 `20` 帧 `person_lying` 对齐 RGB-D），并完成一轮 `verify_g3_static.py --mode t4-voice` 实测（`PASS=2, FAIL=0, SKIP=1`, `scene_verified=true`, `human_transcript="不需要。"`, `help_state="declined_help"` → `rules.human_normal=false` 收口 `L3_未确认`，确认 `cloud_attempted=true` 仍待 `11/30` 冻结前补离线 ASR 兜底）。
- **`stage2_v6` 分层重训与实机 NPU 对齐**：针对 `seed=42` 增组后将白纸杯全分入 `val` 的长尾不均问题改用 `seed=1`（`46` 组 `222` 帧：`train=118 / val=56 / test=48`, `zero_group_leakage=true`），RTX 4050 重训 **`stage2_v6`**（`160 epochs`）将 **`Test mAP50` 提升至 `0.7829`**（`person_lying` 在 `val/test` 均达 **`0.995`**, `cup_dry=0.995, fallen_cup=0.995, water_spill=0.995, empty_fp=0/5`）。Ubuntu 22.04 虚拟机 `rknn-toolkit2 2.3.2` `hybrid_head` 导出 `stage2_v6_rk3588_int8.rknn`（`rknn_sha256: 34d5e3952a73d4c38b7bc3b4e7f6926c5d06a7ed84f5c12bcbe5d41ab3ff6990`）：
  - **VM 模拟器（`conf=0.45`）**：`val`（56 张）语义状态 `55/56 (98.21%)` / Top-1 `53/56 (94.64%)`（`mean_iou=0.9758`）；`test`（48 张）语义状态 `45/48 (93.75%)` / Top-1 `44/48 (91.67%)`（`mean_iou=0.9793`）；
  - **S100 Plus 实机 NPU（`rknnlite_npu`, `conf=0.45`）**：`val` 语义状态 **`53/56 (94.64%)`** / Top-1 `51/56 (91.07%)`（`mean_iou=0.977, mean_abs_conf_diff=0.0194`，纯推理 `p50=28.131 ms / p95=29.262 ms`、端到端 `p50=48.155 ms`）；`test` 语义状态 **`43/48 (89.58%)`** / Top-1 `41/48 (85.42%)`（`mean_iou=0.9802, mean_abs_conf_diff=0.0296`，纯推理 `p50=27.769 ms / p95=29.25 ms`、端到端 `p50=45.655 ms`）；对 `stage2_v4` 漏检的现场实时 `T4` 帧直接检出 **`person_lying=0.873`**（ONNX `0.8761`）。
- **贴边对中参数与测试同步**：合入 [wheeltec_s100_plus.yaml](../profiles/wheeltec_s100_plus.yaml) `camera.edge_recenter` 声明式配置、[evibot_control_server.py](../scripts/evibot_control_server.py) / [verify_ros2_nav2.py](../scripts/verify_ros2_nav2.py) `--no-edge-recenter` 开关、[ros2_claw.py](../src/robotclaw/ros2_claw.py) 早退路径与 [test_edge_recenter.py](../tests/test_edge_recenter.py)。

## Day 9（2026-11-30）：分支合入、L3 语义定案、候选版冻结与整机开机自启

### 1. 队员分支合入与语音提示音对齐（`c323960` / `da6e8f3`）
- 从车端 bundle 取回队员分支 `g4-candidate-20261129`（`fb08754`，UI 抓拍溯源 / demo 启动器 / 语音 TLS 候选共 12 个文件），与队长侧 6 个文件无重叠，`--no-ff` 合入 `c323960`；车端快进同步后 `364 passed / 4 skipped`，语音服务与 IPC 不受影响。
- **提示音根因**：语音控制器只缓存一条问句（`prompts/manifest.json` 的 `question = "您好，请问需要帮助吗？"`），`inquiry_probe.py` 要求 `question` 与 `spoken_text == question + "请在提示音后回答。"` 精确匹配；而 demo 启动器不传 `--voice-question`，状态机原话“请问现场有异常情况吗？”被原样发出 → 恒返回 `inquiry_question_prompt_unavailable`。
- 修法 `da6e8f3`：[ros2_claw.py](../src/robotclaw/ros2_claw.py) 新增 `CACHED_INQUIRY_QUESTION`，`VoiceInquiryAudioBackend.listen()` 在无 override 时落到缓存问句；原话保留 `requested_question`、实播记 `dispatched_question`（可追溯“问了什么/实际播了什么”）。
- **真机零轮动实测**（`verify_g3_static.py --mode t4-voice --voice-question ""`，`stage2_v6`，`ROS_DOMAIN_ID=0 ROS_LOCALHOST_ONLY=1`）：`PASS=2 FAIL=0 SKIP=1`，`status=answered / help_state=needs_help / human_transcript="需要。" / error_code=None`，审计 `requested_question="请问现场有异常情况吗？"` + `dispatched_question="您好，请问需要帮助吗？"`，场景绑定抓拍 `person_lying_20261130_211005_0001`（`sha256: 8169a897…`），证据落 `results/g3_static_20261130/`。

### 2. L3 语义定案：等级与“异常线索”正交（`953ddbe`）
- **定案**：L3 = **“未能确认正常 → 升级人工”**，不是“有危险”；L0–L2 是“已确认正常”的三级证据强度，L3 是补集。“有无异常线索”是与等级正交的第二个比特，满足《分工清单》“异常检测线索和证据未确认应分别展示”。
- [rules.py](../src/agent/rules.py) 词表拆为 `_HUMAN_ABNORMAL` / `_HUMAN_UNCERTAIN`（并集与旧表逐项一致，`human_normal` 拦截行为不变）；新增 `human_requests_help()`（否定后缀 lookbehind，忽略机器人问句回声）、`human_answer_category()` → `human_reason_code()`（`human_no_response / human_unavailable / human_requests_help / human_reports_abnormal / human_uncertain / human_answer_not_calibrated / human_semantics_rule_missing`）、`_HUMAN_DECLINED_HELP=("不需要","不用")`（过完异常/含糊/否定闸门后算**清醒拒绝 → L2 交叉证据**）、`abnormal_clues()` / `l3_headline()`（线索集合 `{human_requests_help, human_reports_abnormal, visual_conflict}`）。顺手堵洞：“我需要帮助，我没事”过去能被“没事”放行，现被求助句式拦下。
- [agent.py](../src/agent/agent.py)：L3 结论文案有线索时以“发现异常线索（…），升级人工处置”开头，`details.abnormal_clues` 落盘，L2 结论附人员原话；[fusion.py](../src/agent/fusion.py) 把求助/报告异常的似然由“沉默档” `{0.40,0.60}` 改为 `{0.05,0.95}`。
- **未改并记录**：`evidence` 策略的 `try_cross` 要求视觉正常证据，T4（`person_lying`，`visual_disambiguates: false`）结构上必落 L3；演示 T4 必须用 `belief_pomdp`。

### 3. 决赛候选版冻结清单（`1a97b16` / `d32c531` / `a532d0b`）
- G5 要求冻结代码/模型/阈值/地图/清单/依赖，但 `results/` 不进 git、模型与真机证据只能靠摘要冻结 → 新增 [freeze_manifest.py](../scripts/freeze_manifest.py)，把“冻结件”做成可复现产物：提交与工作树状态、14 件资产 SHA256、模型元数据（`rknn_manifest.json`）、阈值（**直接 import [rules.py](../src/agent/rules.py) 常量**，不抄数字）、T1–T5 交付范围、车端 `pip freeze`（173 包）。输出 [freeze_manifest_20261130.md](freeze/freeze_manifest_20261130.md) 与同名 JSON。
- `--check` 双范围：PC 全量 14 件；车端 `--scope robot` 只校验 12 件（`.onnx/.pt` 留在 PC 做再导出与 1:1 比对）——首轮车端跑默认范围把两个 PC 文件报成“缺失”，已修。
- 提交比对改为“冻结提交之后 `src/config/data/profiles/maps/scripts` 是否变更”，只改 docs/tests 只提示不失败——否则清单永远记录不了它自己所在的那次提交。验证：本地 14 件全通过，车端 12 件通过且提示“提交已前进但功能目录未变”。
- **8 条未决项自动生成**（不藏进正文）：`calibration_status: pending_hardware`、`low_voltage_warn_v: null`、T1–T5 航点仍 placeholder、`passage_blocked` 在独立测试集 0 框、`power_off=0.332 / power_on=0.497` 低于 0.60、离线语音不在仓库、整机自启未覆盖、提交未推送。

### 4. 整机开机自启（`d864ee3` / `ed56f5b` / `b45082a` / `dcd26db` / `636d3dc` / `90171d3`）
- 落三个 user 级单元（`Linger=yes`，无需登录）：[evibot-bringup.service](../scripts/systemd/evibot-bringup.service)（底盘串口 + N10P + IMU/EKF + TF + Nav2，`launch_camera:=false`，`KillSignal=SIGINT`）、[evibot-demo.service](../scripts/systemd/evibot-demo.service)（先等 `/scan /odom_combined /amcl_pose /PowerVoltage` + `/navigate_to_pose`，再起统一控制后端，只待命不自动开跑）、`evibot-voice`（沿用队员服务，改重试策略）。
- **相机归属**：Astra S 由语音服务的 `camera_only.launch.py` 持有（`--camera-on-demand --share-camera`），bringup 再起一个 astra 节点会互抢 `/dev/astra_s`，两边一起瞎；因此 bringup 永远 `launch_camera:=false`，语音挂掉时视觉如实落 L3。
- **演示模型钉死**：[start_demo_autostart.sh](../scripts/systemd/start_demo_autostart.sh) 固定 `stage2_v6_rk3588_int8.rknn` / `conf=0.45` / `belief_pomdp` / `T1–T5`，类别顺序由 [test_autostart_units.py](../tests/test_autostart_units.py) 对 `rknn_manifest.json` 逐项守（此前 11/30 下午的 demo 就跑成了旧 `stage1_v2` 四类模型）。
- **实测抓到的四个缺陷**（均已修）：① `set -u` 让 ROS 的 `setup.bash` 因未绑定 `AMENT_TRACE_SETUP_FILES` 在 6 ms 内退出；② `systemctl stop` 默认向整组发 SIGTERM，后端比启动器先死，停止锁存记不到 `confirmed` → `KillMode=mixed`；③ Windows 提交的脚本是 100644，车端 `chmod +x` 后 `git merge --ff-only` 拒绝快进 → `git update-index --chmod=+x` 入库；④ `evibot-demo` 的 `Wants=evibot-bringup` 在手动栈运行时造出**两套 Nav2、两个 `wheeltec_robot_node`** → [start_bringup.sh](../scripts/systemd/start_bringup.sh) 加守卫，检测到已有 launch 直接 no-op 退出。
- 安装脚本 [install_autostart.sh](../scripts/systemd/install_autostart.sh) 幂等且**只 enable 不 start**，避免与现场手动栈撞车；设计、回滚与已知限制见 [autostart_20261130.md](autostart_20261130.md)。

### 5. 三次冷启动实测与语音重试修复（`4ffbfd2`）
- 方法不掐秒表：以 `uptime -s` 为 0 点、`journalctl -o short-iso` 时间戳逐项相减，任何人可复算。结果（详见 [evidence/cold_start_20261130.md](evidence/cold_start_20261130.md)）：

| # | 上电 | 单元起 | 语音就绪 | 页面待命 | 备注 |
| --- | --- | --- | --- | --- | --- |
| 1 | 22:50:45 | +16 s | ❌ 11 分钟后 | 39.1 s（`health ok`） | 暴露缺陷 |
| 2 | 23:07:56 | +16 s | +18 s | **44 s** | 全栈含语音 |
| 3 | 23:10:53 | +15 s | +16 s | **41 s** | 全栈含语音 |

- 三次共同形态：`voice/bringup/demo` 均 `active`、`pgrep -fc bringup_s100_plus.launch.py = 1`、`wheeltec_robot_node = 1`、`/api/health` 三项 ready、三个 demo 会话均 `task_auto_started: false`（没有替人按下开始）。
- **语音缺陷**：第 1 次 `evibot-voice` 在 22:51:02 `exit 2`，drop-in 里 `Restart=no` 让它**不再重试**，直到 23:02:06 才被重新拉起——期间 `voice_ready=false`，T4 只能 L3。修复为 `Restart=on-failure` + `RestartSec=10` + `[Unit] StartLimitIntervalSec=0`，入库 [evibot-voice-restart.conf](../scripts/systemd/evibot-voice-restart.conf)。
- **边界如实记录**：这三次是**联网状态**下的冷启动，语音仍走云端 ASR；G5 要求的断网冷启动要等离线 ASR 另做 ≥3 次；“3 次生产策略完整巡检”是另一组实验，本日未做。cycle 2/3 的语音均一次成功，`Restart=on-failure` 尚未被真实失败触发。

### 6. 回归测试与同步

| 环境 | 结果 | 新增 |
| --- | --- | --- |
| 本地（`main@4ffbfd2`） | **388 passed, 2 skipped**（1 条 Windows 跳过 `bash -n`） | [test_freeze_manifest.py](../tests/test_freeze_manifest.py) 5 条、[test_autostart_units.py](../tests/test_autostart_units.py) 7 条 |
| 车端（`main@4ffbfd2`） | **386 passed, 4 skipped** | 同上（`bash -n` 在车端真跑） |

- 本地 = 车端 = GitHub `main@4ffbfd2`（推送前曾两次因代理 502 / `schannel` 中断失败，改用 `credential.helper=manager` + `http.lowSpeedTime` 后成功；中途多次遇到 `.git/refs/remotes/origin/` 目录被 OneDrive 同步弄丢，`git update-index`/`mkdir -p .git/refs/...` 手工修复）。
- 遗留：断网冷启动、场地 `checklist_venue.yaml` 重标、`low_voltage_warn_v` 实测阈值、离线 ASR（G5 硬门槛）仍未完成；已全部写入冻结清单未决项，不在答辩中隐去。

---

## Day 10（2026-12-01）：视觉异常线索展示、40/45 静态靶标验收与 3 次断网冷启动

### 1. 视觉异常线索分离与成对/汇总工具落地（`3fd3167` / `8b17667` / `c7f424a`）
- **`3fd3167` / `293c889`**：[rules.py](../src/agent/rules.py) 与 [agent.py](../src/agent/agent.py) 对齐 `visual_abnormal_detected` 线索判定（保留 `_visual_conflict` 原门控以免 L0 噪声过早否决 L1 恢复）；Web UI（[app.js](../src/control/static/app.js)）与独立 HTML 报告（[report_html.py](../src/control/report_html.py)）将 `abnormal_clues` 用独立 `.tag-warn` 标签与原因码分开渲染。
- **`8b17667` / `32bd3a7`**：落地成对实验模板 [evidence/paired_experiments_20261201.md](evidence/paired_experiments_20261201.md)、离线批量汇总脚本 [summarize_evidence_runs.py](../scripts/summarize_evidence_runs.py)（及单测）、决赛硬件总表 [finals_hardware_summary_20261201.md](finals_hardware_summary_20261201.md)，并在 [install_autostart.sh](../scripts/systemd/install_autostart.sh) 补齐 `90-g4-tls-candidate.conf` 缺失/过期检查。
- **`c7f424a` / `229fec1`**：为 [verify_g3_static.py](../scripts/verify_g3_static.py) 新增 `--mode agent` 零轮动静态 `EvidenceAgent` 模式（清空 `alt_views`、禁用 `edge_recenter` 与 `doa_reader`），直接输出兼容汇总脚本的 `evibot_report_v1` `report.json`；同步生成面向评委的简洁版文档 [EviBot_作品简介与亮点_评委版.docx](EviBot_作品简介与亮点_评委版.docx)。

### 2. 真机 `T5` 命中并修复的两处规则 Bug（`9165644`）
- 实机静态跑 `T5-N1`（`belief_pomdp + zoom_in`）时发现：**`ZoomResult` 不带 `scene_graph`**，但 [rules.py](../src/agent/rules.py#L58-L60) 中 `<target>_normal` / `<target>_clear` 漏掉了 `None` 状态允许，把 `zoom_in` 识别到的 `corridor_passage_clear (0.8512)` 在 [fusion.py](../src/agent/fusion.py#L121-L128) 反向算成 `hazard = 0.8512` 误报 `visual_conflict`；同时 [agent.py](../src/agent/agent.py#L170-L175) 的 `_normal_visual_confidence()` 取 `min(values)`，被无深度上限 `0.87` 的 `zoom_in` 拖死无法过 `L1 (0.90)`。
- 修复：允许 `<target>_clear/_normal` 匹配 `status in (None, "normal", "clear")`、`_normal_visual_confidence` 取最佳正常视图 `max(values)`，并在 [test_pomdp_agent.py](../tests/test_pomdp_agent.py#L259-L282) 补回归单测；`T5-N1` 复测一次越过 `L1` 结案（`0.987`）。

### 3. 40/45 静态 `[S]` 靶标全量验收（`af5fb7b` / `c9088e3`）
- 详见 [evidence/target_cases_20261201.md](evidence/target_cases_20261201.md)（其余 5 条 `[M]` 用例 `T2-O1/O2`、`T5-A1/A2/A3` 留待双人动车窗口）；真机 `summarize_evidence_runs.py` 汇总 40 份规范 `report.json`（`results/target_cases_20261201/summary_40_static.md`）：`L0=4 / L1=5 / L2=3 / L3=28`，`abnormal_clues=9`（`human_requests_help`×3、`visual_abnormal_detected`×4、`visual_conflict`×2）：
  - **`T1`（9/9）**：正常 `3/3 L0`；`T1-A2` 远端白拖鞋在白踢脚线前漏检并触发 `floor_obstacles_clear`（记 1 例**错误确认正常**）。
  - **`T2`（7/9）**：正常 `3/3 L1`；异常与强逆光全部守在 `L3`（0 误放行）。
  - **`T3`（9/9）**：`power_off` 弱类别（`AP50=0.332`）漏检下 9 例全落 `L3`，未因 `IoT=normal` 误放行 `L2`。
  - **`T4`（9/9，100%）**：正常应答 `3/3`（`"不需要。"`）全过 `L2_交叉`；求助 `3/3` 全触发 `L3 + human_requests_help`；静默 30s/被子遮盖/背对沉默 `3/3` 全收敛 `L3 + human_no_response`。
  - **`T5`（6/9）**：`N1/N2` 过 `L1`；`N3` 因光滑地面/暗门纹理偏低（`sharpness=0.259`）压成 `0.894<0.90` 保守停 `L3`；`O1–O3` 全守 `L3`（另记录 `O1` 首轮 `0.9 m` 未贴近露白墙时曾误过 `L1`）。

### 4. 三次断网冷启动实测与断网 `T4` 安全校验（`42f15f8`）
- 在未插 24V 充电器（`/PowerVoltage=24.08 V`）、`sudo nmcli radio wifi off`（`route=''`、`curl_rc=6`）真断网状态下完成 3 次重启冷启动，详见 [evidence/offline_cold_start_sop.md](evidence/offline_cold_start_sop.md)：
  - `journalctl --user -b <n> -o short-monotonic` 显示 3 轮全栈（ROS 2 图 `32.4–32.7 s` → 语音本地 VAD/IPC `34.1–36.6 s` → 控制后端与页面待命 **`37.6 s / 37.7 s / 37.3 s`**）均在 `<= 60 s` 内一次就绪，`bringup/wheeltec_robot_node` 各为 `1/1`，`task_auto_started=false`。
  - 第 1 轮同步执行断网 `T4` 问询，ASR 无网报错后安全收敛到 `L3_未确认`（`human_unavailable; pomdp_hazard_or_source_failed`，`person_lying_20261201_230954_0001`），未伪造正常；决赛语音联调决定采用真机连手机热点保障在线 ASR 识别。

### 5. 回归测试与待收口项（`main@42f15f8`）
- PC（`9165644` 代码后）：`E:\evibot_train\.venv\Scripts\python.exe -m pytest -q --ignore=tests/test_demo_launcher.py` → **`383 passed, 2 skipped, 62 subtests passed in 52.75s`**；PC `test_freeze_manifest.py`（`c9088e3`）→ **`5 passed in 5.21s`**；车端（`c9088e3`）`python3 -m pytest -q` → **`396 passed, 4 skipped in 13.00s`**；PC `full`（14 件）与车端 `robot`（12 件）冻结校验均通过。
- 后续（`12/02–12/03`）：两人动车补齐 5 条 `[M]`、3 对成对实验、3 次生产策略完整巡检；拍板 `T1-A2` 误放行/`T5-N3` 清晰度阈值收口；更新报告/PPT/录像包；`12/06` 赛场建图重标 [checklist_venue.yaml](../data/checklist_venue.yaml)。

---

## Day 11（2026-12-02）：决赛技术报告与一键换图、热点 UI 修复、通用 3D 深度避障接入与真机巡检排障

### 1. 窄走廊导航调优、决赛版完整技术报告与一键换图工具（`8b94e81` / `1d60fc9` / `e275775` / `ef88825`）
- **窄走廊绕障走廊与视觉标定（`8b94e81`）**：将 [s100_plus_nav2_params.yaml](../config/s100_plus_nav2_params.yaml) `inflation_radius` 调至 `0.24 m`、`ObstaclesCritic.collision_margin_distance` 调至 `0.08 m`；在 [backends.py](../src/robotclaw/backends.py#L180-L230) 新增 `assess_navigation_clearance()`，聚焦前向走廊中心 ROI 且要求成簇近距点触发紧急防撞，避免绕障转弯时侧缘与远地面前缘误触发急停；同步调整 [rknn_vision.py](../src/robotclaw/rknn_vision.py) 室内清晰度标定。
- **决赛版完整技术报告定稿与历史初版清理（`e275775`）**：新建 [chapter0_finals_cover.md](chapter0_finals_cover.md)、[chapter7_finals_hardware_and_adaptation.md](chapter7_finals_hardware_and_adaptation.md)、[chapter8_finals_validation_and_delivery.md](chapter8_finals_validation_and_delivery.md)；更新 [export_final_report.py](../scripts/export_final_report.py)（9 章决赛目录、`--stem`、无头 Chrome/Edge 导出），导出 [EviBot_完整技术方案报告_决赛版.md](EviBot_完整技术方案报告_决赛版.md) / `.html` / `.pdf`，删除初赛版报告与过时章节并更新 [README.md](../README.md)。
- **赛场一键切图工具（`e275775`）**：新增 [switch_map.py](../scripts/switch_map.py)、[switch_map.sh](../scripts/systemd/switch_map.sh) 与 [test_switch_map.py](../tests/test_switch_map.py)，支持 `dorm / venue / custom / status / reset` 预设及 `placeholder_pending_slam_map` 拦截校验，写入 systemd drop-in 联动重启 `evibot-bringup` / `evibot-demo`。

### 2. Web UI 电池分档图标与手机热点直连修复（`0072dc1` / `e3dbb4a` / `650908c` / `6038fae`）
- **纯 CSS 手机式 4 格电池图标与实测分档（`0072dc1`）**：在 [index.html](../src/control/static/index.html)、[styles.css](../src/control/static/styles.css) 与 [app.js](../src/control/static/app.js) 新增零外链 4 格电池图标（`#battery-icon`）与状态标签（`#battery-tier`），保留真实 `/PowerVoltage` 数值且不虚构 SOC%。
- **局域网与手机热点监听修复（`650908c`）**：排查手机无法访问 `8088` 原因为 `start_demo.py` 默认 `--host 127.0.0.1` 而自启包装脚本未透传 `--host 0.0.0.0`。在 [start_demo_robot.sh](../scripts/start_demo_robot.sh) 增加 `--host "${EVIBOT_DEMO_HOST:-0.0.0.0}"`（补齐 [test_autostart_units.py](../tests/test_autostart_units.py) 守护断言），切换 `oneplus12` 热点（`10.243.216.153`，mDNS `wheeltec.local`）实测手机浏览器与电脑均可直连。

### 3. 通用 3D 深度避障投影接入 Nav2 双代价地图（`7667abb` / `d135e5f`）
- **问题背景**：S100 Plus 单线雷达扫高 `0.1461 m`，走廊中低于雷达的水杯/拖鞋/排插或悬空障碍无法进图，此前只能触发 `0.36 m` 前向硬刹而不能提前绕行重规划。
- **方案落地**：新增 [depth_obstacle_scan.py](../scripts/depth_obstacle_scan.py)（基于 Astra S D2C 深度图与 `base_footprint -> camera` 外参高 `0.2144 m` 做纯 3D 几何高度过滤：`z ∈ [max(0.035, 0.025 + 0.015·r), 0.70] m`、`r ∈ [0.42, 1.85] m`、`59` 束、`~8 Hz`，单分箱 `>=3` 点才标障，空通道发 `+inf` 清理、全零盲区发 `NaN` 不误擦除），挂入 [bringup_s100_plus.launch.py](../scripts/bringup_s100_plus.launch.py)；并在 [s100_plus_nav2_params.yaml](../config/s100_plus_nav2_params.yaml) 将 `/depth_scan` 同时接入 `local_costmap.voxel_layer`（`observation_persistence: 1.5`）与 `global_costmap` 独立 **`depth_obstacle_layer`**（防止 2D `/scan` 越顶清掉低矮障碍）。
- **真机在线验证**：实测 `/depth_scan` 在 `base_footprint` 下稳定输出、`local_costmap` 与 `global_costmap` 双双订阅；正前方 `0.68 m` 处障碍由 2D 雷达（`0.668 m`）与 `/depth_scan`（`0.678–0.691 m`）同步标出，空区域 `43` 束 `+inf` 净空、近地零误报。

### 4. 真机全流程实测与多起中止根因定位
- **宿舍原点标定与 STM32 `Flag_Stop=0` 锁止排障**：实测激光匹配完成宿舍地面胶带起点标定；`22:09` 轮次（`run_20261202_220933_3a5882`）车轮不动经直读 `/dev/wheeltec_controller` 原始串口帧实锤 **`Flag_Stop=0`**（连续开机 `7h19m` 锁存，且 `23.13 V` 属 7S LiFePO4 拔线静置平台区并非软件锁电）；整机断电重启清锁后恢复手柄与 ROS 控制。
- **全流程跑通记录（`run_20261202_223420_02f9aa`）**：5 点全自主导航 + NPU 推理 + 真机语音在 **`47.38 s`** 内完成（`23.13 V -> 23.08 V`）：`T1 L0_掠过 (0.9356)`、`T2 L3_未确认`（真实检出倒地纸杯 `0.8691 / visual_conflict`）、`T3 L3_未确认`（未开页面 `IoT` 场景且见 `power_on=0.749`）、`T4 L3_未确认`（POMDP 跳过绕路直调 `ask_human` 收到真实语音 **`"不需要。"`**，`9.80 s`，后验 `0.8227 < 0.92` 收口）、`T5 L1_抵近 (0.9889)`；手机端同步成功拉取全部 5 帧抓拍。
- **后半夜多轮半途停止日志定位**：
  - `run_20261202_231816_3c0567`（`23:18`）：`T1–T4` 正常走完、`T5` 刚发车 `6 s` 时被车上同频调试的 `systemctl --user` 重启 `evibot-demo`（`23:18:59` 自动触发 `POST /api/stop`）打断取消（`status=5`），非导航本身失效；
  - `run_20261202_231206_0559d7` / `run_20261202_231520_f27403`：因前一站停靠过近（`lidar_front_blocked:0.26m` / `depth_obstacle_too_close:0.35m` `< 0.36 m`），后续点位发车前均被 [ros2_claw.py](../src/robotclaw/ros2_claw.py#L640) 前向安检一刀切拦停。

### 5. 回归验证与明日（`12/03`）待办（`main@d135e5f`）
- **PC 端测试**：`pytest -q --ignore=tests/test_demo_launcher.py` → **`396 passed, 2 skipped, 62 subtests passed`**；`test_demo_launcher.py` → **`14 passed, 1 skipped`**；`test_freeze_manifest.py` → **`5 passed`**；`freeze_manifest.py --check` 通过（`full` 14 件资产）。
- **S100 Plus 端（`d135e5f`）**：`freeze_manifest.py --check ... --scope robot` 通过（12 件资产）；`test_depth_obstacle_scan.py` + `test_profile_s100_plus.py` → **`12 passed`**；全量 `pytest -q` → **`408 passed, 4 skipped, 1 failed`**（唯一失败为 `tests/test_control_backend.py` 首页 HTML 断言，系队友直接在车机工作区未提交的前端 `user.html` 试验改动覆盖了 `/` 路由所致，非避障回归）。
- **明日继续**：① 与队友对齐错峰并清理/合入车机 `src/control/` 未提交前端改动；② 为 [ros2_claw.py](../src/robotclaw/ros2_claw.py) 评估增加“近障停稳后允许原地转身脱困离开”防锁死，以及按需补充页面“一键重置原点”与针对 `7S LiFePO4`（`~23.0 V`）回调电池 UI 分档阈值；③ 错峰完成随机障碍绕行实测、3 对成对实验与 3 次生产策略完整巡检后更新报告与答辩 PPT。

---

## Day 12（2026-12-03）：前端合入、绕障脱困、45/45 与 3 对成对实验闭环、赛场快建图脚本定稿与打包交付

### 1. 队友前端/控制端合入与二轮演示台净合（`9c9d735` / `0c0477d`）
- **`9c9d735`**：审计并合并车端 [task_manager.py](../src/control/task_manager.py)、[http_server.py](../src/control/http_server.py)、[extras.py](../src/control/extras.py)、[user.html](../src/control/static/user.html)、[screen.html](../src/control/static/screen.html)，保留 `/` 产品页、`/_results_root()` 单测目录隔离、急停锁存与 `/debug` 调试台；补全 [`test_control_backend.py`](../tests/test_control_backend.py)（`8 passed`）。
- **`0c0477d`**：从车端拉回后期新增的 [demo.html](../src/control/static/demo.html)（修正 `/debug` 链接）、手机端 `collapsible` 改版（[styles.css](../src/control/static/styles.css) / [user.html](../src/control/static/user.html)）、[screen.html](../src/control/static/screen.html) 电池分段估算、`/api/demo/help`、`/api/say`（预录音频加路径字符白名单）、`_reverse_into_home()`、[`ros2_transport.py`](../src/robotclaw/ros2_transport.py) `get_pose_source()` 及运行期 `_bind_voice_inquiry_context()`，同时拦截车端工作区对 `ros2_claw.py` 绕障脱困与 `CACHED_INQUIRY_QUESTION` 的误回退，并通过 `git bundle` 同步回写车端验证通过。

### 2. `FAST` 模式前向阻挡有界脱困与实车绕障闭环（`2197054`）
- 复盘 `run_20261203_134537_9b5f0a` 发现：`T2` `alt_views[0]` 报 `lidar_front_blocked:0.25m` 后，后续 `T3–T5` 在 `0.0007 s` 内全被 `move_to()` 入口前向安检拦截锁死。
- 在 [ros2_claw.py](../src/robotclaw/ros2_claw.py) 新增 `_is_front_clearance_block()` 与 `_recover_front_clearance()`（仅在 `NavigationMode.FAST` 且左右安全净空 `>= 0.22 m` 时直线低速退行 `<= 0.28 m` 并朝空旷侧/目标原位转向，随后重试 1 次 Nav2；`min_emergency_clearance_m = 0.26 m`），补单测 `test_fast_move_recovers_from_front_block_and_retries_nav2`。
- 实车 **`run_20261203_135623_056cc3`**（`belief_pomdp`, `93.825 s`）实测全车 **`5/5` 点位到达**（`T2` `31.52 s` 完成障碍绕行与双侧视点抵近），`0` 例假正常。

### 3. 完成 `45/45`（补齐 5 条 `[M]`）、3 对成对实验与 3 次生产巡检（`9babdd3` / `2994979` / `e713e06`）
- **5 条 `[M]` 动态用例回填（[target_cases_20261201.md](evidence/target_cases_20261201.md)）**：
  - `T5-A1 [M]`（`run_20261203_140204_0050d9`）与 `T5-A2 [M]`（`140340_a8aaef`）均检出 `floor_obstacle` 收口 **`L3_未确认`**（`visual_conflict`）；
  - `T5-A3 [M]`（`140651_0f4f8c`）细腿椅偏置门洞右侧导致左侧通道留空，`stage2_v6` 报 `corridor_passage_clear=0.928/0.861` 过 **`L1_抵近`**，诚实记为 `1` 例偏置漏检边界；
  - `T2-O1 [M]`（`141032_38c87f`）与 `T2-O2 [M]`（`142600_2e9b71`）均执行 `3/3 move_to` 到位侧视点检出 `fallen_cup=0.552 / 0.813`，收敛 **`L3_未确认`**（`visual_abnormal_detected`）。
  - 全量 `45/45` 合计：`L0=4 / L1=6 / L2=3 / L3=32`，错误确认正常 `2/45`（`T1-A2`、`T5-A3`）。
- **3 对成对实验与 3 次生产巡检（[paired_summary_20261203.md](evidence/paired_summary_20261203.md)）**：提前锁定验收口吻与复用边界（`9babdd3` / `2994979`），完成 `fixed_glance`（`154220 / 155152 / 155308`，均值 `37.943 s`，`L0=1 / L3=14`，`abnormal_clues=2`）vs `belief_pomdp`（`154318 / 154630 / 155429`，均值 `119.971 s`，`L1=2 / L3=13`，`abnormal_clues=7`（`3.5×`）、`iot_simulated=3`、`voice_inquiry=3`，`0` 例假阴性；另作废 1 轮 `status=6` 导航失败 `154853`）；演示视频阶段另拉回 5 轮 `17:04–17:11` 完整备份归档。

### 4. 一楼大厅跨场地建图实战与 `12/06` 赛场快速部署工具落地
- 在一楼大厅用手机热点实操跨场地 SLAM 建图时暴露两个实际痛点：① `bringup_s100_plus.launch.py` 同时开 `launch_nav2:=true slam:=True` 导致 `/map` 出现 `2` 个发布者、首轮误存成旧 `dorm_map` 轮廓；② 热点 SSH 单次握手 `~20 s` 拖慢远程操作。切为纯 `slam_toolbox` 单发布者后一次存出 `370 × 522`（`189 KB`，`origin: [-1.9, -12.6, 0]`）真实大厅图；机器恢复宿舍默认配置后安全关机打包寄往赛场。
- **沉淀工具链与文档交付**：
  - 在 [bringup_s100_plus.launch.py](../scripts/bringup_s100_plus.launch.py) 新增 `slam_only` 模式（互斥屏蔽 Nav2 `map_server`），配专用高频参数 [s100_plus_slam_fast.yaml](../config/s100_plus_slam_fast.yaml)；
  - 新增一键建图存图校验脚本 [venue_quick_map.sh](../scripts/venue_quick_map.sh)（强制 `/map Publisher count == 1` 与 `SHA256 != dorm_map.pgm` 防护）与“开车按回车”标点脚本 [record_checklist_poses.py](../scripts/record_checklist_poses.py)（强校验 `pose_source == amcl`、墙距 `<0.45 m` 与视点间距告警），并补齐 [test_venue_tools.py](../tests/test_venue_tools.py)；
  - 更新第 8 章及封面目录，重出 [EviBot_完整技术方案报告_决赛版.pdf](EviBot_完整技术方案报告_决赛版.pdf)，刷新冻结清单并收口归档。
