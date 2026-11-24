# 音频调试工具统一入口

本目录保存纯音频联调代码，核心库仍位于 `src/robotclaw/`，原始录音和密钥不放在这里。厂商 `wheeltec_ros2` 源码不由这些工具覆盖。

| 文件 | 用途 |
| --- | --- |
| `omni_probe.py` | 单次云端语音问答、可选 JPEG、一次性凭据配置 |
| `wake_assistant.py` | 本地唤醒后采集新录音、请求一次回答并返回待机 |
| `fresh_audio_check.sh` | 新现场录音与回放，打印后续问答命令 |
| `wake_word_check.sh` | 仅检查本地 `awake_flag=1` |
| `start_wake_assistant.sh` | 独立、隔离且有界的唤醒问答联调入口 |
| `organize_robot_files.py` | 预览/迁移机器人家目录中已知音频调试文件 |
| `build_release.py` | 从源码与本地依赖生成离线 `.pyz`，拒绝覆盖历史包 |

开发工作区的样本、分析、依赖和历史离线包已集中到 `.local/audio_debug/20261124/`，这些内容不提交 Git。机器人录音继续保留在 `~/evibot/results/audio-day1/`，云端单次结果在 `results/audio-omni/`，以保护今天已经留存的证据路径。

## 机器人文件归档

独立 SSH 不能复用用户的 MobaXterm 密码会话；2026-11-24 晚的只读连接尝试未通过独立认证，因此机器人上的文件**尚未实际迁移**。无需今晚继续操作。明天在已登录的终端，上传这个独立脚本或更新本分支后执行：

```bash
python3 scripts/audio_debug/organize_robot_files.py
python3 scripts/audio_debug/organize_robot_files.py --apply
```

第一条仅预览。执行迁移时只处理显式列出的音频文件，集中到 `~/evibot/audio_debug/`；目标已有同名文件则在开始前停止，不覆盖。保留原始字节、摘要与迁移日志，并为三个历史 `.pyz` 保留家目录兼容链接，旧启动脚本仍可找到它们。不会移动凭据、照片、录音或厂商工作空间。

整理后优先从统一目录启动：

```bash
bash "$HOME/evibot/audio_debug/start_wake_assistant.sh"
```

联调版仍为定长录音、最多 3 轮、待机 60 秒；手机式长期待机、动态结束录音和播报打断已经登记，尚未作为今晚的功能变更。

## 从源码重建离线包

在业务仓库根目录，先把 `requirements-omni.txt` 的依赖安装到一个独立本地目录，再明确指定输出路径：

```bash
python3 -m pip install --target /实际本地依赖目录 -r requirements-omni.txt
python3 scripts/audio_debug/build_release.py --deps /实际本地依赖目录 --output /新的输出目录/omni_wake_assistant.pyz
```

打包器不联网、不读取配置，带入依赖许可证、记录源码和程序摘要，并检查 Python 3.10 语法。历史已验收包独立保留；重建成功仅表示打包与离线检查完成。
