# EviBot 巡检实验离线汇总报告

- 汇总运行数：**6**，累计检查项：**30**
- 证据等级分布：`L0=1` / `L1=2` / `L2=0` / `L3=27`
- 异常线索（`abnormal_clues`）：**9** 条记录（共 9 次线索）：`visual_abnormal_detected`×9
- 模拟 IoT 标记（`iot_simulated_count`）：**3**；语音问询（`voice_inquiry_count`）：**3**
- 总耗时 / 单轮均值：473.744 s / 78.957 s

## 一、按策略对比（Strategy Summary）

| 策略 | 运行数 | 总项数 | L0 | L1 | L2 | L3 | `abnormal_clues` 项数 | `iot_simulated_count` | 总耗时 | 均值耗时 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `belief_pomdp` | 3 | 15 | 0 | 2 | 0 | 13 | 7 | 3 | 359.914 s | 119.971 s |
| `fixed_glance` | 3 | 15 | 1 | 0 | 0 | 14 | 2 | 0 | 113.830 s | 37.943 s |

## 二、逐次运行明细（Runs）

| `run_id` | 策略 | 状态 | 耗时 `duration_s` | L0 | L1 | L2 | L3 | `abnormal_clues` | `iot_simulated_count` | `reason_codes` |
| --- | --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |
| `run_20261203_154220_a40281` | `fixed_glance` | `completed` | 38.076 s | 0 | 0 | 0 | 5 | 1 (`visual_abnormal_detected`×1) | 0 | `verification_disabled_by_strategy`×5, `visual_abnormal_detected`×1, `visual_insufficient`×5 |
| `run_20261203_154318_cb6f25` | `belief_pomdp` | `completed` | 121.900 s | 0 | 1 | 0 | 4 | 2 (`visual_abnormal_detected`×2) | 1 | `human_answer_not_calibrated`×1, `pomdp_hazard_or_source_failed`×1, `pomdp_zero_voi_stop`×3, `visual_abnormal_detected`×2, `visual_insufficient`×5, `zoom_insufficient`×1 |
| `run_20261203_154630_44eafb` | `belief_pomdp` | `completed` | 121.400 s | 0 | 0 | 0 | 5 | 3 (`visual_abnormal_detected`×3) | 1 | `approach_unreachable`×1, `human_answer_not_calibrated`×1, `pomdp_hazard_or_source_failed`×2, `pomdp_zero_voi_stop`×3, `visual_abnormal_detected`×3, `visual_insufficient`×5, `zoom_insufficient`×2 |
| `run_20261203_155152_2b35f0` | `fixed_glance` | `completed` | 38.244 s | 1 | 0 | 0 | 4 | 0 (—) | 0 | `verification_disabled_by_strategy`×4, `visual_insufficient`×3 |
| `run_20261203_155308_bb08eb` | `fixed_glance` | `completed` | 37.510 s | 0 | 0 | 0 | 5 | 1 (`visual_abnormal_detected`×1) | 0 | `verification_disabled_by_strategy`×5, `visual_abnormal_detected`×1, `visual_insufficient`×4 |
| `run_20261203_155429_8c34e3` | `belief_pomdp` | `completed` | 116.614 s | 0 | 1 | 0 | 4 | 2 (`visual_abnormal_detected`×2) | 1 | `human_unavailable`×1, `pomdp_hazard_or_source_failed`×2, `pomdp_zero_voi_stop`×2, `visual_abnormal_detected`×2, `visual_insufficient`×5, `zoom_insufficient`×1 |

## 三、逐项策略对比（Per-Item Comparison）

| `item_id` | 策略 | 次数 | L0 | L1 | L2 | L3 | `abnormal_clues` | `iot_simulated` | `reason_codes` |
| --- | --- | ---: | ---: | ---: | ---: | ---: | --- | ---: | --- |
| `T1` | `belief_pomdp` | 3 | 0 | 0 | 0 | 3 | 3 (`visual_abnormal_detected`×3) | 0 | `pomdp_hazard_or_source_failed`×2, `pomdp_zero_voi_stop`×1, `visual_abnormal_detected`×3, `visual_insufficient`×3, `zoom_insufficient`×3 |
| `T1` | `fixed_glance` | 3 | 1 | 0 | 0 | 2 | 2 (`visual_abnormal_detected`×2) | 0 | `verification_disabled_by_strategy`×2, `visual_abnormal_detected`×2, `visual_insufficient`×2 |
| `T2` | `belief_pomdp` | 3 | 0 | 0 | 0 | 3 | 3 (`visual_abnormal_detected`×3) | 0 | `pomdp_zero_voi_stop`×3, `visual_abnormal_detected`×3, `visual_insufficient`×3, `zoom_insufficient`×1 |
| `T2` | `fixed_glance` | 3 | 0 | 0 | 0 | 3 | 0 (—) | 0 | `verification_disabled_by_strategy`×3, `visual_insufficient`×3 |
| `T3` | `belief_pomdp` | 3 | 0 | 0 | 0 | 3 | 0 (—) | 3 | `pomdp_zero_voi_stop`×3, `visual_insufficient`×3 |
| `T3` | `fixed_glance` | 3 | 0 | 0 | 0 | 3 | 0 (—) | 0 | `verification_disabled_by_strategy`×3, `visual_insufficient`×3 |
| `T4` | `belief_pomdp` | 3 | 0 | 0 | 0 | 3 | 0 (—) | 0 | `human_answer_not_calibrated`×2, `human_unavailable`×1, `pomdp_hazard_or_source_failed`×3, `visual_insufficient`×3 |
| `T4` | `fixed_glance` | 3 | 0 | 0 | 0 | 3 | 0 (—) | 0 | `verification_disabled_by_strategy`×3, `visual_insufficient`×3 |
| `T5` | `belief_pomdp` | 3 | 0 | 2 | 0 | 1 | 1 (`visual_abnormal_detected`×1) | 0 | `approach_unreachable`×1, `pomdp_zero_voi_stop`×1, `visual_abnormal_detected`×1, `visual_insufficient`×3 |
| `T5` | `fixed_glance` | 3 | 0 | 0 | 0 | 3 | 0 (—) | 0 | `verification_disabled_by_strategy`×3, `visual_insufficient`×1 |

## 四、`reason_codes` 全局频次

`approach_unreachable`×1, `human_answer_not_calibrated`×2, `human_unavailable`×1, `pomdp_hazard_or_source_failed`×5, `pomdp_zero_voi_stop`×8, `verification_disabled_by_strategy`×14, `visual_abnormal_detected`×9, `visual_insufficient`×27, `zoom_insufficient`×4
