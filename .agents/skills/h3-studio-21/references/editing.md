# 返工、审片与交付

用 `studio` 前缀运行。示例省略 --backend 时是模拟轨。只在实际使用的轨道上操作。

| 请求 | 顺序 |
|---|---|
| 看现状 | status PROJECT，history PROJECT，board PROJECT --html |
| 仅补指定缺镜 | plan PROJECT --only S04，再 simulate PROJECT --only S04 |
| 重拍两镜 | plan PROJECT --redo S04,S09。核对 jobs 只包含它们，再 simulate PROJECT --redo S04,S09 |
| 恢复一章 | plan PROJECT --chapter C02，确认范围，再 simulate PROJECT --chapter C02 |
| 换回旧镜 | 查看 status、history 和 take.json 得到精确候选 ID，choose PROJECT TAKE，检查 needs_review |
| 调整字幕或配乐 | 读取 film.json，写新版本到临时 JSON，revise PROJECT --manifest NEW.json --base REVISION。检查 camera_changes，运行 edit PROJECT，禁止顺手重拍 |
| 从本地导入 | ingest PROJECT S04 FILE.mp4；已有版本时显式追加 --redo。此轨后续使用 --backend local |
| 采用审片意见 | notes PROJECT NOTES.json 只登记意见。核对指向的剪辑、镜号和上下游，区分重剪与重新生成 |
| 备份 | snapshot PROJECT OUT.zip 输出到工程外，记录校验值。restore OUT.zip NEW_DIR --sha256 DIGEST 只能恢复到新位置 |

依赖变更先列出影响范围。新候选不会覆盖已选用的旧素材。先恢复上游再处理下游。没有收到结果先核对回执，禁止盲目重发。失败次数达到限制后分析根因，换景别、拆动作或缩减台词，不能通过改编号绕过限制。

剪辑前核对完整素材和候选。edit PROJECT 支持 --chapter C01、--sidecar-only、--otio。原生对白可使用已离线部署的 Qwen ASR 和对齐模型运行 align PROJECT UNIT --backend local 或 h3；识别文本必须与剧本匹配。无模型时人工复听并填写真实入出帧，不能编造时间戳。人工字幕不代表机器校验过台词。

只有非模拟的 REVIEW 剪辑才进入逐项审片。核对剧情、人物与道具连续性、表演、对白逐字与嘴型、整体声音、字幕时间、结尾和素材授权。所有项实际满足且用户确认采用后，用 deliver PROJECT CUT --video-sha SHA256 --reviewer NAME --checks 后接本次确实核对的逗号分隔项。所需项目由 deliver --help 提供。不能只凭返回码或文件存在就做最终签收。


## 2.1 补充

- 组内候选可以用 `adopt PROJECT --takes TAKE_A,TAKE_B` 或 `--ticket TICKET`。允许按任意顺序列号，系统按依赖图整体验证。检查 changes、needs_review 和 review_cuts。仅在用户允许的选用范围内追加 --apply 和完整确认码。撤销使用 --undo 后接当时返回的 event 号，同样先核对影响。
- 默认把中间片段保存在工程内 .h3/conform。调缓存限额用 --cache-mib。已有成片和原片独立保存。重剪前仍须检查源文件，缓存损坏会重新计算。缓存命中不会省略最终混音、字幕合成与质检。
- review 页面用于完整工程。单独看片用 `screening PROJECT OUT.zip`，解压后打开 index.html。原料和原始提示不在包内，成片与字幕本身可能包含隐私。意见按剪辑和候选身份回流，务必验证版本。
