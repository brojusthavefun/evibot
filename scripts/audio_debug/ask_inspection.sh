#!/usr/bin/env bash
set -eo pipefail
inspection_client_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec python3 "$inspection_client_dir/mic_endpoint_probe.pyz" --inquire "$@"
