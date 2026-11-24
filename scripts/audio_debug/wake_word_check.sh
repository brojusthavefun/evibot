#!/usr/bin/env bash
# Observe the factory local wake event; no cloud client, key or recording upload.
set -eo pipefail
audio_wake_driver_pid=""
audio_wake_listener_pid=""

stop_wake_check() {
    if [[ -n "$audio_wake_listener_pid" ]]; then
        kill -INT "$audio_wake_listener_pid" 2>/dev/null || true
        wait "$audio_wake_listener_pid" 2>/dev/null || true
        audio_wake_listener_pid=""
    fi
    if [[ -n "$audio_wake_driver_pid" ]]; then
        kill -INT "$audio_wake_driver_pid" 2>/dev/null || true
        wait "$audio_wake_driver_pid" 2>/dev/null || true
        audio_wake_driver_pid=""
    fi
}
trap stop_wake_check EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

source /opt/ros/humble/setup.bash
source /home/wheeltec/wheeltec_ros2/install/setup.bash
export ROS_DOMAIN_ID=77
export ROS_LOCALHOST_ONLY=1
for audio_command in fuser timeout ros2 python3; do
    if ! command -v "$audio_command" >/dev/null; then
        printf '缺少命令：%s\n' "$audio_command" >&2
        exit 2
    fi
done
for audio_port in /dev/wheeltec_mic /dev/wheeltec_mic_virtual; do
    if [[ ! -r "$audio_port" || ! -w "$audio_port" ]]; then
        printf '串口不存在或无法读写：%s\n' "$audio_port" >&2
        exit 2
    fi
    if fuser -s "$audio_port"; then
        printf '串口被已有程序占用：%s。请核对之前的麦克风测试节点，再重试。\n' "$audio_port" >&2
        exit 3
    fi
done
mkdir -p "$HOME/evibot/results/audio-day1"
audio_wake_dir="$(mktemp -d "$HOME/evibot/results/audio-day1/wake-$(date +%Y%m%d_%H%M%S)-XXXXXX")"
printf '唤醒检查日志目录：%s\n正在启动独立麦克风节点……\n' "$audio_wake_dir"

timeout --signal=INT --kill-after=5s 100s \
    ros2 run wheeltec_mic_ros2 wheeltec_m2n --ros-args \
        -r __ns:=/audio_probe -r __node:=mic_probe \
        -p usart_port_name:=/dev/wheeltec_mic \
        -p virtual_usart_port_name:=/dev/wheeltec_mic_virtual \
        -p serial_baud_rate:=115200 -p virtual_serial_baud_rate:=115200 \
        -p audio_path:="$audio_wake_dir/" > "$audio_wake_dir/driver.log" 2>&1 &
audio_wake_driver_pid=$!
if ! timeout 20s ros2 service call /audio_probe/get_device_info \
    wheeltec_mic_msg/srv/GetDeviceType '{}' > "$audio_wake_dir/device.log" 2>&1; then
    printf '设备服务未就绪，请把本次 driver.log 和 device.log 发回来。\n' >&2
    exit 2
fi
if ! grep -q 'success=True' "$audio_wake_dir/device.log"; then
    printf '设备信息请求失败，请查看本次 device.log。\n' >&2
    exit 2
fi

timeout --signal=INT --kill-after=3s 60s ros2 topic echo \
    /audio_probe/awake_flag std_msgs/msg/Int8 --once --filter 'm.data == 1' \
    > "$audio_wake_dir/wake.log" 2>&1 &
audio_wake_listener_pid=$!
sleep 3
printf '\n请现在对麦克风说“小微小微”，可以间隔两秒重复几次。\n'
printf '这是出厂日志提示的默认词；若设备已改词，请说它当前的唤醒词。\n'
printf '最多等待约一分钟；本次只检查本地唤醒事件，不调用云端。\n'
if wait "$audio_wake_listener_pid"; then
    audio_wake_status=0
else
    audio_wake_status=$?
fi
audio_wake_listener_pid=""
stop_wake_check

if [[ "$audio_wake_status" -eq 0 ]] && grep -Eq '^data:[[:space:]]*1[[:space:]]*$' "$audio_wake_dir/wake.log"; then
    python3 - "$audio_wake_dir" <<'PY'
import json, sys, time
from pathlib import Path
p = Path(sys.argv[1]) / 'result.json'
with p.open('x', encoding='utf-8') as f:
    json.dump({'schema_version': 'wake-check-v1', 'wake_event_observed': True,
               'topic': '/audio_probe/awake_flag', 'data': 1,
               'cloud_called': False, 'wake_word_changed': False,
               'finished_at': time.time()}, f, ensure_ascii=False, indent=2)
PY
    printf '\n已收到本地唤醒事件：data: 1。下一步可以接“唤醒后录音并问答”。\n'
    printf '结果保存在：%s\n' "$audio_wake_dir"
    exit 0
fi
printf '\n本次未确认本地唤醒事件（监听返回码 %s）。\n' "$audio_wake_status"
printf '请把 %s 中的 driver.log 和 wake.log 发回来；当前没有更改唤醒词。\n' "$audio_wake_dir"
exit 3
