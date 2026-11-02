# 2026 华为嵌入式软件大赛（HEC）-实物组初赛
# 实物作品文档说明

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
    <td style="font-weight: bold; text-align: center; background-color: #fafbfc; border: 1px solid #333; padding: 10px;">课题描述</td>
    <td colspan="8" style="text-align: justify; line-height: 1.6; border: 1px solid #333; padding: 10px;">
      针对传统家庭巡检机器人“固定路线抓拍 + 未报错即默认安全”导致视线遮挡漏检被伪装成正常的核心痛点，本项目提出“把确认作为一等公民”的证据驱动主动巡检系统 <strong>EviBot</strong>。系统构建 <strong>L0 掠过、L1 主动抵近/变焦、L2 多源交叉（IoT 遥测 + 双向语音）、L3 显式未确认</strong> 四级证据链与有界状态机，将评价标准从单一识别率升级为结论可信度与“未确认项显性化率”。通过设计统一 <code>RobotClaw</code> 六原语工具层与声明式 <code>Capability Profile</code> 硬件能力档案，实现认知决策与底盘硬件解耦，支持从 ROS/Gazebo 三房间物理仿真向轮趣 S100（RK3588）真机平滑迁移，输出全链路可复核的结构化证据清单。（293 字 / 满足 ≤ 300 字要求）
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
    <td style="border: 1px solid #333; padding: 6px;">韦永剑</td>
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
      <em>备注：以上各项信息请与大赛平台报名组队成员保持一致。</em>
    </td>
  </tr>
</table>

---

<div style="page-break-before: always;"></div>

## 全书目录导航（Table of Contents）

