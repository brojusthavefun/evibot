#!/usr/bin/env bash
# Service entry: no is-active self-check (the unit itself is already active).
set -eo pipefail
if [[ $# != 3 ]]; then
    printf '用法：start_voice_service.sh V11目录 overlay目录 VAD目录\n' >&2; exit 2
fi
voice_boot_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
voice_boot_release="$(cd -- "$1" && pwd -P)"
voice_boot_overlay="$(cd -- "$2" && pwd -P)"
voice_boot_assets="$(cd -- "$3" && pwd -P)"
trap 'exit 143' TERM HUP
trap 'exit 130' INT
/usr/bin/python3 "$voice_boot_dir/verify_boot_release.py" \
    "$voice_boot_release" "$voice_boot_overlay" "$voice_boot_assets"
printf '等待麦克风、USB 扬声器和相机就绪；此阶段不连接云端。\n'
voice_boot_ready=false
for voice_boot_tick in {1..90}; do
    if [[ -r /dev/wheeltec_mic && -w /dev/wheeltec_mic &&
          -r /dev/wheeltec_mic_virtual && -w /dev/wheeltec_mic_virtual &&
          -e /proc/asound/Device && -e /dev/astra_s ]]; then
        voice_boot_ready=true; break
    fi
    sleep 1
done
if [[ "$voice_boot_ready" != true ]]; then
    printf '设备尚未就绪，保留错误并由服务稍后重试；未启动硬件。\n' >&2
    exit 75
fi
/usr/bin/python3 "$voice_boot_release/mic_endpoint_probe.pyz" --inquire --self-check
printf '设备就绪，启动已验证的 V11 统一语音；未启动底盘或导航。\n'
exec /bin/bash "$voice_boot_release/start_wake_assistant.sh" --continuous \
    --camera-on-demand --share-camera --with-inquiries "$voice_boot_overlay" "$voice_boot_assets"
