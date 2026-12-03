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
