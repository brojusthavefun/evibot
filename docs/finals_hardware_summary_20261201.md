# EviBot 决赛真机技术总结与答辩 PPT 大纲（2026-12-01）

> 本文档汇总 2026 华为嵌入式软件大赛（HEC）实物组决赛真机落地阶段全部**已实测、可溯源**数据与结论，严格对照 [daily_progress_log.md](daily_progress_log.md)、[freeze_manifest_20261130.md](freeze/freeze_manifest_20261130.md)、[cold_start_20261130.md](evidence/cold_start_20261130.md)、[wheeltec_s100_plus.yaml](../profiles/wheeltec_s100_plus.yaml) 以及 `stage2_v6` 模型/NPU 评测清单编制，所有未闭环事项均在第七节如实披露，不在答辩中隐去。

---

## 一、真机硬件平台与 Capability Profile 约束（轮趣 S100 Plus / RK3588S）

| 子系统 | 实机核验配置 / 实测值 | 工程约束与软件应对 |
| --- | --- | --- |
| 主控与算力 | `Embedfire LubanCat-4`（Rockchip **RK3588S**，4×Cortex-A76 + 4×Cortex-A55，8 GB，**6 TOPS INT8 NPU**）；Ubuntu 22.04 + **ROS 2 Humble**；RKNPU 驱动 `0.9.8`，`rknn-toolkit-lite2==2.3.2`，`/usr/lib/librknnrt.so` `2.3.2` | 端侧 NPU 承载视觉检测；严格保留 `numpy==1.21.5` 与 ROS 2 Humble 系统依赖兼容性 |
| 差速底盘与几何 | 轮趣 **S100 Plus**（WheelBoard C50C + ICM20948，4096 线编码器）；CAD 包络 `0.417 × 0.327 × 0.290 m`，轮距 `0.2302 m`，轮径 `0.1299 m`（`wheel_radius_m=0.065`）；非对称轴心距前缘 `0.0745 m`、距后缘 `0.3425 m`（footprint `[-0.36, 0.09] × [-0.18, 0.18]`） | `mobility: differential`（`vy=0`），巡检限速 `0.4 m/s`、`CAREFUL` 抵近 `0.25 m/s`；后摆半径按 `0.35 m` 约束；PS2 无线手柄硬件直连电控板具备最高抢占优先权（严禁误用触摸屏 `/dev/input/js0`） |
| 激光雷达 | 雷神 **N10P** 单线 2D TOF（`lsn10p.yaml`: `N10_P`, `n=530`, `12 Hz`, `0°` 朝正前，后向立柱裁剪盲区 `110°–250°`，安装高 `0.1461 m`） | 单线扫描无法发现低于或高于 `0.146 m` 的低矮物与悬空障碍，抵近必须融合深度相机；修复 URDF 误标的 `yaw=π` TF |
| 深度相机 | **Orbbec Astra S**（`/dev/astra_s`，安装高 `0.2144 m`，标称 FOV `58.4° × 45.5°`，`640×480 @ 30fps`，**无云台 `pan_tilt: none`**） | 运行时强制 `depth_align: true`（D2C 配准）；`edge_recenter.py` 用差速原地转向对中替代云台；相机由语音服务独占打开，bringup 固定 `launch_camera:=false` |
| 语音交互 | 讯飞 **M260C** 环形 6 麦（`plughw:4,0`）+ C-Media USB 外放（`plughw:3,0`），10 m 拾音、360° DOA ±10° | 采用纯音频独立 IPC（`@evibot.voice.inquiry.1000`），严禁启动厂商语音导航/运动节点 |
| 电源系统 | `24V 6000mAh` 7S LiFePO4，充电器 `SJT-999-255280 (25.55V == 2.8A)`；**无自动回充模块（`auto_charge: false`）** | 仅发布 `/PowerVoltage`（`Float32`），不虚构 SOC%；低电压安全阈值 `low_voltage_warn_v` 仍待实测放电曲线标定 |

---

## 二、RK3588S NPU `stage2_v6` INT8 实机性能与精度对齐

### 2.1 数据集与训练指标（`results/yolo_runs/stage2_v6/model_manifest.json`）

