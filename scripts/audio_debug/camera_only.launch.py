"""Standalone Astra RGB-D driver for static audio/vision integration."""

from pathlib import Path

import yaml
from ament_index_python.packages import get_package_share_directory
from launch import LaunchDescription
from launch_ros.actions import ComposableNodeContainer
from launch_ros.descriptions import ComposableNode


def generate_launch_description():
    share = Path(get_package_share_directory("astra_camera"))
    with (share / "params/astra_mini_params.yaml").open(encoding="utf-8") as f:
        params = yaml.safe_load(f)
    if not isinstance(params, dict):
        raise ValueError("astra_camera_parameters_invalid")
    # Same camera component and alignment override as the team's verified bringup.
    params.update(enable_color=True, enable_depth=True, depth_align=True)
    return LaunchDescription([
        ComposableNodeContainer(
            name="evibot_snapshot_camera_container", namespace="",
            package="rclcpp_components", executable="component_container",
            composable_node_descriptions=[ComposableNode(
                package="astra_camera", plugin="astra_camera::OBCameraNodeFactory",
                name="camera", namespace="camera", parameters=[params])],
            output="screen")
    ])
