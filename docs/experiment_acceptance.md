# D4 实验材料接收检查

入口：`python -m analysis.check_experiments`。本工具读取完整运行 JSON，复用现有指标计算与配对检查，另行输出待补清单；不修改原日志、真值、指标或图表，也不执行 ROS/Gazebo。

## 检查内容与范围

- 每个模式、代码来源、配置和算法版本组独立核对，不跨版本凑三组。
- 运行时版本须明确；跨组重复run_id无法唯一关联旁路材料时，需分别检查各组。
- 每轮包含12项记录，顺序与导出的清单一致，两种策略满足现有元数据配对要求。
- 至少3种成对记录的场景内容。仅更改 seed、世界文件名或布局编号不会增加数量。
- 运行起止时间有效且不重叠，初始机器人位姿字段有效。本项目按串行交付检查。
- 每轮具有可定位、SHA-256匹配的复位与世界加载证据文件。reset_verified=true 本身不能代替文件。
- 指标缺真值、报警标注或报警结局时列为待补。明确无适用样本时保留 no_applicable_items，不补0。

状态 `needs_data` 表示存在缺项；`ready_for_review` 仅表示材料可交人工审核，**不代表物理实验或识别准确率已经验收通过**。不同世界文件哈希仅证明记录的内容版本不同，仍需人工对照SDF/布局图确认实际布置变化；证据文件哈希也只能核对内容一致性，不能证明复位动作或文件内容真实。

当前业务判据与六工具接口不变。本工具中的3布局与12项是本项目交付要求，不是新增的算法阈值。

## 先查看缺什么

在仓库根目录执行，输入目录中仅放本次希望核对的原始运行JSON：

```powershell
.\.venv\Scripts\python.exe -m analysis.check_experiments results/analysis_review/raw_runs_serial --output results/analysis_review/acceptance_01
```

队长Linux环境将解释器部分改为 `python3`。输入也支持多个原始JSON或目录，不递归扫描子目录。输出目录必须不存在；复跑换新名称。

输出包括：

- `report.md`：按运行与组别列出待补材料、重复布局与统计说明。
- `checks.json`：机器可读状态、原因码、种子与记录布局数量，并保留输入文件和旁路清单的SHA-256。

命令退出码：0=材料可交人工审核，1=已生成待补清单，2=参数或输入错误。退出码1不是工具崩溃，应打开 report.md 看缺项。

## 补充材料的组织方式

已有raw JSON保留原样。将复位、世界加载日志另存为证据文件，并在旁路清单中使用真实run_id对应到每轮：

```text
batch_01/
  raw_runs/                  # 原始运行JSON
  evidence/
    reset_A.txt
    loaded_world_A.txt
    reset_B.txt
    loaded_world_B.txt
  evidence.json
```

`evidence.json` 模板如下。run_id和SHA-256须替换为真实值，不能直接使用占位符：

```json
{
  "runs": {
    "实际运行JSON中的run_id": {
      "reset": {
        "path": "evidence/reset_A.txt",
        "sha256": "该文件的64位小写SHA-256"
      },
      "world_load": {
        "path": "evidence/loaded_world_A.txt",
        "sha256": "该文件的64位小写SHA-256"
      }
    }
  }
}
```

每轮都需要对应条目。引用路径相对于 evidence.json 所在目录，只允许该目录及其子目录中的文件；不接受绝对路径、越界路径或哈希不匹配文件。复位日志应保留运行对应关系、复位操作、机器人与目标初始状态；世界加载材料应能对应实际加载的世界版本与布局。具体内容由队长采集并人工审阅，不由本工具生成。

Windows可用 `Get-FileHash -Algorithm SHA256 文件路径` 获取哈希并转成小写；Linux可用 `sha256sum 文件路径`。

```powershell
.\.venv\Scripts\python.exe -m analysis.check_experiments results/analysis_review/batch_01/raw_runs --evidence results/analysis_review/batch_01/evidence.json --output results/analysis_review/acceptance_02
```

旁路材料不用于修改报警结局。缺少报警结局时需补独立事件与结果采集，必要时重新导出为新运行文件；不能仅因等级为L2而认定已消解误报。

## 布局如何记录

推荐场景字段包含实际世界文件的 `world_sha256`。若同一个世界文件由外部操作调整物体布局，可在导出时另加显式几何：

```json
{
  "layout_state": {
    "models": {
      "obstacle_box_corridor": {"x": -1.0, "y": -1.2, "z": 0.15, "yaw": 0.2}
    }
  }
}
```

此对象位于原始运行的 scenario 内，坐标必须有限，包含x/y/yaw，z可选。应记录实际布局物体，不把机器人微小定位抖动、随机编号或文字说明当布局变化。新增此字段时由导出器计算完整场景指纹，不事后改写旧文件。声明的数据仍需与加载和复位材料交叉审阅。

## 本次本地验证

10月31日对队长 `ce129e4` 的24条串行记录执行检查，当前仍为 needs_data：1/3种成对记录布局、两轮复位与世界加载材料缺失、两轮误报结局缺失。原始指标与配对状态没有被改变。

新增21项回归检查，包括正向完整材料、只改seed、跨组凑数量、并行时间重叠、缺失运行时、报警结局缺失、证据文件哈希/路径错误及旁路run_id歧义。全量217项测试通过（Python 3.12.14）；Python 3.8仅作语法检查，没有运行该解释器或新仿真。

最终本地结果：`results/analysis_review/d4_readiness_verified_20261031/report.md`。这份自动产物位于忽略目录，不随代码自动推送。数据齐全并经人工确认后，继续用现有 `analysis.analyze_batch ... --plots` 生成图表；本检查器不自动宣布D4实测完成。
