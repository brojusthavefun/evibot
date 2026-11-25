#!/usr/bin/env bash
# Build or reuse a separate mic-only overlay, then make one local endpoint capture.
set -eo pipefail
if [[ $# -gt 1 || "${1:-}" == --help ]]; then
    printf '用法：bash start_endpoint_check.sh [已编译的独立 overlay 目录]\n'
    exit 0
fi
audio_endpoint_reuse="${1:-}"
audio_endpoint_driver_pid=""
stop_endpoint_driver() {
    if [[ -n "$audio_endpoint_driver_pid" ]]; then
        kill -INT "$audio_endpoint_driver_pid" 2>/dev/null || true
        wait "$audio_endpoint_driver_pid" 2>/dev/null || true
        audio_endpoint_driver_pid=""
    fi
}
trap stop_endpoint_driver EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

audio_endpoint_tools="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
audio_endpoint_program="$audio_endpoint_tools/mic_endpoint_probe.pyz"
audio_endpoint_model="$audio_endpoint_tools/models/silero_vad.onnx"
audio_endpoint_runtime="$audio_endpoint_tools/runtime"
audio_endpoint_client_args=()
if [[ -f "$audio_endpoint_model" ]]; then
    if [[ ! -f "$audio_endpoint_runtime/onnxruntime/__init__.py" ]]; then
        printf '请先运行同目录中的 setup_local_vad.sh 安装独立本地 VAD 依赖。\n' >&2
        exit 2
    fi
    audio_endpoint_client_args+=(--vad-model "$audio_endpoint_model")
    printf '本次使用本地 Silero 语音检测。\n'
else
    printf '本次使用能量门限基线；它可能将背景噪声判为有声。\n'
fi
if [[ ! -f "$audio_endpoint_program" ]]; then
    printf '请将 mic_endpoint_probe.pyz 与本脚本放在同一文件夹。\n' >&2
    exit 2
fi
source /opt/ros/humble/setup.bash
source /home/wheeltec/wheeltec_ros2/install/setup.bash
export ROS_DOMAIN_ID=77
export ROS_LOCALHOST_ONLY=1
for audio_command in fuser timeout ros2 colcon python3 aplay; do
    if ! command -v "$audio_command" >/dev/null; then
        printf '缺少命令：%s\n' "$audio_command" >&2
        exit 2
    fi
done
for audio_port in /dev/wheeltec_mic /dev/wheeltec_mic_virtual; do
    if [[ ! -r "$audio_port" || ! -w "$audio_port" ]]; then
        printf '串口不可读写：%s\n' "$audio_port" >&2
        exit 2
    fi
    if fuser -s "$audio_port"; then
        printf '串口已有程序占用：%s，请先结束此前的音频测试。\n' "$audio_port" >&2
        exit 3
    fi
done
mkdir -p "$HOME/evibot/audio_debug" "$HOME/evibot/results/audio-day1"
if [[ -n "$audio_endpoint_reuse" ]]; then
    audio_endpoint_overlay="$(cd -- "$audio_endpoint_reuse" && pwd -P)"
    if [[ ! -f "$audio_endpoint_overlay/source-manifest.json" ||
          ! -f "$audio_endpoint_overlay/install/evibot_mic_stream/lib/evibot_mic_stream/wheeltec_m2n" ||
          ! -f "$audio_endpoint_overlay/install/setup.bash" ]]; then
        printf '指定目录缺少独立编译清单、麦克风程序或环境文件：%s\n' "$audio_endpoint_overlay" >&2
        exit 2
    fi
    printf '复用已编译麦克风程序：%s\n' "$audio_endpoint_overlay"
else
    audio_endpoint_build="$(mktemp -d "$HOME/evibot/audio_debug/mic-stream-$(date +%Y%m%d_%H%M%S)-XXXXXX")"
    audio_endpoint_overlay="$audio_endpoint_build/overlay"
    printf '独立编译与原文件备份目录：%s\n' "$audio_endpoint_build"
    python3 "$audio_endpoint_program" --prepare-mic-stream --output "$audio_endpoint_overlay" \
        > "$audio_endpoint_build/prepare.log" 2>&1 || {
        cat "$audio_endpoint_build/prepare.log"
        exit 2
    }
    cd "$audio_endpoint_overlay"
    colcon build --packages-select evibot_mic_stream --cmake-args -DBUILD_TESTING=OFF \
        2>&1 | tee "$audio_endpoint_build/build.log"
fi
source "$audio_endpoint_overlay/install/setup.bash"
audio_endpoint_capture="$(mktemp -d "$HOME/evibot/results/audio-day1/endpoint-$(date +%Y%m%d_%H%M%S)-XXXXXX")"
printf '%s\n' "$audio_endpoint_overlay" > "$audio_endpoint_capture/overlay-path.txt"
printf '本次录音目录：%s\n正在启动独立麦克风节点……\n' "$audio_endpoint_capture"
timeout --signal=INT --kill-after=5s 90s \
    ros2 run evibot_mic_stream wheeltec_m2n --ros-args \
        -r __ns:=/audio_probe -r __node:=mic_probe \
        -p usart_port_name:=/dev/wheeltec_mic \
        -p virtual_usart_port_name:=/dev/wheeltec_mic_virtual \
        -p serial_baud_rate:=115200 -p virtual_serial_baud_rate:=115200 \
        -p audio_path:="$audio_endpoint_capture/" -p publish_audio_chunks:=true \
        > "$audio_endpoint_capture/driver.log" 2>&1 &
audio_endpoint_driver_pid=$!
# The services exist before device startup/handshake processing necessarily settles.
# Only this idempotent version query may be repeated; audio/cloud calls are not retried.
sleep 2
audio_endpoint_ready=false
for audio_endpoint_attempt in 1 2; do
    audio_endpoint_device_log="$audio_endpoint_capture/device-attempt-$audio_endpoint_attempt.log"
    printf '设备版本查询，第 %s 次……\n' "$audio_endpoint_attempt"
    if timeout 20s ros2 service call /audio_probe/get_device_info \
        wheeltec_mic_msg/srv/GetDeviceType '{}' > "$audio_endpoint_device_log" 2>&1; then
        if grep -q 'success=True' "$audio_endpoint_device_log" &&
           grep -q 'version:' "$audio_endpoint_device_log"; then
            audio_endpoint_ready=true
        fi
    fi
    cat "$audio_endpoint_device_log"
    cp -- "$audio_endpoint_device_log" "$audio_endpoint_capture/device.log"
    if [[ "$audio_endpoint_ready" == true ]]; then
        break
    fi
    if [[ "$audio_endpoint_attempt" == 1 ]]; then
        sleep 1
    fi
done
if [[ "$audio_endpoint_ready" != true ]]; then
    printf '两次版本查询均未确认就绪；本次不启动录音。驱动日志如下：\n' >&2
    cat "$audio_endpoint_capture/driver.log"
    exit 2
fi
printf '\n本次只做本地录音与回放，不需要唤醒词。听到提示音后说一句话。\n'
if [[ ${#audio_endpoint_client_args[@]} -gt 0 ]]; then
    env PYTHONPATH="$audio_endpoint_runtime${PYTHONPATH:+:$PYTHONPATH}" \
        python3 -u "$audio_endpoint_program" --live-endpoint-check --capture-root "$audio_endpoint_capture" \
        "${audio_endpoint_client_args[@]}" 2>&1 | tee "$audio_endpoint_capture/check.log"
else
    python3 -u "$audio_endpoint_program" --live-endpoint-check --capture-root "$audio_endpoint_capture" \
        2>&1 | tee "$audio_endpoint_capture/check.log"
fi