- **数据集划分**：46 组 222 帧真机 D2C 对齐 RGB-D，按 `(scene, target, condition, group)` 整组切分（`seed=1`, `zero_group_leakage=true`）：`train=118` / `val=56`（含 `10` 张空背景）/ `test=48`（含 `5` 张空背景）。
- **8 个类别（严格对齐模型输出通道）**：`cup_dry`, `fallen_cup`, `water_spill`, `floor_obstacle`, `power_off`, `power_on`, `person_lying`, `passage_blocked`。
- **训练配置与表现（RTX 4050, YOLOv8n, 160 epochs, `train_elapsed_s=502.74 s`, 输入 `[640, 640]`）**：
  - `ultralytics_val`（56 张）：**`mAP50=0.9129`**、`mAP50-95=0.6277`、`P=0.9096`、`R=0.8422`（各类 AP50：`cup_dry=0.995`、`fallen_cup=0.553`、`water_spill=0.995`、`floor_obstacle=0.8626`、`power_off=0.995`、`power_on=0.995`、`person_lying=0.995`）。
  - `ultralytics_test`（48 张）：**`mAP50=0.7829`**、`mAP50-95=0.5107`、`P=0.8068`、`R=0.7797`（各类 AP50：`cup_dry=0.995`、`fallen_cup=0.995`、`water_spill=0.995`、`floor_obstacle=0.6711`、`power_off=0.3317`、`power_on=0.4975`、`person_lying=0.995`；`passage_blocked` 独立测试集 GT 为 `0` 框）。
  - PC ONNX（`conf=0.50`）：`val` `empty_bg_false_positives=4/10`、`p50=87.95 ms / p95=109.39 ms`；`test` `empty_bg_false_positives=0/5`、`p50=107.4 ms / p95=248.39 ms`；`onnx_parity_val` `10/10 (100%)`。

### 2.2 混合量化（`hybrid_head_int8_fp16_tail`）与 S100 Plus 实机 NPU 对比

- **量化策略**：`rknn-toolkit2 2.3.2` 使用 50 张仅来自 `train` 集的 640×640 letterbox PNG 校准（`train_only_verified=true`），主干采用 `asymmetric_quantized-8`，将 `/model.22` 检测头及特征拼接共 **38 个尾层张量**保留 `float16`（解决 YOLOv8 `[0..640]` 坐标与 `[0..1]` 概率合并 INT8 量化导致的坍缩问题）。产出的 `stage2_v6_rk3588_int8.rknn` 为 `5,018,819 B`（SHA256 `34d5e395...`）。
- **阈值口径区分（答辩必明示）**：NPU 解码出框阈值 `--conf-threshold = 0.45`；状态机规则结案确认阈值 `rules.MIN_VISUAL_CONFIDENCE = 0.85`（L1 为 `0.90`，L2 为 `0.92`）。

| 评测环境与数据集（`conf=0.45`, `iou=0.45`, `warmup=5`） | Top-1 一致率 | 语义状态一致率 | 匹配框数 / Mean IoU | Mean Abs Conf Diff | 模型推理耗时 (`p50 / p95 / mean`) | 端到端链路耗时 (`p50 / p95 / mean`) |
| --- | --- | --- | --- | --- | --- | --- |
| VM 模拟器 `val`（56 张，`onnx_vs_rknn_parity.json`） | `53/56 (94.64%)` | `55/56 (98.21%)` | `76` / `0.9758` | `0.0212` | `928.168 / 941.027 / 926.538 ms` | `964.633 / 978.465 / 962.479 ms` |
| VM 模拟器 `test`（48 张，`onnx_vs_rknn_parity_test.json`） | `44/48 (91.67%)` | `45/48 (93.75%)` | `59` / `0.9793` | `0.0291` | `904.515 / 928.148 / 905.497 ms` | `938.545 / 962.625 / 940.083 ms` |
| **S100 Plus 实机 NPU `val`（56 张，`onnx_vs_npu_parity_val.json`）** | `51/56 (91.07%)` | `53/56 (94.64%)` | `74` / `0.977`（min `0.9043`） | `0.0194` | **`28.131 / 29.262 / 28.207 ms`** | **`48.155 / 50.455 / 48.241 ms`** |
| 车端对照 ONNX（同批 `val` 参考，`onnx_vs_npu_parity_val.json`） | — | — | — | — | `80.593 / 125.507 / 81.573 ms` | `131.401 / 183.255 / 130.255 ms` |
| **S100 Plus 实机 NPU `test`（48 张，`onnx_vs_npu_parity_test.json`）** | `41/48 (85.42%)` | `43/48 (89.58%)` | `57` / `0.9802`（min `0.882`） | `0.0296` | **`27.769 / 29.25 / 27.878 ms`** | **`45.655 / 47.156 / 45.496 ms`** |
| 车端对照 ONNX（同批 `test` 参考，`onnx_vs_npu_parity_test.json`） | — | — | — | — | `72.608 / 113.542 / 74.071 ms` | `117.046 / 172.734 / 121.399 ms` |

