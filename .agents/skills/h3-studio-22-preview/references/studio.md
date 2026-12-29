# 2.2 素材与后期

`studio` 使用技能入口。示例里的 `PROJECT`、`SOURCE` 和摘要值均需替换为真实路径或命令返回值。工程用 24 fps，时间区间包含起点、不含终点。已有工程用 `revise` 提交新的完整剧本和基础版本号。

## 起点

- 剧本导入用 `studio new PROJECT --screenplay FILE --aspect portrait`。可试用[随包剧本](../assets/last-message.fountain)。识别场景标题、动作、`@角色` 加下一行对白、`角色：对白`、括号提示及画外音。输出是分镜草案，核对对白归属、连贯性和时长。英文大写台词前若需强制动作，加 `!`。不同时处理重叠对白。
- 用户自有成片先 `studio scan SOURCE`。核对 `cuts`、`segments`、`silence`。需要调整时用 `--cuts 36,95` 或 `--cuts none` 重新扫描。使用与扫描一致的参数运行 `studio import-video PROJECT SOURCE --rights "真实授权说明" --approve DIGEST`，摘要来自 `approval`。用 `edit PROJECT --backend local` 重剪。不要将导入工程交给 `preview` 或拍摄队列。
- 剪原片保留 `origin`、`source_in`、`source_frames`、镜号和 `source-map.json`。在可用范围内改 `trim`、`frames`、`speed`，或重新排列镜头。整段静音判定、自动切点需要听看复核。转场消耗重叠帧。
- 纸片动画、产品图和景片演示都可用 `mode=layers`。直接查看 `new PROJECT --kite` 创建的可运行样例。它是专门创作的一套图层，导入普通剧本不会自动得到同样的插画。

## 图层

使用 `file`、`rights` 登记自有 actor、prop 或 location。每镜 `layers` 按从后到前的顺序列 1 至 8 个图层。`paper` 为六位十六进制底色。图层镜头使用独立画外音或静音，不写 scene、positions、end 和 props 到镜头根部。

```json
{
  "asset": "kite",
  "start": {"x": 0.4, "y": 0.2, "width": 0.25, "angle": -5},
  "path": [{"frame": 42, "x": 0.55, "y": 0.4, "width": 0.3, "angle": 8}],
  "end": {"x": 0.7, "y": 0.6, "width": 0.22},
  "clock": "shot",
  "in": 6, "out": 108, "fade_in": 8, "fade_out": 10
}
```

上例用于至少 108 帧的镜头。中心坐标按画布宽高归一化，宽度按画布宽度，角度用度。`path` 最多 12 个中间帧，严格递增。默认平滑，`ease=linear` 可匀速。默认只在图层可见期运动，`clock=shot` 沿整镜轨迹移动。用它对齐亮灯和建筑等元素。

需要说话表情时给整镜不透明跟随层配置同画布的透明 PNG 局部图，镜头根部增加 `"response":{"follow":"actorA","soft":"quiet","strong":"loud"}`。需要正常速度、无 trim、整镜可见的唯一跟随层和实际配音。动作在剪辑时依据配音强弱生成，位于图层最上方，不能保证逐音素同步。

- 用户仅需模拟，运行 `studio preview PROJECT --stems`。
- 用户用授权图层完成本地制作，运行 `studio compose PROJECT`、`studio edit PROJECT --backend local --stems`。同工程其他本地镜头先导入。返工 `compose PROJECT --redo S001` 生成候选，按用户范围选用。
- 工程可用 `resolution` 指定 `720p` 或 `1080p`。普通分镜模拟保持低分辨率，纯图层模拟使用目标尺寸。

## 后期与审片

要把已有无压字剪辑做成竖屏时用 `reframe PROJECT CUT NEW_DIR --aspect portrait --fit blur`。`pad` 用深色底，`cover` 裁满目标画幅。用 `--focus FILE` 给 cover 指定构图点，例如 `{"S0002":[[0,0.4,0.5],[40,0.46,0.5]]}`。每镜从 0 帧开始写 1 至 16 组相对帧号和 0 至 1 的中心坐标。复看切点、说话人的脸、重点道具和固定文字。它不触发模型，副本音频流需和输入完全一致。模拟标志会保留。

1. `effects` 是定点音效列表。条目如 `{"shot":"S001","asset":"door","at":12,"in":0,"frames":18,"gain_db":-5,"fade_out":4}`。`door` 须为已登记的 `effect` 文件。起点按镜头内帧号，支持重叠和跨镜，全片结尾不截尾。若只导出单章，仅处理本章起音，章界截尾会写入时间轴。
2. 根部 `translations` 例如 `{"en":{"S001":"Welcome home."}}`，每种语言逐一覆盖所有有字幕的镜头。翻译由你依据原意编写或由用户提供。`--subtitle-lang en` 选择主字幕。`--sidecar-only` 保留干净画面，SRT 和 WebVTT 独立导出。`--stems` 导出等长 FLAC，原生对白仍在原声中。
3. 审片页会显示波形和主字幕，可切换审阅文本。导出的 JSON 用 `studio notes PROJECT FILE` 登记文字意见。`studio feedback PROJECT FILE` 预览已有字幕的修改。只在用户要求采用时传入同一文件及 `--apply DIGEST`，使用 `digest` 字段。普通意见不会当作命令执行。应用后重剪、更新审片页。
4. `screening PROJECT OUT.zip` 为最小看片副本。`handoff PROJECT CUT OUT.zip --otio` 需用 `--sidecar-only --stems` 生成的技术通过版本。包含无声画面、所有已导出的字幕和分轨，可移除 `--otio` 避免第三方库。转场和视觉动作已合入画面。`reference.m4a` 用于对照，不与分轨同时混音。`snapshot` 才能恢复原工程。核对隐私与使用授权后再交接。
