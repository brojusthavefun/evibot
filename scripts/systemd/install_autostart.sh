#!/usr/bin/env bash
# 幂等安装 EviBot 开机自启单元：复制到 ~/.config/systemd/user 并 enable。
#
# 只 enable，不 start：现场已经有手动 tmux 栈在跑时再 start 会出现两套 Nav2/底盘。
# 冷启动验证请先停手动栈，然后 reboot（见 docs/autostart_20261130.md）。
# 默认会检查 ~/.config/systemd/user/evibot-voice.service.d/90-g4-tls-candidate.conf
# 是否与仓库 scripts/systemd/evibot-voice-restart.conf 一致；传入 --with-voice-dropin 可一并安装。
set -eo pipefail

with_voice_dropin=0
while [[ $# -gt 0 ]]; do
    case "$1" in
        --with-voice-dropin)
            with_voice_dropin=1
            shift
            ;;
        -h|--help)
            printf '用法：%s [--with-voice-dropin]\n' "$0"
            exit 0
            ;;
        *)
            printf '未知参数：%s\n用法：%s [--with-voice-dropin]\n' "$1" "$0" >&2
            exit 2
            ;;
    esac
done

export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/run/user/$(id -u)}"
repo="${EVIBOT_REPO:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)}"
unit_dir="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
units=(evibot-bringup.service evibot-demo.service)
voice_dropin_src="$repo/scripts/systemd/evibot-voice-restart.conf"
voice_dropin_dst="$unit_dir/evibot-voice.service.d/90-g4-tls-candidate.conf"

mkdir -p "$unit_dir"
chmod +x "$repo"/scripts/systemd/*.sh
for unit in "${units[@]}"; do
    install -m 0644 "$repo/scripts/systemd/$unit" "$unit_dir/$unit"
done

if [[ "$with_voice_dropin" -eq 1 ]]; then
    mkdir -p "$(dirname -- "$voice_dropin_dst")"
    install -m 0644 "$voice_dropin_src" "$voice_dropin_dst"
fi

systemctl --user daemon-reload
systemctl --user enable "${units[@]}"

printf '\n已启用（未启动）：\n'
systemctl --user list-unit-files --no-legend 2>/dev/null | grep -E 'evibot-(bringup|demo|voice)' || true

if [[ "$with_voice_dropin" -eq 1 ]]; then
    printf '\n已安装语音重试 drop-in（未重启服务）：%s\n' "$voice_dropin_dst"
    printf '若语音服务已在运行，可手动重启使其生效：systemctl --user restart evibot-voice.service\n'
elif [[ ! -f "$voice_dropin_dst" ]]; then
    printf '\n[WARN] 缺少语音重试 drop-in：%s（当前开机失败后可能不会自动重试）。\n' "$voice_dropin_dst" >&2
    printf '请执行以下命令安装（或使用 --with-voice-dropin 重跑本脚本）：\n' >&2
    printf '  install -D -m 0644 %s %s\n' "$voice_dropin_src" "$voice_dropin_dst" >&2
    printf '  systemctl --user daemon-reload && systemctl --user restart evibot-voice.service\n' >&2
elif ! cmp -s "$voice_dropin_src" "$voice_dropin_dst"; then
    printf '\n[WARN] 语音重试 drop-in 与仓库不一致/已过期：%s\n' "$voice_dropin_dst" >&2
    printf '请执行以下命令更新（或使用 --with-voice-dropin 重跑本脚本）：\n' >&2
    printf '  install -D -m 0644 %s %s\n' "$voice_dropin_src" "$voice_dropin_dst" >&2
    printf '  systemctl --user daemon-reload && systemctl --user restart evibot-voice.service\n' >&2
else
    printf '\n语音重试 drop-in 已与仓库一致：%s\n' "$voice_dropin_dst"
fi

printf '\n下一步：停掉手动 ROS 栈后 reboot，或用 `systemctl --user start evibot-bringup` 单步验证。\n'