- [封面与课题申报表](file:///home/tonywu/evibot/docs/chapter0_cover.md)
- [第 1 章 课题概述与方案立论](file:///home/tonywu/evibot/docs/chapter1_overview.md)
  - 1.1 行业失效模式分析：家庭巡检的真正痛点
  - 1.2 核心立论：把“确认”变成一等公民
  - 1.3 核心解法：L0–L3 四级证据链模型
  - 1.4 三大核心创新点
  - 1.5 方案对比分析
- [第 2 章 家庭巡检场景建模与可验证需求定义](file:///home/tonywu/evibot/docs/chapter2_scenarios_and_requirements.md)
  - 2.1 典型家庭非结构化环境与感知挑战
  - 2.2 12 条可验证巡检项的严格定义
  - 2.3 物理不可确认项的伦理与安全边界（D3 专项立论）
  - 2.4 室内拓扑路线与空间覆盖约束
- [第 3 章 系统总体架构设计](file:///home/tonywu/evibot/docs/chapter3_system_architecture.md)
  - 3.1 四层解耦架构设计原则
  - 3.2 核心模块交互与数据流图
  - 3.3 典型巡检任务端到端调用时序
  - 3.4 状态机与底层执行器的容错边界
- [第 4 章 RobotClaw 工具层组件与能力抽象设计](file:///home/tonywu/evibot/docs/chapter4_robotclaw_components.md)
  - 4.1 六大工具原语语义规范
  - 4.2 工具输入输出强类型 JSON Schema 定义
  - 4.3 硬件能力档案（Capability Profile）驱动机制
  - 4.4 仿真环境与真机环境的能力映射对照
- [第 5 章 算法设计：证据驱动的主动巡检与视点决策](file:///home/tonywu/evibot/docs/chapter5_algorithm_design.md)
  - 5.1 视点质量评估与 Next-Best-View (NBV) 效用函数
  - 5.2 四级证据链状态机与严格判据契约
  - 5.3 跨模态证据融合与冲突消解机制
  - 5.4 算法执行有界性收敛证明
  - 5.5 状态机主循环伪代码实现
  - 5.6 两个典型场景的算法机制理论推演
- [第 6 章 系统实现与虚实实验验证](file:///home/tonywu/evibot/docs/chapter6_implementation_and_validation.md)
  - 6.1 Gazebo 仿真环境与 12 实体巡检靶标构建
  - 6.2 移动底盘门洞拓扑导航与避障控制实现
  - 6.3 实验评估体系与四维可量化评价指标
  - 6.4 固定路线基线 vs 主动取证策略成对实验对比
  - 6.5 12 项巡检任务定级明细与证据链审查
  - 6.6 硬件参数敏感性扫描与边界案例分析
- [第 7 章 工程化设计与跨平台零改码迁移](file:///home/tonywu/evibot/docs/chapter7_8_engineering_and_plan.md#第-7-章-工程化设计与跨平台零改码迁移)
  - 7.1 Capability Profile 驱动的换机流程
  - 7.2 换机型适配工作量与成本估算表
  - 7.3 RK3588 嵌入式端侧实时性与算力/内存预算规划
- [第 8 章 诚实边界、核心能力演进方案与决赛执行计划](file:///home/tonywu/evibot/docs/chapter7_8_engineering_and_plan.md#第-8-章-诚实边界核心能力演进方案与决赛执行计划)
  - 8.1 当前阶段的诚实边界与局限性
  - 8.2 面向总决赛真机的三大核心能力演进与升级方案
  - 8.3 晋级总决赛后 3 周真机落地执行计划
- [附录：代码工程目录结构与运行环境说明](file:///home/tonywu/evibot/docs/chapter7_8_engineering_and_plan.md#附录代码工程目录结构与运行环境说明)
  - A.1 课题核心摘要
  - A.2 仓库目录结构
  - A.3 基础仿真环境与外部组件说明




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

# 第 7 章 工程化可迁移性与资源预算 & 第 8 章 局限与决赛计划

---

## 第 7 章 工程化设计与跨平台零改码迁移

### 7.1 Capability Profile 驱动的“零改码”换机流程

EviBot 在架构设计之初即严格区分了**“平台无关的认知策略（Policy）”**与**“平台相关的物理参数（Mechanism）”**。EviBot 通过 `RobotClaw` 抽象接口和 `Capability Profile` 分离高层决策与底层设备接入。当晋级总决赛收到主办方寄送的 **轮趣 Wheeltec S100 (RK3588)** 真机时，真机迁移的核心目标是复用上层决策主循环和通用判据规则，上层 `src/agent/` 目录下的核心算法策略代码以保持**零行修改**为设计目标；换机适配主要集中于底层设备适配器的对接、物理参数标定与感知话题绑定：

```mermaid
flowchart LR
    Step1["Step 1: 实机几何与参数标定<br/>(初步估算约 0.5 天)<br/>实测 S100 相机高度/FOV/雷达基准<br/>回填 profiles/wheeltec_s100.yaml"] --> Step2["Step 2: 绑定 RealRobotClaw 适配器<br/>(初步估算约 2 天)<br/>对接底层 ROS 话题与 Astra/RKNN 句柄<br/>继承 RobotClawInterface"]
    Step2 --> Step3["Step 3: 契约测试与全量回归<br/>(初步估算约 0.5 天)<br/>运行 tests/test_contract.py<br/>与全量 217 项自动化测试"]
```

### 7.2 换机型适配工作量与成本估算表

> [!NOTE]
> 表中工作量与工时为团队基于工程经验给出的初步估算，上层策略复用程度与实际适配耗时将以决赛现场实机适配记录为准。现有 mock 契约与决策测试可用作回归基线，真机适配器仍需独立执行接口字段、失败返回、导航和实际感知验收。

| 系统模块 | 代码路径 | 跨平台迁移目标 | 适配方式与初步工程量估算 |
|:---|:---|:---:|:---|
| **证据决策主循环** | [`src/agent/agent.py`](file:///home/tonywu/evibot/src/agent/agent.py) | **0 行修改 (复用目标)** | 100% 纯 Python 标准库实现，完全硬件无关的高层认知逻辑 |
| **四级证据判据规则** | [`src/agent/rules.py`](file:///home/tonywu/evibot/src/agent/rules.py) | **0 行修改 (复用目标)** | 业务阈值与多模态证据判据独立于具体传感器通信协议 |
| **契约测试与回归套件** | [`tests/`](file:///home/tonywu/evibot/tests/) | **0 行修改 (回归基线)** | 原样运行契约测试与决策回归基线；目前主线测试套件包含全量 **217 项** 自动化测试（覆盖接口契约、状态机逻辑与仿真闭环）；真机需在此基础上独立执行实机感知/导航验收 |
| **硬件能力档案** | [`profiles/wheeltec_s100.yaml`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml) | 仅改 YAML 数值 | 实机到货后用工具实测相机离地高度 `mount_height_m`、视场角及雷达位置，初步预估约 **15 分钟** |
| **巡检点位清单** | [`data/checklist_12.yaml`](file:///home/tonywu/evibot/data/checklist_12.yaml) | 仅更新地图坐标 | 在决赛场地建图（Gmapping/Cartographer）后，标定 12 个目标点位与备用视点坐标，初步预估约 **1 小时** |
| **底层执行适配器** | `src/robotclaw/real_claw.py` | 新增适配子类 | 继承 `RobotClawInterface`，复用 `move_base` / `/scan` / `/odom` 基础逻辑，重点将 `observe`/`zoom_in` 绑定至 Orbbec Astra RGB-D 图像话题与 RK3588 NPU 推理句柄，初步预估约 **2 人·天** |

---

### 7.3 RK3588 嵌入式端侧实时性与算力/内存预算规划（工程估算与待测目标）

本节为面向决赛实机部署的端侧计算资源架构规划与理论预算。目标真机搭载 **Rockchip RK3588 SoC**（4×Cortex-A76 @ 2.4GHz + 4×Cortex-A55 @ 1.8GHz，内置 **6.0 TOPS INT8 NPU**，8GB LPDDR4X）。硬件配置以实际到货与厂商资料为准。由于 EviBot 采用**“按需触发（On-Demand）工具链 + 轻量级状态机决策”**，端侧主要计算负载（如 NPU 推理）仅在底盘停稳观测时按需唤醒。

下表列出系统的设计预估指标及决赛实机验收方案；表中单次耗时、算力占用、功耗与休眠比例等均为**工程设计目标与待测估算**，不作为初赛已完成的实机测量记录，实际指标将由决赛部署实测并记录：

| 模块 / 待测对象 | 规划部署核 / 硬件加速单元 | 触发机制 | 设计预估指标 (待测目标) | 内存预估 (RAM) | 决赛实机验收与测量方式 |
|:---|:---|:---:|:---:|:---:|:---|
| **底盘里程计与激光反应式避障** | Cortex-A55 (ROS 节点) | 持续 `10 Hz` | 单次 `< 2 ms`，CPU `~6%` | `~45 MB` | ROS 话题频率与回调耗时监控，记录底盘行驶过程中的 CPU 占用 |
| **SLAM 定位与局部路径规划** | Cortex-A76 (`amcl` + `move_base`) | 持续 `10 Hz` | 单次 `~12 ms`，CPU `~18%` | `~180 MB` | 实际建图与导航过程通过 `top` 与 ROS 节点统计监控，区分规划与移动耗时 |
| **`observe` 广角目标检测 (YOLOv8n-RKNN)** | **RK3588 NPU Core 0 (INT8)** | 按需（到达视点停稳后触发） | 单次推理 **`~18 ms`**，峰值 `~1.2 TOPS` | `~120 MB` | 固定模型/输入尺寸与精度模式，统计 P50/P95 推理时延，区分模型推理与图像预处理耗时 |
| **`zoom_in` 高分辨裁剪重检测** | **RK3588 NPU Core 1 (INT8)** | 按需（仅 L1 疑似项触发） | 单次推理 **`~25 ms`**，峰值 `~1.5 TOPS` | `~95 MB` | 测量裁剪区域 DMA-BUF 零拷贝传输与重检测推理耗时 |
| **`ask_human` 离线语音播报与识别** | Cortex-A76 (Sherpa-ONNX 轻量语音) | 按需（仅 D 类需要时触发） | 单次响应 `~60 ms`，CPU `~10%` | `~150 MB` | 记录语音模型初始化与端到端关键词识别返回耗时 |
| **`EvidenceAgent` 证据决策与落盘** | Cortex-A55 (纯 Python 状态机) | 每步工具返回后触发 | 单步决策 **`< 0.5 ms`**，CPU `< 1%` | `~25 MB` | 纯决策状态机推理耗时（工具返回后至下一调度的时间，严格排除工具内部等待） |
| **全系统总计（峰值并发规划）** | **RK3588 异构协同** | — | **端到端响应目标 `< 50 ms`**，NPU `< 2.7 / 6.0 TOPS` | **`~615 MB / 8 GB (7.7%)`** | 分别报告推理、工具等待和整轮巡检耗时；通过采样监控统计 NPU 实际利用率与峰值内存 |

> [!TIP]
> **设计中的端侧能效特性**：在底盘巡航移动的大部分时间窗口内，设计为 NPU 处于零计算休眠状态；仅在底盘停稳执行 `observe` 或 `zoom_in` 的窗口内按需唤醒推理。这不仅规避了机动颠簸对视觉识别的干扰，而且预期可将 RK3588 整机端侧运行功耗控制在良好区间（设计目标 `5W ~ 8W`）。实际功耗曲线与占空比将在决赛实物部署时通过外接功耗分析仪采样确认。

---

## 第 8 章 诚实边界、核心能力演进方案与决赛执行计划

### 8.1 当前阶段的诚实边界与局限性

本着严谨求实的工程态度，我们在初赛阶段明确界定当前系统的边界：
1. **无云台底盘的垂直视场物理盲区**：Wheeltec S100 与 TurtleBot3 Waffle Pi 均无独立俯仰云台（`pan_tilt: none`）。对于高于 `1.8 m` 的高空目标（如厨房顶棚烟雾 `C3`）或距离 `< 0.5 m` 的贴地盲区，单靠相机无法在近距直接平视成像，必须依赖远距退后取景或 IoT 传感器（烟感/温感）交叉补盲。
2. **仿真环境中的感知与信源代理**：初赛阶段由于尚未发放物理真机与真实智能家居设备，仿真中的 `observe` 采用 Gazebo 底盘运动闭环与几何质量近似（基于目标与机器人相对水平位置及分段质量模型），未映射目标与部分状态标签采用脚本规则，尚未实现完整 3D 障碍物视线求交、垂直视场建模或图像真实特征识别；IoT 与语音为标准契约模拟输入，变焦检测器返回不可用。实验核心用于检验运动闭环、工具调度、证据推演和降级策略，不作为真实图像识别率或实际物理危险检出率的证明。
3. **静态候选视点配置**：当前每个巡检项的备选抵近视点（`alt_views`）由先验室内地图几何标定给出，尚未在完全未知的动态家具摆放场景下实现在线连续体素 NBV 采样。

---

### 8.2 面向总决赛真机的三大核心能力演进与升级方案

初赛阶段，EviBot 已完成了 **L0–L3 四级规则核验闭环**（[`src/agent/agent.py`](file:///home/tonywu/evibot/src/agent/agent.py)）、**预设备用视点调度**、**硬件能力抽象**以及独立的 **NBV 视点熵减择优**（[`src/agent/nbv.py`](file:///home/tonywu/evibot/src/agent/nbv.py)）与 **Dempster-Shafer (D-S) 证据理论多源融合**（[`src/agent/fusion.py`](file:///home/tonywu/evibot/src/agent/fusion.py)）数学模块。

> [!NOTE]
> **工程分阶段演进说明（初赛规则基线 $\to$ 决赛在线概率融合）**：
> 在初赛阶段，NBV 熵减评分（[`nbv.py`](file:///home/tonywu/evibot/src/agent/nbv.py)）与贝叶斯/D-S 证据融合（[`fusion.py`](file:///home/tonywu/evibot/src/agent/fusion.py)）已完成独立模块实现与单元测试验证；同时，考虑到初赛仿真中的观测与 IoT 为几何质量与脚本信源、尚未具备真实物理传感器的概率分布标定，初赛串行仿真主循环（[`agent.py`](file:///home/tonywu/evibot/src/agent/agent.py)）稳健采用先验有序视点遍历（`alt_views`）与确定性物理区间合取规则（[`rules.py`](file:///home/tonywu/evibot/src/agent/rules.py)），输出置信度保留有效正常视觉证据的下界（因此初赛日志不直接作为在线连续 NBV 采样或 D-S 融合的运行证明）。进入总决赛接入 **Wheeltec S100 (RK3588 + Orbbec Astra RGB-D)** 真实多模态传感器并完成质量标定后，系统将在保持 `RobotClaw` 6 原语契约不变的前提下，全面激活在线动态 NBV 与 D-S 概率质量融合，并推进以下三大维度的深度升级：

```mermaid
flowchart TD
    subgraph Dim1 ["维度一：检测与结论准确性升级"]
        A1["多帧时序滑动窗口滤波<br/>(dwell_ms 窗口内时序权重加权)"]
        A2["Astra RGB-D 3D 点云几何先验<br/>(RANSAC 地面分割 + 门扇法向量夹角)"]
        A3["逆光/高光过曝自动评估<br/>(高光掩膜惩罚 + 背光视点重调度)"]
    end

    subgraph Dim2 ["维度二：报告生成与巡检实时性升级"]
        B1["机动-感知异步预取流水线<br/>(move_to 途中并发预取 IoT 遥测)"]
        B2["主通道顺路动态预筛<br/>(减速接近窗口提前放行高置信正常项)"]
        B3["RK3588 双核 NPU 常驻绑定<br/>(Core 0 广角 + Core 1 裁剪零切换)"]
    end

    subgraph Dim3 ["维度三：场景与硬件可扩展能力升级"]
        C1["SLAM 栅格地图拓扑门洞自动提取<br/>(Voronoi 骨架分析免手工标定过渡点)"]
        C2["在线圆周 NBV 候选视点生成器<br/>(结合局部 Costmap 动态采样无碰撞视点)"]
        C3["插件化多模态信源注册表<br/>(iot_rules.yaml 声明式接入新传感器)"]
    end

    A1 & A2 & A3 --> Engine["EvidenceAgent & 融合核心<br/>(src/agent/ 零破坏平滑演进)"]
    B1 & B2 & B3 --> Engine
    C1 & C2 & C3 --> Engine
```

#### 8.2.1 检测与结论准确性提升（Accuracy）

在初赛已完成单元验证的 NBV 熵减模型（[`nbv.py`](file:///home/tonywu/evibot/src/agent/nbv.py)）与 D-S 证据冲突检测（[`fusion.py`](file:///home/tonywu/evibot/src/agent/fusion.py)，冲突度上限 `DS_CONFLICT_LIMIT = 0.35`）基础上，针对真实物理家庭环境的机械抖动、金属/瓷砖镜面高光及单目透视歧义，实施三项升级：

1. **`dwell_ms` 驻留窗口内的多帧时序滑动窗口滤波（Temporal Consensus Filtering）**
   - **痛点**：真机底盘急停瞬间存在机械俯仰微颤，且室内灯光频闪或相机自动曝光（AE）收敛易导致首帧检测框抖动。
   - **升级方案**：充分利用 [`profiles/wheeltec_s100.yaml`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml) 中规划的停稳驻留机制，在底盘停稳后采集有效帧送入 RK3588 NPU 执行时序一致性滤波。采用非负权重且权重和大于零的归一化加权公式：
     $$\bar{p}_c = \frac{\sum_{k=1}^{N} w_k p_{c,k}}{\sum_{k=1}^{N} w_k}, \quad w_k \ge 0, \quad \sum_{k=1}^{N} w_k > 0$$
     400 ms 窗口、15 Hz 采样和 5 帧中至少 3 帧达到检测阈值可作为候选实验配置，最终参数需实测曝光收敛、采集抖动和延迟后确定。采集不足、质量无效或帧间冲突时明确保留未确认状态（L1 或 L3）。该方法旨在大幅减少单帧瞬态误检与运动残影，实际滤波收益将通过对照实验验证，不盲目承诺完全消除误报。
2. **Orbbec Astra RGB-D 深度几何先验融合（Depth-Assisted 3D Verification）**
   - **痛点**：纯 2D RGB 图像易受光照阴影和地面花纹干扰，或在大倾角下难以精确分辨门缝微开与完全闭合。
   - **升级方案**：直接融合 S100 标配的 Orbbec Astra 结构光深度图（有效量程 `0.6 m ~ 8.0 m`）作为独立几何证据源输入融合模块：
     - **通道异物 3D 点云分割（`C1/C2`）**：对 ROI 区域内的深度点云执行 RANSAC 地面平面拟合，仅当非地面簇点云的真实物理高度 $\Delta z > 2.0\text{ cm}$ 且体积包络达标时，才赋予异常基本概率分配（BPA），旨在最大限度抑制地面反光与花纹干扰，将误检降至最低。若深度数据无效或超出量程，严格保留 Unknown/未确认状态，不强行判别。
     - **门扇-门框 3D 法向量夹角校验（`A1`）**：在门缝两侧分别提取门扇平面与门框墙面的 3D 点云法向量 $\vec{n}_{\text{door}}, \vec{n}_{\text{frame}}$，直接计算二面角 $\Delta\theta_{\text{3D}} = \arccos(\vec{n}_{\text{door}} \cdot \vec{n}_{\text{frame}})$ 与深度阶跃 $\Delta d$，消除 2D 透视畸变引起的阈值漂移。
3. **逆光/高光过曝自动评估与背光视点重调度（Glare-Aware NBV Re-scoring）**
   - **痛点**：厨房不锈钢灶台（`B1`）与阳台落地窗（`A2`）在日间强光下易出现局部像素饱和。
   - **升级方案**：在 `observe` 算子内实时计算目标检测框内的饱和像素占比 $\rho_{\text{glare}} = \frac{|\{x \in \text{ROI} \mid I(x) > 245\}|}{|\text{ROI}|}$。当 $\rho_{\text{glare}} > 15\%$ 时，通过标定的质量函数对该分支赋予适当惩罚并调整融合权重，并在 [`nbv.py::score_views`](file:///home/tonywu/evibot/src/agent/nbv.py#L81-L108) 中为背离强光入射方向的侧向候选视点附加光照增益项，引导底盘优先绕行至背光侧复核。注意将图像质量分与独立物理信源严格区分，不把单一图像的派生质量当作独立的第二信源。

#### 8.2.2 报告生成与巡检执行实时性提升（Real-Time Performance）

在初赛已实现的纯 Python 状态机推理、单遍房间拓扑排序巡检（本轮单组串行巡检总耗时 196.72 s）以及本地证据落盘基线上，面向决赛实机进一步将“移动—观测—核验—出报告”串行链路改造为**异步并发流水线**（逐项流式推送与时间收益比例列为决赛拟验证能力）：

| 优化环节 | 初赛当前基线（同步串行） | 决赛升级方案（异步流水线） | 单轮 12 项预计节省耗时 (待测目标) |
|:---|:---|:---|:---:|
| **IoT 遥测采集** | 底盘停稳后串行发起 `query_iot` 阻塞等待（约 `0.8 s/次`） | **机动-感知异步预取（Async IoT Prefetching）**：底盘在前往目标房间行驶途中，后台异步拉取该房间 IoT 遥测并写入带 TTL（`3.0 s`）的本地缓存；L2 核验时优先检查缓存时间戳与有效性，命中且未过期时零等待读取，若缓存过期或失败则回退重新查询或保留 L3 | **`~4.5 s`** |
| **L0 广角初筛** | 必须完全停稳在 `primary_view` 后才触发首帧检测 | **主通道顺路动态预筛（On-the-Fly L0 Pre-screening）**：底盘沿主通道减速接近目标视点（距离 `< 1.8 m`、线速度 `< 0.15 m/s`）时利用 NPU 空闲算力预筛；若连续多帧高置信判定为正常且无遮挡，顺路放行减少急停次数 | **`~15.0 s ~ 22.0 s`** |
| **L1 局部重检** | `observe` 与 `zoom_in` 按需串行加载 | **RK3588 双核 NPU 算子常驻绑定**：Core 0 常驻广角检测，Core 1 常驻局部裁剪分类，利用 DMA-BUF 零拷贝流转，切换延迟降至毫秒级 | **`~1.5 s`** |
| **流式看板推送** | 每完成一项追加写入本地 `.jsonl`，巡检结束后导出汇总 JSON | **双通道增量状态广播**：每完成一个房间的局部巡检或触发 L3 告警，立即通过 WebSocket / MQTT 增量广播子报告与裁剪证据，实现用户端“边走边看、异常秒级告警” | **首条结论交付延迟预期显著降低** |

同时，针对各项升级能力的前置条件与失败处理，团队制定了严谨的验收规范：

| 拟升级能力 | 前置条件 | 建议验收方式与失败处理 |
|:---|:---|:---|
| **RGB-D 几何复核** | 深度标定、量程内有效 ROI、已对齐 RGB/深度 | 分开统计阴影、反光与小障碍案例；无效深度严格保留 Unknown / 未确认 |
| **高光质量降权** | ROI 真实像素采样、质量分到证据映射标定 | 对照比较降权前后误确认与额外 L3 率；不将 RGB 派生质量当作独立信源 |
| **IoT 异步预取** | 设备时间戳校验、TTL、缓存失效与并发控制 | 缓存命中时严格检查新鲜度；失效/超时回退同步查询或保留 L3；记录实际命中率与时延 |
| **在线动态 NBV** | 安全候选生成、代价/信息增益模型及位姿预测 | 保存每轮候选评分、实际选择与执行反馈；无可靠输入时明确降级使用配置视点 |
| **流式报告推送** | 每项本地持久化、发布确认机制、断线恢复 | 测量首条证据及异常告警可见延迟；网络传输失败不影响本地审计落盘 |
| **声明式信源注册** | 有限且可校验的声明式规则、物理单位与标定基准 | 未知或格式错误规则拒绝参与结案，详实记录配置缺失原因并报告 L3 |

#### 8.2.3 场景与硬件可扩展能力提升（Scalability）

在初赛已实现的 `profiles/*.yaml` 硬件解耦与 `checklist_12.yaml` 数据驱动配置基础上，进一步消除新户型部署时的人工坐标标定与新增传感器的代码修改成本：

1. **基于 SLAM 占据栅格地图的拓扑门洞自动提取（Auto-Topological Portal Extraction）**
   - **痛点**：当前更换新比赛场地后，需人工在地图上量取门洞内外两侧的安全过渡点（`_room_transition_waypoints`）以防穿门擦碰。
   - **升级方案**：在 Cartographer / Gmapping 生成 2D 占据栅格地图（Occupancy Grid）后，运行基于**欧氏距离变换（EDT）与 Voronoi 拓扑骨架**的自动分析脚本：自动识别距离变换局部极小值对应的狭窄通道（宽度 `0.7 m ~ 1.2 m` 即为门洞），沿门洞中心线法向两侧各自动外推 `0.45 m` 生成标准过渡路点对，并基于房间连通图利用 TSP 启发式算法自动输出低折返的巡检序列，设计目标是将新场地部署标定时间显著压缩（规划目标至 5 分钟以内）。
2. **以目标为中心的在线圆周 NBV 候选视点生成器（Online Safe-Ring Viewpoint Generator）**
   - **痛点**：当前 `checklist_12.yaml` 中的备选视点 `alt_views` 需人工预先配置坐标，若决赛现场临时移动了椅子或纸箱，预设 `alt_views` 可能恰好被占据。
   - **升级方案**：只需在配置中声明待检目标的 3D 坐标 $(x_t, y_t, z_t)$ 与期望观测距离区间 $[r_{\min}, r_{\max}]$。当触发 L1 抵近复核时，系统围绕 $(x_t, y_t)$ 在半径 $r \in [0.8\text{ m}, 1.4\text{ m}]$ 圆弧上按 $\Delta\phi = 30^\circ$ 自动生成候选视点环，实时查询 ROS 局部代价地图（Local Costmap）剔除处于障碍物膨胀区或视线被遮挡的候选点，再将其余安全视点直接送入现有的 [`nbv.py::score_views`](file:///home/tonywu/evibot/src/agent/nbv.py#L81-L108) 计算信息增益/代价并择优导航。若在线生成失败或无安全候选，稳健回退至配置中的静态视点。
3. **声明式多模态信源注册表（Declarative Sensor Fusion Registry）**
   - **痛点**：若决赛新增传感器品类（如厨房水浸传感器、卧室毫米波跌倒雷达、二氧化碳传感器），当前需在 [`rules.py`](file:///home/tonywu/evibot/src/agent/rules.py) 中编写对应的 `if/elif` 分支。
   - **升级方案**：将传感器判据抽离为声明式配置文件 `data/iot_rules.yaml`，统一定义各传感器的 `metric_name`、安全阈值区间 $[v_{\text{safe\_min}}, v_{\text{safe\_max}}]$、高危阈值 $v_{\text{danger}}$ 以及映射至 [`fusion.py`](file:///home/tonywu/evibot/src/agent/fusion.py) 的 D-S 基本概率分配函数（BPA 映射曲线）。接入全新智能家居设备时，仅需在 YAML 中追加声明即可自动参与多源交叉核验与冲突消解，未通过校验或缺失的规则将被严格拒绝参与结案并记录审计原因。

---

### 8.3 晋级总决赛后 3 周真机落地执行计划

收到主办方寄送的 **Wheeltec S100 (RK3588)** 真机后，团队将以“**每周确保保底基线、按依赖关系递进扩展**”为核心原则，按以下 3 周（21 天）里程碑推进实物落地与现场演示准备：

| 阶段 | 时间周期 | 核心工程任务 | **保底验收里程碑 (必达)** | 递进扩展任务 (按进度推进) |
|:---:|:---:|:---|:---|:---|
| **第一周：驱动打通、接口验收与基线导航** | Day 1 – Day 7 | 1. 开箱实测 S100 底盘尺寸、相机/雷达安装高度，回填 [`profiles/wheeltec_s100.yaml`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml)<br/>2. 跑通 S100 底盘 STM32 串口驱动、TOF 2D 激光雷达建图与 `move_base` 导航<br/>3. 编写 `RealRobotClaw` 适配器并对接真实底盘运动与传感器接口 | **完成接口与驱动验收**：真机可在现场实际场地内通过人工标定路点稳定走完 12 个点位，底层接口字段、异常超时处理通过契约测试验证 | 研发基于 Occupancy Grid 的拓扑门洞自动提取与 Voronoi 骨架分析辅助脚本 |
| **第二周：真实观测闭环、深度点云与多模态接入** | Day 8 – Day 14 | 1. 将视觉检测模型转换为 RK3588 `.rknn` INT8 格式并在 NPU 上完成推理验证<br/>2. 接入 Orbbec Astra RGB-D 深度图与真实 Zigbee/Wi-Fi 传感器（燃气/温感/插座），标定数据时效 TTL 与有效量程<br/>3. 在真实传感器驱动下打通四级证据决策主循环 | **打通真实感知与多模态闭环**：在真实环境下完成全量 12 项巡检主线闭环，重点验证 `B1`（反光灶台+燃气探头）与 `D3`（静止人员+语音交互）实物闭环 | 部署 `dwell_ms` 动态多帧滤波、深度点云平面拟合与异步 IoT 预取流水线 |
| **第三周：重复运行、鲁棒性压测与现场演练** | Day 15 – Day 21 | 1. 开展多轮次全流程重复运行实验，记录导航成功率、工具调用次数与端到端耗时，如遇局部阻挡执行有限重试并由 L3 稳健兜底<br/>2. 针对决赛现场场地尺寸开展快速建图与点位标定实操演练<br/>3. 录制真机一镜到底实测对比视频，准备答辩现场 Live Demo 备选预案 | **达成稳定巡检与演示交付**：实现全流程自主巡检与实时证据 JSONL/看板流式输出，统计并如实报告实际运行轮数、耗时及偶发失败案例 | 验证在线圆周 NBV 视点生成器在临时障碍物场景下的动态避障重观测 |

> [!NOTE]
> **风险控制与兜底机制**：三周开发严格遵循主线优先原则。若第一周自动拓扑模块开发不及预期，立即回退至经过初赛检验的人工标定路网，不阻塞第二周核心感知闭环；若深度点云或动态 NBV 在复杂现场发生退化，系统自动降级使用预设视点与规则级判定，确保现场演示具备确定性的保底完赛能力。

---

## 附录：代码工程目录结构与运行环境说明

### A.1 课题核心摘要

针对传统家庭巡检机器人“固定路线抓拍 + 未报错即默认安全”导致视线遮挡漏检被伪装成正常的核心痛点，本项目提出“把确认作为一等公民”的证据驱动主动巡检系统 **EviBot**。系统构建 **L0 掠过、L1 主动抵近/变焦、L2 多源交叉（IoT 遥测 + 双向语音）、L3 显式未确认** 四级证据链与有界状态机，将评价标准从单一识别率升级为结论可信度与“未确认项显性化率”。通过设计统一 `RobotClaw` 六原语工具层与声明式 `Capability Profile` 硬件能力档案，实现认知决策与底盘硬件解耦，支持从 ROS/Gazebo 三房间物理仿真向轮趣 S100（RK3588）真机平滑迁移，输出全链路可复核的结构化证据清单。

### A.2 仓库目录结构

```text
evibot/
├── data/
│   ├── checklist_12.yaml          # 12 项可验证家庭巡检清单（空间拓扑单向动线 + 备选视点 + 交叉信源）
│   └── ground_truth.yaml          # 仿真评测基准真值定义（含本质不可确认项 D3 标记）
├── profiles/
│   ├── wheeltec_s100.yaml         # 决赛目标真机（轮趣 S100 / RK3588 + Orbbec Astra）硬件能力档案
│   └── turtlebot3_waffle.yaml     # 初赛 Gazebo 仿真代理平台（TurtleBot3 Waffle Pi）硬件能力档案
├── src/
│   ├── agent/
│   │   ├── agent.py               # EvidenceAgent 四级证据寻优有界状态机主循环
│   │   ├── rules.py               # L0-L3 证据充分性判据、多模态安全区间与冲突一票否决规则
│   │   ├── nbv.py                 # Next-Best-View 信息熵、信息增益与差速运动代价评估模块
│   │   └── fusion.py              # 贝叶斯更新与 Dempster-Shafer (D-S) 证据冲突消解模块
│   ├── robotclaw/
│   │   ├── interface.py           # RobotClaw 六大工具原语强类型契约与数据结构定义
│   │   ├── mock_claw.py           # 纯 Python 剧本序列 Mock 适配器与审计日志包装器
│   │   └── sim_claw.py            # ROS 1 Noetic + Gazebo 物理仿真适配器（门洞拓扑路网 + 激光避障）
│   └── sim/
│       ├── run_sim_inspection.py  # Gazebo 仿真巡检一键运行与成对对照实验主入口（含进程互斥锁）
│       ├── launch/                # ROS 仿真启动文件
│       └── worlds/                # Gazebo 三房间家庭环境与实体靶标世界文件 (evibot_house.world)
├── analysis/
│   ├── metrics.py                 # 四大核心指标计算引擎（深入覆盖率、未确认显性化率、过度挂起率、调用次数）
│   ├── analyze_batch.py           # 多轮成对实验统计与自动化对比图表生成脚本
│   └── check_experiments.py       # 实验材料完备性与配对一致性校验工具
├── tests/                         # 全量 217 项自动化测试套件（契约测试、状态机流转、评测回归）
├── results/                       # 仿真原始证据 JSON、审计轨迹与评测分析报告
└── docs/                          # 初赛技术报告（第 1 章 ~ 第 8 章）与配套验证说明
```

### A.3 基础仿真环境与外部组件说明

| 组件类别 | 采用方案与来源说明 | 用途说明 |
|:---|:---|:---|
| **核心决策与评测框架** (`src/`, `analysis/`, `tests/`) | 参赛团队自主研发 | 四级证据状态机、RobotClaw 接口层、仿真拓扑避障与跑批统计 |
| **Gazebo 室内房屋基础结构** (`evibot_house.world`) | 基于 ROS `turtlebot3_simulations` 基础房屋结构扩展搭建 | 在门厅、客厅、卧室、厨房增设入户门缝、走廊障碍箱、燃气灶与卧床人员等 12 项巡检靶标 |
| **仿真移动底盘模型** (`turtlebot3_waffle_pi`) | ROS `turtlebot3_description` 标准差速轮式模型 | 作为初赛物理仿真运动学与激光雷达（`/scan`）、里程计（`/odom`）验证载体 |
| **软件运行环境** | Ubuntu 20.04 + ROS 1 Noetic + Gazebo 11 + Python 3.8 | 支撑纯 Python 契约单测与 Gazebo 三房间物理闭环仿真 |


