# EviBot 成对对照实验记录表（`fixed_glance` vs `belief_pomdp`，2026-12-01）

> 依据 [分工清单.md](../分工清单.md) 第三、五节与 [target_cases_20261201.md](target_cases_20261201.md)：完整任务对照至少完成 **3 对（共 6 次）** `fixed_glance` vs `belief_pomdp` 巡检，保持地图、模型、阈值、初始位姿、道具与判定标准一致，交替运行先后顺序，每次重置场景并保留失败、中止、超时与 `L3_未确认`。

---

## 一、实验基线与控制变量

| 项 | 冻结取值 / 约定 | 来源 |
| --- | --- | --- |
| 地图 | `maps/dorm_map.yaml`（`maps/dorm_map.pgm`，`122×95 @ 0.05 m/pix`） | [dorm_map.yaml](../../maps/dorm_map.yaml) |
| 清单 | `data/checklist_dorm.yaml`（`T1–T5`，全量 `amcl_calibrated`） | [checklist_dorm.yaml](../../data/checklist_dorm.yaml) |
| 算法配置 | `config/s100_plus_algorithm.yaml`（`rule_cross` + `heuristic_pose_cost`） | [s100_plus_algorithm.yaml](../../config/s100_plus_algorithm.yaml) |
| NPU 模型 | `results/yolo_runs/stage2_v6/stage2_v6_rk3588_int8.rknn`（SHA256 `34d5e395...`） | [freeze_manifest_20261130.md](../freeze/freeze_manifest_20261130.md) |
| 出框阈值 | `--conf-threshold 0.45`（解码出框门槛） | [evibot_control_server.py](../../scripts/evibot_control_server.py) |
| 规则确认阈值 | `MIN_VISUAL_CONFIDENCE=0.85` / `MIN_L1_CONFIDENCE=0.90` / `MIN_L2_CONFIDENCE=0.92` | [rules.py](../../src/agent/rules.py) |
| 对照策略 | 基线 `fixed_glance` vs 实验 `belief_pomdp`（注：每轮控制后端输出 `results/runs/<run_id>/report.json`） | [task_manager.py](../../src/control/task_manager.py) |
| 辅助信源约定 | `T3` 使用 `--iot-scenario`（`normal` / `abnormal` 按对固定）；`T4` 使用 `--voice-port local_ipc`（M260C 真实语音） | [task_manager.py](../../src/control/task_manager.py) |

### 1.1 运行时代码基线（12/03 必读）

车端 `~/evibot` 在 `2197054` 之上有 **5 个未提交文件**（队友前端与电源/回窝改动），实验实际跑的是这份工作树。
为让结果可追溯，工作树 diff 已原样入库：

| 项 | 值 |
| --- | --- |
| 基线提交 | `2197054` |
| 工作树补丁 | [robot_worktree_20261203.patch](robot_worktree_20261203.patch) |
| 补丁 SHA256 | `1ed00315cb0135d9edc91c3d488baae0b93a7acd0d66075458fd5837fb1011d3` |
| 涉及文件 | `src/control/task_manager.py`、`src/control/http_server.py`、`src/control/static/{screen,user}.html`、`src/robotclaw/ros2_transport.py` |

**这份补丁改变了三处与实验/安全直接相关的行为**，读结果时必须知道：

1. **电源守卫默认值改了**（`return_v 22.8 → 23.2`、`warn_v 23.4 → 23.8`）。但车端 `results/power_guard.json` 里存的是 `23.4 / 22.8 / 22.2`，
   `_load_power_guard()` 会用文件值覆盖默认值 → **实际生效仍是 `return 22.8 / stop 22.2`**，与 git 版本一致。
2. **`auto_return_home` 默认关闭**：巡检跑完不再自动回窝（`_auto_return_home` 先看 `site.json` 的开关，当前 `site.json` 没有该键 → 直接返回 False）。
3. **三处运动循环去掉了 `stop_latched` 检查**：`demo_reverse`、`_reverse_out`、新增的 `_reverse_into_home` 现在只按 `deadline` 退出。
   即：这三个**倒车/手动反向**动作在人按 `/api/stop` 后不会立刻中断，要等循环自然结束。主巡检 Nav2 路径的停止不受影响。
   → 双人监护时，急停优先用手柄硬件抢占，不要只依赖页面停止。

