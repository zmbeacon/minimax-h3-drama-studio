# 云端操作、接口规范、JSON 字段与安全排错手册（通用开源版）

> **何时读取**：连接/恢复 Colab Pro、调用本地桥接、编写 `episode.json`、选择 `sync-profile`、归档 Google Drive 或排查报错时。

---

## 一、工作台与云盘配置（统一从本地 `config.json` 读取）

* **本地配置**：复制仓库根目录 `config.example.json` 为 `config.json`（已入 `.gitignore`），自定义 `studio_root`、你的 Google Drive 文件夹 ID 与一键 Colab 笔记本链接。
* **Google Drive 6 类目录（`MyDrive/H3_Drama_Studio/`）**：
  * `00_models_cache/`：9 个官方 `.safetensors` 大模型（~94 GB，分 5 仓，开机热拷 `/content` SSD，禁大权重软链直跑）
  * `01_env_cache/`：`colab_studio_bootstrap.py`、`uv_cache/`、`scripts/`、`templates/`、`docs_and_skills/`
  * `02_quick_videos/`：单句直出成品与尾帧
  * `03_drama_projects/<剧名>/`：新项目统一 6 子夹：`01_script_and_bible` / `02_character_and_scene_assets` / `03_shots_raw` / `04_qc_and_rejected`（重拍自动备份废片）/ `05_audio_vo_bgm` / `06_final_exports`
  * `04_global_assets/`：跨剧复用 `bgm_library` / `sfx_library` / `voice_clones` / `shared_characters`
  * `99_archive/`：完结封存与旧版备份

---

## 二、连接 / 恢复 Colab Pro 与桥接 API 调用

### 1. 启动本地安全桥接并打开一键笔记本
```powershell
# Windows:
powershell -ExecutionPolicy Bypass -File "./engine/start_colab_bridge.ps1"
# macOS / Linux:
bash ./engine/start_colab_bridge.sh
```
引导用户在 Colab 选 **A100 GPU**（40G/80G 均自动适配）→ 点工具栏 **「全部运行」**（首次允许挂载云盘）。

### 2. 本地桥接 HTTP 接口（`http://127.0.0.1:18765`，拒绝跨站与非法 Host）
* `GET /status` → 查看 Colab 页面 WebSocket 是否已连接（`{"connected": true/false}`）
* `POST /open` → 重新打开指定 Colab 笔记本（`{"notebook_url": "https://colab.research.google.com/..."}`）
* `GET /tools` → 列出 Colab MCP 可用工具名与参数 Schema
* `POST /call` → 调用 Colab 工具（`{"name": "<tool_name>", "arguments": {...}}`）

### 3. 绑定本次会话密钥 & 按需极速同步模型
从输出截取 `===H3_STUDIO_HANDSHAKE_START===` 内的 `tunnel_url` 与 256-bit `auth_token`：
```bash
python engine/h3_local_client.py set-session --url "<tunnel_url>" --token "<auth_token>"
python engine/h3_local_client.py health
python engine/h3_local_client.py sync-profile <套餐名>
```

| `sync-profile` 套餐 | 包含模型 | 拷贝量 | 适用场景 |
| :--- | :--- | :---: | :--- |
| **`quick`** | `te_int8 + fl2va_int8 + video_vae_fp16 + audio_vae_fp32 + lora_fl2v_8step` | ~52 GB | 单句直出（标准 768p） |
| **`quick_upscale`** | `quick` + `upscaler_3d` | ~53 GB | 单句直出（1.5× 3D 超分） |
| **`casting`** | `te_int8 + h3_image_int8 + image_vae_fp16` | ~46 GB | 仅需 Colab 开源 MiniMax-H3-Image 定妆/战损编辑 |
| **`drama`** | `te_int8 + fasth3_r2v_int8 + video_vae_fp16 + audio_vae_fp32` | ~51 GB | 已有定妆图，直接批量拍短剧（最常用） |
| **`drama_full`** | 全部 9 个官方模型 | ~94 GB | 同时含云端定妆 + 续拍 + 超分的单次重任务 |

