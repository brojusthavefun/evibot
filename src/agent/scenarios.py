"""Deterministic mock scenarios; real inspection checklist is not modified."""

import time

from src.robotclaw.interface import AskHumanResult, DetectionItem, IotResult, ObserveResult, ZoomResult


SCENARIOS = ("l0", "l1", "l2", "l3")


def configure_scenario(claw, name):
    if name not in SCENARIOS:
        raise ValueError("Unknown scenario: " + name)
    item = {"id": "demo_A1_L0", "target_id": "front_door",
            "pose": {"x": 1.0, "y": 0.5, "theta": 0.0},
            "alt_views": [], "cross_sources": [], "min_level": "L0"}
    normal_door = ObserveResult(
        [DetectionItem("door_closed", 0.96, [0.1, 0.1, 0.9, 0.9])],
        {"door_state": "closed_and_locked"}, 0.02)
    if name == "l0":
        claw.preset_observes["front_door"] = normal_door
    elif name == "l1":
        item.update(id="demo_A1_L1", min_level="L1_抵近", alt_views=[
            {"pose": {"x": 1.2, "y": 0.5, "theta": 0.0}, "label": "door_front"}])
        blocked = ObserveResult(normal_door.detections, normal_door.scene_graph, 0.6)
        claw.observe_sequences["front_door"] = [blocked, normal_door]
    elif name == "l2":
        item.update(id="demo_B1_L2", target_id="gas_stove", min_level="L2_交叉",
                    cross_sources=["gas_sensor_kitchen"])
        claw.preset_observes["gas_stove"] = ObserveResult(
            [DetectionItem("suspected_flame", 0.55, [0.4, 0.4, 0.6, 0.6])],
            {"stove": "visible", "light": "strong_glare"}, 0.35)
        claw.preset_zooms["0.40_0.40"] = ZoomResult(
            0.88, [DetectionItem("knob_off", 0.91, [0.4, 0.4, 0.5, 0.5])])
        claw.preset_iots["gas_sensor_kitchen:ppm"] = IotResult(
            "gas_sensor_kitchen", "ppm", 8.0, time.time(), False)
    else:
        item.update(id="demo_D3_L3", target_id="person_sofa", min_level="L3_未确认",
                    cross_sources=["ask_human_voice"], alt_views=[
                        {"pose": {"x": 1.2, "y": 0.5, "theta": 0.0}, "label": "sofa_close"}])
        claw.preset_observes["person_sofa"] = ObserveResult(
            [DetectionItem("person_lying", 0.89, [0.2, 0.3, 0.8, 0.7])],
            {"posture": "motionless_lying"}, 0.1)
        claw.preset_humans["您好，请问身体有不适吗？"] = AskHumanResult(None, 0.0, True, 5.0)
    return item
