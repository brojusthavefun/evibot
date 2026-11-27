#!/usr/bin/env bash
# One proactive inquiry reuses the validated overlay and local VAD resources.
set -eo pipefail
inquiry_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if systemctl --user is-active --quiet evibot-voice; then
    printf '请先停止旧后台语音：systemctl --user stop evibot-voice\n' >&2
    exit 3
fi
inquiry_request_args=()
if [[ $# == 1 ]]; then
    inquiry_request_args=(--inquiry-request "$1")
elif [[ $# != 0 ]]; then
    printf '用法：bash start_inquiry_check.sh [询问请求JSON]\n' >&2; exit 2
fi
exec bash "$inquiry_dir/start_wake_assistant.sh" --inquiry-check "${inquiry_request_args[@]}" \
    "$HOME/evibot/audio_debug/mic-stream-20261125_225923-R3HJJA/overlay" \
    "$HOME/evibot/audio_debug/vad-test-v4"
