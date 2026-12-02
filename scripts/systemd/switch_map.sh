#!/usr/bin/env bash
# 一键切换 S100 Plus 开机自启使用的地图与巡检清单（封装 scripts/switch_map.py）。
# 示例：
#   bash scripts/systemd/switch_map.sh status
#   bash scripts/systemd/switch_map.sh venue --restart
#   bash scripts/systemd/switch_map.sh dorm --restart
set -eo pipefail

repo="${EVIBOT_REPO:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)}"
export EVIBOT_REPO="$repo"
exec "${EVIBOT_PYTHON:-python3}" "$repo/scripts/switch_map.py" "$@"
