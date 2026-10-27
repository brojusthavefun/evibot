# 纯 Python mock L0-L3：运行与调试

## 环境与运行

代码兼容 Python 3.8+ 语法，实际验证环境为 Python 3.12.14、pytest 8.4.2，未在 Python 3.8 解释器上运行。已有 `.venv` 时无需重复创建；新环境在仓库根目录执行：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

已有 `.venv` 时直接运行：

```powershell
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe -m src.agent.run
.\.venv\Scripts\python.exe -m src.agent.run --scenario all --summary
.\.venv\Scripts\python.exe -m pytest -q
```

Linux/macOS 使用 `.venv/bin/python` 替换上述解释器路径。决策和 mock 场景只依赖标准库；YAML、数据分析等依赖另见 `requirements.txt`。

可指定日志路径：

```powershell
.\.venv\Scripts\python.exe -m src.agent.run --scenario l2 --log results/debug_gas.jsonl
```

`--scenario` 支持 `l0`、`l1`、`l2`、`l3`、`all`，默认 `l0`。日志默认写入 `results/<scenario>_run.jsonl`，UTF-8 编码，追加而非覆盖。

| 场景 | 预期结果 | 主要调用 |
|---|---|---|
| l0 | L0，置信度 0.96 | 移动、观察 |
| l1 | L1，置信度 0.96 | 移动、遮挡观察、换视角、清晰观察 |
| l2 | L2，DS 正常信任度 0.94（合成质量分配） | 移动、反光观察、旋钮变焦、燃气查询 |
| l3 | L3，置信度 0.0 | 移动、人员观察、抵近、变焦失败、问询无应答 |

这些是独立的 `demo_*` 任务，不会修改或替代正式 12 项清单。

当前按第五章表格对齐，规则版本 `chapter5-table-v1`。演示通过 `mock_algorithm_profile()` 显式注入合成 NBV 预测与 DS 质量分配，不代表传感器标定；正式配置缺失时不会复制演示数值。参数、预算及文档歧义见 [chapter5_alignment.md](chapter5_alignment.md)。

## 调试入口

- `src/agent/scenarios.py::configure_scenario`：配置任务和工具返回值。
- `src/agent/agent.py::run`：主循环；`try_approach`、`try_cross`：L1/L2 分支。
- `src/agent/rules.py`：最低等级、质量阈值、目标状态和燃气判据。
- `src/agent/nbv.py`：熵、预测信息增益、动作代价与视点评分。
- `src/agent/fusion.py`：显式似然的贝叶斯更新、DS 组合与冲突阈值。
- `src/agent/agent.py::_call`：记录工具输入、返回值或异常；`_finish`：构造唯一最终记录。
- `src/robotclaw/mock_logging.py::emit_evidence`：序列化并追加日志。

