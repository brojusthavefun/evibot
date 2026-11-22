"""Tests for Wheeltec S100 Plus Capability Profile alignment and safety validation."""

from copy import deepcopy

import pytest

from src.robotclaw.profile_loader import (
    DEFAULT_S100_PLUS_PROFILE,
    extract_safety_limits,
    load_capability_profile,
    validate_capability_profile,
)


def test_s100_plus_profile_matches_hardware_baseline():
    profile = load_capability_profile(DEFAULT_S100_PLUS_PROFILE)
    assert profile["robot_id"] == "wheeltec-s100plus-rk3588"
    assert profile["calibration_status"] == "pending_hardware"
    assert profile["mobility"] == "differential"
    assert profile["pan_tilt"] == "none"
    assert profile["patrol_speed_limit_mps"] == pytest.approx(0.4)
    assert profile["kinematics"]["wheel_base_m"] == pytest.approx(0.23)
    assert profile["kinematics"]["axle_to_front_m"] == pytest.approx(0.07)
    assert profile["kinematics"]["axle_to_rear_m"] == pytest.approx(0.35)
    assert profile["camera"]["model"] == "Orbbec Astra S"
    assert profile["camera"]["min_range_m"] == pytest.approx(0.40)
    assert profile["camera"]["max_range_m"] == pytest.approx(2.00)
    assert profile["camera"]["depth_align_required"] is True
    assert profile["lidar"]["model"] == "N10P"
    assert profile["lidar"]["mount_height_m"] == pytest.approx(0.146)
    assert profile["lidar"]["scan_freq_hz"] == 12
    assert profile["lidar"]["range_m"] == pytest.approx(10.0)
    assert profile["lidar"]["can_detect_3d_obstacles"] is False
    assert profile["audio"]["model"] == "iFlytek M260C"
    assert profile["audio"]["mic_array_elements"] == 6
    assert profile["audio"]["doa_supported"] is True
    assert profile["audio"]["alsa_device"] == "plughw:4,0"
    assert profile["power"]["auto_charge"] is False
    assert profile["compute"]["soc"] == "Rockchip RK3588S"
    assert profile["compute"]["ros_distro"] == "humble"
    assert profile["ros2_topics"]["odom"] == "/odom_combined"
    assert profile["ros2_topics"]["battery_voltage"] == "/PowerVoltage"
    assert profile["calibration_tbd"]


def test_extract_safety_limits_enforces_differential_and_no_pan_tilt():
    profile = load_capability_profile()
    limits = extract_safety_limits(profile)
    assert limits.allow_strafe is False
    assert limits.has_pan_tilt is False
    assert limits.patrol_speed_limit_mps <= 0.4
    assert limits.careful_speed_limit_mps <= 0.25
    assert limits.auto_charge is False
    assert limits.ros2_topics["nav2_action"] == "/navigate_to_pose"


def test_profile_rejects_excessive_patrol_speed_or_strafe_on_differential_base():
    base = load_capability_profile()

    fast_profile = deepcopy(base)
    fast_profile["patrol_speed_limit_mps"] = 1.2
    with pytest.raises(ValueError, match="safety cap"):
        validate_capability_profile(fast_profile)

    strafe_profile = deepcopy(base)
    strafe_profile["kinematics"]["allow_strafe"] = True
    with pytest.raises(ValueError, match="allow_strafe"):
        validate_capability_profile(strafe_profile)


def test_legacy_s100_profile_remains_loadable_and_aligned():
    legacy = load_capability_profile("profiles/wheeltec_s100.yaml")
    assert legacy["robot_id"] == "wheeltec-s100-rk3588"
    assert legacy["camera"]["max_range_m"] == pytest.approx(4.00)
    assert legacy["lidar"]["scan_freq_hz"] == 12
    assert legacy["audio"]["mic_array_elements"] == 6


def test_tb3_waffle_ros2_sim_profile_maps_gazebo_topics():
    sim_profile = load_capability_profile("profiles/tb3_waffle_ros2_sim.yaml")
    limits = extract_safety_limits(sim_profile)
    assert limits.allow_strafe is False
    assert limits.has_pan_tilt is False
    assert limits.ros2_topics["rgb_image"] == "/intel_realsense_r200_depth/image_raw"
    assert limits.ros2_topics["depth_image"] == "/intel_realsense_r200_depth/depth/image_raw"
    assert limits.ros2_topics["amcl_pose"] == "/amcl_pose"
