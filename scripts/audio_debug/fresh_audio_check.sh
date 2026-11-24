#!/usr/bin/env bash
# One bounded, audio-only hardware check; cloud calls remain a separate step.
set -eo pipefail

audio_seconds=8
audio_check_root="$HOME/evibot/results/audio-day1"
audio_driver_pid=""

stop_audio_driver() {
    if [[ -n "$audio_driver_pid" ]]; then
        kill -INT "$audio_driver_pid" 2>/dev/null || true
        wait "$audio_driver_pid" 2>/dev/null || true
        audio_driver_pid=""
    fi
}
trap stop_audio_driver EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

source /opt/ros/humble/setup.bash
source /home/wheeltec/wheeltec_ros2/install/setup.bash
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
        printf '串口不存在或当前用户无读写权限：%s\n' "$audio_port" >&2
        exit 2
    fi
    if fuser -s "$audio_port"; then
        printf '串口被已有程序占用：%s。请核对并停止你之前启动的麦克风测试节点，再重试。\n' "$audio_port" >&2
        exit 3
    fi
done

mkdir -p "$audio_check_root"
audio_check_dir="$(mktemp -d "$audio_check_root/fresh-$(date +%Y%m%d_%H%M%S)-XXXXXX")"
printf '本次全新录音目录：%s\n正在初始化独立麦克风节点……\n' "$audio_check_dir"

timeout --signal=INT --kill-after=5s 90s \
    ros2 run wheeltec_mic_ros2 wheeltec_m2n --ros-args \
        -r __ns:=/audio_probe -r __node:=mic_probe \
        -p usart_port_name:=/dev/wheeltec_mic \
        -p virtual_usart_port_name:=/dev/wheeltec_mic_virtual \
        -p serial_baud_rate:=115200 -p virtual_serial_baud_rate:=115200 \
        -p audio_path:="$audio_check_dir/" > "$audio_check_dir/driver.log" 2>&1 &
audio_driver_pid=$!

if ! timeout 20s ros2 service call /audio_probe/get_device_info \
    wheeltec_mic_msg/srv/GetDeviceType '{}' > "$audio_check_dir/device.log" 2>&1; then
    printf '麦克风服务未就绪，请把本次 driver.log 和 device.log 发回来。\n' >&2
    exit 2
fi
if ! grep -q 'success=True' "$audio_check_dir/device.log"; then
    printf '设备信息请求未成功，请查看本次 device.log。\n' >&2
    exit 2
fi

printf '\n准备录音；看到下一条“请现在说话”后再开始。\n'
audio_request_started="$(date +%s)"
if ! timeout 15s ros2 service call /audio_probe/get_audio_data \
    wheeltec_mic_msg/srv/GetAudioData "{mode: 1, duration_sec: $audio_seconds}" \
    > "$audio_check_dir/start.log" 2>&1; then
    printf '录音启动请求失败，请查看本次 start.log。\n' >&2
    exit 2
fi
if ! grep -q 'success=True' "$audio_check_dir/start.log"; then
    printf '设备未确认录音启动，请查看本次 start.log。\n' >&2
    exit 2
fi
printf '\n请现在说话：“你好，请用一句话介绍一下你自己。”\n'
sleep "$((audio_seconds + 1))"
if ! timeout 15s ros2 service call /audio_probe/get_audio_data \
    wheeltec_mic_msg/srv/GetAudioData '{mode: 0, duration_sec: 0}' \
    > "$audio_check_dir/stop.log" 2>&1; then
    printf '停止请求未完成，请查看本次 stop.log 和 driver.log。\n' >&2
    exit 2
fi
if ! grep -q 'success=True' "$audio_check_dir/stop.log"; then
    printf '设备未确认停止，请查看本次 stop.log 和 driver.log。\n' >&2
    exit 2
fi
stop_audio_driver
printf '采集结束，正在检查新文件并提取第 1 路……\n'

python3 - "$audio_check_dir" "$audio_seconds" "$audio_request_started" <<'PY'
import hashlib, json, math, struct, sys, wave
from pathlib import Path

