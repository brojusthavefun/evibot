# 2026 华为嵌入式软件大赛（HEC）- 实物组总决赛
# 实物作品完整技术方案报告（决赛真机落地版）

<table style="width: 100%; border-collapse: collapse; font-size: 9.5pt; margin-top: 15px; margin-bottom: 15px;">
  <tr>
    <td style="width: 12%; font-weight: bold; text-align: center; background-color: #fafbfc; border: 1px solid #333; padding: 8px;">队伍名称</td>
    <td colspan="8" style="text-align: center; font-weight: bold; font-size: 11.5pt; border: 1px solid #333; padding: 8px;">雪峰の土豆</td>
  </tr>
  <tr>
    <td style="font-weight: bold; text-align: center; background-color: #fafbfc; border: 1px solid #333; padding: 8px;">课题名称</td>
    <td colspan="8" style="text-align: center; font-weight: bold; font-size: 11.5pt; border: 1px solid #333; padding: 8px;">EviBot — 证据驱动的家庭主动巡检机器人</td>
  </tr>
  <tr>
    <td style="font-weight: bold; text-align: center; background-color: #fafbfc; border: 1px solid #333; padding: 8px;">真机平台</td>
    <td colspan="8" style="text-align: center; font-size: 10pt; border: 1px solid #333; padding: 8px;">轮趣 Wheeltec S100 Plus（Embedfire LubanCat-4 RK3588S / Ubuntu 22.04 / ROS 2 Humble / Orbbec Astra S / N10P / 讯飞 M260C）</td>
  </tr>
  <tr>
    <td style="font-weight: bold; text-align: center; background-color: #fafbfc; border: 1px solid #333; padding: 10px;">课题与决赛交付概述</td>
    <td colspan="8" style="text-align: justify; line-height: 1.6; border: 1px solid #333; padding: 10px;">
      针对传统家庭巡检机器人“固定路线抓拍 + 未报错即默认安全”导致遮挡漏检被伪装为正常的核心痛点，本项目提出<strong>“把确认（Confirmation）作为一等公民”</strong>的证据驱动主动巡检系统 <strong>EviBot</strong>。系统构建 <strong>L0 掠过、L1 主动抵近/差速对中变焦、L2 多源交叉（模拟 IoT + M260C 语音）、L3 显式未确认（正交 <code>abnormal_clues</code> 异常线索）</strong> 四级有界证据链与在线 POMDP 决策引擎，并通过 <code>RobotClaw</code> 六原语抽象层与声明式 <code>Capability Profile</code> 实现认知决策层与底层硬件的严格解耦。<br/>
      在决赛真机落地阶段，团队在保持上层决策核心兼容的前提下，完成从初赛 ROS 1 Noetic + Gazebo 向真机 <strong>轮趣 S100 Plus（RK3588S + ROS 2 Humble + Nav2 MPPI）</strong> 的跨代迁移：自训 8 类 YOLOv8n 并采用 <code>hybrid_head_int8_fp16_tail</code> 混合量化部署至 6 TOPS RK3588S NPU（纯推理 <code>27.8–29.4 ms</code>，端到端 <code>45.7–49.5 ms</code>）；接入 Astra S D2C 深度前向安全防撞、<code>/depth_scan</code> 3D 避障投影与无云台差速对中重拍；落地非阻塞控制后端（<code>0.1291 s</code> 急停锁存）、纯本地离线 UI 与单文件 HTML 报告；并完成 G0–G5 分阶段真机实测、<code>45/45</code> 目标级全量实机验收（40 静态 + 5 动态 <code>[M]</code>）、<code>3</code> 对（6 轮）真机成对对照实验（含 3 次生产策略完整巡检）及 <code>3/3</code> 断网冷启动验证（<code>37.3–37.7 s</code> 就绪）。
    </td>
  </tr>
  <tr style="background-color: #fafbfc; font-weight: bold; text-align: center;">
    <td style="border: 1px solid #333; padding: 6px;">角色</td>
    <td style="border: 1px solid #333; padding: 6px;">姓名</td>
    <td style="border: 1px solid #333; padding: 6px;">性别</td>
    <td style="border: 1px solid #333; padding: 6px;">学历</td>
    <td style="border: 1px solid #333; padding: 6px;">学校</td>
    <td style="border: 1px solid #333; padding: 6px;">专业</td>
    <td style="border: 1px solid #333; padding: 6px;">毕业时间</td>
    <td style="border: 1px solid #333; padding: 6px;">邮箱</td>
    <td style="border: 1px solid #333; padding: 6px;">电话</td>
  </tr>
  <tr style="text-align: center;">
    <td style="font-weight: bold; border: 1px solid #333; padding: 6px;">队长</td>
    <td style="border: 1px solid #333; padding: 6px;">吴文峰</td>
    <td style="border: 1px solid #333; padding: 6px;">男</td>
    <td style="border: 1px solid #333; padding: 6px;">本科</td>
    <td style="border: 1px solid #333; padding: 6px;">合肥工业大学</td>
    <td style="border: 1px solid #333; padding: 6px;">测控技术与仪器</td>
    <td style="border: 1px solid #333; padding: 6px;">2028 年 7 月</td>
    <td style="border: 1px solid #333; padding: 6px; font-size: 8.5pt;">2576518537@qq.com</td>
    <td style="border: 1px solid #333; padding: 6px; font-size: 8.5pt;">18122900593</td>
  </tr>
  <tr style="text-align: center;">
    <td style="font-weight: bold; border: 1px solid #333; padding: 6px;">队员 1</td>
    <td style="border: 1px solid #333; padding: 6px;">韦勇剑</td>
    <td style="border: 1px solid #333; padding: 6px;">男</td>
    <td style="border: 1px solid #333; padding: 6px;">本科</td>
    <td style="border: 1px solid #333; padding: 6px;">合肥工业大学</td>
    <td style="border: 1px solid #333; padding: 6px;">测控技术与仪器</td>
    <td style="border: 1px solid #333; padding: 6px;">2028 年 7 月</td>
    <td style="border: 1px solid #333; padding: 6px; font-size: 8.5pt;">yojay688@163.com</td>
    <td style="border: 1px solid #333; padding: 6px; font-size: 8.5pt;">18156511986</td>
  </tr>
  <tr style="text-align: center;">
    <td style="font-weight: bold; border: 1px solid #333; padding: 6px;">队员 2</td>
    <td style="border: 1px solid #333; padding: 6px;">杨雨轩</td>
    <td style="border: 1px solid #333; padding: 6px;">男</td>
    <td style="border: 1px solid #333; padding: 6px;">本科</td>
    <td style="border: 1px solid #333; padding: 6px;">合肥工业大学</td>
    <td style="border: 1px solid #333; padding: 6px;">测控技术与仪器</td>
    <td style="border: 1px solid #333; padding: 6px;">2028 年 7 月</td>
    <td style="border: 1px solid #333; padding: 6px; font-size: 8.5pt;">3219282736@qq.com</td>
    <td style="border: 1px solid #333; padding: 6px; font-size: 8.5pt;">—</td>
  </tr>
  <tr>
    <td colspan="9" style="border: 1px solid #333; padding: 6px 10px; font-size: 9pt; color: #555;">
      <em>版本说明：本报告在初赛理论与仿真基线（第 1–6 章，保留初赛参数预估语境）的基础上，新增第 7–8 章完整记录轮趣 S100 Plus（RK3588S）决赛真机硬件标定、ROS 2 / NPU 部署、45/45 目标级验收、成对实机对照、G0–G5 实测与诚实交付边界（当前日期：2026-12-03 封箱交付版）。</em>
    </td>
  </tr>
</table>

---

<div style="page-break-before: always;"></div>

## 全书目录导航（Table of Contents）

> [!NOTE]
> **篇章衔接导读**：第 1–6 章阐述 EviBot 的核心问题立论、四层解耦架构、L0–L3 证据状态机/NBV 理论模型以及初赛 Gazebo 三房间物理仿真基线（其中初赛阶段针对假定型号 `wheeltec_s100.yaml` 的 `0.30 m` 相机高度与 `4` 麦阵列预估，在真机到货后已统一由第 7 章实测 `profiles/wheeltec_s100_plus.yaml` 的 `0.2144 m` 与 M260C 6 麦标定替换并落地）。第 7–8 章完整呈现决赛真机工程实现与可溯源实测数据。

- [第 1 章 课题概述与方案立论](chapter1_overview.md)
  - 1.1 背景与行业痛点：被伪装的家庭安全
  - 1.2 核心立论：把“确认”升级为一等公民
  - 1.3 项目总体目标
  - 1.4 三大核心创新点
  - 1.5 与现有技术方案横向对比
- [第 2 章 家庭巡检场景建模与可验证需求定义](chapter2_scenarios_and_requirements.md)
  - 2.1 家庭非结构化环境的感知挑战与六大风险域
  - 2.2 12 条可验证家庭巡检项规范表
  - 2.3 关键需求设计逻辑说明（L1 最低门槛与 D3 专项立论）
  - 2.4 基于空间拓扑聚类的单向无折返巡检动线
- [第 3 章 系统总体架构设计](chapter3_system_architecture.md)
  - 3.1 四层解耦架构概览
  - 3.2 各层核心职责与边界划分
  - 3.3 一次完整主动巡检的交互时序图
- [第 4 章 RobotClaw 工具层组件与能力抽象设计](chapter4_robotclaw_components.md)
  - 4.1 RobotClaw 设计哲学与六大核心工具原语
  - 4.3 工具层 JSON Schema 与数据结构定义
  - 4.4 Capability Profile 硬件能力声明与跨平台解耦机制
  - 4.5 工具选择策略与防呆安全机制
- [第 5 章 算法设计：证据驱动的主动巡检与视点决策](chapter5_algorithm_design.md)
  - 5.1 Next-Best-View (NBV) 视点信息增益与可见性模型
  - 5.2 四级证据链状态机与严格判据契约
  - 5.3 多模态交叉验证规则与冲突消解机制
  - 5.4 形式化终止条件与有界性证明
- [第 6 章 初赛仿真系统实现与对比验证基线](chapter6_implementation_and_validation.md)
  - 6.1 Gazebo 三房间家庭仿真环境与真值靶标构建
  - 6.2 跨房间门洞拓扑导航与激光反应式避障实现
  - 6.3 四大核心量化评估指标定义
  - 6.4 固定路线基线 vs 主动取证策略成对实验对比
  - 6.5 全量 12 项巡检实测证据清单（仿真物理引擎输出）
  - 6.6 硬件参数敏感性扫描与边界案例分析
- [**第 7 章 决赛真机硬件落地、ROS 2 迁移与 RK3588S NPU 系统实现**](chapter7_finals_hardware_and_adaptation.md)
  - 7.1 轮趣 S100 Plus 真机实测标定与 Capability Profile 对齐
  - 7.2 跨代架构迁移：ROS 1 Noetic → ROS 2 Humble 与 Nav2 工程调优
  - 7.3 RK3588S NPU 端侧视觉感知与 `hybrid_head` INT8 混合量化
  - 7.4 无云台主动补盲、`belief_pomdp` 在线决策、正交线索与离线控制后端
- [**第 8 章 决赛真机分级验收（G0–G5）、45 例实测、成对对照与赛场交付方案**](chapter8_finals_validation_and_delivery.md)
  - 8.1 G0–G5 分阶段真机安全与功能验收结果总览
  - 8.2 决赛靶标（T1–T5）45/45 全量真机目标级实测与成对对照分析
  - 8.3 3 次独立断网冷启动与故障恢复实测验证
  - 8.4 初赛工程预估 vs 决赛真机实测闭环对照
  - 8.5 已知诚实边界与决赛现场快速部署工具链（`<=10 min`）
  - 附录：决赛真机工程目录结构与冻结基线清单




---

# 第 1 章 课题概述

---

## 1.1 背景与行业痛点：被伪装的家庭安全

随着老龄化社会加速与智能家居产业发展，具备自主移动能力的家庭巡检机器人正逐渐从“概念玩具”迈向“刚需管家”。然而，当前市场上主流的家庭巡检方案普遍采用**“固定路线巡逻 + 路过打卡拍照 + 视觉大模型生成报告”**的传统范式。这种范式在实际落地中暴露出一个致命的系统性失效模式：

```
[传统巡检失效链条]
机器人沿固定路线经过客厅 
    → 相机视场单向，门扇被立柜阻挡 40% 
    → 远距离低分辨率单帧检测未见明显红框 
    → 系统默认判定“正常” 
    → 报告输出：“入户门状态：安全关闭” 
    → 真实结果：门扇开缝 3cm，暗藏入侵与风雨风险
```

> [!CAUTION]
> **常规巡检的致命缺陷：漏检被伪装成了安全**  
> 在家庭复杂非结构化环境中，由于单向视角遮挡、背光弱光、反光干扰以及传感器盲区，机器人“路过看一眼”根本无法获取充分信息。但在现有系统的设计逻辑中，只要模型没有在极低置信度下报出异常，系统就会将“未检测出”直接等同于“确定安全”。**这不是视觉算法识别准确率的问题，而是认知架构上的根本缺陷**。

---

## 1.2 核心立论：把“确认”升级为一等公民

针对上述致命痛点，本项目提出核心立论：

> **“家庭巡检最大的风险不是‘看不见’，而是‘以为自己看见了’。”**

巡检的核心价值在于**排障与保全**，而非生成一份虚假的安慰剂报告。如果一个巡检系统无法判断自己是否真正获得了决定性视点，那么其得出的任何“安全”结论在工程上都是不可信的。

EviBot 的核心解法是将**“确认（Confirmation）”**作为系统的一等公民，构建**四级证据链模型（Level 0 至 Level 3）**，将机器人的工作成果从单一脆弱的“结论清单”转变为透明、可复核、具备证据回溯能力的“证据清单”：

```mermaid
flowchart LR
    Start([巡检项触发]) --> L0{"L0 掠过<br/>视野无异常且置信度高?"}
    L0 -- 是 --> L0_Done[标记 L0: 顺利掠过]
    L0 -- 否 (疑似/遮挡) --> L1{"L1 抵近<br/>换视角/变焦信息增益充分?"}
    L1 -- 是且确认 --> L1_Done[标记 L1: 近距确认]
    L1 -- 仍冲突/单重视角不足 --> L2{"L2 交叉<br/>调用IoT/双向语音交叉互验?"}
    L2 -- 成功消解冲突 --> L2_Done[标记 L2: 多源交叉确认]
    L2 -- 物理不可达/本质不确定 --> L3[标记 L3: 显式未确认<br/>保全证据并升级人工]
```

- **L0 (掠过 / Glance)**：巡检点常规视场内清晰无遮挡，未见任何异常体征，快速通过。
- **L1 (抵近 / Approach)**：发现微弱疑似目标或关键部位处于视线遮挡边界，机器人主动规划下一最佳视点（Next-Best-View），靠近、停留或细节变焦观察。
- **L2 (交叉 / Cross-Validation)**：单凭光学视觉存在固有物理模糊（如灶台强光反光疑似火光、远视水蒸气疑似烟雾），系统主动调取环境 IoT 遥测（燃气传感器/功率插座）或双向语音问询进行第二信源互验。
- **L3 (显式未确认 / Explicitly Unconfirmed)**：三源验证后依然存在逻辑冲突，或遭遇物理上不可完全确定的场景（如老人长时间静止且语音无应答——机器物理上无法分辨熟睡与昏迷）。系统绝不强行猜测，而是显式标记 L3，将高价值证据链回传并升级人工干预。

---

## 1.3 项目总体目标

EviBot 致力于打造一套**在资源受限嵌入式平台（如 RK3588，6 TOPS NPU）上稳定运行的、以证据驱动为核心的高可信家庭主动巡检机器人系统**：
1. **认知闭环**：摆脱静态路径依赖，实现“感知不确定性驱动主动机动”（Active Perception），让机器人通过移动与换位去消除认知模糊。
2. **证据可溯**：每一条巡检结论均附带证据等级、信源支撑、遮挡指数与置信度，使安防巡检结果经得起法理与工程复核。
3. **极简迁移**：设计软硬件解耦的 Capability Profile 体系，使高层证据决策逻辑与底层具体机械底盘、传感器型号完全隔离，实现跨平台“零改码迁移”。

---

## 1.4 三大核心创新点

### 创新点 1：评价对象革新 —— 从“识别准确率”到“结论可信度”
传统方案盲目在边缘端堆叠多模态大模型，追求实验室标称的 mAP 提升，却忽视了开集家庭场景下的幻觉与盲区风险。EviBot 率先将评价准绳从单纯的“识别准不准”转向“系统知不知道自己不知道”。系统独创**“未确认项显性化率（Explicit Unconfirmed Identification Rate）”**，把原本隐藏在水面下的假阴性漏检转化为显式的 L3 待核查工单，从根本上消除了假安全感。

### 创新点 2：范式颠覆 —— 动作即感知（Action-as-Perception）
在 EviBot 体系中，机器人的移动、转向、急停与变焦不再是割裂的“导航任务”，而是服务于认知的信息获取手段。系统构建了基于**信息增益（Information Gain, IG）与运动代价值（Cost）比率**的 Next-Best-View（NBV）局部机动优化算法。机器人在遇到可疑风险时，自主计算能够最大程度消除熵值（遮挡、模糊度）的观察位姿，实现“以动解惑”。

