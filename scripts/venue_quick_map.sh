#!/usr/bin/env bash
# EviBot 决赛赛场（12/06）一键纯建图与安全存图切换工具（<=3 min 闭环）。
#
# 设计目的（吸收 12/03 大厅实战教训）：
# 1. 建图期使用 `slam_only:=true launch_nav2:=false`，确保 `/map` 只有 slam_toolbox 一个发布者，
#    彻底杜绝 Nav2 map_server 抢占导致存回旧 dorm_map 的故障；
# 2. 保存走 `/slam_toolbox/save_map` 服务直存，保存后自动核对尺寸/分辨率及 SHA256 != dorm_map.pgm；
# 3. 建图参数默认加载 `config/s100_plus_slam_fast.yaml`（1.0s / 0.15m / 0.15rad 高频刷新）。
#
# 用法：
#   bash scripts/venue_quick_map.sh start
#   bash scripts/venue_quick_map.sh finish [--map maps/venue_map.yaml] [--checklist data/checklist_venue.yaml] [--yes]
#   bash scripts/venue_quick_map.sh status
set -eo pipefail

REPO="${EVIBOT_REPO:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)}"
SESSION="evibot_slam"
LOG_FILE="/tmp/evibot_slam.log"
MAP_YAML="maps/venue_map.yaml"
CHECKLIST_YAML="data/checklist_venue.yaml"
SLAM_PARAMS="config/s100_plus_slam_fast.yaml"
AUTO_YES=0
DO_RESTART=1

usage() {
  cat <<'EOF'
用法：
  bash scripts/venue_quick_map.sh start [--slam-params <yaml>]
  bash scripts/venue_quick_map.sh finish [--map <map.yaml>] [--checklist <checklist.yaml>] [--yes] [--no-restart]
  bash scripts/venue_quick_map.sh status

说明：
  start   停用 evibot-demo / evibot-bringup（保留 evibot-voice），启动纯 slam_toolbox 并确认 /map 单发布者。
  finish  调用 /slam_toolbox/save_map 存盘并校验非 dorm_map，关闭建图后切图拉起定位服务以便标点。
  status  查看建图 tmux 会话、/map 发布状态及当前激活地图配置。
EOF
}

if [[ $# -lt 1 ]]; then
  usage
  exit 2
fi

CMD="$1"
shift

while [[ $# -gt 0 ]]; do
  case "$1" in
    --map)
      MAP_YAML="${2:?缺少 --map 参数}"
      shift 2
      ;;
    --checklist)
      CHECKLIST_YAML="${2:?缺少 --checklist 参数}"
      shift 2
      ;;
    --slam-params)
      SLAM_PARAMS="${2:?缺少 --slam-params 参数}"
      shift 2
      ;;
    --yes|-y)
      AUTO_YES=1
      shift
      ;;
    --no-restart)
      DO_RESTART=0
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      printf '[Error] 未知参数：%s\n' "$1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

