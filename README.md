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
| **第 7 & 8 章** | [第 7 章 工程化可迁移性 & 第 8 章 局限与决赛计划](docs/chapter7_8_engineering_and_plan.md) | 零改码换机流程、RK3588 端侧资源预算、三大决赛核心能力演进方案、3 周真机落地计划与工程附录 |

### 配套开发与实验复核文档
* 真机纯音频录放音与云端语音转写：[音频第一天操作说明](docs/audio_day1.md)
* 六麦实机已验证的串口输入与声道转换：[原始音频采集和机器人回放](docs/audio_raw_capture.md)
* Qwen Omni 单次语音问答与可选图片输入：[接入测试说明](docs/omni_probe.md)
* 本地唤醒后自动录音、问答并返回待机：[唤醒问答联调](docs/wake_assistant.md)
* 音频调试工具统一目录：[工具索引](scripts/audio_debug/README.md)
* 今日音频进度、长期待机与提速安排：[2026-11-24 总结](docs/audio_progress_20261124.md)
* 音频实机排查结果与后续安排：[2026-11-23 音频工作记录](docs/audio_day1_progress_20261123.md)
* 纯 Python Mock L0–L3 运行、测试与调试说明：[本地开发指南](docs/local_development.md)
* 两套策略跑批、CSV 导出与指标分析：[跑批指南](docs/batch_evaluation.md)
* 外部仿真结果导出、多轮配对分析及图表：[接入指南](docs/external_evaluation.md)
* D5 失败案例原始轨迹与误差复核：[失败案例分析](docs/failure_cases_20261031.md)

---

## 2. 快速开始（Quickstart）

### 2.1 纯 Python 契约与全量回归测试（无需 ROS/Gazebo）
```bash
# 运行 4 个典型 Golden Cases 演示（L0 掠过 / L1 抵近 / L2 燃气交叉 / L3 无应答升级）
python3 quickstart.py

# 运行全量 217 项自动化测试套件
pytest -q
```

### 2.2 ROS 1 Noetic + Gazebo 三房间物理仿真闭环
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

* [`data/`](data/)：`checklist_12.yaml`（12 项空间拓扑巡检清单）与 `ground_truth.yaml`（评测基准真值）
* [`profiles/`](profiles/)：`wheeltec_s100.yaml`（RK3588 真机能力档案）与 `turtlebot3_waffle.yaml`（仿真代理档案）
* [`src/agent/`](src/agent/)：`agent.py`（主状态机）、`rules.py`（四级判据）、`nbv.py`（视点评估）、`fusion.py`（证据融合）
* [`src/robotclaw/`](src/robotclaw/)：`interface.py`（六原语契约）、`mock_claw.py`（纯 Python 后端）、`sim_claw.py`（Gazebo 物理后端）
* [`analysis/`](analysis/)：`metrics.py`、`analyze_batch.py`、`check_experiments.py`（实验统计与图表生成）
* [`tests/`](tests/)：全量 217 项契约、状态机与评测回归单元测试
