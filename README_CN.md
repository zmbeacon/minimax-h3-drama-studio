![MiniMax H3 Drama Studio · 海上灯塔与末班渡轮](docs/studio.svg)

**简体中文** · [English](README.md) · [下载 v2.2.0a1 源码](https://github.com/zmbeacon/minimax-h3-drama-studio/archive/refs/tags/v2.2.0a1.zip) · [返回 2.1 正式版](https://github.com/zmbeacon/minimax-h3-drama-studio/tree/v2.1.0) · [旧版与迁移](docs/MIGRATION.md)

# MiniMax H3 Drama Studio 2.2 预览版

把中文剧本、分层插画或一段已有视频交给 Codex 或 Antigravity。你可以先看 28.5 秒的双语短片，再改一处字幕、换一条配音，或把横版重新构图为竖版。

**v2.2.0a1** · Python 3.11+ · FFmpeg · [MIT](LICENSE) · [验证范围](docs/VALIDATION.md)

> 2.2 适合在新目录里试用。请先备份已有工程，新增字段可能无法由 2.1 读取。

## 不写代码，先看一部片

解压源码，使用 Codex 或 Antigravity 打开包含 `studio.py` 的目录。让它使用本项目的 [h3-studio-22-preview](.agents/skills/h3-studio-22-preview/SKILL.md)，输入下面这段话。

> 在新的项目目录预演《风停以后》。用本机 CPU，输出 1080p、有中文人声的版本和独立英文字幕。帮我检查三盏灯的顺序、字幕时间和片尾，给我视频和审片页。不要打开云端。

这是一个 28.5 秒的原创图层示例。山腰气象站的风停了，窗外却还有铃声。阿禾和顾岚看着山下三盏灯亮起。示例包含双语字幕、音效、声音驱动的表情和可单独替换的图层。普通剧本导入会先生成可编辑的分镜草稿。

### 手动运行

核心需要 Python 3.11 或更高版本。视频处理需要已安装的 FFmpeg 和 ffprobe，包含 H.264、AAC、libass 和相关滤镜。中文试音需系统中文语音，压字幕需中文字体。Windows 可将 `python` 换成 `py -3`，Linux 和 macOS 可用 `python3`。

```sh
python studio.py doctor --task edit --stems
python studio.py doctor --task kite
python studio.py preview "studio-data/首映" --kite --stems --resolution 1080p
python studio.py health "studio-data/首映" --deep
python studio.py screening "studio-data/首映" "studio-data/首映-审片.zip"
```

- 首次用新目录。`--kite` 默认 720p，`--minute` 是竖屏双人走位练习，`--demo` 是横屏渡轮示例。第二次运行去掉新建参数，按需保留 `--stems` 等导出选项。
- 输出 JSON 中的 `video` 指向 MP4，`board` 指向本机审片页。缺少系统语音时自动模式会保留字幕和可看的待审版本，状态为 `HOLD`。缺少可识别的中文字体时预演改用独立字幕。
- 审片页可拖动波形、查看质检提示和候选、切换字幕文本、填写建议。关闭前请点“导出意见”。`feedback` 先预览字幕差异，核实后才能应用。
- `reused_export=true` 表示复核后沿用了同一份成片。`preview --fresh` 强制另存。`edit` 默认另存，`--reuse` 可复核后沿用。

## 怎样做自己的片子

| 可以直接告诉 Agent | 制作入口 |
|---|---|
| “把这段故事写成五个有因果关系的镜头，角色和服装要一致。” | [导演指南](.agents/skills/h3-studio-22-preview/references/direct.md) 和 [工程规范](schemas/film-v2.json)。`new --idea` 单独使用时只提供计时骨架 |
| “读这份中文剧本，保留旁白和表演提示。” | `new --screenplay`，支持 [Fountain 示例](examples/last-message.fountain) 和中文角色对白 |
| “找出原片中的切点和静音，保留我的原声，缩短第二场。” | `scan` 后用 `import-video` 建独立本地工程。先确认所用素材的真实授权 |
| “背景慢推，前景的人更快，灯在说完话后亮起。” | `layers` 图层与关键帧、`compose` 本机合成、`effects` 镜头内音效 |
| “只改第三镜的英文字幕，画面和配音别动。” | `translations`、`feedback`、`edit --reuse` 和字幕分屏 |
| “把已有横版另存成竖屏，第二镜跟住说话人的脸。” | `reframe` 从无压字剪辑移动取景窗口、重新排字幕，并核对音频流 |
| “把这版交给后期，再存一份换电脑能续拍的工程。” | `handoff` 交接画面与独立音轨，`snapshot` 备份完整工程 |
| “从上次断开的地方继续，只处理预算内的下一批。” | [体检、候选、分批和迁移](docs/WORKFLOW.md)，[Colab 说明](docs/COLAB.md) |
| “先算复制模型要多久，检查上次回执还有哪几项没回来。” | `preflight` 做容量和 CU 情景估算，`inspect-return` 只读核对。`resume-loop` 只支持原本机模拟 |

## 安装、隐私与云端试拍

- **工作区技能**　源码目录已含启动入口。要在其他工作区使用，可运行 `python tools/release.py`，将 `dist/H3-Drama-Studio-2.2.0a1/h3-studio-22-preview-2.2.0a1-skill.zip` 解压到目标工作区的 `.agents/skills/`。保留技能、运行包和校验文件。宿主未自动发现时，可直接指定 `SKILL.md` 或使用命令行。
- **工程隐私**　作品放在 `studio-data/` 或仓库外。完整快照可能包含剧本、历史候选和录音。审片副本仍会展示作品本身，发送前请核查内容。详见 [隐私说明](SECURITY.md)。
- **云端试拍**　可先用本机回环模拟任务传输。项目不会读取 Google AI Pro 或 Ultra 账户权益、购买额度或申请显卡。真实 Colab 和模型推理尚未实机验证。开始前请单独核实授权、预算与模型许可，参见 [试拍说明](docs/COLAB.md)。
- **开源许可**　独立社区项目采用 [MIT 许可](LICENSE)。第三方软件、素材、声音和模型按各自条款使用，详见 [权利与来源](NOTICE.md)。源码中不含模型权重或用户作品。

### 继续阅读

[2.2 操作指南](docs/STUDIO.md) · [制作手册](docs/PRODUCTION.md) · [构建与测试](docs/DEVELOPMENT.md) · [版本记录](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md)
