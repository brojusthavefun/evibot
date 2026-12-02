# EviBot — 证据驱动的家庭主动巡检机器人

> **核心立论**：家庭巡检最大的风险不是“看不见”，而是“以为自己看见了”。  
> EviBot 将“确认（Confirmation）”作为一等公民，通过 **L0 掠过 → L1 抵近 → L2 多源交叉 → L3 显式未确认** 四级证据链、统一 **RobotClaw** 六原语工具契约与 **Capability Profile** 硬件能力解耦，消除传统固定路线巡检将“视线遮挡漏检”伪装成“安全”的系统性隐患。

---

## 1. 决赛完整技术文档导航

完整汇总版报告：[EviBot_完整技术方案报告_决赛版.pdf](docs/EviBot_完整技术方案报告_决赛版.pdf)（[Markdown](docs/EviBot_完整技术方案报告_决赛版.md) / [HTML](docs/EviBot_完整技术方案报告_决赛版.html)）

| 章节 | 文档链接 | 核心内容概览 |
|:---:|:---|:---|
| **封面与目录** | [封面与全书导航（决赛版）](docs/chapter0_finals_cover.md) | 队伍申报信息、真机配置概览与全书篇章导读 |
| **第 1 章** | [第 1 章 课题概述](docs/chapter1_overview.md) | 行业失效模式剖析、“确认优先”核心立论、L0–L3 四级证据链、三大创新点与方案对比 |
| **第 2 章** | [第 2 章 家庭巡检场景建模与可验证需求定义](docs/chapter2_scenarios_and_requirements.md) | 家庭非结构化感知挑战、12 条可验证巡检项规范表、`D3` 强制 L3 伦理边界、单向零折返拓扑动线 |
| **第 3 章** | [第 3 章 系统总体架构设计](docs/chapter3_system_architecture.md) | 四层解耦架构（EvidenceAgent / RobotClaw / Capability Profile / 多后端适配器）与交互时序图 |
| **第 4 章** | [第 4 章 RobotClaw 工具层组件与能力抽象设计](docs/chapter4_robotclaw_components.md) | 六大工具原语契约、JSON Schema 规范、仿真代理与真机能力映射机制 |
| **第 5 章** | [第 5 章 算法设计：证据驱动的主动巡检与视点决策](docs/chapter5_algorithm_design.md) | NBV 信息增益与可见性分段模型、四级证据状态机、多源交叉判据、有界性证明（$\le 9$ 次调用）与场景推演 |
| **第 6 章** | [第 6 章 初赛仿真系统实现与对比验证基线](docs/chapter6_implementation_and_validation.md) | Gazebo 三房间仿真世界、门洞正交拓扑导航、四大核心指标、A/B 串行对照实验结果与 4 类边界降级案例 |
| **第 7 章** | [第 7 章 决赛真机硬件落地、ROS 2 迁移与 RK3588S NPU 系统实现](docs/chapter7_finals_hardware_and_adaptation.md) | 轮趣 S100 Plus 实测档案、ROS 2 Humble / Nav2 `0.24 m` 膨胀调优、RK3588S `hybrid_head` INT8 量化、差速对中与离线控制后台 |
| **第 8 章** | [第 8 章 决赛真机分级验收（G0–G5）、40 例实测评估与诚实交付边界](docs/chapter8_finals_validation_and_delivery.md) | G0–G4 分阶段验收、40/40 静态靶标评估、3 次断网冷启动、诚实边界披露与赛场 30 分钟部署方案 |

### 配套真机验收与开发指南
* 真机断网冷启动与故障排查 SOP：[断网冷启动操作单](docs/evidence/offline_cold_start_sop.md) / [开机自启说明](docs/autostart_20261130.md)
* 目标级验收与成对对照实验：[45 例目标用例表](docs/evidence/target_cases_20261201.md) / [成对实验记录规范](docs/evidence/paired_experiments_20261201.md)
* 资产冻结与校验证明：[冻结清单摘要](docs/freeze/freeze_manifest_20261130.md) / [开发进度日志](docs/daily_progress_log.md)
* 纯 Python Mock 运行、跑批导出与 D5 复核：[本地开发指南](docs/local_development.md) / [跑批指南](docs/batch_evaluation.md) / [接入指南](docs/external_evaluation.md) / [失败案例分析](docs/failure_cases_20261031.md)

---

## 2. 快速开始（Quickstart）

### 2.1 纯 Python 契约与全量回归测试（无需 ROS/Gazebo）
```bash
# 运行 4 个典型 Golden Cases 演示（L0 掠过 / L1 抵近 / L2 燃气交叉 / L3 无应答升级）
python3 quickstart.py

# 运行全量自动化测试套件（车端 398 passed, 4 skipped）
python3 -m pytest -q
```

### 2.2 轮趣 S100 Plus 真机（Ubuntu 22.04 + ROS 2 Humble）
```bash
# 切换地图与清单（例如赛场地图标定完成后）
python3 scripts/switch_map.py status
python3 scripts/switch_map.py venue --restart

# 零轮动真机静态验收（T3 IoT / T4 语音 / 单项 Agent）
python3 scripts/verify_g3_static.py --mode agent --item-id T1
```

### 2.3 ROS 1 Noetic + Gazebo 三房间物理仿真基线
```bash
# 终端 1：启动 Gazebo 三房间家庭仿真世界与机器人模型
roslaunch src/sim/launch/evibot_sim.launch

# 终端 2：运行基线策略 (fixed_glance) 与主动证据驱动策略 (evidence) 并导出证据链
python3 src/sim/run_sim_inspection.py --strategy fixed_glance --seed 0
python3 src/sim/run_sim_inspection.py --strategy evidence --seed 0

# 生成 A/B 配对统计报告与对比图表
python3 -m analysis.analyze_batch --input-dir results/analysis_review/raw_runs_serial --output-dir results/analysis_review/sim_serial_final
```

---

## 3. 核心工程目录结构

* [`data/`](data/)：`checklist_dorm.yaml`（宿舍真机标定清单）、`checklist_venue.yaml`（决赛场地模板）、`checklist_12.yaml`（仿真 12 项清单）与 `ground_truth.yaml`
* [`profiles/`](profiles/)：`wheeltec_s100_plus.yaml`（RK3588S 实机能力档案）与 `turtlebot3_waffle.yaml`（仿真代理档案）
* [`src/agent/`](src/agent/)：`agent.py`（主状态机）、`rules.py`（四级判据与正交线索）、`nbv.py`（视点评估）、`fusion.py`（在线 POMDP / 证据融合）
* [`src/robotclaw/`](src/robotclaw/)：`interface.py`（六原语契约）、`ros2_claw.py`（S100 Plus 真机适配器）、`rknn_vision.py`（RK3588S NPU）、`edge_recenter.py`（差速对中）、`mock_claw.py`、`sim_claw.py`
* [`src/control/`](src/control/)：非阻塞任务调度后端、预检守卫、零外网静态控制台与单文件 HTML 报告导出
* [`analysis/`](analysis/)：`metrics.py`、`analyze_batch.py`、`check_experiments.py`（实验统计与图表生成）
* [`tests/`](tests/)：全量自动化回归单元测试（契约、状态机、Nav2/RKNN、冷启动自启、控制后端与冻结校验）
