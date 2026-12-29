"""Build and smoke-test local bundles. This program neither publishes nor touches a Git remote."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from h3studio import __version__  # noqa: E402
from h3studio.contract import FILM  # noqa: E402
from h3studio.distribute import archive, kit, notebook  # noqa: E402
from h3studio.draft import demo, minute  # noqa: E402
from h3studio.film import Film  # noqa: E402
from h3studio.publication import PRIVATE as PRIVATE  # noqa: E402
from h3studio.publication import RUNTIME_FILES, public_text  # noqa: E402
from h3studio.util import digest, inside, json_text, put_text, read_json, require  # noqa: E402

STEM = "H3-Drama-Studio-" + __version__
SKILL = "h3-studio-22-preview"
HOST = ".agents/skills/" + SKILL
SOURCE_ZIP = STEM + "-source.zip"
SKILL_ZIP = SKILL + "-" + __version__ + "-skill.zip"
COLAB_ZIP = STEM + "-colab.zip"
ARCHIVES = (SOURCE_ZIP, SKILL_ZIP, COLAB_ZIP)

# Use the same explicit engine list as the installed kit, never enumerate user folders.
FILES = (
    ".agents/skills/h3-studio-22-preview/SKILL.md",
    ".agents/skills/h3-studio-22-preview/agents/openai.yaml",
    ".agents/skills/h3-studio-22-preview/assets/ferry.json",
    ".agents/skills/h3-studio-22-preview/assets/last-message.fountain",
    ".agents/skills/h3-studio-22-preview/references/batches.md",
    ".agents/skills/h3-studio-22-preview/references/direct.md",
    ".agents/skills/h3-studio-22-preview/references/editing.md",
    ".agents/skills/h3-studio-22-preview/references/studio.md",
    ".agents/skills/h3-studio-22-preview/scripts/studio.py",
    ".gitattributes",
    ".github/ISSUE_TEMPLATE/bug_report.md",
    ".github/ISSUE_TEMPLATE/feature_request.md",
    ".gitignore",
    "AGENTS.md",
    "CHANGELOG.md",
    "CONTRIBUTING.md",
    "GEMINI.md",
    "LICENSE",
    "NOTICE.md",
    "README.md",
    "README_CN.md",
    "SECURITY.md",
    "docs/COLAB.md",
    "docs/DEVELOPMENT.md",
    "docs/MIGRATION.md",
    "docs/PRODUCTION.md",
    "docs/STUDIO.md",
    "docs/VALIDATION.md",
    "docs/WORKFLOW.md",
    "docs/studio.svg",
    "examples/last-message.fountain",
    "examples/one-shot.json",
    "pyproject.toml",
    "schemas/film-v2.json",
    "studio.py",
    "tests/__init__.py",
    "tests/screen.test.cjs",
    "tests/stress.py",
    "tests/test_batches.py",
    "tests/test_blocking.py",
    "tests/test_conform.py",
    "tests/test_diagnostics.py",
    "tests/test_exchange.py",
    "tests/test_kite.py",
    "tests/test_layers.py",
    "tests/test_media.py",
    "tests/test_planning.py",
    "tests/test_preflight.py",
    "tests/test_project.py",
    "tests/test_publication.py",
    "tests/test_recovery.py",
    "tests/test_recut.py",
    "tests/test_reframe.py",
    "tests/test_release.py",
    "tests/test_screening.py",
    "tests/test_screenplay.py",
    "tests/test_selection.py",
    "tests/test_speech.py",
    "tests/test_stable.py",
    "tests/test_story.py",
    "tests/test_worker.py",
    "tests/test_workflows.py",
    "tools/__init__.py",
    "tools/release.py",
)


def sources():
    public = {}
    names = (*FILES, *("h3studio/" + key for key in RUNTIME_FILES))
    for name in names:
        p = inside(ROOT, name)
        require(
            p.is_file() and not p.is_symlink() and p.resolve() == p and p.stat().st_size < 2 * 1024**2,
            "RELEASE_FILE",
            f"Public source must be a regular, local text file: {name}",
        )
        public[name] = public_text(name, p.read_bytes())
    require(len({x.casefold() for x in public}) == len(names), "RELEASE_FILE", "Name collision")
    return public


def check_contract(public):
    require(
        public["examples/last-message.fountain"]
        == public["h3studio/resources/kite.fountain"]
        == public[HOST + "/assets/last-message.fountain"],
        "SAMPLE",
        "Kite screenplay is out of sync",
    )
    meta = tomllib.loads(public["pyproject.toml"].decode())
    require(meta["project"]["version"] == __version__, "VERSION", "Version mismatch")
    require(read_json(ROOT / "schemas/film-v2.json") == FILM, "SCHEMA", "Stale schema file")
    require(read_json(ROOT / HOST / "assets/ferry.json") == demo(), "SAMPLE", "Stale sample")
    Film(minute(), ROOT)
    from h3studio.kite import example

    Film(example("1080p"), ROOT)
    require(
        ("\nname: " + SKILL + "\n").encode() in public[HOST + "/SKILL.md"],
        "SKILL",
        "Skill name mismatch",
    )
    require(
        ("$" + SKILL + " ").encode() in public[HOST + "/agents/openai.yaml"],
        "SKILL",
        "Incorrect invocation",
    )
    for name, content in public.items():
        if name.endswith(".json") and (
            name.startswith("examples/") or name.startswith(HOST + "/assets/")
        ):
            Film(json.loads(content), ROOT)
        if name.endswith(".md"):
            for href in re.findall(r"\[[^\]\n]*\]\(([^)\s]+)\)", content.decode()):
                if href.startswith(("http://", "https://", "#", "mailto:")):
                    continue
                dest = ((ROOT / name).parent / href.split("#", 1)[0]).resolve()
                require(
                    dest.is_relative_to(ROOT) and dest.relative_to(ROOT).as_posix() in public,
                    "DOC_LINK",
                    f"Broken link in {name}: {href}",
                )


def checked_notebook(data: bytes, engine_hash: str) -> bytes:
    """Only the exact, fresh template may leave the build directory."""
    template = notebook(engine_hash)
    require(
        data == json_text(template).encode("utf-8"),
        "RELEASE_PRIVACY",
        "Notebook differs from the blank template",
    )
    for cell in template["cells"]:
        require(
            not cell["metadata"] and not cell.get("outputs") and cell.get("execution_count") is None,
            "RELEASE_PRIVACY",
            "Notebook contains execution history",
        )
        # Check decoded source. JSON line escapes can resemble Windows drive prefixes.
        public_text("H3_Studio.ipynb", "".join(cell["source"]).encode("utf-8"))
    return data


def make_files(directory: Path):
    public = sources()
    check_contract(public)
    runtime = kit(directory / "runtime")
    app = Path(runtime["runtime_file"])
    note = Path(runtime["notebook"])
    with zipfile.ZipFile(app) as packed:
        runtime_names = {k for k in public if k.startswith("h3studio/")}
        require(
            set(packed.namelist()) == runtime_names | {"__main__.py"}
            and all(packed.read(k) == public[k] for k in runtime_names),
            "RELEASE_FILE",
            "Runtime differs from reviewed sources",
        )
    blank_note = checked_notebook(note.read_bytes(), digest(app))
    license_files = {k: public[k] for k in ("LICENSE", "NOTICE.md")}
    skill = {n.removeprefix(HOST + "/"): b for n, b in public.items() if n.startswith(HOST + "/")}
    skill.update(license_files)
    skill["scripts/studio.pyz"] = app.read_bytes()
    skill["scripts/studio.sha256"] = (runtime["sha256"] + "\n").encode("ascii")
    archive(directory / SOURCE_ZIP, {STEM + "/" + n: b for n, b in public.items()})
    archive(
        directory / SKILL_ZIP,
        {SKILL + "/" + n: b for n, b in skill.items()},
    )
    vm = {
        **license_files,
        "COLAB.md": public["docs/COLAB.md"],
        "studio.pyz": app.read_bytes(),
        "H3_Studio.ipynb": blank_note,
    }
    archive(directory / COLAB_ZIP, vm)
    files = [*(directory / key for key in ARCHIVES), app, note]
    sums = {p.relative_to(directory).as_posix(): digest(p) for p in files}
    put_text(directory / "SHA256SUMS", "".join(f"{sha}  {name}\n" for name, sha in sorted(sums.items())))
    return sums


def smoke(directory: Path):
    """Run only self-built code in isolated Python, outside the checkout."""
    for line in (directory / "SHA256SUMS").read_text("ascii").splitlines():
        sha, name = line.split("  ", 1)
        require(digest(inside(directory, name)) == sha, "RELEASE_HASH", "Checksum mismatch: " + name)
    with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
        target = Path(tmp).resolve()
        for name in ARCHIVES:
            p = directory / name
            with zipfile.ZipFile(p) as z:
                for key in z.namelist():
                    dest = inside(target, key)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    with dest.open("xb") as f:
                        f.write(z.read(key))
        app = target / "studio.pyz"
        packed = target / SKILL / "scripts" / "studio.pyz"
        require(
            digest(app) == digest(packed) == digest(directory / "runtime" / "studio.pyz"),
            "RELEASE_HASH",
            "Different engines",
        )
        require(
            hashlib.sha256(app.read_bytes()).hexdigest()
            in (target / "H3_Studio.ipynb").read_text("utf-8"),
            "RELEASE_HASH",
            "Notebook not bound to this runtime",
        )

        def run(entry, *args):
            r = subprocess.run(
                [sys.executable, "-B", "-I", "-S", str(entry), *map(str, args)],
                capture_output=True,
                cwd=target,
                timeout=40,
                check=False,
            )
            require(
                r.returncode == 0,
                "RELEASE_SMOKE",
                f"Isolated smoke test failed for {entry.name} with exit code {r.returncode}",
            )
            doc = json.loads(r.stdout)
            require(doc["ok"] and doc["engine"] == __version__, "VERSION", "Wrong engine started")
            return doc

        project = target / "试拍 project"
        launcher = target / SKILL / "scripts" / "studio.py"
        run(launcher, "new", project, "--demo")
        run(target / STEM / "studio.py", "check", project)
        run(target / STEM / HOST / "scripts" / "studio.py", "board", project, "--html")
        p = run(app, "plan", project, "--backend", "h3", "--casting", "--graphs")
        require(
            len(p["jobs"]) == 4 and not (project / "outbox").exists(),
            "RELEASE_SMOKE",
            "Planning mismatch",
        )
        run(launcher, "board", project, "--html")
        script = target / "双语 screenplay"
        source = target / SKILL / "assets" / "last-message.fountain"
        script_info = run(launcher, "new", script, "--screenplay", source)
        require(
            script_info["shots"] == 5
            and script_info["chapters"] == 2
            and run(app, "check", script)["revision"] == script_info["revision"],
            "RELEASE_SMOKE",
            "Screenplay import failed after installation",
        )
        sheet = run(launcher, "schema")["schema"]["properties"]
        require(
            "translations" in sheet and "effects" in sheet and "resolution" in sheet,
            "RELEASE_SMOKE",
            "Preview runtime is missing current fields",
        )
        example = target / "站台"
        require(
            run(app, "new", example, "--minute")["frames"] == 720,
            "RELEASE_SMOKE",
            "Missing preview sample",
        )
        phase = run(launcher, "plan", example, "--backend", "h3", "--next")
        require(
            phase["batch"]["phase"] == "design" and not (example / "outbox").exists(),
            "RELEASE_SMOKE",
            "Standalone batch preview failed",
        )
        # Tamper only with the copy made for this test.
        with packed.open("ab") as stream:
            stream.write(b"changed")
        bad = subprocess.run(
            [sys.executable, "-B", "-I", "-S", str(launcher), "doctor", "--task", "plan"],
            cwd=target,
            capture_output=True,
            timeout=40,
        )
        require(
            bad.returncode != 0 and b"damaged" in bad.stderr, "RELEASE_SMOKE", "Damaged runtime executed"
        )


def build(destination):
    destination = destination.resolve()
    require(not destination.exists(), "EXISTS", "Choose a fresh release folder")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as name:
        work = Path(name) / "build"
        work.mkdir()
        sums = make_files(work)
        smoke(work)
        require(not destination.exists(), "EXISTS", "Destination created concurrently")
        os.rename(work, destination)
    return {"version": __version__, "output": str(destination), "files": sums, "smoke": "PASS"}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / STEM)
    print(json.dumps(build(parser.parse_args().output), indent=2))