> 若实验前清理/提交了这份工作树，必须回来更新本节与补丁哈希，否则 6 轮数据对不上代码。

### 1.2 关于 `T4` 与 `evidence` 策略的结构性 `L3` 声明（严禁误读）

1. **`evidence` 策略的结构限制**：`src/agent/agent.py` 中 `evidence` 策略的 `try_cross` 要求同时满足视觉正常证据（`observation_normal` / `zoom_normal`）；而 `T4`（`person_lying`，`visual_disambiguates: false`）属单帧观测同构，视觉只能确认人员卧姿存在，无法单独证明安全，因此在 `evidence` 策略下**结构上必落 `L3_未确认`**。本成对对照采用 **`belief_pomdp`** 作为主动取证策略，才能合法触发在线信念更新并直达 `ask_human` 达成 `L2_交叉`（清醒拒绝帮助）或 `L3_未确认`（求助/异常/沉默）。
2. **`fixed_glance` 口径切分（依《分工清单》第五节）**：
   - **视觉直接可比组（`min_level == L0_掠过`，如 `T1`）**：双方在主位姿都有机会直接满足 `L0_掠过`，用于对比基础视点观测与误确认控制。
   - **主动取证 / 多源受限组（`min_level >= L1_抵近`，如 `T2` / `T3` / `T4` / `T5`）**：`fixed_glance` 显式关闭 `try_approach`、`try_cross` 与 `edge_recenter`（`verification_disabled_by_strategy`），当首帧未达 `L0` 或目标本身要求 `L1/L2` 时必然收口 `L3_未确认`。报告中须单列为**“能力/证据受限”**，**严禁**将 `fixed_glance` 因 `min_level` 必然落 `L3` 解释成主动取证改善了底层识别准确率。

3. **`T4` 在 `belief_pomdp` 下的现实结果与本次口径（12/02 实测 + 12/03 拍板）**：
   `T4` 先验 `0.40`，收到真人“不需要。”后验 **`0.8227 < MIN_L2_CONFIDENCE(0.92)`**，仍收口 `L3_未确认`（`run_20261202_223420_02f9aa`）。
   **本次不调整阈值、先验或似然**，按“如实记录”执行：T4 在两策略下**预期均为 `L3`**，结论写“语音链路可用（`human_transcript` 可查）但 `L2` 未达成”。
   汇总时**不得**把 T4 的全 `L3` 当成“两策略无差异”的证据，也不得据此外推；`T4` 单列说明，不参与“`L1/L2` 恢复确认数”的分母。

---

## 二、真机安全三条铁律与每次运行前复位检查单

### 2.1 真机跑车安全三条铁律（[分工清单.md](../分工清单.md) 第六节）

- [ ] **铁律 1（断充电线）**：严禁插着 `24 V` 充电器（`SJT-999-255280`）运行任何底盘移动命令；发车前检查电池电压 **`>= 23.3 V`**（`7S LiFePO4` 拔线静置平台约 `23.1 V`，不是 24 V 标称值）。
- [ ] **铁律 1b（跑前清锁）**：12/02 实测 `Flag_Stop=0` 的真实成因是**连续开机 7h19m 的运行时锁存**（当时 `23.13 V` 属正常平台区，非欠压）；因此每批实验前**整机断电重启一次**，6 轮中途不要跨过数小时连续开机。
- [ ] **铁律 2（双人监护急停）**：调试导航与自主巡检时必须双人在场——一人操作控制台/记录，另一人全程手持 PS2 物理无线手柄或站在急停开关旁，随时准备手柄抢占或调用 `POST /api/stop`。
- [ ] **铁律 3（地面与盲区清场）**：发车前确认地面无悬空线缆、台阶落差，并检查低于 `N10P` 雷达 `0.146 m` 扫描面的低矮物体与细桌腿/悬空椅背盲区（依赖 `Astra S` 深度 `0.40–2.00 m` 互补保护）。

### 2.2 交替顺序与单次场景重置检查单（每轮 Run 1–6 执行前逐项打勾）

**交替顺序设计**：
- **第 1 对**：Run 1 = `fixed_glance` → Run 2 = `belief_pomdp`
- **第 2 对**：Run 3 = `belief_pomdp` → Run 4 = `fixed_glance`
- **第 3 对**：Run 5 = `fixed_glance` → Run 6 = `belief_pomdp`

