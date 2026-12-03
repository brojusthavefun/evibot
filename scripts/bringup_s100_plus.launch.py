#!/usr/bin/env python3
"""EviBot dedicated ROS 2 Humble bringup for Wheeltec S100 Plus (RK3588S).

Keeps factory ~/wheeltec_ros2/src untouched while enforcing:
1. Exact S100_diff_robot.urdf + wheel-axle-centered base_footprint TF;
2. N10P forward orientation (rpy=[0,0,0], overriding URDF pi rotation);
3. Orbbec Astra S depth_align:=true runtime parameter override;
4. EviBot Nav2 config (0.40 m/s cap, S100 asymmetric footprint, no waypoint_cycle).
"""

import os
from pathlib import Path

import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, ExecuteProcess, IncludeLaunchDescription
from launch.conditions import IfCondition
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PythonExpression
from launch_ros.actions import ComposableNodeContainer, Node
from launch_ros.descriptions import ComposableNode


REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_NAV2_PARAMS = str(REPO_ROOT / "config" / "s100_plus_nav2_params.yaml")
DEFAULT_SLAM_FAST_PARAMS = str(REPO_ROOT / "config" / "s100_plus_slam_fast.yaml")
DEFAULT_EKF_PARAMS = str(REPO_ROOT / "config" / "s100_plus_ekf.yaml")
IMU_BIAS_FILTER_SCRIPT = str(REPO_ROOT / "scripts" / "imu_bias_filter.py")
DEPTH_OBSTACLE_SCAN_SCRIPT = str(REPO_ROOT / "scripts" / "depth_obstacle_scan.py")


def _load_astra_aligned_params(astra_dir: str) -> dict:
    params_path = os.path.join(astra_dir, "params", "astra_mini_params.yaml")
    with open(params_path, "r", encoding="utf-8") as fh:
        params = yaml.safe_load(fh)
    # EviBot safety contract: Astra S must align depth to color frame so RGB-D occlusion holds.
    params["depth_align"] = True
    params["enable_ir"] = True
    return params


