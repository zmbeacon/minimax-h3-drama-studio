# Privacy and security · 隐私与安全

### When reporting an issue

Start with a minimal reproduction using the bundled fictional samples. Include only version numbers, an error code and a description of the expected behavior. If a private vulnerability reporting option is available in the repository's Security tab, use it for sensitive reports. Keep private information out of public issues, discussions and commit messages.

Do not attach raw terminal output, account details, tokens, email addresses, full local paths, notebooks with saved output, private Drive links or real production files. If a credential has already been exposed, revoke or rotate it at its provider before sharing a sanitized report.

### What leaves a project

| Artifact | Contents | Intended recipient |
|---|---|---|
| Public source or standalone skill | Code, original examples, documentation, license, public model references | Other users |
| Local review page | Relative links to takes, shot details and local production notes | The project owner |
| Screening ZIP | Selected cut, its review page and primary subtitles when present | Approved reviewers |
| Snapshot | Script, records, selected and alternate takes, working assets, speech and exports | A trusted workstation |
| Renderer packet | A specific shot plan, descriptions, hashes and required references | An authorized rendering session |

Treat snapshots, handoff packages, editable subtitle files, review notes, reference voices and model files as private by default. A screening copy still reveals its video, audio, title and displayed words. Review rights and consent before sharing.

### Running the tools

- Keep projects outside the source tree or under `studio-data/`. A Git ignore rule is only a convenience. Review the staged tree before publishing.
- Preview, local editing and simulated loopback run locally. The agent host has its own data settings. Check those settings before sharing a prompt, script or recording with an agent.
- The optional Colab workflow mounts Drive and installs third-party software in a dedicated runtime. Review [the trial plan](docs/COLAB.md), check model licenses and confirm the exact scope and budget before starting.
- Verify checksums using a trusted copy of the release manifest. Checksums detect changes. They do not establish who created an untrusted archive.
- Keep the controller on loopback. Never expose a rendering endpoint to the public Internet or paste credentials into prompts.

### 中文速查

请用内置虚构样例复现问题。公开反馈只贴版本号、错误码和必要的操作步骤。不要上传真实剧本、录音、工程快照、审片意见、账号信息、个人邮箱、网盘链接、完整命令行日志或带输出的笔记本。请在仓库安全页提供私密报告入口时用该入口报告敏感问题。

拍摄任务包只应交给已获授权的运行环境。审片副本仍含作品和声音，完整快照还含历史素材。分享前请核对权利和接收人。凭据一旦公开，先在对应服务撤销或轮换。
