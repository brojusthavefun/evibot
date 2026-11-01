# 第 5 章 算法设计：证据驱动的主动巡检与视点决策

> **核心立意**：家庭巡检最大的风险不是“看不见”，而是“以为自己看见了”。传统巡检机器人将单次远距抓拍未报错直接等同于“安全”，导致关键漏检被伪装成正常。EviBot 将“确认（Confirmation）”作为一等公民，建立覆盖 **L0 掠过、L1 抵近、L2 交叉、L3 未确认** 的全闭环四级证据链与有界代价下的 Next-Best-View（NBV）主动感知决策机制。

---

## 5.1 Next-Best-View (NBV) 视点信息增益与可见性模型

在家庭三房间巡检过程中，单重视角常受到玄关墙体、餐桌底座、逆光强反光以及相机视场角（FOV）的物理约束限制。EviBot 引入基于几何可见性先验、香农信息熵与底盘运动代价约束的主动视点选择策略（Next-Best-View, NBV）。

### 5.1.1 状态不确定性与信息熵度量
设巡检项 $i$ 关联目标物 $X_i$ 的真实安全状态为离散随机变量 $X_i \in \{\text{Normal}, \text{Hazard}\}$，当前证据集下的状态分布为 $P(X_i)$。目标状态的认知不确定性由香农信息熵度量：
$$H(X_i) = - \sum_{x \in \{\text{Normal}, \text{Hazard}\}} P(x) \log_2 P(x)$$

### 5.1.2 物理几何可见性与遮挡度建模（T4 真值与观测质量模型）
设机器人当前位姿为 $\mathbf{p} = (x, y, \theta)$，目标物空间坐标为 $\mathbf{p}_{\text{target}} = (x_t, y_t)$。定义目标相对机器人的欧氏视距 $d = \|\mathbf{p}_{\text{target}} - (x, y)\|_2$ 与视线偏角误差：
$$\Delta \psi = \left| \text{atan2}\left(\sin(\psi_{\text{target}} - \theta),\ \cos(\psi_{\text{target}} - \theta)\right) \right|, \quad \psi_{\text{target}} = \text{atan2}(y_t - y, x_t - x)$$

