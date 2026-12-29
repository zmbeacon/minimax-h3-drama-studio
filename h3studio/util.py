"""File boundaries, atomic local publishing and portable fingerprints."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import os
import re
import secrets
import shutil
import tempfile
import time
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class StudioError(Exception):
    """An expected user-actionable error, with a stable code for agent clients."""

    def __init__(self, code: str, message: str, **details: Any):
        super().__init__(message)
        self.code, self.details = code, details

    def as_dict(self) -> dict:
        return {"ok": False, "code": self.code, "message": str(self), **self.details}


def require(condition, code: str, message: str, **details):
    if not condition:
        raise StudioError(code, message, **details)


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds")


def uid(prefix="") -> str:
    return prefix + secrets.token_hex(10)


def canonical(obj) -> bytes:
    return json.dumps(
        obj, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()


def fingerprint(obj) -> str:
    return hashlib.sha256(canonical(obj)).hexdigest()


def digest(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, "DUPLICATE_KEY", f"JSON 字段重复 {key!r}")
        result[key] = value
    return result


def _non_finite(token):
    raise ValueError(f"Not a finite JSON number: {token}")


def loads(s: bytes | str):
    try:
        if isinstance(s, bytes):
            s = s.decode("utf-8-sig")
        return json.loads(s, object_pairs_hook=_unique, parse_constant=_non_finite)
    except (ValueError, RecursionError) as exc:
        raise StudioError("BAD_JSON", f"请检查 UTF-8 JSON 文件。{exc}") from exc


def read_json(path: Path):
    require(path.is_file(), "MISSING_FILE", f"找不到 {path.name}")
    require(path.stat().st_size <= 32 * 1024**2, "SIZE", f"{path.name} 超过 32 MiB")
    return loads(path.read_bytes())


def json_text(data) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False, sort_keys=True) + "\n"


def sync_directory(path: Path) -> None:
    if os.name == "posix":
        with contextlib.suppress(OSError):
            fd = os.open(path, os.O_RDONLY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)


@contextlib.contextmanager
def staged_file(dest: Path, *, replace: bool = False) -> Iterator[Path]:
    """Publish fully written bytes on the local filesystem. Never truncate a previous version."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".stage-", suffix=dest.suffix, dir=dest.parent)
    os.close(fd)
    draft = Path(tmp)
    try:
        yield draft
        with draft.open("rb+") as f:
            os.fsync(f.fileno())
        if replace:
            os.replace(draft, dest)
        else:
            try:
                # Windows rename fails if the destination exists. POSIX rename overwrites it.
                if os.name == "nt":
                    os.rename(draft, dest)
                else:
                    try:
                        os.link(draft, dest)
                    except OSError as e:
                        if e.errno not in (errno.EPERM, errno.ENOSYS, errno.ENOTSUP, errno.EXDEV):
                            raise
                        # Some mounted filesystems cannot create hard links. Reserve a fresh
                        # name exclusively. A crash leaves a detectable empty file, never a
                        # truncated accepted take. A single writer is required for Drive.
                        dest.touch(exist_ok=False)
                        os.replace(draft, dest)
            except FileExistsError as exc:
                raise StudioError("EXISTS", f"{dest.name} 已存在，未覆盖") from exc
        sync_directory(dest.parent)
    finally:
        draft.unlink(missing_ok=True)


def save(path: Path, obj: Any, *, replace: bool = False):
    with staged_file(path, replace=replace) as draft:
        draft.write_bytes(json_text(obj).encode())


def put_text(path: Path, s: str, *, replace: bool = False):
    with staged_file(path, replace=replace) as draft:
        draft.write_bytes(s.encode())


def copy_checked(source: Path, dest: Path, expected: str):
    with staged_file(dest) as tmp:
        shutil.copyfile(source, tmp)
        require(digest(tmp) == expected, "CHANGED", f"内容已变更，拒绝使用 {source.name}")


def inside(root: Path, name: str) -> Path:
    """Project-relative paths use '/' even on Windows. Reject traversal and symlink escapes."""
    parts = name.split("/")
    require(
        bool(parts)
        and len(name) <= 512
        and all(
            p
            and p not in (".", "..")
            and p == p.strip()
            and not p.endswith(".")
            and not re.search(r'[\\:*?"<>|\x00-\x1f]', p)
            and not re.fullmatch(r"(?i)(?:con|prn|aux|nul|com\d|lpt\d)(?:\..*)?", p)
            for p in parts
        ),
        "BAD_PATH",
        f"请使用项目内可跨平台的相对路径 {name!r}",
    )
    base = root.resolve()
    path = base.joinpath(*parts)
    require(path.resolve().is_relative_to(base), "BAD_PATH", f"超出工程目录 {name!r}")
    return path


def clean_id(value: str) -> str:
    require(
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{0,47}", value)
        and not re.fullmatch(r"(?i)con|prn|aux|nul|com\d|lpt\d", value),
        "BAD_ID",
        f"无效标识 {value!r}。请使用字母开头的简短英文编号",
    )
    return value


@contextlib.contextmanager
def exclusive(path: Path, timeout: float = 0.2):
    """Crash-released, process-level project mutex. The lock file itself is persistent."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+b") as f:
        if not path.stat().st_size:
            f.write(b"\x00")
            f.flush()
        if os.name == "nt":
            import msvcrt

            def get():
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)

            def release():
                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            def get():
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)

            def release():
                fcntl.flock(f, fcntl.LOCK_UN)

        end = time.monotonic() + timeout
        while True:
            try:
                get()
                break
            except OSError as e:
                if time.monotonic() >= end:
                    raise StudioError("BUSY", "另一个进程正在处理此工程。请等它完成") from e
                time.sleep(0.04)
        try:
            yield
        finally:
            release()