_resolve_repo_path() {
  local raw="$1"
  if [[ "$raw" = /* ]]; then
    printf '%s\n' "$raw"
  else
    printf '%s/%s\n' "$REPO" "$raw"
  fi
}

_source_ros() {
  # shellcheck source=/dev/null
  source /opt/ros/humble/setup.bash
  if [[ -f "${EVIBOT_WS_SETUP:-/home/wheeltec/wheeltec_ros2/install/setup.bash}" ]]; then
    # shellcheck source=/dev/null
    source "${EVIBOT_WS_SETUP:-/home/wheeltec/wheeltec_ros2/install/setup.bash}"
  fi
  export ROS_DOMAIN_ID="${ROS_DOMAIN_ID:-0}"
  export ROS_LOCALHOST_ONLY="${ROS_LOCALHOST_ONLY:-1}"
}

cmd_start() {
  command -v tmux >/dev/null 2>&1 || { printf '[Error] 缺少 tmux，请先安装 tmux。\n' >&2; exit 1; }
  local params_abs
  params_abs="$(_resolve_repo_path "$SLAM_PARAMS")"
  [[ -f "$params_abs" ]] || { printf '[Error] 建图参数不存在：%s\n' "$params_abs" >&2; exit 1; }

  printf '[1/4] 停止自启导航（保留 evibot-voice）...\n'
  systemctl --user stop evibot-demo.service evibot-bringup.service >/dev/null 2>&1 || true
  tmux kill-session -t "$SESSION" >/dev/null 2>&1 || true
  tmux kill-session -t lobby_slam >/dev/null 2>&1 || true
  sleep 2

  if pgrep -f "bringup_s100_plus.launch.py" >/dev/null 2>&1; then
    printf '[Warn] 检测到残留 bringup 进程，正在发送 SIGINT...\n'
    pkill -INT -f "bringup_s100_plus.launch.py" || true
    sleep 2
  fi

  printf '[2/4] 启动纯建图栈（slam_only:=true launch_nav2:=false launch_camera:=false）...\n'
  local launch_cmd
  launch_cmd="cd '$REPO' && source /opt/ros/humble/setup.bash && source '${EVIBOT_WS_SETUP:-/home/wheeltec/wheeltec_ros2/install/setup.bash}' && export ROS_DOMAIN_ID=${ROS_DOMAIN_ID:-0} ROS_LOCALHOST_ONLY=${ROS_LOCALHOST_ONLY:-1} && ros2 launch scripts/bringup_s100_plus.launch.py launch_camera:=false launch_nav2:=false slam_only:=true slam_params_file:='$params_abs' > '$LOG_FILE' 2>&1"
  tmux new-session -d -s "$SESSION" "$launch_cmd"

  printf '[3/4] 等待 /map 就绪并核对单发布者...\n'
  _source_ros
  local pub_count="0"
  for _ in $(seq 1 25); do
    pub_count="$(ros2 topic info /map 2>/dev/null | awk -F': ' '/Publisher count/{print $2; exit}' || true)"
    if [[ "$pub_count" == "1" ]]; then
      break
    fi
    sleep 1
  done

  if [[ "$pub_count" != "1" ]]; then
    printf '[Error] /map 发布者数异常（实际=%s，预期=1），请检查 %s\n' "${pub_count:-0}" "$LOG_FILE" >&2
    tail -n 20 "$LOG_FILE" >&2 || true
    exit 1
  fi

  printf '[4/4] 建图已就绪（/map Publisher count = 1）！\n'
  printf '  • 请确认机器在地面胶带原点 (0,0,0)，用 PS2 手柄绕三区慢速走一圈闭合轮廓。\n'
  printf '  • 走完后执行：bash scripts/venue_quick_map.sh finish --map %s --checklist %s\n' "$MAP_YAML" "$CHECKLIST_YAML"
}

cmd_finish() {
  local map_abs chk_abs map_stem
  map_abs="$(_resolve_repo_path "$MAP_YAML")"
  chk_abs="$(_resolve_repo_path "$CHECKLIST_YAML")"
  map_stem="${map_abs%.yaml}"
  mkdir -p "$(dirname "$map_abs")"

  printf '[1/4] 调用 /slam_toolbox/save_map 保存地图到 %s ...\n' "$map_stem"
  _source_ros
  local svc_out
  svc_out="$(ros2 service call /slam_toolbox/save_map slam_toolbox/srv/SaveMap "{name: {data: $map_stem}}")"
  printf '%s\n' "$svc_out"
  if ! grep -q "result=0" <<<"$svc_out"; then
    printf '[Error] /slam_toolbox/save_map 返回非 0，未关闭建图栈！\n' >&2
    exit 1
  fi

  printf '[2/4] 校验生成地图与防旧图误覆盖...\n'
  "${EVIBOT_PYTHON:-python3}" - "$map_abs" "$REPO/maps/dorm_map.pgm" <<'PYEOF'
import hashlib
from pathlib import Path
import sys
import yaml

map_yaml = Path(sys.argv[1])
dorm_pgm = Path(sys.argv[2])
if not map_yaml.is_file():
    raise SystemExit(f"[Error] 未生成 {map_yaml}")
meta = yaml.safe_load(map_yaml.read_text(encoding="utf-8"))
img_raw = str((meta or {}).get("image") or "").strip()
img_path = Path(img_raw) if Path(img_raw).is_absolute() else (map_yaml.parent / img_raw)
if not img_path.is_file() or img_path.stat().st_size < 1024:
    raise SystemExit(f"[Error] 地图图像无效或过小：{img_path}")
if dorm_pgm.is_file() and img_path.resolve() != dorm_pgm.resolve():
    if hashlib.sha256(img_path.read_bytes()).hexdigest() == hashlib.sha256(dorm_pgm.read_bytes()).hexdigest():
        raise SystemExit(f"[Error] {img_path} 哈希与 dorm_map.pgm 完全一致，疑似旧图残留！")
header = img_path.read_bytes()[:64].splitlines()
dims = header[1].decode("ascii", errors="replace") if len(header) > 1 else "?"
print(f"  校验通过：{img_path.name} ({dims}, {img_path.stat().st_size} B, origin={meta.get('origin')})")
PYEOF

  printf '[3/4] 停止建图栈并写入切图配置（--allow-uncalibrated 待标点）...\n'
  tmux kill-session -t "$SESSION" >/dev/null 2>&1 || true
  sleep 2
  bash "$REPO/scripts/systemd/switch_map.sh" custom \
    --map "$map_abs" \
    --checklist "$chk_abs" \
    --allow-uncalibrated

  if [[ "$DO_RESTART" -eq 0 ]]; then
    printf '[4/4] 已跳过重启（--no-restart）。将车摆回原点 (0,0,0) 后执行 restart 即可开始采点。\n'
    return 0
  fi

  if [[ "$AUTO_YES" -eq 0 ]]; then
    read -r -p "请先将机器人摆回地面胶带原点 (0, 0, 0)，摆好后按 Enter 启动定位服务（Ctrl+C 取消）..."
  fi

  printf '[4/4] 启动 evibot-bringup 与 evibot-demo ...\n'
  systemctl --user restart evibot-bringup.service
  systemctl --user start evibot-demo.service
  curl -sf http://127.0.0.1:8088/api/health
  printf '\n定位栈已就绪，请运行采点脚本：python3 scripts/record_checklist_poses.py --checklist %s --map %s --apply\n' "$CHECKLIST_YAML" "$MAP_YAML"
}

cmd_status() {
  printf 'tmux 建图会话：\n'
  tmux ls 2>/dev/null || printf '  (无活动 tmux 会话)\n'
  bash "$REPO/scripts/systemd/switch_map.sh" status || true
}

case "$CMD" in
  start) cmd_start ;;
  finish) cmd_finish ;;
  status) cmd_status ;;
  -h|--help) usage ;;
  *)
    printf '[Error] 未知子命令：%s\n' "$CMD" >&2
    usage >&2
    exit 2
    ;;
esac
