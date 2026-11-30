#!/usr/bin/env bash
# 等 ROS 图真的可用再启动控制后端；超时返回非零交给 systemd 重试。
#
# 只读探测：topic list / action list 不会产生速度指令，也不会初始化底盘。
# 注意不要开 `set -u`：/opt/ros/humble/setup.bash 会引用未绑定的 AMENT_* 变量，set -u 直接把它顶掉。
set -o pipefail

timeout_s="${1:-120}"
# shellcheck source=/dev/null
source /opt/ros/humble/setup.bash
export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-0}"
export ROS_LOCALHOST_ONLY="${ROS_LOCALHOST_ONLY:-1}"

need_topics=(/scan /odom_combined /amcl_pose /PowerVoltage)
deadline=$((SECONDS + timeout_s))

while (( SECONDS < deadline )); do
    topics="$(timeout 10 ros2 topic list 2>/dev/null || true)"
    ready=1
    for topic in "${need_topics[@]}"; do
        if ! grep -qx -- "$topic" <<<"$topics"; then
            ready=0
            break
        fi
    done
    if (( ready )) && timeout 10 ros2 action list 2>/dev/null | grep -qx "/navigate_to_pose"; then
        printf 'ROS 图就绪（%ss）：%s + /navigate_to_pose\n' "$SECONDS" "${need_topics[*]}"
        exit 0
    fi
    sleep 3
done

printf 'ROS 图在 %ss 内未就绪，需要 %s 与 /navigate_to_pose\n' "$timeout_s" "${need_topics[*]}" >&2
exit 1