> 此外，在实机实时 `T4` 帧上，`stage2_v6` INT8 直接检出 `person_lying=0.873`（ONNX `0.8761`），解决了 `stage2_v4` 漏检问题；作为对比，Day 2 官方 `resnet18_for_rk3588.rknn` 实测 NPU 纯推理为 `p50=4.22 ms / p95=4.85 ms`。

---

## 三、Astra S 深度安全与低盲区互补机制

1. **D2C 空间配准（`depth_align: true`）**：出厂默认 `depth_align: false` 会导致平滑地面空洞与横向视差错位；开启后 RGB 与 Depth 统一至 `camera_color_optical_frame`，实测帧间时差 `-0.0078 s` ~ `0.045 s`。
2. **有效域实测标定（`0.40–2.00 m`）**：基于 13 组实采 16-bit 深度图统计，近中距场景（`0.4–2.0 m`）有效深度占比 `0.455–0.504`（`min=0.531–0.900 m, p50=1.168–1.438 m`）；面向 `> 2.2 m` 远距过道时，`0.4–2.0 m` 有效占比降至 `0.058–0.295` 且出现 `23,121–43,531` 个 `> 4.0 m` 远距拖尾像素（最高 `7.13–9.51 m`）。因此 `DepthSafetyEstimator` 严格限定有效域 `[0.40, 2.00] m`，超域帧仅保留 RGB 识别并显式标为深度不可用。
3. **静态安全闭锁与动态 3D 悬空刹停实证**：
   - 静态 5 类失效全拒发车：`lidar_front_blocked:0.24m`、`depth_all_zero_or_blind`（手挡时 `valid_ratio=0.0, near_blind_ratio=1.0`）、`depth_frame_stale`、`lidar_scan_stale`、`lidar_scan_unavailable`。
   - 动态巡检真实刹停：面对低于 `N10P`（`0.146 m`）扫描面的悬垂灰色衣物（雷达报 `0.583 m`，深度 `0.443 m`）、低矮白拖鞋（雷达报 `1.073 m`，深度 `0.50 m`）与门口近障（`0.49 m`），均实时触发 `safety_aborted:depth_obstacle_too_close` 原地刹停，证明单线雷达 + Astra S 深度双感知闭环有效。

---

## 四、M260C 语音问询与 `L3` 正交 `abnormal_clues` 机制

1. **语音原子 IPC 与提示音审计**：`VoiceInquiryAudioBackend` 通过本地 socket `@evibot.voice.inquiry.1000` 执行单次原子播报+收音，绑定现场图像 SHA-256（`scene_verified=True`）。针对语音控制器仅缓存单条问句 `"您好，请问需要帮助吗？"` 的限制，落盘 `CACHED_INQUIRY_QUESTION` 兜底并同时记录 `requested_question` 与 `dispatched_question`，防止 `inquiry_question_prompt_unavailable`。
2. **实机多轮语音闭环（[daily_progress_log.md](daily_progress_log.md) Day 7–9）**：
   - 静默超时（`voiced_ms=0` → `status="no_response"`, `help_state="unknown"`）→ `L3_未确认`；
   - 重复/含糊（`"需要帮助，需要帮助。"` → `status="uncertain"`）→ `L3_未确认`；
   - 单句拒绝帮助（`"不需要帮助。"` / `"不需要。"`）→ `help_state="declined_help"`；经 `rules.py` 否定与异常词表闸门后在 `belief_pomdp` 下可达 `L2_交叉`（人员原话附入结论文案）；
   - 明确求助（`"需要。"`, `person_lying_20261130_211005_0001`, `sha256: 8169a897…`）→ `help_state="needs_help"` → `L3_未确认` + 线索 `human_requests_help`。
