# Changelog

All notable changes to **H3 Drama Studio** will be documented in this file.

## [1.0.0] - 2026-12-26
### Added
- **Self-contained Agent Skill (`skills/h3-drama-director/`)**: 3-file orthogonal progressive-disclosure layout (`SKILL.md` + `references/operations.md` + `references/directing_and_formats.md`).
- **Hardened Colab Pro Cloud Orchestrator (`engine/colab_studio_bootstrap.py`)**:
  - 256-bit ephemeral Bearer token, disabled `/docs` & `/openapi.json`, 8-fail brute-force lockout, path-jail validation, zero `shell=True`, HTTPS-only SSRF guard.
  - `uv` + Drive wheel cache (`uv_cache`), profile-based on-demand model hot-copy (`sync-profile`), 2-worker 16 MB buffered Drive→SSD copy.
  - GPU NVENC cloud 3-layer cinema assembly (`/drama/assemble_v2`) with concurrent TTS, true lossless hard-cut grouping, per-shot `cut` / `dissolve` / `dip_black`, J-Cut `vo_lead_sec`, automatic `04_qc_and_rejected` archiving, and objective `qc_metrics` telemetry.
- **Official MiniMax H3 ComfyUI Workflow Builder (`engine/h3_workflow_builder.py`)**: supports `FL2VA`, `FastH3 OmniRef / Ref2VA`, `MiniMax-H3-Image` (T2I & Edit, PE disabled), `MiniMaxH3ContextWindows` (>8s takes), and official 2-stage `1.5x` 3D Latent Upscaler.
- **End-to-End Drama Pipeline (`engine/drama_pipeline.py`) & Local NVENC Fallback (`engine/cinema_assembler.py`)**: supports pre-approved local anchor upload (ASCII-safe multipart filename), battle-damage/outfit edit anchors, `<Audio 1>` lip-sync refs, single-shot `--redo-shots`, and zero local clutter via `TemporaryDirectory`.
- **Reusable Templates (`templates/`) & 1-Click Recovery Notebook (`notebooks/H3_Drama_Studio_Colab.ipynb`)**.
