# 第 5 章 算法设计：证据驱动的主动巡检与视点决策

> **核心立意**：家庭巡检最大的风险不是“看不见”，而是“以为自己看见了”。传统巡检机器人将单次远距抓拍视为“安全”，导致关键漏检被伪装成正常。EviBot 将“确认（Confirmation）”作为一等公民，建立覆盖 **L0 掠过、L1 抵近、L2 交叉、L3 未确认** 的全闭环四级证据链与有限动作代价下的 Next-Best-View（NBV）视点决策机制。

---

## 5.1 Next-Best-View (NBV) 视点信息增益模型

在家庭三房间巡检过程中，单重视角常受到家具遮挡、采光逆光、视角倾角过大等几何物理约束限制。EviBot 引入基于香农信息熵与物理动作代价约束的主动视点选择策略（Next-Best-View, NBV）。

### 5.1.1 状态不确定性与信息熵度量
设巡检目标 $X$ 的安全状态分布为离散随机变量 $X \in \{\text{Normal}, \text{Hazard}\}$，其先验概率分布为 $P(X)$。当前目标状态的香农信息熵定义为：
$$H(X) = - \sum_{x \in X} P(x) \log_2 P(x)$$

### 5.1.2 候选视点动作的信息增益（Information Gain）
设候选视点集合为 $\mathcal{A} = \{a_1, a_2, \dots, a_K\}$，其中每个动作 $a_k$ 对应一组空间位姿 $(x_k, y_k, \theta_k)$。在候选视点 $a$ 处执行观测预期获得的观测变量为 $Z_a$，其后验条件熵为：
$$H(X \mid Z_a) = - \sum_{z \in Z_a} P(z) \sum_{x \in X} P(x \mid z) \log_2 P(x \mid z)$$

由此，视点动作 $a$ 带来的纯信息增益（Entropy Reduction）为：
$$\Delta H(X; a) = H(X) - H(X \mid Z_a)$$

### 5.1.3 结合移动物理代价的效益-成本效用函数
机器人执行位姿调整需要消耗时间与电能，移动代价函数定义为加权欧氏位移与角位移之和：
$$\text{Cost}(a) = \alpha \cdot \|\mathbf{p}_{\text{curr}} - \mathbf{p}_a\|_2 + \beta \cdot |\theta_{\text{curr}} - \theta_a| + \gamma \cdot \tau_{\text{settle}}$$
其中 $\alpha$ 为线位移时间系数，$\beta$ 为转向角时间系数，$\tau_{\text{settle}}$ 为底盘刹车与云台曝光稳定时间。

最优次优视点选择准则为最大化“单位代价信息增益”：
$$a^* = \arg\max_{a \in \mathcal{A}} \frac{\Delta H(X; a)}{\text{Cost}(a)}$$

---

## 5.2 四级证据链状态机转移规范

EviBot 摒弃传统二元（正常/告警）判定，严格实行四级证据递进状态机：

```mermaid
stateDiagram-v2
    [*] --> L0_Glance: 远距掠过初检
    
    L0_Glance --> L1_Approach: 存在局部不确定性 / 视野受限
    L0_Glance --> L0_Glance: 远距高置信完全正常
    
    L1_Approach --> L2_Cross: 视觉呈现异常 / 误报疑似 (如反光、油烟)
    L1_Approach --> L1_Approach: 抵近完成高置信直接确认
    L1_Approach --> L3_Unconfirmed: 物理通道阻挡 / 达到视点探索上限
    
    L2_Cross --> L2_Cross: 多源互证一致 (视觉+IoT/语音消除误报)
    L2_Cross --> L3_Unconfirmed: 传感器冲突 (如视觉有火但IoT浓度为零)
    
    L3_Unconfirmed --> [*]: 显式打标上报人工兜底 (不伪装安全)
```

### 证据等级评定准则与跳变条件
| 等级 | 判定门槛 | 证据源与置信度 $C$ | 典型场景 |
| :--- | :--- | :--- | :--- |
| **L0 (掠过)** | 远距概览无阻隔 | 单视点广角观测，$C \ge 0.85$ | 走廊通道地面开阔、房间整体照明 |
| **L1 (抵近)** | 物理间隙与近距特征 | 最佳视点变焦/换角度，$C \ge 0.90$ | 入户门锁舌缝隙、窗户锁扣定位、水槽溢水 |
| **L2 (交叉)** | 异构双源及以上交叉一致 | 视觉证据 + IoT读数/语音，$C \ge 0.92$ | 燃气灶火苗+气体传感器、电器指示灯+功率计 |
| **L3 (未确认)** | 冲突未解 / 探测不可达 | 证据置信度 $C < 0.80$ 或物理受阻 | 老人卧床静止无回应、大门深锁遮挡、视距阻断 |