3. **等级与异常线索正交设计（提交 `953ddbe`）**：
   - **`L3_未确认` 的语义**是**“未能确认正常 → 升级人工”**，与 `L0–L2`（已确认正常的三级证据强度）构成完备划分，不把“未能看清”直接等价于“有危险”。
   - **`details.abnormal_clues` 的语义**是与证据等级正交的独立字段（集合包括 `human_requests_help`、`human_reports_abnormal`、`visual_conflict`、`visual_abnormal_detected`），在控制后端与离线 HTML 报告中单独区块展示「异常线索」，避免“有线索但因受限/冲突收口 L3”被误读为漏报或正常。
   - **`T4` 策略边界**：`evidence` 策略的 `try_cross` 要求视觉正常证据，因此 `T4`（`visual_disambiguates: false`）在 `evidence` 下结构上必落 `L3`；生产与成对对照必须使用 `belief_pomdp`。

---

## 五、G0–G4 阶段真机验证结果总览

| 阶段门槛 | 关键实测验证项 | 实测量化结果 |
| --- | --- | --- |
| **G0** 运动与传感安全 | `0.25 m/s` 里程计；`0.40 m/s` 制动；`360°` 旋转；手柄抢占；静态闭锁；Nav2 超时取消 | `0.25 m/s` 地面位移 `0.4790 m` vs `/odom 0.4767 m` / `/odom_combined 0.4735 m`（误差 `<1%`）；`0.40 m/s` 滑行 `7.9–9.3 cm` / `0.559 s`；`360°` 原地转 `/odom_combined=363.62°`（滑行 `3.51° / 0.756 s`，净误差 `~3°` `<1%`）；PS2 手柄 `<0.25 s` 反转抢占且松手锁死 `0.000 m/s`；5 类传感失效原地拒发车；Nav2 `0.25 m/s` 超时取消（`3.062 s`）无崩溃，滑行 `5.66 cm / 0.574 s` 归零 |
| **G1** 单项闭环与标定 | 宿舍 SLAM 建图；ZUPT 陀螺零偏抑制；`T1–T5` AMCL 标定；预检守卫 | `maps/dorm_map.yaml`（`122×95 @ 0.05 m/pix`）；ZUPT 消除 `-0.00319 rad/s` 零偏（静止 `dyaw=0.00000`）；`T2` 自主到达 `5.182 s`（航向偏差 `1.6°`, `rgbd_skew_s=0.045 s`）；未标定清单预检返回 `400` / exit `2` 拒发车 |
| **G2** 视觉与 NPU | 官方模型 & 自训模型实机 NPU；Astra S 有效域；上下文隔离与画质遮挡评估 | 官方 `resnet18` `p50=4.22 ms / p95=4.85 ms`；`stage2_v6` INT8 纯推理 `p50=27.769–28.131 ms`、端到端 `45.655–48.155 ms`；`0.4–2.0 m` 深度有效域实证；异靶标背景框隔离至 `context_detections` |
| **G3** 多源交叉与主动取证 | 静态 `T3 IoT` / `T4 voice`；动态 `Step 2B`（`T1/T2/T3/T5`）；无云台贴边对中重拍 | `verify_g3_static` `T3`: `PASS=12, FAIL=0, SKIP=1`、`T4`: `PASS=2, FAIL=0, SKIP=1`；动态 `T1` L0 早停（`0.9045`）、`T2` NBV `cup_side_right` 换位后置信度由 `0.8560` 升至 `0.9233` 达成 `L1_抵近`、`T3` 模拟 IoT 正常但视觉冲突触发 `visual_conflict` 一票否决收口 `L3`、`T5` 换位达成 `L1_抵近`（`0.916`）；`edge_recenter` 对 `T1` 左转 `+19.51°`、`T2` 右转 `-24.21°`（置信度 `0.4587 -> 0.6597`） |
| **G4** 统一控制与离线 UI | 非阻塞控制后端；运行急停/复位；`T1,T2,T3,T5` 串联巡检与离线 HTML 导出 | 禁用反向 DNS 后服务冷启动 `0.206 s`；运行中 `POST /api/stop` **`0.1291 s`** 取消 Nav2 并锁存 `stopped`，`reset()` 回 `idle` 不自动续跑；`run_20261129_195127_b1d493` 总耗时 `91.657 s`，导出零外网单文件 HTML `3,730,342 B`（内嵌 `7` 张现场 PNG） |