### 创新点 3：架构解耦 —— Capability Profile 软硬件零耦合抽象
提出面向巡检能力的 Capability Profile 规范，将底盘机动能力（差速/全向/有无横移）、视场几何约束（安装高度、垂直水平 FOV）、计算算力规格与传感器池抽象为统一描述配置。高层 EvidenceAgent 仅基于统一 RobotClaw 工具层交互，更换真机或不同构型底盘仅需更新一份 YAML 配置，彻底解决嵌入式机器人“一机一套代码”的碎片化顽疾。

---

## 1.5 与现有技术方案横向对比

| 评估维度 | 传统固定路线巡检小车 | 消费级全向移动管家 (大模型直推) | EviBot (证据驱动家庭主动巡检) |
|---|---|---|---|
| **决策驱动机制** | 预设路点定时轮询 (Waypoints) | 端到端视觉大模型 (VLM) 直出文本 | **四级证据链与认知熵驱动 (L0-L3)** |
| **视点选择策略** | 盲目路过，无自适应调整 | 固定视点或单纯转向人脸 | **Next-Best-View 信息增益最优规划** |
| **遮挡与死角处理** | 视而不见，默认记为正常 (假安全) | 产生视觉幻觉，胡乱臆测 | **主动抵近换角，彻底消除盲区** |
| **多源信息融合** | 独立孤立，仅有单传感器报警 | 单一依赖视觉图像分析 | **视觉 + 边缘变焦 + IoT遥测 + 语音双向交叉 (L2)** |
| **对不可知风险响应** | 无感知，直接漏报 | 强行给出猜测性结论 | **显式标定 L3 未确认，证据保全并升级人工** |
| **输出报告形态** | 简单的勾选清单 (OK/Fail) | 散漫自然语言文本描述 | **结构化高可信证据清单 (含等级/信源/时戳/依据)** |
| **软硬件移植性** | 强绑定特定底盘通信协议 | 强绑定特定硬件模组与云端API | **Capability Profile 硬件解耦，零改码适配** |
| **嵌入式端侧功耗** | 极低（但基本无有效智能） | 极高（需端侧百亿模型或极强算力） | **按需调用轻量工具链，RK3588 (6 TOPS) 丝滑落地** |

---

## 1.6 本章小结

本章系统梳理了家庭巡检中“漏检被伪装成安全”的核心失效模式，确立了 EviBot “证据驱动、确认优先”的立论基石，并给出了贯穿全文的 4 级证据链模型与三大创新支柱。后续章节将从场景落地需求、系统总体架构、RobotClaw 工具层、核心证据决策算法及虚实验证等维度展开详细论述。




---

# 第 2 章 家庭巡检场景建模与可验证需求定义

---

## 2.1 家庭非结构化环境的感知挑战与六大风险域

不同于工业厂房或变电站等结构化巡检场景，真实家庭环境具有**空间紧凑、遮挡密集、光照动态变化剧烈、人员活动不可预测**四大特征。机器人在执行日常安防与照料巡检时，往往面临如下物理感知瓶颈：

1. **几何视线遮挡（Line-of-Sight Occlusion）**：鞋柜、餐桌、床体与半掩门扇使得底盘低矮视角（相机安装高度约 `0.10 m ~ 0.30 m`）在走廊主干道上路过时，无法直接观测门锁舌、地面散落物或床榻死角。
2. **光学物理歧义（Optical Ambiguity）**：阳台逆光、灶台不锈钢面板强反光、烹饪水蒸气漫反射等现象，使单帧视觉检测极易出现高假阳性（误把反光当火光、把水汽当烟雾）或高假阴性（白天强光下看不出顶灯未关）。
3. **单模态本质不可判定性（Inherent Unobservability）**：面对卧床或沙发上长时间静止的老人，任何纯视觉模型都无法从外观上严格区分“安稳熟睡”与“突发昏迷/失能”。

围绕上述真实痛点，本项目将家庭安全巡检需求收敛为**六大风险域、四大防线维度**，并严格定义为 **12 条物理可验证、证据可回溯的标准巡检项**。

```mermaid
flowchart TD
    Root["EviBot 家庭主动巡检体系 (12 项)"]
    Root --> CatA["一、外围门窗防线 (A1-A2)<br/>防入侵 / 防风雨"]
    Root --> CatB["二、水火厨卫用电防线 (B1-B2, E1-E2)<br/>防燃气泄漏 / 防干烧 / 防溢水能耗"]
    Root --> CatC["三、室内动线与环境防线 (C1-C3)<br/>防绊倒阻碍 / 防早期火灾"]
    Root --> CatD["四、重点人群与内防线 (D1-D3)<br/>防陌生人闯入 / 老人失能兜底"]

    CatA --> A1["A1 入户门未关/未锁 (L1)"]
    CatA --> A2["A2 窗户/阳台门未关 (L1)"]
    CatB --> B1["B1 燃气灶未关/旋钮未归位 (L2)"]
    CatB --> B2["B2 大功率电器未断电 (L2)"]
    CatB --> E1["E1 水槽水龙头未关/溢水 (L1)"]
    CatB --> E2["E2 照明/空调异常未关 (L2)"]
    CatC --> C1["C1 地面散落障碍物 (L1)"]
    CatC --> C2["C2 逃生通道/走廊被堵 (L1)"]
    CatC --> C3["C3 室内烟雾/明火 (L2)"]
    CatD --> D1["D1 陌生人员/异常逗留 (L2)"]
    CatD --> D2["D2 重点关注人员不在预期位 (L2)"]
    CatD --> D3["D3 人员长时间异常静止 (强制 L3)"]
```

---

## 2.2 12 条可验证家庭巡检项规范表

每一条巡检项均包含明确的**异常物理判据、视觉与几何可观测特征、可调用交叉信源**以及系统强制要求的**最低证据等级（Minimum Evidence Level）**。低于最低证据等级的草率观测一律不允许作为正常结案依据。

| 编号 | 巡检项名称 | 所属区域 | 风险等级 | 异常物理判据 | 可观测视觉/几何特征 | 可调用交叉信源 | 最低证据等级 | 典型盲区与物理陷阱 |
|:---:|:---|:---:|:---:|:---|:---|:---|:---:|:---|
| **A1** | 入户门未关 / 未锁 | 门厅走廊 (`hallway`) | 高危 | 门扇与门框存在可见缝隙（`> 1 cm`），或锁舌未完全弹出入槽 | 门缝宽度、门把手倾角、锁舌阴影 | `iot_door_contact`（门磁） | **L1 (抵近)** | 路过侧视受玄关墙角遮挡，必须抵近门框正侧方观察 |
| **A2** | 窗户 / 阳台门未关 | 卧室 (`bedroom`) | 中危 | 窗扇开启角 `> 5°`，或推拉窗开启缝隙 `> 3 cm` | 窗框夹角、窗扇反光缝隙、纱窗位移 | `iot_window_sensor`、`iot_wind_rain` | **L1 (抵近)** | 窗帘半掩或逆光强反光导致远距误判为闭合 |
| **B1** | 燃气灶未关 / 旋钮未归位 | 厨房 (`kitchen`) | 特危 | 灶眼有可见火焰，或控制旋钮偏离垂直关闭位（`> 15°`） | 火焰连通域、旋钮指针刻度角 | `iot_gas_sensor`（厨房燃气浓度 ppm） | **L2 (交叉)** | 阳光射入灶台产生金属反光易误报火光；必须结合旋钮特写与燃气浓度（`< 50 ppm`）交叉核验 |
| **B2** | 大功率电器未断电 | 厨房 (`kitchen`) | 高危 | 电暖器/电烤箱指示灯常亮，且房间无人超过 15 分钟 | 面板 LED 指示灯状态、插头连接状态 | `iot_smart_plug_power`（智能插座功率 W） | **L2 (交叉)** | 指示灯微弱远视难辨；需调取插座实时功率（`< 15 W` 为待机安全）交叉确认 |
| **C1** | 地面散落障碍物 | 门厅走廊 (`hallway`) | 中危 | 室内主动线上存在高度 `> 2 cm` 的异物（纸箱、拖鞋、线缆） | 地面轮廓边缘、深度突变、投影阴影 | `lidar_scan_low`（低矮激光测距，预留扩展接口） | **L1 (抵近)** | 无云台底盘在过近距离（`< 0.6 m`）处于下视盲区，需拉开至合理视距（`0.8 ~ 1.5 m`）正面复核 |
| **C2** | 逃生通道 / 走廊被堵 | 门厅走廊 (`hallway`) | 高危 | 走廊或门厅有效通行净宽 `< 机器人宽度 + 10 cm`（`< 45 cm`） | 墙面间距截面、堆积物边界 | `lidar_clearance_scan`（激光截面扫描，预留扩展接口） | **L1 (抵近)** | 单侧视角易受堆积物自身遮挡，需换视角确认通道净空 |
| **C3** | 室内烟雾 / 明火 | 厨房 (`kitchen`) | 特危 | 空间局部出现漫反射半透明烟雾或明火闪烁特征 | 灰度梯度弥散度、火光色温特征 | `iot_smoke_sensor`（烟感 ppm）、`iot_temp_sensor`（温度 °C） | **L2 (交叉)** | 厨房烹饪水蒸气极易引发纯视觉误报；必须协同烟感（`< 20 ppm`）与环境温度（`10 ~ 42 °C`）双源互验 |
| **D1** | 陌生人员 / 异常逗留 | 客厅 (`living_room`) | 高危 | 识别到未登记人员特征或异常体态，逗留时长 `> 30 s` | 人脸/体态轮廓、活动轨迹 | `ask_human_voice`（双向语音问询） | **L2 (交叉)** | 侧脸或背光导致单视角识别置信度不足，需抵近换角并通过语音应答确认现场安全 |
| **D2** | 重点关注人员不在预期位 | 卧室 (`bedroom`) | 中危 | 预期时段内老人/儿童不在卧室床榻且未在活动区 | 人体姿态关键点、床榻区域目标检测 | `iot_bed_pressure`（床垫在床传感）、`ask_human_voice` | **L2 (交叉)** | 床体遮挡导致门口远视（`> 2.2 m`）模糊，需抵近床侧结合床垫压力与语音交叉确认 |
| **D3** | 人员长时间异常静止 | 卧室 (`bedroom`) | 特危 | 人体处于卧姿/蜷缩且持续静止 `> 60 s`，语音交互无应答 | 人体姿态、微动变化、语音响应状态 | `ask_human_voice`（健康问询） | **L3 (未确认)** | **物理本质不可确认**：机器无法凭外观区分熟睡与昏迷。问询超时无应答时，强制标定 `L3_未确认` 并升级人工 |
| **E1** | 水槽水龙头未关 / 溢水 | 厨房 (`kitchen`) | 高危 | 水龙头有持续水流下落，或水槽台面出现漫出反光 | 垂直水流纹理、台面反光区域 | `iot_water_leak`（水浸传感器） | **L1 (抵近)** | 细小水流在远距信噪比极低，需抵近水槽正前方复核 |
| **E2** | 照明 / 空调异常未关闭 | 门厅走廊 (`hallway`) | 低危 | 区域连续 30 分钟无人，但主照明或空调持续开启运行 | 顶灯照度、空调导风板状态与指示灯 | `iot_light_switch`、`iot_ac_status` | **L2 (交叉)** | 白天环境光强时视觉难以判断顶灯与空调待机状态，需查询智能家居网关开关状态交叉核验 |

---

## 2.3 关键需求设计逻辑说明

### 1. 为什么正式清单中所有巡检项最低要求均为 L1 及以上？
在复杂家庭环境中，机器人在主通道上“路过瞥一眼（L0）”极易受到门框、餐桌或光照角度干扰。将 12 项核心安防任务的最低证据等级设定为 `L1_抵近` 或 `L2_交叉`，从契约层面杜绝了“路过没报错就当成安全”的传统巡检弊端。（系统保留 `L0_掠过` 能力并在 Golden Case 1 中独立验证，用于常规开阔路面快速通行）。

### 2. 为什么 `D3`（人员长时间静止）的最低证据等级强制设为 `L3_未确认`？
这是整套 EviBot 方案的核心记忆点与工程伦理基石。当老人在床上或沙发上长时间静止且对机器人的语音问询（`“您好，请问身体有不适吗？”`）无任何应答时，受限于消费级移动机器人的非接触式传感器能力，**机器人在物理上不可能 100% 区分“深度睡眠”与“突发昏迷/猝死”**。此时任何“判定为正常”都是致命的假阴性冒险，而盲目拉响最高级别火警又会造成狼来了效应。显式输出 `L3_未确认`、附带现场高清证据切片与问询录音并立即推送家属/社区人工介入，是唯一负责任的工程闭环。

---

## 2.4 基于空间拓扑聚类的单向无折返巡检动线

若直接按风险编号字母序（`A1 → A2 → B1 → B2 → C1 ...`）机械执行，机器人将在门厅、卧室、厨房、客厅之间来回折返穿门多达 8 次，不仅大幅增加运动能耗与耗时，也增加了狭窄门洞通行时的擦碰风险。

为此，EviBot 将 12 项巡检任务按三房间物理空间拓扑进行**单向顺路聚类（Single-Pass Topological Routing）**，形成一条“零回头路”的闭环动线：

```mermaid
flowchart LR
    Spawn(["起点 (-2.0, -0.5)"]) --> Zone1
    subgraph Zone1 ["第一站：门厅走廊 (hallway)"]
        C2["C2 通道净空"] --> C1["C1 地面障碍"] --> E2["E2 照明空调"] --> A1["A1 入户门锁"]
    end
    Zone1 -- "穿过入户门洞<br/>(1.00, -0.70)→(1.00, 0.38)" --> Zone2
    subgraph Zone2 ["第二站：客厅 (living_room)"]
        D1["D1 人员逗留排查"]
    end
    Zone2 -- "沿 y=0.38 主轴线向东<br/>穿过卧室门洞 x=2.30" --> Zone3
    subgraph Zone3 ["第三站：卧室 (bedroom)"]
        D2["D2 人员在位"] --> D3["D3 静止问询 (L3)"] --> A2["A2 卧室窗户"]
    end
    Zone3 -- "穿过厨房门洞 x=6.22<br/>切入走道 x=5.60" --> Zone4
    subgraph Zone4 ["第四站：厨房 (kitchen)"]
        B2["B2 大功率电器"] --> C3["C3 烟雾明火"] --> B1["B1 燃气灶台"] --> E1["E1 水槽溢水"]
    end
```

