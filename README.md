<div align="center">

# 🎬 MiniMax H3 Drama Studio

**Open-source AI Agent Skill & ComfyUI pipeline that turns the Colab A100 compute units bundled with your Google AI Pro / Ultra (or Colab Pro) subscription into a full MiniMax H3 short-drama & film studio.**

[English](./README.md) | [简体中文](./README_CN.md)

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](./LICENSE)
[![Agent Skill](https://img.shields.io/badge/Standard-SKILL.md-blue.svg)](./skills/h3-drama-director/SKILL.md)
[![ComfyUI](https://img.shields.io/badge/Backend-Official_ComfyUI-orange.svg)](https://github.com/Comfy-Org/ComfyUI)
[![MiniMax H3](https://img.shields.io/badge/Model-MiniMax_H3_Open--Weight-purple.svg)](https://huggingface.co/Comfy-Org/MiniMax-H3)
[![Colab Pro](https://img.shields.io/badge/GPU-Colab_Pro_A100_40G%2F80G-yellow.svg)](./notebooks/H3_Drama_Studio_Colab.ipynb)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB.svg)](./engine/)

</div>

---

## 💡 What Is MiniMax H3 Drama Studio?

**MiniMax H3 Drama Studio** is a production-ready **AI Agent Skill (`SKILL.md`) + Cloud/Local Python Engine** compatible with **Claude Code, OpenAI Codex, Antigravity, and Cursor**.

**Core Highlight — Maximize Your Google AI Pro / Ultra Subscription:** If you already subscribe to **Google AI Pro (Gemini Pro)** or **Google AI Ultra (Gemini Ultra)**, your plan includes bundled **Google Colab compute units (A100 GPU)** and generous **Google Drive cloud storage** that often go unused. This project turns those included subscription perks into an end-to-end open-weight **MiniMax H3** video & short-drama studio—no expensive local GPU and no extra per-second commercial video API bills.

Just describe a scene or paste a novel excerpt in plain language—your agent plans the storyboard, locks character/scene identity, drives official **ComfyUI + MiniMax H3** on Colab A100 (40G/80G), runs automated two-stage quality checks, and delivers a broadcast-clean MP4 with synced SFX, voiceover, ducked BGM, and subtitles.

### Why This Pipeline? (3-Way Comparison)

| Capability | Prompt-Only Drama Skills | Local 4090 / Paid API Studios | **MiniMax H3 Drama Studio** |
| :--- | :---: | :---: | :---: |
| Script, Storyboard & Continuity Rules | ✅ | ✅ | ✅ |
| Real End-to-End Video Rendering & Assembly | ❌ Text only | ✅ | ✅ |
| Zero Extra Hardware / Video API Bills | ✅ | ❌ Needs 24–80GB GPU or costly per-sec API | ✅ **Reuses Google AI Pro / Ultra bundled Colab A100 units (~9.6 CU/hr)** |
| Open-Weight MiniMax H3 (Full Directorial Control) | ❌ | ⚠️ Often closed APIs | ✅ **Official `Comfy-Org` + `FastH3 OmniRef`** |
| Zero Local Storage Bloat & Low Bandwidth | ✅ | ❌ Heavy local weights | ✅ **Models/raws stay on Google Drive; 100 KB QC sheets** |
| Security-Hardened Remote Tunnel | N/A | ⚠️ Often exposes raw port `8188` | ✅ **256-bit ephemeral token, no `/docs`, path-jail** |

---

## 🎞️ Visual Showcase (Generated 100% with MiniMax H3 on Colab Pro A100 40GB)

> Zero local weights, zero manual node wiring — all frames below were generated end-to-end by an AI agent following `skills/h3-drama-director/SKILL.md`.

<div align="center">

![Multi-Scene Identity Lock Showcase](./assets/demo_campus_drama.jpg)

*Modern Slice-of-Life Short Drama (60s) — consistent protagonist identity, glasses, and hoodie across dorm dawn, sunlit library, rainy night study, and golden campus sunrise.*

</div>

---

## 🏗️ Architecture

```mermaid
flowchart LR
    U["User Prompt / Novel<br/>(Plain Language)"] --> A["AI Coding Agent<br/>(Claude Code / Codex / Antigravity / Cursor)<br/>Reads SKILL.md"]
    A -->|"1. Zero-CU Prep"| P["Storyboard + Casting<br/>(0-CU Pre-Casting or H3-Image)"]
    A -->|"2. Localhost Bridge<br/>(127.0.0.1, Host/Origin Guard)"| C["Google Colab Pro (A100 40G/80G)"]
    subgraph Cloud ["Cloud Runtime (Zero Local Model Traffic)"]
        D["Google Drive Cold Vault<br/>(9 Official .safetensors + 6-Tier Archive)"] -->|"On-Demand Parallel Hot-Copy<br/>(sync-profile: 46-52 GB)"| S["/content NVMe SSD"]
        S --> CM["Official Comfy-Org/ComfyUI<br/>(127.0.0.1:8188 Internal Only)"]
        CM --> GW["Hardened FastAPI Gateway<br/>(256-bit Token + Cloudflared HTTPS)"]
    end
    C --> Cloud
    GW -->|"3. 100 KB 3x2 QC Sheet<br/>+ Audio Telemetry"| QC{"Two-Stage QC Gate<br/>(Objective Metrics + 6 Redlines)"}
    QC -->|"Fail (Max 2 Retries)"| A
    QC -->|"Pass"| OUT["Cloud GPU 3-Layer Assembly<br/>(NVENC Fallback Locally)<br/>Final MP4 + SRT"]
```

---

## ⚡ Real Measured Benchmarks (Google Colab Pro A100 40GB)

| Workload | Resolution / FPS | Settings | Measured Time | Est. Compute |
| :--- | :---: | :--- | :---: | :---: |
| Single-Sentence Clip (5.2s) | `1344×768` @ 24 fps | `FL2VA int8` + FP16 Video VAE + FP32 Audio VAE + 8-step Turbo | **~50s** (~6.3s/step) | ~0.16 CU |
| 1-Min Multi-Shot Drama (11 shots) | `1344×768` @ 24 fps | `FastH3 OmniRef` (10 shots) + `FL2VA` last-frame continuation + 3-layer mix | **~10–12 min** | ~1.6 CU |
| Hero Close-Up 3D Latent Upscale | `2016×1152` @ 24 fps | Official 2-stage `MiniMaxH3LatentUpscaleWithModel` (`1.5×`, audio synced) | ~80–90s/clip | ~0.25 CU |
| Per-Shot Cloud QC Transfer | `3×2` Contact Sheet + JSON | Visual contact sheet + `ffprobe` / `volumedetect` telemetry | **~100 KB / shot** | ~0 bandwidth |

---

## ✨ Key Features

- **Progressive-Disclosure Agent Skill (`skills/h3-drama-director/`)**: Concise 86-line `SKILL.md` with two orthogonal on-demand manuals (`operations.md`, `directing_and_formats.md`) — zero context bloat.
- **Fast On-Demand Model Staging (`sync-profile`)**: Uses `uv` wheel caching on Drive + 2-worker 16 MB buffered copies (`quick` ~52 GB, `drama` ~51 GB, `casting` ~46 GB) instead of copying all 94 GB every session.
- **True Cinema Editing Grammar**: Per-shot `transition_out` (`cut` = lossless hard cut for same-scene continuity; `dissolve` = time/location jumps; `dip_black` = chapter breaks) + J-Cut `vo_lead_sec` + concurrent TTS + Rec.709 color conform + EBU R128 loudness normalization + sidechain-ducked BGM.
- **Objective Quality Gate (No Pseudo-Scores)**: Programmatic hard checks (`subtitle_overlaps == 0`, `max_atempo <= 1.15`, audio health) + 6 binary redlines + 2-retry escalation (automatically changes framing/angle on retry #2, escalates to user instead of burning infinite compute).
- **Security Hardened Out of the Box**:
  - ComfyUI bound strictly to `127.0.0.1:8188` (never exposed publicly);
  - Ephemeral 256-bit Bearer token (never persisted to Drive), Swagger `/docs` & `/openapi.json` disabled, 8-failure brute-force `429` lockout;
  - Path-jail (`safe_under`) on all endpoints, zero `shell=True`, public HTTPS-only SSRF guard on remote BGM URLs;
  - Official `Comfy-Org/ComfyUI` core + `.safetensors` weights only (zero untrusted custom nodes).

---

## 🚀 Quick Start

### 1. Prerequisites
- **Google AI Pro (Gemini Pro) / Google AI Ultra (Gemini Ultra)** subscription (uses your included monthly Colab compute units & Google Drive storage) — or a standalone **Google Colab Pro** plan with ≥ 120 GB Google Drive space
- Local **Python 3.11+**, [`uv`](https://docs.astral.sh/uv/), and **FFmpeg**
- An Agent supporting `SKILL.md` (**Claude Code**, **OpenAI Codex**, **Antigravity**, or **Cursor**)

### 2. Clone & Configure
```bash
git clone https://github.com/zmbeacon/minimax-h3-drama-studio.git
cd minimax-h3-drama-studio
cp config.example.json config.json
```
Edit `config.json` (git-ignored by default so your private IDs can never leak) with your local output folder and Google Drive folder ID.

### 3. Install the Agent Skill
Copy `skills/h3-drama-director/` into your agent's skill directory:
- **Antigravity**: `<workspace>/.agents/skills/h3-drama-director/`
- **Claude Code**: `.claude/skills/h3-drama-director/` (or `~/.claude/skills/`)
- **OpenAI Codex**: `.codex/skills/h3-drama-director/`
- **Cursor**: `.cursor/skills/h3-drama-director/`

### 4. Upload Cloud Launcher to Google Drive
1. Upload `notebooks/H3_Drama_Studio_Colab.ipynb` to `MyDrive/H3_Drama_Studio/`.
2. Upload `engine/colab_studio_bootstrap.py` to `MyDrive/H3_Drama_Studio/01_env_cache/`.
3. Open your AI agent and try a prompt!

---

## 💬 Example Prompts

- **Single-Sentence Video**:
  > *"Generate a 16:9 cinematic video of an orange tabby cat holding a transparent umbrella walking down a rainy neon street at night."*
- **Novel to 1-Minute Short Drama**:
  > *"Turn this martial-arts scene into a 1-minute short drama with dynamic cuts and realistic foley—draft the character sheet and storyboard first before starting the GPU."*
- **Targeted Single-Shot Regeneration**:
  > *"Redo only Shot 4 with a medium shot instead of a hand close-up, and keep every other shot untouched."*

---

## 📁 Repository Structure

```text
├── skills/h3-drama-director/          # Standard SKILL.md + 2 orthogonal on-demand manuals
│   ├── SKILL.md
│   └── references/
│       ├── operations.md              # Bridge API, episode.json schema, sync-profile, troubleshooting
│       └── directing_and_formats.md   # 3 audio modes, cinema cuts, 5-60 min chaptering, templates
├── engine/                            # Portable cloud + local Python orchestration scripts
│   ├── colab_studio_bootstrap.py      # Colab Pro setup, hardened FastAPI gateway, cloud 3-layer assembler
│   ├── colab_mcp_bridge.py            # Localhost-hardened bridge wrapping official googlecolab/colab-mcp
│   ├── h3_local_client.py             # HTTPS client (health, sync-profile, run-graph, clear-session)
│   ├── h3_workflow_builder.py         # Verified ComfyUI graph builder (FL2VA, FastH3 OmniRef, 3D Upscaler)
│   ├── drama_pipeline.py              # End-to-end pipeline (resume, --redo-shots, rejected archive, local anchors)
│   ├── cinema_assembler.py            # Zero-clutter FFmpeg/NVENC fallback assembler with concurrent TTS
│   ├── local_post_toolbox.py          # Zero-CU offline SRT burn-in, ffprobe, and 1080p sharpening
│   ├── start_colab_bridge.ps1         # Windows one-click bridge launcher
│   └── start_colab_bridge.sh          # macOS / Linux one-click bridge launcher
├── notebooks/H3_Drama_Studio_Colab.ipynb
├── templates/                         # 1-min, 5-min, 10-60 min series & objective QC templates
├── config.example.json
├── requirements.txt
├── CHANGELOG.md
├── CONTRIBUTING.md
└── LICENSE
```

---

## 🗺️ Roadmap

- [ ] One-line `quick_video.py` wrapper for single-sentence generation
- [ ] Lossless multi-chapter assembler (`chapter_concat.py`) for 10–60 min films
- [ ] Optional cloud emotional TTS plugin (`IndexTTS-2` / `CosyVoice` / `Fish Speech`)
- [ ] Named Cloudflare Tunnel support for multi-hour continuous runs

---

## ⚠️ Compliance & Safety

- Uses official open-weight repositories only (`Comfy-Org/ComfyUI`, `Comfy-Org/MiniMax-H3`, `FastVideo/FastH3-Omni-Comfy`, `googlecolab/colab-mcp`).
- Run on paid **Google Colab Pro** without idle keep-alive/auto-clicker scripts; disconnect runtimes promptly when finished.
- Respect applicable laws and platform terms of service—do not generate illegal content, explicit NSFW material, or non-consensual deepfakes.

## 💬 Feedback & Community

Have ideas, bug reports, workflow tips, or model/TTS suggestions?
- Open an **[Issue](https://github.com/zmbeacon/minimax-h3-drama-studio/issues)** (Bug Report / Feature Request templates included!)
- Join **[Discussions](https://github.com/zmbeacon/minimax-h3-drama-studio/discussions)** to share your generated short dramas or prompt tricks!

## 📄 License

[MIT License](./LICENSE) — PRs, Issues, and ⭐ Stars are very welcome! See [CONTRIBUTING.md](./CONTRIBUTING.md).
