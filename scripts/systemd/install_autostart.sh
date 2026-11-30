#!/usr/bin/env bash
# 幂等安装 EviBot 开机自启单元：复制到 ~/.config/systemd/user 并 enable。
#
# 只 enable，不 start：现场已经有手动 tmux 栈在跑时再 start 会出现两套 Nav2/底盘。
# 冷启动验证请先停手动栈，然后 reboot（见 docs/autostart_20261130.md）。
set -eo pipefail

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
repo="${EVIBOT_REPO:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)}"
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
units=(evibot-bringup.service evibot-demo.service)

mkdir -p "$unit_dir"
chmod +x "$repo"/scripts/systemd/*.sh
for unit in "${units[@]}"; do
    install -m 0644 "$repo/scripts/systemd/$unit" "$unit_dir/$unit"
done

systemctl --user daemon-reload
systemctl --user enable "${units[@]}"

printf '\n已启用（未启动）：\n'
systemctl --user list-unit-files --no-legend 2>/dev/null | grep -E 'evibot-(bringup|demo|voice)' || true
printf '\n下一步：停掉手动 ROS 栈后 reboot，或用 `systemctl --user start evibot-bringup` 单步验证。\n'
