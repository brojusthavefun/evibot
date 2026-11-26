#!/usr/bin/env bash
# Static, single-photo check. Start and clean up only our camera launch group.
set -eo pipefail
set +m
camera_check_pid=""
stop_camera_check() {
    trap '' INT TERM HUP
    if [[ -n "$camera_check_pid" ]]; then
        kill -INT -- "-$camera_check_pid" 2>/dev/null || true
        for camera_tick in {1..50}; do
            if ! kill -0 -- "-$camera_check_pid" 2>/dev/null; then break; fi
            sleep 0.1
        done
        if kill -0 -- "-$camera_check_pid" 2>/dev/null; then
            kill -TERM -- "-$camera_check_pid" 2>/dev/null || true
            sleep 1
            kill -KILL -- "-$camera_check_pid" 2>/dev/null || true
        fi
        wait "$camera_check_pid" 2>/dev/null || true
    fi
}
trap stop_camera_check EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP
camera_check_tools="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source /opt/ros/humble/setup.bash
source /home/wheeltec/wheeltec_ros2/install/setup.bash
export ROS_DOMAIN_ID=0
export ROS_LOCALHOST_ONLY=1
for camera_command in setsid fuser ros2 python3; do
    command -v "$camera_command" >/dev/null || { printf '缺少命令：%s\n' "$camera_command" >&2; exit 2; }
done
if [[ ! -e /dev/astra_s ]]; then
    printf '未找到已核实的 /dev/astra_s，请检查相机连接。\n' >&2
    exit 2
fi
if fuser -s /dev/astra_s; then
    printf '相机已被其他进程占用，本次不启动或停止已有相机驱动。\n' >&2
    exit 3
fi
python3 -c 'import rclpy, sensor_msgs.msg, cv2, numpy, yaml'
mkdir -p "$HOME/evibot/results/audio-vision"
camera_check_dir="$(mktemp -d "$HOME/evibot/results/audio-vision/camera-check-$(date +%Y%m%d_%H%M%S)-XXXXXX")"
printf '本次目录：%s\n正在临时启动纯相机节点，等待一张新照片。\n' "$camera_check_dir"
setsid ros2 launch "$camera_check_tools/camera_only.launch.py" \
    > "$camera_check_dir/camera.log" 2>&1 &
camera_check_pid=$!
if python3 "$camera_check_tools/camera_snapshot.py" --output-root "$camera_check_dir"; then
    printf '单张拍照完成；正在关闭本次相机进程，后台语音服务继续运行。\n'
else
    camera_check_status=$?
    tail -n 35 "$camera_check_dir/camera.log"
    exit "$camera_check_status"
fi
