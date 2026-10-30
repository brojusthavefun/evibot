# 多轮实验分析报告

指标由原始记录重新计算，不采用文件内既有汇总值。
mock 为合成验证，offline 为离线推演，unknown 不能认定为仿真实测；运行模式由数据提供者声明。
误差线为所给种子的总体标准差，不是置信区间。

## fb5e2dc0e0b8 · ros_gazebo · chapter5-table-v1

配对状态：**paired**；种子：[0]。


| 指标 | 策略 | 均值 | 总体方差 | 有效轮数 |
|---|---|---:|---:|---:|
| inspection_coverage_rate | evidence | 0.916667 | 0 | 1/1 |
| explicit_unconfirmed_rate | evidence | 1 | 0 | 1/1 |
| false_alarm_resolution_rate | evidence | 1 | 0 | 1/1 |
| avg_tool_calls | evidence | 5.16667 | 0 | 1/1 |
| over_escalation_rate | evidence | 0 | 0 | 1/1 |
| inspection_coverage_rate | fixed_glance | 0 | 0 | 1/1 |
| explicit_unconfirmed_rate | fixed_glance | 1 | 0 | 1/1 |
| false_alarm_resolution_rate | fixed_glance | 0 | 0 | 1/1 |
| avg_tool_calls | fixed_glance | 2 | 0 | 1/1 |
| over_escalation_rate | fixed_glance | 1 | 0 | 1/1 |

### 缺失指标及原因

无缺失指标。

### 未确认原因

同一项可能有多个原因，下列计数不互斥。

- `verification_disabled_by_strategy`：12
- `visual_insufficient`：4
- `minimum_requires_l3`：2
- `human_unavailable_or_uncertain`：1

![confirmation_rates](fb5e2dc0e0b8/confirmation_rates.png)

![tool_calls](fb5e2dc0e0b8/tool_calls.png)

### 原始记录

- 73fbafc8825e493ba356a7694d41891e：/home/tonywu/evibot/results/analysis_review/raw_runs/sim_s0_evidence.json
- e09c984d07704f5581ab49e139137ba3：/home/tonywu/evibot/results/analysis_review/raw_runs/sim_s0_fixed_glance.json