* **动线收益**：跨房间穿门次数由字母序的 **8 次缩减为 3 次**，全流程巡检总行程由 `~61.4 m` 缩短至 **`30.9 m`**（缩减约 `49.7%`），同时保证了报告落盘时仍按 `A1 ~ E2` 标准编号有序输出。
* **配置文件映射**：上述空间聚类动线与各巡检点的初始视点（`pose`）、备选抵近视点（`alt_views`）及交叉信源（`cross_sources`）已完整固化于机器可读清单 [`data/checklist_12.yaml`](file:///home/tonywu/evibot/data/checklist_12.yaml)。




---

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




---

# 第 4 章 RobotClaw 工具层组件与能力抽象设计

---

## 4.1 RobotClaw 设计哲学：让“动作”与“感知质量”成为一等原语

传统移动机器人软件栈中，导航（如 ROS `move_base`）、视觉检测（如 YOLO/VLM 节点）与智能家居通信往往各自独立，上层逻辑只能拿到一个孤立的识别标签（如 `"normal"`），而无法获知**“这张图是在多大遮挡下拍的”、“变焦画面是否模糊”、“传感器读数是否已经过期”**。

为此，EviBot 設計了 **RobotClaw 统一能力工具层**（代码定义见 [`src/robotclaw/interface.py`](file:///home/tonywu/evibot/src/robotclaw/interface.py)），遵循三大核心设计原则：
1. **质量内嵌（Quality-Aware Return）**：每个感知与交互工具必须在返回值中显式携带可观测质量指标（`occlusion` 遮挡度、`sharpness` 清晰度、`stale` 时效性、`no_response` 响应状态），供上层判断证据是否充分。
2. **失败显式化（Failure-as-Evidence）**：导航不可达（`reached=False`）、通信超时或传感器异常不抛出未受控崩溃，而是转化为结构化状态码记录进审计轨迹，驱动证据状态机向 `L3_未确认` 保守收敛。
3. **唯一证据出口（Single Exit Point）**：禁止决策层直接拼凑文本报告，所有巡检结论必须通过 `emit_evidence` 封装为强类型 `EvidenceRecord` 提交。

---

## 4.2 六大核心工具语义定义与契约规范

[`RobotClawInterface`](file:///home/tonywu/evibot/src/robotclaw/interface.py#L99-L133) 定义了上层 `EvidenceAgent` 可调用的全部 6 个原语工具：

| 工具名称 | 函数签名 | 核心职责与物理语义 | 质量与状态反馈字段 | 对应证据阶段 |
|:---|:---|:---|:---|:---:|
| **`move_to`** | `move_to(target_pose: Pose2D, mode: NavigationMode) -> MoveResult` | 驱动底盘机动至目标 2D 位姿 `(x, y, theta)`；支持 `fast`（巡航）、`careful`（抵近对准）、`silent` 三种模式 | `reached: bool`、`cost: float`（耗时/代价）、`final_pose: Pose2D`、`error_message` | L0 初检就位 / L1 抵近换视角 |
| **`observe`** | `observe(target_name: str, dwell_ms: int = 500) -> ObserveResult` | 面向目标物停稳曝光观察，返回目标检测框列表、场景图状态及几何遮挡度 | `occlusion: float` (`[0, 1]`)、`detections[].confidence`、`scene_graph`、`is_valid` | L0 掠过 / L1 换位复核 |
| **`zoom_in`** | `zoom_in(bbox: List[float], level: float = 2.0) -> ZoomResult` | 对候选目标框 `[x_min, y_min, x_max, y_max]` 执行高分辨裁剪重检测或靠近变焦特写 | `sharpness: float` (`(0, 1]`)、`detections[]`、`crop_path`、`is_valid` | L1 细节确认（如旋钮刻度/锁舌） |
| **`query_iot`** | `query_iot(device_id: str, metric: str) -> IotResult` | 查询环境关联物联网传感器实时遥测（燃气浓度、功率、烟感、温度、床垫压力、开关状态） | `value: float`、`timestamp: float`、`stale: bool`（是否过期失效） | L2 多源异构交叉验证 |
| **`ask_human`** | `ask_human(question: str, timeout_s: float = 5.0) -> AskHumanResult` | 向现场人员发起定向语音播报并监听应答，用于陌生人核实或卧床老人健康确认 | `answer: Optional[str]`、`confidence: float`、`no_response: bool`、`response_time_s` | L2 语音交叉 / L3 无应答升级判定 |
| **`emit_evidence`** | `emit_evidence(evidence: EvidenceRecord) -> bool` | 将单条巡检项的最终证据等级、信源列表、置信度与全链路调用轨迹落盘存证 | 返回 `bool` 确认落盘成功；若被拒绝则触发运行期契约异常 | L0 / L1 / L2 / L3 统一结案出口 |

---

## 4.3 工具层 JSON Schema 与数据结构定义

为保证纯 Python 契约测试、ROS 仿真节点与实机端侧推理之间的数据交换绝对严密，六大工具的输入参数与返回数据结构严格遵循如下 JSON Schema 规范：

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "RobotClaw Tool Layer Contract v1.0",
  "definitions": {
    "Pose2D": {
      "type": "object",
      "required": ["x", "y", "theta"],
      "properties": {
        "x": { "type": "number", "description": "世界坐标系 X (m)" },
        "y": { "type": "number", "description": "世界坐标系 Y (m)" },
        "theta": { "type": "number", "description": "朝向偏航角 Yaw (rad)" }
      }
    },
    "DetectionItem": {
      "type": "object",
      "required": ["label", "confidence", "bbox"],
      "properties": {
        "label": { "type": "string", "description": "目标状态标签，如 door_closed / knob_off / clear" },
        "confidence": { "type": "number", "minimum": 0.0, "maximum": 1.0 },
        "bbox": {
          "type": "array",
          "items": { "type": "number" },
          "minItems": 4,
          "maxItems": 4,
          "description": "归一化边界框 [x_min, y_min, x_max, y_max]"
        },
        "depth": { "type": ["number", "null"], "description": "目标中心深度估计 (m)" }
      }
    },
    "ObserveResult": {
      "type": "object",
      "required": ["detections", "scene_graph", "occlusion", "is_valid"],
      "properties": {
        "detections": { "type": "array", "items": { "$ref": "#/definitions/DetectionItem" } },
        "scene_graph": { "type": "object", "description": "结构化场景状态属性，如 status / door_state" },
        "occlusion": { "type": "number", "minimum": 0.0, "maximum": 1.0, "description": "视线遮挡率 (<0.20 为清晰)" },
        "is_valid": { "type": "boolean" },
        "error_message": { "type": ["string", "null"] }
      }
    },
    "IotResult": {
      "type": "object",
      "required": ["device_id", "metric", "value", "timestamp", "stale"],
      "properties": {
        "device_id": { "type": "string" },
        "metric": { "type": "string", "enum": ["ppm", "watt", "celsius", "state"] },
        "value": { "type": "number" },
        "timestamp": { "type": "number", "exclusiveMinimum": 0 },
        "stale": { "type": "boolean", "description": "遥测数据是否超时过期" }
      }
    },
    "EvidenceRecord": {
      "type": "object",
      "required": ["item_id", "level", "sources", "confidence", "timestamp", "reason", "details"],
      "properties": {
        "item_id": { "type": "string", "pattern": "^(A[12]|B[12]|C[123]|D[123]|E[12]|demo_.*)$" },
        "level": { "type": "string", "enum": ["L0_掠过", "L1_抵近", "L2_交叉", "L3_未确认"] },
        "sources": { "type": "array", "items": { "type": "string" } },
        "confidence": { "type": "number", "minimum": 0.0, "maximum": 1.0 },
        "timestamp": { "type": "number" },
        "reason": { "type": "string" },
        "details": {
          "type": "object",
          "required": ["trace", "reason_codes", "approach_attempts", "tool_calls", "min_level"]
        }
      }
    }
  }
}
```

---

## 4.4 Capability Profile 硬件能力声明与跨平台解耦机制

为解决嵌入式机器人“换底盘即重写代码”的行业痛点，EviBot 将底层硬件的运动学、几何尺寸、视场角与算力约束抽离为标准化的 **Capability Profile**（位于 [`profiles/`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml) 目录）。

### 仿真代理平台 vs 决赛目标真机参数对照表

| 能力维度 | 配置键名 | 初赛 Gazebo 仿真代理平台 ([`turtlebot3_waffle.yaml`](file:///home/tonywu/evibot/profiles/turtlebot3_waffle.yaml)) | 决赛目标真机平台 ([`wheeltec_s100.yaml`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml)) | 对上层策略与适配层的影响 |
|:---|:---|:---|:---|:---|
| **平台标识** | `robot_id` | `turtlebot3-waffle-pi` | `wheeltec-s100-rk3588` | 自动标记证据日志硬件来源 |
| **运动构型** | `mobility` | `differential`（差速双轮） | `differential`（差速双轮，无横移） | 换视角前需先原地旋转对准目标航向（`abs(yaw_err) > 0.55` 原地掉头） |
| **外形尺寸** | `body (L×W×H)` | `0.281 × 0.306 × 0.141 m` | `0.437 × 0.347 × 0.274 m` | 决定过门洞安全净空裕度与前向激光防撞扇区宽度（`±22°`） |
| **独立云台** | `pan_tilt` | `none`（无俯仰云台） | `none`（无俯仰云台） | 无法靠低头消除盲区，近距 `< 0.6 m` 存在下视盲区，必须靠整车移动调整视距 |
| **RGB-D 相机** | `camera` | Raspberry Pi Cam (`62.2°×48.8°`, 高 `0.10 m`) | Orbbec Astra (`58.4°×45.5°`, 高 `0.30 m`) | 决定 `observe` 的有效视场半角（`0.51 rad`）与最佳观测视距区间 `[0.6 m, 2.2 m]` |
| **激光雷达** | `lidar` | LDS-01 (`3.5 m`, 高 `0.17 m`) | TOF_2D (`12.0 m`, 高 `0.15 m`) | 驱动 `_scan_callback` 前/左/右扇区障碍物感知与 `C1/C2` 通道净空扫描 |
| **语音交互** | `audio` | 仿真接口模拟 | 4 麦环形阵列 + 扬声器 | 支撑 `ask_human` 远场语音播报与应答采集 |
| **端侧算力** | `compute` | Cortex-A53 | **Rockchip RK3588 (6 TOPS NPU)** | 支撑端侧轻量目标检测、裁剪重识别与规则状态机毫秒级实时运行 |

---

## 4.5 工具选择策略与防呆安全机制

在 [`EvidenceAgent`](file:///home/tonywu/evibot/src/agent/agent.py) 调用 RobotClaw 六工具时，内置了四重工程防呆与工具调度策略：

1. **先机动换位、后局部变焦的渐进式 L1 策略（[`try_approach`](file:///home/tonywu/evibot/src/agent/agent.py#L108-L149)）**：
   * 当初始视点存在几何遮挡（`occlusion >= 0.20`）或距离过远/过近导致置信度不足（`confidence < 0.85`）时，优先遍历 `alt_views` 调用 `move_to(..., mode=CAREFUL)` + `observe()`（最多 `MAX_APPROACH_ATTEMPTS = 2` 次），从物理空间上消除遮挡。
   * 仅当换视角后仍需确认微小部件（如 `B1` 燃气旋钮刻度、`D2/D3` 远端床榻细节）且当前观测包含合法边界框 `bbox` 时，才触发一次 `zoom_in(bbox)`。
2. **目标绑定的多源交叉分派策略（[`try_cross`](file:///home/tonywu/evibot/src/agent/agent.py#L151-L212) 与 [`IOT_SPECS`](file:///home/tonywu/evibot/src/agent/rules.py#L71-L78)）**：
   * 严格按 `(target_id, source)` 二元组匹配传感器设备与量纲（如 `gas_stove` 绑定 `ppm < 50`、`heater_appliance` 绑定 `watt <= 15`、`kitchen_ceiling` 绑定烟感 `ppm <= 20` 与温度 `10~42 °C`）。
   * 若配置了未定义判据的信源或传感器返回 `stale=True`，严禁静默忽略，立即标记 `unresolved = True` 并记录 `cross_rule_missing` 或 `iot_stale_invalid_or_abnormal`，强制转入 `L3_未确认`。
3. **视觉冲突一票否决机制（[`_visual_conflict`](file:///home/tonywu/evibot/src/agent/agent.py#L101-L106)）**：
   * 若某次高质量清晰观察（`occlusion < 0.20` 且 `confidence >= 0.85`）明确检测出异常特征（如 `suspected_flame`），即使后续变焦或 IoT 读数正常，系统也绝不抹除先前的清晰异常证据，直接判定 `visual_conflict` 并输出 `L3_未确认` 交由人工裁决。
4. **全契约验证覆盖**：
   * 通过 [`tests/test_contract.py`](file:///home/tonywu/evibot/tests/test_contract.py)、[`tests/test_agent_flow.py`](file:///home/tonywu/evibot/tests/test_agent_flow.py) 等全量 **217 项**自动化测试（含 89 项核心契约与状态机单测及 128 项算法、跑批与评测校验回归测试），严格校验所有工具签名一致性、非有限浮点数（`NaN/Inf`）序列化安全性以及工具异常捕获降级能力。




---

# 第 5 章 算法设计：证据驱动的主动巡检与视点决策

> **核心立意**：家庭巡检最大的风险不是“看不见”，而是“以为自己看见了”。传统巡检机器人将单次远距抓拍未报错直接等同于“安全”，导致关键漏检被伪装成正常。EviBot 将“确认（Confirmation）”作为一等公民，建立覆盖 **L0 掠过、L1 抵近、L2 交叉、L3 未确认** 的全闭环四级证据链与有界代价下的 Next-Best-View（NBV）主动感知决策机制。

---

## 5.1 Next-Best-View (NBV) 视点信息增益与可见性模型

在家庭三房间巡检过程中，单重视角常受到玄关墙体、餐桌底座、逆光强反光以及相机视场角（FOV）的物理约束限制。EviBot 引入基于几何可见性先验、香农信息熵与底盘运动代价约束的主动视点选择策略（Next-Best-View, NBV）。

### 5.1.1 状态不确定性与信息熵度量
设巡检项 $i$ 关联目标物 $X_i$ 的真实安全状态为离散随机变量 $X_i \in \{\text{Normal}, \text{Hazard}\}$，当前证据集下的状态分布为 $P(X_i)$。目标状态的认知不确定性由香农信息熵度量：
$$H(X_i) = - \sum_{x \in \{\text{Normal}, \text{Hazard}\}} P(x) \log_2 P(x)$$

### 5.1.2 物理几何可见性与遮挡度建模（T4 真值与观测质量模型）
设机器人当前位姿为 $\mathbf{p} = (x, y, \theta)$，目标物空间坐标为 $\mathbf{p}_{\text{target}} = (x_t, y_t)$。定义目标相对机器人的欧氏视距 $d = \|\mathbf{p}_{\text{target}} - (x, y)\|_2$ 与视线偏角误差：
$$\Delta \psi = \left| \text{atan2}\left(\sin(\psi_{\text{target}} - \theta),\ \cos(\psi_{\text{target}} - \theta)\right) \right|, \quad \psi_{\text{target}} = \text{atan2}(y_t - y, x_t - x)$$

结合 Capability Profile 中相机水平视场半角 $\Phi_{1/2} = 0.51\text{ rad}$（对应 Orbbec Astra 标称 $58.4^\circ$ 水平 FOV 的半角 $29.2^\circ$）及无云台底盘的对焦几何约束，物理遮挡指数 $O(\mathbf{p}) \in [0, 1]$ 与观测置信度 $C(\mathbf{p})$ 分段建模如下（实现见 [`SimRobotClaw._compute_ground_truth_visibility`](file:///home/tonywu/evibot/src/robotclaw/sim_claw.py#L329-L371)）：

1. **视场外盲区（$\Delta \psi > \Phi_{1/2}$）**：目标偏离相机视锥，完全不可见，$O(\mathbf{p}) = 1.0,\ C(\mathbf{p}) = 0.10$（状态：`out_of_fov`）。
2. **近距下视/对焦盲区（$d < 0.60\text{ m}$）**：由于底盘无俯仰云台（`pan_tilt: none`），贴脸过近导致目标超出垂直视场或最小对焦距离，$O(\mathbf{p}) = 0.35,\ C(\mathbf{p}) = 0.72$（状态：`too_close`）。
3. **最佳确认视距区间（$0.60\text{ m} \le d \le 2.20\text{ m}$ 且 $\Delta \psi \le \Phi_{1/2}$）**：
   $$O(\mathbf{p}) = 0.04 + 0.08 \cdot \frac{\Delta \psi}{\Phi_{1/2}}, \qquad C(\mathbf{p}) = \max\left(0.88,\ 0.98 - 0.10 \cdot \frac{\Delta \psi}{\Phi_{1/2}}\right)$$
   此时满足高质量观测门槛 $O(\mathbf{p}) < 0.20$ 且 $C(\mathbf{p}) \ge 0.85$（状态：`clear_observed`）。
4. **远距衰减与反光模糊区（$d > 2.20\text{ m}$）**：像素分辨率下降且易受环境反光干扰：
   $$O(\mathbf{p}) = \min\big(0.60,\ 0.15 + 0.18(d - 2.20)\big), \qquad C(\mathbf{p}) = \max\big(0.50,\ 0.82 - 0.20(d - 2.20)\big)$$
   此时 $C(\mathbf{p}) < 0.85$（状态：`far_glare_suspected`），强制触发 L1 抵近机动。

### 5.1.3 结合差速运动代价的 NBV 效用函数
设候选抵近视点集合为 $\mathcal{V}_i = \{v_1, v_2, \dots, v_K\}$。对于差速驱动底盘（`mobility: differential`），从当前位姿 $\mathbf{p}_{\text{curr}}$ 机动至候选视点 $\mathbf{p}_v$ 的时间代价为：
$$\text{Cost}(\mathbf{p}_{\text{curr}}, \mathbf{p}_v) = \frac{\|\mathbf{p}_{\text{curr}}^{(xy)} - \mathbf{p}_v^{(xy)}\|_2}{v_{\text{cruise}}} + \frac{|\Delta \theta_{\text{turn}}|}{\omega_{\text{turn}}} + \tau_{\text{dwell}}$$
候选视点 $v$ 的预期信息增益为观测后熵减 $\text{IG}(v) = H(X_i) - H(X_i \mid Z_v) \propto (1 - O(\mathbf{p}_v)) \cdot C(\mathbf{p}_v)$。系统按单位代价信息增益比评估最优下一视点（实现见 [`src/agent/nbv.py`](file:///home/tonywu/evibot/src/agent/nbv.py)）：
$$v^* = \arg\max_{v \in \mathcal{V}_i} \frac{\text{IG}(v)}{\text{Cost}(\mathbf{p}_{\text{curr}}, \mathbf{p}_v)}$$

> **工程落地衔接说明**：在初赛固定户型仿真中，系统基于上述 NBV 效用函数对各目标的候选抵近位姿完成先验评估与优选排序，并将最优候选序列固化于 [`data/checklist_12.yaml`](file:///home/tonywu/evibot/data/checklist_12.yaml) 的 `alt_views` 列表中供运行时主循环（见 5.5 节）高效按序遍历；在决赛面对临时障碍物或未知场地时，[`src/agent/nbv.py::score_views`](file:///home/tonywu/evibot/src/agent/nbv.py#L81-L108) 则直接作为在线圆周候选视点采样的实时评分引擎（详见 8.2.3 节）。

---

## 5.2 四级证据链状态机与严格判据契约

EviBot 摒弃传统“未检出异常即正常”的二元逻辑，严格实行四级证据递进状态机（实现见 [`src/agent/agent.py`](file:///home/tonywu/evibot/src/agent/agent.py) 与 [`src/agent/rules.py`](file:///home/tonywu/evibot/src/agent/rules.py)）：

```mermaid
stateDiagram-v2
    [*] --> Nav_Init: 读取巡检项 item 与 min_level
    Nav_Init --> L3_Unconfirmed: 最低等级未知 或 初始导航不可达 (initial_navigation_failed)
    Nav_Init --> Observe_Init: move_to(item.pose) 成功到达

    Observe_Init --> L0_Glance: minimum_rank == 0 且 observation_normal 为真
    Observe_Init --> L1_Approach_Loop: 遮挡 >= 0.20 / 置信度 < 0.85 / minimum_rank >= 1

    state L1_Approach_Loop {
        [*] --> Try_Alt_Views: 遍历 alt_views (最多 MAX_APPROACH_ATTEMPTS = 2 次)
        Try_Alt_Views --> Try_Zoom: 换视角后仍未取得充分正常视觉证据
        Try_Alt_Views --> View_Clear: 换视角取得 observation_normal (O < 0.20, C >= 0.85)
        Try_Zoom --> View_Clear: zoom_in 满足 zoom_normal (sharpness > 0, C >= 0.85)
        Try_Zoom --> View_Insufficient: 变焦失败或仍模糊
    }

    View_Clear --> L1_Approach: minimum_rank <= 1 且无视觉冲突 (_visual_conflict == False)
    View_Clear --> L2_Cross_Verify: minimum_rank >= 2 (强制要求多源交叉互验)
    View_Insufficient --> L2_Cross_Verify: 尝试调取交叉信源补足审计记录

    state L2_Cross_Verify {
        [*] --> Query_Sources: 遍历 cross_sources (query_iot / ask_human)
        Query_Sources --> Sources_Aligned: 全部信源未过期且符合安全阈值区间
        Query_Sources --> Sources_Failed: 存在冲突 / 超时无应答 / 过期 / 规则缺失
    }

    Sources_Aligned --> L2_Cross: minimum_rank == 2 且具备正常视觉证据且无冲突
    Sources_Aligned --> L3_Unconfirmed: minimum_rank == 3 (如 D3 强制人工确认) 或无正常视觉证据
    Sources_Failed --> L3_Unconfirmed: 显式标记 reason_codes 并保全证据升级人工

    L0_Glance --> [*]: emit_evidence(L0_掠过)
    L1_Approach --> [*]: emit_evidence(L1_抵近)
    L2_Cross --> [*]: emit_evidence(L2_交叉)
    L3_Unconfirmed --> [*]: emit_evidence(L3_未确认, confidence=0.0)
```

### 四级证据评定准则与代码级阈值对照表

| 证据等级 | 枚举值 (`EvidenceLevel`) | 准入条件与数学判据（对齐 [`rules.py`](file:///home/tonywu/evibot/src/agent/rules.py)） | 输出置信度计算规则 | 典型对应巡检项 |
|:---:|:---:|:---|:---|:---|
| **L0** | `L0_掠过` | $\text{rank}(L_{\min}) = 0$，且初始视点满足 $O < 0.20$、$C \ge 0.85$、状态标签正常 | $\min_{d \in \text{det}} C(d)$ | `demo_A1_L0`（Golden Case 1 基准用例） |
| **L1** | `L1_抵近` | $\text{rank}(L_{\min}) \le 1$，经 $\le 2$ 次抵近换位或 1 次 `zoom_in`（清晰度 $S \in (0, 1]$）取得 $O < 0.20,\ C \ge 0.85$ 正常证据，且无历史高质量异常冲突 | 所有有效正常视觉证据中的最低置信度（保守下界原则） | `A1` 入户门、`A2` 窗户、`C1` 地面障碍、`C2` 走廊净空、`E1` 水槽 |
| **L2** | `L2_交叉` | $\text{rank}(L_{\min}) = 2$，具备有效正常视觉证据、无视觉冲突，且 `cross_sources` 中**全部**异构信源满足非过期（`stale=False`）与安全物理区间 | 保留有效正常视觉证据置信度下界（不因 IoT 虚增分数） | `B1` 燃气灶、`B2` 电器功率、`C3` 烟雾明火、`D1` 客厅人员、`D2` 卧床在位、`E2` 照明空调 |
| **L3** | `L3_未确认` | ① $\text{rank}(L_{\min}) = 3$（本质不可确认项）；或 ② 导航不可达；或 ③ 抵近后视觉仍不充分；或 ④ 视觉与多模态信源冲突/超时无应答 | 强制置为 **`0.0`**（代表“未形成确定性安全结论”，绝不代表风险为 0） | **`D3` 人员长时间静止无应答**，以及任何受阻/传感器冲突场景 |

---

## 5.3 多模态交叉验证规则与冲突消解机制

在 L2 交叉验证阶段，系统拒绝“单一信源掩盖另一信源异常”的危险做法，实行**双向合取验证（Conjunctive Verification）与冲突一票否决制**：

### 5.3.1 多模态传感器安全判据表（[`rules.py::IOT_SPECS`](file:///home/tonywu/evibot/src/agent/rules.py#L71-L130)）
对于巡检项配置的每一个交叉信源 $s \in \text{cross\_sources}$，必须同时满足数据时效性（`stale == False`、`timestamp > 0`、`error_message == None`）与如下物理量安全区间：

* **厨房燃气浓度（`B1: iot_gas_sensor`）**：量纲 `ppm`，安全判据 $0 \le v_{\text{gas}} < 50.0\text{ ppm}$。
* **大功率电器智能插座（`B2: iot_smart_plug_power`）**：量纲 `watt`，待机安全判据 $0 \le v_{\text{power}} \le 15.0\text{ W}$。
* **厨房复合烟温传感（`C3: iot_smoke_sensor` + `iot_temp_sensor`）**：烟雾浓度 $0 \le v_{\text{smoke}} \le 20.0\text{ ppm}$ **且** 环境温度 $10.0 \le v_{\text{temp}} \le 42.0\ ^\circ\text{C}$（用于排除烹饪水蒸气引发的视觉误报）。
* **智能床垫在床压力（`D2: iot_bed_pressure`）**：量纲 `state`，在床状态 $v_{\text{bed}} = 1.0$。
* **照明与空调网关状态（`E2: iot_light_switch` + `iot_ac_status`）**：量纲 `state`，关闭状态 $v_{\text{light}} = 0.0$ **且** $v_{\text{ac}} = 0.0$。
* **双向语音交互核验（`D1/D2: ask_human_voice`）**：要求 `no_response == False`、语音识别置信度 $C_{\text{human}} \ge 0.80$，且应答语义包含安全确认词（`“正常” / “无需担心” / “没事”`）且不含异常否定词（`“不适” / “异常” / “不舒服” / “救命”`）。

### 5.3.2 冲突仲裁与保守置信度传播
1. **高质量视觉冲突锁定（[`_visual_conflict`](file:///home/tonywu/evibot/src/agent/agent.py#L101-L106)）**：若任意一次满足质量门限（$O < 0.20,\ C \ge 0.85$）的视觉或变焦观测给出了非正常标签（如明确看到 `suspected_flame`），即便后续 IoT 读数低于阈值，系统也判定存在传感器冲突（记录 `visual_conflict`），严禁擦除异常记录，直接升级为 `L3_未确认`。
2. **保守置信度下界传播（[`_normal_visual_confidence`](file:///home/tonywu/evibot/src/agent/agent.py#L94-L99)）**：
   $$C_{\text{final}} = \min_{k \in \mathcal{K}_{\text{normal}}} \left( \min_{d \in \text{detections}_k} C(d) \right)$$
   即输出置信度严格取所有有效正常观测中的最小值，绝不因多次重复观测或调用未标定概率分布的 IoT 读数而人为虚增置信度。

---

## 5.4 形式化终止条件与有界性证明（Bounded Termination Guarantees）

为确保算法在资源受限的嵌入式端侧（RK3588）不会陷入死循环或无限机动，状态机满足以下三条硬性终止不变式：

1. **机动次数严格有界**：每个巡检项初始导航最多调用 `move_to` 1 次，L1 抵近阶段换位尝试次数满足 `approach_attempts <= MAX_APPROACH_ATTEMPTS (2)`，局部变焦 `zoom_in` 最多调用 1 次。
2. **信源查询去重有界**：L2 阶段对 `cross_sources` 自动执行保序去重（`list(dict.fromkeys(...))`），每个异构信源最多查询 1 次。
3. **单调兜底收敛**：令 $S$ 为去重后的配置交叉信源数（当前清单 $S \le 2$），每个巡检项在输出最终证据前的工具调用总数满足 $N_{\text{calls}} \le 1(\text{初始 move}) + 1(\text{初始 obs}) + 2 \times 2(\text{备用换位及观察}) + 1(\text{zoom}) + S = 7 + S \le 9$ 次（结案指令 `emit_evidence` 单独计数，底层通信配合超时机制），且必通过唯一出口 `_finish()` 产出一且仅一条最终 `EvidenceRecord`。

---

## 5.5 核心算法伪代码实现

以下伪代码完整对应 [`src/agent/agent.py`](file:///home/tonywu/evibot/src/agent/agent.py) 中的 `EvidenceAgent` 主循环逻辑：

```python
def run_evidence_loop(item, claw, rules):
    """单条巡检项的有界证据寻优状态机 (对齐 src/agent/agent.py)"""
    trace, reasons, visuals, zooms = [], [], [], []
    
    # 0. 最低证据等级合法性预检
    min_rank = rules.minimum_rank(item)  # L0->0, L1->1, L2->2, L3->3
    if min_rank is None:
        return emit(item, L3_UNCONFIRMED, conf=0.0, reason="minimum_level_missing_or_unknown")

    # 1. 初始巡检位姿导航
    move = claw.move_to(target_pose=item.pose, mode=FAST)
    if not move or not move.reached or move.error_message:
        reasons.append("initial_navigation_failed")
        return emit(item, L3_UNCONFIRMED, conf=0.0, reason="巡检位不可达，升级人工", reasons=reasons)

    # 2. L0 初始观测与判定
    obs = claw.observe(target_name=item.target_id)
    if obs:
        visuals.append(obs)
        if not rules.observation_normal(obs, item):
            reasons.append("visual_insufficient")
    if obs and min_rank == 0 and rules.observation_normal(obs, item):
        return emit(item, L0_GLANCE, conf=min_visual_conf(visuals, zooms), reason="L0 结案")

    # 3. L1 主动抵近换视角与细节变焦 (最多尝试 MAX_APPROACH_ATTEMPTS = 2 次)
    approach_normal = False
    for idx, view in enumerate(item.alt_views):
        if idx >= rules.MAX_APPROACH_ATTEMPTS:
            reasons.append("approach_limit_reached")
            break
        mv = claw.move_to(target_pose=view.pose, mode=CAREFUL)
        if not mv or not mv.reached:
            reasons.append("approach_unreachable")
            continue
        obs_alt = claw.observe(target_name=item.target_id)
        if obs_alt:
            visuals.append(obs_alt)
            if rules.observation_normal(obs_alt, item):
                approach_normal = True
                if min_rank <= 1 and not has_visual_conflict(visuals, zooms, item):
                    return emit(item, L1_APPROACH, conf=min_visual_conf(visuals, zooms),
                                reason="换视角后取得充分正常证据")
                break

    # 若换位后仍未取得正常视觉证据，对候选框执行一次细节变焦
    if not approach_normal and last_valid_bbox(visuals):
        zoom = claw.zoom_in(bbox=last_valid_bbox(visuals))
        if zoom:
            zooms.append(zoom)
            if rules.zoom_normal(zoom, item) and min_rank <= 1 and not has_visual_conflict(visuals, zooms, item):
                return emit(item, L1_APPROACH, conf=min_visual_conf(visuals, zooms),
                            reason="变焦后取得充分正常证据")

    # 4. L2 多源异构交叉验证 (IoT 遥测 + 双向语音问询)
    supported, unresolved = [], False
    for source in unique(item.cross_sources):
        if is_iot_source(item, source):
            iot_res = claw.query_iot(device_id=source, metric=expected_metric(source))
            if iot_res and rules.iot_in_safe_range(iot_res, item, source):
                supported.append(source)
            else:
                unresolved = True
                reasons.append(f"iot_stale_invalid_or_abnormal:{source}")
        elif source == "ask_human_voice":
            question = "您好，请问身体有不适吗？" if min_rank == 3 else "请问现场有异常情况吗？"
            ans = claw.ask_human(question=question, timeout_s=5.0)
            if min_rank < 3 and ans and rules.human_normal(ans):
                supported.append("ask_human_voice")
            else:
                unresolved = True
                reasons.append("human_unavailable_or_uncertain")

    # 5. 冲突仲裁与最终等级收敛
    conf = min_visual_conf(visuals, zooms)
    if not has_visual_conflict(visuals, zooms, item) and conf is not None and min_rank < 3:
        if supported and not unresolved:
            return emit(item, L2_CROSS, conf=conf, reason=f"多模态交叉一致({supported})")

    if min_rank == 3:
        reasons.append("minimum_requires_l3")
    return emit(item, L3_UNCONFIRMED, conf=0.0, reason="证据不足或冲突，升级人工", reasons=reasons)
```

---

## 5.6 两个典型场景的算法机制理论推演（算法设计推演样例，与第 6 章实测闭环步骤相互对照）

### 推演案例 1：厨房燃气灶 `B1`（远视反光疑似火光 $\to$ 变焦确认旋钮 $\to$ 燃气 IoT 互验 $\to$ `L2_交叉`）

| 步序 (`step`) | 调用工具与参数 | 物理动作与环境交互 | 工具返回数据摘要 | 状态机内部判据与流转决策 |
|:---:|:---|:---|:---|:---|
| **Step 1** | `move_to(pose=(5.60, -3.20, 0.0), mode="fast")` | 机器人沿厨房走道抵达灶台正西侧 `0.76 m` 处停稳 | `reached=True, cost=4.1s` | 初始就位成功，准备执行初次观测 |
| **Step 2** | `observe(target_name="gas_stove")` | 广角观察灶台；因窗外阳光在金属面板产生强反光（或最低等级要求 `min_level="L2_交叉"`） | `label="suspected_flame"`（或远视 `occlusion=0.35, conf=0.55`），`bbox=[0.4, 0.4, 0.6, 0.6]` | `minimum_rank(B1) == 2 > 0` 且单视角存疑，不可在 L0/L1 结案，记录 `visual_insufficient` 并进入 `try_approach` |
| **Step 3** | `move_to(pose=(5.60, -2.80, -0.45), mode="careful")` / `zoom_in(bbox=[0.4, 0.4, 0.6, 0.6], level=2.0)` | 机动至侧前方抵近视点并对灶台控制旋钮区域执行 2 倍光学/数字变焦特写 | `sharpness=0.88`, `detections=[{label: "knob_off", conf: 0.91}]`, `is_valid=True` | `rules.zoom_normal` 校验通过（确认旋钮处于垂直关闭位 `knob_off`），但因 `minimum_rank == 2`，继续进入 `try_cross` |
| **Step 4** | `query_iot(device_id="iot_gas_sensor", metric="ppm")` | 通过局域网向厨房天棚燃气浓度传感器请求实时遥测 | `value=8.5, unit="ppm", timestamp=..., stale=False` | `rules.gas_normal` 校验通过（`0 <= 8.5 < 50.0 ppm` 且数据未过期），排除燃气泄漏与明火风险 |
| **结案出口** | `emit_evidence(item_id="B1", level="L2_交叉", ...)` | 生成带完整 4 步审计轨迹 `trace` 的结构化证据记录 | `level="L2_交叉", confidence=0.91, sources=["observe", "zoom_in", "query_iot"]` | **成功消解反光误报，以 `L2_交叉` 高可信结案** |

---

### 推演案例 2：卧室老人异常静止 `D3`（远视模糊 $\to$ 抵近观察 $\to$ 语音问询无应答 $\to$ `L3_未确认`）

| 步序 (`step`) | 调用工具与参数 | 物理动作与环境交互 | 工具返回数据摘要 | 状态机内部判据与流转决策 |
|:---:|:---|:---|:---|:---|
| **Step 1** | `move_to(pose=(2.95, 1.75, 0.54), mode="fast")` | 机器人穿过卧室门洞抵达卧室中部初始观察点（距床中央 `2.25 m`） | `reached=True, cost=3.6s` | 初始就位成功 |
| **Step 2** | `observe(target_name="person_sofa")` | 面向大床观察；因距离 `2.25 m > 2.20 m` 处于远距衰减区 | `label="person_sofa_far_glare_suspected", occlusion=0.16, conf=0.81 (<0.85)` | 置信度低于 `0.85`，记录 `visual_insufficient`，触发 `try_approach` |
| **Step 3** | `move_to(pose=(3.10, 1.50, 0.65), mode="careful")` + `observe` + `zoom_in` | 主动抵近换角并对床榻执行局部变焦复核，确认人员平躺静止不动 | `zoom_in` 返回 `sharpness=0.92, conf=0.92` | 获得清晰图像，但因 `minimum_rank(D3) == 3`（强制 L3），禁止在 L1 结案，进入 `try_cross` |
| **Step 4** | `ask_human(question="您好，请问身体有不适吗？", timeout_s=5.0)` | 扬声器播报健康问询并持续监听麦克风阵列 5 秒 | `answer=None, confidence=0.0, no_response=True, response_time_s=5.0` | 人员超时无响应，记录 `human_unavailable_or_uncertain` 与 `minimum_requires_l3` |
| **结案出口** | `emit_evidence(item_id="D3", level="L3_未确认", confidence=0.0)` | 拒绝猜测“熟睡正常”，打包现场图像与问询失败轨迹立即告警 | `level="L3_未确认", confidence=0.0, sources=["observe", "zoom_in", "ask_human"]` | **显式标记“未确认”并升级人工介入，形成生命安全闭环** |




---

# 第 6 章 系统实现与虚实实验验证

---

## 6.1 Gazebo 三房间家庭仿真环境与真值靶标构建

为在初赛阶段严格验证 EviBot 的主动抵近、多源交叉与显式未确认机制，我们在 **ROS 1 Noetic + Gazebo 11** 环境下构建了高还原度的家庭多房间物理仿真世界 [`src/sim/worlds/evibot_house.world`](file:///home/tonywu/evibot/src/sim/worlds/evibot_house.world)（基于 `turtlebot3_house` 建筑结构扩展），并在门厅走廊、客厅、卧室与厨房四个核心功能区精准部署了赛题关键物理靶标：

| 实体模型名称 (`model_name`) | 对应巡检项 | 世界坐标 `(x, y, z, yaw)` | 几何与物理碰撞特性 | 设计的感知挑战与盲区陷阱 |
|:---|:---:|:---|:---|:---|
| **`target_front_door_gap`** | `A1` 入户门未关 | `(1.52, -0.175, 0.0, -1.70)` | 宽 `0.70 m × 厚 0.04 m × 高 2.0 m` 实心木门板与金属合页/把手，向门厅走廊方向敞开 | 门扇斜向开启遮挡门框右侧通道，路过远视存在视角盲区，且导航必须从门板左侧净空区 `(x=1.00)` 穿门 |
| **`obstacle_box_corridor`** | `C1` / `C2` 走廊障碍 | `(-1.00, -1.20, 0.15, 0.20)` | `0.35 m × 0.35 m × 0.30 m` 散落木质纸箱 | 贴脸过近（`< 0.60 m`）时处于无云台底盘下视盲区（`too_close`），需后撤换位至 `(0.00, -1.20)` 等最佳视距复核 |
| **`target_elderly_sofa`** | `D2` / `D3` 卧床老人 | `(4.88, 2.90, 1.02, 0.0)` | 位于右上角卧室床榻中央的人体躯干、头部与下肢组合模型 | 卧室门口初检距离 `> 2.20 m` 存在远距模糊；抵近后虽能看清平躺姿态，但单凭视觉无法区分熟睡与昏迷 |
| **`target_gas_stove`** | `B1` 厨房燃气灶 | `(6.36, -3.19, 0.78, -1.57)` | 置于料理台顶部的双眼黑晶燃气灶、铸铁十字锅架、火盖与前置金属旋钮 | 灶台面板反光引发单帧视觉疑似火光，必须抵近/变焦确认旋钮刻度并结合 `iot_gas_sensor` 浓度交叉消解 |

---

## 6.2 跨房间门洞拓扑导航与激光反应式避障实现

在 [`src/robotclaw/sim_claw.py`](file:///home/tonywu/evibot/src/robotclaw/sim_claw.py) 中，为保证机器人在狭窄家庭门洞（净宽仅 `0.75 ~ 0.90 m`）与密集家具间稳定穿行，实现了**双层混合导航架构**：

1. **门洞中轴线正交拓扑规划器（[`_plan_topological_path`](file:///home/tonywu/evibot/src/robotclaw/sim_claw.py#L125-L185)）**：
   * 提取房屋东西向主通道轴线 `y = 0.38`，在每道门框两侧设置严格对齐 SDF 碰撞体净空中心的正交过渡点：
     * 入户门洞（`Wall_108`）：`(1.00, -0.70) <-> (1.00, 0.38)`（避开 `x = 1.52` 敞开门板与右侧实心墙）
     * 卧室西门洞（`Wall_91`）：`(1.70, 0.38) <-> (2.95, 0.38)`
     * 厨房北门洞与走道（`Wall_106`）：`(6.22, 0.38) <-> (6.22, -0.75) <-> (5.60, -1.30)`（避开厨房两张餐桌底座 `x ∈ [6.08, 6.64]`）
2. **航向先对准 + 迟滞防震荡反应式控制律（[`_drive_to_subgoal`](file:///home/tonywu/evibot/src/robotclaw/sim_claw.py#L187-L279)）**：
   * **收窄前向防撞锥角**：将 `/scan` 前向防撞扇区收窄至 `±22°`（横向跨度与底盘 `0.306 m` 宽度精准匹配），消除穿门时两侧门框擦边引发的误打舵。
   * **先原地转向再直线穿门**：当航向误差 $|\text{yaw\_err}| > 0.55\text{ rad}$ 时先原地快速旋转对准目标方向，并将门洞过渡点切换半径收紧至 `0.22 m`，确保车身完全驶出门框后再转向下一段。
   * **0.40s 避障迟滞窗口（Hysteresis）**：消除“避障转开 $\leftrightarrow$ 航向拉回减速”的高频震荡（Chattering），巡航速度稳定在 `0.26 ~ 0.32 m/s`。

---

## 6.3 四大核心量化评估指标定义

为客观评价巡检系统“知道自己不知道”与主动排障能力，本项目摒弃单纯的静态图像识别 mAP，建立以下四个系统级量化指标（严格数学定义与计算逻辑见 [`analysis/metrics.py`](file:///home/tonywu/evibot/analysis/metrics.py) 与 [`src/sim/run_sim_inspection.py`](file:///home/tonywu/evibot/src/sim/run_sim_inspection.py)）：

1. **巡检深入覆盖率（Inspection Coverage Rate）**：
   $$\text{Coverage} = \frac{|\{i \in \text{Records} \mid \text{level}(i) \in \{\text{L1}, \text{L2}\}\}|}{|\text{Records}|} = \frac{N_{\text{L1}} + N_{\text{L2}}}{N_{\text{total}}}$$
   衡量系统通过主动抵近（L1）或多源交叉（L2）最终取得高置信确定性结论的巡检项占比。

2. **未确认项显性化率（Explicit Unconfirmed Identification Rate，本项目核心自建指标）**：
   $$\text{Explicit Unconfirmed Rate} = \frac{|\{i \in \text{Records} \mid \text{level}(i) = \text{L3}\} \cap \{i \in \text{Truth} \mid \text{requires\_unconfirmed}(i)\}|}{|\{i \in \text{Truth} \mid \text{requires\_unconfirmed}(i)\}|}$$
   衡量在真值定义为本质不可确认或受阻冲突的样本子集（如 `D3` 老人卧床静止且语音无应答）中，系统诚实输出 `L3_未确认` 并升级人工的召回率。分子严格采用系统输出 L3 与真值未确认项的交集，杜绝将非真值项的错误降级混入召回分子。

3. **误报消解率（False Alarm Resolution Rate）**：
   $$\text{Resolution Rate} = \frac{|\{i \in \text{Alarms} \mid \text{resolved\_as\_false\_alarm}(i)\}|}{|\text{Alarms}|}$$
   其中 $\text{Alarms} = \{i \in \text{Truth} \mid \text{initial\_alarm}(i) = \text{true}\}$。衡量在具备独立先验报警标注的疑似异常项中（如灶台反光疑似火光），系统经多源多模态交叉检验（须达到 L2 级别）成功消解误报、避免盲目报警的比例。

4. **单项平均工具调用轮次（Average Tool Calls per Item）**：
   $$\text{Avg Calls} = \frac{\sum_{i=1}^{N_{\text{total}}} N_{\text{tool\_calls}}(i)}{N_{\text{total}}}$$
   衡量完成每项高可信证据确认所需的平均输出前工具调用次数（统计 `move_to`、`observe`、`zoom_in`、`query_iot` 和 `ask_human` 五类工具，结案指令 `emit_evidence` 不计入），量化端侧决策与交互开销。本轮基线为 21/12 = 1.75 次，主动策略为 49/12 = 4.08 次。

> [!NOTE]
> **混合闭环验证说明（信源性质与系统边界）**：
> 当前仿真系统采用“**Gazebo 真实物理运动 + 几何质量/脚本信源**”的混合闭环验证架构：
> 1. **全物理运动闭环**：机器人的底盘差速运动、拓扑门洞穿行、激光雷达防撞避障（`/scan`）、里程计航位推算（`/odom`）及障碍物刚体碰撞全部由 Gazebo 物理引擎实时驱动，真实反映狭窄通道通行与末端位姿控制误差。
> 2. **几何质量模型与脚本信源接入**：已映射目标的观测质量（`occlusion` 与 `confidence`）由 Gazebo 实时位姿下的目标平面距离、相机水平视场角（`±29.2°`）及分段几何模型动态解算（见 [`SimRobotClaw._compute_ground_truth_visibility`](file:///home/tonywu/evibot/src/robotclaw/sim_claw.py#L329-L371)），未映射目标和部分状态标签采用脚本规则（当前阶段尚未接入完整 3D 障碍物光线求交、垂直视场建模或实拍图像检测器）；细节变焦 `zoom_in` 明确返回不可用并触发防伪降级；环境 IoT 传感器读数（`query_iot`）与语音交互（`ask_human`）由仿真适配层根据场景配置提供。当前实验聚焦于验证真实导航控制、工具调度、证据推演规则和故障安全（Fail-Safe）降级路径，不作为真实图像识别精度或实际危险检出率的证明。

---

## 6.4 对照实验设计与量化结果对比

### 6.4.1 实验分组设置
* **Baseline A（传统固定路线巡检 + 单帧直判）**：机器人仅沿固定航路点巡逻并执行一次远距抓拍（无备选视点抵近、无局部变焦、无 IoT 与语音交叉），由于无法获取近距高置信特征，按诚实证据原则全部被迫升级降级。
* **EviBot Proposed（空间拓扑主动巡检 + L0-L3 完整四级证据链）**：采用 `门厅走廊 → 客厅 → 卧室 → 厨房` 零折返拓扑动线 + 预设视点抵近与变焦尝试 + 多模态交叉规则验证 + L3 显式未确认挂起（独立 NBV/DS 融合模块作为设计储备与扩展接口）。

### 6.4.2 核心指标对比实验表（经 `analysis.analyze_batch` 自动统计）

实验基于 Gazebo 三房间仿真物理引擎与进程文件互斥锁隔离守护机制生成（单布局种子 `seed = 0` 严格串行执行，详见 [`results/analysis_review/sim_serial_final/report.md`](file:///home/tonywu/evibot/results/analysis_review/sim_serial_final/report.md)）：

| 评估指标 | 传统固定路线基线 (`fixed_glance`) | EviBot 主动证据驱动 (`evidence`) | 改善幅度与表现分析 |
|:---|:---:|:---:|:---|
| **巡检深入覆盖率 (`inspection_coverage_rate`)** | **0.0%** (0/12) | **58.33%** (7/12) | **提升 58.33 个百分点**（基线无主动抵近权限导致全量降级；EviBot 在 7 项中实现高置信深入确认） |
| **未确认项显性化率 (`explicit_unconfirmed_rate`)** | **100.0%** (1/1) | **100.0%** (1/1) | **持平**（两组均精准捕获 `D3` 老人卧床静止的本质不可确认性并诚实升级人工） |
| **误报消解率 (`false_alarm_resolution_rate`)** | — (结局证据不足) | — (结局证据不足) | `B1` 存在先验报警标记，但实测中缺少独立报警事件与结局证据，客观记为不可计算并留空 |
| **本可确认项过度挂起率 (`over_escalation_rate`)** | **100.0%** (11/11) | **36.36%** (4/11) | **降低 63.64 个百分点**（基线全部沦为 L3；EviBot 仅在物理受限时诚实降级，其余全部高置信定级） |
| **单项平均工具调用轮次 (`avg_tool_calls`)** | **1.75 次** | **4.08 次** | **+2.33 次**（以有限动作与信源查询交互代价换取高置信确定性结论） |
| **全流程物理运行总耗时** | **165.95 秒** | **196.72 秒** | 增加约 31 秒（耗时主要消耗于 7 次换视角抵近与多模态传感查询） |

*注：本组结果来自单布局种子 seed=0 的两次串行运行（基线 20:12:45–20:15:31，主动组 20:16:48–20:20:05，中间间隔 77 秒），两轮源码与配置指纹一致，初始位姿接近，单样本方差 0 反映本组统计，不作为跨种子稳定性结论；百分比指标间的增减严格按“百分点（percentage points）”表述；两组的未确认召回率持平，体现了底层证据模型对不可确认边界的一致诚实性；主动组的 4 项额外 L3（C1/C2 障碍遮挡且变焦不可用、D2/E2 导航未达刚性容差）充分体现了系统“宁可挂起、绝不伪装”的故障安全（Fail-Safe）原则。*

### 6.4.3 自动化对照实验图表呈现

通过批量分析工具自动生成的对比图表如下（图表包含各测试用例的点位分布及总体标准差 $\sigma$ 统计范围）：

![图 6-1 深入确认覆盖率与过度未确认率对照图](images/confirmation_rates.png)

*图 6-1：巡检深入覆盖率（左，越高越好）与本可确认项过度挂起率（右，越低越好）对比（展示当前种子点位及批处理方差统计范围）*

![图 6-2 单项平均工具调用轮次对照图](images/tool_calls.png)

*图 6-2：单项平均工具调用轮次对比（包含底盘移动、相机观测、变焦与多模态传感器查询，体现以有限交互代价换取高置信证据）*

---

## 6.5 全量 12 项巡检实测证据清单（仿真物理引擎输出）

以下为在 Gazebo 三房间物理仿真中运行 `python3 src/sim/run_sim_inspection.py --strategy evidence` 采集导出的 12 项完整四级证据链记录（数据源：[`results/analysis_review/raw_runs_serial/sim_s0_evidence.json`](file:///home/tonywu/evibot/results/analysis_review/raw_runs_serial/sim_s0_evidence.json)，总耗时 `196.72 s`，共调用工具 `49` 次，涵盖底盘位姿变换、相机观测与多模态遥测）：

| 编号 | 巡检项名称 | 所属功能区 | 最终证据等级 | 综合置信度 | 调用的证据工具链 (`sources`) | 证据推演判定理由与结案依据 (`reason`) |
|:---:|:---|:---:|:---:|:---:|:---|:---|
| **A1** | 入户门未关/未锁 | 门厅走廊 | **`L1_抵近`** | `0.9685` | `move_to`, `observe` | 换视角后取得充分正常证据（门板贴墙净空正常） |
| **A2** | 窗户/阳台门未关 | 卧室 | **`L1_抵近`** | `0.9400` | `move_to`, `observe` | 换视角后取得充分正常证据（窗扇关闭角处于安全阈值内） |
| **B1** | 燃气灶未关/旋钮未归位 | 厨房 | **`L2_交叉`** | `0.9621` | `move_to`, `observe`, `query_iot` | 初始远视置信度不足（`0.75 < 0.85`），主动换视角复核取得高置信正常视觉证据（`0.9621`），并与未过期燃气读数（`8.5 ppm < 50 ppm`）完成 L2 多源交叉确认（注：本轮仅验证规则一致性结案，误报消解指标因缺独立报警结局见 6.4.2 说明） |
| **B2** | 大功率电器未断电 | 厨房 | **`L2_交叉`** | `0.9400` | `move_to`, `observe`, `query_iot` | 视觉正常证据与多模态交叉信源核验一致（`iot_smart_plug_power` 功率为 0） |
| **C1** | 地面散落障碍物 | 门厅走廊 | **`L3_未确认`** | `0.0000` | `move_to`, `observe`, `zoom_in` | 障碍物视距遮挡，备选抵近点受阻且局部变焦不可用，防伪降级挂起人工 |
| **C2** | 逃生通道/走廊被堵 | 门厅走廊 | **`L3_未确认`** | `0.0000` | `move_to`, `observe`, `zoom_in` | 通道障碍视距遮挡，备选抵近点受阻且局部变焦不可用，防伪降级挂起人工 |
| **C3** | 室内烟雾/明火 | 厨房 | **`L2_交叉`** | `0.9400` | `move_to`, `observe`, `query_iot` | 视觉正常证据与多模态交叉信源核验一致（`iot_smoke_sensor`, `iot_temp_sensor`） |
| **D1** | 陌生人员/异常逗留 | 客厅 | **`L2_交叉`** | `0.9400` | `move_to`, `observe`, `ask_human` | 视觉正常证据与多模态交叉信源核验一致（`ask_human_voice`） |
| **D2** | 重点关注人员不在预期位 | 卧室 | **`L3_未确认`** | `0.0000` | `move_to` | 卧室门口家具密集，导航落点未满足 0.28m 刚性到达容差，拒绝盲目观测，诚实升级人工 |
| **D3** | 人员长时间静止(跌倒/昏迷) | 卧室 | **`L3_未确认`** | `0.0000` | `move_to`, `observe`, `zoom_in`, `ask_human` | 卧床老人静止且语音无应答，证据链无法排除风险，触发 `minimum_requires_l3` 升级人工 |
| **E1** | 水槽水龙头未关/溢水 | 厨房 | **`L1_抵近`** | `0.9400` | `move_to`, `observe` | 换视角后取得充分正常证据（水槽台面无溢水积光） |
| **E2** | 照明/空调异常开启 | 门厅走廊 | **`L3_未确认`** | `0.0000` | `move_to` | 门厅转角通道狭窄，导航落点未满足到达容差，拒绝盲目观测，诚实升级人工 |

---

## 6.6 硬件参数敏感性扫描与边界案例分析

### 6.6.1 相机安装高度参数敏感性扫描（`0.25 m / 0.30 m / 0.35 m` 几何仿真规划）
由于初赛阶段尚未发放 Wheeltec S100 实物底盘，相机安装高度 `mount_height_m` 是影响近距盲区阈值 $d_{\min}$ 的关键几何参数。当前串行仿真记录采用 `0.10 m` 基准配置：
* 我们在纯 Python 几何光学投射模型中对 `0.25 m`、`0.30 m`、`0.35 m` 三档安装高度进行了理论敏感性扫描：当安装高度在 `0.25 m ~ 0.35 m` 范围内变动时，虽然初始视点（如 `C1/C2` 距障碍箱 `0.45 ~ 0.55 m`）的下视遮挡率在 `0.30 ~ 0.42` 之间变化，但均能稳定触发 `occlusion >= 0.20` 的抵近换位机制。
* Gazebo 物理世界中针对不同高度 URDF 的实机动力学扫描将作为总决赛真机落地阶段的重点标定实验，现阶段不凭纯几何扫描直接断言物理实验定级结论 100% 一致。

### 6.6.2 四个典型边界与故障安全（Fail-Safe）降级案例剖析
1. **案例一：门洞过渡点过早切弯导致门框卡滞（已通过正交过渡点与 `0.22 m` 阈值消解）**
   * **现象复现**：早期版本将入户门洞过渡点设在 `x = 1.85`（正对 `Wall_108` 右侧实心墙与敞开门板背面），且中间路点到达判定半径设为 `0.45 m`，导致底盘尚在门洞内（`y = -0.07 m`）即提前转向切角撞上门框，引发避障与航向追踪高频震荡（线速度跌至 `< 0.03 m/s`）。
   * **工程解决**：将门洞过渡点精确校准至门板左侧净空中心 `(1.00, -0.70) <-> (1.00, 0.38)`，过渡点到达半径收紧至 `0.22 m`，并引入“大偏角先原地旋转对准 + `0.40 s` 避障迟滞保持窗口”，实现全流程 0 碰撞顺畅过门。
2. **案例二：视距受限且局部变焦不可用时的防伪安全降级（`C1` / `C2` 走廊与通道障碍物实测）**
   * **现象复现**：`C1/C2` 初始视距过近触发下视盲区遮挡，系统主动请求换视角抵近；备选点导航末端位置误差虽小于 `0.28 m`，但朝向角偏差超出 `0.22 rad`（障碍物周边避障停滞）；系统继续尝试调用细节变焦 `zoom_in`，由于物理仿真未接入真实目标裁剪重检器，适配器诚实返回 `zoom_detector_unavailable`，且激光低位与净宽规则未满足。
   * **系统响应**：`EvidenceAgent` 拒绝仅凭低置信视线放行，也绝不凭空伪造清晰图像，立即在 `reason_codes` 中记录 `visual_insufficient`、`approach_unreachable`、`zoom_insufficient`，将 `C1/C2` **诚实降级为 `L3_未确认` 并升级人工**，彻底消除了“看不清却谎报安全”的致命安全漏洞。
3. **案例三：密集家具阻挡与导航未达刚性容差时的诚实未确认（`D2` / `E2` 真实避障拦截）**
   * **现象复现**：在 `D2`（卧室床头）与 `E2`（门厅转角）执行 `move_to` 时，由于周围家具密集或通道拐角收窄，底盘到达停滞点时位置误差在 `0.28 m` 内但朝向误差超出 `0.22 rad` 刚性容差；底层适配器拒绝虚报 `reached=True`，返回 `reached=False, error_message="导航路点未到达"`。
   * **系统响应**：上层 Agent **坚决不在未到位位置盲目拍照抓采数据**，直接记录 `initial_navigation_failed` 并挂起人工，充分体现了系统的物理求实态度。
4. **案例四：多模态传感器数据过期或异常时的安全降级（契约单测验证）**
   * **现象复现**：在 [`tests/test_agent_flow.py::test_freshness_alone_does_not_confirm_gas`](file:///home/tonywu/evibot/tests/test_agent_flow.py#L86-L99) 中，向 `B1` 燃气传感器注入 `stale=True`、`value=50.0 ppm`、`value=NaN` 或 `OSError("sensor offline")`。
   * **系统响应**：`EvidenceAgent` 拒绝仅凭 `knob_off` 视觉结果放行，立即捕获异常并在 `details.reason_codes` 中记录 `gas_stale_invalid_or_abnormal` 或 `query_iot_failed`，将 `B1` 强制降级为 **`L3_未确认`**，验证了系统在硬件单点故障下的故障安全特性。




---

# 第 7 章 决赛真机硬件落地、ROS 2 迁移与 RK3588S NPU 系统实现

在初赛理论框架（第 1–5 章）与 Gazebo 三房间物理仿真基线（第 6 章）之上，团队在总决赛阶段完成了向物理真机 **轮趣 Wheeltec S100 Plus（Embedfire LubanCat-4 RK3588S）** 的完整工程迁移与全栈落地。本章重点阐述实机硬件约束标定、ROS 1 到 ROS 2 Humble 的跨代适配、Nav2 导航避障联合调优、RK3588S NPU 混合量化视觉引擎，以及无云台主动补盲与非阻塞控制后台实现。

---

## 7.1 轮趣 S100 Plus 真机实测标定与 Capability Profile 对齐

初赛报告中面向假定机型 `wheeltec_s100.yaml` 给出了 `0.30 m` 相机安装高度与 `4` 麦阵列的理论预估；决赛真机到货后，团队结合实物拆检、卷尺实测与厂商 CAD 网格（`S100_diff_robot` STL/URDF）重新标定并落盘为生产硬件档案 [`profiles/wheeltec_s100_plus.yaml`](../profiles/wheeltec_s100_plus.yaml)（`robot_id: wheeltec-s100plus-rk3588`）。

### 7.1.1 实测硬件基准与关键物理约束

| 子系统 | 真机实测与核验配置 | 与初赛预估差异 | 对软件与策略的硬性约束 |
| :--- | :--- | :--- | :--- |
| **主控与算力** | **Embedfire LubanCat-4（RK3588S）**：4×Cortex-A76 + 4×Cortex-A55、8 GB LPDDR4X、**6.0 TOPS INT8 NPU**；Ubuntu 22.04 + **ROS 2 Humble**；RKNPU 驱动 `0.9.8`、`rknn-toolkit-lite2==2.3.2`、`/usr/lib/librknnrt.so` `2.3.2` | 操作系统由 ROS 1 Noetic 升级为 ROS 2 Humble，锁定 `numpy==1.21.5` 系统兼容性 | 端侧 NPU 承载全量 8 类 YOLOv8n 实时检测；底层执行层由 `Ros2RobotClaw` 独立承接 |
| **差速底盘与几何** | 轮趣 **S100 Plus**（WheelBoard C50C + ICM20948 九轴 IMU，4096 线编码器）；CAD 包络 **`0.417 × 0.327 × 0.290 m`**，轮距 `0.2302 m`，轮径 `0.1299 m`；非对称轴心距前缘 `0.0745 m`、**距后缘 `0.3425 m`**（安全足迹 `[-0.36, 0.09] × [-0.18, 0.18]`） | 实机为非对称后悬布局（后摆明显大于前探），原厂 `yaw_goal_tolerance=1.75 rad` 过宽 | 严格 `mobility: differential`（`vy = 0`）；巡检限速 `0.40 m/s`，`CAREFUL` 抵近 `0.25 m/s`；后摆半径按 `0.35 m` 校验；Nav2 强制 `consider_footprint: true`；**PS2 无线手柄直连电控板拥有最高硬件抢占权**（禁用触摸屏 `/dev/input/js0`） |
| **2D 激光雷达** | 雷神 **N10P**（`lsn10p.yaml` 确认为 `N10_P`，`12 Hz`，`0.22°`，`20,000 点/s`，量程 `10 m @10% / 25 m @70%`）；安装高 **`0.1461 m`**，偏移 `[0.0255, 0.0] m`；`0°` 朝正前，后向立柱裁剪盲区 `110°–250°` | 修正厂商 URDF 误标的 `yaw=π` 旋转，补齐后向支架盲区过滤 | **单线雷达无法感知低于或高于 `0.146 m` 的低矮障碍与悬挑桌面**，近距抵近必须由 Astra S 深度图完成 3D 补盲 |
| **深度相机与云台** | **Orbbec Astra S**（`/dev/astra_s`，`640×480 @ 30fps`，标称 FOV `58.4° × 45.5°`）；安装高 **`0.2144 m`**，偏移 `[0.0375, 0.0001] m`；**`pan_tilt: none`**；运行时强制 `depth_align: true` | 实际安装高度低于初赛假定 `0.30 m`，且为 `/dev/astra_s` 单进程独占设备 | 无俯仰云台，垂直视野靠前后调距解决，水平偏移由 `edge_recenter.py` 差速原地自转补偿；相机由 `evibot-voice` 以 `--camera-on-demand --share-camera` 持有，bringup 固定 `launch_camera:=false` 防双节点抢设备 |
| **语音与外放** | 讯飞 **M260C** 环形 **6 麦**免驱声卡（`plughw:4,0`）+ C-Media USB 外放（`plughw:3,0`），10 m 拾音、360° DOA ±10° | 由初赛预估 4 麦升级为实装 6 麦环形阵列 | 采用纯音频本地 socket IPC（`@evibot.voice.inquiry.1000`），严禁启动厂商语音导航/跟随运动控制节点 |
| **电源与回充** | `24V 6000mAh 7S LiFePO4` 电池；充电器 `SJT-999-255280`；**无自动回充模块（`auto_charge: false`）** | 明确 Plus 版无自动回充底座 | 界面与控制后端仅据实展示 `/PowerVoltage` 实时电压，不虚构电量百分比 SOC%；实测 `22.2–22.6 V` 区间电控底层锁止底盘 |

```mermaid
flowchart TB
    subgraph L4 ["L4 任务编排、控制后台与离线报告层"]
        Control["src/control/ (HTTP/JSON + 无CDN本地UI)"]
        Report["单文件离线 HTML/JSON 证据报告"]
    end

    subgraph L3 ["L3 证据决策与在线 POMDP 层 (零 ROS 依赖)"]
        Agent["EvidenceAgent (agent.py) + 规则引擎 (rules.py)"]
        POMDP["在线 POMDP / VoI 剪枝 + DS/规则融合 (fusion.py)"]
    end

    subgraph L2 ["L2 RobotClaw 具身工具与硬件能力档案层"]
        Profile["profiles/wheeltec_s100_plus.yaml"]
        ROS2Claw["Ros2RobotClaw (ros2_claw.py)"]
        Recenter["差速对中重拍 (edge_recenter.py)"]
        DepthEst["DepthSafetyEstimator (backends.py)"]
        VoiceIPC["VoiceInquiryAudioBackend (voice_inquiry_ipc.py)"]
    end

    subgraph L1 ["L1 轮趣 S100 Plus 真机执行层 (Ubuntu 22.04 + ROS 2 Humble)"]
        NPU["RK3588S 6 TOPS NPU (RknnVisionBackend, INT8)"]
        Nav2["Nav2 (Navfn + MPPI 0.24m膨胀) + AMCL + EKF + ZUPT"]
        Astra["Orbbec Astra S (evibot-voice独占 D2C对齐)"]
        Mic["讯飞 M260C 6麦 (@evibot.voice.inquiry.1000)"]
    end

    L4 --> L3 --> L2 --> L1
```

---

## 7.2 跨代架构迁移：ROS 1 Noetic → ROS 2 Humble 与 Nav2 工程调优

严格遵守**“决策层不直接依赖 `rclpy`/`rospy`”**的架构红线，[`src/agent/`](../src/agent/agent.py) 核心状态机主循环、[`rules.py`](../src/agent/rules.py) 及 [`fusion.py`](../src/agent/fusion.py) 在跨代迁移过程中保持原契约完整兼容。全部底层驱动差异均收敛至新增的 [`Ros2RobotClaw`](../src/robotclaw/ros2_claw.py)、[`RclpyNav2Transport`](../src/robotclaw/ros2_transport.py) 与启动配置中：

1. **EKF 融合里程计与 ZUPT 零偏抑制（[`scripts/imu_bias_filter.py`](../scripts/imu_bias_filter.py)）**：
   - 真机实测对比原始 `/odom`（360° 原地旋转漂移至 `383.04°`）与 EKF 滤波里程计 `/odom_combined`（`363.62°`，净误差 `< 1%`），确认控制层强制订阅 `/odom_combined`；
   - 针对静止时 IMU 陀螺仪存在的 `-0.00319 rad/s` 零偏飘移，在底盘静止窗口注入 ZUPT（Zero-Velocity Update）滤波节点，实测将静止角速度漂移归零（`dyaw = 0.00000`）。
2. **Nav2 MPPI 差速运动学与膨胀半径联合调优（[`config/s100_plus_nav2_params.yaml`](../config/s100_plus_nav2_params.yaml)）**：
   - **修正出厂参数隐患**：将原厂 `yaw_goal_tolerance = 1.75 rad (100°)` 收紧至 `0.25 rad (~14°)` 以满足 `58.4°` 相机正对取证需求；规划器由适用阿克曼底盘的 `DUBIN` 替换为支持差速原地自转的 `NavfnPlanner (A*)` 与 `MPPIController`；开启 `consider_footprint: true` 覆盖 `0.3425 m` 后悬；补充 `velocity_smoother` 锁定线速度上限 `0.40 m/s`、`vy = 0.0`、`wz = 1.0 rad/s`。
   - **消除室内绕障“易停难绕”问题（提交 `8b94e81`）**：分析现场多次中途刹停的真实日志后发现，原有局部/全局代价地图 `inflation_radius = 0.32 / 0.30 m` 叠加保守的代价权重，导致室内过道稍有偏移余量即被判阻塞。在保留内切圆半径 `0.18 m` 与非对称真实足迹的前提下，将双层 `inflation_radius` 统一下调至 **`0.24 m`**，同步提升 `cost_scaling_factor`（`3.5 → 5.5`，`ObstaclesCritic` 调至 `6.0`），并将 `collision_margin_distance` 由 `0.12` 收紧为 `0.08`、`critical_weight` 由 `35.0` 调至 `22.0`、`PathAlignCritic.cost_weight` 由 `20.0` 调至 `14.0`，鼓励 MPPI 在安全净空内主动平滑转向绕过低矮或边缘障碍。
3. **开机自启与双相机抢占隔离（[`scripts/systemd/`](../scripts/systemd/start_bringup.sh)）**：
   - 建立三个 user 级 systemd 服务（`Linger=yes`）：`evibot-voice.service`（音频 IPC 与 `/dev/astra_s` 相机发布）、`evibot-bringup.service`（底盘 + N10P + EKF + Nav2，`launch_camera:=false`）以及 `evibot-demo.service`（等待 ROS 2 图就绪后拉起控制后端，只待命、`task_auto_started: false`）。
   - 加入重复拉起互斥守卫、`KillSignal=SIGINT` / `KillMode=mixed`（保证停机先向后端发出 `/api/stop` 锁存确认）以及语音掉线 `Restart=on-failure` 自动重试策略（[`evibot-voice-restart.conf`](../scripts/systemd/evibot-voice-restart.conf)）。

---

## 7.3 RK3588S NPU 端侧视觉感知与 `hybrid_head` INT8 混合量化

围绕赛题真实环境低机位目标（[`config/yolo_classes.yaml`](../config/yolo_classes.yaml)），团队采集并构建了纯真机 D2C 对齐 RGB-D 数据集，完成训练、混合量化排雷与 S100 Plus 实机 NPU 部署。

### 7.3.1 防泄漏数据集构建与 RTX 4050 全量训练（`stage2_v6`）

- **严格按组划分防泄漏（[`scripts/prepare_yolo_dataset.py`](../scripts/prepare_yolo_dataset.py)）**：累计 S100 Plus 实采 **46 组 222 帧**，严格按 `(scene, target, condition, group)` 整组切分（`seed=1`，校验 **`zero_group_leakage = True`**），保证相邻视频帧永不跨集泄漏：`train = 118`（含 50 张校准候选源）、`val = 56`（含 10 张空背景）、`test = 48`（含 5 张空背景）。
- **8 个输出类别契约**：`0: cup_dry`、`1: fallen_cup`、`2: water_spill`、`3: floor_obstacle`、`4: power_off`、`5: power_on`、`6: person_lying`、`7: passage_blocked`。
- **训练结果（[`results/yolo_runs/stage2_v6/model_manifest.json`](../results/yolo_runs/stage2_v6/model_manifest.json)）**：在 NVIDIA RTX 4050 上以 `640×640 RGB letterbox`（`pad=114`）训练 YOLOv8n `160 epochs`（耗时 `502.74 s`）：
  - **`ultralytics_val`（56 张）**：`mAP50 = 0.9129`、`mAP50-95 = 0.6277`、`P = 0.9096`、`R = 0.8422`（其中 `cup_dry=0.995`、`water_spill=0.995`、`power_off=0.995`、`power_on=0.995`、`person_lying=0.995`、`floor_obstacle=0.8626`、`fallen_cup=0.553`）。
  - **`ultralytics_test`（48 张）**：`mAP50 = 0.7829`、`mAP50-95 = 0.5107`、`P = 0.8068`、`R = 0.7797`（`cup_dry=0.995`、`fallen_cup=0.995`、`water_spill=0.995`、`person_lying=0.995`、`floor_obstacle=0.6711`、`power_off=0.3317`、`power_on=0.4975`，`passage_blocked` 在独立测试集 GT 为 `0` 框）。

### 7.3.2 解决 YOLOv8 纯 INT8 坍缩与 S100 Plus 实机 NPU 测速对齐

- **混合量化策略（`hybrid_head_int8_fp16_tail`，[`scripts/export_rknn_stage1.py`](../scripts/export_rknn_stage1.py)）**：
  在早期试验中发现，若对 YOLOv8n 整网启用纯 INT8 量化，检测头将 `[0..640]` 像素坐标与 `[0..1]` 类别概率合并在同一张量尺度下（`scale=2.99`），导致类别概率直接坍缩归零。团队通过 Ubuntu 22.04 `rknn-toolkit2 2.3.2` 对接 50 张**仅来自 `train` 集**的校准图（`train_only_verified: true`），采用主干/Neck `asymmetric_quantized-8` + 将 `/model.22` 检测头及特征拼接共 **38 个尾层张量保留 `float16`** 的混合量化方案，导出 **`stage2_v6_rk3588_int8.rknn`**（`5,018,819 B`，SHA256 `34d5e395...`）。
- **真机 NPU 与车端 ONNX 冻结输入同源比对（[`scripts/compare_onnx_rknn.py`](../scripts/compare_onnx_rknn.py)，`conf=0.45`, `warmup=5`）**：

| 评测环境与数据集 | Top-1 一致率 | 语义状态一致率 | 匹配框数 / Mean IoU | Mean Abs Conf Diff | 模型纯推理耗时 (`p50 / p95 / mean`) | 端到端链路耗时 (`p50 / p95 / mean`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| VM 模拟器 `val`（56 张） | `53/56 (94.64%)` | `55/56 (98.21%)` | `76` / `0.9758` | `0.0212` | `928.17 / 941.03 / 926.54 ms` | `964.63 / 978.47 / 962.48 ms` |
| VM 模拟器 `test`（48 张） | `44/48 (91.67%)` | `45/48 (93.75%)` | `59` / `0.9793` | `0.0291` | `904.52 / 928.15 / 905.50 ms` | `938.55 / 962.63 / 940.08 ms` |
| **S100 Plus 实机 NPU `val`（56 张）** | `51/56 (91.07%)` | **`53/56 (94.64%)`** | `74` / `0.977` (min `0.9043`) | `0.0194` | **`28.131 / 29.262 / 28.207 ms`** | **`48.155 / 50.455 / 48.241 ms`** |
| 车端 CPU ONNX 对照 `val` | — | — | — | — | `80.593 / 125.507 / 81.573 ms` | `131.401 / 183.255 / 130.255 ms` |
| **S100 Plus 实机 NPU `test`（48 张）** | `41/48 (85.42%)` | **`43/48 (89.58%)`** | `57` / `0.9802` (min `0.882`) | `0.0296` | **`27.769 / 29.250 / 27.878 ms`** | **`45.655 / 47.156 / 45.496 ms`** |
| 车端 CPU ONNX 对照 `test` | — | — | — | — | `72.608 / 113.542 / 74.071 ms` | `117.046 / 172.734 / 121.399 ms` |

> 注：在 `8b94e81` 提交接入新清晰度标定后复测 `stage2_v6_rk3588_int8.rknn`（warmup 3 + 20 帧），NPU 内核延迟 **`p50 = 29.35 ms / p95 = 30.14 ms`**，含预处理与后处理完整 `detect` 耗时 **`p50 = 49.52 ms / p95 = 61.60 ms`**，较车端 CPU ONNX 加速 **2.4–2.9 倍**。

---

## 7.4 无云台主动补盲、`belief_pomdp` 在线决策、正交线索与离线控制后端

1. **Astra S 有效深度域与前向安全走廊校验（[`src/robotclaw/backends.py`](../src/robotclaw/backends.py) & [`ros2_claw.py`](../src/robotclaw/ros2_claw.py)）**：
   - 基于 13 组实采 16-bit 深度图标定，发现大于 `2.2 m` 场景出现大量远距拖尾像素，故将 `DepthSafetyEstimator` 有效测距严格限定在 **`[0.40, 2.00] m`**，超域帧仅保留 RGB 识别并显式标为深度不可用。
   - 针对真机 **18/23 次导航途中误刹停**的根因诊断（Astra S 距地仅 `0.2144 m`、半垂直视场 `22.75°`，地面下沿与相机视锥几何交点恰好落在 `0.511 m`，加之侧边过道瞬时像素引发全帧最小值触发 `< 0.50 m`），新增 **`assess_navigation_clearance(depth, min_clearance_m)`**：导航巡航与避障阶段仅检查图像**前向安全走廊 ROI（行 `15%–80%`、列 `22%–78%`）**并要求聚集有效像素达到 `max(15, 0.8% × ROI像素)`，行车门限按速度自适应放宽至 `0.42 m (CAREFUL)` / `0.36 m (FAST)`；同时保留全帧 `near_blind_ratio >= 0.35` 贴脸防遮挡，且 `observe()` 取证阶段仍维持完整深度质量评估。
2. **无云台差速对中重拍（[`src/robotclaw/edge_recenter.py`](../src/robotclaw/edge_recenter.py)）**：
   - 针对 S100 Plus 无云台特性，当目标边界框紧贴左右边缘（`edge_margin_ratio <= 0.06`）且非横跨大目标时，基于 Astra S 水平视场角 `58.4°` 针孔模型反解偏转角（`3°–29.2°`），触发激光侧面净空检查后原地差速转向对中并停稳 `300 ms` 重拍。
3. **在线 `belief_pomdp` 与室内画质标定（[`src/agent/rules.py`](../src/agent/rules.py) & [`rknn_vision.py`](../src/robotclaw/rknn_vision.py)）**：
   - 在实机中启用 `belief_pomdp` 在线信度更新：对 `T4`（`visual_disambiguates: false`，`L0` 已看清人员平躺），在线信息价值（VoI）计算换视角视觉增益约为 `0`，自动剪枝无效绕路并直接推进 `ask_human`；
   - 修复实机 `T5` 联调发现的两项缺陷（提交 `9165644`）：① 允许 `ZoomResult`（`scene_graph=None`）匹配 `<target>_clear/_normal`，消除 `zoom_in` 清晰结论在 `fusion.py` 被反向记成高危冲突的问题；② `_normal_visual_confidence()` 由 `min` 改为取最佳正常视图 `max`，避免无深度上限 `0.87` 的变焦帧锁死 `0.90` 的 L1 门槛；
   - 根据实机 `T5-N3` 低纹理门板/地面场景实测数据，在 [`rknn_vision.py`](../src/robotclaw/rknn_vision.py#L556-L590) 中将 `assess_visual_frame_quality()` 的室内模糊底线由 `0.35` 标定至 **`0.24`**（同时严格保留无深度帧最高 `< 0.87` 上限，不放行模糊/贴近遮挡帧）。
4. **`L3_未确认` 与 `abnormal_clues` 正交解耦（提交 `953ddbe`）**：
   - 明确 **`L3_未确认 = “未能确认正常 → 升级人工”`**，而“是否观测到危险线索”由独立正交字段 `details.abnormal_clues`（集合包含 `human_requests_help`、`human_reports_abnormal`、`visual_conflict`、`visual_abnormal_detected`）在控制 UI 与 HTML 报告的「异常线索」独立区块展示，防止“带着明确求助或局部异常线索收敛 L3”被误解为漏检或无异样。
5. **非阻塞任务控制后端与纯本地离线 UI（[`src/control/`](../src/control/http_server.py)）**：
   - `EvidenceAgent` 运行于独立后台线程，禁用反向 DNS 阻塞后服务端冷启动耗时 **`0.206 s`**；巡检中触发 `POST /api/stop` 后 **`0.1291 s`** 取消 Nav2 目标并锁存 `stopped` 状态（`reset()` 后回 `idle` 绝不自动续跑）；集成零外网 CDN 静态控制台与支持内嵌 `data:image/png;base64,...` 现场原图的单文件离线 HTML 报告导出引擎（[`report_html.py`](../src/control/report_html.py)）。




---

# 第 8 章 决赛真机分级验收（G0–G5）、45 例实测、成对对照与赛场交付方案

本章汇总轮趣 S100 Plus（RK3588S）真机从安全门槛（G0）到系统级冻结（G5）的完整实测数据、45/45 目标级用例统计（40 静态 + 5 动态 `[M]`）、3 对（6 轮）真机成对对照实验与 3 次生产策略巡检、3 次独立断网冷启动验证、与初赛预估目标的闭环对照，以及诚实边界披露与决赛赛场快速部署方案。

---

## 8.1 G0–G4 分阶段真机安全与功能验收结果总览

依据 [`docs/分工清单.md`](分工清单.md) 定义的阶段门槛，团队按“先安全制动、后单项导航、再 NPU 视觉、最后多源联调与统一控制”的顺序完成全部 G0–G4 真机验收：

| 阶段门槛 | 核心验收内容 | 真机实测量化证据与通过结论 |
| :--- | :--- | :--- |
| **G0 运动与传感安全** | 里程计精度；全速制动滑行；360° 原地转角；手柄硬件抢占；5 类传感失效闭锁；Nav2 超时取消 | • `0.25 m/s` 地面实测位移 `0.4790 m` vs `/odom_combined 0.4735 m`（误差 `< 1%`）<br/>• `0.40 m/s` 停稳滑行 `7.9–9.3 cm / 0.559 s`；`360°` 原地转 `/odom_combined = 363.62°`（滑行 `3.51°`）<br/>• PS2 无线手柄 `< 0.25 s` 抢占反转，松手速度锁死 `0.000 m/s`<br/>• `lidar_front_blocked:0.24m`、`depth_all_zero_or_blind`、`depth_frame_stale`、`lidar_scan_stale`、`lidar_scan_unavailable` **5 类失效全部原地拒发车**<br/>• Nav2 `0.25 m/s` 超时取消（`3.062 s`）无崩溃，滑行 `5.66 cm / 0.574 s` 归零 |
| **G1 单项闭环与标定** | 场地 SLAM 建图；ZUPT 陀螺零偏消除；AMCL 到点精确度；未标定预检守卫 | • 构建 [`maps/dorm_map.yaml`](../maps/dorm_map.yaml)（`122×95 @ 0.05 m/pix`）<br/>• ZUPT 消除 `-0.00319 rad/s` 静止零偏（静止 `dyaw = 0.00000`）<br/>• `T2` 自主抵达耗时 `5.182 s`（航向偏差 `1.6°`，`rgbd_skew_s = 0.045 s`）<br/>• 对未标定 `checklist_venue.yaml` 发车请求返回 HTTP `400 (uncalibrated_item_pose)` |
| **G2 视觉与 NPU 加速** | 官方样例 & 自训 `stage2_v6` INT8 NPU；Astra S 有效域；上下文防干扰 | • 官方 `resnet18` `p50=4.22 ms / p95=4.85 ms`；自训 `stage2_v6` NPU 纯推理 **`p50=27.77–29.35 ms`**、端到端 **`45.66–49.52 ms`**<br/>• 实测标定 `[0.40, 2.00] m` 深度有效域（超域仅用 RGB 识别）<br/>• 非当前目标检测框隔离至 `context_detections`，消除跨类别 NMS 与背景误触发 |
| **G3 多源交叉与主动取证** | 静态 `T3 IoT` / `T4 voice`；动态 Step 2B（`T1/T2/T3/T5`）；无云台差速对中重拍；低盲区悬空物刹停 | • `verify_g3_static` `T3: PASS=12, FAIL=0, SKIP=1`；`T4: PASS=2, FAIL=0, SKIP=1`（`scene_verified=True`）<br/>• 动态实车 `T1` L0 早停（`0.9045`）、`T2` 沿 `cup_side_right` 换位后置信度由 `0.8560` 升至 **`0.9233` 达成 `L1_抵近`**、`T3` IoT 正常但视觉冲突触发 `visual_conflict` 一票否决收敛 `L3`、`T5` 退至备选视点达成 **`L1_抵近`（`0.916`）**<br/>• `edge_recenter` 实车触发 `T1` 左转 `+19.51°`、`T2` 右转 `-24.21°`（置信度 `0.4587 → 0.6597`）<br/>• 面对低于 `N10P` 扫描面（`0.146 m`）的悬垂衣物（`0.443 m`）与白拖鞋（`0.50 m`），触发 `safety_aborted:depth_obstacle_too_close` 实车刹停 |
| **G4 统一控制与离线 UI** | 非阻塞控制后端；运行中急停锁存；多目标串联实车闭环与单文件 HTML 导出 | • 禁用反向 DNS 后服务冷启动 **`0.206 s`**<br/>• 行驶中调用 `POST /api/stop` **`0.1291 s`** 退出 Nav2 并锁存 `stopped`，`reset()` 回 `idle` 不自动续跑<br/>• 多项串联真机巡检 `run_20261129_195127_b1d493` 总耗时 **`91.657 s`**，导出零外网单文件 HTML **`3,730,342 B`**（内嵌 `7` 张现场 PNG） |

---

## 8.2 决赛靶标（T1–T5）45/45 全量真机实测与成对对照分析

### 8.2.1 45/45 目标级真机实测汇总（40 静态 `[S]` + 5 动态 `[M]`）

按照 `5 项 × 3 条件（正常 / 异常 / 遮挡）× 3 回合 = 45 例` 的严格验收方案，团队在 [`docs/evidence/target_cases_20261201.md`](evidence/target_cases_20261201.md) 完成了全部 **45/45 真机实测**（其中 40 例静态 `[S]` 零轮动汇总总耗时 `159.035 s`、均值 `3.976 s`，5 例必须真实换位的 `[M]` 用例于 12/03 动车实测闭环）：

| 巡检靶标（`target_id` / 最低要求） | 已测 / 计划 | 结论分布 (`L0 / L1 / L2 / L3`) | 异常线索 (`abnormal_clues`) | 错误确认正常 | 关键工程现象与严谨核查 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`T1` 地面散落物**（`floor_obstacles`, `L0`） | `9 / 9` | `4 / 0 / 0 / 5` | `visual_conflict`×2、`visual_abnormal_detected`×1 | **`1` (`T1-A2`)** | 正常地面 `3/3 L0`（`100%`）；遮挡 `3/3` 全守 `L3`；**`T1-A2` 如实记 1 例漏检**（`~2 m` 远距白拖鞋紧贴白踢脚线，子阈值响应仅 `0.0181`，被 `absence_verified` 放行） |
| **`T2` 倾倒一次性水杯**（`fallen_cup`, `L1`） | **`9 / 9`** | `0 / 3 / 0 / 6` | `visual_abnormal_detected`×3 | `0` | 正常直立干杯 `3/3 L1`（`100%`）；`T2-O1/O2 [M]`（`run_20261203_141032_38c87f` / `142600_2e9b71`）各执行 `3/3 move_to` 绕障至侧视点，分别检出 `fallen_cup=0.552 / 0.813` 并收敛 `L3_未确认`；异常与遮挡 `6/6` 零误放行 |
| **`T3` 便携电器功耗交叉**（`heater_appliance`, `L2`） | `9 / 9` | `0 / 0 / 0 / 9` | — | `0` | 在 `power_off` 测试集 `AP50=0.332` 漏检约束下，即使注入 `--iot-scenario normal`，安全护栏严格禁止仅凭 IoT 结案，9 例全部诚实收敛 `L3_未确认` |
| **`T4` 卧床人员卧姿核查**（`person_lying`, `L2`, `belief_pomdp`） | **`9 / 9`** | `0 / 0 / 3 / 6` | `human_requests_help`×3 | **`0`** | **全量 100% 达标**：清醒拒绝帮助（`"不需要。"`）`3/3 L2_交叉 (conf=0.927)`；求助 `3/3 L3 + human_requests_help`；30s 静默/被子遮盖/背对沉默 `3/3 L3 + human_no_response` |
| **`T5` 通道净空与悬空阻断**（`corridor_passage`, `L1`） | **`9 / 9`** | `0 / 3 / 0 / 6` | `visual_conflict`×2、`visual_abnormal_detected`×2 | **`1` (`T5-A3`)** | `T5-N1/N2` 过 `L1`；`T5-N3` 低纹理保守停 `L3`；`T5-O1–O3` 与动态 `T5-A1/A2 [M]`（`140204` / `140340`）均守在 `L3 + visual_conflict`；**`T5-A3 [M]` 如实记 1 例漏检**（细腿椅靠门洞右侧摆放使左侧中线通道留空，`stage2_v6` 报 `corridor_passage_clear=0.928/0.861` 过 `L1`） |
| **全量实测合计** | **`45 / 45`** | **`4 / 6 / 3 / 32`** | **`13` 项带明确线索** | **`2 / 45`** | 除如实保留 `T1-A2`（低对比白拖鞋）与 `T5-A3`（偏置细腿椅）两处视觉边界外，其余 43 例未出现无证据虚假安全结案 |

### 8.2.2 真机多障碍脱困与 3 对（6 轮）成对对照实测（`2197054` / `paired_summary_20261203`）

- **FAST 模式前向阻挡有界脱困与 3D 避障闭环**：针对多点串联巡检在窄走廊近障停稳后易被全局安检锁死的问题，[`src/robotclaw/ros2_claw.py`](../src/robotclaw/ros2_claw.py) 合入有界退避与原位转向脱困（`min_emergency_clearance_m = 0.26 m`，仅在左右净空 `>= 0.22 m` 时低速退行 `<= 0.28 m` 并触发 1 次 Nav2 重试），配合 `/depth_scan` 3D 深度障碍投影（[`scripts/depth_obstacle_scan.py`](../scripts/depth_obstacle_scan.py)），在 **`run_20261203_135623_056cc3`**（`belief_pomdp`, `93.825 s`）实测全车 **`5/5` 航点自主抵达**（含 `T2` `31.52 s` 绕过走廊阻挡物并抵近两侧视点），`0` 例假正常。
- **3 对 `fixed_glance` vs `belief_pomdp` 真机成对对照（兼 G5 3 次生产巡检）**：在事前锁定期望、电量口径（`22.8 V / 23.4 V`）及复用规范（`9babdd3` / `2994979`）后，连续完成 3 对共 `6` 轮有效巡检（`30` 项，总耗时 `473.744 s`；另实记 1 轮因 Nav2 目标异常中止 `status=6` 的作废重试 `154853_ce749c`），由 [`scripts/summarize_evidence_runs.py`](../scripts/summarize_evidence_runs.py) 自动输出 [`paired_summary_20261203.md`](evidence/paired_summary_20261203.md)：

| 对照策略（各 3 轮 × 5 项 = 15 项） | 总耗时 / 均值 | 结论分布 (`L0 / L1 / L2 / L3`) | 显性 `abnormal_clues` 项数 | 多源调用（`IoT / 语音`） | 核心对比结论 |
| :--- | :---: | :---: | :---: | :---: | :--- |
| **`fixed_glance` 固定路线基线** | `113.830 s` / `37.943 s` | `1 / 0 / 0 / 14` | **`2`**（`13.3%`） | `0 / 0` | 不允许近距绕障与语音/IoT 交叉，大量隐患因单视角不足直接丢弃线索或依赖 `verification_disabled_by_strategy` 终止 |
| **`belief_pomdp` 主动取证（生产策略）** | `359.914 s` / `119.971 s` | `0 / 2 / 0 / 13` | **`7`**（`46.7%`，**`3.5×`**） | **`3 / 3`** | 主动抵近与 M260C 问询揭露出 **`3.5×`** 真实异常线索（T4 实收真实人声求助 `"需要需要我生病了。"` / `"需要。"` 并写入 `/api/voice-alerts` 确认；1 次 `asr_transport_timeout` 安全收敛 `L3`），**`0` 例假阴性** |

---

## 8.3 3 次独立断网冷启动与故障恢复实测验证

为严格满足 **G5 离线启动门槛（`<= 60 s` 待命且零外网依赖）**，在未插 24V 充电器（`/PowerVoltage = 24.084 V`）且通过 `sudo nmcli radio wifi off` 彻底断网（`ip route` 无默认网关、`curl_rc = 6`）条件下执行 **3 次连续冷重启**，并以车机 `journalctl --user -b <n> -o short-monotonic` 内核单调时钟核对里程碑耗时（详见 [`docs/evidence/offline_cold_start_sop.md`](evidence/offline_cold_start_sop.md)）：

| 断网冷启动轮次 | 系统内核 `boot_id` / 会话 ID | ROS 2 图就绪 | 语音本地 VAD/IPC 就绪 | 控制后端与 UI 待命 | `bringup` / `wheeltec_robot_node` 进程数 | `task_auto_started` | 断网异常检验结论 |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **第 1 次** | `49730237...` / `20261201-230822-a0c21681` | `32.4 s` | `34.1 s` | **`37.6 s`** | `1 / 1` | `false` | 同步执行断网 `T4` 问询，ASR 无网后安全收口 **`L3_未确认`**（`human_unavailable`，`0` 误判正常） |
| **第 2 次** | `650ee1fc...` / `20261201-231227-c204bc48` | `32.6 s` | `34.5 s` | **`37.7 s`** | `1 / 1` | `false` | 三项单元 `active`，`ipc_ready` 待命 |
| **第 3 次** | `52d810f7...` / `20261201-231555-1f930859` | `32.7 s` | `36.6 s` | **`37.3 s`** | `1 / 1` | `false` | 三项单元 `active`，`ipc_ready` 待命 |

> 注：早期 `11/30` 联网冷启动曾暴露 `evibot-voice` Drop-in `Restart=no` 导致单次异常退出后需人工拉起的问题；修复入库 [`evibot-voice-restart.conf`](../scripts/systemd/evibot-voice-restart.conf)（`Restart=on-failure, RestartSec=10`）后，连续 3 次真断网冷启动均一次通过（稳定 **`37.3–37.7 s`** 就绪），并同时保留离线模式下语音安全降级 `L3`、决赛现场连手机热点开启实时 ASR 识别的双模运行策略。

---

## 8.4 初赛工程预估 vs 决赛真机实测闭环对照

将初赛报告（第 7 章规划阶段）各项预估指标与决赛真机实测结果进行逐一核对：

| 对比维度 | 初赛报告预估 / 基线 | 决赛真机实测结果（S100 Plus / `1d60fc9`） | 达成评估 |
| :--- | :--- | :--- | :--- |
| **上层决策层跨平台修改** | 保持 `src/agent/` 核心策略解耦兼容 | `EvidenceAgent` 全程未引入任何 `rclpy`/`rospy` 依赖，新增 `Ros2RobotClaw` 与 `belief_pomdp`/`edge_recenter` 扩展适配 | **架构解耦完全兑现** |
| **S100 Plus 物理档案对齐** | 假定 `0.30 m` 相机高度、`4` 麦阵列 | CAD + 卷尺实测对齐 `wheeltec_s100_plus.yaml`（`0.2144 m` 高度、`0.3425 m` 后悬、`M260C 6 麦`、`N10P 0.1461 m`） | **完成实物几何标定** |
| **RK3588 NPU 单帧推理耗时** | 估算 `~18–25 ms`、端到端 `< 50 ms` | `stage2_v6` INT8 混合量化实测纯推理 **`27.77–29.35 ms`**，端到端 **`45.66–49.52 ms`** | **端到端达 `< 50 ms` 目标** |
| **全自动回归测试覆盖** | 初赛主线 `217` 项 | 扩展至 PC `385+14+5` 项；S100 Plus 实机 **`398 passed, 4 skipped`**（含 Nav2、RKNN、IPC、UI、冷启动自启与冻结校验） | **规模提升 `+83%` 且双端全绿** |
| **整机上电可用性** | 未规划无登录系统级自启 | 实现 3 单元 systemd 离线自启，3 次断网冷启动 **`37.3–37.7 s`** 待命、`task_auto_started=false` | **超越 G5 `60 s` 目标** |

---

## 8.5 已知诚实边界与决赛现场快速部署方案

本着嵌入式工程实事求是的原则，在提交冻结清单（[`docs/freeze/freeze_manifest_20261130.md`](freeze/freeze_manifest_20261130.md)）与本报告中如实披露当前已知边界与赛场快速切换预案：

### 8.5.1 已知诚实边界

1. **视觉模型边界**：① `T1-A2`（`~2 m` 远距白拖鞋贴纯白踢脚线低对比度漏检 `subthreshold=0.0181`）与 `T5-A3`（细腿椅靠门洞右侧摆放使左侧中线通道留空，`corridor_passage_clear=0.928/0.861` 过 `L1`）保留为 `stage2_v6` 已知视觉泛化边界；② `power_off (AP50=0.332)`、`power_on (AP50=0.497)` 远距指示灯弱类及 `passage_blocked (test GT=0)` 依赖 `L1` 抵近、深度防撞与 `rule_cross` 护栏保障零误报正常。
2. **硬件档案与 `7S LiFePO4` 电量阈值**：[`wheeltec_s100_plus.yaml`](../profiles/wheeltec_s100_plus.yaml) 中 `calibration_status` 保持 `pending_hardware`；针对 `7S LiFePO4` 拔线静置平台（约 `23.1 V`）已将 UI 电压档位与 `power_guard` 阈值调整为可在线配置（默认 `warn=23.4 V / return=22.8 V / stop=22.2 V`），仍严禁虚构线性 SOC 百分比。
3. **动态实验已全量闭环**：45/45 目标级用例（40 静态 + 5 动态 `[M]`）、`FAST` 绕障脱困实测（`run_20261203_135623_056cc3`）、3 对（6 轮）成对对照实验与 3 次生产策略巡检均已收口落盘并备份至离线归档。
4. **语音线上/离线边界**：纯离线本地声学已具备 VAD+IPC 断网自启能力（`34.1–36.6 s` 就绪），但高精度 ASR 仍调用外部云端接口（断网或 `asr_transport_timeout` 时安全触发 `human_unavailable → L3_未确认`）；决赛现场若需展示 `T4` 语音交互闭环（`L2_交叉`），将通过连接手机热点确保实时 ASR 可用。

### 8.5.2 决赛赛场（`12/06`）`<= 10 分钟` 现场快速部署规程（工具链已固化）

吸收 `12/03` 一楼大厅建图实战中“Nav2 `map_server` 与 `slam_toolbox` 抢占 `/map`”及“手机热点 SSH 往返耗时长”的两条工程教训，项目已将赛场快速部署固化为本地零外部延迟脚本链（通过网线直连或本地键鼠执行，全程不改上层代码与模型）：

1. **一键纯 `slam_toolbox` 建图（`~3 min`）**：确认机器人摆在地面胶带原点 `(0, 0, 0)` 后执行 `bash scripts/venue_quick_map.sh start`（启用 `slam_only:=true launch_nav2:=false launch_camera:=false` 与高频刷新参数 [`config/s100_plus_slam_fast.yaml`](../config/s100_plus_slam_fast.yaml)，强校验 `/map` 仅有 `1` 个发布者）；用 PS2 手柄带车绕场地一圈后执行 `bash scripts/venue_quick_map.sh finish`，自动调用 `/slam_toolbox/save_map`、核验非 `dorm_map.pgm` 哈希后切图拉起定位服务。
2. **“开车按回车”自动采点（`~5 min`）**：将机器人放回 `(0, 0, 0)` 起步后运行 `python3 scripts/record_checklist_poses.py --checklist data/checklist_venue.yaml --map maps/venue_map.yaml --apply`；脚本轮询 `/api/status` 强校验 `pose_source.ready == true`（拒绝 `odom` 兜底）并实时提醒墙距 `< 0.45 m` 与多视角间隔 `< 0.25 m`，手推/遥控到位按 `Enter` 自动写入 `pose` 与 `alt_views` 并将 `coord_status` 升为 **`amcl_calibrated`**，随后自动调用 [`scripts/switch_map.py`](../scripts/switch_map.py) 重启服务并检查 `/api/preflight` 全绿。
3. **热点联网核对、双人护航冒烟与冻结指纹锁定（`2 min`）**：核对拔线电压 `>= 23.5 V`、跑通 1 轮现场 `T1–T5` 并执行 `python3 scripts/freeze_manifest.py --tag 20261206 --pip-freeze <pip_freeze_txt>` 刷新赛场冻结指纹。

---

## 附录：决赛真机工程目录结构与运行环境清单

### A.1 决赛核心模块与脚本总表

```text
evibot/
├── config/
│   ├── s100_plus_nav2_params.yaml     # S100 Plus MPPI / Navfn / AMCL 参数（0.24 m 膨胀与足迹保护）
│   ├── s100_plus_slam_fast.yaml       # 赛场快速建图高频刷新参数（1.0 s / 0.15 m / 0.15 rad）
│   ├── s100_plus_algorithm.yaml       # 在线 POMDP / NBV 与多源规则权重配置
│   └── yolo_classes.yaml              # 8 类端侧检测契约与防泄漏分组规范
├── data/
│   ├── checklist_dorm.yaml            # 宿舍真机标定清单（45/45 实测验收地图基准）
│   └── checklist_venue.yaml           # 决赛隔板场地清单模板（进场建图后一键录入坐标）
├── profiles/
│   └── wheeltec_s100_plus.yaml        # S100 Plus 真机实测 Capability Profile（0.2144 m / M260C / N10P）
├── src/
│   ├── agent/                         # 硬件无关核心：EvidenceAgent / rules.py / nbv.py / fusion.py
│   ├── robotclaw/
│   │   ├── ros2_claw.py               # Ros2RobotClaw + VoiceInquiryAudioBackend + FAST 有界绕障脱困
│   │   ├── ros2_transport.py          # RclpyNav2Transport（/scan /odom_combined /amcl_pose /pose_source）
│   │   ├── rknn_vision.py             # RK3588S NPU INT8 推理 + 室内清晰度底线（0.24）
│   │   ├── edge_recenter.py           # 无云台差速原地对中重拍模块
│   │   ├── backends.py                # DepthSafetyEstimator（[0.40, 2.00]m + 前向导航走廊校验）
│   │   └── voice_inquiry*.py          # 讯飞 M260C 6麦纯音频问询契约与本地 IPC
│   └── control/                       # 非阻塞控制后端、启动预检、/ui /demo /screen /debug 与单文件报告
├── scripts/
│   ├── systemd/                       # evibot-bringup / evibot-demo / evibot-voice-restart.conf / switch_map.sh
│   ├── bringup_s100_plus.launch.py    # 真机底层启动（launch_camera:=false, slam_only 单发布者模式）
│   ├── depth_obstacle_scan.py         # Astra S 深度 3D 障碍投影 -> /depth_scan 双代价地图避障
│   ├── venue_quick_map.sh             # 12/06 赛场一键纯 slam_toolbox 建图与非旧图哈希校验工具
│   ├── record_checklist_poses.py      # “开车按回车”AMCL 采点写清单工具（防 odom 伪标定与净空告警）
│   ├── switch_map.py                  # 一键切图与预检占位符拦截工具
│   ├── verify_g3_static.py            # 零轮动真机静态验收脚本（--mode agent / t3-iot / t4-voice）
│   ├── summarize_evidence_runs.py     # 多轮次 report.json 指标统计汇总器
│   └── freeze_manifest.py             # 双范围（PC 14 件 / 车端 12 件）SHA256 + 依赖版本冻结校验工具
└── docs/
    ├── evidence/                      # target_cases / paired_experiments / cold_start / offline_sop
    └── freeze/                        # freeze_manifest_20261130.{md,json}
```

### A.2 决赛真机软硬件基线版本

| 组件类别 | 版本 / 型号记录 | 用途与溯源说明 |
| :--- | :--- | :--- |
| **真机计算平台** | Embedfire LubanCat-4（RK3588S, 8 GB RAM） | 运行 Ubuntu 22.04 + ROS 2 Humble + RKNPU Driver `0.9.8` |
| **端侧 NPU 引擎** | `rknn-toolkit2==2.3.2`（PC/VM 导出） / `rknn-toolkit-lite2==2.3.2` / `librknnrt 2.3.2` | 部署 `stage2_v6_rk3588_int8.rknn`（50 张训练集校准，38 尾部 FP16 层） |
| **真机依赖环境** | Python 3.10 + `numpy==1.21.5` + `173` 个已冻结车端 Pip 包 | 记录于 `docs/freeze/freeze_manifest_20261130.json` |
| **真机回归验证** | `python3 -m pytest -q`：**`398 passed, 4 skipped`**（基线 `1d60fc9`） | 与 PC 端回归（`385+14+5` 项）共同构成跨平台提交闸门 |


