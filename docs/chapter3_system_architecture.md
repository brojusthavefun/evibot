# 第 3 章 系统总体架构设计

---

## 3.1 四层解耦架构概览

为兼顾**高可信证据推理**与**跨平台嵌入式硬件零改码迁移**，EviBot 采用自顶向下的四层解耦架构：依次为**证据决策智能体层（EvidenceAgent Layer）**、**统一能力工具层（RobotClaw Tool Layer）**、**硬件能力档案层（Capability Profile Layer）**以及**底层执行与仿真适配层（Execution & Simulation Layer）**。

```mermaid
flowchart TB
    subgraph L_Config ["配置与契约输入"]
        Checklist["12 项可验证巡检清单<br/>data/checklist_12.yaml"]
        Profile["硬件能力档案 YAML<br/>profiles/wheeltec_s100.yaml<br/>profiles/turtlebot3_waffle.yaml"]
    end

    subgraph L1_Agent ["1. 证据决策智能体层 (src/agent/)"]
        Loop["有界证据寻优主循环 (EvidenceAgent.run)"]
        Judge["证据充分性与等级判据引擎 (rules.py)"]
        NBV["主动抵近视点选择 (try_approach / NBV)"]
        Cross["多源交叉验证与冲突消解 (try_cross)"]
        Audit["全链路可审计轨迹快照 (trace / reason_codes)"]
        Loop --> Judge
        Judge -- "L0 不满足 / 遮挡模糊" --> NBV
        NBV -- "需第二信源互验" --> Cross
        Judge & NBV & Cross --> Audit
    end

    subgraph L2_Claw ["2. RobotClaw 统一工具抽象层 (src/robotclaw/interface.py)"]
        T_Move["move_to(pose, mode)<br/>返回: reached, cost, final_pose"]
        T_Obs["observe(target, dwell_ms)<br/>返回: detections, scene_graph, occlusion"]
        T_Zoom["zoom_in(bbox, level)<br/>返回: sharpness, detections, crop"]
        T_Iot["query_iot(device_id, metric)<br/>返回: value, timestamp, stale"]
        T_Ask["ask_human(question, timeout)<br/>返回: answer, confidence, no_response"]
        T_Emit["emit_evidence(record)<br/>【全系统唯一报告出口】"]
    end

    subgraph L3_Adapter ["3. 多后端执行适配层 (src/robotclaw/)"]
        Mock["纯 Python 契约测试后端<br/>MockRobotClaw / LoggingMockRobotClaw"]
        Sim["ROS 1 Noetic + Gazebo 仿真后端<br/>SimRobotClaw (拓扑路网 + 激光避障 + LOS 真值)"]
        Real["Wheeltec S100 / RK3588 实机后端<br/>RealRobotClaw (底盘串口 + Astra SDK + RKNPU)"]
    end

    Checklist --> L1_Agent
    Profile --> L1_Agent
    Profile --> L3_Adapter
    L1_Agent ==> L2_Claw
    L2_Claw --> Mock & Sim & Real
```

---

## 3.2 各层核心职责与边界划分

