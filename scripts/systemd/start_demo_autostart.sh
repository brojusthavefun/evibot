#!/usr/bin/env bash
# EviBot 开机自启的控制后端入口：固定现役模型与生产策略，绝不自动开始巡检。
#
# start_demo.py 只把页面挂起来待命（audit `task_auto_started: false`），
# 开始/停止/复位必须在页面或触屏上手动操作，符合 G4「统一后端 + 停止锁存」。
set -eo pipefail

repo="${EVIBOT_REPO:-$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)}"
model="${EVIBOT_MODEL_PATH:-$repo/results/yolo_runs/stage2_v6/stage2_v6_rk3588_int8.rknn}"
map_file="${EVIBOT_MAP_PATH:-$repo/maps/dorm_map.yaml}"
checklist="${EVIBOT_CHECKLIST_PATH:-$repo/data/checklist_dorm.yaml}"
strategy="${EVIBOT_STRATEGY:-belief_pomdp}"
item_ids="${EVIBOT_ITEM_IDS:-T1,T2,T3,T4,T5}"
# 与 results/yolo_runs/stage2_v6/rknn_manifest.json 的 class_names 逐项一致（tests/test_autostart_units.py 守着）
class_names="cup_dry,fallen_cup,water_spill,floor_obstacle,power_off,power_on,person_lying,passage_blocked"

if [[ ! -f "$model" ]]; then
    printf '现役模型不存在：%s（先跑 scripts/freeze_manifest.py --check 复核）\n' "$model" >&2
    exit 78
fi
if [[ ! -f "$map_file" || ! -f "$checklist" ]]; then
    printf '地图或清单缺失：%s / %s\n' "$map_file" "$checklist" >&2
    exit 78
fi

# 默认 belief_pomdp：T4（person_lying, visual_disambiguates=false）只有该策略能到 L2，
# evidence 策略的 try_cross 要求视觉正常证据，T4 结构上必落 L3。
exec /bin/bash "$repo/scripts/start_demo_robot.sh" -- \
    --model-path "$model" \
    --map-path "$map_file" \
    --checklist "$checklist" \
    --class-names "$class_names" \
    --conf-threshold 0.45 \
    --strategy "$strategy" \
    --item-id "$item_ids"
