#!/usr/bin/env python3
"""
EviBot 队员极速开箱脚本 (Starter Kit Quickstart)
一键自检环境、验证接口契约并推演 Golden Case 证据链
"""

import sys
import os
import time
import json
import unittest

# 确保导入路径
WORKSPACE_ROOT = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, WORKSPACE_ROOT)

def print_banner():
    banner = r"""
========================================================================
     ______      _ ____        __ 
    / ____/     (_) __ )____  / /_
   / __/ | | / / / __  / __ \/ __/
  / /___ | |/ / / /_/ / /_/ / /_  
 /_____/ |___/_/_____/\____/\__/  
  EviBot: 证据驱动的家庭主动巡检机器人 (2026 HEC 实物组初赛)
========================================================================
    """
    print(banner)

def check_environment():
    print("[1/4] 检查 Python 运行环境...")
    print(f"  - Python 版本: {sys.version.split()[0]} ({'OK' if sys.version_info >= (3, 8) else '警告: 建议 >= 3.8'})")
    
    # 检查 PyYAML
    try:
        import yaml
        print("  - PyYAML 库: 已安装")
    except ImportError:
        print("  - [提示] 未安装 PyYAML，请运行: pip install pyyaml")

def check_capability_profiles():
    print("\n[2/4] 校验 Capability Profile 硬件抽象文件...")
    import yaml
    s100_plus_path = os.path.join(WORKSPACE_ROOT, "profiles", "wheeltec_s100_plus.yaml")
    s100_path = os.path.join(WORKSPACE_ROOT, "profiles", "wheeltec_s100.yaml")
    waffle_path = os.path.join(WORKSPACE_ROOT, "profiles", "turtlebot3_waffle.yaml")

    for name, path in [
        ("轮趣 S100 Plus (决赛目标真机)", s100_plus_path),
        ("轮趣 S100 (兼容别名档案)", s100_path),
        ("TurtleBot3 Waffle (仿真代理)", waffle_path),
    ]:
        if os.path.exists(path):
            with open(path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f)
                print(f"  - {name}: 加载成功 (robot_id: {data.get('robot_id')}, mobility: {data.get('mobility')})")
        else:
            print(f"  - [错误] 未找到配置文件: {path}")

def run_contract_tests():
    print("\n[3/4] 执行队长 3 条自证 Golden Cases 契约测试...")
    from tests.test_golden_cases import TestGoldenCases
    suite = unittest.TestLoader().loadTestsFromTestCase(TestGoldenCases)
    runner = unittest.TextTestRunner(verbosity=1)
    result = runner.run(suite)
    if result.wasSuccessful():
        print("  - [通过] 接口契约与三级证据流自测全部通过 (3/3)！")
    else:
        print(f"  - [失败] 契约测试未通过: {len(result.failures)} 项失败, {len(result.errors)} 项错误")

def demonstrate_evidence_pipeline():
    print("\n[4/4] 演示主动视点与四级证据链推演 (B1 厨房燃气灶场景)...")
    from src.robotclaw.interface import (
        EvidenceLevel,
        Pose2D,
        ObserveResult,
        ZoomResult,
        IotResult,
        DetectionItem,
        EvidenceRecord,
    )
    from src.robotclaw.mock_claw import MockRobotClaw

    claw = MockRobotClaw(Pose2D(x=3.0, y=2.0, theta=1.57))
    
    # 模拟场景推演
    print("  -> 步骤 1: 机器人掠过厨房 (常规观察 observe)")
    claw.preset_observes["gas_stove"] = ObserveResult(
        detections=[DetectionItem(label="suspected_flame", confidence=0.55, bbox=[0.4, 0.4, 0.6, 0.6])],
        scene_graph={"stove": "visible", "light": "strong_glare"},
        occlusion=0.35
    )
    obs = claw.observe("gas_stove")
    print(f"     [L0判定] 目标遮挡度: {obs.occlusion}, 检测置信度: {obs.detections[0].confidence}")
    print("     [结论] 置信度不足且反光模糊，系统拒绝输出L0(安全)，触发L1主动变焦抵近！")

    print("  -> 步骤 2: 触发局部高分辨率变焦 (zoom_in)")
    claw.preset_zooms["0.40_0.40"] = ZoomResult(
        sharpness=0.88,
        detections=[DetectionItem(label="knob_off", confidence=0.91, bbox=[0.4, 0.4, 0.5, 0.5])]
    )
    zoom = claw.zoom_in(bbox=[0.4, 0.4, 0.6, 0.6], level=2.0)
    print(f"     [L1判定] 旋钮变焦清晰度: {zoom.sharpness}, 旋钮关闭置信度: {zoom.detections[0].confidence}")

    print("  -> 步骤 3: 调取厨房燃气传感器第二信源 (query_iot)")
    claw.preset_iots["gas_sensor_kitchen:ppm"] = IotResult(
        device_id="gas_sensor_kitchen",
        metric="ppm",
        value=8.0,
        timestamp=time.time(),
        stale=False
    )
    iot = claw.query_iot("gas_sensor_kitchen", "ppm")
    print(f"     [L2交叉] 燃气遥测浓度: {iot.value} ppm (正常阈值 < 50 ppm, 过期标记: {iot.stale})")

    # 输出结构化证据链
    record = EvidenceRecord(
        item_id="B1",
        level=EvidenceLevel.L2_CROSS,
        sources=["observe", "zoom_in", "iot_gas"],
        confidence=0.93,
        timestamp=time.time(),
        reason="远视反光疑似火光；近焦确认旋钮已关，燃气传感器浓度正常(8ppm)，排查为金属光斑假警报",
        details={
            "stove_state": "knob_off",
            "gas_ppm": iot.value,
            "raw_occlusion": obs.occlusion
        }
    )
    claw.emit_evidence(record)

    print("\n[系统生成最终高可信证据记录]:")
    print(json.dumps({
        "item_id": record.item_id,
        "level": record.level.value,
        "sources": record.sources,
        "confidence": record.confidence,
        "reason": record.reason,
        "details": record.details
    }, indent=2, ensure_ascii=False))

    print("\n" + "=" * 72)
    print("  EviBot Starter Kit 自检成功！全队请按以下指南并行开展工作：")
    print("  - 韦勇剑: 查看 tests/test_golden_cases.py，在 src/agent/ 编写决策逻辑")
    print("  - 杨雨轩: 查看 docs/inspection_items_12.md，收集 12 类的三视角样例图与视频素材")
    print("  - 队长  : 查看 profiles/ 与 docs/，准备 Gazebo world 导航与集成")
    print("========================================================================\n")

if __name__ == "__main__":
    print_banner()
    check_environment()
    check_capability_profiles()
    run_contract_tests()
    demonstrate_evidence_pipeline()
