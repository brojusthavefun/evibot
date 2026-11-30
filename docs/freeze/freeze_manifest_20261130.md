# EviBot 决赛候选版冻结清单 `20261130`

> 生成时间：2026-11-30T21:55:10+08:00　生成脚本：`scripts/freeze_manifest.py`
> 用途：`results/` 不进 git，模型与真机证据以本清单的 SHA256 冻结（分工清单 G5「冻结代码、模型、阈值、地图、清单和依赖」）。

## 一、代码基线

| 项 | 值 |
| --- | --- |
| 提交 | `1a97b166fc10067bf4fee762b819255ac0e594e9` |
| 分支 | `main` |
| 提交标题 | feat(ops): add reproducible freeze manifest generator with hash check |
| 已跟踪文件改动 | 有（见下） |
| `origin/main`（生成时本地记录） | `da6e8f3` |

```
M scripts/freeze_manifest.py
 M tests/test_freeze_manifest.py
```

## 二、冻结件 SHA256

| 文件 | 角色 | 部署 | 字节 | SHA256 |
| --- | --- | --- | ---: | --- |
| `results/yolo_runs/stage2_v6/stage2_v6_rk3588_int8.rknn` | 现役 RKNN INT8 模型（车端 NPU 推理） | 车端 + PC | 5018819 | `34d5e3952a73d4c38b7bc3b4e7f6926c5d06a7ed84f5c12bcbe5d41ab3ff6990` |
| `results/yolo_runs/stage2_v6/stage2_v6_yolov8n.onnx` | 冻结 ONNX 参考（NPU 1:1 比对基准） | 仅 PC | 12753071 | `45cd906ae89d81fc03ed3f19348b5ad397568c5f2f968df4905e403ddd89a900` |
| `results/yolo_runs/stage2_v6/stage2_v6_best.pt` | 训练权重（再导出用） | 仅 PC | 6507178 | `db212cd2c2cc7e2eab7558a0eaca68df37d16537cd3ca7e944880180d11a2a89` |
| `results/yolo_runs/stage2_v6/rknn_manifest.json` | RKNN 导出清单（类别顺序/量化/工具版本） | 车端 + PC | 2758 | `a4b0e9cd1c9f7bcd08e4a1ae6f8cea24bb99717610e24515b789017fa55086ab` |
| `results/yolo_runs/stage2_v6/model_manifest.json` | 训练与评测清单（val/test AP、ONNX 一致性） | 车端 + PC | 3703 | `ab388cfe55404837e6f9f541db7742d597eef18c1bcd3e4181466a102020e42e` |
| `config/yolo_classes.yaml` | 类别与 target_id 契约 | 车端 + PC | 2193 | `bb5d39afb18e895436c50786ee41985e00313ce88728101f6838bce13a37e3a6` |
| `config/s100_plus_algorithm.yaml` | 融合/NBV 算法配置（rule_cross + heuristic_pose_cost） | 车端 + PC | 1709 | `39598354a2d8c280d6ef171909a173fc37a2457e96ece4623efe41019dd76c6f` |
| `config/s100_plus_nav2_params.yaml` | Nav2 参数（限速/控制器/代价地图） | 车端 + PC | 12022 | `6325f971e9535d494dd4b977815bc8488afd8a5fab4e90f6636dc32d2890726c` |
| `config/s100_plus_ekf.yaml` | EKF 融合参数（/odom_combined 来源） | 车端 + PC | 5021 | `74744143116066e31cc4c4d54c9c2aed484aff2b2c880d004e3ae2b08d522e0e` |
| `profiles/wheeltec_s100_plus.yaml` | Capability Profile（外参/限速/话题） | 车端 + PC | 7892 | `dc1fb99cdd6788969e69bd1951351c8c95e91c577015140fd724b43efcccb346` |
| `data/checklist_venue.yaml` | 决赛场地巡检清单 T1–T5 | 车端 + PC | 3205 | `3e2294c249069d8742287c546b0cb3a16c244b4b97d7ddef93c12b2cc91bb73b` |
| `data/checklist_dorm.yaml` | 宿舍实测清单（真机采图与回归用） | 车端 + PC | 3263 | `8a986b992ee190263051c005bf60d524dec694c67501a18268045ea9ab70f39d` |
| `maps/dorm_map.yaml` | 现役地图元数据 | 车端 + PC | 126 | `8c9157a910018af5ba03681df8ac78d611a35d74c30688968d9355e7f26f1658` |
| `maps/dorm_map.pgm` | 现役地图栅格 | 车端 + PC | 11604 | `611bdb1e40042db9882ef1fe08b0bc1e4cd253a24a56b36a2b2642417f8c51c1` |

## 三、模型

