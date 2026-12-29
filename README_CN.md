![MiniMax H3 Drama Studio · 海上灯塔与末班渡轮](docs/studio.svg)

**简体中文** · [English](README.md) · [下载 v2.1.0 源码](https://github.com/zmbeacon/minimax-h3-drama-studio/archive/refs/tags/v2.1.0.zip) · [试用 2.2 预览版](https://github.com/zmbeacon/minimax-h3-drama-studio/tree/v2.2.0a1) · [旧版与迁移](docs/MIGRATION.md)

# MiniMax H3 Drama Studio 2.1 正式版

在 Codex 或 Antigravity 里说出一个故事，先在本地看一版有对白、走位和字幕的短片。你可以按镜号返工、比较不同拍法，或从上次停下的章节继续。

**v2.1.0** · Python 3.11+ · FFmpeg · [MIT](LICENSE) · [验证范围](docs/VALIDATION.md)

> 从 1.x 升级时，请保留原目录，在新目录打开 2.x。原来的脚本、笔记本和示例都保留在 [1.x 快照](https://github.com/zmbeacon/minimax-h3-drama-studio/tree/684caf5d3f665fbd72a496388f68f2bef199d370)。

## 先看一部 30 秒短片

解压源码，用 Codex 或 Antigravity 打开包含 `studio.py` 的目录，让 Agent 使用仓库内的 [h3-studio-21](.agents/skills/h3-studio-21/SKILL.md)。直接发这段话即可。

> 用 h3-studio-21 在 studio-data/首映 建一个新工程，预演竖屏短片《留一分钟》。只用本机 CPU。重点检查两个人的站位、怀表交接和时间差。给我成片、字幕、审片页和还没验证过的地方。

### 手动运行

在工程根目录运行下列命令。Python 3.11 或更高版本即可启动。Windows 可以把 `python` 换成 `py -3`，Linux 和 macOS 可以用 `python3`。

```sh
python studio.py doctor --task edit
python studio.py preview "studio-data/首映" --minute
python studio.py health "studio-data/首映" --deep
python studio.py screening "studio-data/首映" "studio-data/首映-审片.zip"
```

- `--minute` 新建竖屏《留一分钟》，`--demo` 新建 24 秒横屏《末班渡轮》。已有工程去掉示例参数。
- `preview` 复核最近一次符合条件的导出后会尽量沿用相同成片。加 `--fresh` 才会强制另存。`edit` 默认另存，需要复用时使用 `--reuse`。
- 恢复工作先看 `health`。损坏、失联、恢复候选和缺失引用会一起列出。`health --deep` 加做指定输入解码和环境检查，不开启拍摄。
- 媒体制作需要 FFmpeg 和 ffprobe，含 libx264、AAC、libass 及音视频滤镜。预览中文请安装支持中文的字体和系统语音。若自动语音不可用，会保留带字幕的待审版并返回 `HOLD`。可先看时间轴。
- 本机可用 Windows System.Speech、macOS 的 say 或 Linux 的 espeak-ng。文字预演不依赖这些工具。编剧和计划只需要 Python 标准库。
- 输出 JSON 的 `video` 指向 MP4，`board` 指向静态审片页。页面使用相对路径，请保留整个工程目录。意见只保存在当前页面内，关闭前点“导出意见”。

## 做自己的片子

> 用 h3-studio-21 把“最后一班列车错过了，站员却为她打开了另一扇门”写成 30 秒竖屏短剧。两个人，三段动作，结尾不用解释。先列镜头，再做本地有声预演。第二场要看得出两个人在同一侧，配乐只用我提供的素材。

宿主 Agent 负责创作和理解口语。它可以写出人物造型、调度、台词、参考素材和连续性要求。命令行的 `new --idea` 只会拆段计时。普通工程用程序绘制角色走位、部分道具和有限的背景类型。系统配音和动态示意图用于核对调度与节奏，无法证明真实模型的角色一致性、嘴型和表演效果。

可继续直接说“只给第四镜另拍一条，保留原版”“第二句对白提前八帧，其他画面不动”“从上次断开的章节继续”。Agent 会先看当前版本和依赖，只有指明的镜头进入返工任务。后续镜头如引用变更的尾帧，会单独标出。

| 需求 | 操作与产物 |
|---|---|
| 快速出稿 | 单镜 [示例](examples/one-shot.json)、双人 [示例](.agents/skills/h3-studio-21/assets/ferry.json)、[JSON Schema](schemas/film-v2.json) |
| 看镜头和意见 | `board PROJECT --html` 生成离线审片页。`notes PROJECT FILE.json` 登记意见，不会开拍 |
| 预演与返工 | `plan` 查看任务，`simulate` 生成占位素材，`choose` 选用候选，`edit` 另存剪辑 |
| 导入现有素材 | `ingest` 单镜导入本地媒体。使用 `--backend local` 剪辑 |
| 检查成片 | `timeline.json`、`qc.json`、`overview.jpg`、按需输出 SRT 和 OpenTimelineIO |
| 长片工作 | `--chapter` 按章节编排，`snapshot` 和 `restore` 迁移完整工程 |
| 核对云端流程 | `loop` 在本机演练发包与回收。见 [Colab 试拍说明](docs/COLAB.md) |

## 安装、隐私与云端试拍

- **工作区技能**　源码目录已含启动入口。要在其他工作区使用，可运行 `python tools/release.py`，将 `dist/H3-Drama-Studio-2.1.0/h3-studio-21-2.1.0-skill.zip` 解压到目标工作区的 `.agents/skills/`。保留技能、运行包和校验文件。宿主未自动发现时，可直接指定 `SKILL.md` 或使用命令行。
- **工程隐私**　作品放在 `studio-data/` 或仓库外。完整快照可能包含剧本、历史候选和录音。审片副本仍会展示作品本身，发送前请核查内容。详见 [隐私说明](SECURITY.md)。
- **云端试拍**　可先用本机回环模拟任务传输。项目不会读取 Google AI Pro 或 Ultra 账户权益、购买额度或申请显卡。真实 Colab 和模型推理尚未实机验证。开始前请单独核实授权、预算与模型许可，参见 [试拍说明](docs/COLAB.md)。
- **开源许可**　独立社区项目采用 [MIT 许可](LICENSE)。第三方软件、素材、声音和模型按各自条款使用，详见 [权利与来源](NOTICE.md)。源码中不含模型权重或用户作品。

### 继续阅读

[2.1 制作指南](docs/WORKFLOW.md) · [制作手册](docs/PRODUCTION.md) · [构建与测试](docs/DEVELOPMENT.md) · [版本记录](CHANGELOG.md) · [参与贡献](CONTRIBUTING.md)
