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
