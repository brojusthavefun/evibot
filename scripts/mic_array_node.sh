#!/usr/bin/env bash
# Run only the factory microphone node in an isolated diagnostic ROS domain.
set -eo pipefail

audio_repo_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
source /opt/ros/humble/setup.bash
source /home/wheeltec/wheeltec_ros2/install/setup.bash

if ! command -v fuser >/dev/null; then
    printf '缺少 fuser，无法检查串口占用。\n' >&2
    exit 2
fi
for audio_port in /dev/wheeltec_mic /dev/wheeltec_mic_virtual; do
    if [[ ! -r "$audio_port" || ! -w "$audio_port" ]]; then
        printf '串口不存在或当前用户无法读写：%s\n' "$audio_port" >&2
        exit 2
    fi
    if fuser -s "$audio_port"; then
        printf '串口已被占用：%s。请先核对已有麦克风程序。\n' "$audio_port" >&2
        exit 2
    fi
done

mkdir -p "$audio_repo_root/results/audio-day1"
audio_capture_dir="$(mktemp -d "$audio_repo_root/results/audio-day1/m2n-$(date +%Y%m%d_%H%M%S)-XXXXXX")"
printf '原始录音与日志目录：%s\n' "$audio_capture_dir"
printf '仅启动麦克风节点；ROS 域 77，命名空间 /audio_probe。15 分钟后退出。\n'

if ROS_DOMAIN_ID=77 ROS_LOCALHOST_ONLY=1 \
    timeout --signal=INT --kill-after=5s 900s \
    ros2 run wheeltec_mic_ros2 wheeltec_m2n --ros-args \
        -r __ns:=/audio_probe -r __node:=mic_probe \
        -p usart_port_name:=/dev/wheeltec_mic \
        -p virtual_usart_port_name:=/dev/wheeltec_mic_virtual \
        -p serial_baud_rate:=115200 -p virtual_serial_baud_rate:=115200 \
        -p audio_path:="$audio_capture_dir/" \
        2>&1 | tee "$audio_capture_dir/driver.log"; then
    exit 0
else
    audio_node_status=$?
    if [[ "$audio_node_status" -eq 124 ]]; then
        printf '麦克风诊断窗口已到期。\n'
        exit 0
    fi
    exit "$audio_node_status"
fi