> **关键创新机制**：当出现不可消解的传感器冲突或物理阻塞时，系统绝不强行猜测，而是主动降级为 **L3_未确认** 并生成结构化升级凭证（Escalation Ticket），实现“漏检显性化”。

---

## 5.3 多源异构证据融合与冲突仲裁机制

### 5.3.1 贝叶斯递归更新（独立互补源）
对于同向增强的独立证据源（如相机视觉与微动雷达），状态后验概率遵循贝叶斯滤波更新：
$$P(X = \text{Hazard} \mid z_1, z_2) = \frac{P(z_2 \mid X = \text{Hazard}) P(X = \text{Hazard} \mid z_1)}{\sum_{x} P(z_2 \mid x) P(x \mid z_1)}$$

### 5.3.2 基于 Dempster-Shafer 证据理论的冲突消解
当视觉证据 $m_V$ 与 IoT 传感证据 $m_I$ 发生强冲突时（例如：视觉检测到厨房灶台存在红黄色斑块判定有火，但高精气体探头与温度探头读数完全处于安全基线）：
$$k = \sum_{A \cap B = \emptyset} m_V(A) \cdot m_I(B)$$
其中 $k$ 为冲突因子（Conflict Metric）。
- 若 $k < 0.35$：系统判定为噪声干扰，直接采用正规化联合赋值。
- 若 $k \ge 0.35$：系统判定存在严重的物理感知盲区或传感器单点故障。根据安全保守性原则，系统冻结自动化决策，直接将置信度归零，触发 **L3 显式未确认状态** 并唤醒人工复核。

---

## 5.4 算法伪代码：有界证据寻优决策循环

```python
"""
Algorithm 1: Bounded Evidence-Seeking Decision Loop (EviBot Core)
输入: 巡检清单项 List[Item], 硬件能力档案 Profile, 视点探索预算 MaxBudget
输出: 结构化证据记录集合 List[EvidenceRecord]
"""

def evaluate_inspection_item(item, robot_claw, max_budget=3):
    # 1. 移动至清单标称初始视点
    move_res = robot_claw.move_to(item.pose, mode="careful")
    if not move_res.reached:
        return EvidenceRecord(item_id=item.id, level=L3_UNCONFIRMED, reason="approach_unreachable")
    
    # 2. 执行 L0 初检观测
    obs = robot_claw.observe(item.target_id)
    budget = 1
    
    # 若初始视点已获得强正常证据且无需交叉验证，直接收敛
    if obs.confidence >= 0.90 and item.min_level in ["L0_掠过", "L1_抵近"]:
        return EvidenceRecord(item_id=item.id, level=L1_APPROACH, confidence=obs.confidence)
        
    # 3. 视点未充分确认，进入 NBV 寻优循环
    while budget < max_budget:
        candidate_views = item.alt_views
        # 计算各视点单位代价信息增益
        best_view = max(candidate_views, key=lambda v: compute_ig(v, obs) / compute_cost(robot_claw.pose, v.pose))
        
        move_alt = robot_claw.move_to(best_view.pose)
        if move_alt.reached:
            obs = robot_claw.zoom_in(item.target_id) if "zoom" in best_view.label else robot_claw.observe(item.target_id)
            if obs.confidence >= 0.88:
                break
        budget += 1
        
    # 4. 针对高危项执行多源交叉检验 (L2 阶段)
    if item.cross_sources:
        iot_readings = [robot_claw.query_iot(s) for s in item.cross_sources if "iot" in s]
        conflict = evaluate_ds_conflict(obs, iot_readings)
        
        if conflict >= 0.35:
            # 存在显著冲突，绝不冒进，转为 L3
            return EvidenceRecord(item_id=item.id, level=L3_UNCONFIRMED, reason=f"evidence_conflict: {conflict:.2f}")
        elif all(r.is_valid for r in iot_readings) and obs.confidence >= 0.85:
            return EvidenceRecord(item_id=item.id, level=L2_CROSS, confidence=min(0.98, obs.confidence + 0.05))
            
    # 5. 保守性兜底：未达成最低确认要求则显式标记 L3
    if obs.confidence < 0.80 or budget >= max_budget:
        return EvidenceRecord(item_id=item.id, level=L3_UNCONFIRMED, reason="budget_exhausted_or_low_confidence")
        
    return EvidenceRecord(item_id=item.id, level=L1_APPROACH, confidence=obs.confidence)
```
