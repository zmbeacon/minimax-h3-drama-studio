# Changelog

All notable changes to **MiniMax H3 Drama Studio** will be documented in this file.

## [1.0.1] - 2026-12-26
### Fixed
- **Pure-Action / Zero-Narration BGM Mix Bug**: Fixed a bug in both `engine/colab_studio_bootstrap.py` and `engine/cinema_assembler.py` where continuous BGM was skipped if an episode had no voiceover lines (`vo_items == []`).
- **Local `config.json` Auto-Loading**: `engine/drama_pipeline.py` and `engine/h3_local_client.py` now automatically load `studio_root` from repository root `config.json` (in addition to `H3_STUDIO_ROOT` env var).
- **Local Fallback Resilience**: `engine/drama_pipeline.py` local fallback now downloads `bgm_drive_rel` into the ephemeral temp directory and falls back cleanly to `sys.executable` when `uvx` is not installed.
- **Objective Audio QC Edge Case**: Refined `pass_objective_checks` so dynamic loud foley peaks (thunder, swords) do not false-fail while still flagging `near_silent` broken tracks and exposing `audio_flag` transparently.

### Added
- **Cross-Platform Support**: Added `engine/start_colab_bridge.sh` for macOS & Linux users, OS-aware CJK subtitle font selection (`Microsoft YaHei` / `PingFang SC` / `Noto Sans CJK SC`), universal `_final_v{ver}.mp4` export naming, and `requirements.txt`.

## [1.0.0] - 2026-12-26
### Added
- **Self-contained Agent Skill (`skills/h3-drama-director/`)**: 3-file orthogonal progressive-disclosure layout (`SKILL.md` + `references/operations.md` + `references/directing_and_formats.md`).
- **Hardened Colab Pro Cloud Orchestrator (`engine/colab_studio_bootstrap.py`)**: 256-bit ephemeral Bearer token, disabled `/docs` & `/openapi.json`, 8-fail brute-force lockout, path-jail validation, zero `shell=True`, HTTPS-only SSRF guard, `uv` Drive wheel cache, on-demand `sync-profile` parallel hot-copy, GPU NVENC cloud 3-layer assembly, automatic `04_qc_and_rejected` archiving, and objective `qc_metrics`.
- **Official MiniMax H3 ComfyUI Workflow Builder (`engine/h3_workflow_builder.py`)**: `FL2VA`, `FastH3 OmniRef / Ref2VA`, `MiniMax-H3-Image` (T2I & Edit, PE disabled), `MiniMaxH3ContextWindows` (>8s takes), and official 2-stage `1.5×` 3D Latent Upscaler.
- **Reusable Templates (`templates/`) & 1-Click Recovery Notebook (`notebooks/H3_Drama_Studio_Colab.ipynb`)**.
