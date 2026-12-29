"""Host-neutral launcher for the repository or the portable skill bundle."""

import hashlib
import runpy
import sys
from pathlib import Path


def main():
    here = Path(__file__).resolve()
    app = here.with_name("studio.pyz")
    if app.is_file():
        expected = here.with_name("studio.sha256").read_text("ascii").strip()
        if hashlib.sha256(app.read_bytes()).hexdigest() != expected:
            raise SystemExit("H3 portable runtime damaged. Reinstall this skill bundle.")
        runpy.run_path(str(app), run_name="__main__")
        return
    for parent in here.parents:
        if (parent / "h3studio" / "cli.py").is_file() and (parent / "pyproject.toml").is_file():
            sys.path.insert(0, str(parent))
            from h3studio.cli import main as launch

            raise SystemExit(launch())
    raise SystemExit("Open the H3 Studio repository or install the full skill ZIP with its runtime.")


if __name__ == "__main__":
    main()
