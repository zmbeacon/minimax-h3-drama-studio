# 2.2 操作指南

可以全程让 Codex 或 Antigravity 执行下列操作。示例以源码根目录为起点，独立 Skill 将 `python studio.py` 换为技能里的 `python scripts/studio.py`。工程路径由调用方指定。首次新建要求目录不存在。占位值 `DIGEST`、`CUT`、`REVIEW.json` 需要替换为实际输出或文件。

## 一部能拆开的示例

`doctor --task kite` 检查生成插画与声音所需的本机工具。`doctor --task edit --stems` 额外检查 FLAC 和分轨滤镜。`doctor --task reframe` 检查换画幅的全部模式。它们不会安装软件。

```sh
python studio.py preview studio-data/wind --kite --stems
python studio.py health studio-data/wind --backend sim --deep
python studio.py board studio-data/wind --html
```

《风停以后》从[剧本](../examples/last-message.fountain)出发，按专用分镜组装 2 章、5 镜、684 帧。首次创建时用 `--resolution 1080p` 可让程序先生成两倍线性尺寸的插画，再合成到 1920 × 1080。默认使用 1280 × 720。示例按实际配音能量切换角色口型，只提供粗粒度说话动作。

| 片中位置 | 建议复核 |
|---|---|
| S0001 | 纸鸢从画外落到旧天线。树、站房和天际线的移动速度不同 |
| S0002、S0003 | 阿禾和顾岚分处画面两侧。对白的停顿和表情跟随实际试音 |
| S0004 | 检查三户亮灯次序。注意画面推近时灯光与窗户是否贴合 |
| S0005 | 记录簿新增一行，铅笔音效在旁白下方，末尾淡黑 |

查看输出的 `video`、`board` 和 `files`。离线审片页和视频保持相对位置。缺少语音时状态为 `HOLD`，仍然可看片。普通模板只有通用调度示意，专用插画只属于这个案例。换项目时提供自己的分层图或先让 Agent 按素材要求创作。

## 从现有剧本起步

```sh
python studio.py new studio-data/script --screenplay examples/last-message.fountain
python studio.py board studio-data/script
python studio.py check studio-data/script
```

识别常用的 `INT.`、`EXT.`、`.自定义标题`、`内景：`、`外景：`、`场景：`。角色可用独立行的英文大写名字或 `@名字`，也支持 `名字：台词`。可用括号注明表演方向。`旁白`、`V.O.` 或 `O.S.` 做画外音。用空行分隔段落，`!` 强制解析为动作。双人同时讲话需先改编成顺序对白或使用混合录音。

同场复用人物标识和站位，脚本行号写入镜头 notes。长台词按标点拆分，单章上限 240 镜，导入上限 1,200 镜。场次名过长、无对白的角色提示和超限情况会返回错误。只实现已列出的格式，格式强调、转场指示和注释不承担拍摄控制。Agent 要复核说话人、角色是否出镜、场景、语言和时长，补齐细节后再 `revise`。初稿中的计划开口和粗略节奏不构成口型、音色或对白时码的验证。

## 把已有视频变成可重剪工程

先取得使用权并核对素材。在原片外创建新目录。下面的 `SOURCE.mp4` 替换为实际路径。

```sh
python studio.py doctor --task scan
python studio.py scan SOURCE.mp4
python studio.py import-video studio-data/recut SOURCE.mp4 --rights "填写真实来源和授权范围" --approve DIGEST
python studio.py edit studio-data/recut --backend local --sidecar-only --stems
python studio.py board studio-data/recut --backend local --html
```

