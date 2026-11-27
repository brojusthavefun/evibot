#!/usr/bin/env bash
# Audio-only wake QA. Continuous mode keeps idle local; each wake allows one request.
set -eo pipefail
audio_chat_continuous=false
audio_chat_with_camera=false
audio_chat_camera_on_demand=false
audio_chat_inquiry=false
audio_chat_unified=false
audio_chat_shared_camera=false
audio_chat_reuse_camera=false
audio_chat_request=""
audio_chat_entry=--wake-chat
while [[ "${1:-}" == --* ]]; do
    case "$1" in
        --continuous) audio_chat_continuous=true ;;
        --with-camera) audio_chat_with_camera=true ;;
        --camera-on-demand) audio_chat_with_camera=true; audio_chat_camera_on_demand=true ;;
        --inquiry-check) audio_chat_inquiry=true; audio_chat_continuous=true ;;
        --inquiry-request) audio_chat_request="${2:?缺少询问请求 JSON 路径}"; shift ;;
        --with-inquiries) audio_chat_unified=true; audio_chat_continuous=true ;;
        --share-camera) audio_chat_shared_camera=true ;;
        *) printf '未知参数：%s\n' "$1" >&2; exit 2 ;;
    esac
    shift
done
if [[ "$audio_chat_unified" == true && "$audio_chat_inquiry" == true ]]; then
    printf '常驻询问与单项测试需要分别启动。\n' >&2; exit 2
fi
if [[ "$audio_chat_inquiry" == true && "$audio_chat_with_camera" == true ]]; then
    printf '单项主动询问不启动相机。\n' >&2; exit 2
fi
if [[ -n "$audio_chat_request" && "$audio_chat_inquiry" != true ]]; then
    printf '%s\n' '--inquiry-request 需要 --inquiry-check。' >&2; exit 2
