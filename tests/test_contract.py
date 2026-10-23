"""
RobotClaw 工具层统一契约测试 (Contract Tests)
主责：韦勇剑编写，队长在 Gazebo 仿真环境原样复用验证
验证所有六个工具的返回字段齐全、数据类型严格合规。
"""

import time
import unittest
from src.robotclaw.interface import (
    RobotClawInterface,
    NavigationMode,
    EvidenceLevel,
    Pose2D,
    MoveResult,
    ObserveResult,
    ZoomResult,
    IotResult,
    AskHumanResult,
    EvidenceRecord,
)
from src.robotclaw.mock_claw import MockRobotClaw


class TestRobotClawContract(unittest.TestCase):

    def setUp(self):
        self.claw: RobotClawInterface = MockRobotClaw(Pose2D(x=0.0, y=0.0, theta=0.0))

    def test_move_to_contract(self):
        """测试 1: move_to 返回字段与类型契约"""
        res = self.claw.move_to(Pose2D(x=1.5, y=-2.0, theta=1.57), mode=NavigationMode.FAST)
        self.assertIsInstance(res, MoveResult)
        self.assertIsInstance(res.reached, bool)
        self.assertIsInstance(res.cost, (int, float))
        self.assertIsInstance(res.final_pose, Pose2D)

    def test_observe_contract(self):
        """测试 2: observe 返回字段与类型契约"""
        res = self.claw.observe("front_door", dwell_ms=300)
        self.assertIsInstance(res, ObserveResult)
        self.assertIsInstance(res.detections, list)
        self.assertIsInstance(res.scene_graph, dict)
        self.assertIsInstance(res.occlusion, (int, float))
        self.assertTrue(0.0 <= res.occlusion <= 1.0)
        self.assertIsInstance(res.is_valid, bool)

    def test_zoom_in_contract(self):
        """测试 3: zoom_in 返回字段与类型契约"""
        res = self.claw.zoom_in(bbox=[0.2, 0.2, 0.6, 0.6], level=2.0)
        self.assertIsInstance(res, ZoomResult)
        self.assertIsInstance(res.sharpness, (int, float))
        self.assertTrue(0.0 <= res.sharpness <= 1.0)
        self.assertIsInstance(res.detections, list)

    def test_query_iot_contract(self):
        """测试 4: query_iot 返回字段与类型契约"""
        res = self.claw.query_iot("gas_sensor", "ppm")
        self.assertIsInstance(res, IotResult)
        self.assertIsInstance(res.device_id, str)
        self.assertIsInstance(res.metric, str)
        self.assertIsInstance(res.timestamp, (int, float))
        self.assertIsInstance(res.stale, bool)

    def test_ask_human_contract(self):
        """测试 5: ask_human 返回字段与类型契约"""
        res = self.claw.ask_human("有人在家吗？", timeout_s=3.0)
        self.assertIsInstance(res, AskHumanResult)
        self.assertIsInstance(res.confidence, (int, float))
        self.assertIsInstance(res.no_response, bool)
        self.assertIsInstance(res.response_time_s, (int, float))

    def test_emit_evidence_contract(self):
        """测试 6: emit_evidence 返回契约与存储检验"""
        rec = EvidenceRecord(
            item_id="A1",
            level=EvidenceLevel.L0_GLANCE,
            sources=["observe"],
            confidence=0.95,
            timestamp=time.time(),
            reason="入户门契约测试记录"
        )
        ok = self.claw.emit_evidence(rec)
        self.assertTrue(ok)
        self.assertEqual(len(getattr(self.claw, "emitted_evidences", [])), 1)


if __name__ == "__main__":
    unittest.main()
