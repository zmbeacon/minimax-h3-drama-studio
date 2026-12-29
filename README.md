![MiniMax H3 Drama Studio · A lighthouse above the last ferry](docs/studio.svg)

**English** · [简体中文](README_CN.md) · [Download v2.1.0 source](https://github.com/zmbeacon/minimax-h3-drama-studio/archive/refs/tags/v2.1.0.zip) · [Explore 2.2 preview](https://github.com/zmbeacon/minimax-h3-drama-studio/tree/v2.2.0a1) · [Older versions and migration](docs/MIGRATION.md)

# MiniMax H3 Drama Studio 2.1 Stable

Describe a short film to Codex or Antigravity. Rehearse the blocking, dialogue and subtitles locally, compare takes side by side and pick up where you left off.

**v2.1.0** · Python 3.11+ · FFmpeg · [MIT](LICENSE) · [Test results](docs/VALIDATION.md)

> Moving from 1.x? Keep the old folder intact and open 2.x in a separate directory. The [last 1.x snapshot](https://github.com/zmbeacon/minimax-h3-drama-studio/tree/684caf5d3f665fbd72a496388f68f2bef199d370) preserves the original scripts, notebooks and examples.

## See your first cut

Download and extract the source, or clone this version. Open the folder containing `studio.py` in your agent. Select [h3-studio-21](.agents/skills/h3-studio-21/SKILL.md) or point the agent at that file. Try this prompt.

> Rehearse *One Minute* as a 30-second vertical short in a fresh project on the local CPU. Check who holds the watch before and after the handoff. Show me the video, subtitles, review page and any outstanding checks. Stay offline.

The first example is a 30-second scene on a station platform. The station clock and the pocket watch disagree by a minute. Use the scene to check screen direction, hand positions and the timing of each line.

### Run the same workflow from a terminal

The core uses the Python 3.11+ standard library. For video, install FFmpeg and ffprobe with libx264, AAC, libass and the required filters. The samples use a Chinese font and a local Chinese voice. On Windows you can use `py -3`. On macOS or Linux, use `python3` if needed.

```sh
python studio.py doctor --task edit
python studio.py preview studio-data/first --minute
python studio.py health studio-data/first --deep
python studio.py screening studio-data/first studio-data/screening.zip
```

1. Start with an unused project path. Try `--demo` in a different directory for *The Last Ferry*, a 24-second landscape example.
2. Open the MP4 given by `video` and the local review page given by `board`. Keep the project directory intact. If automatic speech is unavailable, the draft stays on `HOLD` for review.
3. Export notes before closing the page. Run `preview studio-data/first` again to resume. Matching exports are verified before reuse. Add `--fresh` to request a separate cut.

## Direct the next scene

| Creative request | How it works |
|---|---|
| “Write five shots with a clear change of hands.” | The agent records character positions, props, scene geography and dialogue in the [film schema](schemas/film-v2.json). Inspect a [single shot](examples/one-shot.json) or the [ferry script](.agents/skills/h3-studio-21/assets/ferry.json). |
| “Try one more take of shot four.” | `plan` lists dependencies. `simulate` rehearses the requested shots. `choose` switches takes while preserving earlier candidates. |
| “Use my footage and recorded voices.” | Import approved media with `ingest`. Edit the local takes with `edit PROJECT --backend local`. |
| “Move this line eight frames earlier.” | Recut with timed dialogue, music you supply, ambience and embedded or separate subtitles. Valid picture segments can be reused. |
| “What needs another look?” | Inspect the timeline, caption timing, still frames, black frames, silence and missing sources. `board` locates notes. `health` identifies recovery options. |
| “Continue the next chapter on another computer.” | Work by chapter, save a `snapshot` and `restore` it to a new directory with the expected checksum. |

The agent writes the story and the shot list. The command `new --idea` alone creates a timing scaffold. The engine checks the script, tracks takes and assembles a local preview. Review continuity, performance, pronunciation and rights before delivery.

## Installation, data and cloud use

- **Workspace skill** — The source tree includes the launcher. For another workspace, run `python tools/release.py` and extract `dist/H3-Drama-Studio-2.1.0/h3-studio-21-2.1.0-skill.zip` into its `.agents/skills/` directory. Keep the runtime and checksum together.
- **Private productions** — Keep work under `studio-data/` or outside the repository. Review the contents of screening copies before sharing. Snapshots may include alternate takes, scripts and private audio. See [privacy guidance](SECURITY.md).
- **Optional Colab trial** — Use local loopback to rehearse transfers. A real trial requires separate authorization, hardware and eligible compute. The toolkit cannot check Google AI Pro or Ultra entitlements or grant access to a GPU. [Colab and real model inference](docs/COLAB.md) remain unverified.
- **License** — An independent community project under the [MIT license](LICENSE). [Third-party terms](NOTICE.md) apply to external software, media, voices and model weights. The source includes no weights or user productions.

### More guides

[2.1 workflow](docs/WORKFLOW.md) · [Production](docs/PRODUCTION.md) · [Build and test](docs/DEVELOPMENT.md) · [Changes](CHANGELOG.md) · [Contribute](CONTRIBUTING.md)

The command examples are available in both READMEs. The detailed production guides are in Chinese.