---

## 六、3 次在线冷启动实测结果（[cold_start_20261130.md](evidence/cold_start_20261130.md)）

采用机器人本机 `/proc/uptime` 与 `journalctl -o short-iso` 时间戳相减复算（`2026-11-30` 晚，联网状态）：

| 轮次 | 上电时刻 | 单元起 | 语音就绪 | `/api/health` ok | 页面待命 | 会话目录 / `task_auto_started` | 结论与缺陷处置 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 第 1 次 | `22:50:45` | `+16 s` | ❌ `22:51:02` `exit 2`（11 分钟后才起） | **`+39.1 s`** | `+39 s` | `20261130-225119-a4a87cf0` / `false` | 栈达标，暴露语音 drop-in `Restart=no` 缺陷；入库 `evibot-voice-restart.conf`（`Restart=on-failure`, `RestartSec=10`, `StartLimitIntervalSec=0`） |
| 第 2 次 | `23:07:56` | `+16 s` | `+18 s` | 见右侧 | **`+44 s`** | `20261130-230837-e3ed9acc` / `false` | **通过**（`voice/bringup/demo` 全 `active`，`bringup=1, chassis=1`） |
| 第 3 次 | `23:10:53` | `+15 s` | `+16 s` | 见右侧 | **`+41 s`** | `20261130-231127-e2764ade` / `false` | **通过**（`health` 三项 ready，只待命不自动开始） |

> 补充与边界说明：`12/01` 中午观测到一次无人值守上电自启（相对耗时约 `25 s`），因主机 RTC 不保持导致日志前 `~25 s` 时间戳回退，不计入正式轮次；此外上述 3 次冷启动均在**联网环境**下完成，且仅覆盖“上电→待命”（非断网冷启动与完整巡检），`Restart=on-failure` 在第 2/3 次未遭遇真实失败触发。

---

## 七、冻结清单已知未决项与剩余风险如实披露（[freeze_manifest_20261130.md](freeze/freeze_manifest_20261130.md)）

答辩与评审时必须如实披露以下全部未决项与剩余验证缺口，不得隐瞒：

1. **`profile.calibration_status = pending_hardware`**：外参实测复核与全速域制动距离尚未全量闭环标定。
2. **`profile.power.low_voltage_warn_v = null`**：`7S LiFePO4` 真实负载放电曲线与供方欠压告警阈值待实测确定（目前仅如实展示 `/PowerVoltage` 电压，不虚构 SOC%）。
3. **决赛场地航点仍为 `placeholder`**：`data/checklist_venue.yaml` 中 `T1–T5` 坐标为 `placeholder_pending_slam_map`，须 12/06 进场 SLAM 建图后 30 分钟内重标并重跑 `scripts/freeze_manifest.py --tag 20261206` 更新哈希。
4. **`passage_blocked` 在独立测试集无标注框**：`model_manifest.json` 中 `passage_blocked` test GT 为 `0`，其独立视觉判据未经验证（通道阻断当前主要依赖 `floor_obstacle` 与深度安全线）。
5. **弱类别测试集 AP50 低于 `0.60`**：`power_off = 0.3317`（`0.332`）、`power_on = 0.4975`（`0.497`），远距小目标指示灯易混叠，当前由 `L1` 抵近与 `L2` 模拟 IoT 交叉规则兜底。
6. **离线 ASR / 语音控制器（`audio_debug/`）不在主仓库内**：G5 要求的纯离线语音与断网降级需在车端单独冻结；当前在线冷启动的 `evibot-voice` 仍依赖云端 ASR 路径。
7. **基线远程备份状态**：`freeze_manifest_20261130.md` 生成时记录本地提交领先 `origin/main` 1 个提交（`3fd3167`，之后 `4ffbfd2` 已推送至 GitHub）；若后续新增提交，需重跑冻结清单校验。
8. **待补齐的 G5 实机验收实验**：
   - `45` 例目标级用例（[target_cases_20261201.md](evidence/target_cases_20261201.md)）；
   - `3` 对（`6` 次）`fixed_glance` vs `belief_pomdp` 成对对照（[paired_experiments_20261201.md](evidence/paired_experiments_20261201.md)）；
   - `>= 3` 次**断网**冷启动（[offline_cold_start_sop.md](evidence/offline_cold_start_sop.md)）与 `3` 次生产策略完整巡检；
   - 车端安装并验证 `90-g4-tls-candidate.conf`（`scripts/systemd/evibot-voice-restart.conf`）及失败重试路径。

