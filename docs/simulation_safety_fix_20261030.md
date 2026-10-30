# 仿真验收问题修复：导航、变焦、运行隔离与指标导出

发布范围：仅 `feat/agent`；需要队长在 Gazebo 上复测。原始问题与数据见 [10 月 30 日验收报告](simulation_data_review_20261030.md)。

## 修复范围

本轮按用户要求修复验收中可在本地处理的代码问题。`sim_claw.py` 和 `run_sim_inspection.py` 以队长 `ab54cba` 最新版本为基准准备补丁，保留其拓扑导航与避障实现；没有把旧版仿真适配器覆盖到最新主线上。六工具签名、主线、历史实验文件、正式清单及硬件参数未改。

| 问题 | 修复后的行为 |
|---|---|
| 反应式导航忽略子路点失败 | 任一子路点失败即停止后续导航，返回 reached=false 和实际位姿；正常返回、失败和异常路径均发送停止命令 |
| 导航末端误报成功 | 按队长原有位置 <0.28 m、朝向 <0.22 rad 的容差复核末端；不通过则返回失败，处理角度跨越 ±π 的情况 |
| 变焦固定产生 clear/0.92 | 当前适配器未实现实际裁剪与检测，明确返回 is_valid=false、空 detections、zoom_detector_unavailable；不生成虚假 crop_path。以后接入真实检测器才能恢复有效变焦 |
| 同机 A/B 同时控制同一机器人 | 新增主机级 OS 文件锁，同一 ROS Master 的本工具运行互斥；其他进程仍需遵守同一运行入口 |
| 用全部 L3 计召回并截断到 100% | runner 统一调用现有分析器，通过真值要求未确认与实际 L3 的交集计算，不截断结果掩盖错误 |
| B1 一到 L2 就自动标注误报消解 | 不再从等级推导报警结局；缺独立结局时指标为 null/missing_alarm_outcomes。只有显式提供的布尔结局才可计算 |
| 静默覆盖原始日志与 metrics.json | 已有同名输出在机器人连接前拒绝；以完整 raw JSON 为唯一运行输出，不改写历史 metrics.json |
| 静默离线推演冒充仿真 | 未连接默认报错；只有明确 --allow-offline 才允许导出 mode=offline |
| 缺少代码和执行环境记录 | 开始前记录源码指纹，导出世界文件 SHA-256、运行起止时间、初始机器人/模型位姿、锁作用域及脚本信源性质 |

原始日志未被修改，也没有重写旧图表或将旧 91.67% 改成估计的新数值。有效变焦未实现时，系统可能输出更多 L3，这是保留不确定性的预期行为。

## 本地验证

- 当前开发分支全量测试：**196 passed**，含新增 21 项安全回归；Python 3.12.14。
- 回归包含真实子进程互斥、不同 Master 区分、进程退出/异常释放锁、导航失败与末端超差、无效变焦不能让 Agent 结案，以及指标反例与旧文件保护。
- 针对队长原始 `ab54cba` 另建隔离代码副本，只应用本补丁，不替换其 Agent/rules；确认从隔离副本导入代码后，同一组 **21 项回归通过**。
- 补丁在队长版本上通过 `git apply --check`。Python 3.8 仅作语法兼容检查，未在该解释器或真实 ROS/Gazebo 上执行。

## 队长如何接收

本次两分支的 Agent/rules 仍有正式策略差异，不能用整个旧分支覆盖队长最新实现。可先审阅本地生成的定向补丁：

`results/analysis_review/sim_fix_20261030/captain_fix.patch`

该补丁相对于 `ab54cba`，仅包含：

- `src/robotclaw/sim_claw.py`
- `src/sim/run_sim_inspection.py`
- `analysis/export_run.py`
- 新增 `analysis/simulation_guard.py`
- 新增 `tests/test_simulation_safety.py`

上述本地补丁位于忽略目录，不随代码推送。队长也可以在自己的修复分支中，从 GitHub 的 feat/agent 提取这五个文件相对于 ab54cba 的定向补丁（Linux）：

```bash
git fetch origin feat/agent
git diff ab54cba origin/feat/agent -- src/robotclaw/sim_claw.py src/sim/run_sim_inspection.py analysis/export_run.py analysis/simulation_guard.py tests/test_simulation_safety.py > /tmp/evibot_sim_safety.patch
git apply --check /tmp/evibot_sim_safety.patch
git apply /tmp/evibot_sim_safety.patch
python3 -m pytest tests/test_simulation_safety.py -q
```

请在个人修复分支操作，由队长决定最终集成。若当前基准已变化，先检查冲突，不强制应用；这里不要求合并整个 feat/agent，也不覆盖队长当前的 Agent/rules。

## 队长机器上的运行方式

在项目根目录、ROS/Gazebo 已启动且场景复位后执行（Linux）：

```bash
python3 -m src.sim.run_sim_inspection --strategy fixed_glance --seed 0 --world-file src/sim/worlds/evibot_house.world --output results/analysis_review/retest_01/raw_runs
```

第一轮完成后由队长复位 Gazebo 场景与机器人，核对相同初始状态，再执行：

```bash
python3 -m src.sim.run_sim_inspection --strategy evidence --seed 0 --world-file src/sim/worlds/evibot_house.world --output results/analysis_review/retest_01/raw_runs
python3 -m analysis.analyze_batch results/analysis_review/retest_01/raw_runs --output results/analysis_review/retest_01/report --plots
```

这两条运行命令必须串行，不能在后台并行启动。旧输出已存在时换新目录，不能删除旧记录来掩盖重跑。其他两组需真正调整布局并记录配置，再使用对应种子标签；seed 参数本身不负责改变 Gazebo。

## 仍需现场完成的事项

本机只具备纯 Python 环境，未运行实际仿真，以下不能用单测代替：

1. 验证导航在真实位姿反馈下正确停止，确认 ROS 坐标系与到达容差。
2. 复位并串行重跑受影响的 seed=0 A/B，补另外两组布局结果。
3. 安装实际裁剪/检测实现前，变焦保持不可用；如继续使用 IoT/语音脚本输入，文档应明确标为混合验证。
4. 提供独立报警来源与结局证据，才能报告误报消解比例；缺少时如实留空。
5. 核对世界文件确实是已加载版本，并保留场景复位记录。导出的 reset_verified 固定为 false，不会凭初始位姿快照自动认定已复位。

互斥锁仅覆盖同一主机、相同 Master 地址下使用本入口的进程，无法阻止另一台主机、不同地址别名或其他控制器发布命令。跨主机协作和物理隔离仍需队长协调。元数据 paired 也仍只表示文件可比条件，不能替代现场实验独立性证明。
