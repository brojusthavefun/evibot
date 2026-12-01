"""Offline G3 integration tests for VoiceInquiryAudioBackend, simulated IoT fault injection, and L0/L1/L2 flows."""

from pathlib import Path
import time

import pytest
import yaml

from scripts.verify_ros2_nav2 import build_parser, build_simulated_iot_backend, load_algorithm_config
from src.agent import rules
from src.agent.agent import EvidenceAgent
from src.robotclaw.backends import InMemoryIotBackend, RgbdFrame, VisionOutput
from src.robotclaw.interface import AskHumanResult, DetectionItem, EvidenceLevel, Pose2D
from src.robotclaw.rknn_vision import RknnVisionBackend, build_vision_output
from src.robotclaw.ros2_claw import CACHED_INQUIRY_QUESTION, Ros2RobotClaw, VoiceInquiryAudioBackend
from src.robotclaw.ros2_transport import FakeRos2Transport
from src.robotclaw.voice_inquiry import (
    InspectionVoiceRequest,
    InspectionVoiceResult,
    UnconfiguredVoiceInquiryPort,
)


REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_dorm_item(item_id: str) -> dict:
    items = yaml.safe_load((REPO_ROOT / "data/checklist_dorm.yaml").read_text(encoding="utf-8"))
    return next(item for item in items if item["id"] == item_id)


def _sharp_rgb():
    return [
        [[20, 20, 20], [220, 220, 220], [20, 20, 20], [220, 220, 220]],
        [[220, 220, 220], [20, 20, 20], [220, 220, 220], [20, 20, 20]],
        [[20, 20, 20], [220, 220, 220], [20, 20, 20], [220, 220, 220]],
        [[220, 220, 220], [20, 20, 20], [220, 220, 220], [20, 20, 20]],
    ]


class _FakeVoicePort:
    def __init__(self, handler, *, status_val="idle"):
        self.handler = handler
        self.status_val = status_val
        self.requests: list[InspectionVoiceRequest] = []

    def status(self) -> str:
        return self.status_val

    def inquire(self, request: InspectionVoiceRequest) -> InspectionVoiceResult:
        request.validate()
        self.requests.append(request)
        return self.handler(request)

    def cancel(self, request_id: str) -> bool:
        return False


def test_voice_inquiry_audio_backend_semantics_and_safety_boundaries():
    unconf = VoiceInquiryAudioBackend(UnconfiguredVoiceInquiryPort())
    assert unconf.is_ready() is False

    # 1. "不需要帮助" (declined_help): since 2026-11-30 an awake person who declines help is valid
    #    cross evidence (the T4 hazard is lying unresponsive), so it passes human_normal with the floor confidence.
    port_declined_only = _FakeVoicePort(
        lambda req: InspectionVoiceResult(
            req.request_id, req.item_id, "answered", human_transcript="不需要帮助", help_state="declined_help"
        )
    )
    b_declined = VoiceInquiryAudioBackend(
        port_declined_only,
        item_id_provider=lambda: "T4",
        prompt_override="您好，请问需要帮助吗？请在提示音后回答。",
        min_timeout_s=30.0,
    )
    assert b_declined.speak("请问现场有异常情况吗？") is True
    ans, conf, no_resp, err = b_declined.listen(5.0)
    assert no_resp is False and err is None and ans == "不需要帮助" and conf >= 0.80
    assert rules.human_normal(
        Ros2RobotClaw(transport=FakeRos2Transport(), audio_backend=b_declined).ask_human("test")
    ) is True
    assert rules.human_answer_category(
        Ros2RobotClaw(transport=FakeRos2Transport(), audio_backend=b_declined).ask_human("test")
    ) == "normal"
    assert port_declined_only.requests[0].question == "您好，请问需要帮助吗？请在提示音后回答。"
    assert port_declined_only.requests[0].timeout_s == pytest.approx(30.0)
    assert port_declined_only.requests[0].item_id == "T4"

    # 2. needs_help keeps confidence=0.0 so human_normal is False; it is surfaced as an abnormal clue instead
    port_help = _FakeVoicePort(
        lambda req: InspectionVoiceResult(
            req.request_id, req.item_id, "answered", human_transcript="我需要帮助，我没事", help_state="needs_help"
        )
    )
    b_help = VoiceInquiryAudioBackend(port_help)
    ans, conf, no_resp, err = b_help.listen(10.0)
    assert ans == "我需要帮助，我没事" and conf == 0.0 and no_resp is False and err is None
    help_result = AskHumanResult(answer=ans, confidence=conf, no_response=no_resp, error_message=err)
    # the positive word "我没事" must not rescue an explicit help request
    assert rules.human_normal(help_result) is False
    assert rules.human_reason_code(help_result) == "human_requests_help"

    # 3. uncertain / no_response / busy / error must never confirm normal
    for status, transcript in (
        ("uncertain", "我不太确定"),
        ("no_response", None),
        ("busy", None),
        ("error", None),
    ):
        port = _FakeVoicePort(
            lambda req, st=status, tr=transcript: InspectionVoiceResult(
                req.request_id, req.item_id, st, human_transcript=tr,
                error_code="mic_busy" if st == "error" else None,
            )
        )
        backend = VoiceInquiryAudioBackend(port)
        ans, conf, no_resp, err = backend.listen(5.0)
        assert conf == 0.0
        if status == "uncertain":
            assert no_resp is False and ans == "我不太确定"
        elif status == "no_response":
            assert no_resp is True and err is None
        else:
            assert no_resp is True and err is not None


