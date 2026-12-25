<div align="center">

# 🎬 MiniMax H3 Drama Studio

**开源 AI Agent Skill + ComfyUI 云端制片流水线：充分利用 Google AI Pro（Gemini Pro）/ Ultra 会员附赠的 Colab A100 计算单元与云盘空间，一句话或小说片段全自动生成连贯有声短剧与长片。**

[English](./README.md) | [简体中文](./README_CN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Agent Skill](https://img.shields.io/badge/Standard-SKILL.md-blue.svg)](./skills/h3-drama-director/SKILL.md)
[![ComfyUI](https://img.shields.io/badge/Backend-Official_ComfyUI-orange.svg)](https://github.com/Comfy-Org/ComfyUI)
[![MiniMax H3](https://img.shields.io/badge/Model-MiniMax_H3_Open--Weight-purple.svg)](https://huggingface.co/Comfy-Org/MiniMax-H3)
[![Colab Pro](https://img.shields.io/badge/GPU-Colab_Pro_A100_40G%2F80G-yellow.svg)](./notebooks/H3_Drama_Studio_Colab.ipynb)

</div>

---

## 💡 项目简介

**MiniMax H3 Drama Studio** 是一套面向 **Claude Code、OpenAI Codex、Antigravity、Cursor** 等 AI Agent 的开源视频与短剧制片套件（标准 `SKILL.md` + 云端/本地 Python 引擎）。

### 🌟 最大核心亮点：把你的 Google AI Pro / Ultra 会员权益用到极致！
如果你已经订阅了 **Google AI Pro（Gemini Pro）** 或 **Google AI Ultra（Gemini Ultra）** 会员，账户里其实自带**每月赠送的 Google Colab 计算单元（可直接开启 A100 显卡）**和**大容量 Google Drive 云盘**——很多人平时只用来聊天写代码，这些昂贵的 GPU 算力额度白白闲置过期。

本项目正是为了**把会员附赠的闲置算力与云盘空间最大化利用起来**：不需要花几万元买本地大显存显卡，也不需要额外按秒充值商业闭源视频 API，直接在聊天框用自然语言指挥云端 A100 跑开源 **MiniMax H3**，实现“一份会员订阅 = 私人 AI 影视制片厂”！

目前开源 AI 短剧项目大多停留在两个极端：
- **纯提示词 Skill 派**：只写剧本和分镜文档，不管真开显卡、不管下几十 GB 模型、不管把 MP4 真正剪出来；
- **重型本地/商业 API 派**：要么要求本地配几万元大显存显卡，要么按秒烧钱调商业闭源 API。

本项目打通了个人创作者的高性价比完整闭环：
- 💎 **会员权益最大化利用**：直接复用 **Google AI Pro / Ultra 会员附赠的 Colab 计算单元（A100 40G/80G 自动适配）** 与 Google Drive 云盘（也同样支持单独订阅 Colab Pro），模型与毛片全放云端、零本地流量消耗，本地只收过审终片。
- 🎭 **人物与场景前后一致**：支持 `MiniMax-H3-Image` 高清定妆与战损/换装编辑 + `FastH3 OmniRef` 多图参考锁人锁景 + `FL2VA` 首尾帧无缝续拍 + 官方 `1.5×` 3D 潜空间超分（原声保持同步）。
- 🎞️ **电影级三轨剪辑**：每镜独立控制转场（同景真无损硬切 `cut` / 跨时空 `dissolve` / 章节 `dip_black` + J-Cut 声音抢跑）、并发配音、人声压低 BGM、Rec.709 色彩统一与清晰中文字幕。
- 🛡️ **客观两级质检门禁**：云端每镜仅回传 **~100 KB 六宫格 + 音频遥测** 初检；剪辑器直出客观体检指标（0 字幕重叠、`atempo <= 1.15`）+ 6 条一票否决红线 + 最多 2 次自动返工升级（第 2 次换景别绕开模型弱点，废片自动归档 `04_qc_and_rejected/`）。
- 🔒 **安全加固**：ComfyUI 死锁 `127.0.0.1:8188` 不裸奔；外网网关采用 **256-bit 一次性令牌 + 禁 `/docs` 探测 + 8 次输错锁定 + 路径牢笼 + 零 `shell=True` + HTTPS-only SSRF 拦截**；只用官方核心与 `.safetensors` 权重。

---

## 🎞️ 实机成片效果展示（100% Colab Pro A100 40GB + MiniMax H3 端到端生成）

> 以下为全新对话中 AI Agent 读取 `SKILL.md` 全自动规划、锁人设、拍摄并质检输出的真实成片抽帧（本地 0 模型占用）：

<div align="center">

![校园短剧实测效果](./assets/demo_campus_drama.jpg)

*现代校园短剧（60 秒）—— 暗夜宿舍、阳光图书馆、雨夜书桌、破晓林荫道，全程统一人物长相、眼镜与穿搭。*

</div>

---

## ⚡ A100 40GB 实测数据

| 任务类型 | 分辨率 / 帧率 | 核心配置 | 实测耗时 | 估算算力 |
| :--- | :---: | :--- | :---: | :---: |
| 单句直出（5.2 秒） | `1344×768` @ 24fps | `FL2VA int8` + FP16 Video VAE + FP32 Audio VAE + 8 步 Turbo | **~50 秒**（6.3s/步） | ~0.16 CU |
| 1 分钟连贯短剧（11 镜） | `1344×768` @ 24fps | `FastH3 OmniRef` + 首尾帧续拍 + 三轨混音与硬字幕 | **~10–12 分钟** | ~1.6 CU |
| 英雄特写 3D 潜空间超分 | `2016×1152` @ 24fps | 官方二阶段 `1.5×` 3D 潜空间超分（原声 100% 同步） | ~80–90 秒/镜 | ~0.25 CU |
| 云端单镜初检流量 | 3×2 六宫格 + 音频遥测 | 不下载毛片，仅传缩略拼图与 `volumedetect` JSON | **~100 KB / 镜** | 几乎 0 流量 |

---

## 🚀 4 步快速上手

### 1. 环境要求
- **Google AI Pro（Gemini Pro）或 Google AI Ultra（Gemini Ultra）会员**（直接利用会员附赠的每月 Colab 计算单元与大容量 Google Drive，建议预留 ≥ 120 GB 缓存 ~94 GB 官方模型；也兼容独立订阅的 Google Colab Pro）
- 本地 **Python 3.11+**、[`uv`](https://docs.astral.sh/uv/)、**FFmpeg**
- 支持 `SKILL.md` 的 AI Agent（Antigravity / Claude Code / OpenAI Codex / Cursor）

### 2. 克隆与配置
```bash
git clone https://github.com/zmbeacon/minimax-h3-drama-studio.git
cd minimax-h3-drama-studio
cp config.example.json config.json
```
按 `config.example.json` 填写你自己的本地输出目录与 Google Drive ID（`config.json` 已加入 `.gitignore`，绝不会被误传泄露）。

### 3. 安装 Agent Skill
将 `skills/h3-drama-director/` 复制到你使用的 Agent 技能目录：
- **Antigravity**：`<工作区>/.agents/skills/h3-drama-director/`
- **Claude Code**：`.claude/skills/h3-drama-director/`
- **OpenAI Codex**：`.codex/skills/h3-drama-director/`
- **Cursor**：`.cursor/skills/h3-drama-director/`

### 4. 上传云端启动文件到 Google Drive
1. 将 `notebooks/H3_Drama_Studio_Colab.ipynb` 上传至 `MyDrive/H3_Drama_Studio/`；
2. 将 `engine/colab_studio_bootstrap.py` 上传至 `MyDrive/H3_Drama_Studio/01_env_cache/`；
3. 打开你的 AI Agent 直接发一句话或小说片段开始创作！

---

## 💬 典型对话示例

- **单句直出**：`一只橘猫撑着伞走在雨夜街头，16:9 横屏电影质感`
- **小说拍短剧**：`把下面这段武侠打斗小说做成 1 分钟短剧，先出人物设定和分镜表给我确认，别先开显卡……`
- **精准单镜返工**：`第 4 镜的手部特写改成中景重拍，其它镜头保持不变。`

---

## 💬 欢迎提意见与共建

无论你是零基础创作者还是开发者，都非常欢迎直接交流：
- **提建议 / 报 Bug**：直接在 **[Issues](https://github.com/zmbeacon/minimax-h3-drama-studio/issues)** 点击中英双语模板留言；
- **晒作品 / 聊思路**：欢迎在 **[Discussions](https://github.com/zmbeacon/minimax-h3-drama-studio/discussions)** 分享你的分镜技巧与短剧成片！

## 📄 开源协议与贡献

本项目采用 [MIT License](./LICENSE) 开源。欢迎提 Issue、贡献多语言配音/章节总拼脚本或新模型模板（详见 [CONTRIBUTING.md](./CONTRIBUTING.md)），如果对你有帮助欢迎点个 ⭐ Star！
