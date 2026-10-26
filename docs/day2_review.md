# 第二阶段本地验收预览

状态：本地预览已由用户确认。开发分支为 `feat/agent`，基于队长的 `12cf6e7`，不修改或合并到 `main`。

## 结果

| 场景 | 输出 | 核验点 |
|---|---|---|
| 入户门清晰观察 | L0 | 直接结案，保留第一天入口 |
| 入户门初次遮挡 | L1 | 换视角后观察充分 |
| 燃气灶反光 | L2 | 变焦为 knob_off，IoT 8 ppm，低于 Golden Case 的 50 ppm |
| 静止人员无应答 | L3 | 保留最低等级限制与问询失败证据 |

测试：Python 3.12.14 / pytest 8.4.2，89 项通过。新增模块按 Python 3.8 语法检查，未运行 Python 3.8 解释器。六工具签名不变，接口、正式清单、硬件 profile、仿真适配层和已有仿真结果均未修改。

## 本地查看

```powershell
$env:PYTHONUTF8 = '1'
.\.venv\Scripts\python.exe -m src.agent.run --scenario all --summary --log results/day2_review.jsonl
.\.venv\Scripts\python.exe -m pytest -q
```

每次运行向日志追加四条记录。`details.trace` 可查看每一步工具输入/返回值，`reason_codes` 可查看失败或缺失规则。

主要代码：`src/agent/agent.py` 主循环；`rules.py` 判据；`scenarios.py` 场景；`src/robotclaw/mock_claw.py` 顺序响应；`tests/test_agent_flow.py` 全链路测试。VS Code F5 配置及调试说明见 [local_development.md](local_development.md)。

## 待队长确认

- 遮挡 `< 0.20` 与原骨架 `0.25` 的差异；变焦清晰度尚无标定阈值。
- 除燃气 Golden Case 外，其他 IoT 和住户回答的业务判据未明确，当前输出未确认，不自动解释为正常。
- 正式 B1 配置含燃气和烟感两源，因烟感判据缺失，本版本不会直接判 B1 已完成 L2。演示 L2 使用独立 Golden Case 测试项。
- 时间预算与信息增益公式未交付，本轮只落实已有的两次抵近上限和有限信源遍历。
- 队长旧仿真结果中 D3 曾被判 L1，本轮已修复最低等级约束；原 `results/metrics.json` 保留，需队长重新集成运行才能得出新指标。
