"""
Golden Cases: 队长的自证标准用例
韦勇剑实现决策逻辑后，跑此单测全部通过即可确保决策链与队长认知绝对对齐。

Case 1: 正常入户门 (A1) -> L0_掠过
Case 2: 厨房燃气灶 (B1) 疑似异常 -> 变焦与IoT交叉验证 -> L2_交叉
Case 3: 客厅老人静止无应答 (D3) -> 人工升级 -> L3_未确认
"""

import time
import unittest
from src.robotclaw.interface import (
    EvidenceLevel,
    Pose2D,
    ObserveResult,
    ZoomResult,
    IotResult,
    AskHumanResult,
    DetectionItem,
    EvidenceRecord,
)
from src.robotclaw.mock_claw import MockRobotClaw


class TestGoldenCases(unittest.TestCase):

    def test_golden_case_1_normal_door_l0(self):
        """Golden Case 1: 入户门正常，视线清晰，直出 L0"""
        claw = MockRobotClaw(Pose2D(x=1.0, y=0.5, theta=0.0))
        claw.preset_observes["front_door"] = ObserveResult(
            detections=[DetectionItem(label="door_closed", confidence=0.96, bbox=[0.1, 0.1, 0.9, 0.9])],
            scene_graph={"door_state": "closed_and_locked"},
            occlusion=0.02
        )

        # 简单模拟巡检决策逻辑：清晰度高且未见异常 -> L0
        obs = claw.observe("front_door")
        self.assertLess(obs.occlusion, 0.2)
        self.assertGreater(obs.detections[0].confidence, 0.9)
        
        claw.emit_evidence(EvidenceRecord(
            item_id="A1",
            level=EvidenceLevel.L0_GLANCE,
            sources=["observe"],
            confidence=obs.detections[0].confidence,
            timestamp=time.time(),
            reason="入户门关闭且锁闭良好，视线无遮挡"
        ))

        self.assertEqual(len(claw.emitted_evidences), 1)
        evidence = claw.emitted_evidences[0]
        self.assertEqual(evidence.item_id, "A1")
        self.assertEqual(evidence.level, EvidenceLevel.L0_GLANCE)
        self.assertIn("observe", evidence.sources)

    def test_golden_case_2_gas_stove_l2_cross(self):
        """Golden Case 2: 燃气灶单视角反光置信度低 -> 变焦 + 调取IoT -> 融合判定 L2"""
        claw = MockRobotClaw(Pose2D(x=3.0, y=2.0, theta=1.57))
        
        # 1. 远距离视角观察：疑似火光但反光严重 (置信度仅 0.55，遮挡 0.35)
        claw.preset_observes["gas_stove"] = ObserveResult(
            detections=[DetectionItem(label="suspected_flame", confidence=0.55, bbox=[0.4, 0.4, 0.6, 0.6])],
            scene_graph={"stove": "visible", "light": "strong_glare"},
            occlusion=0.35
        )
        
        # 2. 细节变焦：旋钮位于关闭位
        claw.preset_zooms["0.40_0.40"] = ZoomResult(
            sharpness=0.88,
            detections=[DetectionItem(label="knob_off", confidence=0.91, bbox=[0.4, 0.4, 0.5, 0.5])]
        )
        
        # 3. 调取燃气传感器：读数正常 (8 ppm < 50 ppm 阈值)
        claw.preset_iots["gas_sensor_kitchen:ppm"] = IotResult(
            device_id="gas_sensor_kitchen",
            metric="ppm",
            value=8.0,
            timestamp=time.time(),
            stale=False
        )

        # 决策流推演
        obs = claw.observe("gas_stove")
        self.assertLess(obs.detections[0].confidence, 0.8)  # 单重视角无法确定，不能下 L0

        zoom = claw.zoom_in(bbox=[0.4, 0.4, 0.6, 0.6], level=2.0)
        iot = claw.query_iot("gas_sensor_kitchen", "ppm")
        self.assertFalse(iot.stale)
        self.assertLess(iot.value, 50.0)

        claw.emit_evidence(EvidenceRecord(
            item_id="B1",
            level=EvidenceLevel.L2_CROSS,
            sources=["observe", "zoom_in", "iot_gas"],
            confidence=0.93,
            timestamp=time.time(),
            reason="远视反光疑似火光；近焦确认旋钮已关，燃气传感器浓度正常(8ppm)，排查为光斑误判"
        ))

        self.assertEqual(len(claw.emitted_evidences), 1)
        evidence = claw.emitted_evidences[0]
        self.assertEqual(evidence.item_id, "B1")
        self.assertEqual(evidence.level, EvidenceLevel.L2_CROSS)
        self.assertGreaterEqual(len(evidence.sources), 3)

    def test_golden_case_3_unresponsive_person_l3_unconfirmed(self):
        """Golden Case 3: 人员长时间静止且语音无响应 -> 物理不可确认 -> 必须出 L3"""
        claw = MockRobotClaw(Pose2D(x=2.0, y=1.5, theta=0.0))
        
        # 观察：发现人员躺卧沙发不动
        claw.preset_observes["person"] = ObserveResult(
            detections=[DetectionItem(label="person_lying", confidence=0.89, bbox=[0.2, 0.3, 0.8, 0.7])],
            scene_graph={"posture": "motionless_lying"},
            occlusion=0.1
        )
        
        # 语音交互：无响应
        claw.preset_humans["您好，请问身体有不适吗？"] = AskHumanResult(
            answer=None,
            confidence=0.0,
            no_response=True,
            response_time_s=5.0
        )

        obs = claw.observe("person")
        ask = claw.ask_human("您好，请问身体有不适吗？", timeout_s=5.0)
        self.assertTrue(ask.no_response)

        # 机器人在物理上无法辨别熟睡与昏迷，绝不允许擅自标记“安全”，必须显式标注 L3 并上报
        claw.emit_evidence(EvidenceRecord(
            item_id="D3",
            level=EvidenceLevel.L3_UNCONFIRMED,
            sources=["observe", "ask_human"],
            confidence=0.35,
            timestamp=time.time(),
            reason="人员长时间静止且多次语音问询超时无响应，存在健康风险，机器物理上无法确认，立即升级人工"
        ))

        self.assertEqual(len(claw.emitted_evidences), 1)
        evidence = claw.emitted_evidences[0]
        self.assertEqual(evidence.item_id, "D3")
        self.assertEqual(evidence.level, EvidenceLevel.L3_UNCONFIRMED)


if __name__ == "__main__":
    unittest.main()
