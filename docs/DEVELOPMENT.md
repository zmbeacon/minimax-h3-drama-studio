# 工程与构建

核心仅需 Python 3.11+。本地流程从不导入 ComfyUI 或网络模型。所有长任务按工程互斥。生产数据放在源码树外或 `studio-data/`，勿把 SQLite 工程直接放入多个客户端同时写入的同步盘。

| 模块 | 职责 |
|---|---|
| `contract.py`、`film.py`、`draft.py` | 架构约束、分镜和台词、素材依赖、空间连续性、编译模型输入 |
| `ledger.py`、`plan.py`、`metrics.py` | SQLite、选用记录、候选、预算、净片长统计 |
| `engine.py`、`previz.py` | 本地导入、动态图板和技术验收 |
| `timeline.py`、`edit.py`、`media.py`、`speech.py` | 整数帧和采样时间轴、剪辑、混音、语音与检查 |
| `h3.py`、`exchange.py`、`worker.py` | 节点图、只读模型清单、批次、回执和隔离运行时入口 |
| `board.py`、`resources/screen.*` | 离线审片页和意见校验 |
| `project.py`、`util.py` | 项目版本、允许清单、快照、原子文件写入和锁 |
| `publication.py`、`distribute.py`、`tools/release.py` | 运行包、笔记本、源码包、独立 Skill 与发布自测 |
| `blocking.py`、`captions.py` | 预演人物节点与步态、视觉锚点、字宽和字幕分屏 |
| `selection.py`、`batches.py` | 依赖感知的批量选用与撤销、下一批预算 |
| `conform.py`、`diagnostics.py` | 合成树、局部重算、画面时码和对白窗检查 |
| `health.py` | 工程体检、外部素材、候选恢复建议和回执状态 |
| `screenplay.py`、`recut.py` | 剧本解析、场景与静音探测、导入影片和来源记录 |
| `layers.py`、`performance.py` | 摄影机和图层变换、按实际配音电平叠加表情 |
| `kite.py`、`kite_art.py` | 《风停以后》的分镜、可替换插画与程序化音效 |
| `effects.py`、`handoff.py` | 按采样定位音效、后期交换文件及 OTIO 回读 |
| `preflight.py`、`recovery.py` | 模型容量与时长试算、回执只读分类、仅本机模拟的续跑 |
| `reframe.py` | 无压字剪辑的多画幅构图、字幕重排和压缩音轨核对 |

### 状态与故障恢复

本地任务先登记 `QUEUED`，实际轮到时转为 `RUNNING`。重启重新取得工程锁后，未开始的任务取消，执行中的任务登记失败。远程任务使用 `AWAITING` 和持久化提交意图。无外部确认的任务不能自行判定为失败。终态包括 `READY`、`REJECTED`、`CANCELLED`、`FAILED` 和 `LOST`。

镜头配方绑定轨道适配器版本、模型清单、生成参数、外部文件哈希和上游候选编号。配方相同且本地字节核验通过才允许跳过。后期设置单独进入导出检查。采用历史镜头不会重写文件。配方发生不兼容变更时，应显式更新对应的适配器版本。

### 本地检查

```sh
python -m unittest discover -v
node --test tests/screen.test.cjs
python -m tests.stress studio-data/stress-300 --seconds 300
python tools/release.py
```

Python 测试的媒体用例需要 FFmpeg。可选安装 jsonschema 和 opentimelineio 可启用规范和交换文件的额外校验。JavaScript 测试使用 Node 内置测试器和隔离的页面元素替身，不会访问浏览器或云端。长片压力测试独立运行，材料全部为合成标尺。可用 Ruff 格式化和检查。可选的本机 Python wheel 构建采用 `python -m build --wheel`。

### 本地打包

`tools/release.py` 只收集逐项列出的公开文本文件，检查链接、样例、技能名、版本和隐私模式。向新目录写入源码 ZIP、独立 Skill ZIP、Colab 套件 ZIP、原始运行包和 `SHA256SUMS`。测试会在临时目录解压这些自建文件，使用隔离 Python 运行入口，验证损坏的副本不能启动。不会访问 GitHub 或更改远程仓库。再次打包用 `--output NEW_DIRECTORY`。

如需公开，优先使用源码 ZIP 或经过复核的 Git 跟踪文件。不要上传整个本地工作目录。工程快照、模型、语音和调试日志不属于源码发行物。另见 [许可说明](../NOTICE.md)。

### 增加供发行使用的文件

1. 引擎与运行所需资源列入 `h3studio/publication.py` 的 `RUNTIME_FILES`。新增非 Python 资源还需同步修改 `pyproject.toml` 的包数据清单。仅供源码、测试和技能使用的文件列入 `tools/release.py` 的 `FILES`。
2. 确认内容与授权后运行 `python -m unittest tests.test_publication tests.test_release -v`。打包会检查路径、文本格式、常见敏感信息和未执行的空白笔记本模板，再比对独立运行包与已审核的源码。
3. 在干净目录中构建，检查 `SHA256SUMS` 与每个压缩包的条目。公开前逐项核对 Git 暂存区、提交身份和提交说明。自动扫描只覆盖部分敏感信息模式，仍需人工复核。详见 [隐私与安全](../SECURITY.md)。
