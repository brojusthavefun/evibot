# 第五章对齐：本地验收与待标定输入

状态：仅在 `feat/agent` 修改，未提交、未推送；此前未提交的跑批工具和原始结果均保留。未合并或修改 `main`，未改六工具签名、正式清单、硬件 profile 或仿真适配层。

依据：队长 [第五章算法设计（56cb685）](https://github.com/brojusthavefun/evibot/blob/56cb685/docs/chapter5_algorithm_design.md)。最新远端 main 为 `66ca26e`；本地未直接合并其场景文件，避免覆盖已有开发内容。

## 已落实

| 内容 | 当前行为 |
|---|---|
| L0 | 有效正常观察，遮挡 <0.20，检测置信度 >=0.85，最低等级允许 L0 |
| L1 | 实际换位或变焦证据 >=0.90，不能借用早先高分或绕过最低等级 |
| L2 | 有效正常视觉与第二信源通过业务判据；有校准质量分配时 DS 正常信任度 >=0.92 |
| 共享预算 | 上限 3：初始观察计 1，每次换位尝试计 1（含失败），单独变焦计 1；换位后观察/变焦属于同一次尝试 |
| NBV | 显式预测的熵减除以动作代价；每轮按实际位置重算，已尝试视点移除，不重复循环同一视点 |
| DS | 三个焦元 Normal/Hazard/Unknown；每步先算冲突，k>=0.35 立即 L3，避免全冲突时除零 |
| Bayesian | 提供已验证的二状态更新函数；没有正式先验和似然表，不自动接入实时决策 |
| L3 | 生成结构化人工复核凭证，保留预算、原因和证据步骤；不把不确定性改写为正常 |
| 跑批 | 保留成对 A/B 与 CSV，新增预算、NBV、DS 字段，按算法版本分组 |

145 项测试通过（Python 3.12.14 / pytest 8.4.2），包含第五章新增 32 项测试。数学模块已做 Python 3.8 语法检查，未在 Python 3.8 解释器或 ROS/Gazebo 上运行。

## 运行与查看

```powershell
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe -m src.agent.run --scenario all --summary
.\.venv\Scripts\python.exe -m analysis.run_batch --seeds 0 1 2 --output results/mock_batch/chapter5
.\.venv\Scripts\python.exe -m pytest -q
```

已存在的输出目录拒绝覆盖，重跑请指定新目录。旧版 `results/mock_batch/` 数据仍在，不代表本轮代码结果。

新版产物：`results/mock_batch/chapter5/items.csv`、`metrics.csv`、`summary.json`。`items.csv` 可查看 `budget_used`、`nbv_decisions`、`ds_conflict`、`fused_confidence` 等字段。完整 JSON 内的 `details` 保存 trace、选择评分、每步融合及升级凭证。

四个演示仍分别输出 L0、L1、L2、L3；L2 的 0.94 由显式合成质量分配计算，不是将视觉 0.91 人工加分。这些仅是 mock 与公式测试数据，不是仿真效果或真实概率标定。

## 必须显式提供的配置

调用签名保持 `EvidenceAgent(claw, profile, checklist)`，可选算法配置位于 `profile['algorithm']`：

- `nbv.provenance`：预测模型与代价参数来源。
- `nbv.cost`：alpha、beta、gamma、settle_s，必须有限且非负，实际动作代价必须 >0；不自动填 epsilon。
- `nbv.rounds`：逐轮先验和各视点预测。每轮含二状态 `prior` 和按视点 ID 映射的 `predictions`；每个预测为若干 `{probability, posterior}`。概率归一，预测后验的加权边缘必须与先验一致。下一轮输入缺失时不从检测分数推测先验。
- 视点 ID 使用清单中的 `label`，缺 label 时为 `view_<index>`；同一项不允许重复 ID。同分时保留清单顺序作为确定性平局规则，不新增经验权重。
- `fusion.provenance`、`fusion.independent_sources=true`：校准来源及明确的源独立性假设。
- `fusion.normal_masses`：视觉与实际设备分别对 Normal/Hazard/Unknown 的质量分配，数值需在 [0,1] 且和为 1；仅在实际正常业务判据通过后使用。视觉与变焦视为同一视觉源，不当作两个独立源相乘。

`mock_algorithm_profile()` 和版本 2 mock manifest 提供可运行的**合成测试例子**，不可当作机器人默认校准值。缺 NBV 输入时不擅自按列表选视点；若现有检测框有效且预算允许，仍可执行单一局部变焦并标注为局部变焦，不冒充 NBV。缺融合参数时不能出具 L2，输出 L3 并记录 `fusion_configuration_missing`。

原始信源过期、异常、规则缺失或高质量视觉冲突时仍保守升级，不借助数值融合绕过这些约束。当前只校准了 mock 正常证据的组合路径；真实异常状态到证据质量的映射尚未交付，不能声称已完成真实场景的 DS 标定。

## 文档歧义与本轮选择

- 表格 L1>=0.90、L2>=0.92，与伪代码的 0.88 跳出及统一 +0.05 不一致。本轮采用分级表格，未复制加分公式。
- 伪代码初始观察可直接返回 L1，与“抵近/换角度”的等级语义不一致。本轮只允许初始观察结 L0，L1 必须有实际抵近或变焦。
- 伪代码未完整守住 min_level。本轮保留正式清单约束，尤其 D3 不得被 L1/L2 提前结束。
- 伪代码的 obs.confidence、query_iot(s)、zoom_in(target_id)、IotResult.is_valid 与冻结接口不一致。本轮继续使用检测列表、query_iot(device, metric)、zoom_in(bbox) 及 stale/error_message。
- 总预算为 3，但伪代码成功后 break 前未增加 budget，且没有移除已尝试候选。本轮在执行前扣预算并移除候选，失败也计数，防止额外尝试和重复探索。
- 文档没有给出校准参数或时间预算秒数，本轮未自行补充。DS 的 C 明确记录为 Normal 集合的信任度，不宣称其等于检测置信度或实测危险概率。

以上实现选择与未交付参数需队长复核后才能视为正式第五章算法验收完成。
