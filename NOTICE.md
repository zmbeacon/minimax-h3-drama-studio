# 权利与来源 · Third-party notices

本仓库原创代码与说明使用随附的 MIT 许可。发布物包含生产工具、原创示例剧本、测试和离线运行包。分发这套工具并不授予任何第三方模型、声音、音乐、视频或云服务的使用权。

## 软件与规范

| 组件 | 用途与边界 |
|---|---|
| [Python](https://www.python.org/psf/license/) | 用户本机环境提供。基础命令只用标准库 |
| [FFmpeg](https://ffmpeg.org/legal.html) | 通过命令行调用已安装的构建。具体许可受所选编解码器和构建选项影响。发布包不含二进制文件 |
| [OpenTimelineIO](https://github.com/AcademySoftwareFoundation/OpenTimelineIO) | 可选的剪辑交换库。原片参考使用交替双轨，锁画后期包使用单画面轨、分轨音频和字幕标记。见 [时间轴模型](https://opentimelineio.readthedocs.io/en/latest/tutorials/otio-timeline-structure.html) |
| [Fountain](https://fountain.io/syntax/) 与 [WebVTT](https://www.w3.org/TR/webvtt1/) | 参考公开格式，自行实现声明的剧本子集和纯文本字幕输出 |
| [ComfyUI v0.50.0](https://github.com/Comfy-Org/ComfyUI/releases/tag/v0.50.0) | 依据公开节点接口独立编排任务。运行时仅由获授权用户在独立环境部署。仓库不捆绑上游源码、工作流模板或自定义节点 |
| [MiniMax H3 公开节点](https://github.com/Comfy-Org/ComfyUI/blob/v0.50.0/comfy_extras/nodes_minimax_h3.py) | 帧数、参考输入、首尾帧和声音绑定的适配依据 |
| [Qwen3-TTS](https://github.com/QwenLM/Qwen3-TTS) 与 [Qwen3-ASR](https://github.com/QwenLM/Qwen3-ASR) | 可选本地 SDK。用户独立准备对应声线、识别和对齐模型，并核对具体权利 |
| [Codex Skills](https://learn.chatgpt.com/docs/build-skills) 与 [Antigravity Skills](https://antigravity.google/docs/skills/) | 项目级技能发现和运行入口。此项目由社区独立开发 |

## 2.2 的设计参考

调研了 [PySceneDetect 的切点检测](https://www.scenedetect.com/docs/latest/api/detectors.html)、[Auto-Editor](https://auto-editor.com/)、[OpenShot](https://www.openshot.org/)、[BBC audiowaveform](https://github.com/bbc/audiowaveform) 和 [Subtitle Edit](https://github.com/SubtitleEdit/subtitleedit)。参考了切点间距、静音定位、分层时间轴、可视化波形与字幕审校等工作方式。本项目使用自己的 Python 逻辑和 [FFmpeg 公开滤镜](https://ffmpeg.org/ffmpeg-filters.html)，未将这些项目的源码或可执行文件打包。

《风停以后》的角色、图层、剧本和翻译为本项目原创示例。程序在本地用几何路径绘制图片，以滤波噪声模拟风、纸张、金属片和书写。自行生成试读前请检查本机语音和字体的许可。开源包只提供生成这些示例的文本与程序。

## 模型

- 拍摄前分别阅读 [MiniMax H3 Community License](https://huggingface.co/MiniMaxAI/MiniMax-H3/blob/main/LICENSE) 和 [MiniMax H3 Image Community License](https://huggingface.co/MiniMaxAI/MiniMax-H3-Image/blob/main/LICENSE)，以及所用模型的可接受使用政策。两份协议均包含地域和分发条款。核对使用者、部署位置、用途和对外服务范围。无法确认时保留在本地预演或自有素材流程。
- 已查阅 [Comfy-Org/MiniMax-H3](https://huggingface.co/Comfy-Org/MiniMax-H3)、[Comfy-Org/MiniMax-H3-Image](https://huggingface.co/Comfy-Org/MiniMax-H3-Image) 和 [FastVideo/FastH3-Omni-Comfy](https://huggingface.co/FastVideo/FastH3-Omni-Comfy) 的公开说明。运行 `studio models` 可查看每个锁定文件的来源和 SHA-256。哈希只能验证字节一致性。
- 发布包不含模型、模型缓存、系统字体、系统语音文件或用户作品。依赖项和许可可能变化，应以实际采用版本为准。

## 作品与隐私

媒体文件须来自用户自有、已授权或明确允许的来源。声音参考应另行核实当事人授权。工程中的 `rights` 字段保存用户陈述，不能代替权利证明。测试使用合成噪声，不会抓取或重建任何现成音乐。

工程快照可以包含私人画面、声线、审片意见和工作历史，请妥善保管。远程任务包包含当次所需的描述、参考素材、生成图和任务元数据。后期背景音乐与独立配音不会作为生成输入上传。不要向工程写入登录信息。

`screening` 只含可播放剪辑、审片页与选定主字幕（如有）。`handoff` 含所有导出语言、可单独播放的音轨和锁定画面，可能包含私人录音和未公开译文。二者都不代替素材授权或最终签收。
