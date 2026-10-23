# 纯 Python L0：运行与调试

## 环境与运行

需要 Python 3.10+。在仓库根目录创建环境并安装测试依赖：

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
```

已有 `.venv` 时直接运行：

```powershell
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe -m src.agent.run
.\.venv\Scripts\python.exe -m pytest -q
```

Linux/macOS 使用 `.venv/bin/python` 替换上述解释器路径。L0 决策只依赖标准库；YAML、数据分析等功能的依赖另见 `requirements.txt`。

可指定日志路径：

```powershell
.\.venv\Scripts\python.exe -m src.agent.run --log results/debug_l0.jsonl
```

默认日志为 `results/l0_run.jsonl`，UTF-8 编码，每次追加一条 JSON 记录，包含证据等级、来源、置信度、时间戳及 `details.observation` 原始观察。

## 调试入口

- `src/agent/run.py::run_l0`：配置 mock 观察与独立测试任务。
- `src/agent/agent.py::satisfied`：检查最低等级、观察有效性、遮挡率、置信度及正常状态。
- `src/agent/agent.py::_emit`：输出证据并检查工具是否接受记录。
- `src/robotclaw/mock_logging.py::emit_evidence`：序列化并追加日志。

VS Code 选择 `.venv` 解释器，在上述位置设置断点，用 Python 调试器的模块模式启动 `src.agent.run`，工作目录设为仓库根目录。针对单个用例进入调试：

```powershell
.\.venv\Scripts\python.exe -m pytest tests/test_agent_l0.py -x --pdb
```

预期输出为测试项 `demo_A1_L0` 的 `L0_掠过`，置信度 `0.96`。若出现导入错误，检查是否在仓库根目录运行；若输出被拒绝，检查 `emit_evidence()` 的返回值；若日志写入失败，检查目标目录权限。

## 判据来源与待确认差异

接口仍标记为草案；本阶段未修改接口、正式清单或硬件 profile。

- 遮挡阈值：原骨架说明为 `< 0.20`，实现却只拒绝 `> 0.25`。当前采用与 Golden Case 1 一致的 `< 0.20`，待接口冻结时确认。
- 置信度阈值：`>= 0.85`，沿用原骨架；已修复 `and/or` 优先级导致低置信度 `clear` 误通过的问题。
- `normal`/`clear` 按完整状态匹配，避免 `abnormal`/`unclear` 被当正常。入户门另按 Golden Case 1 的 `door_closed` + `door_state=closed_and_locked` 接受。其他目标的状态映射留给后续正式规则。
- 只有明确允许 L0 的测试项能在 L0 结案；未知、缺失或更高最低等级均拒绝。
- **正式 12 项清单没有允许 L0 的项。** Golden Case 1 却演示 A1→L0。为保留正式清单要求，入口使用独立的 `demo_A1_L0` 测试项，不把正式 A1 的 L1 要求改为 L0。

## 验证范围

`pytest` 共 34 项通过：队长原有 6 个契约测试、3 个 Golden Case，以及新增 25 个 L0 决策/日志用例。新增测试实际调用 Agent，并检查质量边界、最低等级、导航失败、输出失败和重复运行。

原 Golden Case 手工构造证据输出，并未验证 Agent 全链路。本阶段仅验收 L0；L1/L2/L3 的最低等级约束、交叉信源语义、抵近次数上限仍待实现和验证。未进行 ROS/Gazebo 集成。

## Git 协作

只在 `feat/agent` 开发、提交和推送，不直接修改或推送 `main`，不自行合并主线。`.venv`、`.local-backup` 和本地 JSONL 日志不提交。
