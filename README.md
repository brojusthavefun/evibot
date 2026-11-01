# EviBot — 证据驱动的家庭主动巡检机器人

> **核心立论**：家庭巡检最大的风险不是“看不见”，而是“以为自己看见了”。  
> EviBot 将“确认（Confirmation）”作为一等公民，通过 **L0 掠过 → L1 抵近 → L2 多源交叉 → L3 显式未确认** 四级证据链、统一 **RobotClaw** 六原语工具契约与 **Capability Profile** 硬件能力解耦，消除传统固定路线巡检将“视线遮挡漏检”伪装成“安全”的系统性隐患。

---

## 1. 初赛完整技术文档导航

| 章节 | 文档链接 | 核心内容概览 |
|:---:|:---|:---|
| **第 1 章** | [第 1 章 课题概述](docs/chapter1_overview.md) | 行业失效模式剖析、“确认优先”核心立论、L0–L3 四级证据链、三大创新点与方案对比 |
| **第 2 章** | [第 2 章 家庭巡检场景建模与可验证需求定义](docs/chapter2_scenarios_and_requirements.md) | 家庭非结构化感知挑战、12 条可验证巡检项规范表、`D3` 强制 L3 伦理边界、单向零折返拓扑动线 |
| **第 3 章** | [第 3 章 系统总体架构设计](docs/chapter3_system_architecture.md) | 四层解耦架构（EvidenceAgent / RobotClaw / Capability Profile / 多后端适配器）与交互时序图 |
| **第 4 章** | [第 4 章 RobotClaw 工具层组件与能力抽象设计](docs/chapter4_robotclaw_components.md) | 六大工具原语契约、JSON Schema 规范、Waffle Pi 仿真代理与 Wheeltec S100 (RK3588) 真机参数对照 |
| **第 5 章** | [第 5 章 算法设计：证据驱动的主动巡检与视点决策](docs/chapter5_algorithm_design.md) | NBV 信息增益与可见性分段模型、四级证据状态机、多源交叉判据、有界性证明（$\le 9$ 次调用）与场景推演 |
| **第 6 章** | [第 6 章 系统实现与虚实实验验证](docs/chapter6_implementation_and_validation.md) | Gazebo 三房间仿真世界、门洞正交拓扑导航、四大核心指标、A/B 串行对照实验结果与 4 类边界降级案例 |
| **第 7 & 8 章** | [第 7 章 工程化可迁移性 & 第 8 章 局限与决赛计划](docs/chapter7_8_engineering_and_plan.md) | 换机适配目标、RK3588 端侧资源预算、决赛能力演进方案、3 周真机落地计划与工程附录 |

### 配套开发与实验复核文档
* 纯 Python Mock L0–L3 运行、测试与调试说明：[本地开发指南](docs/local_development.md)
* 两套策略跑批、CSV 导出与指标分析：[跑批指南](docs/batch_evaluation.md)
* 外部仿真结果导出、多轮配对分析及图表：[接入指南](docs/external_evaluation.md)
* D5 失败案例原始轨迹与误差复核：[失败案例分析](docs/failure_cases_20261031.md)
* 三布局、复位材料与指标缺项：[实验材料接收检查](docs/experiment_acceptance.md)
* 首次提交前的代码基线、修复与待确认项：[提交前验收记录](docs/pre_submit_review_20261101.md)

---

## 2. 快速开始（Quickstart）

### 2.1 纯 Python 契约与全量回归测试（无需 ROS/Gazebo）

新开发环境建议 Python 3.10+。ROS Noetic 环境沿用队长的 Python 3.8；当前本地测试使用 Python 3.12，3.8 仅作语法兼容检查。先进入包含 requirements.txt 的仓库根目录安装依赖。

Windows PowerShell：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe quickstart.py
.\.venv\Scripts\python.exe -m pytest -q
```

Linux 纯 Python 开发环境：

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python quickstart.py
.venv/bin/python -m pytest -q
```

quickstart 先运行契约/Golden Case 检查，再由实际 EvidenceAgent 执行 L0、L1、L2、L3 四个独立 mock 场景。等级、置信度和完整 trace 由程序生成，保存到打印出的新 JSONL 文件；这些是合成验证，不是仿真效果。可用 `--log 新文件路径` 指定日志，已有文件会被拒绝。

### 2.2 ROS 1 Noetic + Gazebo 三房间物理仿真闭环

以下命令在队长已配置 ROS/Gazebo、TurtleBot3 依赖的 Linux 环境使用系统 python3。此处不使用上面的 Windows 解释器。先启动环境：

```bash
roslaunch src/sim/launch/evibot_house.launch
```

在另一个终端运行基线。输出目录选择一个新的批次名；下面 retest_01 若已使用，需要更换：

```bash
python3 -m src.sim.run_sim_inspection --strategy fixed_glance --seed 0 --world-file src/sim/worlds/evibot_house.world --output results/analysis_review/retest_01/raw_runs
```

**基线结束后，先复位场景和机器人并保留复位依据，再执行主动策略。两轮必须串行：**

```bash
python3 -m src.sim.run_sim_inspection --strategy evidence --seed 0 --world-file src/sim/worlds/evibot_house.world --output results/analysis_review/retest_01/raw_runs
```

两轮完成后生成本批次报告与图表：

```bash
python3 -m analysis.analyze_batch results/analysis_review/retest_01/raw_runs --output results/analysis_review/retest_01/report --plots
```

材料是否齐备需另按[接收说明](docs/experiment_acceptance.md)核对，能绘图不等于多布局实验已完成。seed 是布局记录标签，不会自动更换 Gazebo 场景。

### 2.3 默认策略与已记录实验

未声明 `profile.algorithm` 时，主动策略按 `alt_views` 配置顺序抵近并观察，不生成 NBV 评分。显式提供算法配置时才使用 NBV/融合模型；输入缺失或无效时保留相应未确认原因，不静默切换策略。两种模式继续遵守共享预算、最低等级与冲突规则。

[已保存的串行实验报告](results/analysis_review/sim_serial_final/report.md)属于此前源码指纹对应的单布局运行，主动确认覆盖率为 58.33%。它不是本次修复后重跑的结果；正式实验仍需绑定实际运行版本和复位依据。当前不宣称已经完成三布局验收。

---

## 3. 核心工程目录结构

* [`data/`](data/)：`checklist_12.yaml`（12 项空间拓扑巡检清单）与 `ground_truth.yaml`（评测基准真值）
* [`profiles/`](profiles/)：`wheeltec_s100.yaml`（RK3588 真机能力档案）与 `turtlebot3_waffle.yaml`（仿真代理档案）
* [`src/agent/`](src/agent/)：`agent.py`（主状态机）、`rules.py`（四级判据）、`nbv.py`（视点评估）、`fusion.py`（证据融合）
* [`src/robotclaw/`](src/robotclaw/)：`interface.py`（六原语契约）、`mock_claw.py`（纯 Python 后端）、`sim_claw.py`（Gazebo 物理后端）
* [`analysis/`](analysis/)：`metrics.py`、`analyze_batch.py`、`check_experiments.py`（实验统计与图表生成）
* [`tests/`](tests/)：契约、状态机、运行入口与评测回归测试；实际测试数以对应提交的 pytest 输出为准
