"""Build-time publication boundary for the portable engine. Keep this list explicit."""

from __future__ import annotations

import re

from .util import StudioError, require

# New files are private by default until separately reviewed.
RUNTIME_FILES = (
    "__init__.py",
    "__main__.py",
    "batches.py",
    "blocking.py",
    "board.py",
    "captions.py",
    "cli.py",
    "conform.py",
    "contract.py",
    "diagnostics.py",
    "distribute.py",
    "draft.py",
    "edit.py",
    "effects.py",
    "engine.py",
    "exchange.py",
    "film.py",
    "h3.py",
    "handoff.py",
    "health.py",
    "kite.py",
    "kite_art.py",
    "layers.py",
    "ledger.py",
    "media.py",
    "metrics.py",
    "performance.py",
    "plan.py",
    "preflight.py",
    "previz.py",
    "project.py",
    "publication.py",
    "recovery.py",
    "recut.py",
    "reframe.py",
    "resources/h3.lock.json",
    "resources/h3.sizes.json",
    "resources/kite.fountain",
    "resources/minute.json",
    "resources/screen.css",
    "resources/screen.html",
    "resources/screen.js",
    "screenplay.py",
    "selection.py",
    "speech.py",
    "timeline.py",
    "util.py",
    "worker.py",
)

# Reject common leaks without including the offending value in diagnostics.
PRIVATE = re.compile(
    rb"-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    rb"[\w.+-]{1,80}@[a-z0-9][a-z0-9.-]{0,252}\.[a-z]{2,}|"
    rb"(?<![a-z0-9])(?:[a-z]:[\\/](?!(?:Windows|temp)[\"'])|"
    rb"/(?:Users|home|Volumes|mnt|root|private|media|var/folders)/[\w.-]+)|"
    rb"(?:github_pat_|gh[pousr]_|sk-|ya29\.|xox[baprs]-|AIza|hf_)[a-z0-9_-]{16,}|"
    rb"(?:AKIA|ASIA)[A-Z0-9]{16}|eyJ[\w-]{12,}\.[\w.-]{16,}|"
    rb"(?:[?&](?:access_token|token|signature|x-amz-signature|api_key)=|"
    rb"discord\.com/api/webhooks/|hooks\.slack\.com/services/)[a-z0-9%_./+-]{8,}|"
    rb"(?:https?://[^\s/@]+:[^\s/@]+@|(?:drive\.google\.com/(?:file/d/|drive/folders/|open\?id=)|"
    rb"docs\.google\.com/(?:document|spreadsheets|presentation)/d/|"
    rb"colab\.research\.google\.com/drive/)[a-z0-9_-]{16,})|"
    rb"(?<![a-z0-9])(?:\+?86[- ]?)?1[3-9][0-9]{9}(?![a-z0-9])",
    re.IGNORECASE,
)


def public_text(name: str, data: bytes) -> bytes:
    require(
        len(data) < 2 * 1024**2 and b"\x00" not in data,
        "RELEASE_FILE",
        f"Unexpected binary or oversized file: {name}",
    )
    try:
        body = data.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise StudioError("RELEASE_FILE", f"Expected UTF-8 in {name}") from None
    require(
        not re.search(r"[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", body),
        "RELEASE_FILE",
        f"Unexpected control character in {name}",
    )
    text = body.encode("utf-8")
    require(not PRIVATE.search(text), "RELEASE_PRIVACY", f"Review private data in {name}")
    return text
