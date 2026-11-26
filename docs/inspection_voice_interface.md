# 巡检到语音的预留接口 v1

2026-11-26 用户要求：队长开发巡检，音频侧提供独立入口。例如巡检看到床上有人、仅凭画面无法确认时，可主动询问“您好，请问需要帮助吗？”。触发时机与巡检结论由队长负责；音频侧负责问、听、返回来源明确的人类回答。此接口不按躺卧姿态推断健康状况。

实现位置：`src/robotclaw/voice_inquiry.py`。本次提供 Python 类型、JSON 互转、结果关联校验和显式未配置适配器；**主动问询执行器及传输尚未接通**，没有开放 HTTP 端口或 ROS 服务。调用未配置实现返回 `not_configured`，不会伪造询问、录音或回答。

## 队长侧使用方式

在 RobotClaw 音频适配层接入 `VoiceInquiryPort`；Agent 继续使用既有工具契约，不在决策层启动麦克风、相机或导入 ROS。无需直接修改语音调试脚本，也不要求本轮修改队长巡检流程。

以下构造函数使用队长已有采图记录的真实字段，不是现场验收记录：

```python
from src.robotclaw.voice_inquiry import (
    InspectionVoiceRequest, InquiryScene, UnconfiguredVoiceInquiryPort,
)
from pathlib import Path
import hashlib
import uuid

def make_inquiry(item_id, capture_record):
    image = Path(capture_record["rgb_path"]).resolve()
    return InspectionVoiceRequest(
        request_id=uuid.uuid4().hex,
        item_id=item_id,
        question="您好，请问需要帮助吗？",
        timeout_s=30,
        scene=InquiryScene(
            capture_id=capture_record["capture_id"],
            image_path=str(image),
            image_sha256=hashlib.sha256(image.read_bytes()).hexdigest(),
            captured_at_s=float(capture_record["timestamp_s"]),
        ),
    )

port = UnconfiguredVoiceInquiryPort()
# 在当前巡检项有真实 capture_record 后：
# request = make_inquiry(item_id, capture_record)
# result = port.inquire(request)
```

请求字段：`request_id` 唯一关联本次询问，`item_id` 对应巡检项，`question` 是要实际播报的问题，`scene` 为可选的照片引用，`timeout_s` 为整个询问操作的总时限（1–120 秒），`reason` 记录触发原因。照片保留 capture_id、绝对路径、原图摘要与采集时间；PNG/JPEG 转换时应另外记录转换关系，不能替换原始照片身份。

`request.to_dict()` / `InspectionVoiceRequest.from_dict()` 的版本为 `inspection-voice-inquiry-v1`。当前校验检查字段与格式，不读取照片、不验证文件实际摘要或新鲜度；执行器必须在使用前完成这些检查。

## 返回与语义

| 字段 | 含义 |
|---|---|
| request_id、item_id | 必须匹配当前请求，旧回答不可绑定到新任务 |
| status | answered / uncertain / no_response / busy / cancelled / error / not_configured |
| human_transcript | 人实际说话的转写；不能填模型回答或生成的总结 |
| help_state | needs_help / declined_help / unknown；缺失或含糊保持 unknown |
| transcript_confidence | 无校准分数时为 None，不默认填 0.95，不直接映射业务确认置信度 |
| audio_path、audio_sha256、record_path | 原始回答录音与完整记录的引用；未产生则保持 None |
| error_code | 设备/服务/配置错误原因；区别于无人应答 |

`result.validate_for(request)` / `result.to_dict(request)` 拒绝跨请求结果和无应答却携带确认的结果。现阶段 `inspection_evidence=false`；实际回答需按队长侧规则与照片、问题绑定后验收。表示“不需要帮助”不自动等同于现场安全，也不代替视觉或其他证据。

## 执行器待实现约定

- 主动询问不要求唤醒词。一个统一控制器拥有麦克风；正在处理其他问题时返回 busy，不另起麦克风节点抢设备。
- 在可取消工作线程/任务中执行 `inquire`，不阻塞 ROS executor 或停止接口；总操作受 timeout_s 约束。
- `cancel(request_id)` 只取消匹配的巡检询问，不取消其他用户轮次。未配置实现返回 False，表明没有实际运行的询问可取消。
- 无语音与含糊回答分别为 no_response / uncertain；设备或云端故障为 error，不把它当作用户表示正常。
- 先播报问题，后收集人类回答；输入转写与模型回复分别保存。当前 Omni 调试仍关闭输入转写，接通前必须补这一层。

下一步由音频侧实现执行器与单控制器调度，再与队长对接一个静态巡检项及明确回答、未知、静音、忙碌、取消用例；本次没有替队长开发导航或巡检策略。