directory = Path(sys.argv[1])
expected = int(sys.argv[2])
files = list(directory.glob('origin_*.pcm'))
if len(files) != 1:
    raise SystemExit('本次目录中没有唯一的新录音，先检查 driver.log；不会使用历史文件。')
source = files[0]
with source.open('rb') as f:
    raw = f.read(30 * 16000 * 16 + 1)
if not raw or len(raw) > 30 * 16000 * 16 or len(raw) % 16:
    raise SystemExit('新录音为空、过大或原始帧不完整。')
duration = len(raw) / (16000 * 16)
if abs(duration - expected) > 0.25:
    raise SystemExit('新录音时长与请求不符：%.3f 秒，请检查 driver.log。' % duration)
# Explicit layout already verified on this circle6 device: 8 slots, PCM16LE, 16kHz.
pcm = b''.join(raw[i:i+2] for i in range(0, len(raw), 16))
samples = [v[0] for v in struct.iter_unpack('<h', pcm)]
peak = max(map(abs, samples))
rms = math.sqrt(sum(v*v for v in samples) / len(samples))
if not peak:
    raise SystemExit('新录音第 1 路全为数字静音，不调用云端。')
for name, channels, data in (
    ('question.wav', 1, pcm),
    ('question-stereo.wav', 2, b''.join(pcm[i:i+2]*2 for i in range(0, len(pcm), 2))),
):
    with (directory / name).open('xb') as f:
        with wave.open(f, 'wb') as w:
            w.setnchannels(channels); w.setsampwidth(2); w.setframerate(16000)
            w.writeframes(data)
audit = {
    'schema_version': 'fresh-audio-check-v1', 'purpose': 'manual_qa_test',
    'captured_live': True, 'cloud_called': False, 'inspection_evidence': False,
    'capture_method': 'isolated_vendor_ros_service', 'requested_seconds': expected,
    'request_started_at_unix': int(sys.argv[3]),
    'raw': {'path': str(source), 'sha256': hashlib.sha256(raw).hexdigest(),
            'bytes': len(raw), 'duration_s': duration, 'layout': 'circle6-8ch-pcm16le-16000'},
    'audio': {'path': str(directory / 'question.wav'), 'selected_slot': 1,
              'physical_channel_mapping': 'not_calibrated',
              'sent_pcm_sha256': hashlib.sha256(pcm).hexdigest(), 'peak_s16': peak, 'rms_s16': rms},
    'human_listening_confirmation': 'pending',
}
with (directory / 'capture.json').open('x', encoding='utf-8') as f:
    json.dump(audit, f, ensure_ascii=False, indent=2)
print('录音时长 %.3f 秒；第 1 路峰值 %d，RMS %.2f。' % (duration, peak, rms))
print('新问题文件：', directory / 'question.wav')
PY

printf '\n现在回放你刚才说的话；本脚本不会调用云端。\n'
if ! aplay -q -D plughw:CARD=Device,DEV=0 "$audio_check_dir/question-stereo.wav"; then
    printf '回放命令失败，新录音已保留在本次目录。\n' >&2
    exit 2
fi
printf '\n若已听清完整问题，可复制下一行进行一次 Omni 问答：\n'
audio_debug_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
audio_omni_program=""
for audio_candidate in "$audio_debug_dir/omni_wake_assistant.pyz" \
    "$audio_debug_dir/omni_assistant.pyz" "$audio_debug_dir/omni_probe.pyz" \
    "$HOME/omni_assistant.pyz" "$HOME/omni_probe.pyz"; do
    if [[ -f "$audio_candidate" ]]; then
        audio_omni_program="$audio_candidate"
        break
    fi
done
if [[ -z "$audio_omni_program" ]]; then
    printf '未找到问答离线包；本次新录音已保存。\n' >&2
    exit 2
fi
printf 'python3 %q --wav %q --play\n' "$audio_omni_program" "$audio_check_dir/question.wav"
printf '\n若声音不清楚，把本次目录和屏幕输出发回来，先核对录音。\n'
