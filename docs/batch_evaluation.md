# 策略跑批与指标分析

本工具用于验证实验流程。默认数据为合成 mock，不是 Gazebo、实机或正式 12 项任务的实验结果。无需新增依赖。

## 两套策略

同一个 `EvidenceAgent` 通过 `profile['inspection_strategy']` 切换：

- `fixed_glance`：按清单顺序移动、观察一次；不抵近、变焦或查询其他信源。证据不满足最低等级时输出 L3。
- `evidence`：现有 L0-L3 主动取证流程，默认策略。

两者采用相同最低等级和判定规则。固定观察策略也显式保留未确认项，因此不能预设它在“未确认项显性化率”上一定更差。

## 执行 mock 跑批

在仓库根目录运行：

```powershell
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe -m analysis.run_batch --seeds 0 1 2 --output results/mock_batch
```

默认生成 3 个种子 × 2 套策略 × 12 条合成任务，共 72 条记录。每轮为四种已验证场景各重复三次，输入变化包括遮挡率、置信度、备用视角能否补足证据和 IoT 是否过期；这些是测试输入，不是新算法阈值或真实家具布局。

同种子生成同一清单，两个策略分别使用独立 mock 实例，避免互相消耗响应序列。每个任务独立执行，未模拟跨任务导航轨迹或耗时。不同轮次的实际记录时间戳会变化，输入、输出等级和指标可以复现。

第五章对齐后 manifest 为版本 2，包含每个任务的显式合成算法参数，输入指纹也覆盖这些参数。旧版 manifest 不会被新版算法静默重放；旧结果保留供查阅，不与新规则结果混合求均值。当前规则版本 `chapter5-table-v1`，参数来源与歧义处理见 [chapter5_alignment.md](chapter5_alignment.md)。

输出目录已存在时拒绝覆盖，重跑请指定新目录，例如 `results/mock_batch/repeat_1`。

| 文件 | 内容 |
|---|---|
| `scenario_<seed>.json` | 合成输入、种子和独立真值标签 |
| `mock_s<seed>_<strategy>.json` | 原始证据、完整调用过程、指标、输入指纹和代码版本 |
| `items.csv` | 每条任务的等级、置信度、工具次数及原因 |
| `metrics.csv` | 每次运行各指标的值、分子、分母和缺失状态 |
| `summary.json` | 各策略跨种子的均值、总体方差、标准差和有效轮数 |

CSV 使用 UTF-8 BOM，便于 Excel 打开。`results/mock_batch/` 中的生成结果已忽略，不随代码自动提交。`source_dirty=true` 表示数据由含未提交修改的代码产生，不能只凭 HEAD 提交号复现。

逐项 CSV 另含算法版本、已用/总预算、NBV 候选评分和选择、DS 冲突因子及融合结果。不同算法版本分组汇总，防止阈值变更前后的数字混用。

## 指标定义

| 指标 | 计算方法与要求 |
|---|---|
| `inspection_coverage_rate` | L1/L2 结案数 ÷ 总任务数；L0/L3 不计入 |
| `explicit_unconfirmed_rate` | 真值要求未确认、且实际输出 L3 的项数 ÷ 真值要求未确认的项数 |
| `false_alarm_resolution_rate` | 明确记录为“已消解误报”的原始报警数 ÷ 原始报警总数，沿用任务说明中的口径 |
| `avg_tool_calls` | 从完整 trace 统计输出前的实际调用次数 ÷ 总任务数；不含最终 emit_evidence |
| `over_escalation_rate` | 真值本可确认、却输出 L3 的项数 ÷ 真值本可确认的项数，作为补充指标 |

这里的误报消解比例不是分类器常用的 FP/(FP+TN)，二者不能混用。L2 等级本身不代表曾经报警，也不代表已经消解误报。

mock 真值 `requires_unconfirmed` 来自剧本：例如备用视角仍被遮挡、IoT 过期或人员无法确认；不从 Agent 输出反推。这是给定剧本内的可确认性标注，不是现场危险状态或感知真值。

缺少真值、报警标注或工具 trace 时，相应指标为 `null` 并附原因；分母为零时也为 `null`。不把缺失值补成 0，不用证据条数估算调用次数。汇总若有缺失轮次，该指标的均值/方差留空，同时保留有效轮数。方差采用各种子结果的总体方差，未计算置信区间。

## 分析已有日志

支持单轮证据 JSONL、证据记录列表，或带 `records` 的 JSON（含旧版 `results/metrics.json`）：

```powershell
.\.venv\Scripts\python.exe -m analysis.analyze_logs results/metrics.json
.\.venv\Scripts\python.exe -m analysis.analyze_logs results/mock_batch/mock_s0_evidence.json
```

旧指标会重新计算，但原文件不改动。没有运行模式标记时报告 `mode=unknown`，不能因为文件名含 metrics 就认定为仿真实测。重复追加多轮的 JSONL 需先按轮次拆分，重复任务 ID 会被拒绝。

可用 `--truth truth.json` 传入独立真值。文件以任务 ID 为键，并必须与记录完全对应：

```json
{
  "A1": {"requires_unconfirmed": false, "initial_alarm": false},
  "D3": {"requires_unconfirmed": true, "initial_alarm": true}
}
```

误报消解还要求原始报警对应的证据记录有明确的布尔字段 `resolved_as_false_alarm`；当前 mock 未提供报警标注，所以该指标留空。

## 队长后续接入

仿真侧可设置 `profile['inspection_strategy']` 后仍使用原 `EvidenceAgent(claw, profile, checklist).run()`。请保存 `asdict(record)` 的完整内容，包含 `details.trace`，并标注策略、种子、代码版本及实际运行模式。使用相同场景分别执行两套策略；物理环境需在每轮前重置，mock 跑批不能代替这一步。

当前未修改队长的仿真脚本或原始结果。第五章公式已接入，真实概率预测、代价系数、质量分配、正式真值和报警标注仍需队长提供；不要把 mock 合成模型复制为真实标定。