### 1. 证据决策智能体层（[`src/agent/agent.py`](file:///home/tonywu/evibot/src/agent/agent.py)、[`src/agent/rules.py`](file:///home/tonywu/evibot/src/agent/rules.py)）
* **职责**：负责维护单个巡检项从初始观测到最终证据定级（`L0_掠过` / `L1_抵近` / `L2_交叉` / `L3_未确认`）的有界状态机循环。
* **设计约束**：
  * **严禁直接访问底层 ROS 话题或硬件句柄**：所有物理交互必须且只能通过 `RobotClawInterface` 的 6 个标准方法完成。
  * **严禁绕过质量检验与最低等级约束**：[`rules.py`](file:///home/tonywu/evibot/src/agent/rules.py) 统一管控遮挡阈值（`MAX_OCCLUSION = 0.20`）、最低视觉置信度（`MIN_VISUAL_CONFIDENCE = 0.85`）、最大抵近尝试次数（`MAX_APPROACH_ATTEMPTS = 2`）以及各巡检项的最低证据等级门限（`minimum_rank`）。
  * **全链路审计留痕**：每次工具调用的输入参数、返回值、异常堆栈与未确认原因码（`reason_codes`）均通过 `snapshot()` 转化为严格符合标准 JSON 规范（自动处理 `NaN/Inf` 非有限浮点数）的审计轨迹 `details.trace`。

### 2. RobotClaw 统一工具抽象层（[`src/robotclaw/interface.py`](file:///home/tonywu/evibot/src/robotclaw/interface.py)）
* **职责**：将机器人的移动、观察、局部变焦、环境物联网查询、人员语音交互和证据落盘抽象为 6 个强类型接口方法。
* **核心特性**：
  * **可观测质量随路返回**：不仅返回识别标签，还同步返回遮挡度 `occlusion`、清晰度 `sharpness`、数据时效性 `stale` 等观测质量指标，使上层智能体能够感知“自己看没看清”。
  * **失败即证据**：工具超时、导航受阻（`reached=False`）或问询无应答（`no_response=True`）均作为结构化数据返回，直接驱动上层状态机向 `L1/L2/L3` 演进。
  * **唯一出口强制约束**：`emit_evidence(record)` 是全系统生成巡检结论的唯一通道，杜绝了大模型或上层脚本脱离证据链自由拼凑报告。

### 3. Capability Profile 硬件能力档案层（[`profiles/`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml)）
* **职责**：以声明式 YAML 配置文件描述特定机器人平台的运动学构型（`differential` 差速 / 全向）、几何尺寸、独立云台有无（`pan_tilt: none`）、相机视场角（`fov_h_deg` / `fov_v_deg`）与安装高度、激光雷达量程及端侧算力规格（如 `RK3588 6 TOPS`）。
* **解耦价值**：初赛阶段使用 Gazebo 中的 **TurtleBot3 Waffle Pi**（[`turtlebot3_waffle.yaml`](file:///home/tonywu/evibot/profiles/turtlebot3_waffle.yaml)）作为仿真代理验证平台，决赛阶段无缝切换至主办方实机 **轮趣 Wheeltec S100 (RK3588)**（[`wheeltec_s100.yaml`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml)），上层 `EvidenceAgent` 与 `rules` 保持**零行代码修改**。

### 4. 多后端执行与仿真适配层（[`src/robotclaw/sim_claw.py`](file:///home/tonywu/evibot/src/robotclaw/sim_claw.py)、[`src/robotclaw/mock_claw.py`](file:///home/tonywu/evibot/src/robotclaw/mock_claw.py)）
* **纯 Python Mock 后端（[`MockRobotClaw`](file:///home/tonywu/evibot/src/robotclaw/mock_claw.py)）**：支持单次预设与顺序剧本序列（`observe_sequences` 等）回放，支持无 GPU/无 ROS 环境下的毫秒级契约测试与异常注入验证（全仓库共 217 项自动化测试，含 89 项核心契约与状态机单测及 128 项评测与回归测试）。
* **ROS 1 Noetic + Gazebo 物理仿真后端（[`SimRobotClaw`](file:///home/tonywu/evibot/src/robotclaw/sim_claw.py)）**：
  * **导航执行**：支持 `move_base` 全局规划与**内置房间拓扑门洞路网（`_plan_topological_path`）+ 激光雷达反应式避障（`_drive_to_subgoal`）**双模式无缝切换。
  * **T4 几何可见性质量模型接口（`_compute_ground_truth_visibility`）**：实时订阅 `/gazebo/model_states` 与 `/odom`，根据机器人当前位姿、Orbbec Astra 相机水平视场半角（`±29.2°`）与目标平面欧氏距离动态解算观测遮挡度 `occlusion` 与置信度 `confidence`。

---

## 3.3 一次完整主动巡检的交互时序图

以下时序图展示了 `EvidenceAgent` 在处理典型复杂巡检项（经历初始远视模糊 $\to$ L1 主动抵近换视角/变焦 $\to$ L2 调取多模态信源交叉验证 $\to$ 提交结构化证据）时的完整跨层调用流程：

```mermaid
sequenceDiagram
    autonumber
    participant Runner as 巡检主控 (run_sim_inspection.py)
    participant Agent as 决策层 (EvidenceAgent)
    participant Rules as 判据引擎 (rules.py)
    participant Claw as 工具层 (SimRobotClaw)
    participant World as Gazebo 物理环境 / IoT / 住户

    Runner->>Agent: 加载 checklist_12.yaml 与 Capability Profile，启动 run()
    loop 遍历 12 个空间拓扑有序巡检项 (C2→C1→E2→A1→D1→D2→D3→A2→B2→C3→B1→E1)
        Agent->>Rules: 校验 minimum_rank(item)
        Agent->>Claw: move_to(item.pose, mode=FAST)
        Claw->>World: 拓扑门洞路由 + 激光避障控制 (/cmd_vel, /scan, /odom)
        World-->>Claw: 到达初始巡检位姿
        Claw-->>Agent: MoveResult(reached=True, cost, final_pose)

        Agent->>Claw: observe(item.target_id)
        Claw->>World: 计算相机 FOV 夹角与视距遮挡 (_compute_ground_truth_visibility)
        World-->>Claw: 位姿与几何视场反馈
        Claw-->>Agent: ObserveResult(detections, occlusion, scene_graph)

        Agent->>Rules: satisfied(obs, item)? (检查 rank==0 且 occlusion<0.20, conf>=0.85)
        alt 满足 L0 掠过条件 (仅限允许 L0 的常规项)
            Agent->>Claw: emit_evidence(L0_掠过)
        else 需要深入确认 (进入 try_approach: L1 抵近)
            loop 候选视点探索 (最多 MAX_APPROACH_ATTEMPTS = 2 次)
                Agent->>Claw: move_to(alt_view.pose, mode=CAREFUL)
                Claw->>World: 机动至抵近/侧向无遮挡视点
                Claw-->>Agent: MoveResult(reached=True)
                Agent->>Claw: observe(item.target_id)
                Claw-->>Agent: ObserveResult(新视角观测结果)
                Agent->>Rules: observation_normal(obs, item)?
            end
            opt 若换位后仍需细节确认，执行一次局部变焦
                Agent->>Claw: zoom_in(bbox, level=2.0)
                Claw-->>Agent: ZoomResult(sharpness, detections)
            end

            alt minimum_rank <= 1 且已获无冲突正常视觉证据
                Agent->>Claw: emit_evidence(L1_抵近, confidence, trace)
            else 最低要求为 L2/L3 或单模态存疑 (进入 try_cross: L2 交叉)
                opt 包含 IoT 交叉信源 (燃气/功率/烟感/温湿度/床垫/开关)
                    Agent->>Claw: query_iot(device_id, metric)
                    Claw->>World: 读取传感器实时遥测
                    Claw-->>Agent: IotResult(value, timestamp, stale=False)
                    Agent->>Rules: 校验传感器数值区间与新鲜度 (gas_normal / iot_normal)
                end
                opt 包含语音问询信源 (ask_human_voice)
                    Agent->>Claw: ask_human(question, timeout_s=5.0)
                    Claw->>World: 播报语音并监听应答
                    Claw-->>Agent: AskHumanResult(answer, confidence, no_response)
                end

                alt minimum_rank == 2 且视觉与全部交叉信源一致正常
                    Agent->>Claw: emit_evidence(L2_交叉, confidence, trace)
                else minimum_rank == 3 (如 D3 老人静止无应答) 或多源冲突/信源失效
                    Agent->>Claw: emit_evidence(L3_未确认, confidence=0.0, reason_codes, trace)
                end
            end
        end
    end
    Agent-->>Runner: 返回 12 条结构化 EvidenceRecord
    Runner->>Runner: 统计四大核心指标并落盘至 results/metrics.json
```

---

## 3.4 本章小结

本章确立了 EviBot 的四层解耦系统架构。通过将“不确定性驱动的证据推理（`EvidenceAgent`）”与“标准化动作感知原语（`RobotClawInterface`）”及“声明式硬件能力配置（`Capability Profile`）”彻底分离，系统不仅支持在纯 Python Mock 与 ROS/Gazebo 物理仿真之间无缝切换验证，更为决赛阶段向 Wheeltec S100 (RK3588) 真机的零改码移植提供了坚实的软件工程保障。
