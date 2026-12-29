# 2.2 预览版制作与迁移指南

版本号为 2.2.0a1。宿主技能为 [h3-studio-22-preview](../.agents/skills/h3-studio-22-preview/SKILL.md)，可与 `h3-studio-21` 正式版、`h3-studio` 2.0 分开选择。沿用 schema 2。先用旧引擎的 `snapshot` 留存原件，在 2.2 工作区用 `restore` 恢复到另一目录。避免两个引擎同时写同一工程。2.2 新增字段和导出记录不保证能被旧版读取。

想尝试 `--kite`、剧本导入、整片拆镜、分层合成、音效、双语字幕、反馈或后期交换，请先看 [2.2 操作指南](STUDIO.md)。以下以 2.1 已有的竖屏例子介绍共用操作。

## 第一遍看什么

在 Codex 或 Antigravity 中说“用 h3-studio-22-preview 本地预演《留一分钟》，核对怀表从谁手里交给谁，指出需要复看的时间点。不要发云端任务。”

```sh
python studio.py preview studio-data/minute --minute
python studio.py report studio-data/minute
python studio.py screening studio-data/minute studio-data/minute-screening.zip
```

新示例是一个普通的 [30 秒竖屏工程](../h3studio/resources/minute.json)，可以自行修改。画面按角色身份、服装特征、场景描述、起止位置和持有物绘制。第四镜两人的手在画面中间交接，下一镜检查时间差。系统语音用于试读。预演通过带通滤波的合成噪声标注进站、脚步、交接和秒针的时机。

通用绘图目前只显示有限的站台、水岸或室内背景，以及简化的钟表、信封、灯和物体。场景与服装依赖关键词。调度主要沿水平方向，交接只示意主要道具。不要根据它判断真实模型的造型、透视遮挡、嘴型或表演。

## 控制长片重剪耗时

恢复工作先运行 `health PROJECT --backend sim`。加 `--deep` 检测外部素材解码能力。它会同时列出素材问题、可恢复候选、未结算任务和当前剪辑。若预演返回 `NEEDS_SELECTION`，检查审片页与 `proposal.changes`，明确选用后再重剪。重复预演不会为同一未采用版本反复出片。

相同输入的 `preview` 可验证并直接返回当前已通过检查的成片。`edit --reuse` 可以显式启用这一行为。已知失败、待确认、任一文件缺失或校验不符、导出配置或后期音频变化时不会复用成片。`preview --fresh` 另存新版本，`--no-cache` 同时跳过成片和分组缓存。读取之前已验证的技术报告会标注 `reused_export=true`，没有重复进行物理渲染。

画面扫描将低运动与近乎停帧分开。全黑和无声对白仍单独拦截。微小画面变化保留在 `picture.observations`，可在审片页点击“查看微动段”。

2.0 的一小时预演在本机重剪约需 12 分钟。2.1 将片段的处理结果和每组最多八段的合并结果一起缓存。每次从整片开始核对，命中一个完整分组便复用它所覆盖的全部镜头。单镜修改只重做受影响的部分和它所在的合并节点。

- 片段键包含原文件校验值、入出点、速度、帧长、淡出、声音模式、目标尺寸、滤镜版本和 FFmpeg 环境信息。合并键另含顺序、转场和重叠帧数。独立字幕和混音在后续步骤执行。
- 已选原片每次都要先通过完整性校验。缓存缺失或损坏会重算。更换已采用候选时，先检查引用它的下游镜头。缓存无法绕过旧片或数据损坏拦截。
- 默认限额为 4,096 MiB，以本工程的中间 MKV 文件合计大小计算。使用 `--cache-mib 512` 限制追加空间，或 `--no-cache` 跳过读取和写入。调低上限不会删除旧缓存。目录位于 `.h3/conform/`，不在快照和发布包内。处理私人素材时缓存也应按私人媒体保管。
- 观察 `cache.reused_shots`、`rendered_shots`、`merged_groups`、`damaged` 与 `skipped_writes`。后期仍会渲染最终音视频、处理字幕和重新检查成片。交付哈希对应每个新文件。

## 成组选镜、重拍和撤销

《留一分钟》的第四、第五镜使用同一件道具，可以成组比较。对于《末班渡轮》这样的工程，S05 直接沿用 S04 的尾帧，需同时核对上下游。先执行下列两步，记录第二步返回的 `ticket`。

```sh
python studio.py plan studio-data/minute --redo P04,P05
python studio.py simulate studio-data/minute --redo P04,P05
```

1. 用 `adopt PROJECT --ticket TICKET` 预览，或 `adopt PROJECT --takes TAKE_A,TAKE_B` 明确指定候选。查看 `changes`、`needs_review` 和 `review_cuts`。选择顺序不影响验证。成组处理可避免只切换上游的中间状态。
2. 确认要采用这一组时，在原命令追加 `--apply DIGEST`，DIGEST 来自这次预览的 `approval`。写入失败整组回滚。只改变选用记录，不安排生成。
3. 用 `adopt PROJECT --undo EVENT` 预览恢复，EVENT 用刚才返回的 `event` 号。检查影响后同样追加新确认码。若已另行改选，系统不会用旧记录覆盖新决定。

部分候选过期、文件损坏、上游不匹配、存在未结算的相关任务，或确认后记录变化，都会阻止整组采用。可用的旧候选优先于新增拍摄。

## 按预算查看下一批

```sh
python studio.py plan studio-data/minute --backend h3 --next
python studio.py plan studio-data/minute --backend loop --next C01
python studio.py loop studio-data/minute --next C01
```

`--next` 先考虑必要的设计图，然后在满足任务数、墙钟和估算预算的范围内选择连续的一批镜头。可选章号。`batch.phase` 是阶段，`boundary` 说明停止原因，`forecast` 是在当前假设下的剩余估算。未回收或不确定的批次保留风险额度。遇到需要明确选用的候选时不会自动跳过。每次只生成一份可核对的批次计划，不会自动申请 GPU、购买单位或授权后续批次。详见 [Colab 说明](COLAB.md)。

## 画面检查、对白和审片

- 在压入字幕前扫描黑场、低运动段和镜内突变，排除计划中的常规切点及转场。约 0.4 秒黑场、1.35 秒低运动段或超过阈值的突变会产生可定位的提示。提示可能是静止构图、钟表特写或刻意的剪辑。全片黑屏会拦截交付。检测依据是像素变化，不能判断人物身份和剧情逻辑。
- 原生对白有时间证据时，另行测量对应窗口的音频能量。窗内静音会拦截，检测到能量不代表文字、声音身份或嘴型正确。按词核对仍需本地识别模型或实际复听。
- 按画幅调整字幕大小，以字宽和标点选换行。较长内容按可用时间分屏，`boundary=proportional` 表示按文字长度分配，不能声称逐词定位。阅读过快会输出 `UNKNOWN_CAPTION_SPEED`。检查 `timeline.json` 的 `captions` 数组。
- 完整审片页保留原片候选、时间码和对比。精简包仅保留 `index.html`、当前 MP4 和可用的 SRT。解压后打开页面。它包含片名、可见台词、镜号、候选编号和检查结果。看片副本仍可能包含敏感内容。程序不会发送或发布文件。
- 外部意见通过 `notes PROJECT FILE.json` 导入。过期剧本、改选候选或不同剪辑会被拒绝。审片包不能代替工程快照或正式交付。
