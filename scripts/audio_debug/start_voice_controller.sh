#!/usr/bin/env bash
# Unified local wake, native photo tool and captain inquiry IPC. Foreground first.
set -eo pipefail
voice_controller_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if systemctl --user is-active --quiet evibot-voice; then
    printf '请先停止旧后台语音：systemctl --user stop evibot-voice\n' >&2; exit 3
fi
python3 "$voice_controller_dir/mic_endpoint_probe.pyz" --inquire --self-check
exec bash "$voice_controller_dir/start_wake_assistant.sh" --continuous \
    --camera-on-demand --share-camera --with-inquiries \
    "$HOME/evibot/audio_debug/mic-stream-20261125_225923-R3HJJA/overlay" \
    "$HOME/evibot/audio_debug/vad-test-v4"