def test_voice_inquiry_backend_defaults_to_cached_prompt_without_override():
    """Regression for 2026-11-30 run_20261130_131833_58e63f: the demo launcher passes no
    --voice-question, so the agent's default question was dispatched verbatim and the controller
    answered inquiry_question_prompt_unavailable (it only owns one cached prompt)."""
    assert CACHED_INQUIRY_QUESTION == "您好，请问需要帮助吗？"

    # 1. No override: dispatch the cached prompt, keep the agent's wording for audit, pass the answer through.
    port = _FakeVoicePort(
        lambda req: InspectionVoiceResult(
            req.request_id, req.item_id, "answered", human_transcript="不需要", help_state="declined_help"
        )
    )
    backend = VoiceInquiryAudioBackend(port, item_id_provider=lambda: "T4", min_timeout_s=30.0)
    assert backend.speak("请问现场有异常情况吗？") is True
    answer, conf, no_resp, err = backend.listen(5.0)
    assert err is None and no_resp is False and answer == "不需要" and conf >= 0.80
    assert port.requests[0].question == CACHED_INQUIRY_QUESTION
    assert backend.last_inquiry_record["requested_question"] == "请问现场有异常情况吗？"
    assert backend.last_inquiry_record["dispatched_question"] == CACHED_INQUIRY_QUESTION

    # 2. Same behaviour through Ros2RobotClaw.ask_human (the path the agent actually uses).
    port2 = _FakeVoicePort(
        lambda req: InspectionVoiceResult(
            req.request_id, req.item_id, "answered", human_transcript="不需要", help_state="declined_help"
        )
    )
    claw = Ros2RobotClaw(transport=FakeRos2Transport(), audio_backend=VoiceInquiryAudioBackend(port2))
    result = claw.ask_human("请问现场有异常情况吗？", timeout_s=5.0)
    assert result.error_message is None and result.answer == "不需要"
    assert port2.requests[0].question == CACHED_INQUIRY_QUESTION
    assert claw._last_voice_inquiry["requested_question"] == "请问现场有异常情况吗？"
    assert claw._last_voice_inquiry["dispatched_question"] == CACHED_INQUIRY_QUESTION

    # 3. Blank override must never produce an empty question.
    port3 = _FakeVoicePort(lambda req: InspectionVoiceResult(req.request_id, req.item_id, "no_response"))
    backend3 = VoiceInquiryAudioBackend(port3, item_id_provider=lambda: "T4", prompt_override="   ")
    backend3.speak("请问现场有异常情况吗？")
    backend3.listen(5.0)
    assert port3.requests[0].question == CACHED_INQUIRY_QUESTION

    # 4. An explicit override still wins (future cached prompts) and the L3 wording is still audited.
    port4 = _FakeVoicePort(lambda req: InspectionVoiceResult(req.request_id, req.item_id, "no_response"))
    backend4 = VoiceInquiryAudioBackend(port4, item_id_provider=lambda: "D1", prompt_override=" 您好，请问身体有不适吗？ ")
    backend4.speak("您好，请问身体有不适吗？")
    backend4.listen(5.0)
    assert port4.requests[0].question == "您好，请问身体有不适吗？"
    assert backend4.last_inquiry_record["dispatched_question"] == "您好，请问身体有不适吗？"


