# Colab 试拍手册

**状态**　已做本机回环和离线故障演练，真实 GPU、Colab、Google Drive、模型、显存和生成速度未验证。下文是下一轮试拍流程。本工具不会登录账户、购买额度、申请 GPU 或自动保活。

## 先确认是否适用

[Google AI Pro 权益](https://support.google.com/googleone/answer/14534406?hl=en) 与 [Google AI Ultra 权益](https://support.google.com/googleone/answer/16286513?hl=en-GU) 分别说明了 Colab 计算单位。请读取本人的账户余额、当前运行时费用和机型。不要把 Flow、Antigravity 等服务的积分换算成 Colab 单位。订阅不会保证特定 GPU 可用，详见 [Colab FAQ](https://research.google.com/colaboratory/faq.html)。

第一次实测选独立的单张 A100 专用实例。该选择是当前适配器的验证范围，型号不符会中止。使用前应核对 [视频模型许可](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE) 和 [图像模型许可](https://huggingface.co/MiniMaxAI/MiniMax-H3-Image/blob/main/LICENSE) 中的地域、用途和分发条件。核对数据存放、云端部署和所涉人物授权。无法确认时仍可使用本地预演和自有媒体轨道。

## 只在本机演练

```sh
python studio.py new studio-data/trial --manifest examples/one-shot.json
python studio.py loop studio-data/trial --only S001
python studio.py edit studio-data/trial --backend loop
python studio.py report studio-data/trial --backend loop
python studio.py plan studio-data/trial --backend h3 --only S001 --graphs
python studio.py models --project studio-data/trial --only S001
```

`loop` 会生成本地模拟回执。第二次相同调用应提交零项。`plan` 只能预览。`models` 不会联网。若已在本地挂载授权缓存，附加 `--cache PATH` 只读文件大小，附加 `--verify` 再校验字节。不要把测试时长套用到真实模型。

## 预算、任务与传输

### 先把模型搬运时间算进去

```sh
python studio.py preflight PROJECT --next
python studio.py preflight PROJECT --only S001 --read-mib-s 50 --setup-s 120 --free-gib 60
```

`preflight` 只读取计划。未选范围时使用下一批。它按本批实际图节点去重权重，显示 `model_bytes`、`required_free_bytes_after_provision` 和 `minimum_read_mib_s`。临时盘下限为本批模型加上工作器规定的 3 GiB 余量，指软件安装后可用空间。它不估算显存、运行时峰值文件或账户状态。

权重大小来自 Hugging Face 公共文件记录，按 SHA-256 逐个匹配锁文件，保存于 [大小与上游版本](../h3studio/resources/h3.sizes.json)。见 [H3 文件元数据](https://huggingface.co/api/models/Comfy-Org/MiniMax-H3?blobs=true)、[图像文件元数据](https://huggingface.co/api/models/Comfy-Org/MiniMax-H3-Image?blobs=true) 和 [快速参考文件元数据](https://huggingface.co/api/models/FastVideo/FastH3-Omni-Comfy?blobs=true)。运行本地命令不会访问这些网址。

- `--read-mib-s` 是实测或假设的端到端持续复制速率，含源盘读取、校验和写入。`--setup-s` 是其他准备时长。`--free-gib` 为安装完依赖后的可用临时盘。缺数据的项目会列在 `unknown`，不默认把未知成本当作零。
- 另可输入 `--available-cu` 与 `--cu-per-hour`。账户额度和实际费率须从相应运行时读取，切勿直接套用别人的数字。若提供项目策略费率，则可沿用该值。试算不改预算策略，不预留批次，也不会给出真实拍摄授权。
- `--cache PATH` 仅读锁定文件的长度。只有再加 `--verify` 才会逐个读取校验值。缺件、错误文件、超时或空间不足为 `BLOCKED`。`ESTIMATE_ONLY` 表示还有未知量。`WITHIN_ESTIMATE` 只代表输入的估算条件符合限制。`time_disk_prefix` 是在给定读速下预计能放入时间与磁盘的一段任务范围，仍需结合其他限制重新规划。
- 以 `--minute` 生成的示例为例，4 个定妆任务合计 49,289,162,266 字节权重。假设持续 50 MiB/s，复制取整为 941 秒。另计 120 秒准备和 720 秒任务估算，合计 1,781 秒，离 1,800 秒上限只剩 19 秒。降低到 40 MiB/s 后，在 60 GiB 可用空间下只能容纳前两项。示例中的速率与时间都未用真实显卡测量。

| 字段 | 含义 |
|---|---|
| `max_gpu_seconds` | 单批墙钟时间上限。试拍适配器再限制至 1,800 秒 |
| `max_shots_per_batch` | 每批任务数，默认 32，设计图同样占用名额 |
| `cu_per_hour` + `max_project_cu` | 由用户按当时实例填写，必须成对。未填写时金额估算保持为空 |
| `estimate.jobs_s` | 首次采用图像 180 秒、视频草稿 155 秒、标准视频 330 秒的工程假定值。视频长度超过 124 帧时按比例增加。至少 5 个同档有效任务后，用历史中位数留出余量 |
| `with_setup_s` | 有任务时再加 120 秒准备余量。模型复制、依赖安装和首次加载可能远超这个值 |
| `prior_session_s` | 已回收会话的最大累计时长，含准备时间。未结算或失联批次预留整批时限 |
| `wall_limit_s` | 本批硬性调度窗口，取用户时限、试拍上限和剩余估算预算中更小者 |

这些数值用于决定是否继续派发。它们不是后台账单，运行时在脚本运行前后可能仍有费用。宿主必须汇报是否真正断开。计划估算误差纳入后续试拍记录。

### 后续获授权时

1. 执行 `python studio.py check PROJECT --media`。先做最短的代表镜头。需要设计图时先 `plan PROJECT --backend h3 --casting`，也可对一张图使用 `--only`。设计图和视频分批。检查返回的模型、图、成本、警告和输入。
2. 在已有授权范围内，执行 `packet PROJECT --backend h3 --only S001 --approve PLAN_APPROVAL`。范围必须和计划相同。任务在本地登记为待回收。核对返回的 `ticket` 和 `digest`。`approval` 是计划校验值，`digest` 是具体任务包校验值，两者不同。
3. 执行 `kit NEW_DIRECTORY` 生成 `studio.pyz` 和 `H3_Studio.ipynb`，也可使用同一版发布包的 `runtime/`。手动把 `studio.pyz` 放入个人 Drive 的 `MyDrive/H3_Studio_Sessions/`。仅复制本次的 `outbox/<ticket>/` 文件夹到该目录的 `outbox/` 下。保持目录结构。不要上传项目数据库和密钥。
4. 模型缓存默认位于 `MyDrive/H3_Drama_Studio/00_models_cache/`。目录下保留 `text_encoders`、`diffusion_models`、`vae` 和 `loras`。按需校验本批所需的文件并复制到临时虚拟机。缺失和损坏都不会修补原仓。首次部署从 [锁定的 ComfyUI 版本](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.50.0) 拉取核心，使用独立虚拟环境和 Colab 提供的 Torch。其余 Python 依赖按上游需求解析，实际版本记录于 `environment.json`，真机兼容性仍待试验。
5. 在全新专用运行时打开 notebook。检查 TICKET、PACKET_SHA256、CACHE、SESSION_ROOT 与授权范围。默认空值不会执行任何生成。核实后由操作者填写确认单元。运行包摘要与笔记本绑定。工作流仅使用内建节点，服务仅监听该虚拟机的 127.0.0.1，不开放外网端口。
6. 等待 Drive 同步结果，下载 `inbox/<ticket>/`。执行 `receive PROJECT TICKET RETURN_FOLDER`。这会核验任务、引用、图摘要、文件字节和媒体。允许对同一目录重复回收，缺回执时先保留状态。核验后运行 `status PROJECT --backend h3`、`board PROJECT --backend h3 --html` 和 `report PROJECT --backend h3`。
7. 在专用运行时确认回执已同步后，及时断开并释放。最后的释放单元默认关闭。切勿关闭其他已有工作实例。网络断开、超时、挂载失败都不能证明运行时已关闭。

### 出现异常

先运行 `inspect-return PROJECT TICKET RETURN_FOLDER`。输出按镜头区分已结算、可回收、收到请求编号、媒体先到、提交不明、缺回执及证据损坏。`receivable` 只是通过身份和摘要检查的子集。实际接收仍需 `receive` 解码验收，`unresolved` 项不会因为缺少文件而消失。

仅对本机 `loop` 票据，可使用 `resume-loop PROJECT TICKET` 按原登记继续模拟。它从原发件和收件目录核对作业，沿用原时限与请求编号。已提交但无编号、媒体缺记录、镜头来源变化或回执冲突时停止。重复执行已结束的模拟不再提交。该入口拒绝 `h3` 批次，不能用它跨 Colab 会话重发。

- 提交前失败且已生成明确取消回执，可回收后修复原因重排。提交意图已落盘但外部编号不明时保留待核对状态，禁止自动重发。存在回执目录时不允许改用新会话重复执行原批。
- 先保存现有文件、请求编号和服务端历史。终态可重复读取。缺证据时禁止把任务当作未提交。核实确实失联后才使用 `lost PROJECT TAKE --reason REASON`，风险用量继续保留。
- 协议依赖单写者和受信任目录。哈希用于完整性与版本核对，不替代身份认证、访问控制或云端同步。禁止复制同一任务到并行实例。

## 实机验证顺序

第一批用已授权的单镜短样本核实环境、输出帧率、音频长度和费用。下一批验证一张角色设计图，再测角色与场景参考。随后测试原生对白、续接和批次中断。每次只改一个变量，保留相同种子、镜号、输入哈希和上游选用版本。记录加载、推理、回收、可采用净片长、失败类别和账户实际扣费。达到质量要求后再扩大范围。