结合 Capability Profile 中相机水平视场半角 $\Phi_{1/2} = 0.51\text{ rad}$（对应 Orbbec Astra 标称 $58.4^\circ$ 水平 FOV 的半角 $29.2^\circ$）及无云台底盘的对焦几何约束，物理遮挡指数 $O(\mathbf{p}) \in [0, 1]$ 与观测置信度 $C(\mathbf{p})$ 分段建模如下（实现见 [`SimRobotClaw._compute_ground_truth_visibility`](file:///home/tonywu/evibot/src/robotclaw/sim_claw.py#L329-L371)）：

1. **视场外盲区（$\Delta \psi > \Phi_{1/2}$）**：目标偏离相机视锥，完全不可见，$O(\mathbf{p}) = 1.0,\ C(\mathbf{p}) = 0.10$（状态：`out_of_fov`）。
2. **近距下视/对焦盲区（$d < 0.60\text{ m}$）**：由于底盘无俯仰云台（`pan_tilt: none`），贴脸过近导致目标超出垂直视场或最小对焦距离，$O(\mathbf{p}) = 0.35,\ C(\mathbf{p}) = 0.72$（状态：`too_close`）。
3. **最佳确认视距区间（$0.60\text{ m} \le d \le 2.20\text{ m}$ 且 $\Delta \psi \le \Phi_{1/2}$）**：
   $$O(\mathbf{p}) = 0.04 + 0.08 \cdot \frac{\Delta \psi}{\Phi_{1/2}}, \qquad C(\mathbf{p}) = \max\left(0.88,\ 0.98 - 0.10 \cdot \frac{\Delta \psi}{\Phi_{1/2}}\right)$$
   此时满足高质量观测门槛 $O(\mathbf{p}) < 0.20$ 且 $C(\mathbf{p}) \ge 0.85$（状态：`clear_observed`）。
4. **远距衰减与反光模糊区（$d > 2.20\text{ m}$）**：像素分辨率下降且易受环境反光干扰：
   $$O(\mathbf{p}) = \min\big(0.60,\ 0.15 + 0.18(d - 2.20)\big), \qquad C(\mathbf{p}) = \max\big(0.50,\ 0.82 - 0.20(d - 2.20)\big)$$
   此时 $C(\mathbf{p}) < 0.85$（状态：`far_glare_suspected`），强制触发 L1 抵近机动。

### 5.1.3 结合差速运动代价的 NBV 效用函数
设候选抵近视点集合为 $\mathcal{V}_i = \{v_1, v_2, \dots, v_K\}$。对于差速驱动底盘（`mobility: differential`），从当前位姿 $\mathbf{p}_{\text{curr}}$ 机动至候选视点 $\mathbf{p}_v$ 的时间代价为：
$$\text{Cost}(\mathbf{p}_{\text{curr}}, \mathbf{p}_v) = \frac{\|\mathbf{p}_{\text{curr}}^{(xy)} - \mathbf{p}_v^{(xy)}\|_2}{v_{\text{cruise}}} + \frac{|\Delta \theta_{\text{turn}}|}{\omega_{\text{turn}}} + \tau_{\text{dwell}}$$
候选视点 $v$ 的预期信息增益为观测后熵减 $\text{IG}(v) = H(X_i) - H(X_i \mid Z_v) \propto (1 - O(\mathbf{p}_v)) \cdot C(\mathbf{p}_v)$。系统按单位代价信息增益比评估最优下一视点（实现见 [`src/agent/nbv.py`](file:///home/tonywu/evibot/src/agent/nbv.py)）：
$$v^* = \arg\max_{v \in \mathcal{V}_i} \frac{\text{IG}(v)}{\text{Cost}(\mathbf{p}_{\text{curr}}, \mathbf{p}_v)}$$

> **工程落地衔接说明**：在初赛固定户型仿真中，系统基于上述 NBV 效用函数对各目标的候选抵近位姿完成先验评估与优选排序，并将最优候选序列固化于 [`data/checklist_12.yaml`](file:///home/tonywu/evibot/data/checklist_12.yaml) 的 `alt_views` 列表中供运行时主循环（见 5.5 节）高效按序遍历；在决赛面对临时障碍物或未知场地时，[`src/agent/nbv.py::score_views`](file:///home/tonywu/evibot/src/agent/nbv.py#L81-L108) 则直接作为在线圆周候选视点采样的实时评分引擎（详见 8.2.3 节）。

---

## 5.2 四级证据链状态机与严格判据契约

EviBot 摒弃传统“未检出异常即正常”的二元逻辑，严格实行四级证据递进状态机（实现见 [`src/agent/agent.py`](file:///home/tonywu/evibot/src/agent/agent.py) 与 [`src/agent/rules.py`](file:///home/tonywu/evibot/src/agent/rules.py)）：

```mermaid
stateDiagram-v2
    [*] --> Nav_Init: 读取巡检项 item 与 min_level
    Nav_Init --> L3_Unconfirmed: 最低等级未知 或 初始导航不可达 (initial_navigation_failed)
    Nav_Init --> Observe_Init: move_to(item.pose) 成功到达

    Observe_Init --> L0_Glance: minimum_rank == 0 且 observation_normal 为真
    Observe_Init --> L1_Approach_Loop: 遮挡 >= 0.20 / 置信度 < 0.85 / minimum_rank >= 1

    state L1_Approach_Loop {
        [*] --> Try_Alt_Views: 遍历 alt_views (最多 MAX_APPROACH_ATTEMPTS = 2 次)
        Try_Alt_Views --> Try_Zoom: 换视角后仍未取得充分正常视觉证据
        Try_Alt_Views --> View_Clear: 换视角取得 observation_normal (O < 0.20, C >= 0.85)
        Try_Zoom --> View_Clear: zoom_in 满足 zoom_normal (sharpness > 0, C >= 0.85)
        Try_Zoom --> View_Insufficient: 变焦失败或仍模糊
    }

    View_Clear --> L1_Approach: minimum_rank <= 1 且无视觉冲突 (_visual_conflict == False)
    View_Clear --> L2_Cross_Verify: minimum_rank >= 2 (强制要求多源交叉互验)
    View_Insufficient --> L2_Cross_Verify: 尝试调取交叉信源补足审计记录

    state L2_Cross_Verify {
        [*] --> Query_Sources: 遍历 cross_sources (query_iot / ask_human)
        Query_Sources --> Sources_Aligned: 全部信源未过期且符合安全阈值区间
        Query_Sources --> Sources_Failed: 存在冲突 / 超时无应答 / 过期 / 规则缺失
    }

    Sources_Aligned --> L2_Cross: minimum_rank == 2 且具备正常视觉证据且无冲突
    Sources_Aligned --> L3_Unconfirmed: minimum_rank == 3 (如 D3 强制人工确认) 或无正常视觉证据
    Sources_Failed --> L3_Unconfirmed: 显式标记 reason_codes 并保全证据升级人工

    L0_Glance --> [*]: emit_evidence(L0_掠过)
    L1_Approach --> [*]: emit_evidence(L1_抵近)
    L2_Cross --> [*]: emit_evidence(L2_交叉)
    L3_Unconfirmed --> [*]: emit_evidence(L3_未确认, confidence=0.0)
```

### 四级证据评定准则与代码级阈值对照表

| 证据等级 | 枚举值 (`EvidenceLevel`) | 准入条件与数学判据（对齐 [`rules.py`](file:///home/tonywu/evibot/src/agent/rules.py)） | 输出置信度计算规则 | 典型对应巡检项 |
|:---:|:---:|:---|:---|:---|
| **L0** | `L0_掠过` | $\text{rank}(L_{\min}) = 0$，且初始视点满足 $O < 0.20$、$C \ge 0.85$、状态标签正常 | $\min_{d \in \text{det}} C(d)$ | `demo_A1_L0`（Golden Case 1 基准用例） |
| **L1** | `L1_抵近` | $\text{rank}(L_{\min}) \le 1$，经 $\le 2$ 次抵近换位或 1 次 `zoom_in`（清晰度 $S \in (0, 1]$）取得 $O < 0.20,\ C \ge 0.85$ 正常证据，且无历史高质量异常冲突 | 所有有效正常视觉证据中的最低置信度（保守下界原则） | `A1` 入户门、`A2` 窗户、`C1` 地面障碍、`C2` 走廊净空、`E1` 水槽 |
| **L2** | `L2_交叉` | $\text{rank}(L_{\min}) = 2$，具备有效正常视觉证据、无视觉冲突，且 `cross_sources` 中**全部**异构信源满足非过期（`stale=False`）与安全物理区间 | 保留有效正常视觉证据置信度下界（不因 IoT 虚增分数） | `B1` 燃气灶、`B2` 电器功率、`C3` 烟雾明火、`D1` 客厅人员、`D2` 卧床在位、`E2` 照明空调 |
| **L3** | `L3_未确认` | ① $\text{rank}(L_{\min}) = 3$（本质不可确认项）；或 ② 导航不可达；或 ③ 抵近后视觉仍不充分；或 ④ 视觉与多模态信源冲突/超时无应答 | 强制置为 **`0.0`**（代表“未形成确定性安全结论”，绝不代表风险为 0） | **`D3` 人员长时间静止无应答**，以及任何受阻/传感器冲突场景 |

---

## 5.3 多模态交叉验证规则与冲突消解机制

在 L2 交叉验证阶段，系统拒绝“单一信源掩盖另一信源异常”的危险做法，实行**双向合取验证（Conjunctive Verification）与冲突一票否决制**：

### 5.3.1 多模态传感器安全判据表（[`rules.py::IOT_SPECS`](file:///home/tonywu/evibot/src/agent/rules.py#L71-L130)）
对于巡检项配置的每一个交叉信源 $s \in \text{cross\_sources}$，必须同时满足数据时效性（`stale == False`、`timestamp > 0`、`error_message == None`）与如下物理量安全区间：

* **厨房燃气浓度（`B1: iot_gas_sensor`）**：量纲 `ppm`，安全判据 $0 \le v_{\text{gas}} < 50.0\text{ ppm}$。
* **大功率电器智能插座（`B2: iot_smart_plug_power`）**：量纲 `watt`，待机安全判据 $0 \le v_{\text{power}} \le 15.0\text{ W}$。
* **厨房复合烟温传感（`C3: iot_smoke_sensor` + `iot_temp_sensor`）**：烟雾浓度 $0 \le v_{\text{smoke}} \le 20.0\text{ ppm}$ **且** 环境温度 $10.0 \le v_{\text{temp}} \le 42.0\ ^\circ\text{C}$（用于排除烹饪水蒸气引发的视觉误报）。
* **智能床垫在床压力（`D2: iot_bed_pressure`）**：量纲 `state`，在床状态 $v_{\text{bed}} = 1.0$。
* **照明与空调网关状态（`E2: iot_light_switch` + `iot_ac_status`）**：量纲 `state`，关闭状态 $v_{\text{light}} = 0.0$ **且** $v_{\text{ac}} = 0.0$。
* **双向语音交互核验（`D1/D2: ask_human_voice`）**：要求 `no_response == False`、语音识别置信度 $C_{\text{human}} \ge 0.80$，且应答语义包含安全确认词（`“正常” / “无需担心” / “没事”`）且不含异常否定词（`“不适” / “异常” / “不舒服” / “救命”`）。

### 5.3.2 冲突仲裁与保守置信度传播
1. **高质量视觉冲突锁定（[`_visual_conflict`](file:///home/tonywu/evibot/src/agent/agent.py#L101-L106)）**：若任意一次满足质量门限（$O < 0.20,\ C \ge 0.85$）的视觉或变焦观测给出了非正常标签（如明确看到 `suspected_flame`），即便后续 IoT 读数低于阈值，系统也判定存在传感器冲突（记录 `visual_conflict`），严禁擦除异常记录，直接升级为 `L3_未确认`。
2. **保守置信度下界传播（[`_normal_visual_confidence`](file:///home/tonywu/evibot/src/agent/agent.py#L94-L99)）**：
   $$C_{\text{final}} = \min_{k \in \mathcal{K}_{\text{normal}}} \left( \min_{d \in \text{detections}_k} C(d) \right)$$
   即输出置信度严格取所有有效正常观测中的最小值，绝不因多次重复观测或调用未标定概率分布的 IoT 读数而人为虚增置信度。

---

## 5.4 形式化终止条件与有界性证明（Bounded Termination Guarantees）

为确保算法在资源受限的嵌入式端侧（RK3588）不会陷入死循环或无限机动，状态机满足以下三条硬性终止不变式：

1. **机动次数严格有界**：每个巡检项初始导航最多调用 `move_to` 1 次，L1 抵近阶段换位尝试次数满足 `approach_attempts <= MAX_APPROACH_ATTEMPTS (2)`，局部变焦 `zoom_in` 最多调用 1 次。
2. **信源查询去重有界**：L2 阶段对 `cross_sources` 自动执行保序去重（`list(dict.fromkeys(...))`），每个异构信源最多查询 1 次。
3. **单调兜底收敛**：令 $S$ 为去重后的配置交叉信源数（当前清单 $S \le 2$），每个巡检项在输出最终证据前的工具调用总数满足 $N_{\text{calls}} \le 1(\text{初始 move}) + 1(\text{初始 obs}) + 2 \times 2(\text{备用换位及观察}) + 1(\text{zoom}) + S = 7 + S \le 9$ 次（结案指令 `emit_evidence` 单独计数，底层通信配合超时机制），且必通过唯一出口 `_finish()` 产出一且仅一条最终 `EvidenceRecord`。

---

## 5.5 核心算法伪代码实现

以下伪代码完整对应 [`src/agent/agent.py`](file:///home/tonywu/evibot/src/agent/agent.py) 中的 `EvidenceAgent` 主循环逻辑：

```python
def run_evidence_loop(item, claw, rules):
    """单条巡检项的有界证据寻优状态机 (对齐 src/agent/agent.py)"""
    trace, reasons, visuals, zooms = [], [], [], []
    
    # 0. 最低证据等级合法性预检
    min_rank = rules.minimum_rank(item)  # L0->0, L1->1, L2->2, L3->3
    if min_rank is None:
        return emit(item, L3_UNCONFIRMED, conf=0.0, reason="minimum_level_missing_or_unknown")

    # 1. 初始巡检位姿导航
    move = claw.move_to(target_pose=item.pose, mode=FAST)
    if not move or not move.reached or move.error_message:
        reasons.append("initial_navigation_failed")
        return emit(item, L3_UNCONFIRMED, conf=0.0, reason="巡检位不可达，升级人工", reasons=reasons)

    # 2. L0 初始观测与判定
    obs = claw.observe(target_name=item.target_id)
    if obs:
        visuals.append(obs)
        if not rules.observation_normal(obs, item):
            reasons.append("visual_insufficient")
    if obs and min_rank == 0 and rules.observation_normal(obs, item):
        return emit(item, L0_GLANCE, conf=min_visual_conf(visuals, zooms), reason="L0 结案")

    # 3. L1 主动抵近换视角与细节变焦 (最多尝试 MAX_APPROACH_ATTEMPTS = 2 次)
    approach_normal = False
    for idx, view in enumerate(item.alt_views):
        if idx >= rules.MAX_APPROACH_ATTEMPTS:
            reasons.append("approach_limit_reached")
            break
        mv = claw.move_to(target_pose=view.pose, mode=CAREFUL)
        if not mv or not mv.reached:
            reasons.append("approach_unreachable")
            continue
        obs_alt = claw.observe(target_name=item.target_id)
        if obs_alt:
            visuals.append(obs_alt)
            if rules.observation_normal(obs_alt, item):
                approach_normal = True
                if min_rank <= 1 and not has_visual_conflict(visuals, zooms, item):
                    return emit(item, L1_APPROACH, conf=min_visual_conf(visuals, zooms),
                                reason="换视角后取得充分正常证据")
                break

    # 若换位后仍未取得正常视觉证据，对候选框执行一次细节变焦
    if not approach_normal and last_valid_bbox(visuals):
        zoom = claw.zoom_in(bbox=last_valid_bbox(visuals))
        if zoom:
            zooms.append(zoom)
            if rules.zoom_normal(zoom, item) and min_rank <= 1 and not has_visual_conflict(visuals, zooms, item):
                return emit(item, L1_APPROACH, conf=min_visual_conf(visuals, zooms),
                            reason="变焦后取得充分正常证据")

    # 4. L2 多源异构交叉验证 (IoT 遥测 + 双向语音问询)
    supported, unresolved = [], False
    for source in unique(item.cross_sources):
        if is_iot_source(item, source):
            iot_res = claw.query_iot(device_id=source, metric=expected_metric(source))
            if iot_res and rules.iot_in_safe_range(iot_res, item, source):
                supported.append(source)
            else:
                unresolved = True
                reasons.append(f"iot_stale_invalid_or_abnormal:{source}")
        elif source == "ask_human_voice":
            question = "您好，请问身体有不适吗？" if min_rank == 3 else "请问现场有异常情况吗？"
            ans = claw.ask_human(question=question, timeout_s=5.0)
            if min_rank < 3 and ans and rules.human_normal(ans):
                supported.append("ask_human_voice")
            else:
                unresolved = True
                reasons.append("human_unavailable_or_uncertain")

    # 5. 冲突仲裁与最终等级收敛
    conf = min_visual_conf(visuals, zooms)
    if not has_visual_conflict(visuals, zooms, item) and conf is not None and min_rank < 3:
        if supported and not unresolved:
            return emit(item, L2_CROSS, conf=conf, reason=f"多模态交叉一致({supported})")

    if min_rank == 3:
        reasons.append("minimum_requires_l3")
    return emit(item, L3_UNCONFIRMED, conf=0.0, reason="证据不足或冲突，升级人工", reasons=reasons)
```

---

## 5.6 两个典型场景的算法机制理论推演（算法设计推演样例，与第 6 章实测闭环步骤相互对照）

### 推演案例 1：厨房燃气灶 `B1`（远视反光疑似火光 $\to$ 变焦确认旋钮 $\to$ 燃气 IoT 互验 $\to$ `L2_交叉`）

| 步序 (`step`) | 调用工具与参数 | 物理动作与环境交互 | 工具返回数据摘要 | 状态机内部判据与流转决策 |
|:---:|:---|:---|:---|:---|
| **Step 1** | `move_to(pose=(5.60, -3.20, 0.0), mode="fast")` | 机器人沿厨房走道抵达灶台正西侧 `0.76 m` 处停稳 | `reached=True, cost=4.1s` | 初始就位成功，准备执行初次观测 |
| **Step 2** | `observe(target_name="gas_stove")` | 广角观察灶台；因窗外阳光在金属面板产生强反光（或最低等级要求 `min_level="L2_交叉"`） | `label="suspected_flame"`（或远视 `occlusion=0.35, conf=0.55`），`bbox=[0.4, 0.4, 0.6, 0.6]` | `minimum_rank(B1) == 2 > 0` 且单视角存疑，不可在 L0/L1 结案，记录 `visual_insufficient` 并进入 `try_approach` |
| **Step 3** | `move_to(pose=(5.60, -2.80, -0.45), mode="careful")` / `zoom_in(bbox=[0.4, 0.4, 0.6, 0.6], level=2.0)` | 机动至侧前方抵近视点并对灶台控制旋钮区域执行 2 倍光学/数字变焦特写 | `sharpness=0.88`, `detections=[{label: "knob_off", conf: 0.91}]`, `is_valid=True` | `rules.zoom_normal` 校验通过（确认旋钮处于垂直关闭位 `knob_off`），但因 `minimum_rank == 2`，继续进入 `try_cross` |
| **Step 4** | `query_iot(device_id="iot_gas_sensor", metric="ppm")` | 通过局域网向厨房天棚燃气浓度传感器请求实时遥测 | `value=8.5, unit="ppm", timestamp=..., stale=False` | `rules.gas_normal` 校验通过（`0 <= 8.5 < 50.0 ppm` 且数据未过期），排除燃气泄漏与明火风险 |
| **结案出口** | `emit_evidence(item_id="B1", level="L2_交叉", ...)` | 生成带完整 4 步审计轨迹 `trace` 的结构化证据记录 | `level="L2_交叉", confidence=0.91, sources=["observe", "zoom_in", "query_iot"]` | **成功消解反光误报，以 `L2_交叉` 高可信结案** |

---

### 推演案例 2：卧室老人异常静止 `D3`（远视模糊 $\to$ 抵近观察 $\to$ 语音问询无应答 $\to$ `L3_未确认`）

| 步序 (`step`) | 调用工具与参数 | 物理动作与环境交互 | 工具返回数据摘要 | 状态机内部判据与流转决策 |
|:---:|:---|:---|:---|:---|
| **Step 1** | `move_to(pose=(2.95, 1.75, 0.54), mode="fast")` | 机器人穿过卧室门洞抵达卧室中部初始观察点（距床中央 `2.25 m`） | `reached=True, cost=3.6s` | 初始就位成功 |
| **Step 2** | `observe(target_name="person_sofa")` | 面向大床观察；因距离 `2.25 m > 2.20 m` 处于远距衰减区 | `label="person_sofa_far_glare_suspected", occlusion=0.16, conf=0.81 (<0.85)` | 置信度低于 `0.85`，记录 `visual_insufficient`，触发 `try_approach` |
| **Step 3** | `move_to(pose=(3.10, 1.50, 0.65), mode="careful")` + `observe` + `zoom_in` | 主动抵近换角并对床榻执行局部变焦复核，确认人员平躺静止不动 | `zoom_in` 返回 `sharpness=0.92, conf=0.92` | 获得清晰图像，但因 `minimum_rank(D3) == 3`（强制 L3），禁止在 L1 结案，进入 `try_cross` |
| **Step 4** | `ask_human(question="您好，请问身体有不适吗？", timeout_s=5.0)` | 扬声器播报健康问询并持续监听麦克风阵列 5 秒 | `answer=None, confidence=0.0, no_response=True, response_time_s=5.0` | 人员超时无响应，记录 `human_unavailable_or_uncertain` 与 `minimum_requires_l3` |
| **结案出口** | `emit_evidence(item_id="D3", level="L3_未确认", confidence=0.0)` | 拒绝猜测“熟睡正常”，打包现场图像与问询失败轨迹立即告警 | `level="L3_未确认", confidence=0.0, sources=["observe", "zoom_in", "ask_human"]` | **显式标记“未确认”并升级人工介入，形成生命安全闭环** |
