# EviBot Starter Kit — 队员极速上手指南

> 适用于：韦勇剑（逻辑与实验）、杨雨轩（感知呈现与宣传）、队长（架构与仿真集成）

---

## 1. 极速开箱（克隆后 30 秒验证）

```bash
# 1. 进入仓库根目录
cd evibot

# 2. 安装基础运行依赖（仅需纯 Python）
pip install -r requirements.txt

# 3. 运行一键开箱校验脚本
python3 quickstart.py
```
若终端输出 `EviBot Starter Kit 自检成功！` 且 3 个 Golden Cases 均显示 `OK`，则环境验证完毕！

---

## 2. 韦勇剑工作指南（纯 Python 逻辑层）

> **铁律：你的电脑不需要跑 ROS / Gazebo，全程在纯 Python 环境下开发。**

### 你的核心任务
1. **理解契约**：阅读 [`src/robotclaw/interface.py`](file:///home/tonywu/evibot/src/robotclaw/interface.py)（六大工具定义与数据结构）。
2. **研究自证标准**：查看 [`tests/test_golden_cases.py`](file:///home/tonywu/evibot/tests/test_golden_cases.py)，这是队长为你设立的黄金用例。
3. **实现决策引擎**：
   - 在 `src/agent/` 目录下实现 `EvidenceAgent` 主循环：
     - `L0`: 视野清晰、无异常 $\rightarrow$ 标记通过
     - `L1`: 遮挡度高或置信度低 $\rightarrow$ 计算 Next-Best-View (抵近/变焦)
     - `L2`: 视觉冲突 $\rightarrow$ 调取 `query_iot` / `ask_human`
     - `L3`: 冲突无法消解或目标静止无响应 $\rightarrow$ 显式标记 L3 并上报
4. **跑批与指标统计**：
   - 编写批量评估脚本，输出 4 个指标：
     - 巡检覆盖率
     - **未确认项显性化率**（我们的核心创新指标）
     - 误报率
     - 平均确认轮次

运行单元测试命令：
```bash
python3 -m unittest -v tests/test_golden_cases.py
```

---

## 3. 杨雨轩工作指南（感知呈现与宣传物料）

### 你的核心任务
1. **12 条巡检项规范**：详读 [`docs/inspection_items_12.md`](file:///home/tonywu/evibot/docs/inspection_items_12.md)。
2. **三视角对比图库构建**：
   - 针对 5 类重点目标（门、窗、燃气灶、老人、障碍物），收集或生成 3 种视角对比图：
     - 远视掠过视角（模拟传统巡检的“看不清/被遮挡”）
     - 近距抵近视角（变焦或正对视角）
     - 多源交叉状态图（IoT 数值叠加或多传感器融合）
   - 存放在 `data/visual_evidence/` 目录中。
3. **PPT 与视频（初赛核心材料）**：
   - PPT 结构严禁讲“项目排期/分工”，必须是：**前段讲“能力”（6 项能力卡），后段讲“原理”（四级证据链与 NBV 信息增益）**。
   - 视频分镜（90 秒或 3 分钟）：前 20 秒抛出痛点（漏检被伪装成安全），中段展示 EviBot 抵近消除误判，后段展示未确认项 L3 升级。

---

## 4. 队长工作指南（仿真与跨平台集成）

1. **硬件解耦**：
   - 真实设备参数：[`profiles/wheeltec_s100.yaml`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml)
   - 仿真代理参数：[`profiles/turtlebot3_waffle.yaml`](file:///home/tonywu/evibot/profiles/turtlebot3_waffle.yaml)
2. **每日集成**：
   - 每晚 20:00 拉取韦勇剑提交的代码，在 Gazebo 中接入 `sim_claw.py` 跑真实仿真，将结果日志同步至 `results/` 供全队分析。