VS Code 安装 Microsoft Python / Python Debugger 扩展并选择 `.venv` 解释器，设置断点后在“运行和调试”选择 `EviBot: mock L0-L3` 或 `EviBot: decision tests`，按 F5。也可在失败时进入命令行调试器：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_flow.py -x --pdb
```

若出现导入错误，检查是否在仓库根目录运行；若输出被拒绝，检查 `emit_evidence()` 的返回值；若日志写入失败，检查目标目录权限。

## mock 剧本与证据日志

原有 `preset_observes`、`preset_moves` 等单次预设仍可用。`observe_sequences`、`move_sequences`、`zoom_sequences`、`iot_sequences`、`human_sequences` 按调用顺序返回列表中的结果，也可放入异常对象模拟超时或故障。序列优先于单次预设；耗尽后返回失败，不回退到“正常”。`reset_sequences()` 可从头回放，不清除已输出记录。

未配置的观察/变焦返回无效，IoT 返回过期，问询返回无应答；未配置的移动仍默认可达。每次工具返回和保存记录均进行数据复制，避免测试数据被后续修改。

每个任务只通过 `emit_evidence()` 输出一条最终记录。`details` 中：

- `trace`：每次工具调用的顺序、时间、参数及返回值或异常。
- `reason_codes`：曾遇到的不足、失败或缺失规则；即使后续补足证据，也保留历史原因。
- `approach_attempts`：换位尝试次数，失败移动也计入上限。
- `budget`：初始观察、换位尝试和独立变焦共用的预算，上限为 3；失败换位也消耗一次。
- `nbv_decisions`：各候选视点的信息增益、代价、效用、选择结果及参数来源。
- `fusion`：原始质量分配、每步冲突因子、归一化组合及正常信任度，或缺参/异常状态。
- `escalation_ticket`：仅 L3，记录人工复核状态、原因、预算和证据步骤引用；只生成记录，不自动向他人发消息。
- `tool_calls`：输出前的工具调用数，不包括最终 `emit_evidence`。
- `observation`：最后一次取得的观察；初始观察和所有历史结果见 `trace`。

`sources` 表示尝试过的证据工具，成功与否以 `trace` 为准。非有限数值在日志中写成字符串（如 `"nan"`），同时判定为无效证据。L3 的置信度为 0，表示没有形成充分结论，不代表风险概率为 0。

## 判据来源与待确认差异

接口仍标记为草案；本阶段未修改接口、正式清单或硬件 profile。

- 遮挡阈值：原骨架说明为 `< 0.20`，实现却只拒绝 `> 0.25`。当前采用与 Golden Case 1 一致的 `< 0.20`，待接口冻结时确认。
- 分级门槛按第五章表格：L0 `>=0.85`，L1 实际抵近/变焦证据 `>=0.90`，L2 校准 DS 正常信任度 `>=0.92`。总探索预算 3，包含初始观察；仍保留最多两次换位。问询质量阈值 `>=0.8` 沿用原骨架，不等于回答语义已可用于结案。
- `normal`/`clear` 按完整状态匹配；支持仿真返回的精确 `<target_id>_normal/clear` 标签，要求场景状态一致。入户门采用 Golden Case 1 的 `door_closed` + `door_state=closed_and_locked`。
- 燃气采用 Golden Case 2 的 `gas_stove`、`knob_off` 和 `0 <= ppm < 50`，检查设备、指标、错误与过期标记。`stale` 的计算由适配层负责，Agent 未自行设定数据时效阈值。
- 变焦要求有效、清晰度在 `(0,1]` 内、检测置信度达标且状态正常；尚无正式标定的清晰度门槛。当前仅做无效/零值检查，该判据待队长确认。
- L2 必须有充分的正常视觉证据，且配置的交叉信源均有明确判据并支持结论。任何未解析信源、无效数据或高质量视觉冲突均保留 L3；低质量远视可由后续清晰视角补足。
- L1 输出实际达标的抵近/变焦检测置信度，不借用早先视角的分数。L2 仅在显式、声明独立的质量分配下进行 DS 组合，取正常集合的信任度；任一步冲突 `k>=0.35` 即 L3。不采用伪代码中的统一 `+0.05`。
- L0/L1/L2 均检查最低等级，D3 最低为 L3，不能由清晰观察或住户回答提前结案。未知或缺失最低等级直接输出 L3。
- **正式 12 项清单没有允许 L0 的项。** Golden Case 1 却演示 A1→L0。为保留正式清单要求，入口使用独立的 `demo_A1_L0` 测试项，不把正式 A1 的 L1 要求改为 L0。

## 验证范围

`pytest` 共 145 项通过，包含既有决策、跑批分析及第五章新增的数学公式、分级门槛、共享预算、NBV 决策、DS 冲突、缺参和跨版本汇总测试。

本阶段只验证 mock 场景和数学输入，不代表正式 12 项完成：门磁、烟感、功率、身份与住户回答语义尚缺完整规则，暂不用于正常结案。真实 NBV 概率模型、代价系数、源间独立性和 DS 质量分配也待队长提供。未进行 ROS/Gazebo 集成，未运行大模型。工具内部超时由适配层负责，Agent 捕获已抛出的异常，但不能中断不返回的同步工具调用。

## Git 协作

只在 `feat/agent` 开发、提交和推送，不直接修改或推送 `main`，不自行合并主线。`.venv`、`.local-backup` 和本地 JSONL 日志不提交。