- 源片保持不动。扫描按 24 fps 时间轴计算切点，`approval` 绑定文件内容和扫描结果。导入带上完整确认码时，如果结果不同就停止。`--cuts 45,103,201` 可指定人工切点，`--cuts none` 可取消自动切点。导入时使用相同参数。每段至少 6 帧，超 60 秒的段落继续均分。
- 默认 `--threshold 15`、`--min-frames 15`。以 FFmpeg 场景变化分数选点，相近时保留更强的变化。只生成建议，不会按“检测到静音”删除时间。覆盖整段的近静音会标为 `mute`，需要保留轻声时听原片并改回 `ambience`。没有音轨的素材保持静音。
- 单次导入上限 2 小时、2,400 个片段，处理第一路视频与第一路音频。标准化到固定帧率再拆分，因此画面会重新编码。导入时需要临时空间，长片先确认磁盘容量。镜头原声保留原来的动态，成片另做全局技术检查。
- `source-map.json` 保存帧号、检测边界和摘要。`origin`、`source_in`、`source_frames`、镜号与原片记录关联。调整 `trim`、`frames`、`speed`、镜序和转场时保留来源信息。在原始区间内修改无需重新导入。成片交接前保留源视频，工程快照含拆分后的工作副本。
- 用 `local` 轨道处理。混合工程先备齐各类本地镜头。图层用 `compose`，单个已授权镜头用 `ingest`。图层和原片不随 H3 模型任务上传。

## 图层、声音与字幕

具体字段示例见 [Agent 操作参考](../.agents/skills/h3-studio-22-preview/references/studio.md) 和 [JSON Schema](../schemas/film-v2.json)。可以用 `new studio-data/art --kite` 生成包含完整素材和参数的工程，再由 Agent 在其副本中修改。坐标 x、y 是中心相对画布的比例，width 是图片宽度相对画布宽度的比例。`in` 和 `out` 用原始图层镜头的帧号。项目、镜头和图层的终点均不含末端边界。

| 改动 | 对原片和后期工作的影响 |
|---|---|
| 改关键词、音量、字幕或音效 | 字幕和独立声音只重剪。模型提示、原生对白或视觉参数改变时看 `plan` 的任务列表 |
| 替换一张参考图或动画层 | 只影响使用此素材的镜头及依赖它的后续镜头 |
| 替换 `response` 的轻声或重音图 | 图层底片可复用，表情按新文件和试音时窗重新叠加 |
| 改图层最终分辨率 | 该分辨率是本机图层拍摄参数，图层需要重新合成。普通动态分镜模拟仍为轻量尺寸 |
| 改一条配音 | 同一段实际声音可复用，处理后的音量、时长和相应表情会重新核对 |

`effects` 使用 `effect` 类型的有权使用的文件。音效相对于某镜的 `at` 帧落位，音频入点、时长和淡变都用帧表示，内部每帧 2,000 个采样点。允许音效跨镜和叠加。最长一条 60 秒，截取超出文件或整片范围会拒绝。章剪只包含在本章起音的事件，越过章尾会在时间轴标出。`room` 和 `music` 用已有获授权轨道，音乐在对白窗附近压低。

`translations` 提供原文以外的字幕，最多 12 条语言轨。每种语言覆盖所有有字幕的镜头。Agent 翻译并核校后写入，运行时只排版和对齐。`--subtitle-lang en` 把英文选为主轨，`--sidecar-only` 关闭压字。原文和译文使用合成后同一段时间窗，各自分页。输出 `captions.srt` 和 `captions.vtt` 指向所选语言，有译文时另写每种语言文件。速度或容量超过阈值的轨道也会进入待审状态。

## 审片和意见

1. 打开 `board PROJECT --html` 返回的文件。播放、选镜或用键盘在声音波形上逐帧定位。翻译下拉框切换的是审阅文本，已经压进视频的字幕保持不变。无压字时页面按当前时间显示主字幕。
2. 普通意见写在下方，改字幕使用专门的建议框。导出 JSON。`notes PROJECT REVIEW.json` 只登记意见。`feedback PROJECT REVIEW.json` 只预览字幕替换。跨工程、过期剪辑或已换镜的文件会被拦截。
3. 经核实采用，用 `feedback PROJECT REVIEW.json --apply DIGEST` 写入剧本新版本。`DIGEST` 来自上一步的 `digest`。回写只影响已有字幕字段，原始台词和录音保持原值。重新剪辑，再生成审片页。未被采用的文字意见不会部署任何操作。