---

## 八、决赛答辩 PPT 逐页大纲（建议 11 页 / 8–10 分钟）

| 页码 | 页面标题 | 核心讲点与可视化素材（全部对应实测证据） |
| --- | --- | --- |
| **P1** | 封面：EviBot — 证据驱动的家庭主动巡检机器人 | 队名「雪峰の土豆」；核心立论：**把确认（Confirmation）作为一等公民，绝不输出无证据支撑的虚假安全结论** |
| **P2** | 问题定义：为什么“未报错 = 正常”是家庭巡检的最大隐患 | 对比传统“固定路线抓拍 + 沉默即安全”开环痛点 vs EviBot 面对遮挡/逆光/单线雷达盲区/观测同构（`T4`）时的有界取证闭环 |
| **P3** | 真机平台：轮趣 S100 Plus（RK3588S）物理约束与工程对齐 | 实物三视图 + CAD 实测几何（非对称后摆 `0.3425 m`、无云台 `pan_tilt: none`、N10P `0.146 m` 扫描面、Astra S `0.4–2.0 m`、M260C 6 麦、无自动回充） |
| **P4** | 四层解耦软件架构与 ROS 1 $\to$ ROS 2 零改迁移 | L4 报告 → L3 状态机/POMDP → L2 `RobotClaw` 6 原语 + `Capability Profile` → L1 ROS 2 Humble；展示如何从 Gazebo/Noetic 平滑迁移到 S100 Plus/Humble |
| **P5** | 核心算法：有界 `L0–L3` 状态机、在线 POMDP 与正交异常线索 | `L0–L3` 转移图；`fixed_glance` / `evidence` / `belief_pomdp` 差异（特别是 `T4` 观测同构跳过无效绕路直达 `ask_human`）；**`L3` ≠ 有危险，与 `abnormal_clues` 正交** |
| **P6** | 端侧感知：RK3588S NPU `stage2_v6` 混合量化与速度/精度实测 | 展示 YOLOv8 纯 INT8 坍缩排雷与 `hybrid_head_int8_fp16_tail`；对比表：S100 Plus NPU 纯推理 **`27.8–28.1 ms`** / 端到端 **`45.7–48.2 ms`** vs 车端 ONNX `117–131 ms`，语义状态一致率 **`89.6%–94.6%`** |
| **P7** | 主动补盲：Astra S 深度防碰撞与无云台差速对中重拍 | `depth_align: true` 配准前后对比；悬垂衣物 `0.443 m` / 拖鞋 `0.50 m` 实车刹停；`edge_recenter.py` 差速原地对中（`T1 +19.51°`, `T2 -24.21°` 置信度 `0.4587 → 0.6597`） |
| **P8** | 多源交叉：模拟 IoT 故障边界与 M260C 真实语音核实 | `T3` `rule_cross` 在 IoT 正常但视觉冲突时一票否决收口 `L3`；`T4` 真机语音静默/含糊/拒绝帮助（`L2` 原话入报告）/求助（`L3 + human_requests_help`）实测日志 |
| **P9** | 工程可信度：G0–G4 实车安全验收与离线控制台 | G0 急停滑行 `7.9–9.3 cm`、PS2 手柄 `<0.25 s` 抢占、Nav2 超时取消；G4 后端 `0.1291 s` 急停锁存与零外网单文件 HTML 报告（`3.73 MB` 内嵌现场 PNG） |
| **P10** | 运维与冻结：开机冷启动与 SHA256 资产冻结 | 3 次冷启动 `39–44 s` 就绪与 `Restart=on-failure` 排障闭环；`freeze_manifest.py` 双范围校验（14/12 资产 SHA256 + 173 包依赖冻结） |
| **P11** | 对照实验规范、已知局限与诚实交付边界 | 简述 45 例目标用例与 3 对 `fixed_glance` vs `belief_pomdp` 对比设计；**坦诚披露第 7 节未决项**（`power_off/on` 弱类、赛场重标、离线 ASR/断网冷启动），体现嵌入式工程严谨性 |
