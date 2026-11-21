# EviBot 真机部署基线、厂商配置记录与恢复入口（2026-11-21）

> 本文档对应 [分工清单.md](分工清单.md) 中 **11/21 晚基线交付**，记录业务仓库、车端出厂 `wheeltec_ros2` 工作区、硬件实测线索、已知阻断缺陷及应急恢复入口。

---

## 一、版本与部署基线

### 1. 业务代码基线
- **本地开发仓**：`d:\OneDrive\Desktop\evibot\evibot_sourcecode`（分支 `main`，远程 `https://github.com/brojusthavefun/evibot.git`）
- **车端部署路径**：`wheeltec@10.96.83.153:/home/wheeltec/evibot`
- **基线提交节点**：
  - `9657224`：最终定案版双人分工与 G0–G5 门槛（`docs/分工清单.md`）
  - `c6ec9f4`：首轮 G0/P0 缺陷修复与回归单测（车端 `python3 -m pytest -q` 验证 **`254 passed in 7.52s`**）
- **算力与测试环境约定**：
  - **训练机（Windows 宿主机）**：`NVIDIA GeForce RTX 4050`（6141 MiB 显存），驱动 `572.83` / CUDA `12.8`。系统 `Python 3.13.1` 暂无 `torch`/`ultralytics`/`onnx`/`onnxruntime`/`pytest`，后续建独立 Python `3.10–3.12` CUDA 虚拟环境用于训练与 `.onnx` 导出。
  - **Linux / Gazebo / RKNN 转换**：统一使用宿主机上的 **Ubuntu 22.04 虚拟机**（不使用 WSL）。

### 2. 厂商 `wheeltec_ros2` 工作区基线（未修改，只读留存）
- **工作区路径**：`/home/wheeltec/wheeltec_ros2`（无 `.git` 管理；`src` 修改时间 `2026-11-19 14:28`，编译时间 `14:31–14:32`）。
- **出厂只读备份包**：`/home/wheeltec/backups/wheeltec_ros2_src_factory_20261121.tar.gz`
  - **大小**：`507M`（源自 `1.4G` `~/wheeltec_ros2/src`）
  - **SHA256**：`b8eb71ea2d72ad6794127abdd976b721a044af320eda30f7175f12e20a0e3672`

---

## 二、车端硬件与出厂 ROS 2 配置对照

### 1. 实测硬件与照片结构线索（2026-11-21）
| 组件 | 实机规格 / 状态 | 初测几何与结构观察（待 11/22 轴心复核） |
|---|---|---|
| 主控板 | `Embedfire LubanCat-4`（RK3588S） | Ubuntu 22.04.5 LTS (`aarch64`)，Python `3.10.12`；RKNPU 内核已开，`rknn-toolkit-lite2` 待装 |
| 底盘外廓 | 轮趣 S100 Plus（差速） | 卷尺初测：轮距 `0.23 m`、轮径约 `0.05 m`、长×宽×高约 `0.41 × 0.33 × 0.29 m` |
| 激光雷达 | 雷神 `N10P`（`/dev/wheeltec_lidar`） | 含轮离地 `0.14–0.15 m`，嵌于中层凹槽内，左右/后侧存在结构立柱遮挡盲区 |
| 深度相机 | `Orbbec Astra S`（`/dev/astra_s`） | 离地约 `0.22 m`，装于带可调俯仰铰链支架的中层平台（上方有顶板遮沿） |
| 音频外设 | `ListenGo` 6 麦（`plughw:4,0`）+ `C-Media` 音箱（`plughw:3,0`） | 预装 `wheeltec_mic_ros2`（`NEW_M2`）与 `tts_make_ros2` |

### 2. 出厂实际加载配置 vs `S100_diff_robot.urdf` 差异
1. **默认加载车型为 `brushless_senior_diff`**：
   - `turn_on_wheeltec_robot.launch.py`（L86–89, L108）启动 `robot_mode_description_minibot.launch.py` 并传入 `brushless_senior_diff: 'true'`（该 launch 仅含 8 种机型，**未接入 `S100_diff`**）。
   - 当前发布静态 TF：`base_to_link` 为 `[0, 0, 0]`、`laser` 为 `[0.10115, 0, 0.23618]`、`camera_link` 为 `[0.19024, 0.00024, 0.22022]`。
2. **仓库内存在未接线的 `S100_diff_robot.urdf`**：
   - `wheeltec_robot_urdf/urdf/S100_diff_robot.urdf` 轮距 `0.230 m`；`laser_joint` 相对 `base_link` 为 `z=0.11843 m`（加上 `turn_on_wheeltec_robot.launch.py` 注释中的 `base_to_link = 0.0277 m` 得 `0.1461 m`，与实测 `14–15 cm` 吻合），且带 **`rpy="0 0 3.14159..."`（180° 偏航）**；`camera_joint` 为 `z=0.18670 m`（加 `0.0277 m` 得 `0.2144 m`）。
   - 11/22 静态启动雷达时必须实测 `/scan` 的 `frame_id`、`0 rad` 正前方向与立柱遮挡角。
