#!/usr/bin/env bash
# Explicit one-shot re-upload of a hash-verified answer; never starts mic/camera.
set -eo pipefail
recheck_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ $# == 0 ]]; then
    recheck_args=(--latest-config-failure)
elif [[ $# == 1 ]]; then
    recheck_args=(--record "$1")
else
    printf '用法：bash recheck_saved_answer.sh [此前失败的inquiry.json]\n' >&2; exit 2
fi
exec python3 "$recheck_dir/mic_endpoint_probe.pyz" --transcribe-answer "${recheck_args[@]}"
