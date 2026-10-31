# 多轮实验分析报告

指标由原始记录重新计算，不采用文件内既有汇总值。
mock 为合成验证，offline 为离线推演，unknown 不能认定为仿真实测；运行模式由数据提供者声明。
误差线为所给种子的总体标准差，不是置信区间。

## 75d6307bb846 · ros_gazebo · chapter5-table-v1

配对状态：**paired**；种子：[0]。


| 指标 | 策略 | 均值 | 总体方差 | 有效轮数 |
|---|---|---:|---:|---:|
| inspection_coverage_rate | evidence | 0.583333 | 0 | 1/1 |
| explicit_unconfirmed_rate | evidence | 1 | 0 | 1/1 |
| false_alarm_resolution_rate | evidence | 不可计算 | — | 0/1 |
| avg_tool_calls | evidence | 4.08333 | 0 | 1/1 |
| over_escalation_rate | evidence | 0.363636 | 0 | 1/1 |
| inspection_coverage_rate | fixed_glance | 0 | 0 | 1/1 |
| explicit_unconfirmed_rate | fixed_glance | 1 | 0 | 1/1 |
| false_alarm_resolution_rate | fixed_glance | 不可计算 | — | 0/1 |
| avg_tool_calls | fixed_glance | 1.75 | 0 | 1/1 |
| over_escalation_rate | fixed_glance | 1 | 0 | 1/1 |

### 缺失指标及原因

- 4e3723bb7edd4e558f9a381aa4b43381 / false_alarm_resolution_rate：missing_alarm_outcomes
- cd5f8d56f7c74fa7abec63f3202e2c68 / false_alarm_resolution_rate：missing_alarm_outcomes

### 未确认原因

同一项可能有多个原因，下列计数不互斥。

- `verification_disabled_by_strategy`：9
- `visual_insufficient`：6
- `initial_navigation_failed`：5
- `zoom_insufficient`：3
- `no_normal_visual_evidence`：3
- `approach_unreachable`：2
- `minimum_requires_l3`：2
- `cross_rule_missing:lidar_clearance_scan`：1
- `cross_rule_missing:lidar_scan_low`：1
- `human_unavailable_or_uncertain`：1

![confirmation_rates](75d6307bb846/confirmation_rates.png)

![tool_calls](75d6307bb846/tool_calls.png)

### 原始记录

- 4e3723bb7edd4e558f9a381aa4b43381：/home/tonywu/evibot/results/analysis_review/raw_runs_serial/sim_s0_evidence.json
- cd5f8d56f7c74fa7abec63f3202e2c68：/home/tonywu/evibot/results/analysis_review/raw_runs_serial/sim_s0_fixed_glance.json