@pytest.mark.parametrize(
    ("scenario", "expected_level", "expected_stale", "expected_err"),
    [
        ("normal", EvidenceLevel.L2_CROSS, False, None),
        ("abnormal", EvidenceLevel.L3_UNCONFIRMED, False, None),
        ("stale", EvidenceLevel.L3_UNCONFIRMED, True, "iot_reading_stale"),
        ("missing", EvidenceLevel.L3_UNCONFIRMED, True, "iot_reading_missing:iot_smart_plug_power:watt"),
        ("future", EvidenceLevel.L3_UNCONFIRMED, True, "iot_reading_future_timestamp"),
    ],
)
def test_iot_all_five_scenarios_and_simulated_provenance(scenario, expected_level, expected_stale, expected_err):
    now = 2000.0
    iot = build_simulated_iot_backend(scenario, clock_fn=lambda: now)
    assert isinstance(iot, InMemoryIotBackend)
    res = iot.query("iot_smart_plug_power", "watt")
    assert res.stale is expected_stale
    assert res.error_message == expected_err

    algo = load_algorithm_config(REPO_ROOT / "config/s100_plus_algorithm.yaml")
    t3 = _load_dorm_item("T3")
    transport = FakeRos2Transport(
        ready=True,
        initial_pose=Pose2D(t3["pose"]["x"], t3["pose"]["y"], t3["pose"]["theta"]),
        scan_sectors={"front_min_m": 1.5, "left_min_m": 1.2, "right_min_m": 1.2},
        rgbd_frame=RgbdFrame(rgb=_sharp_rgb(), depth=[[1.2, 1.3]], timestamp_s=now, frame_id="camera_color_optical_frame"),
    )
    vision = RknnVisionBackend(
        inference_fn=lambda rgb, depth, target: build_vision_output(
            target, [DetectionItem("power_off", 0.94, [0.2, 0.2, 0.6, 0.6], depth=1.2)], occlusion=0.04, frame_clear=True
        )
    )
    claw = Ros2RobotClaw(
        transport=transport,
        vision_backend=vision,
        iot_backend=iot,
        sleep_fn=lambda _: None,
        clock_fn=lambda: now,
    )
    rec = EvidenceAgent(claw, {"inspection_strategy": "evidence", "algorithm": algo}, [t3]).run()[0]
    assert rec.level == expected_level
    assert rec.details["iot_simulated"] is True
    assert rec.details["iot_queries"][0]["simulated"] is True


