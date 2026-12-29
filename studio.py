"""Run the studio straight from a checkout."""

import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from h3studio.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
