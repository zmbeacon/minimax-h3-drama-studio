"""Deterministic, local packaging. No Git remotes, user data or credentials are read."""

from __future__ import annotations

import ast
import importlib.resources
import importlib.util
import re
import zipfile
from pathlib import Path

from . import __version__
from .util import digest, require, save, staged_file


def module_blobs():
    """Do not enumerate a checkout. Private sibling files never enter the portable ZIP."""
    from .publication import RUNTIME_FILES, public_text

    engine = importlib.resources.files("h3studio")
    data = {}
    for name in RUNTIME_FILES:
        entry = engine.joinpath(*name.split("/"))
        if isinstance(entry, Path):
            require(entry.resolve() == entry.absolute(), "RELEASE_FILE", f"Linked module: {name}")
        require(entry.is_file(), "RELEASE_FILE", f"Missing module: {name}")
        data["h3studio/" + name] = public_text(name, entry.read_bytes())
    data["__main__.py"] = b"from h3studio.cli import main\nraise SystemExit(main())\n"
    return data


def archive(dest: Path, blobs):
    with staged_file(dest) as temp, zipfile.ZipFile(temp, "w", allowZip64=True) as z:
        for name, data in sorted(blobs.items()):
            require(
                not name.startswith("/") and ".." not in name.split("/") and "\\" not in name,
                "BAD_PATH",
                "压缩包相对路径错误",
            )
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            z.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=9)
    return digest(dest)


def _cell(body, kind="code"):
    if kind == "code":
        ast.parse(body)
    return {
        "cell_type": kind,
        "metadata": {},
        "source": body.splitlines(keepends=True),
        **({"execution_count": None, "outputs": []} if kind == "code" else {}),
    }


def notebook(engine_hash):
    require(re.fullmatch("[a-f0-9]{64}", engine_hash), "HASH", "无效运行包摘要")
    cells = [
        _cell(
            f"""# H3 Drama Studio {__version__} · 一次性试拍

仅在你本人新开的专用 A100 运行时使用。先在本地确认范围和费用。此笔记本不会自动申请显卡。
把随附的 studio.pyz 放到 MyDrive/H3_Studio_Sessions，将独立任务目录完整复制到它的 outbox。
模型仓只读。缺少依赖时退出，绝不自动下载模型或购买算力。首次执行会从官方仓库安装锁定版本的 ComfyUI 及其 Python 依赖到临时虚拟环境。
运行时间限制只控制本脚本，不能替代 Colab 实际计费。运行完检查回执并断开运行时。""",
            "markdown",
        ),
        _cell("""import time, re
from pathlib import Path
started = time.time()
# 从本地 packet 的输出复制。空值不执行。
TICKET = ""
PACKET_SHA256 = ""
CONSENT = ""   # 核实预算后改为 RUN THIS BATCH
CACHE = Path("/content/drive/MyDrive/H3_Drama_Studio/00_models_cache")
SESSION_ROOT = Path("/content/drive/MyDrive/H3_Studio_Sessions")
if not (CONSENT=="RUN THIS BATCH" and re.fullmatch(r"b[0-9a-f]{20}", TICKET) and re.fullmatch(r"[0-9a-f]{64}", PACKET_SHA256)):
    raise RuntimeError("未确认具体任务。当前运行时如已开启请及时断开")"""),
        _cell(
            '''import hashlib, sys
from google.colab import drive
def stage_engine():
    if CONSENT != "RUN THIS BATCH":
        raise RuntimeError("未授权")
    drive.mount("/content/drive")
    p = SESSION_ROOT / "studio.pyz"
    binary = p.read_bytes()
    if hashlib.sha256(binary).hexdigest() != "'''
            + engine_hash
            + """":
        raise RuntimeError("运行包版本不符")
    if "h3studio" in sys.modules:
        raise RuntimeError("本笔记本每个新运行时仅执行一次")
    local_engine = Path("/content") / (TICKET+".pyz")
    with local_engine.open("xb") as f:
        f.write(binary)
    sys.path.insert(0, str(local_engine))
    from h3studio.worker import run_authorized
    return run_authorized(SESSION_ROOT/"outbox"/TICKET, PACKET_SHA256, CACHE, SESSION_ROOT/"inbox", started, consent=CONSENT)
try:
    print(stage_engine())
finally:
    print("请核对 inbox 内回执，及时断开并删除本次运行时。断线时先回收已有结果，勿重发。")"""
        ),
        _cell(
            """## 回收与结束

在本地使用 receive 读取 inbox 里对应批次的完整目录。若回执状态不明先核对日志。仅在确认写入完成后结束这个专用运行时。""",
            "markdown",
        ),
        _cell("""# 手动单独执行。默认关闭，避免误删其他工作。
RELEASE_MY_DEDICATED_VM = False
if RELEASE_MY_DEDICATED_VM:
    from google.colab import runtime
    runtime.unassign()"""),
    ]
    return {
        "cells": cells,
        "metadata": {
            "kernelspec": {"name": "python3", "display_name": "Python 3"},
            "language_info": {"name": "python"},
            "colab": {"provenance": [], "private_outputs": True},
        },
        "nbformat": 4,
        "nbformat_minor": 4,
    }


def kit(dest: Path):
    require(not dest.exists(), "EXISTS", "请选择空闲的打包目录")
    dest.mkdir(parents=True)
    engine = dest / "studio.pyz"
    sha = archive(engine, module_blobs())
    save(dest / "H3_Studio.ipynb", notebook(sha))
    return {"runtime_file": str(engine), "sha256": sha, "notebook": str(dest / "H3_Studio.ipynb")}