def test_offline_g3_l0_l1_fresh_post_move_and_l2_voice_integration(tmp_path):
    now = 3000.0

    def clock() -> float:
        return now

    algo = load_algorithm_config(REPO_ROOT / "config/s100_plus_algorithm.yaml")
    t1 = _load_dorm_item("T1")
    t2 = _load_dorm_item("T2")
    t4 = _load_dorm_item("T4")

    # T2 first pose gives occluded frame (0.45); post-move fresh frame after alt_view move gives clear cup_dry (0.94)
    transport = FakeRos2Transport(
        ready=True,
        initial_pose=Pose2D(0.0, 0.0, 0.0),
        scan_sectors={"front_min_m": 1.8, "left_min_m": 1.5, "right_min_m": 1.5},
        rgbd_frame=RgbdFrame(
            rgb=_sharp_rgb(),
            depth=[[1.2, 1.3]],
            timestamp_s=now,
            frame_id="camera_color_optical_frame",
            depth_timestamp_s=now,
            depth_frame_id="camera_color_optical_frame",
        ),
    )

    def scripted_nav(goal_pose: Pose2D, timeout_s: float) -> bool:
        nonlocal now
        now += 1.0
        transport.pose = goal_pose
        # Supply a post-move RGB-D frame whose timestamp is strictly >= move completion
        transport.rgbd_frame = RgbdFrame(
            rgb=_sharp_rgb(),
            depth=[[0.95, 1.05]],
            timestamp_s=now + 0.1,
            frame_id="camera_color_optical_frame",
            depth_timestamp_s=now + 0.1,
            depth_frame_id="camera_color_optical_frame",
        )
        return True

    transport._nav_fn = scripted_nav

    t2_calls = {"n": 0}

    def fake_vision(rgb, depth, target):
        if target == "floor_obstacles":
            return build_vision_output(target, [], occlusion=0.04, frame_clear=True, clear_confidence=0.90)
        if target == "fallen_cup":
            t2_calls["n"] += 1
            if t2_calls["n"] == 1:
                return build_vision_output(
                    target, [DetectionItem("cup_dry", 0.72, [0.2, 0.2, 0.5, 0.5])], occlusion=0.45, frame_clear=False
                )
            return build_vision_output(
                target, [DetectionItem("cup_dry", 0.94, [0.2, 0.2, 0.5, 0.5], depth=0.95)], occlusion=0.03, frame_clear=True
            )
        if target == "person_lying":
            return build_vision_output(
                target, [DetectionItem("person_lying", 0.95, [0.2, 0.1, 0.8, 0.8], depth=1.5)], occlusion=0.04, frame_clear=True
            )
        return VisionOutput([], {"target": target, "status": "not_detected"}, occlusion=0.5, is_valid=True)

    voice_port = _FakeVoicePort(
        lambda req: InspectionVoiceResult(
            req.request_id,
            req.item_id,
            "answered",
            human_transcript="不用帮忙，我没事，一切正常",
            help_state="declined_help",
        )
    )
    audio = VoiceInquiryAudioBackend(
        voice_port,
        prompt_override="您好，请问需要帮助吗？请在提示音后回答。",
        min_timeout_s=30.0,
    )
    claw = Ros2RobotClaw(
        transport=transport,
        vision_backend=RknnVisionBackend(inference_fn=fake_vision),
        audio_backend=audio,
        capture_dir=tmp_path / "captures",
        evidence_log_path=tmp_path / "evidence.jsonl",
        sleep_fn=lambda _: None,
        clock_fn=clock,
    )

    # T1 -> L0_GLANCE, T2 -> L1_APPROACH via heuristic_pose_cost + fresh post-move capture
    recs_ev = EvidenceAgent(claw, {"inspection_strategy": "evidence", "algorithm": algo}, [t1, t2]).run()
    assert recs_ev[0].level == EvidenceLevel.L0_GLANCE
    assert recs_ev[1].level == EvidenceLevel.L1_APPROACH
    assert recs_ev[1].details["nbv_decisions"][0]["mode"] == "heuristic_pose_cost"
    assert recs_ev[1].details["capture"]["depth_aligned"] is True

    # T4 -> belief_pomdp skips redundant alt_views detour and uses VoiceInquiryAudioBackend -> L2_CROSS
    claw.set_active_item("T4")
    rec_t4 = EvidenceAgent(claw, {"inspection_strategy": "belief_pomdp", "algorithm": algo}, [t4]).run()[0]
    assert rec_t4.level == EvidenceLevel.L2_CROSS
    assert [e["tool"] for e in rec_t4.details["trace"]] == ["move_to", "observe", "ask_human"]
    assert rec_t4.details["voice_inquiry"]["status"] == "answered"
    assert rec_t4.details["voice_inquiry"]["item_id"] == "T4"
    assert rec_t4.details["voice_inquiry"]["inspection_evidence"] is False


def test_verify_ros2_nav2_cli_parses_g3_voice_and_iot_options():
    args = build_parser().parse_args([
        "--mode", "agent",
        "--item-id", "T3",
        "--conf-threshold", "0.45",
        "--voice-port", "local_ipc",
        "--voice-question", "您好，请问需要帮助吗？请在提示音后回答。",
        "--voice-timeout-s", "30",
        "--iot-scenario", "future",
    ])
    assert args.conf_threshold == pytest.approx(0.45)
    assert args.voice_port == "local_ipc"
    assert args.voice_timeout_s == pytest.approx(30.0)
    assert args.iot_scenario == "future"


