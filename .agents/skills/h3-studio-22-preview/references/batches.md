# 授权批次与离线回环

## 2.2 投入前先算搬运时间

`preflight PROJECT --next` 按实际依赖给出模型字节、安装后的临时盘下限和最低复制速率。需要时加 `--cache PATH --verify` 只读核对已有文件，按有依据的数据输入 `--read-mib-s`、`--free-gib`、`--setup-s`、`--available-cu` 与 `--cu-per-hour`。没有实测就把假设说清楚。`blocked` 需要先解决。`unknown` 表示尚不能确认。`time_disk_prefix` 只建议时间和磁盘可容纳的范围，不等于授权，不会预约任务。

中断后先 `inspect-return PROJECT TICKET RETURN_FOLDER`。区分 `receivable` 与 `unresolved`，再用 `receive` 验收。仅限原本机模拟的 `loop` 票据可用 `resume-loop PROJECT TICKET` 继续已有回环。禁止将真实批次交给模拟器。缺少请求编号或出现证据冲突时先核对原记录。

## 验证阶段

`studio loop PROJECT --only S001` 在本机模拟提交、回执、媒体验证和结算，使用 loop 轨，不要求任何登录。预演素材不进入 h3 轨。不要为了通过测试而在真实环境执行命令。

## 未来实机

用 `studio models` 读取锁定清单。对已经在文件系统中可见的缓存，可用 `studio models --project PROJECT --only S001 --cache CACHE` 查看本批文件状态，核验内容加 `--verify`。PRESENT 仅表示文件存在，VERIFIED 才表示通过校验。缺模型时不要替换权重或猜测版本。音频、配乐等后期输入只在本地核对，分镜中明确指定的声纹参考才会进入拍摄包。

真实执行路径需单独验证。只用用户明确批准的账户、时限和题材。A100 未必可用。不要购买额度、开发公网隧道、保活或代替用户授权 Google。CLI 不会自行创建或关闭运行时。

1. 用 check PROJECT --media 验证本地引用。plan PROJECT --backend h3 --casting，或给已有定妆的工程选择 --only。阅读 estimate、models、warnings。报价是估算，不是账单。校验缓存容量和授权。真实分镜与实际输入必须经用户确认。
2. 用 packet PROJECT --backend h3 和完全相同的范围参数，再加 --approve PLAN_DIGEST。它只保留任务并导出数据。调用 kit NEW_DIR 生成 notebook 和对应 studio.pyz。将运行包及单独批次放入用户专用云端目录，不提交个人文件到开源仓库。
3. Windows 优先使用受支持的 Colab MCP 或 Notebook。启用 MCP 时先检查宿主实际提供的工具，勿假定已连接。Linux/macOS 可使用可用的官方 CLI。照片、音频、模型均在许可范围内复用。一个授权批次只运行一次，独立专用实例。按 notebook 提示填本地回传的批次编号和数据摘要，先读明白确认单元再执行。
4. 取回对应 inbox 结果目录，receive PROJECT TICKET FOLDER。返回缺回执时查历史并保留未结算状态。只有已核实确实无法回收时才考虑 lost PROJECT TAKE --reason REASON，此操作不会撤销任何已发出的任务。
5. 审片、确认采用和收工。明确告知运行时是否已关闭。结束用户已有的其他运行时必须另得授权。


## 2.1 的下一批

对长片运行 `plan PROJECT --backend h3 --next`，也可以在 --next 后写一个章号。查看 batch.phase、units、boundary、remaining_after_success 和 forecast。阶段内先按拓扑次序选取能放入时限和预算的一批。遇到前置资产、可复用旧候选、未结算回执或重试上限时，先解决该项，不要跳过。forecast 依赖估算，无法替代账户余额。

真实打包用同一范围和 `packet PROJECT --backend h3 --next --approve DIGEST`，只针对眼前一批。下一批必须基于回收后的新计划。已有用户授权内按需执行，不扩展范围。本机传输模拟可以用 `loop PROJECT --next`，仍须查看中间结果，不能用无条件循环自动重发。
