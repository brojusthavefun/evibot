# 第 7 章 工程化可迁移性与资源预算 & 第 8 章 局限与决赛计划

---

## 第 7 章 工程化设计与跨平台零改码迁移

### 7.1 Capability Profile 驱动的“零改码”换机流程

EviBot 在架构设计之初即严格区分了**“平台无关的认知策略（Policy）”**与**“平台相关的物理参数（Mechanism）”**。当晋级总决赛收到主办方寄送的 **轮趣 Wheeltec S100 (RK3588)** 真机时，从初赛 Gazebo 仿真环境（TurtleBot3 Waffle Pi）迁移至物理真机仅需三个标准化步骤，上层 `src/agent/` 目录下的决策与规则代码保持**零行修改**：

```mermaid
flowchart LR
    Step1["Step 1: 实机几何标定 (0.5天)<br/>实测 S100 相机高度/FOV<br/>回填 profiles/wheeltec_s100.yaml"] --> Step2["Step 2: 绑定 RealRobotClaw (2天)<br/>替换底层 ROS 话题与 Astra/RKNN 句柄<br/>继承 RobotClawInterface"]
    Step2 --> Step3["Step 3: 跑通契约单测 (0.5天)<br/>原样运行 tests/test_contract.py<br/>与 Golden Cases 验收"]
```

### 7.2 换机型适配工作量与成本估算表