def test_verify_g3_static_suites_offline(tmp_path):
    from scripts.verify_g3_static import (
        DEFAULT_VOICE_QUESTION,
        build_parser as build_static_parser,
        run_t3_iot_suite,
        run_t4_voice_check,
    )

    static_args = build_static_parser().parse_args(["--mode", "all"])
    assert static_args.voice_question == DEFAULT_VOICE_QUESTION
    assert static_args.voice_timeout_s == pytest.approx(30.0)

    now = 4000.0
    algo = load_algorithm_config(REPO_ROOT / "config/s100_plus_algorithm.yaml")
    transport = FakeRos2Transport(
        ready=True,
        initial_pose=Pose2D(0.0, 0.0, 0.0),
        scan_sectors=None,
        rgbd_frame=RgbdFrame(
            rgb=_sharp_rgb(),
            depth=[[1.1, 1.2], [1.1, 1.2]],
            timestamp_s=now,
            frame_id="camera_color_optical_frame",
            depth_timestamp_s=now,
            depth_frame_id="camera_color_optical_frame",
        ),
    )
    vision = RknnVisionBackend(
        inference_fn=lambda rgb, depth, target: (
            build_vision_output(
                target, [DetectionItem("cup_dry", 0.92, [0.2, 0.2, 0.5, 0.5], depth=1.1)], occlusion=0.04, frame_clear=True
            )
            if target == "fallen_cup"
            else VisionOutput([], {"target": target, "status": "not_detected"}, occlusion=0.5, is_valid=True)
        )
    )
    # 离线单测场景在 Windows 盘路径上无 POSIX 绝对 "/"，用空 scene_provider 或检查 status/error 边界，
    # 真实 POSIX Linux 上 _build_scene 会绑定绝对 /.../rgb.png 与 sha256
    voice_port = _FakeVoicePort(
        lambda req: InspectionVoiceResult(
            req.request_id, req.item_id, "answered", human_transcript="不需要帮助", help_state="declined_help"
        )
    )
    audio = VoiceInquiryAudioBackend(
        voice_port,
        prompt_override=DEFAULT_VOICE_QUESTION,
        min_timeout_s=30.0,
    )
    evidence_log = tmp_path / "g3_static_evidence.jsonl"
    capture_dir = tmp_path / "captures"
    claw = Ros2RobotClaw(
        transport=transport,
        vision_backend=vision,
        audio_backend=audio,
        evidence_log_path=evidence_log,
        capture_dir=capture_dir,
        sleep_fn=lambda _: None,
        clock_fn=lambda: now,
    )
    checks = []
    run_t3_iot_suite(
        claw,
        checklist_path=REPO_ROOT / "data/checklist_dorm.yaml",
        algorithm=algo,
        capture_dir=capture_dir,
        evidence_log=evidence_log,
        checks=checks,
    )
    assert len(checks) == 11
    assert all(c["status"] == "PASS" for c in checks)

    checks_voice = []
    run_t4_voice_check(
        claw,
        checklist_path=REPO_ROOT / "data/checklist_dorm.yaml",
        question=DEFAULT_VOICE_QUESTION,
        timeout_s=30.0,
        checks=checks_voice,
    )
    assert len(checks_voice) == 1
    assert checks_voice[0]["detail"]["status"] == "answered"
    # awake person declining help passes the semantic rule, but the visual side (person not detected)
    # is not ready, so the item still lands on L3 (L2 needs both visual presence and the cross source)
    assert checks_voice[0]["detail"]["rules_human_normal"] is True
    assert checks_voice[0]["detail"]["resulting_level"] == EvidenceLevel.L3_UNCONFIRMED.value


