#!/usr/bin/env bash
# Explicit operator entry only. Stand by; never auto-start an inspection task.
set -eo pipefail
demo_script_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
source "${EVIBOT_DEMO_ROS_SETUP:-/opt/ros/humble/setup.bash}"
source "${EVIBOT_DEMO_WS_SETUP:-/home/wheeltec/wheeltec_ros2/install/setup.bash}"
exec "${EVIBOT_DEMO_PYTHON:-python3}" "$demo_script_dir/start_demo.py" --real \
  --host "${EVIBOT_DEMO_HOST:-0.0.0.0}" \
  --voice-entry "${EVIBOT_DEMO_VOICE_ENTRY:-/home/wheeltec/evibot/audio_debug/voice-autostart-v11-tls-adef19bb/start_voice_service.sh}" \
  --voice-release "${EVIBOT_DEMO_VOICE_RELEASE:-/home/wheeltec/evibot/audio_debug/voice-controller-v11-tls-adef19bb}" \
  --voice-overlay "${EVIBOT_DEMO_VOICE_OVERLAY:-/home/wheeltec/evibot/audio_debug/mic-stream-20261125_225923-R3HJJA/overlay}" \
  --voice-assets "${EVIBOT_DEMO_VOICE_ASSETS:-/home/wheeltec/evibot/audio_debug/vad-test-v4}" \
  "$@"