fi
if [[ $# != 0 && $# != 2 ]]; then
    printf '用法：bash start_wake_assistant.sh [--continuous] [--with-camera|--camera-on-demand] [overlay目录 VAD资源目录]\n' >&2
    exit 2
fi
if [[ "$audio_chat_with_camera" == true && "$audio_chat_continuous" != true ]]; then
    printf '照片模式需要 --continuous 和已有 VAD 资源。\n' >&2
    exit 2
fi
if [[ "$audio_chat_continuous" == true && $# != 2 ]]; then
    printf '连续模式需要已有 overlay 和 VAD 资源两个目录。\n' >&2
    exit 2
fi
audio_chat_overlay="${1:-}"
audio_chat_assets="${2:-}"
audio_chat_package=wheeltec_mic_ros2
audio_chat_vad_args=()
audio_chat_driver_args=()
audio_chat_driver_pid=""
audio_chat_client_pid=""
audio_chat_camera_pid=""
audio_chat_lock_fd=""
close_inherited_voice_lock() {
    # Only call in child subshells: keep the parent's lease, but don't let ROS
    # CLI daemons or other descendants prolong it after our launcher exits.
    if [[ -n "$audio_chat_lock_fd" ]]; then
        exec {audio_chat_lock_fd}>&-
    fi
}
stop_chat_driver() {
    # Do not interrupt an in-progress cleanup with a second terminal/service signal.
    trap '' INT TERM HUP
    if [[ -n "$audio_chat_client_pid" ]]; then
        # Python unwinds capture first, while the microphone service is still alive.
        kill -TERM "$audio_chat_client_pid" 2>/dev/null || true
        for audio_stop_tick in {1..50}; do
            if ! kill -0 "$audio_chat_client_pid" 2>/dev/null; then break; fi
            sleep 0.1
        done
        if kill -0 "$audio_chat_client_pid" 2>/dev/null; then
            kill -KILL "$audio_chat_client_pid" 2>/dev/null || true
        fi
        wait "$audio_chat_client_pid" 2>/dev/null || true
        audio_chat_client_pid=""
    fi
    if [[ -n "$audio_chat_driver_pid" ]]; then
        if [[ "$audio_chat_continuous" == true ]] && kill -0 "$audio_chat_driver_pid" 2>/dev/null; then
            # Fresh short-lived ROS client: also works if the main client's
            # context has already shut down during an interrupt.
            ( close_inherited_voice_lock
              timeout --signal=TERM --kill-after=1s 4s ros2 service call \
                /audio_probe/get_audio_data wheeltec_mic_msg/srv/GetAudioData \
                '{mode: 0, duration_sec: 0}' ) > "$audio_chat_dir/shutdown-stop.log" 2>&1 || true
        fi
        kill -INT "$audio_chat_driver_pid" 2>/dev/null || true
        if [[ "$audio_chat_continuous" == true ]]; then
            # Continuous mode runs the C++ executable itself in a new session.
            # Stop only our PID; bounded escalation avoids stranding a locked driver.
            for audio_stop_tick in {1..30}; do
                if ! kill -0 "$audio_chat_driver_pid" 2>/dev/null; then break; fi
                sleep 0.1
            done
            if kill -0 "$audio_chat_driver_pid" 2>/dev/null; then
                kill -TERM "$audio_chat_driver_pid" 2>/dev/null || true
                for audio_stop_tick in {1..20}; do
                    if ! kill -0 "$audio_chat_driver_pid" 2>/dev/null; then break; fi
                    sleep 0.1
                done
                if kill -0 "$audio_chat_driver_pid" 2>/dev/null; then
                    kill -KILL "$audio_chat_driver_pid" 2>/dev/null || true
                fi
            fi
        fi
        wait "$audio_chat_driver_pid" 2>/dev/null || true
        audio_chat_driver_pid=""
    fi
    if [[ -n "$audio_chat_camera_pid" ]]; then
        kill -INT -- "-$audio_chat_camera_pid" 2>/dev/null || true
        for audio_stop_tick in {1..50}; do
            if ! kill -0 -- "-$audio_chat_camera_pid" 2>/dev/null; then break; fi
            sleep 0.1
        done
        if kill -0 -- "-$audio_chat_camera_pid" 2>/dev/null; then
            kill -TERM -- "-$audio_chat_camera_pid" 2>/dev/null || true
            sleep 1
            kill -KILL -- "-$audio_chat_camera_pid" 2>/dev/null || true
        fi
        wait "$audio_chat_camera_pid" 2>/dev/null || true
        audio_chat_camera_pid=""
    fi
}
trap stop_chat_driver EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
trap 'exit 129' HUP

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
audio_chat_camera_pythonpath="${PYTHONPATH:-}"
export ROS_DOMAIN_ID=77
export ROS_LOCALHOST_ONLY=1
for audio_command in fuser timeout ros2 python3 aplay; do
    if ! command -v "$audio_command" >/dev/null; then
        printf '缺少命令：%s\n' "$audio_command" >&2
        exit 2
    fi
done
if [[ "$audio_chat_continuous" == true ]] && ! command -v setsid >/dev/null; then
    printf '缺少 setsid，无法隔离麦克风驱动的终端信号。\n' >&2
    exit 2
fi
if [[ "$audio_chat_unified" == true ]]; then
    # Acquire before opening either serial port. fuser alone cannot prevent
    # two simultaneous launches from both observing an idle device.
    audio_chat_lock_root="/run/user/$(id -u)"
    if ! command -v flock >/dev/null || [[ ! -d "$audio_chat_lock_root" || ! -O "$audio_chat_lock_root" ]]; then
        printf '缺少 flock 或当前用户运行目录，未启动硬件。\n' >&2; exit 2
    fi
    umask 077
    exec {audio_chat_lock_fd}>"$audio_chat_lock_root/evibot-voice-controller.lock"
    if ! flock -n "$audio_chat_lock_fd"; then
        printf '已有统一语音控制器持有设备锁，未重复启动。\n' >&2; exit 3
    fi
fi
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
if [[ "$audio_chat_with_camera" == true ]]; then
    if [[ ! -e /dev/astra_s || ! -f "$audio_debug_dir/camera_only.launch.py" ||
          ! -f "$audio_debug_dir/camera_snapshot.py" ]]; then
        printf '缺少 Astra 设备或独立相机脚本。\n' >&2
        exit 2
    fi
    if fuser -s /dev/astra_s; then
        if [[ "$audio_chat_shared_camera" == true ]]; then
            audio_chat_reuse_camera=true
            printf '复用已有相机；不会另起驱动，请确保域 0 提供 /camera/color/image_raw。\n'
        else
            printf '相机被已有程序占用；请先确认已有相机任务。\n' >&2
            exit 3
        fi
    fi
    python3 -c 'import rclpy, sensor_msgs.msg, cv2, numpy, yaml'
fi
mkdir -p "$HOME/evibot/results/audio-day1"
audio_chat_dir="$(mktemp -d "$HOME/evibot/results/audio-day1/wake-chat-$(date +%Y%m%d_%H%M%S)-XXXXXX")"
printf '本次唤醒问答目录：%s\n' "$audio_chat_dir"
audio_chat_session_args=(--max-turns 3 --idle-seconds 60)
if [[ "$audio_chat_continuous" == true ]]; then
    set +m
    audio_chat_driver_command=(setsid "$audio_chat_overlay/install/evibot_mic_stream/lib/evibot_mic_stream/wheeltec_m2n")
    audio_chat_session_args=(--continuous)
else
    audio_chat_driver_command=(timeout --signal=INT --kill-after=5s 900s ros2 run "$audio_chat_package" wheeltec_m2n)
fi
if [[ "$audio_chat_inquiry" == true ]]; then
    audio_chat_entry=--inquiry-check
    audio_chat_session_args=(--prompt-root "$audio_debug_dir/prompts")
    if [[ -n "$audio_chat_request" ]]; then
        audio_chat_session_args+=(--request "$audio_chat_request")
    fi
fi
if [[ "$audio_chat_unified" == true ]]; then
    audio_chat_session_args+=(--with-inquiries --prompt-root "$audio_debug_dir/prompts")
fi
if [[ "$audio_chat_with_camera" == true ]]; then
    if [[ "$audio_chat_reuse_camera" != true ]]; then
        ( close_inherited_voice_lock
          exec env ROS_DOMAIN_ID=0 ROS_LOCALHOST_ONLY=1 setsid ros2 launch \
            "$audio_debug_dir/camera_only.launch.py" ) > "$audio_chat_dir/camera.log" 2>&1 &
        audio_chat_camera_pid=$!
    fi
    audio_chat_session_args+=(--camera-snapshot-tool "$audio_debug_dir/camera_snapshot.py"
                             --camera-pythonpath "$audio_chat_camera_pythonpath")
    if [[ "$audio_chat_camera_on_demand" == true ]]; then
        audio_chat_session_args+=(--photo-policy on_demand)
        printf '按需工具模式：先理解问题；只有模型调用 take_photo 才抓拍并上传图片。\n'
    else
        printf '照片联调：每次有效语音后拍摄一张新照片，与本轮录音一起请求回答。\n'
    fi
fi
( close_inherited_voice_lock
  exec "${audio_chat_driver_command[@]}" --ros-args \
        -r __ns:=/audio_probe -r __node:=mic_probe \
        -p usart_port_name:=/dev/wheeltec_mic \
        -p virtual_usart_port_name:=/dev/wheeltec_mic_virtual \
        -p serial_baud_rate:=115200 -p virtual_serial_baud_rate:=115200 \
        -p audio_path:="$audio_chat_dir/" \
        "${audio_chat_driver_args[@]}" ) > "$audio_chat_dir/driver.log" 2>&1 &
audio_chat_driver_pid=$!
if [[ "$audio_chat_continuous" == true ]]; then
    audio_chat_session_args+=(--driver-pid "$audio_chat_driver_pid")
fi
sleep 2
audio_chat_ready=false
for audio_chat_attempt in 1 2; do
    audio_chat_device_log="$audio_chat_dir/device-attempt-$audio_chat_attempt.log"
    if ( close_inherited_voice_lock
         timeout 20s ros2 service call /audio_probe/get_device_info \
        wheeltec_mic_msg/srv/GetDeviceType '{}' ) > "$audio_chat_device_log" 2>&1; then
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
if [[ "$audio_chat_inquiry" == true ]]; then
    printf '\n单项主动询问：先播报问题，提示音后收录回答；不需要唤醒词。\n'
elif [[ -n "$audio_chat_overlay" ]]; then
    printf '\n每次唤醒回答一题；听到提示音后提问，说完后本地 VAD 停录，最长 15 秒。\n'
else
    printf '\n每次唤醒回答一题；听到提示音后提问，录音窗口约 8 秒。\n'
fi
if [[ "$audio_chat_inquiry" == true ]]; then
    printf '本次只做一项测试，结果保存后退出，Ctrl+C 可取消。\n\n'
elif [[ "$audio_chat_continuous" == true ]]; then
    printf '持续本地待机，无轮次和空闲退出限制；Ctrl+C 停止。\n'
    printf '终端运行时 Ctrl+C 停止；用户服务运行时用 systemctl --user stop evibot-voice。\n\n'
else
    printf '最多 3 轮；每次待机 60 秒未唤醒则退出。可按 Ctrl+C 结束。\n\n'
fi
if [[ "$audio_chat_continuous" == true ]]; then
    # Bash handles TERM promptly while waiting on an async child with its wait
    # builtin. A foreground Python | tee pipeline would defer the shell trap.
    ( close_inherited_voice_lock
      exec env PYTHONPATH="$audio_chat_runtime${PYTHONPATH:+:$PYTHONPATH}" \
        python3 -u "$audio_chat_program" "$audio_chat_entry" --capture-root "$audio_chat_dir" \
        "${audio_chat_session_args[@]}" "${audio_chat_vad_args[@]}" ) \
        > >(tee "$audio_chat_dir/chat.log") 2>&1 &
    audio_chat_client_pid=$!
    if wait "$audio_chat_client_pid"; then
        audio_chat_status=0
    else
        audio_chat_status=$?
    fi
    audio_chat_client_pid=""
    exit "$audio_chat_status"
elif [[ -n "$audio_chat_overlay" ]]; then
    env PYTHONPATH="$audio_chat_runtime${PYTHONPATH:+:$PYTHONPATH}" \
        python3 -u "$audio_chat_program" --wake-chat --capture-root "$audio_chat_dir" \
        "${audio_chat_session_args[@]}" "${audio_chat_vad_args[@]}" 2>&1 | tee "$audio_chat_dir/chat.log"
else
    python3 -u "$audio_chat_program" --wake-chat --capture-root "$audio_chat_dir" \
        --max-turns 3 --seconds 8 --idle-seconds 60 2>&1 | tee "$audio_chat_dir/chat.log"
fi