def generate_launch_description():
    turn_on_dir = get_package_share_directory("turn_on_wheeltec_robot")
    turn_on_launch = os.path.join(turn_on_dir, "launch")
    urdf_dir = get_package_share_directory("wheeltec_robot_urdf")
    lslidar_dir = get_package_share_directory("lslidar_driver")
    astra_dir = get_package_share_directory("astra_camera")
    wheeltec_nav2_dir = get_package_share_directory("wheeltec_nav2")
    slam_toolbox_dir = get_package_share_directory("slam_toolbox")

    s100_urdf = os.path.join(urdf_dir, "urdf", "S100_diff_robot.urdf")
    imu_config = os.path.join(turn_on_dir, "config", "imu.yaml")
    default_map = os.path.join(wheeltec_nav2_dir, "map", "WHEELTEC.yaml")

    carto_slam = LaunchConfiguration("carto_slam")
    launch_lidar = LaunchConfiguration("launch_lidar")
    launch_camera = LaunchConfiguration("launch_camera")
    launch_nav2 = LaunchConfiguration("launch_nav2")
    slam = LaunchConfiguration("slam")
    slam_only = LaunchConfiguration("slam_only")
    slam_params_file = LaunchConfiguration("slam_params_file")
    map_yaml = LaunchConfiguration("map")
    nav2_params = LaunchConfiguration("params_file")

    return LaunchDescription([
        DeclareLaunchArgument("carto_slam", default_value="false"),
        DeclareLaunchArgument("launch_lidar", default_value="true"),
        DeclareLaunchArgument("launch_camera", default_value="true"),
        DeclareLaunchArgument("launch_nav2", default_value="false"),
        DeclareLaunchArgument("slam", default_value="False"),
        DeclareLaunchArgument("slam_only", default_value="false"),
        DeclareLaunchArgument("slam_params_file", default_value=DEFAULT_SLAM_FAST_PARAMS),
        DeclareLaunchArgument("map", default_value=default_map),
        DeclareLaunchArgument("params_file", default_value=DEFAULT_NAV2_PARAMS),

        # 1. Base chassis serial + adaptive ZUPT IMU filter + EKF (/odom -> /odom_combined, /PowerVoltage)
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(turn_on_launch, "base_serial.launch.py")),
        ),
        ExecuteProcess(
            cmd=["python3", IMU_BIAS_FILTER_SCRIPT],
            output="screen",
        ),
        ExecuteProcess(
            cmd=["python3", DEPTH_OBSTACLE_SCAN_SCRIPT],
            output="screen",
        ),
        Node(
            package="robot_localization",
            executable="ekf_node",
            name="ekf_filter_node",
            parameters=[DEFAULT_EKF_PARAMS],
            remappings=[("/odometry/filtered", "odom_combined")],
        ),
        Node(
            package="imu_filter_madgwick",
            executable="imu_filter_madgwick_node",
            parameters=[imu_config],
        ),
        Node(
            package="joint_state_publisher",
            executable="joint_state_publisher",
            name="joint_state_publisher",
        ),
        Node(
            package="robot_state_publisher",
            executable="robot_state_publisher",
            name="robot_state_publisher_s100",
            arguments=[s100_urdf],
        ),

        # 2. Exact S100 Plus axle-centered TF (CAD x_wheel=0.1307, base_to_link z=0.0277)
        #    S100_diff_robot.urdf inherits base_link -> camera_link ([0.16816, 0.00008, 0.18670]),
        #    so base_footprint -> camera_link resolves to [+0.0375, +0.0001, 0.2144].
        Node(
            package="tf2_ros",
            executable="static_transform_publisher",
            name="base_to_link",
            arguments=["-0.1307", "0", "0.0277", "0", "0", "0", "base_footprint", "base_link"],
        ),
        Node(
            package="tf2_ros",
            executable="static_transform_publisher",
            name="base_to_gyro",
            arguments=["0", "0", "0", "0", "0", "0", "base_footprint", "gyro_link"],
        ),
        # N10P frame_id is "laser" with 0 deg forward; URDF's "laser_link" pi rotation is not used.
        Node(
            package="tf2_ros",
            executable="static_transform_publisher",
            name="base_to_laser",
            arguments=["0.0255", "0", "0.1461", "0", "0", "0", "base_footprint", "laser"],
        ),

        # 3. N10P 2D TOF LiDAR
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(os.path.join(lslidar_dir, "launch", "lsn10p_launch.py")),
            condition=IfCondition(launch_lidar),
        ),

        # 4. Orbbec Astra S with depth_align=true (D2C hardware alignment)
        ComposableNodeContainer(
            condition=IfCondition(launch_camera),
            name="astra_camera_container",
            namespace="",
            package="rclcpp_components",
            executable="component_container",
            composable_node_descriptions=[
                ComposableNode(
                    package="astra_camera",
                    plugin="astra_camera::OBCameraNodeFactory",
                    name="camera",
                    namespace="camera",
                    parameters=[_load_astra_aligned_params(astra_dir)],
                ),
            ],
        ),

        # 5. Pure slam_toolbox mapping mode (single /map publisher, avoids Nav2 map_server conflict)
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(
                os.path.join(slam_toolbox_dir, "launch", "online_sync_launch.py")
            ),
            condition=IfCondition(slam_only),
            launch_arguments={
                "slam_params_file": slam_params_file,
                "use_sim_time": "False",
            }.items(),
        ),

        # 6. Optional Nav2 stack (explicitly omits nav2_waypoint_cycle)
        IncludeLaunchDescription(
            PythonLaunchDescriptionSource(
                os.path.join(wheeltec_nav2_dir, "launch", "bringup_launch.py")
            ),
            condition=IfCondition(PythonExpression([
                "'", launch_nav2, "'.lower() == 'true' and '", slam_only, "'.lower() != 'true'"
            ])),
            launch_arguments={
                "map": map_yaml,
                "slam": PythonExpression(["'True' if '", slam, "'.lower() == 'true' else 'False'"]),
                "use_sim_time": "False",
                "params_file": nav2_params,
            }.items(),
        ),
    ])
