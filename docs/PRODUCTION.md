# 制作手册

2.2 预览版用户请同时阅读 [特性、缓存与迁移](WORKFLOW.md)。本页描述与 2.0 共用的基础流程。

全篇以 `studio` 代指在仓库根目录执行的 `python -X utf8 studio.py`。也可以直接运行独立包里的 `python -X utf8 studio.pyz`。普通用户在宿主中描述需求即可。命令面向 Agent 和调试人员。

## 一部片的生命周期

```text
用一句话说明人物目标
  → Agent 编写分镜、资产表、状态变化和对白
  → 校验 film.json → 按章规划 → 预演或导入镜头
  → 查看并选用候选 → 制作时间轴 → 剪辑和混音
  → 技术检查 → 人工复核 → 按哈希交付
```

```sh
python studio.py new studio-data/river --manifest examples/one-shot.json
python studio.py check studio-data/river --media
python studio.py board studio-data/river
python studio.py preview studio-data/river
python studio.py report studio-data/river
```

快速预演只调用本机 CPU。在 `--voices auto` 下，本机无法合成对白会保留标有缺项的待审版。`--voices guide` 跳过代理语音，用户提供的独立录音仍然混入。`--voices system` 要求系统语音实际可用。`--sidecar-only` 只输出外挂字幕。`--otio` 要求当前 Python 已安装 OpenTimelineIO。

四个轨道分别保留独立的选用记录。`sim` 是本地模拟，`loop` 是本地传输模拟，`local` 是已有视频和图片导入，`h3` 使用未来授权的批次回执。省略轨道时以 `sim` 为默认，拍摄任务打包必须显式指定。

### 拍摄之前

- `doctor --task plan` 只检查 Python 层。`simulate`、`packet`、`qc`、`edit` 按工作检查本机能力。安装 FFmpeg 后要能从同一终端找到 ffprobe。缺中文字体可先用外挂字幕。Linux 可使用 Noto Sans CJK SC。
- 用 `new PROJECT --manifest FILM.json` 新建。自有素材需要放在新建工程的 `assets/`，与剧本相对路径一致。`new --story STORY.txt` 或 `--idea TEXT --seconds 30 --aspect portrait` 生成计时草稿。宿主再按 [导演指南](../.agents/skills/h3-studio-22-preview/references/direct.md) 编剧。
- `check PROJECT --media` 检查所有登记素材的字节内容、格式和声音。`schema` 输出指定版本的约束。未知字段、重名、非法路径、角色错绑、无解释的站位突变、引用循环和旧版格式都会被拒绝。
- `board PROJECT` 返回文字分镜。`board PROJECT --html --backend sim` 可以在无成片时审分镜。已经打开的页面是生成时的快照，切换候选或重剪后重新生成。

### 指定范围和换镜

下面的命令依次演示保留原镜、添加一个候选、查询编号和明确选用。

```sh
python studio.py status studio-data/river
python studio.py plan studio-data/river --redo S001
python studio.py simulate studio-data/river --redo S001
python studio.py status studio-data/river
python studio.py board studio-data/river --html
```

先核对候选 ID。`choose PROJECT TAKE --reason "采用第二版"` 只改变选用指针。切回旧版用同一命令。需要继续用上一版时保留现有选择即可。`--only` 补缺并复用匹配结果，`--redo` 明确追加候选，`--casting` 仅处理定妆及场景图，`--chapter` 按章加必要的设计素材。四种范围互斥。缺依赖时先处理所需上游，不会扩大用户指定的精确范围。

时间轴用整数帧，24 fps。相邻两镜叠化会扣除共享区间。续拍从前镜最后一个实际显示的源帧取图，与剪辑使用同一条取样规则。原生口播镜限定正常速度。长片按章节分段验证，最终按统一时间轴重新合成。每批合并输入最多 8 个，长片需预留足够工作磁盘。

### 改剧本、对白和配乐

1. 读取 `status PROJECT` 返回的 `revision`。在工程外的私人工作目录写拟修改的完整 JSON。
2. `revise PROJECT --manifest NEXT.json --base REVISION` 防止并行修改丢失。`history PROJECT` 查询记录。恢复已保存版本用 `revise PROJECT --revision OLD --base CURRENT`。旧原片和剪辑不会被删除。
3. `plan PROJECT` 核对变化。只改独立字幕、后期配音、配乐或环境音时，原始画面仍可复用。变更直接生成的台词会改变该镜拍摄计划。修改上游图或采用另一版尾帧会使相关下游过期。最终以相应轨道的 `plan` 和 `status` 为准。
4. `edit PROJECT --backend sim --voices system` 导出新剪辑。全片剪辑和单章剪辑保留不同编号。中文版示例的系统占位声音会做轻微音调区分。用户录音不会使用这种处理。

`speech.mode` 支持 `native`、`voiceover`、`ambience`、`mute`。已有语音用 `voiceover` 加 `source=recording` 和 `asset`。角色本身的 `voice` 用于模型音色参考，只能绑定经过许可的音频。原生对白用 `align PROJECT SHOT --backend local` 核对听到的文本及每个词的起止时间。缺模型时可人工逐句确认后在剧本中填写 `cue_in` 和 `cue_out`。单有时间戳不能证明说话人或嘴型正确。