## 同一份剪辑导出不同画幅

需要横屏主片、竖屏预告或方形副本时，给 Agent 明确拍摄画幅和成片画幅。用 `reframe` 可以保留选用镜头和原始的 AAC 音频流。输入需要技术通过的无压字剪辑，副本写入工程外的新目录。

```sh
python studio.py edit studio-data/wind --backend sim --voices system --sidecar-only --stems
python studio.py reframe studio-data/wind CUT studio-data/wind-phone --aspect portrait --fit blur
python studio.py reframe studio-data/wind CUT studio-data/wind-square --aspect square --fit cover --focus framing.json --subtitle-lang en
```

默认 `blur` 等比保留完整画面并用模糊背景填充空白。`pad` 用深色底。`cover` 裁满目标画幅，默认中心构图，允许提供构图文件。输出默认 720p，可指定 `--resolution 1080p`。新画幅会重排字幕，`--sidecar-only` 只保留独立字幕。画面会重新编码。源图被裁去的细节或原本不存在的分辨率不能通过放大恢复。

```json
{
  "S0002": [[0, 0.435, 0.5], [86, 0.443, 0.5], [131, 0.47, 0.5]],
  "S0003": [[0, 0.577, 0.5], [121, 0.538, 0.5]]
}
```

每组分别代表相对帧号、水平中心、垂直中心。坐标范围 0 到 1。每镜最多 16 个点，从 0 帧开始，平滑移动。转场重叠部分从后一镜头开始计算。没有指定的镜头居中。镜头边缘自动限制在原画面内。重新观看人物面部、画外字、转场和片尾，检查 `framing.json` 与 `qc.json`。成片中的固定文字与动作无法靠换字幕修改。画幅副本不改变主剪辑选用状态，模拟文件保留模拟标志。

## 三种交接方式

| 用途 | 命令和内容 |
|---|---|
| 只给人看片 | `screening PROJECT OUT.zip` 打包页面、当前主字幕与视频。完整解压后打开 `index.html` |
| 给后期调整音效、配音或字幕 | `handoff PROJECT CUT POST.zip --otio`。所有导出语言、独立 FLAC、无声无压字画面、参考混音、切点 CSV 和可选 OTIO |
| 换机器续拍 | `snapshot PROJECT ARCHIVE.zip`。使用可信 SHA-256 在新目录 `restore ARCHIVE.zip NEW --sha256 DIGEST`。带有私有素材与制作记录 |

后期交换要求技术通过的 `--sidecar-only --stems` 剪辑。`CUT` 是该剪辑返回的 `id`，预演返回字段是 `cut`。默认可以省略 `--otio`，使用该选项需另装 OpenTimelineIO。所有目标 ZIP 保存在工程外，现有同名文件不会被覆盖。

```sh
python studio.py edit studio-data/wind --backend sim --voices system --sidecar-only --stems
python studio.py handoff studio-data/wind CUT studio-data/post.zip --otio
```

`edit --otio` 是双轨交替的原片参考时间轴，依赖完整工程。`handoff --otio` 是可移动的锁画时间轴。后者的转场和声音驱动表情已经渲染进画面，按镜头第一次出现分段。FLAC 分轨在总线限幅前抽取，原生开口声保留在原声轨里。`reference.m4a` 只用于对照，避免重复混音。不同剪辑软件的导入行为仍需逐个实测。

制作副本和压缩不等于签收或对外发布，模拟文件保留标志。检查录音、未公开译文和素材的使用范围。更多 [迁移、选镜与长片说明](WORKFLOW.md) 及 [验证记录](VALIDATION.md)。
