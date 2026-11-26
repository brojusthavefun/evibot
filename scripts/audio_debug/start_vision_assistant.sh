#!/usr/bin/env bash
# Foreground integration using the already verified microphone overlay and VAD.
set -eo pipefail
vision_tools="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if systemctl --user is-active --quiet evibot-voice; then
    printf '后台语音仍在运行。请先执行：systemctl --user stop evibot-voice\n' >&2
    exit 3
fi
exec bash "$vision_tools/start_wake_assistant.sh" --continuous --with-camera \
    "$HOME/evibot/audio_debug/mic-stream-20261125_225923-R3HJJA/overlay" \
    "$HOME/evibot/audio_debug/vad-test-v4"
