![MiniMax H3 Drama Studio · A lighthouse above the last ferry](docs/studio.svg)

**English** · [简体中文](README_CN.md) · [Download v2.2.0a1 source](https://github.com/zmbeacon/minimax-h3-drama-studio/archive/refs/tags/v2.2.0a1.zip) · [Switch to 2.1 stable](https://github.com/zmbeacon/minimax-h3-drama-studio/tree/v2.1.0) · [Older versions and migration](docs/MIGRATION.md)

# MiniMax H3 Drama Studio 2.2 Preview

Give Codex or Antigravity a screenplay, a set of illustrations or an existing video. Try a 28.5-second bilingual short, then correct one subtitle, swap a voice track or reframe the same edit for a phone.

**v2.2.0a1** · Python 3.11+ · FFmpeg · [MIT](LICENSE) · [Test results](docs/VALIDATION.md)

> Try this preview in a separate folder. Back up existing projects first. Older versions may reject fields added in 2.2.

## See your first cut

Download and extract the source, or clone this version. Open the folder containing `studio.py` in your agent. Select [h3-studio-22-preview](.agents/skills/h3-studio-22-preview/SKILL.md) or point the agent at that file. Try this prompt.

> Rehearse *After the Wind* in a fresh project on the local CPU. Export Chinese scratch dialogue, separate English subtitles and audio stems. Check the order of the three lights. Show me the video and review page. Stay offline.

In the example, the wind has stopped at a mountain weather station. A bell still rings outside. Watch the lights below the station and listen for the last chime. The illustrated mouths respond to voice energy. Phoneme timing still needs a separate pass.

### Run the same workflow from a terminal

The core uses the Python 3.11+ standard library. For video, install FFmpeg and ffprobe with libx264, AAC, libass, FLAC and the required filters. The samples use a Chinese font and a local Chinese voice. On Windows you can use `py -3`. On macOS or Linux, use `python3` if needed.

```sh
python studio.py doctor --task edit --stems
python studio.py doctor --task kite
python studio.py preview studio-data/first --kite --stems
python studio.py health studio-data/first --deep
python studio.py screening studio-data/first studio-data/screening.zip
```

1. Start with an unused project path. The sample defaults to 720p. Add `--resolution 1080p` on creation for the larger artwork.
2. Open the MP4 given by `video` and the local review page given by `board`. Keep the project directory intact. If automatic speech is unavailable, the draft stays on `HOLD` for review.
3. Export notes before closing the page. Run `preview studio-data/first --stems` again to resume. Matching exports are verified before reuse. Add `--fresh` to request a separate cut.

## Direct the next scene

| Creative request | How it works |
|---|---|
| “Keep the stage directions in this script.” | Import the [sample screenplay](examples/last-message.fountain) with `new PROJECT --screenplay FILE`. Review the generated draft before shooting. |
| “Shorten the second scene in my footage.” | `scan` proposes cuts and silence boundaries. `import-video` builds a separate project using approved boundaries. Recut with `edit PROJECT --backend local`. |
| “Let the foreground move faster than the sky.” | Animate up to eight image layers per shot. Keyframe position and opacity. Time effects against the shot. |
| “Fix only the English line at this timecode.” | Review the `feedback` diff and approve the correction. Export multilingual SRT and WebVTT files. |
| “Make a vertical cut with the actor in frame.” | Use `reframe` with a clean master and per-shot focus points. The tool checks that the compressed audio is unchanged. |
| “Send the edit to post.” | Use `--sidecar-only --stems`, then `handoff` for clean picture, separate FLAC files, a reference mix, a cut list and optional OpenTimelineIO. |
| “Check the interrupted batch.” | `inspect-return` checks receipts without settling them. `resume-loop` only resumes local simulation tickets. |

The agent writes the story and the shot list. The command `new --idea` alone creates a timing scaffold. The engine checks the script, tracks takes and assembles a local preview. Review continuity, performance, pronunciation and rights before delivery.

## Installation, data and cloud use

- **Workspace skill** — The source tree includes the launcher. For another workspace, run `python tools/release.py` and extract `dist/H3-Drama-Studio-2.2.0a1/h3-studio-22-preview-2.2.0a1-skill.zip` into its `.agents/skills/` directory. Keep the runtime and checksum together.
- **Private productions** — Keep work under `studio-data/` or outside the repository. Review the contents of screening copies before sharing. Snapshots may include alternate takes, scripts and private audio. See [privacy guidance](SECURITY.md).
- **Optional Colab trial** — Use local loopback to rehearse transfers. `preflight` estimates staging space and compute units using your inputs. A real trial requires separate authorization, hardware and eligible compute. The toolkit cannot check Google AI Pro or Ultra entitlements or grant access to a GPU. [Colab and real model inference](docs/COLAB.md) remain unverified.
- **License** — An independent community project under the [MIT license](LICENSE). [Third-party terms](NOTICE.md) apply to external software, media, voices and model weights. The source includes no weights or user productions.

### More guides

[2.2 features](docs/STUDIO.md) · [Production](docs/PRODUCTION.md) · [Build and test](docs/DEVELOPMENT.md) · [Changes](CHANGELOG.md) · [Contribute](CONTRIBUTING.md)

The command examples are available in both READMEs. The detailed production guides are in Chinese.
