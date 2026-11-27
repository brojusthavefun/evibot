# 按需拍照工具：V9

用户已确认 V8 能准确描述当前照片；V9 复用该拍照与识图能力，改为由 Qwen 原生 Function Calling 决定是否调用 `take_photo`，不在本地按关键词或固定每轮抓拍。

**11/27 状态更新：用户确认“V9 按需工具调用已经完成验收”。** 按用户实机确认记为通过；具体会话目录待回收，今天不重复测试。下文“待现场验证”描述的是 11/26 候选发布时的验收边界，保留为历史依据，不代表 11/27 当前仍未通过。

## 交互过程

本地唤醒后使用 VAD 录音，首次请求只发送本轮语音及工具定义。模型可以直接回答，也可以返回 `take_photo` 的完整参数事件。客户端等待该 Response 完成，校验工具名称、调用 ID 和空参数 `{}` 后执行一次新拍照，将图片与工具结果提交给同一会话，再请求最终回答。

普通日期/知识问题应直接回答，终端显示“模型决策：直接回答；本轮未调用拍照工具”。现场画面问题应显示“模型决策：调用 take_photo”，然后拍照并回答。实际选择由模型完成，是否按预期选择需要现场验收。

本轮只注册拍照工具，最多调用一次。未知工具、额外参数、响应 ID 不符、多个或重复调用均在本地拒绝；模型输出不能变成任意 shell/ROS 命令。没有开启搜索、定位、运动、主动询问或自动执行其他能力。相机驱动在本地保持就绪，**抓拍、JPEG 保存和上传由工具请求触发**；普通问题没有图像上传。仍为每次唤醒一个独立问题，未增加连续对话历史。

协议依据：[Function Calling](https://help.aliyun.com/zh/model-studio/qwen-function-calling)、[客户端事件](https://help.aliyun.com/zh/model-studio/client-events)、[服务端事件](https://help.aliyun.com/zh/model-studio/server-events)。工具清单使用 `session.tools`，完整参数来自 `response.function_call_arguments.done`，工具结果使用 `conversation.item.create` 的 `function_call_output`。

## 图片回传实现与验收边界

该 Realtime 接口的图片缓冲区需要与非空音频一起 commit。V9 在工具成功后，通过 200 ms 的人工数字静音承载本次图片，随后继续原问题；不重发原始用户录音。工具结果字符串仅传成功状态和图片摘要，真实 JPEG 通过图像事件提交，不把 Base64 文本冒充图像。人工静音不作为人类回答或现场录音证据，审计明确记录 `synthetic_carrier_audio_ms=200` 和 `user_audio_resent=false`。

这一组合遵循文档的音频/图像提交与工具回填机制，是本项目的实现选择，并非官方提供的拍照工具示例；实际服务器续答与模型图片理解仍需 V9 现场验证。软件模拟通过不等于模型已经在现场作出正确决策。

## 车端启动

若 V8 仍运行，先 Ctrl+C，等待回到提示符。上传 `wake-tools-v9.zip` 至 `~/evibot/audio_debug/` 后：

```bash
cd "$HOME/evibot/audio_debug"
unzip -n wake-tools-v9.zip
systemctl --user stop evibot-voice
bash wake-tools-v9/start_tool_assistant.sh
```

继续复用已保存 API 配置、原麦克风 overlay 和 VAD，不重新编译或输入密钥。旧后台服务配置不修改；本次结束后可用 `systemctl --user start evibot-voice` 恢复旧版。

现场依次验收：

1. 唤醒问“今天几号”：应直接回答，没有调用 take_photo，当前轮目录无 vision 照片。
2. 唤醒问“你现在面前有什么”：应出现模型工具请求，保存本轮新照片并回答。
3. 改变画面后再次唤醒询问：只调用一次工具，描述更新后的画面。
4. 唤醒后静音：不发送录音、不调用工具或云端。

回收本次根目录与各轮 session.json，可核对 `photo_policy=on_demand`、`tool_decision`、`tool_events`、`input_image`、`response_count` 和逐 Response 用量。工具轮有两次模型生成，汇总用量来自两次 response.done，不把它当成一次生成的用量。`cloud_request` 阶段包含本地工具执行，`image_capture` 为其中子阶段，不能把二者相加计算总耗时。

已知提示音播放失败：新版本保留 aplay 返回码/错误输出。确认本地录音已停止后，持续模式会返回待机，等待新唤醒；停止失败仍退出，不重发旧音频。尚不能据此认定原偶发 ALSA 根因已修好。

## 巡检接口

主动问询入口单独保留，见 [队长接入契约](inspection_voice_interface.md)。它由巡检程序提交，不是本轮模型可调用工具；当前尚未部署主动播报与人类回答转写，不能把模型回复填作人的回答。