* **A100 40G vs 80G**：服务端自动探测显存（`≥70G` 启 `--highvram`，`40G` 走默认智能显存 + 系统内存缓存）。若 `/content` 临时盘紧张，用 `h3_local_client.py free-ssd --subdir <目录> --filename <文件名>` 仅删临时副本（不伤云盘）。

---

## 三、`episode.json` 完整字段速查（给 `drama_pipeline.py` 直接运行）

```json
{
  "project_name": "项目名",
  "aspect_ratio": "16:9",
  "upscale_factor": 1.0,
  "voice": "zh-CN-YunxiNeural",
  "voice_rate": "+0%",
  "bgm_drive_rel": "04_global_assets/bgm_library/your_bgm.wav",
  "bgm_url": null,
  "bgm_volume": 0.24,
  "trim_head_sec": 0.10,
  "trim_tail_sec": 0.10,
  "transition_sec": 0.0,
  "assets": [
    { "id": "char_1", "local_path": "./workspace/char_1.png" },
    { "id": "char_1_wounded", "ref_assets": ["char_1"], "prompt": "Based on <Picture 1>, add left-shoulder injury and rain wetness..." }
  ],
  "shots": [
    {
      "id": 1,
      "mode": "ref2va",
      "ref_assets": ["char_1"],
      "ref_audios": [],
      "duration": 5.8,
      "upscale_factor": 1.0,
      "single_take": true,
      "audio_mode": "sfx_only",
      "transition_out": "cut",
      "vo_lead_sec": 0.0,
      "subject_definitions": "<Subject 1> is the character in <Picture 1>.",
      "visual_prompt": "Cinematic English visual prompt without noisy tags or Audio tail",
      "sfx": "Realistic natural foley description",
      "narration_zh": "中文旁白（纯画面/纯对话镜可留空）",
      "subtitle_zh": "可选覆盖字幕（默认同 narration_zh）",
      "on_camera_dialogue_zh": "仅 audio_mode=dialogue_zh 时填角色开口台词",
      "sfx_volume": 0.48
    }
  ]
}
```
* `mode` 可选：`"ref2va"`（锁人/锁景/可选 `<Audio 1>` 对口型）、`"continue"`（取上一镜尾帧做 `FL2VA` 无缝续拍，每连续 2–3 镜必回 `ref2va` 防漂移）、`"fl2va"`（纯文生/首尾帧）。
* 常用命令：
  * 仅出/传定妆图：`python engine/drama_pipeline.py --episode "<episode.json>" --assets-only`
  * 拍全片并自动清本地审片图：`python engine/drama_pipeline.py --episode "<episode.json>" --clean-local-qc`
  * 单镜重拍（自动归档旧废片到 `04_qc_and_rejected/`）：`python engine/drama_pipeline.py --episode "<episode.json>" --redo-shots 4`
  * 本地零算力改字幕/1080p：`python engine/local_post_toolbox.py burn-srt` / `upscale-1080p`
  * 收工清令牌：`python engine/h3_local_client.py clear-session`

---

## 四、已内置安全防线与常见排雷

* **内置防线**：ComfyUI 死锁 `127.0.0.1:8188`；外网网关用 256-bit 一次性令牌（不存云盘、8 次输错 429 锁定、关闭 `/docs` 与 `/openapi.json`）；全接口路径牢笼校验 + 零 `shell=True` + 公网 HTTPS-only SSRF 拦截；本地桥接校验 `Host` 与无跨站 `Origin`。
* **排雷**：
  * 云端剪辑超时 → `drama_pipeline.py` 自动回退本地 `cinema_assembler.py`（`TemporaryDirectory` 用完自动销毁，零本地垃圾）；
  * Colab 标签页休眠导致桥接超时 → 已有 `tunnel_url` 不受影响；若运行时被回收，重跑一键笔记本 1–2 分钟即可断点续拍。
