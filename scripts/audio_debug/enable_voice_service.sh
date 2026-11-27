#!/usr/bin/env bash
# Explicit install + enable/start requested by the operator. Stop on any failure.
set -eo pipefail
voice_install_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
/usr/bin/python3 "$voice_install_dir/install_unified_voice_service.py" --apply
systemctl --user enable --now evibot-voice
/usr/bin/python3 "$voice_install_dir/wait_voice_ready.py"
