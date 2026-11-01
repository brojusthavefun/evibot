# 正式运行结果导出、多轮分析与图表

本工具不依赖 ROS；绘图额外需要 Matplotlib（已在项目 requirements.txt 中声明）。当前只用 mock 验证接入流程，没有替队长执行真实仿真。

## 1. 队长导出一轮完整结果

`analysis.export_run.export_run()` 接受 Agent 已返回的记录，保存完整 `details.trace`，不调用机器人、不改变六工具签名。建议在正式脚本中按以下方式接入；变量由现场提供，不从 mock 例子复制标定值：

```python
from copy import deepcopy
from analysis.export_run import export_run
from analysis.run_batch import revision_metadata
from src.agent.agent import EvidenceAgent

profile_used = deepcopy(profile)
profile_used['inspection_strategy'] = strategy  # fixed_glance 或 evidence
source = revision_metadata()                  # 在运行前记录实际代码
records = EvidenceAgent(claw, profile_used, checklist).run()

export_run(
    output_path, records,
    mode='ros_gazebo' if claw.is_connected else 'offline',
    strategy=strategy,
    seed=seed,
    scenario={
        'checklist': checklist,
        'layout_seed': seed,
        'world_revision': world_revision,      # 实际 world 内容版本/哈希
        'initial_state': initial_state,        # 每轮开始的机器人/场景状态
    },
    profile=profile_used,
    truth=ground_truth,                        # 无独立真值时传 None
    source=source,
    duration_s=elapsed_seconds,                # 无真实计时时不填
)
```

`claw.is_connected` 是现有 SimRobotClaw 的属性，不是新接口要求。若使用其他适配器，按真实运行环境明确填写 mode；不能把离线推演标成仿真实测。`world_revision`、初始状态和真值需要队长采集，导出函数不生成它们。

运行模式支持 `mock`、`ros_gazebo`、`offline`、`unknown`。导出拒绝覆盖已有文件；新增数据统一保存到新的文件名。建议保存到本地忽略目录 `results/analysis_review/raw_runs/`，审核后再决定哪些原始数据应进入仓库，不要直接全量提交自动生成结果。

profile 指纹排除策略选择字段，保留硬件和算法参数；场景指纹覆盖传入场景对象。版本相同但有未提交代码时，额外保存 Python 源码指纹和 dirty 状态。两套策略必须使用相同环境/配置并在每轮前复位，导出工具不能证明物理环境真的已复位。

## 2. 批量分析外部结果

```powershell
.\.venv\Scripts\python.exe -m analysis.analyze_batch results/analysis_review/raw_runs --output results/analysis_review/report_01 --plots
```

输入可为一个或多个 JSON 文件或目录。目录仅扫描当前层，跳过 manifest、summary 等非运行 JSON；不递归把旧版本结果混入。旧版无元数据文件可继续使用 `analysis.analyze_logs` 单轮查看，但不能据此形成可信 A/B 对照。

分析器重新调用 `evaluate_records` 计算指标，不信任输入 JSON 中已有的 metrics 值。检查内容：

- 相同模式、算法版本、配置指纹、代码来源和已知 Python 版本组成独立组，不混合统计。
- 每个种子必须各有 fixed_glance / evidence 一轮，且输入指纹、任务顺序和真值相同。
- 同组重复 seed/strategy 或重复运行 ID 会被拒绝。
- 缺少一侧时为 incomplete，缺少可比来源信息或模式未知时为 unverified；保留单轮统计，但不绘制策略差异。
- 检查只能验证提供的元数据与记录一致，不能代替实际环境复位与传感器校验。

输出目录必须不存在，避免覆盖已有分析。

## 3. 输出文件

| 文件 | 用途 |
|---|---|
| report.md | 指标表、缺失原因、未确认原因、图片及原始文件路径 |
| summary.json | 分组、配对检查、每轮重算结果、均值/总体方差、分析代码来源 |
| metrics.csv | 每轮各指标的分子、分母、值与状态 |
| `<group>/confirmation_rates.png` | L1/L2 覆盖率、额外 L3 比例对照 |
| `<group>/tool_calls.png` | 每项输出前工具调用次数对照 |

点表示各个种子，菱形表示均值，误差线表示总体标准差，不是置信区间；标准差可延伸到比例的 [0,1] 支持区间之外，不截断成别的数值。mock 图显式标为合成验证；缺失指标显示 Unavailable，不画成零。不满足配对要求时图中只显示无法比较的提示。

图表实现采用 Matplotlib 的 [errorbar](https://matplotlib.org/stable/api/_as_gen/matplotlib.pyplot.errorbar.html) 和 [savefig](https://matplotlib.org/stable/api/_as_gen/matplotlib.pyplot.savefig.html)。图中文字使用英文，避免不同机器缺中文字体影响输出。

## 4. 本地演示

```powershell
.\.venv\Scripts\python.exe -m analysis.run_batch --seeds 0 1 2 --output results/mock_batch/day4_inputs
.\.venv\Scripts\python.exe -m analysis.analyze_batch results/mock_batch/day4_inputs --output results/analysis_review/day4 --plots
```

这些目录已用于本地预览，重跑请换新名称。旧 mock 数据缺配置/源码指纹时保留为 unverified，不追填元数据使它看起来可比。

当前缺正式报警标注和完整仿真真值，相应指标仍为 null；当前原始仿真 metrics.json 未被修改。第五章真实标定参数也仍需队长提供。
