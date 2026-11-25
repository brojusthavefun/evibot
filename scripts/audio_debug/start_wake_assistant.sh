#!/usr/bin/env bash
# Bounded audio-only demo. Idle stays local; each wake allows at most one request.
set -eo pipefail
if [[ $# != 0 && $# != 2 ]]; then
    printf '用法：bash start_wake_assistant.sh [已编译 overlay 目录 VAD 资源目录]\n' >&2
    exit 2
fi
audio_chat_overlay="${1:-}"
audio_chat_assets="${2:-}"
audio_chat_package=wheeltec_mic_ros2
audio_chat_vad_args=()
audio_chat_driver_args=()
audio_chat_driver_pid=""
stop_chat_driver() {
    if [[ -n "$audio_chat_driver_pid" ]]; then
        kill -INT "$audio_chat_driver_pid" 2>/dev/null || true
        wait "$audio_chat_driver_pid" 2>/dev/null || true
        audio_chat_driver_pid=""
    fi
}
trap stop_chat_driver EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

audio_debug_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ -n "$audio_chat_overlay" ]]; then
    audio_chat_program="$audio_debug_dir/mic_endpoint_probe.pyz"
    audio_chat_overlay="$(cd -- "$audio_chat_overlay" && pwd -P)"
    audio_chat_assets="$(cd -- "$audio_chat_assets" && pwd -P)"
    audio_chat_runtime="$audio_chat_assets/runtime"
    audio_chat_model="$audio_chat_assets/models/silero_vad.onnx"
    if [[ ! -f "$audio_chat_overlay/source-manifest.json" ||
          ! -f "$audio_chat_overlay/install/evibot_mic_stream/lib/evibot_mic_stream/wheeltec_m2n" ||
          ! -f "$audio_chat_model" || ! -f "$audio_chat_runtime/onnxruntime/__init__.py" ]]; then
        printf '缺少已有的纯麦克风编译产物或 VAD 模型/独立依赖，请核对两个目录。\n' >&2
        exit 2
    fi
    audio_chat_package=evibot_mic_stream
    audio_chat_vad_args=(--vad-model "$audio_chat_model")
    audio_chat_driver_args=(-p publish_audio_chunks:=true)
else
    audio_chat_program="$audio_debug_dir/omni_wake_assistant.pyz"
    if [[ ! -f "$audio_chat_program" ]]; then
        audio_chat_program="$HOME/omni_wake_assistant.pyz"
    fi
fi
if [[ ! -f "$audio_chat_program" ]]; then
    printf '请先把 omni_wake_assistant.pyz 传到 /home/wheeltec/。\n' >&2
    exit 2
fi
if ! python3 "$audio_chat_program" --check-config; then
    printf '请先运行：python3 %q --setup\n' "$audio_chat_program" >&2
    exit 2
fi

source /opt/ros/humble/setup.bash
source /home/wheeltec/wheeltec_ros2/install/setup.bash
if [[ -n "$audio_chat_overlay" ]]; then
    source "$audio_chat_overlay/install/setup.bash"
fi
export ROS_DOMAIN_ID=77
export ROS_LOCALHOST_ONLY=1
for audio_command in fuser timeout ros2 python3 aplay; do
    if ! command -v "$audio_command" >/dev/null; then
        printf '缺少命令：%s\n' "$audio_command" >&2
        exit 2
    fi
done
for audio_port in /dev/wheeltec_mic /dev/wheeltec_mic_virtual; do
    if [[ ! -r "$audio_port" || ! -w "$audio_port" ]]; then
        printf '串口不存在或当前用户无法读写：%s\n' "$audio_port" >&2
        exit 2
    fi
    if fuser -s "$audio_port"; then
        printf '串口被已有程序占用：%s，请先核对之前启动的麦克风测试。\n' "$audio_port" >&2
        exit 3
    fi
done
mkdir -p "$HOME/evibot/results/audio-day1"
audio_chat_dir="$(mktemp -d "$HOME/evibot/results/audio-day1/wake-chat-$(date +%Y%m%d_%H%M%S)-XXXXXX")"
printf '本次唤醒问答目录：%s\n' "$audio_chat_dir"
timeout --signal=INT --kill-after=5s 900s \
    ros2 run "$audio_chat_package" wheeltec_m2n --ros-args \
        -r __ns:=/audio_probe -r __node:=mic_probe \
        -p usart_port_name:=/dev/wheeltec_mic \
        -p virtual_usart_port_name:=/dev/wheeltec_mic_virtual \
        -p serial_baud_rate:=115200 -p virtual_serial_baud_rate:=115200 \
        -p audio_path:="$audio_chat_dir/" \
        "${audio_chat_driver_args[@]}" > "$audio_chat_dir/driver.log" 2>&1 &
audio_chat_driver_pid=$!
sleep 2
audio_chat_ready=false
for audio_chat_attempt in 1 2; do
    audio_chat_device_log="$audio_chat_dir/device-attempt-$audio_chat_attempt.log"
    if timeout 20s ros2 service call /audio_probe/get_device_info \
        wheeltec_mic_msg/srv/GetDeviceType '{}' > "$audio_chat_device_log" 2>&1; then
        if grep -q 'success=True' "$audio_chat_device_log" && grep -q 'version:' "$audio_chat_device_log"; then
            audio_chat_ready=true
        fi
    fi
    cp -- "$audio_chat_device_log" "$audio_chat_dir/device.log"
    if [[ "$audio_chat_ready" == true ]]; then
        break
    fi
    cat "$audio_chat_device_log"
    if [[ "$audio_chat_attempt" == 1 ]]; then sleep 1; fi
done
if [[ "$audio_chat_ready" != true ]]; then
    printf '设备信息请求未成功，请检查本次 driver.log 和 device-attempt-*.log。\n' >&2
    cat "$audio_chat_dir/driver.log"
    exit 2
fi
if [[ -n "$audio_chat_overlay" ]]; then
    printf '\n每次唤醒回答一题；听到提示音后提问，说完后本地 VAD 停录，最长 15 秒。\n'
else
    printf '\n每次唤醒回答一题；听到提示音后提问，录音窗口约 8 秒。\n'
fi
printf '最多 3 轮；每次待机 60 秒未唤醒则退出。可按 Ctrl+C 结束。\n\n'
if [[ -n "$audio_chat_overlay" ]]; then
    env PYTHONPATH="$audio_chat_runtime${PYTHONPATH:+:$PYTHONPATH}" \
        python3 -u "$audio_chat_program" --wake-chat --capture-root "$audio_chat_dir" \
        --max-turns 3 --idle-seconds 60 "${audio_chat_vad_args[@]}" 2>&1 | tee "$audio_chat_dir/chat.log"
else
    python3 -u "$audio_chat_program" --wake-chat --capture-root "$audio_chat_dir" \
        --max-turns 3 --seconds 8 --idle-seconds 60 2>&1 | tee "$audio_chat_dir/chat.log"
fi