def test_verify_g3_static_agent_mode_zero_motion_and_report_schema(tmp_path):
    from scripts.summarize_evidence_runs import summarize_reports
    from scripts.verify_g3_static import _StaticZeroMotionTransport, build_parser as build_static_parser, run_static_agent

    args = build_static_parser().parse_args(
        ["--mode", "agent", "--item-id", "T1,T2,T4", "--strategy", "belief_pomdp", "--voice-port", "local_ipc"]
    )
    assert args.mode == "agent" and args.item_id == "T1,T2,T4" and args.voice_port == "local_ipc"

    now = 5000.0
    algo = load_algorithm_config(REPO_ROOT / "config/s100_plus_algorithm.yaml")
    raw_transport = FakeRos2Transport(
        ready=True,
        initial_pose=Pose2D(0.0, 0.0, 0.0),
        scan_sectors={"front_min_m": 0.25, "left_min_m": 0.25, "right_min_m": 0.25},
        rgbd_frame=RgbdFrame(
            rgb=_sharp_rgb(),
            depth=[[1.20, 1.20], [1.20, 1.20]],
            timestamp_s=now,
            frame_id="camera_color_optical_frame",
            depth_timestamp_s=now,
            depth_frame_id="camera_color_optical_frame",
        ),
    )

    def _forbid_nav(*_args, **_kwargs):
        raise AssertionError("Static agent mode must never invoke navigate_to_pose")

    def _forbid_vel(*_args, **_kwargs):
        raise AssertionError("Static agent mode must never invoke publish_cmd_vel")

    raw_transport.navigate_to_pose = _forbid_nav
    raw_transport.publish_cmd_vel = _forbid_vel
    transport = _StaticZeroMotionTransport(raw_transport)

    vision = RknnVisionBackend(
        inference_fn=lambda rgb, depth, target: (
            build_vision_output(
                target,
                [DetectionItem("floor_obstacles_clear", 0.93, [0.1, 0.1, 0.9, 0.9], depth=1.2)],
                occlusion=0.04,
                frame_clear=True,
            )
            if target == "floor_obstacles"
            else build_vision_output(
                target,
                [DetectionItem("fallen_cup", 0.68, [0.25, 0.25, 0.65, 0.65], depth=1.0)],
                occlusion=0.05,
                frame_clear=True,
            )
            if target == "fallen_cup"
            else build_vision_output(
                target,
                [DetectionItem("person_lying", 0.91, [0.2, 0.1, 0.8, 0.8], depth=1.4)],
                occlusion=0.04,
                frame_clear=True,
            )
        )
    )
    voice_port = _FakeVoicePort(
        lambda req: InspectionVoiceResult(
            req.request_id, req.item_id, "answered", human_transcript="不需要帮助", help_state="declined_help"
        )
    )
    audio = VoiceInquiryAudioBackend(voice_port, min_timeout_s=30.0, doa_reader=None)
    claw = Ros2RobotClaw(
        transport=transport,
        vision_backend=vision,
        audio_backend=audio,
        evidence_log_path=tmp_path / "static_agent_evidence.jsonl",
        capture_dir=tmp_path / "captures",
        sleep_fn=lambda _: None,
        clock_fn=lambda: now,
    )
    checks = []
    report_path = tmp_path / "report.json"
    report = run_static_agent(
        claw,
        checklist_path=REPO_ROOT / "data/checklist_dorm.yaml",
        algorithm=algo,
        strategy="belief_pomdp",
        item_id="T1,T2,T4",
        iot_scenario="none",
        iot_device_id="iot_smart_plug_power",
        iot_metric="watt",
        iot_value=None,
        voice_port="local_ipc",
        agent_report_json=report_path,
        checks=checks,
        map_path=REPO_ROOT / "maps/dorm_map.yaml",
    )
    assert report_path.is_file()
    by_id = {rec["item_id"]: rec for rec in report["records"]}
    assert by_id["T1"]["level"] == EvidenceLevel.L0_GLANCE.value
    assert by_id["T2"]["level"] == EvidenceLevel.L3_UNCONFIRMED.value
    assert by_id["T2"]["details"]["abnormal_clues"] == ["visual_abnormal_detected"]
    assert by_id["T4"]["level"] == EvidenceLevel.L2_CROSS.value
    assert [c["status"] for c in checks] == ["PASS", "PASS", "PASS"]

    summary = summarize_reports([report_path])
    assert summary["totals"]["total_items"] == 3
    assert summary["totals"]["abnormal_clues_record_count"] == 1

    # Close-up occlusion (< 0.40m) must still observe and yield L3 without being blocked by move_to safety
    raw_transport.rgbd_frame = RgbdFrame(
        rgb=_sharp_rgb(),
        depth=[[0.30, 0.30], [0.30, 0.30]],
        timestamp_s=now + 1.0,
        frame_id="camera_color_optical_frame",
        depth_timestamp_s=now + 1.0,
        depth_frame_id="camera_color_optical_frame",
    )
    occ_report = run_static_agent(
        claw,
        checklist_path=REPO_ROOT / "data/checklist_dorm.yaml",
        algorithm=algo,
        strategy="belief_pomdp",
        item_id="T1",
        iot_scenario="none",
        iot_device_id="iot_smart_plug_power",
        iot_metric="watt",
        iot_value=None,
        voice_port="none",
        agent_report_json=tmp_path / "occ_report.json",
        checks=[],
    )
    assert occ_report["records"][0]["level"] == EvidenceLevel.L3_UNCONFIRMED.value
    assert occ_report["records"][0]["details"]["capture"]["depth_occlusion"] == pytest.approx(1.0)
