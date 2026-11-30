#!/usr/bin/env bash
# EviBot 开机自启：底盘串口 + N10P 雷达 + IMU/EKF + TF + Nav2。
#
# 刻意 launch_camera:=false：Astra S 由语音服务的 camera_only.launch.py 持有
# （`--camera-on-demand --share-camera`），两个 astra 节点会抢 /dev/astra_s。
# 本脚本只起导航栈，不接收任务、不发任何速度指令。
set -eo pipefail

repo="${EVIBOT_REPO:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)}"
# shellcheck source=/dev/null
source /opt/ros/humble/setup.bash
# shellcheck source=/dev/null
source "${EVIBOT_WS_SETUP:-/home/wheeltec/wheeltec_ros2/install/setup.bash}"

cd "$repo"
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-0}"
export ROS_LOCALHOST_ONLY="${ROS_LOCALHOST_ONLY:-1}"

exec ros2 launch scripts/bringup_s100_plus.launch.py \
  launch_camera:=false \
  launch_nav2:=true \
  map:="${EVIBOT_MAP_PATH:-maps/dorm_map.yaml}"
