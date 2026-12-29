# Contributing to MiniMax H3 Drama Studio

[简体中文](#中文说明) · [Development guide](docs/DEVELOPMENT.md) · [Privacy](SECURITY.md)

Use the stable branch for small fixes. Target `preview/2.2` for work on preview features. Preserve the versioned skill names, project format, selected takes and explicit consent boundaries.

1. Reproduce the behavior with a short fictional example and a fresh workspace.
2. Keep tests local. Exercise the `loop` backend, synthetic media or a test double. Avoid accounts, private models and GPU sessions.
3. Include a regression test and update the relevant user guide. Run the following checks from the repository root.

```sh
python -m unittest discover -v
node --test tests/screen.test.cjs
python tools/release.py
```

Use `--output` with an unused directory when repeating a build. FFmpeg and ffprobe are required for media tests. The optional `test` extra enables additional schema and timeline checks.

### Publication checklist

- New engine or runtime resources belong in `RUNTIME_FILES` in `h3studio/publication.py`. Register other public files in `FILES` in `tools/release.py`. Keep the package data list in `pyproject.toml` consistent.
- Review `git diff --cached --check`, `git diff --cached --stat` and the full staged diff. Inspect commit identity before pushing.
- Build from a clean checkout. Inspect every archive, including nested runtimes. Exclude generated films, credentials, account data, private logs, model weights and any local path identifying a person.
- Describe the actual checks performed. A simulated result cannot validate cloud billing or model quality.

## 中文说明

稳定版的小修复面向 `main`，预览功能面向 `preview/2.2`。用内置样例或原创小样本复现问题，补充回归测试和使用说明。运行上方命令后检查暂存差异、提交身份和压缩包内容。新增源码、资源和文档需明确登记进发布文件清单。不要在测试中连接真实账号、提交云端任务或附上私人作品。