| 项 | 值 |
| --- | --- |
| 运行集 | `stage2_v6` |
| 类别（顺序即输出通道） | cup_dry / fallen_cup / water_spill / floor_obstacle / power_off / power_on / person_lying / passage_blocked |
| 输入 | [640, 640] |
| 量化 | `hybrid_head_int8_fp16_tail`（rknn-toolkit2 2.3.2） |
| mAP50（val / test） | 0.9129 / 0.7829 |
| NPU 解码置信度（CLI 默认） | 0.45（`scripts/evibot_control_server.py --conf-threshold`，出框门槛） |
| 规则确认阈值 | 0.85（`rules.MIN_VISUAL_CONFIDENCE`，结案门槛，与出框门槛是两个量） |

## 四、决策阈值（`src/agent/rules.py` 实际取值）

| 常量 | 值 |
| --- | --- |
| `MAX_OCCLUSION` | `0.2` |
| `MIN_VISUAL_CONFIDENCE` | `0.85` |
| `MIN_L1_CONFIDENCE` | `0.9` |
| `MIN_L2_CONFIDENCE` | `0.92` |
| `DS_CONFLICT_LIMIT` | `0.35` |
| `MAX_EXPLORATION_BUDGET` | `3` |
| `MAX_APPROACH_ATTEMPTS` | `2` |
| `HUMAN_MIN_CONFIDENCE` | `0.8` |
| `GAS_NORMAL_PPM` | `50.0` |
| `algorithm_version` | `chapter5-table-v1` |
| `spec_reference` | `docs/chapter5_algorithm_design.md@56cb685` |

## 五、交付范围（`data/checklist_venue.yaml`）

| 项 | 名称 | 场景 | target_id | 最低等级 | 交叉源 | 坐标状态 |
| --- | --- | --- | --- | --- | --- | --- |
| T1 | 过道地面散落物 | living_room | `floor_obstacles` | L0_掠过 | — | `placeholder_pending_slam_map` |
| T2 | 餐桌旁倾倒一次性水杯 | dining_area | `fallen_cup` | L1_抵近 | — | `placeholder_pending_slam_map` |
| T3 | 便携电器/带灯排插功耗交叉 | living_room | `heater_appliance` | L2_交叉 | iot_smart_plug_power | `placeholder_pending_slam_map` |
| T4 | 宿舍桌面/卧床人员卧姿核查 | bedroom_bed | `person_lying` | L2_交叉 | ask_human_voice | `placeholder_pending_slam_map` |
| T5 | 通道净空与椅背悬空阻断 | dining_passage | `corridor_passage` | L1_抵近 | — | `placeholder_pending_slam_map` |

## 六、未决项（冻结时已知，不得在答辩中隐去）

- profile.calibration_status = `pending_hardware`（外参/制动距离未全量标定）
- profile.power.low_voltage_warn_v = `null`（待实测放电曲线或确认供方阈值）
- 巡检航点仍为 placeholder（到赛场 SLAM 后重标）：T1、T2、T3、T4、T5
- 类别 `passage_blocked` 在独立测试集无标注框，视觉判据未经验证
- 独立测试集 AP50 低于 0.60 的类别：power_off=0.332、power_on=0.497
- 离线 ASR/语音控制器（audio_debug/）不在仓库内，G5 离线语音需车端单独冻结
- 整机开机自启未覆盖 ROS/底盘/Nav2/控制后端（车端重启后仅 evibot-voice.service 自启）
- 本地提交领先 origin/main 2 个提交（尚未推送），远端暂无该基线备份

## 七、依赖

车端 `python3 -m pip freeze` 共 **173** 个包，清单 SHA256 `491299803527a1ab58213205760f0396339b3ccc703abbb57a4de01ed7843a58`（全文见 JSON `dependencies.packages`）。

关键运行时：

| 包 | 版本 |
| --- | --- |
| `Pillow` | `9.0.1` |
| `PyYAML` | `5.4.1` |
| `numpy` | `1.21.5` |
| `pytest` | `6.2.5` |
| `requests` | `2.25.1` |
| `rknn-toolkit-lite2` | `本地 wheel` |
| `websockets` | `9.1` |

## 八、复核方法

```bash
# PC：校验全部冻结件（含 .onnx/.pt 再导出源）
python scripts/freeze_manifest.py --check docs/freeze/freeze_manifest_20261130.json

# 车端：只校验部署子集（.onnx/.pt 不在车上）
python3 scripts/freeze_manifest.py --check docs/freeze/freeze_manifest_20261130.json --scope robot
```

> 两处都会核对：冻结提交之后 `src/config/data/profiles/maps/scripts` 是否被改动（只看 docs/tests 不算漂移）。

> 到赛场重标航点、重跑 SLAM 或替换模型后，必须重新生成本清单并记录变更原因（G5 要求）。

