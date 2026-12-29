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

- 提交前失败且已生成明确取消回执，可回收后修复原因重排。提交意图已落盘但外部编号不明时保留待核对状态，禁止自动重发。存在回执目录时不允许改用新会话重复执行原批。
- 先保存现有文件、请求编号和服务端历史。终态可重复读取。缺证据时禁止把任务当作未提交。核实确实失联后才使用 `lost PROJECT TAKE --reason REASON`，风险用量继续保留。
- 协议依赖单写者和受信任目录。哈希用于完整性与版本核对，不替代身份认证、访问控制或云端同步。禁止复制同一任务到并行实例。

## 实机验证顺序

第一批用已授权的单镜短样本核实环境、输出帧率、音频长度和费用。下一批验证一张角色设计图，再测角色与场景参考。随后测试原生对白、续接和批次中断。每次只改一个变量，保留相同种子、镜号、输入哈希和上游选用版本。记录加载、推理、回收、可采用净片长、失败类别和账户实际扣费。达到质量要求后再扩大范围。