3. **Nav2 默认参数与关键话题差异**（`wheeltec_nav2.launch.py` → `param_brushless_senior_diff.yaml`）：
   - `footprint`: `[[-0.2800, -0.1600], [-0.2800, 0.1600], [0.1200, 0.1600], [0.1200, -0.1600]]`（`0.40 × 0.32 m`，前短后长，待按轮轴中心卷尺核对）；
   - `vx_max: 0.5` / `vx_min: -0.5`（高于 G0 限速 `0.4 / 0.25 m/s`，EviBot 运行时必须通过独立参数或生效的 `/speed_limit` 约束）；
   - `odom_topic: /odom_combined`（由 `wheeltec_ekf.launch.py` 从 `/odometry/filtered` 重映射；底层 `wheeltec_robot.cpp` 另发布原始 `/odom` 与电池电压 **`/PowerVoltage`** `std_msgs/msg/Float32`）；
   - `wheeltec_nav2.launch.py` 默认一并拉起 `nav2_waypoint_cycle`，EviBot 接管发车时不得与额外路径循环节点并存；
   - `astra_mini_params.yaml` 默认 `depth_align: false`。

---

## 三、缺陷基线状态与 11/22–23 G0 优先项

### 已在 `c6ec9f4` 修复并单测覆盖的项
1. `src/robotclaw/ros2_transport.py`：修复 `navigate_to_pose` 取消等待参数错误（`timeout_sec` → `timeout_s=2.0`）；`extract_scan_sectors` 支持按 `angle_min` / `angle_increment` 分区；`get_latest_rgbd` 增加 RGB-D 帧间时间差校验。
2. `src/robotclaw/ros2_claw.py`：`_check_approach_clearance` 对缺失/非有限/过期/时偏的雷达与深度执行安全闭锁；`observe` 增加深度过期与时偏拒绝。
3. `src/agent/rules.py`：修复 `human_normal` 对否定与不确定语义的子串误判。
4. `src/robotclaw/rknn_vision.py`：`decode_yolo_detections` 改为按类别独立 NMS。

### 仍需在 11/22–23（G0/G1）真机落地解决的阻塞项
- **导航过程持续安全监测**：当前 `_check_approach_clearance` 仅在 `CAREFUL` 发车前检查一次，需在运动期间持续校验雷达/深度/节点存活与取消停稳距离。
- **实体测量与静态话题验证**：卷尺实测轮轴中心到车体四边/传感器偏移，拉起 `turn_on_wheeltec_robot` + `wheeltec_lidar` + `wheeltec_camera`（不动轮子）确认 `/scan` 方向与盲区、`/odom` vs `/odom_combined`、`/PowerVoltage`、Astra S `depth_align` 与 `0.4–2.0 m` 有效域。
- **控制权唯一性**：确认无线手柄、ROS `/cmd_vel` 优先级，建立 EviBot 专用启动入口（不启动 `nav2_waypoint_cycle` 与厂商语音跟随）。
- **低速实际刹车距离验收**：在 `0.25 / 0.40 m/s` 下实测触发超时/取消/急停后的真实滑行距离。

---

## 四、应急与恢复入口

1. **现场急停（最高优先级）**：
   - 物理方式：按下机身急停开关 / 断电机电源，或切换无线手柄急停/手动接管。
   - 软件方式：在车端终端 `Ctrl+C` 终止业务/Nav2 进程后立即执行：
     ```bash
     ros2 topic pub --once /cmd_vel geometry_msgs/msg/Twist "{linear: {x: 0.0, y: 0.0, z: 0.0}, angular: {z: 0.0}}"
     ```
2. **还原车端出厂 `wheeltec_ros2/src`（若后续修改出厂包导致异常）**：
   ```bash
   sha256sum ~/backups/wheeltec_ros2_src_factory_20261121.tar.gz
   # 校验无误后（应为 b8eb71ea...）备份当前目录再解压覆盖，随后 colcon build
   mv ~/wheeltec_ros2/src ~/wheeltec_ros2/src.broken.$(date +%Y%m%d_%H%M%S)
   tar -xzf ~/backups/wheeltec_ros2_src_factory_20261121.tar.gz -C ~/wheeltec_ros2
   cd ~/wheeltec_ros2 && colcon build --symlink-install
   ```
3. **回退车端 `~/evibot` 业务代码**：
   ```bash
   cd ~/evibot && git checkout <已知稳定commit或tag，如 c6ec9f4>
   python3 -m pytest -q
   ```
4. **离线环境代码同步入口**（私有仓库无外网凭证时，从 Windows 宿主机生成 bundle 推送至机器人）：
   ```powershell
   git bundle create evibot.bundle main
   scp evibot.bundle wheeltec@10.96.83.153:/tmp/evibot.bundle
   ```
   ```bash
   cd ~/evibot && git fetch /tmp/evibot.bundle main && git merge --ff-only FETCH_HEAD && rm -f /tmp/evibot.bundle
   ```