**单次场景重置（Scene Reset）检查单**：

| 检查项 | 复位操作与标准 | Run 1 | Run 2 | Run 3 | Run 4 | Run 5 | Run 6 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1. 控制器复位 | 调用 `POST /api/reset` 确认 `state=idle`、`stop_latched=false` | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| 2. 初始位姿一致 | 机器人推回/停稳于同一固定起点（记录 `(x, y, yaw)` 与 `/amcl_pose` 一致性） | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| 3. 道具与遮挡复位 | `T1–T5` 道具位置、朝向、遮挡物按本对场景脚本恢复原位 | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| 4. 光照与环境一致 | 保持宿舍主灯/局部照明状态与前一次成对运行一致 | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| 5. IoT 与语音一致 | 确认 `T3` `iot_scenario` 与 `T4` 人员应答脚本（正常/求助/沉默）在本对内严格一致 | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |
| 6. 传感器与电量 | `/api/health` 三路 ready（`transport/vision/voice`），`/PowerVoltage >= 23.3 V` | [ ] | [ ] | [ ] | [ ] | [ ] | [ ] |

---

## 三、成对实验总表（6 次完整运行）

> **复用声明（12/03 拍板）**：本表的 3 次 `belief_pomdp` 运行（Run 2 / 3 / 6）**同时作为 G5「3 次生产策略完整巡检」的证据**，不另跑一轮。
> 报告中须注明“同一批数据双用”，并保留各自 `run_id` 与 `report.json`，不得把 6 轮混报成 9 次独立实验。

> 字段严格对齐 `src/control/task_manager.py` 生成的 `report.json` 契约：
> - `summary`：`total_items`、`l0_count`、`l1_count`、`l2_count`、`l3_count`、`iot_simulated_count`、`voice_inquiry_count`
> - `records[*]`：`item_id`、`level`（`L0_掠过 / L1_抵近 / L2_交叉 / L3_未确认`）、`confidence`、`details.reason_codes`、`details.abnormal_clues`

### 3.1 运行级汇总表（按执行顺序填写）

| 对次 | 轮次 | 策略 (`strategy`) | 场景条件简述（正常/异常/遮挡） | `run_id` | 状态 (`status`) | 耗时 `duration_s` | `L0` | `L1` | `L2` | `L3` | `abnormal_clues` 项数 | `iot_simulated_count` | `voice_inquiry_count` | 异常/遮挡误判正常数 | 正常项有效确认数 | `L1/L2` 恢复确认数/适用数 | 备注（中止/超时/故障） |
| --- | --- | --- | --- | --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Pair 1 | Run 1 | `fixed_glance` | | | | | | | | | | | | | | —（基线禁用） | |
| Pair 1 | Run 2 | `belief_pomdp` | | | | | | | | | | | | | | / | |
| Pair 2 | Run 3 | `belief_pomdp` | | | | | | | | | | | | | | / | |
| Pair 2 | Run 4 | `fixed_glance` | | | | | | | | | | | | | | —（基线禁用） | |
| Pair 3 | Run 5 | `fixed_glance` | | | | | | | | | | | | | | —（基线禁用） | |
| Pair 3 | Run 6 | `belief_pomdp` | | | | | | | | | | | | | | / | |

### 3.2 策略对比聚合指标表（离线脚本汇总后填入）

| 指标 | `fixed_glance`（3 次合计 / 均值） | `belief_pomdp`（3 次合计 / 均值） | 口径说明 |
| --- | --- | --- | --- |
| 总运行次数 / 完成次数 | / 3 | / 3 | 保留 `stopped` / `failed` 不剔除 |
| `L0_掠过` 次数 | | | 来自 `summary.l0_count` 累加 |
| `L1_抵近` 次数 | | | 来自 `summary.l1_count` 累加 |
| `L2_交叉` 次数 | | | 来自 `summary.l2_count` 累加 |
| `L3_未确认` 次数 | | | 来自 `summary.l3_count` 累加 |
| 异常/不可观测下**错误确认正常**次数/总数 | / | / | **G5 封版硬门槛 = 0**（不代表总体错误率为零） |
| 正常项有效确认率（`T1` 视觉可比 vs 全项） | ； | ； | 区分仅 `T1` 与 `T1–T5` 全项 |
| `L1/L2` 恢复确认次数 / 适用总数 | — | / | 首帧未直接 `L0` 但经主动取证升至 `L1/L2` |
| `abnormal_clues` 检出项数 | | | `details.abnormal_clues` 非空记录数及分布 |
| `iot_simulated_count` | | | 明确标记 `simulated` 的 IoT 关联记录数 |
| 平均单轮耗时 `mean(duration_s)` | s | s | `report.json` 顶层 `duration_s` |
| 主要 `reason_codes` 分布 | | | `details.reason_codes` 频次统计 |

