#!/usr/bin/env bash
# Model-selected photo tool. Microphone and camera remain locally owned by us.
set -eo pipefail
tool_assistant_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if systemctl --user is-active --quiet evibot-voice; then
    printf '请先停止旧后台语音：systemctl --user stop evibot-voice\n' >&2
    exit 3
fi
exec bash "$tool_assistant_dir/start_wake_assistant.sh" --continuous --camera-on-demand \
    "$HOME/evibot/audio_debug/mic-stream-20261125_225923-R3HJJA/overlay" \
    "$HOME/evibot/audio_debug/vad-test-v4"
