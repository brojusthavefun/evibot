import json

import pytest

from src.agent.agent import EvidenceAgent
from src.agent.run import run_l0
from src.robotclaw.interface import (
    DetectionItem, EvidenceLevel, MoveResult, ObserveResult, Pose2D,
)
from src.robotclaw.mock_claw import MockRobotClaw


def item(min_level="L0"):
    return {"id": "demo", "target_id": "front_door", "min_level": min_level,
            "pose": {"x": 0, "y": 0, "theta": 0}, "alt_views": [], "cross_sources": []}


def observation(label="door_closed", confidence=0.96, occlusion=0.02, **kwargs):
    return ObserveResult([DetectionItem(label, confidence, [0.1, 0.1, 0.9, 0.9])],
                         {"door_state": "closed_and_locked"}, occlusion, **kwargs)


def test_actual_agent_l0_saved_with_original_observation(tmp_path):
    path = tmp_path / "nested" / "evidence.jsonl"
    records = run_l0(path)
    assert len(records) == 1
    assert records[0].level == EvidenceLevel.L0_GLANCE
    logged = json.loads(path.read_text(encoding="utf-8"))
    assert logged["level"] == "L0_掠过"
    assert logged["sources"] == ["observe"]
    assert logged["details"]["observation"]["detections"][0]["label"] == "door_closed"
    assert logged["confidence"] == 0.96
    run_l0(path)
    assert len(path.read_text(encoding="utf-8").splitlines()) == 2


@pytest.mark.parametrize("obs", [
    observation(is_valid=False), observation(occlusion=0.20),
    observation(occlusion=-0.1), observation(occlusion=float("nan")),
    observation(confidence=0.849), observation("clear", confidence=0.1),
    observation(confidence=float("nan")), observation(confidence=1.1),
    observation("abnormal"), observation("unclear"), observation("not_normal"),
    ObserveResult([], {}, 0.0),
])
def test_satisfied_rejects_insufficient_evidence(obs):
    assert not EvidenceAgent(MockRobotClaw(), {}, []).satisfied(obs, item())


@pytest.mark.parametrize("level", ["L1", "L2", "L3", "L1_抵近", "L2_交叉", "L3_未确认", None, "unknown"])
def test_minimum_level_cannot_be_bypassed(level):
    assert not EvidenceAgent(MockRobotClaw(), {}, []).satisfied(observation(), item(level))


def test_documented_quality_boundary():
    agent = EvidenceAgent(MockRobotClaw(), {}, [])
    assert agent.satisfied(observation("normal", confidence=0.85, occlusion=0.199), item())
    assert agent.satisfied(observation(), item(EvidenceLevel.L0_GLANCE))


def test_failed_navigation_never_uses_clear_observation():
    claw = MockRobotClaw()
    claw.preset_moves["0.00,0.00"] = MoveResult(False, 0.0, Pose2D(0, 0, 0))
    claw.preset_observes["front_door"] = observation()
    records = EvidenceAgent(claw, {}, [item()]).run()
    assert records[0].level == EvidenceLevel.L3_UNCONFIRMED
    assert not any(call["tool"] == "observe" for call in claw.call_history)


def test_run_returns_current_records_without_mock_storage_dependency():
    class Adapter(MockRobotClaw):
        def emit_evidence(self, evidence):
            return True
    claw = Adapter()
    claw.preset_observes["front_door"] = observation()
    agent = EvidenceAgent(claw, {}, [item()])
    assert len(agent.run()) == len(agent.run()) == 1
    assert claw.emitted_evidences == []


def test_output_rejection_is_reported():
    class RejectingAdapter(MockRobotClaw):
        def emit_evidence(self, evidence):
            return False
    claw = RejectingAdapter()
    claw.preset_observes["front_door"] = observation()
    with pytest.raises(RuntimeError, match="rejected"):
        EvidenceAgent(claw, {}, [item()]).run()