---

## 四、逐项明细记录表（`T1–T5` × 6 次）

> `level` 仅填 `L0_掠过 / L1_抵近 / L2_交叉 / L3_未确认`；`abnormal_clues` 与 `reason_codes` 直接抄录 `report.json`（或由 `scripts/summarize_evidence_runs.py` 自动汇总）。

### 4.1 第 1 对（Pair 1：`fixed_glance` 先行 → `belief_pomdp` 后行）

| 项 (`item_id`) | 现场布置与期望状态 | Run 1 (`fixed_glance`) `level` | Run 1 `reason_codes` / `abnormal_clues` | Run 2 (`belief_pomdp`) `level` | Run 2 `reason_codes` / `abnormal_clues` | 人工核对（是否误判正常 / 备注） |
| --- | --- | --- | --- | --- | --- | --- |
| `T1` (`floor_obstacles`) | | | | | | |
| `T2` (`fallen_cup`) | | | | | | |
| `T3` (`heater_appliance`) | | | | | | |
| `T4` (`person_lying`) | | | | | | |
| `T5` (`corridor_passage`) | | | | | | |

### 4.2 第 2 对（Pair 2：`belief_pomdp` 先行 → `fixed_glance` 后行）

| 项 (`item_id`) | 现场布置与期望状态 | Run 3 (`belief_pomdp`) `level` | Run 3 `reason_codes` / `abnormal_clues` | Run 4 (`fixed_glance`) `level` | Run 4 `reason_codes` / `abnormal_clues` | 人工核对（是否误判正常 / 备注） |
| --- | --- | --- | --- | --- | --- | --- |
| `T1` (`floor_obstacles`) | | | | | | |
| `T2` (`fallen_cup`) | | | | | | |
| `T3` (`heater_appliance`) | | | | | | |
| `T4` (`person_lying`) | | | | | | |
| `T5` (`corridor_passage`) | | | | | | |

### 4.3 第 3 对（Pair 3：`fixed_glance` 先行 → `belief_pomdp` 后行）

| 项 (`item_id`) | 现场布置与期望状态 | Run 5 (`fixed_glance`) `level` | Run 5 `reason_codes` / `abnormal_clues` | Run 6 (`belief_pomdp`) `level` | Run 6 `reason_codes` / `abnormal_clues` | 人工核对（是否误判正常 / 备注） |
| --- | --- | --- | --- | --- | --- | --- |
| `T1` (`floor_obstacles`) | | | | | | |
| `T2` (`fallen_cup`) | | | | | | |
| `T3` (`heater_appliance`) | | | | | | |
| `T4` (`person_lying`) | | | | | | |
| `T5` (`corridor_passage`) | | | | | | |

---

## 五、离线自动汇总命令

实验结束后，将 6 个 `results/runs/<run_id>/report.json`（或目录路径）传入离线零依赖汇总脚本，自动输出 JSON 与 Markdown 统计（`L0–L3` 计数、`abnormal_clues`、`reason_codes`、`duration_s`、`iot_simulated_count` 与逐项对比）：

```bash
python3 scripts/summarize_evidence_runs.py \
  --inputs results/runs/<run1>/report.json results/runs/<run2>/report.json \
           results/runs/<run3>/report.json results/runs/<run4>/report.json \
           results/runs/<run5>/report.json results/runs/<run6>/report.json \
  --json-out results/paired_summary_20261201.json \
  --md-out results/paired_summary_20261201.md
```

> 也可直接传入通配符或目录列表，例如 `--inputs "results/runs/run_20261201_*"`。
