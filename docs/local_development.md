# Windows 纯 Python 开发：首个 L0 闭环

## 已完成

2026-10-23，已从 `brojusthavefun/evibot` 获取 `main` 提交 `0f8ae944b13c4a5eaedb7cc2ae37e6dae930fda4`，在本地 `feat/agent` 开发。

原先未提交的演示代码已完整备份至 `.local-backup/initial-l0/`，不进入团队仓库。原有桌面任务说明未改动。项目 `.venv` 保留；不提交虚拟环境和本地日志。

运行链：`MockRobotClaw` 预设观察 → `EvidenceAgent.run()` 实际决策 → `emit_evidence()` → UTF-8 JSONL 日志。日志保留原始观察、证据来源、置信度和时间戳。

## 直接运行

在 VS Code 中打开 `C:\Users\jay\Documents\ChatGPT\eviBot` 文件夹，在 PowerShell 终端运行：

```powershell
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe -m src.agent.run
.\.venv\Scripts\python.exe -m pytest -q
```

日志：`results/l0_run.jsonl`，每次运行追加一行。

新机器安装 Python 3.10+ 后：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

第一步的决策循环只需标准库；`pytest` 用于测试。仓库 `requirements.txt` 另含后续 YAML、数据分析等依赖，需要使用对应功能时再安装。本机 Python 3.12.14，Git 2.53.0，VS Code 1.135.0；系统 `python` 商店入口不可用，所以示例直接指定 `.venv` 解释器。VS Code 中选择 `.venv\Scripts\python.exe`，如提示缺少 Python 扩展，再安装 Microsoft Python 扩展。

## 用智能车工程理解

| 当前工程 | 智能车开发类比 |
|---|---|
| `src/robotclaw/interface.py` | 队长提供的头文件和结构体，接口不能随意改 |
| `MockRobotClaw.preset_observes` | 台架给传感器喂固定信号 |
| `EvidenceAgent.satisfied()` | 判断当前采样能否满足状态转换条件 |
| `EvidenceAgent.run()` | 主循环：移动、采样、判定、输出 |
| `LoggingMockRobotClaw` | 把输出保存成可回放的串口记录 |
| `pytest` | 自动输入边界信号并核对结果 |
| `.venv` | 工程专属工具链和依赖库 |
| `feat/agent` | 自己的开发线；commit 是本地存档，push 才同步给队友 |

## 判据来源与待确认差异

目前仓库接口本身仍标记为草案；本阶段按仓库文件实现，未修改接口、正式清单或硬件 profile。

- `src/agent/agent.py` 的说明写遮挡 `< 0.20`，原实现却只拒绝 `> 0.25`。当前采用更严格的 `< 0.20`，与原 Golden Case 1 的质量检查一致，等待队长冻结时确认。
- 置信度采用队长骨架中的 `>= 0.85`；修复 `and/or` 优先级导致低置信度 `clear` 误通过的问题。
- `normal`/`clear` 按完整状态匹配，避免 `abnormal`/`unclear` 被当正常。入户门另按 Golden Case 1 的 `door_closed` + `door_state=closed_and_locked` 接受。其他目标的状态映射留给后续正式规则。
- 只有明确允许 L0 的测试项能在 L0 结案；未知、缺失或更高最低等级均拒绝。
- **正式 12 项清单没有允许 L0 的项。** Golden Case 1 却演示 A1→L0。为保留正式清单要求，入口使用独立的 `demo_A1_L0` 测试项，不把正式 A1 的 L1 要求改为 L0。

## 验证范围

`pytest` 共 34 项通过：队长原有 6 个契约测试、3 个 Golden Case，以及新增 25 个 L0 决策/日志用例。新增测试实际调用 Agent，并检查质量边界、最低等级、导航失败、输出失败和重复运行。

队长原 Golden Case 是手工构造证据输出，不能单凭它通过就声称决策程序完成 L1/L2/L3。本阶段只验收 L0；原有后续分支仍待实现和验证，尤其是最低等级约束、交叉信源语义、抵近次数上限。没有进行 ROS/Gazebo 集成。

## Git 协作

所有开发、提交和推送均在 `feat/agent` 分支进行，不直接修改或推送 `main`，不自行合并到主线。查看当前状态：

```powershell
git status --short --branch
git diff
```

后续提交只面向 `feat/agent`，不直接推 `main`。不要将 `.local-backup`、`.venv` 或本地运行日志提交给队友。
