# Contributing to MiniMax H3 Drama Studio

Thank you for your interest in improving **MiniMax H3 Drama Studio**!

## Ways to Contribute
- **Workflow & Engine Improvements**: One-line single-shot runner (`quick_video.py`), lossless multi-chapter assembler (`chapter_concat.py`), or macOS/Linux launcher scripts.
- **Emotional TTS Plugins**: Clean opt-in integrations for open-source expressive voice engines (`IndexTTS-2`, `CosyVoice`, `Fish Speech`) inside `colab_studio_bootstrap.py`.
- **Skill Refinements**: Better trigger precision, directing patterns, or multi-agent compatibility docs (Claude Code, Codex, Cursor, Antigravity).
- **Bug Reports**: Please include GPU tier (A100 40G / 80G), ComfyUI/Python version, and sanitized logs (never paste Bearer tokens or private Drive IDs!).

## Security & Privacy Checklist Before Opening a PR
1. Never commit `.session_state.json`, `config.json`, private Google Drive/Colab IDs, API keys, or personal emails.
2. Keep ComfyUI strictly bound to `127.0.0.1` and avoid introducing untrusted third-party custom nodes or pickle `.ckpt`/`.pt` weights.
3. Verify Python syntax (`python -m py_compile`) on all modified scripts in `engine/`.