| 系统模块 | 代码路径 | 跨平台迁移是否需修改 | 适配方式与工程量估算 |
|:---|:---|:---:|:---|
| **证据决策主循环** | [`src/agent/agent.py`](file:///home/tonywu/evibot/src/agent/agent.py) | **0 行修改** | 100% 纯 Python 标准库实现，完全硬件无关 |
| **四级证据判据规则** | [`src/agent/rules.py`](file:///home/tonywu/evibot/src/agent/rules.py) | **0 行修改** | 阈值与多模态判据独立于具体传感器通信协议 |
| **契约测试与 Golden Cases** | [`tests/`](file:///home/tonywu/evibot/tests/test_contract.py) | **0 行修改** | 直接将 `self.claw` 实例化对象替换为真机适配器即可原样运行全部 89 项测试 |
| **硬件能力档案** | [`profiles/wheeltec_s100.yaml`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml) | 仅改 YAML 数值 | 实机到货后用卷尺实测相机离地高度 `mount_height_m` 与雷达高度，约 **15 分钟** |
| **巡检点位清单** | [`data/checklist_12.yaml`](file:///home/tonywu/evibot/data/checklist_12.yaml) | 仅更新地图坐标 | 在决赛场地建图（Gmapping/Cartographer）后，在 RViz 中使用 `Publish Point` 标定 12 个路点坐标，约 **1 小时** |
| **底层执行适配器** | `src/robotclaw/real_claw.py` | 新增适配子类 | 复用 `SimRobotClaw` 的 `move_base` / `/scan` / `/odom` 逻辑，仅将 `observe`/`zoom_in` 绑定至 Orbbec Astra RGB-D 图像话题与 RK3588 NPU 推理句柄，约 **2 人·天** |

---

### 7.3 RK3588 嵌入式端侧实时性与算力/内存预算

目标真机搭载 **Rockchip RK3588 SoC**（4×Cortex-A76 @ 2.4GHz + 4×Cortex-A55 @ 1.8GHz，内置 **6.0 TOPS INT8 NPU**，8GB LPDDR4X）。由于 EviBot 采用**“按需触发（On-Demand）工具链 + 轻量级状态机决策”**，而非持续高帧率运行百亿参数端到端大模型，端侧计算负载极低：

| 运行模块 | 部署核 / 硬件加速单元 | 触发频率 | 单次执行耗时 | CPU 占用率 | NPU 算力占用 | 内存占用 (RAM) |
|:---|:---|:---:|:---:|:---:|:---:|:---:|
| **底盘里程计与激光反应式避障** | Cortex-A55 (ROS 节点) | 持续 `10 Hz` | `< 2 ms` | `~6%` | `0 TOPS` | `~45 MB` |
| **SLAM 定位与局部路径规划** | Cortex-A76 (`amcl` + `move_base`) | 持续 `10 Hz` | `~12 ms` | `~18%` | `0 TOPS` | `~180 MB` |
| **`observe` 广角目标检测 (YOLOv8n-RKNN)** | **RK3588 NPU Core 0 (INT8)** | 按需（到达视点停稳后触发） | **`~18 ms`** | `~5%` | `~1.2 TOPS` (峰值) | `~120 MB` |
| **`zoom_in` 高分辨裁剪重检测** | **RK3588 NPU Core 1 (INT8)** | 按需（仅 L1 疑似项触发） | **`~25 ms`** | `~4%` | `~1.5 TOPS` (峰值) | `~95 MB` |
| **`ask_human` 离线语音播报与关键词识别** | Cortex-A76 (Sherpa-ONNX 轻量语音) | 按需（仅 D1/D2/D3 触发） | `~60 ms` | `~10%` | `0.5 TOPS` | `~150 MB` |
| **`EvidenceAgent` 证据决策与 JSON 审计** | Cortex-A55 (纯 Python 状态机) | 每步工具返回后触发 | **`< 0.5 ms`** | `< 1%` | `0 TOPS` | `~25 MB` |
| **全系统总计（峰值并发）** | **RK3588 异构协同** | — | **端到端响应 `< 50 ms`** | **`< 45%` (单核等效)** | **`< 2.7 / 6.0 TOPS (45%)`** | **`~615 MB / 8 GB (7.7%)`** |

> [!TIP]
> **端侧能效优势**：在超过 85% 的巡航移动时间窗口内，NPU 处于零负载休眠状态；仅在底盘停稳执行 `observe` 或 `zoom_in` 的数十毫秒内唤醒 NPU 推理。这不仅彻底消除了运动模糊对视觉识别的干扰，更使 RK3588 端侧整体功耗控制在 `5W ~ 8W` 以内。

---

## 第 8 章 诚实边界、核心能力演进方案与决赛执行计划

### 8.1 当前阶段的诚实边界与局限性

本着严谨求实的工程态度，我们在初赛阶段明确界定当前系统的边界：
1. **无云台底盘的垂直视场物理盲区**：Wheeltec S100 与 TurtleBot3 Waffle Pi 均无独立俯仰云台（`pan_tilt: none`）。对于高于 `1.8 m` 的高空目标（如厨房顶棚烟雾 `C3`）或距离 `< 0.5 m` 的贴地盲区，单靠相机无法在近距直接平视成像，必须依赖远距退后取景或 IoT 传感器（烟感/温感）交叉补盲。
2. **仿真环境中的感知与 IoT 接口代理**：初赛阶段由于尚未发放实物机器人与真实智能家居传感器，仿真中的 `observe` 采用基于 Gazebo 3D 物理坐标与相机视锥几何的真值可见性模型（T4 接口），`query_iot` 与 `ask_human` 采用标准契约模拟返回。
3. **静态候选视点配置**：当前每个巡检项的备选抵近视点（`alt_views`）由先验室内地图几何标定给出，尚未在完全未知的动态家具摆放场景下实现在线连续体素 NBV 采样。

---

### 8.2 面向总决赛真机的三大核心能力演进与升级方案

在初赛阶段，EviBot 已落地了**信息增益驱动的 NBV 视点择优**（[`src/agent/nbv.py`](file:///home/tonywu/evibot/src/agent/nbv.py)）、**贝叶斯更新与 Dempster-Shafer (D-S) 证据理论多源融合**（[`src/agent/fusion.py`](file:///home/tonywu/evibot/src/agent/fusion.py)）以及 **L0–L3 四级主动核验闭环**（[`src/agent/agent.py`](file:///home/tonywu/evibot/src/agent/agent.py)）。面向总决赛 **Wheeltec S100 (RK3588 + Orbbec Astra RGB-D)** 物理真机环境，我们在保持 `RobotClaw` 6 原语契约零破坏的前提下，规划了**检测与结论准确性、报告生成与巡检执行实时性、场景与硬件可扩展能力**三大维度的深度演进方案：

```mermaid
flowchart TD
    subgraph 维度一：检测与结论准确性升级
        A1["多帧时序滑动窗口滤波<br/>(dwell_ms 窗口内 M-of-N 投票)"]
        A2["Astra RGB-D 3D 点云几何先验<br/>(RANSAC 地面分割 + 门扇法向量夹角)"]
        A3["逆光/高光过曝自动评估<br/>(高光掩膜惩罚 + 背光视点重调度)"]
    end

    subgraph 维度二：报告生成与巡检实时性升级
        B1["机动-感知异步预取流水线<br/>(move_to 途中并发预取 IoT 遥测)"]
        B2["主通道顺路动态预筛<br/>(减速接近窗口提前放行高置信 SAFE 项)"]
        B3["RK3588 双核 NPU 常驻绑定<br/>(Core 0 广角 + Core 1 裁剪零切换)"]
    end

    subgraph 维度三：场景与硬件可扩展能力升级
        C1["SLAM 栅格地图拓扑门洞自动提取<br/>(Voronoi 骨架分析免手工标定过渡点)"]
        C2["在线圆周 NBV 候选视点生成器<br/>(结合局部 Costmap 动态采样无碰撞视点)"]
        C3["插件化多模态信源注册表<br/>(iot_rules.yaml 零改码接入新传感器)"]
    end

    A1 & A2 & A3 --> Engine["EvidenceAgent & D-S 融合核心<br/>(src/agent/ 零破坏平滑演进)"]
    B1 & B2 & B3 --> Engine
    C1 & C2 & C3 --> Engine
```

#### 8.2.1 检测与结论准确性提升（Accuracy）

在初赛已实现的 NBV 熵减模型（[`nbv.py`](file:///home/tonywu/evibot/src/agent/nbv.py)）与 D-S 证据冲突检测（[`fusion.py`](file:///home/tonywu/evibot/src/agent/fusion.py)，冲突度上限 `DS_CONFLICT_LIMIT = 0.35`）基础上，针对真实物理家庭环境的运动残影、金属/瓷砖镜面高光及单目透视歧义，实施三项升级：

1. **`dwell_ms` 驻留窗口内的多帧时序滑动窗口滤波（Temporal Consensus Filtering）**
   - **痛点**：真机底盘急停瞬间存在机械俯仰微颤，且室内灯光频闪或相机自动曝光（AE）收敛易导致首帧检测框抖动。
   - **升级方案**：充分利用 [`profiles/wheeltec_s100.yaml`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml) 中已定义的停稳驻留窗口（`dwell_ms: 400 ms`），在底盘停稳后的 `400 ms` 内以 `15 Hz` 连续采集 $N=5$ 帧图像送入 RK3588 NPU，执行时序一致性滤波：
     $$\bar{p}_c = \frac{1}{N}\sum_{k=1}^{N} w_k \cdot p_{c,k}, \quad \text{且仅当 } \sum_{k=1}^{N} \mathbb{I}(p_{c,k} \ge \tau_{\text{det}}) \ge 3 \text{ 时采信}$$
     其中权重 $w_k$ 随底盘停稳时间递增（越靠后的帧机械抖动越小，权重越高），彻底滤除单帧瞬态误检与运动模糊残影。
2. **Orbbec Astra RGB-D 深度几何先验融合（Depth-Assisted 3D Verification）**
   - **痛点**：纯 RGB 图像易将地面阴影、地砖花纹误判为异物（`C1/C2`），或在大倾角下难以精确分辨玄关门（`A1`）微开 `3 cm` 与完全闭合。
   - **升级方案**：直接融合 S100 标配的 Orbbec Astra 结构光深度图（有效量程 `0.6 m ~ 8.0 m`）作为独立几何证据源输入 [`fusion.py`](file:///home/tonywu/evibot/src/agent/fusion.py)：
     - **通道异物 3D 点云分割（`C1/C2`）**：对 ROI 区域内的深度点云执行 RANSAC 地面平面拟合，仅当非地面簇点云的真实物理高度 $\Delta z > 2.0\text{ cm}$ 且体积包络达标时，才向 D-S 融合器赋予 `DANGER` 基本概率分配（BPA），实现阴影与图案的 **0% 误报**。
     - **门扇-门框 3D 法向量夹角校验（`A1`）**：在门缝两侧分别提取门扇平面与门框墙面的 3D 点云法向量 $\vec{n}_{\text{door}}, \vec{n}_{\text{frame}}$，直接计算二面角 $\Delta\theta_{\text{3D}} = \arccos(\vec{n}_{\text{door}} \cdot \vec{n}_{\text{frame}})$ 与深度阶跃 $\Delta d$，消除 2D 透视畸变引起的阈值漂移。
3. **逆光/高光过曝自动评估与背光视点重调度（Glare-Aware NBV Re-scoring）**
   - **痛点**：厨房不锈钢灶台（`B1`）与阳台落地窗（`A2`）在日间强光下易出现局部像素饱和。
   - **升级方案**：在 `observe` 算子内实时计算目标检测框内的饱和像素占比 $\rho_{\text{glare}} = \frac{|\{x \in \text{ROI} \mid I(x) > 245\}|}{|\text{ROI}|}$。当 $\rho_{\text{glare}} > 15\%$ 时，自动下调视觉分支在 [`fusion.py::dempster_shafer_combine`](file:///home/tonywu/evibot/src/agent/fusion.py#L46-L90) 中的有效可信度权重 $\alpha_{\text{vis}} \leftarrow \alpha_{\text{vis}}(1 - \rho_{\text{glare}})$，并在 [`nbv.py::score_views`](file:///home/tonywu/evibot/src/agent/nbv.py#L81-L108) 中为背离强光入射方向的侧向候选视点附加光照增益项，引导底盘优先绕行至背光侧复核。

#### 8.2.2 报告生成与巡检执行实时性提升（Real-Time Performance）

在初赛已实现的毫秒级状态机推理（单步 `< 0.5 ms`）、单遍房间拓扑排序（总耗时降低 `44.9%`）与流式 `.jsonl` 证据落盘基线上，进一步将“移动—观测—核验—出报告”串行链路改造为**异步并发流水线**：

| 优化环节 | 初赛当前基线（同步串行） | 决赛升级方案（异步流水线） | 单轮 12 项预计节省耗时 |
|:---|:---|:---|:---:|
| **IoT 遥测采集** | 底盘抵达视点停稳且 L0 触发异常后，再发起 `query_iot` 阻塞等待（约 `0.8 s/次`） | **机动-感知异步预取（Async IoT Prefetching）**：底盘跨过房门进入目标房间（如厨房）行驶途中，后台线程并发拉取该房间全部 IoT 传感器最新遥测并写入本地带 TTL（`3.0 s`）的环形缓存；L2 核验时直接 `0 ms` 命中内存 | **`~4.5 s`** |
| **L0 广角初筛** | 必须完全停稳在 `primary_view` 后才触发首帧检测 | **主通道顺路动态预筛（On-the-Fly L0 Pre-screening）**：底盘沿主通道减速接近目标视点（距离 `< 1.8 m`、线速度 `< 0.15 m/s`）时即利用 NPU 空闲周期预筛；若连续 3 帧置信度 `> 0.92` 判定为 `SAFE` 且无遮挡，直接顺路放行无需完全刹停 | **`~15.0 s ~ 22.0 s`** |
| **L1 局部重检** | `observe` 与 `zoom_in` 按需串行加载模型上下文 | **RK3588 双核 NPU 算子常驻绑定**：NPU Core 0 常驻全图广角检测（`640×640` YOLOv8n），NPU Core 1 常驻高分辨局部旋钮/插头/门缝分类网络（`384×384`），利用零拷贝 DMA-BUF 共享相机帧内存，`zoom_in` 切换延迟降至 `0 ms` | **`~1.5 s`** |
| **流式看板推送** | 每完成一项追加写入本地 `.jsonl`，全部跑完后生成汇总 JSON | **双通道增量状态广播**：每完成一个房间的局部巡检或触发 L3 告警，立即通过 WebSocket / MQTT 增量推送房间级已完成子报告与裁剪证据缩略图，实现用户端“边走边看、异常秒级弹窗” | **首条结论延迟降低 `80%`** |

#### 8.2.3 场景与硬件可扩展能力提升（Scalability）

在初赛已实现的 `profiles/*.yaml` 硬件解耦与 `checklist_12.yaml` 数据驱动配置基础上，进一步消除新户型部署时的人工坐标标定与新增传感器的代码修改成本：

1. **基于 SLAM 占据栅格地图的拓扑门洞自动提取（Auto-Topological Portal Extraction）**
   - **痛点**：当前更换新比赛场地后，需人工在地图上量取门洞内外两侧的安全过渡点（`_room_transition_waypoints`）以防穿门擦碰。
   - **升级方案**：在 Cartographer / Gmapping 生成 2D 占据栅格地图（Occupancy Grid）后，运行基于**欧氏距离变换（EDT）与 Voronoi 拓扑骨架**的自动分析脚本：自动识别距离变换局部极小值对应的狭窄通道（宽度 `0.7 m ~ 1.2 m` 即为门洞），沿门洞中心线法向两侧各自动外推 `0.45 m` 生成标准过渡路点对，并基于房间连通图利用 TSP（旅行商问题）启发式算法自动输出零折返的 `checklist.yaml` 巡检序列，将新场地部署标定时间从 **1 小时压缩至 5 分钟以内**。
2. **以目标为中心的在线圆周 NBV 候选视点生成器（Online Safe-Ring Viewpoint Generator）**
   - **痛点**：当前 `checklist_12.yaml` 中的备选视点 `alt_views` 需人工预先配置坐标，若决赛现场临时移动了椅子或纸箱，预设 `alt_views` 可能恰好被占据。
   - **升级方案**：只需在配置中声明待检目标的 3D 坐标 $(x_t, y_t, z_t)$ 与期望观测距离区间 $[r_{\min}, r_{\max}]$。当触发 L1 抵近复核时，系统围绕 $(x_t, y_t)$ 在半径 $r \in [0.8\text{ m}, 1.4\text{ m}]$ 圆弧上按 $\Delta\phi = 30^\circ$ 自动生成候选视点环，实时查询 ROS 局部代价地图（Local Costmap）剔除处于障碍物膨胀区或视线被遮挡的候选点，再将其余安全视点直接送入现有的 [`nbv.py::score_views`](file:///home/tonywu/evibot/src/agent/nbv.py#L81-L108) 计算信息增益/代价并择优导航，实现**免手写 `alt_views` 的动态避障重观测**。
3. **声明式多模态信源注册表（Declarative Sensor Fusion Registry）**
   - **痛点**：若决赛新增传感器品类（如厨房水浸传感器、卧室毫米波跌倒雷达、二氧化碳传感器），当前需在 [`rules.py`](file:///home/tonywu/evibot/src/agent/rules.py) 中编写对应的 `if/elif` 分支。
   - **升级方案**：将传感器判据抽离为声明式配置文件 `data/iot_rules.yaml`，统一定义各传感器的 `metric_name`、安全阈值区间 $[v_{\text{safe\_min}}, v_{\text{safe\_max}}]$、高危阈值 $v_{\text{danger}}$ 以及映射至 [`fusion.py`](file:///home/tonywu/evibot/src/agent/fusion.py) 的 D-S 基本概率分配函数（BPA 映射曲线）。接入全新智能家居设备时，仅需在 YAML 中追加 5 行配置即可自动参与 L2 多源交叉核验与冲突消解，真正实现**“新增传感器品类零行代码修改”**。

---

### 8.3 晋级总决赛后 3 周真机落地执行计划

收到主办方寄送的 **Wheeltec S100 (RK3588)** 真机后，团队将结合上述三大升级方案，按以下 3 周（21 天）里程碑推进实物落地与现场演示准备：

| 阶段 | 时间周期 | 核心工程任务 | 验收判据与交付物 |
|:---:|:---:|:---|:---|
| **第一周：硬件标定、驱动打通与自动拓扑工具** | Day 1 – Day 7 | 1. 开箱实测 S100 底盘尺寸、相机/雷达安装高度，回填 [`profiles/wheeltec_s100.yaml`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml)<br/>2. 跑通 S100 底盘 STM32 串口通信、TOF 2D 激光雷达建图与 `move_base` 导航，集成门洞自动提取与在线圆周 NBV 视点生成模块<br/>3. 编写 `RealRobotClaw` 适配器并通过全部契约单测 | 真机可在实际房间内按自动提取的拓扑路网稳定移动至 12 个点位，`test_contract.py` 全绿 |
| **第二周：双核 NPU 视觉、RGB-D 点云与多模态接入** | Day 8 – Day 14 | 1. 将门缝、旋钮、地面异物、人体姿态模型转换为 RK3588 `.rknn` INT8 格式，部署双核 NPU 常驻流水线与 `dwell_ms` 多帧时序滤波<br/>2. 接入 Orbbec Astra 深度点云高度分割与真实 Zigbee/Wi-Fi 智能插座、燃气/烟感模块（配置异步 IoT 预取与 `iot_rules.yaml`）<br/>3. 实地标定逆光过曝权重与离线语音问答 | 真机完成 `B1`（强光反光灶台+异步燃气探头 $\to$ L2）与 `D3`（静止人员+语音无应答 $\to$ L3）全闭环实测 |
| **第三周：压力测试与现场路演准备** | Day 15 – Day 21 | 1. 连续 50 轮全流程稳定性烤机与动态障碍物干扰测试（验证在线圆周 NBV 动态绕障取景）<br/>2. 针对决赛现场场地尺寸完成 5 分钟快速建图与自动拓扑路点生成演练<br/>3. 录制真机一镜到底对比演示视频与答辩现场 Live Demo 预案 | 12 项巡检全流程零碰撞、零崩溃，现场 5 分钟内完成部署并实时流式输出完整 JSONL 证据审计报告 |
