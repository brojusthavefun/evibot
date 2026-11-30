# G4 演示界面与证据报告增量（11 月 29 日）

基线是车端 `407b875` 的现有本地控制台与报告模块，未重建控制后端、状态机、预检或融合规则。新增的启动器由另一代理负责。所有静态资源仍来自本机，不使用 CDN。

## 本轮补齐

- `src/control/static/app.js`、`index.html`、`styles.css`：复用既有界面和 API，真实问询使用 `human_transcript`、`dispatched_question`/`requested_question`，展示帮助意图、无校准置信度、请求/照片/录音摘要绑定和错误码。`declined_help` 旁明确说明拒绝帮助不等同现场安全。
- `src/control/report_html.py`：离线 HTML 使用相同实际字段和绑定；保留图片内嵌与版本配置溯源，图片 URL 参数正确编码。没有人声字段时不回退到可能来自模型的 `answer` 或来源未核验的旧 `transcript`；旧记录保守显示“未取得可核验的人声转写”。
- IoT 来源分三态：显式 `simulated=true` 为模拟，显式 false 为非模拟来源声明，缺失为来源未标注；错误/缺失值不显示 FRESH，时效标志缺失为时效未核验。
- 控制连接失败时，旧就绪灯、照片、报告、导出链接和遥测失效；开始/复位禁用，停止按钮仍独立可达。请求超时/响应错误有反馈，启动请求不自动重试、防双发。停止检查后端 `ok` 与 `status.stop_latched`，不宣称已完成物理停车。复位不启动任务。
- 报告请求失败或选中报告不存在时清旧结果；请求序号及所选 run_id 防止较晚到达的历史响应覆盖新选择。新任务接受后清理旧报告/抓拍。
- 界面正文为 16px，标签至少 14px，窄屏与长摘要可换行。

## 模式与语音状态

启动器打印的 URL 使用 `?demo_mode=simulated` 或 `?demo_mode=real_cloud`。模拟模式持续显示 SIMULATED，电压标为模拟；real_cloud 只标“启动器声明为真机云语音配置”，不构成实机验收。直接打开根路径或未知参数，显示“运行模式未核验”。用户可修改 URL，所以这些只是启动参数声明，不能充当可信服务端元数据。

既有 `/api/status.voice_ready` 反映 IPC 就绪，与控制后端在线分开显示。云识别需联网，本地 IPC 不等同离线 ASR，也不证明麦克风收音、云请求或整机验收通过。没有凭据或内部硬件假设进入前端。

现有控制报告没有可信的整轮 simulated/real 元数据，离线 HTML 明确标“运行模式未核验”，要求结合启动日志。建议队长后续在服务端 provenance 增加可信模式字段；本轮不改其任务管理或控制契约。

## 验证

在隔离基线运行：

```powershell
node --check src/control/static/app.js
& 'C:/Users/jay/Documents/ChatGPT/eviBot/.venv/Scripts/python.exe' -X utf8 -B -m pytest tests/test_demo_ui_report.py tests/test_control_backend.py -q -p no:cacheprovider --basetemp='../ui-pytest-v3'
```

结果：19 passed in 2.52s。新测试实际执行报告渲染，并用 Node VM 最小 DOM 执行原 app.js 中的真实函数和事件处理：原话/问题/摘要保留、模型回复不冒充人声、null 分数、缺失 IoT、三种模式、离线清旧状态、启动防双发、挂起启动时停止仍可执行、迟到启动响应不覆盖停止、缺失历史报告及旧请求竞态。该 VM 验证不代替主代理浏览器布局与交互验收。

未操作实机硬件、未部署、未替换 V11、未修改开机自启，也未把这些测试计入 T4 动态联调或 G5 离线通过。
