"""Tests for Wheeltec S100 Plus Capability Profile alignment and safety validation."""

from copy import deepcopy
from pathlib import Path

import pytest
import yaml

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
    assert profile["kinematics"]["wheel_base_m"] == pytest.approx(0.2302)
    assert profile["kinematics"]["wheel_radius_m"] == pytest.approx(0.065)
    assert profile["kinematics"]["axle_to_front_m"] == pytest.approx(0.0745)
    assert profile["kinematics"]["axle_to_rear_m"] == pytest.approx(0.3425)
    assert profile["camera"]["model"] == "Orbbec Astra S"
    assert profile["camera"]["mount_offset_xy_m"] == pytest.approx([0.0375, 0.0001])
    assert profile["camera"]["mount_height_m"] == pytest.approx(0.2144)
    assert profile["camera"]["min_range_m"] == pytest.approx(0.40)
    assert profile["camera"]["max_range_m"] == pytest.approx(2.00)
    assert profile["camera"]["depth_align_required"] is True
    assert profile["lidar"]["model"] == "N10P"
    assert profile["lidar"]["mount_offset_xy_m"] == pytest.approx([0.0255, 0.0])
    assert profile["lidar"]["mount_height_m"] == pytest.approx(0.1461)
    assert profile["lidar"]["scan_freq_hz"] == 12
    assert profile["lidar"]["range_m"] == pytest.approx(10.0)
    assert profile["lidar"]["can_detect_3d_obstacles"] is False
    assert profile["audio"]["model"] == "iFlytek M260C"
    assert profile["audio"]["mic_array_elements"] == 6
    assert profile["audio"]["doa_supported"] is True
    assert profile["audio"]["alsa_device"] == "plughw:4,0"
    assert profile["power"]["auto_charge"] is False
    assert profile["compute"]["soc"] == "Rockchip RK3588S"
    assert profile["compute"]["rknpu_driver_version"] == "0.9.8"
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


def test_s100_plus_nav2_params_enforce_safety_and_kinematics():
    repo_root = Path(__file__).resolve().parent.parent
    nav2_path = repo_root / "config" / "s100_plus_nav2_params.yaml"
    data = yaml.safe_load(nav2_path.read_text(encoding="utf-8"))

    controller = data["controller_server"]["ros__parameters"]
    assert controller["use_sim_time"] is False
    assert controller["odom_topic"] == "/odom_combined"
    assert controller["goal_checker"]["yaw_goal_tolerance"] <= 0.30

    mppi = controller["FollowPath"]
    assert mppi["motion_model"] == "DiffDrive"
    assert mppi["vx_max"] <= 0.40
    assert mppi["vy_max"] == 0.0
    assert mppi["wz_max"] <= 1.0
    assert mppi["ObstaclesCritic"]["consider_footprint"] is True
    assert 0.18 <= mppi["ObstaclesCritic"]["inflation_radius"] <= 0.26

    local_inf = data["local_costmap"]["local_costmap"]["ros__parameters"]["inflation_layer"]
    global_inf = data["global_costmap"]["global_costmap"]["ros__parameters"]["inflation_layer"]
    assert 0.18 <= local_inf["inflation_radius"] <= 0.26
    assert 0.18 <= global_inf["inflation_radius"] <= 0.26

    footprint = yaml.safe_load(data["local_costmap"]["local_costmap"]["ros__parameters"]["footprint"])
    assert footprint == yaml.safe_load(data["global_costmap"]["global_costmap"]["ros__parameters"]["footprint"])
    xs = [pt[0] for pt in footprint]
    ys = [pt[1] for pt in footprint]
    assert min(xs) <= -0.3425
    assert max(xs) >= 0.0745
    assert max(ys) >= 0.1635

    smoother = data["smoother_server"]["ros__parameters"]
    assert smoother["use_sim_time"] is False

    vel_smoother = data["velocity_smoother"]["ros__parameters"]
    assert vel_smoother["use_sim_time"] is False
    assert vel_smoother["odom_topic"] == "/odom_combined"
    assert vel_smoother["max_velocity"][0] <= 0.40
    assert vel_smoother["max_velocity"][1] == 0.0

    slam_params = data["slam_toolbox"]["ros__parameters"]
    assert slam_params["use_sim_time"] is False
    assert slam_params["odom_frame"] == "odom_combined"
    assert slam_params["map_frame"] == "map"
    assert slam_params["base_frame"] == "base_footprint"

    local_cm = data["local_costmap"]["local_costmap"]["ros__parameters"]
    assert "depth_scan" in local_cm["voxel_layer"]["observation_sources"]
    assert local_cm["voxel_layer"]["depth_scan"]["topic"] == "/depth_scan"
    assert local_cm["voxel_layer"]["depth_scan"]["inf_is_valid"] is True

    global_cm = data["global_costmap"]["global_costmap"]["ros__parameters"]
    assert "depth_obstacle_layer" in global_cm["plugins"]
    assert global_cm["depth_obstacle_layer"]["depth_scan"]["topic"] == "/depth_scan"
    assert global_cm["depth_obstacle_layer"]["depth_scan"]["inf_is_valid"] is True


def test_bringup_launch_script_enforces_s100_tf_and_depth_align():
    repo_root = Path(__file__).resolve().parent.parent
    launch_src = (repo_root / "scripts" / "bringup_s100_plus.launch.py").read_text(encoding="utf-8")
    assert "depth_obstacle_scan.py" in launch_src
    assert "S100_diff_robot.urdf" in launch_src
    assert 'params["depth_align"] = True' in launch_src
    assert 'arguments=["-0.1307", "0", "0.0277", "0", "0", "0", "base_footprint", "base_link"]' in launch_src
    assert 'arguments=["0.0255", "0", "0.1461", "0", "0", "0", "base_footprint", "laser"]' in launch_src
    assert "PythonExpression" in launch_src
    assert "nav2_waypoint_cycle" not in launch_src or "omits nav2_waypoint_cycle" in launch_src
    assert 'package="nav2_waypoint_cycle"' not in launch_src
