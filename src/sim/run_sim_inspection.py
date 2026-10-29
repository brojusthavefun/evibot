#!/usr/bin/env python3
"""
EviBot 仿真巡检全流程集成脚本 (ROS 1 Noetic 版)
主责：队长
从 checklist_12.yaml 载入 12 条任务，由 EvidenceAgent 驱动 SimRobotClaw 在 Gazebo 三房间中巡检，
实时输出日志并统计初赛四大核心量化指标，保存至 results/。
"""

import os
import sys
import time
import json
import yaml

# 设定项目根目录
WORKSPACE_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, WORKSPACE_ROOT)

from src.robotclaw.sim_claw import SimRobotClaw
from src.agent.agent import EvidenceAgent
from src.robotclaw.interface import EvidenceLevel


def run_simulation_inspection():
    print("=" * 70)
    print("  EviBot 仿真主动巡检任务启动 (ROS 1 Noetic / TurtleBot3 House)")
    print("=" * 70)

    # 1. 载入配置
    checklist_path = os.path.join(WORKSPACE_ROOT, "data", "checklist_12.yaml")
    profile_path = os.path.join(WORKSPACE_ROOT, "profiles", "turtlebot3_waffle.yaml")

    with open(checklist_path, "r", encoding="utf-8") as f:
        checklist = yaml.safe_load(f)

    with open(profile_path, "r", encoding="utf-8") as f:
        profile = yaml.safe_load(f)

    print(f"[*] 成功加载巡检清单: {len(checklist)} 个巡检点位")
    print(f"[*] 硬件能力档案: {profile.get('robot_id')} (移动机构: {profile.get('mobility')})")

    # 2. 实例化仿真工具层与决策智能体
    claw = SimRobotClaw(use_move_base=True)
    agent = EvidenceAgent(claw=claw, profile=profile, checklist=checklist)

    # 3. 执行全流程主动巡检循环
    start_time = time.time()
    print("\n[*] 决策引擎进入主巡检循环...")
    evidence_records = agent.run()
    elapsed_time = time.time() - start_time

    print(f"\n[*] 巡检完成！耗时: {elapsed_time:.2f} 秒，共收集 {len(evidence_records)} 条证据记录\n")

    # 4. 初赛四大核心量化指标计算
    # 指标 1: 巡检覆盖率 = 完成 L1 及以上深入确认的项 / 12
    l1_or_higher_count = sum(1 for e in evidence_records if e.level in [EvidenceLevel.L1_APPROACH, EvidenceLevel.L2_CROSS])
    coverage_rate = l1_or_higher_count / len(checklist)

    # 指标 2: 未确认项显性化率 = 显式标记 L3 的项 / 实际不可确认或冲突项 (核心创新记忆点)
    l3_count = sum(1 for e in evidence_records if e.level == EvidenceLevel.L3_UNCONFIRMED)
    # 在 12 项清单中，D3（老人静止）以及通道严重受阻为本质不可确认项
    actual_unconfirmed_ground_truth = sum(1 for item in checklist if item.get("min_level") == "L3_未确认")
    unconfirmed_rate = l3_count / max(1, actual_unconfirmed_ground_truth)

    # 指标 3: 误报率 (通过 L2 交叉消解为误报的比例)
    l2_count = sum(1 for e in evidence_records if e.level == EvidenceLevel.L2_CROSS)
    false_alarm_resolved_rate = l2_count / max(1, (l1_or_higher_count + l2_count))

    # 指标 4: 平均确认轮次 (调用工具的平均步数)
    total_tool_calls = len(getattr(claw, "emitted_evidences", [])) + l1_or_higher_count + l2_count
    avg_rounds_per_item = total_tool_calls / len(checklist)

    metrics = {
        "timestamp": time.strftime("%Y-%m-%d %H:%M:%S"),
        "total_items": len(checklist),
        "total_time_s": round(elapsed_time, 2),
        "metrics": {
            "inspection_coverage_rate": round(coverage_rate, 4),
            "explicit_unconfirmed_rate": round(unconfirmed_rate, 4),
            "false_alarm_resolved_rate": round(false_alarm_resolved_rate, 4),
            "avg_confirmation_rounds": round(avg_rounds_per_item, 2),
        },
        "records": [
            {
                "item_id": r.item_id,
                "level": r.level.value,
                "confidence": r.confidence,
                "sources": r.sources,
                "reason": r.reason
            } for r in sorted(evidence_records, key=lambda x: x.item_id)
        ]
    }

    # 5. 存储结果至 results/
    results_dir = os.path.join(WORKSPACE_ROOT, "results")
    os.makedirs(results_dir, exist_ok=True)
    metrics_path = os.path.join(results_dir, "metrics.json")
    with open(metrics_path, "w", encoding="utf-8") as f:
        json.dump(metrics, f, indent=2, ensure_ascii=False)

    print("=" * 70)
    print("  初赛四大核心量化指标统计结果 (已同步至 results/metrics.json):")
    print(f"  1. 巡检深入覆盖率 (L1/L2):      {coverage_rate * 100:.1f}%")
    print(f"  2. 未确认项显性化率 (L3 显式):   {unconfirmed_rate * 100:.1f}%  <-- [自建主打指标]")
    print(f"  3. 误报消解率 (L2 多源):       {false_alarm_resolved_rate * 100:.1f}%")
    print(f"  4. 单项平均确认轮次:            {avg_rounds_per_item:.2f} 轮")
    print("=" * 70)

    return metrics


if __name__ == "__main__":
    run_simulation_inspection()
