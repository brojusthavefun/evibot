# 第 4 章 RobotClaw 工具层组件与能力抽象设计

---

## 4.1 RobotClaw 设计哲学：让“动作”与“感知质量”成为一等原语

传统移动机器人软件栈中，导航（如 ROS `move_base`）、视觉检测（如 YOLO/VLM 节点）与智能家居通信往往各自独立，上层逻辑只能拿到一个孤立的识别标签（如 `"normal"`），而无法获知**“这张图是在多大遮挡下拍的”、“变焦画面是否模糊”、“传感器读数是否已经过期”**。

为此，EviBot 設計了 **RobotClaw 统一能力工具层**（代码定义见 [`src/robotclaw/interface.py`](file:///home/tonywu/evibot/src/robotclaw/interface.py)），遵循三大核心设计原则：
1. **质量内嵌（Quality-Aware Return）**：每个感知与交互工具必须在返回值中显式携带可观测质量指标（`occlusion` 遮挡度、`sharpness` 清晰度、`stale` 时效性、`no_response` 响应状态），供上层判断证据是否充分。
2. **失败显式化（Failure-as-Evidence）**：导航不可达（`reached=False`）、通信超时或传感器异常不抛出未受控崩溃，而是转化为结构化状态码记录进审计轨迹，驱动证据状态机向 `L3_未确认` 保守收敛。
3. **唯一证据出口（Single Exit Point）**：禁止决策层直接拼凑文本报告，所有巡检结论必须通过 `emit_evidence` 封装为强类型 `EvidenceRecord` 提交。

---

## 4.2 六大核心工具语义定义与契约规范

[`RobotClawInterface`](file:///home/tonywu/evibot/src/robotclaw/interface.py#L99-L133) 定义了上层 `EvidenceAgent` 可调用的全部 6 个原语工具：

| 工具名称 | 函数签名 | 核心职责与物理语义 | 质量与状态反馈字段 | 对应证据阶段 |
|:---|:---|:---|:---|:---:|
| **`move_to`** | `move_to(target_pose: Pose2D, mode: NavigationMode) -> MoveResult` | 驱动底盘机动至目标 2D 位姿 `(x, y, theta)`；支持 `fast`（巡航）、`careful`（抵近对准）、`silent` 三种模式 | `reached: bool`、`cost: float`（耗时/代价）、`final_pose: Pose2D`、`error_message` | L0 初检就位 / L1 抵近换视角 |
| **`observe`** | `observe(target_name: str, dwell_ms: int = 500) -> ObserveResult` | 面向目标物停稳曝光观察，返回目标检测框列表、场景图状态及几何遮挡度 | `occlusion: float` (`[0, 1]`)、`detections[].confidence`、`scene_graph`、`is_valid` | L0 掠过 / L1 换位复核 |
| **`zoom_in`** | `zoom_in(bbox: List[float], level: float = 2.0) -> ZoomResult` | 对候选目标框 `[x_min, y_min, x_max, y_max]` 执行高分辨裁剪重检测或靠近变焦特写 | `sharpness: float` (`(0, 1]`)、`detections[]`、`crop_path`、`is_valid` | L1 细节确认（如旋钮刻度/锁舌） |
| **`query_iot`** | `query_iot(device_id: str, metric: str) -> IotResult` | 查询环境关联物联网传感器实时遥测（燃气浓度、功率、烟感、温度、床垫压力、开关状态） | `value: float`、`timestamp: float`、`stale: bool`（是否过期失效） | L2 多源异构交叉验证 |
| **`ask_human`** | `ask_human(question: str, timeout_s: float = 5.0) -> AskHumanResult` | 向现场人员发起定向语音播报并监听应答，用于陌生人核实或卧床老人健康确认 | `answer: Optional[str]`、`confidence: float`、`no_response: bool`、`response_time_s` | L2 语音交叉 / L3 无应答升级判定 |
| **`emit_evidence`** | `emit_evidence(evidence: EvidenceRecord) -> bool` | 将单条巡检项的最终证据等级、信源列表、置信度与全链路调用轨迹落盘存证 | 返回 `bool` 确认落盘成功；若被拒绝则触发运行期契约异常 | L0 / L1 / L2 / L3 统一结案出口 |

---

## 4.3 工具层 JSON Schema 与数据结构定义

为保证纯 Python 契约测试、ROS 仿真节点与实机端侧推理之间的数据交换绝对严密，六大工具的输入参数与返回数据结构严格遵循如下 JSON Schema 规范：

```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "RobotClaw Tool Layer Contract v1.0",
  "definitions": {
    "Pose2D": {
      "type": "object",
      "required": ["x", "y", "theta"],
      "properties": {
        "x": { "type": "number", "description": "世界坐标系 X (m)" },
        "y": { "type": "number", "description": "世界坐标系 Y (m)" },
        "theta": { "type": "number", "description": "朝向偏航角 Yaw (rad)" }
      }
    },
    "DetectionItem": {
      "type": "object",
      "required": ["label", "confidence", "bbox"],
      "properties": {
        "label": { "type": "string", "description": "目标状态标签，如 door_closed / knob_off / clear" },
        "confidence": { "type": "number", "minimum": 0.0, "maximum": 1.0 },
        "bbox": {
          "type": "array",
          "items": { "type": "number" },
          "minItems": 4,
          "maxItems": 4,
          "description": "归一化边界框 [x_min, y_min, x_max, y_max]"
        },
        "depth": { "type": ["number", "null"], "description": "目标中心深度估计 (m)" }
      }
    },
    "ObserveResult": {
      "type": "object",
      "required": ["detections", "scene_graph", "occlusion", "is_valid"],
      "properties": {
        "detections": { "type": "array", "items": { "$ref": "#/definitions/DetectionItem" } },
        "scene_graph": { "type": "object", "description": "结构化场景状态属性，如 status / door_state" },
        "occlusion": { "type": "number", "minimum": 0.0, "maximum": 1.0, "description": "视线遮挡率 (<0.20 为清晰)" },
        "is_valid": { "type": "boolean" },
        "error_message": { "type": ["string", "null"] }
      }
    },
    "IotResult": {
      "type": "object",
      "required": ["device_id", "metric", "value", "timestamp", "stale"],
      "properties": {
        "device_id": { "type": "string" },
        "metric": { "type": "string", "enum": ["ppm", "watt", "celsius", "state"] },
        "value": { "type": "number" },
        "timestamp": { "type": "number", "exclusiveMinimum": 0 },
        "stale": { "type": "boolean", "description": "遥测数据是否超时过期" }
      }
    },
    "EvidenceRecord": {
      "type": "object",
      "required": ["item_id", "level", "sources", "confidence", "timestamp", "reason", "details"],
      "properties": {
        "item_id": { "type": "string", "pattern": "^(A[12]|B[12]|C[123]|D[123]|E[12]|demo_.*)$" },
        "level": { "type": "string", "enum": ["L0_掠过", "L1_抵近", "L2_交叉", "L3_未确认"] },
        "sources": { "type": "array", "items": { "type": "string" } },
        "confidence": { "type": "number", "minimum": 0.0, "maximum": 1.0 },
        "timestamp": { "type": "number" },
        "reason": { "type": "string" },
        "details": {
          "type": "object",
          "required": ["trace", "reason_codes", "approach_attempts", "tool_calls", "min_level"]
        }
      }
    }
  }
}
```

---

## 4.4 Capability Profile 硬件能力声明与跨平台解耦机制

为解决嵌入式机器人“换底盘即重写代码”的行业痛点，EviBot 将底层硬件的运动学、几何尺寸、视场角与算力约束抽离为标准化的 **Capability Profile**（位于 [`profiles/`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml) 目录）。

### 仿真代理平台 vs 决赛目标真机参数对照表

| 能力维度 | 配置键名 | 初赛 Gazebo 仿真代理平台 ([`turtlebot3_waffle.yaml`](file:///home/tonywu/evibot/profiles/turtlebot3_waffle.yaml)) | 决赛目标真机平台 ([`wheeltec_s100.yaml`](file:///home/tonywu/evibot/profiles/wheeltec_s100.yaml)) | 对上层策略与适配层的影响 |
|:---|:---|:---|:---|:---|
| **平台标识** | `robot_id` | `turtlebot3-waffle-pi` | `wheeltec-s100-rk3588` | 自动标记证据日志硬件来源 |
| **运动构型** | `mobility` | `differential`（差速双轮） | `differential`（差速双轮，无横移） | 换视角前需先原地旋转对准目标航向（`abs(yaw_err) > 0.55` 原地掉头） |
| **外形尺寸** | `body (L×W×H)` | `0.281 × 0.306 × 0.141 m` | `0.437 × 0.347 × 0.274 m` | 决定过门洞安全净空裕度与前向激光防撞扇区宽度（`±22°`） |
| **独立云台** | `pan_tilt` | `none`（无俯仰云台） | `none`（无俯仰云台） | 无法靠低头消除盲区，近距 `< 0.6 m` 存在下视盲区，必须靠整车移动调整视距 |
| **RGB-D 相机** | `camera` | Raspberry Pi Cam (`62.2°×48.8°`, 高 `0.10 m`) | Orbbec Astra (`58.4°×45.5°`, 高 `0.30 m`) | 决定 `observe` 的有效视场半角（`0.51 rad`）与最佳观测视距区间 `[0.6 m, 2.2 m]` |
| **激光雷达** | `lidar` | LDS-01 (`3.5 m`, 高 `0.17 m`) | TOF_2D (`12.0 m`, 高 `0.15 m`) | 驱动 `_scan_callback` 前/左/右扇区障碍物感知与 `C1/C2` 通道净空扫描 |
| **语音交互** | `audio` | 仿真接口模拟 | 4 麦环形阵列 + 扬声器 | 支撑 `ask_human` 远场语音播报与应答采集 |
| **端侧算力** | `compute` | Cortex-A53 | **Rockchip RK3588 (6 TOPS NPU)** | 支撑端侧轻量目标检测、裁剪重识别与规则状态机毫秒级实时运行 |

---

## 4.5 工具选择策略与防呆安全机制

在 [`EvidenceAgent`](file:///home/tonywu/evibot/src/agent/agent.py) 调用 RobotClaw 六工具时，内置了四重工程防呆与工具调度策略：

1. **先机动换位、后局部变焦的渐进式 L1 策略（[`try_approach`](file:///home/tonywu/evibot/src/agent/agent.py#L108-L149)）**：
   * 当初始视点存在几何遮挡（`occlusion >= 0.20`）或距离过远/过近导致置信度不足（`confidence < 0.85`）时，优先遍历 `alt_views` 调用 `move_to(..., mode=CAREFUL)` + `observe()`（最多 `MAX_APPROACH_ATTEMPTS = 2` 次），从物理空间上消除遮挡。
   * 仅当换视角后仍需确认微小部件（如 `B1` 燃气旋钮刻度、`D2/D3` 远端床榻细节）且当前观测包含合法边界框 `bbox` 时，才触发一次 `zoom_in(bbox)`。
2. **目标绑定的多源交叉分派策略（[`try_cross`](file:///home/tonywu/evibot/src/agent/agent.py#L151-L212) 与 [`IOT_SPECS`](file:///home/tonywu/evibot/src/agent/rules.py#L71-L78)）**：
   * 严格按 `(target_id, source)` 二元组匹配传感器设备与量纲（如 `gas_stove` 绑定 `ppm < 50`、`heater_appliance` 绑定 `watt <= 15`、`kitchen_ceiling` 绑定烟感 `ppm <= 20` 与温度 `10~42 °C`）。
   * 若配置了未定义判据的信源或传感器返回 `stale=True`，严禁静默忽略，立即标记 `unresolved = True` 并记录 `cross_rule_missing` 或 `iot_stale_invalid_or_abnormal`，强制转入 `L3_未确认`。
3. **视觉冲突一票否决机制（[`_visual_conflict`](file:///home/tonywu/evibot/src/agent/agent.py#L101-L106)）**：
   * 若某次高质量清晰观察（`occlusion < 0.20` 且 `confidence >= 0.85`）明确检测出异常特征（如 `suspected_flame`），即使后续变焦或 IoT 读数正常，系统也绝不抹除先前的清晰异常证据，直接判定 `visual_conflict` 并输出 `L3_未确认` 交由人工裁决。
4. **全契约验证覆盖**：
   * 通过 [`tests/test_contract.py`](file:///home/tonywu/evibot/tests/test_contract.py)、[`tests/test_agent_flow.py`](file:///home/tonywu/evibot/tests/test_agent_flow.py) 等全量 **217 项**自动化测试（含 89 项核心契约与状态机单测及 128 项算法、跑批与评测校验回归测试），严格校验所有工具签名一致性、非有限浮点数（`NaN/Inf`）序列化安全性以及工具异常捕获降级能力。