```json
{
  "assets": {
    "river_bed": {"kind":"room","name":"水声","file":"assets/water.wav","rights":"填入真实来源"},
    "cue_a": {"kind":"music","name":"片尾","file":"assets/ending.flac","mood":"warm","rights":"填入真实许可"}
  },
  "room":{"asset":"river_bed","gain_db":-3},
  "music":{"mood":"warm","offset":24,"gain_db":-4}
}
```

上面是工程片段。全片配乐从已授权素材按 ID 指定，或按情绪筛选后按 ID 排序选择首项。入点以帧计。短音轨会循环，片头片尾淡变。存在对白时按时间窗为人声让出音量。不会上网找音乐。现场音、独立对白和配乐在 48 kHz 立体声总线上混合。过长独白超过允许的有限变速范围时中止剪辑，避免截掉尾字。

可选本地模型使用独立的 Python 环境。Qwen3-TTS 的 CustomVoice 需要 `qwen-tts`、`soundfile`、`torch` 及本地 `H3_QWEN_TTS` 目录，填写对应的 `voice_name`。原生对齐需要 `qwen-asr`、`torch`、`H3_QWEN_ASR` 与 `H3_QWEN_ALIGN`。只读本地已准备的模型，指定 CPU。系统不会自动下载。SDK 签名使用替身测试过，真实模型和语种效果尚待实机验证。

### 导入和交付

- `ingest PROJECT UNIT FILE` 按 ID 导入单个 MP4 或 PNG。先导入分镜所依赖的设计图。已选用时再导入需要 `--redo`。视频用 24 fps，长度覆盖裁切和变速后的源区间。除明确静音外需要可用音频。带有本工具模拟标记的视频不能直接转入正式轨道。来源标记只能防常见误操作。
- `edit PROJECT --backend local` 输出 `cuts/<id>/film.mp4`、`timeline.json`、`qc.json`、`cut.json` 和 `overview.jpg`，有字幕时附 `captions.srt`。可选 `timeline.otio` 使用两条视频轨保存完整重叠区间。具体叠化、音轨与字幕决策记录在元数据和时间轴，非编软件内可能需要重新关联或还原效果。
- `notes PROJECT NOTES.json` 核对工程、剧本、轨道、成片与镜头版本，仅把意见写入记录。`report` 分开计算已选用净时长、历史技术通过原片总时长、当前有效的已验收时长和追加尝试。跨章重复交付按镜号去重。
- 技术检查输出 `PASS`、`UNKNOWN` 或 `FAIL`。后两者导出为 `HOLD` 并返回非零。`PASS` 在模拟轨只得到 `SIMULATION`。正式素材只进入 `REVIEW`，要核对剧情、连续性、表演、逐字对白、嘴型、音响、字幕、收尾与素材授权。
- 仅在用户逐项确认后执行 `deliver PROJECT CUT --video-sha SHA256 --reviewer NAME --checks LIST`。用 `deliver --help` 查看需要确认的项目。程序再次校验剧本、采用版本、配音、配乐、对齐证据和导出哈希，将签收和成片写到 `deliveries/<id>/`。实际复听、观感和授权仍需人判断。

### 日常保护

`snapshot PROJECT OUT.zip` 写到影片工程外，记录返回的 SHA-256。`restore OUT.zip NEW_DIR --sha256 DIGEST` 只恢复到新目录。仅从可信来源恢复。快照覆盖当前剧本及登记素材、工作记录、候选、已导出剪辑和签收记录，生成式缓存只收录剪辑所引用的语音。审片网页可重建。旧剧本里已移除的源文件需要另行保管。未结算的远程任务应先核对，快照不搬运未发出的任务包。

### 故障速查

| 代码 | 下一步 |
|---|---|
| `NEEDS_INPUT` / `STALE` | 核对引用图、前镜和当前候选。只补必要上游，或重剪过期的声音 |
| `CHOOSE_AVAILABLE` | 已有匹配素材，先检查它是否可以采用 |
| `UNSETTLED` / `UNKNOWN` | 有任务尚未结算，核对回执，禁止盲目重发 |
| `BATCH_LIMIT` / `WALL_LIMIT` / `CU_LIMIT` | 缩小范围，核对预算、耗时和上一批结果 |
| `PLAN_CHANGED` / `APPROVAL` | 重新检查当前计划，旧确认码已失效 |
| `TAKE_QC` / `SHOT_AUDIO` | 查看对应镜头的报告、可用时长和实际音轨 |
| `UNKNOWN_TIMING_…` / `LINE_MISMATCH` | 复听原声，补真实入出点或更正错误对白 |
| `CUE_OVERLAP` / `VO_TOO_LONG` | 调整时间窗，缩短或拆分台词 |
| `CORRUPT` / `DAMAGED` / `TAMPERED` | 保护现有文件，核对源盘，优先从可信快照恢复 |

除帮助和版本信息外，程序把结果 JSON 写到 stdout，进度写到 stderr。先判断退出码与 `ok`。失败仍可能保留有价值的待审文件。
