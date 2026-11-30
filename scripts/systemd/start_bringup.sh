#!/usr/bin/env bash
# EviBot 开机自启：底盘串口 + N10P 雷达 + IMU/EKF + TF + Nav2。
#
# 刻意 launch_camera:=false：Astra S 由语音服务的 camera_only.launch.py 持有
# （`--camera-on-demand --share-camera`），两个 astra 节点会抢 /dev/astra_s。
# 本脚本只起导航栈，不接收任务、不发任何速度指令。
set -eo pipefail

repo="${EVIBOT_REPO:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)}"

# 防重复：evibot-demo 的 Wants= 会把本单元拉起来。若现场已有手动栈在跑
# （tmux evi_ros 等），两套 bringup 会各起一个底盘串口读者和一份 /cmd_vel 发布者。
# 这里直接退出 0（视为"已满足"），让 demo 单元连上现有那套，而不是再造一套。
if pgrep -f "bringup_s100_plus.launch.py" >/dev/null 2>&1; then
    printf '已有 bringup 在运行，跳过本单元以免双份 /cmd_vel 与底盘串口争用。\n' >&2
    printf '需要单元接管请先停手动栈：tmux kill-session -t evi_ros\n' >&2
    exit 0
fi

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
