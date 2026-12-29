# Choosing a version · 版本与迁移

| Channel | Use it for | Agent skill |
|---|---|---|
| [2.1 stable](https://github.com/zmbeacon/minimax-h3-drama-studio/tree/v2.1.0) | Rehearsal, take selection, local editing and recovery | `h3-studio-21` |
| [2.2 preview](https://github.com/zmbeacon/minimax-h3-drama-studio/tree/v2.2.0a1) | Screenplay import, footage recutting, layered animation, multilingual captions and reframing | `h3-studio-22-preview` |
| [Last 1.x tree](https://github.com/zmbeacon/minimax-h3-drama-studio/tree/684caf5d3f665fbd72a496388f68f2bef199d370) | Existing 1.x scripts, notebooks, directories and project formats | `h3-drama-director` |

### Keep an existing project intact

The 2.x engine was written independently. Install it in a separate folder. The final 1.x tree preserves the original directory layout and documentation. Existing [1.x releases](https://github.com/zmbeacon/minimax-h3-drama-studio/releases/tag/v1.0.1) remain available.

- **From 1.x** Keep the old directory and configuration private. Create a new schema 2 project using the agent. Reuse authorized source media explicitly. Do not copy the old account settings, execution state, notebooks or database into the new repository.
- **From 2.0 or 2.1** Finish collecting any outstanding receipts with the original version. Save a snapshot outside the project and record its returned SHA-256. Restore into a new directory using the destination version. Leave the original available until verification is complete.

Run the first command from the original checkout and the remaining commands from the destination checkout. Use absolute paths or paths that resolve to the same files across both checkouts. Replace `DIGEST` with the checksum returned by the first command.

```sh
python studio.py snapshot ORIGINAL BACKUP.zip
python studio.py restore BACKUP.zip NEW_PROJECT --sha256 DIGEST
python studio.py health NEW_PROJECT --backend sim --deep
python studio.py board NEW_PROJECT --backend sim --html
```

Choose the backend that contains your actual takes. Review the restored shot count and selections before scheduling any new work. Keep one writer per project. Preview-specific fields may be rejected by older versions. To go back, reopen the original directory with its matching version.

### 从旧版开始

2.x 是独立实现。请将不同版本解压到不同目录，在 Codex 或 Antigravity 中打开对应目录。既有 1.x 脚本、示例、笔记本和说明可从上表的 1.x 历史快照取得。

1. 从 1.x 迁移时，先保留旧工程。让 Agent 根据原始故事建立 schema 2 分镜，逐项导入有权使用的素材。不要复制旧账号配置或会话状态。
2. 从 2.0 或 2.1 迁移时，先用原版本收齐回执，再运行上面的 `snapshot`。记录返回的 SHA-256，在工程目录外保存完整快照。
3. 用目标版本 `restore` 到新目录。将示例中的 `sim` 替换为实际使用的轨道，再用 `health` 和 `board` 核对镜头、选用状态、字幕、声音和路径。
4. 如要回退，使用旧引擎打开保留下来的旧工程。2.2 新增字段不保证可被旧版识别。快照中含私人素材与制作历史，禁止公开上传。

[Privacy · 隐私说明](../SECURITY.md) · [Production guide · 制作手册](PRODUCTION.md)
