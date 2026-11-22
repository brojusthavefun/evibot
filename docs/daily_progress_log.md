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

### 5. 待明日/现场继续闭环的 G0 事项
- [ ] 复测驱动轮精确外径、相机/雷达相对轮轴中心的 X/Y 偏移及车体/雷达/电池铭牌；
- [ ] 冻结 4–6 个正式巡检项与真实任务语义表；
- [ ] 落地 EviBot 专用启动与 Nav2 限速配置文件（`depth_align: true`、修正 `laser` 无 `yaw=π` TF、`vx_max <= 0.4`、去 `nav2_waypoint_cycle`）；
- [ ] 现场实测急停开关/手柄接管优先级与 `0.25 / 0.40 m/s` 真实刹车停稳距离。
