"""Stable machine interface for agents. stdout is always JSON, progress goes to stderr."""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import zipfile
from pathlib import Path

from . import __version__
from .conform import DEFAULT_MIB
from .contract import FILM
from .distribute import kit
from .draft import create, demo, draft, minute, storyboard
from .edit import REVIEW, deliver, edit
from .engine import ingest, local_run, media_for_cut
from .exchange import loopback, packet_for, receive
from .film import Film
from .h3 import graph
from .ledger import Ledger
from .media import available_font, capabilities, check_asset
from .plan import BACKENDS, Planner
from .project import restore, revise, snapshot
from .speech import write_alignment
from .util import StudioError, read_json, require, save


def _ids(text):
    parts = [p.strip() for p in text.split(",")]
    if not all(parts):
        raise argparse.ArgumentTypeError("请使用逗号分隔的不重复编号")
    return parts


class AgentParser(argparse.ArgumentParser):
    def __init__(self, *args, **opts):
        super().__init__(*args, allow_abbrev=False, **opts)

    def error(self, message):
        raise StudioError("ARGUMENT", message, usage=self.format_usage().strip())


def parser():
    cli = AgentParser(prog="studio", description="H3 Drama Studio · 离线优先的短剧制作台")
    cli.add_argument("--version", action="version", version=__version__)
    sub = cli.add_subparsers(dest="action", required=True)

    def op(action, help, project=True, backend=False):
        p = sub.add_parser(action, help=help, description=help)
        if project:
            p.add_argument("project", type=Path, help="project folder, containing film.json")
        if backend:
            p.add_argument("--backend", choices=BACKENDS, default="sim")
        return p

    def cache(p):
        group = p.add_mutually_exclusive_group()
        group.add_argument(
            "--cache-mib",
            type=int,
            default=DEFAULT_MIB,
            help="可复用中间片段缓存上限，单位 MiB，默认 4096",
        )
        group.add_argument(
            "--no-cache", dest="cache_mib", action="store_const", const=0, help="不读取或写入剪辑缓存"
        )

    def scope(p, auto=True):
        variants = p.add_mutually_exclusive_group()
        variants.add_argument("--only", type=_ids, help="only listed units, reuse valid takes")
        variants.add_argument("--redo", type=_ids, help="new candidates for exactly the listed units")
        variants.add_argument("--casting", action="store_true", help="design assets only")
        variants.add_argument("--chapter", help="chapter ID")
        if auto:
            variants.add_argument(
                "--next",
                dest="next_batch",
                nargs="?",
                const="*",
                metavar="CHAPTER",
                help="按当前预算选择下一批。可指定章号，禁止自动重拍或授权后续批次",
            )

    p = op("doctor", "检查本机指定任务的必需能力，永不安装软件", False)
    p.add_argument("--task", choices=["plan", "qc", "simulate", "edit", "packet"], default="edit")
    p = op("models", "查看锁定清单或只读核对缓存。默认全部，--project 只看待执行计划", False)
    p.add_argument("--project", type=Path)
    p.add_argument("--cache", type=Path)
    p.add_argument("--verify", action="store_true", help="逐字节校验，可能需要较长时间")
    scope(p)
    p = op("new", "新建空白或示例工程")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--demo", action="store_true")
    src.add_argument("--minute", action="store_true", help="《留一分钟》人物走位示例")
    src.add_argument("--idea")
    src.add_argument("--story", type=Path, help="UTF-8 story draft")
    src.add_argument("--manifest", type=Path, help="validated schema 2 JSON, no automatic asset copy")
    p.add_argument("--title")
    p.add_argument("--seconds", type=int, default=6)
    p.add_argument("--aspect", choices=["landscape", "portrait", "square"], default="landscape")
    p = op("schema", "获取可用于编辑器的工程规范", False)
    p.add_argument("--out", type=Path)
    p = op("check", "验证剧本、站位、依赖和选定的本机素材")
    p.add_argument("--media", action="store_true")
    p = op("board", "返回分镜表或生成本地互动审片页", backend=True)
    p.add_argument("--html", action="store_true")
    p = op("screening", "制作可单独解压审阅的精简副本，不含候选和制作账本", backend=True)
    p.add_argument("archive", type=Path)
    p = op("notes", "登记审片意见，仅记录，不调度")
    p.add_argument("file", type=Path)
    p = op("revise", "以版本校验值保护剧本修改或回到历史剧本")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--manifest", type=Path)
    src.add_argument("--revision")
    p.add_argument("--base", required=True, help="current film revision")
    p = op("plan", "预览任务列表、模型、依赖、费用与确认码", backend=True)
    scope(p)
    p.add_argument("--graphs", action="store_true")
    op("status", "列出镜头状态和用量", backend=True)
    p = op("health", "集中核查素材、未结算任务、可恢复旧镜、缓存和当前导出", backend=True)
    p.add_argument("--deep", action="store_true", help="同时解码登记输入，检查剪辑环境")
    op("report", "核算已选用和已验收的净片长、额外尝试及估算用量", backend=True)
    p = op("history", "查看最近操作和结算")
    p.add_argument("--limit", type=int, default=50)
    p = op("simulate", "CPU 动态预演。不会连接显卡或外部服务")
    scope(p, auto=False)
    p = op("preview", "一键 CPU 分镜、配音、剪辑、质检和审片。不会连接外部服务")
    examples = p.add_mutually_exclusive_group()
    examples.add_argument("--demo", action="store_true", help="新建并预演横屏《末班渡轮》")
    examples.add_argument("--minute", action="store_true", help="新建并预演竖屏《留一分钟》")
    p.add_argument("--voices", choices=["auto", "guide", "system"], default="auto")
    p.add_argument("--fresh", action="store_true", help="即使成片完全匹配也新增剪辑版本")
    cache(p)
    p.add_argument("--sidecar-only", action="store_true")
    p.add_argument("--otio", action="store_true")
    p = op("ingest", "导入对应镜号的本地 MP4 或 PNG 到独立 local 轨道")
    p.add_argument("unit")
    p.add_argument("file", type=Path)
    p.add_argument("--redo", action="store_true")
    p = op("choose", "选用或切回一条匹配的候选镜头", backend=True)
    p.add_argument("take")
    p.add_argument("--reason", default="editor choice")
    p = op("adopt", "成组选镜。默认预览影响，传入 --apply 完整确认码才落盘", backend=True)
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("--takes", type=_ids, help="逗号分隔的候选 ID")
    source.add_argument("--ticket", help="采用一个拍摄批次中的所有候选")
    source.add_argument("--undo", type=int, help="撤销一组成组选镜事件")
    p.add_argument("--apply", metavar="DIGEST")
    p.add_argument("--reason", default="editor choice")
    p = op("align", "使用已配置的本地 Qwen ASR 与时间对齐模型复核原生对白", backend=True)
    p.add_argument("unit")
    p = op("edit", "合成新剪辑、SRT 和技术检查报告", backend=True)
    p.add_argument("--chapter")
    p.add_argument("--voices", choices=["guide", "system"], default="guide", help="simulation only")
    p.add_argument("--reuse", action="store_true", help="允许返回已复核的相同成片，不重复混音或编码")
    cache(p)
    p.add_argument("--sidecar-only", action="store_true")
    p.add_argument("--otio", action="store_true")
    p = op("deliver", "用户看过成片并逐项确认后生成独立交付副本")
    p.add_argument("cut")
    p.add_argument("--reviewer", required=True)
    p.add_argument("--checks", type=_ids, required=True, help=", ".join(REVIEW))
    p.add_argument("--video-sha", required=True)
    p = op("packet", "按已确认的计划制作离线数据包。永远不会启动远程任务")
    scope(p)
    p.add_argument("--backend", choices=["loop", "h3"], required=True)
    p.add_argument("--approve", required=True)
    p = op("loop", "在本地模拟发包、执行、回传与结算")
    scope(p)
    p = op("receive", "按任务记录接收回执。可多次运行")
    p.add_argument("ticket")
    p.add_argument("folder", type=Path)
    p = op("lost", "经人工核对仍无回执，将单项任务记为失联并计入成本")
    p.add_argument("task")
    p.add_argument("--reason", required=True)
    p = op("kit", "在新目录生成带校验的 Colab 试拍包和本地运行包", False)
    p.add_argument("destination", type=Path)
    p = op("snapshot", "创建工程外的可迁移快照")
    p.add_argument("archive", type=Path)
    p = op("restore", "核验并恢复到全新文件夹", False)
    p.add_argument("archive", type=Path)
    p.add_argument("destination", type=Path)
    p.add_argument("--sha256", required=True)
    return cli


def _kwargs(args):
    return {k: getattr(args, k) for k in ("only", "redo", "chapter", "casting")}


def _plan(planner, args):
    if getattr(args, "next_batch", None) is not None:
        from .batches import next_batch

        return next_batch(planner, None if args.next_batch == "*" else args.next_batch)
    return planner.plan(**_kwargs(args)), None


def _progress(current, total, key):
    print(f"[{current}/{total}] {key}", file=sys.stderr, flush=True)


def dispatch(args):
    act = args.action
    if act == "schema":
        if args.out:
            save(args.out, FILM)
            return {"file": str(args.out)}
        return {"schema": FILM}
    if act == "doctor":
        result = capabilities(args.task)
        result["task"] = args.task
        if args.task != "plan":
            result["cjk_font"] = available_font()
        return result
    if act == "kit":
        return kit(args.destination)
    if act == "models":
        from .h3 import WEIGHTS
        from .worker import cache_report

        models = WEIGHTS
        if args.project:
            with Ledger(Film.load(args.project)) as db:
                models = _plan(Planner(db, "h3"), args)[0]["models"]
        else:
            require(
                args.next_batch is None and not any(_kwargs(args).values()),
                "SCOPE",
                "指定镜头范围时需要 --project",
            )
        return cache_report(models, args.cache, verify=args.verify)
    if act == "restore":
        return restore(args.archive, args.sha256, args.destination)
    root = args.project
    if act == "new":
        if args.demo:
            data = demo()
        elif args.minute:
            data = minute()
        elif args.manifest:
            data = read_json(args.manifest)
        else:
            idea = args.story.read_text("utf-8-sig") if args.story else args.idea
            data = draft(idea, args.title, args.seconds, args.aspect)
        f = create(root, data)
        return {**f.summary(), "file": str(f.root / "film.json"), "needs_story_review": True}
    if act == "preview" and (args.demo or args.minute):
        create(root, minute() if args.minute else demo())
    f = Film.load(root)
    if act == "check":
        assets = f.inventory()
        if args.media:
            for k in assets:
                assets[k]["info"] = check_asset(f.media(k), f.assets[k]["kind"])
        return {**f.summary(), "files": assets, "to_design": f.generated, "policy": f.policy}
    if act == "board" and not args.html:
        return {"markdown": storyboard(f)}
    with Ledger(f) as db:
        backend = getattr(args, "backend", "sim")
        planner = Planner(db, backend)
        if act == "status":
            return {**f.summary(), **planner.status()}
        if act == "health":
            from .health import health

            return health(db, backend, deep=args.deep)
        if act == "report":
            from .metrics import report

            return report(db, backend)
        if act == "history":
            require(1 <= args.limit <= 5000, "LIMIT", "历史条数上限 5000")
            return {"events": db.log(args.limit)}
        if act == "revise":
            data = read_json(args.manifest) if args.manifest else db.revision(args.revision)
            return revise(db, data, args.base)
        if act == "notes":
            from .board import notes

            return notes(db, args.file)
        if act == "screening":
            from .board import screening

            return screening(db, backend, args.archive)
        if act == "board":
            from .board import review_page

            return review_page(db, backend)
        if act == "plan":
            p, batch = _plan(planner, args)
            if batch is not None:
                p = {**p, "batch": batch}
            return {**p, "graphs": {j["id"]: graph(j) for j in p["jobs"]}} if args.graphs else p
        if act == "simulate":
            return local_run(db, planner.plan(**_kwargs(args)), progress=_progress)
        if act == "preview":
            return preview(db, args)
        if act == "ingest":
            return ingest(db, args.unit, args.file, redo=args.redo)
        if act == "choose":
            return planner.choose(args.take, args.reason)
        if act == "adopt":
            from .selection import adopt

            return adopt(
                db,
                backend,
                takes=args.takes,
                ticket=args.ticket,
                undo=args.undo,
                apply=args.apply,
                reason=args.reason,
            )
        if act == "align":
            require(
                backend in ("h3", "local") and args.unit in f.shots, "MODE", "需要正式输入的原生对白镜"
            )
            row = media_for_cut(db, backend, [args.unit])[args.unit]
            return write_alignment(f, args.unit, row)
        if act == "edit":
            return edit(
                db,
                backend,
                chapter=args.chapter,
                voices=args.voices,
                burn=not args.sidecar_only,
                otio=args.otio,
                cache_mib=args.cache_mib,
                reuse=args.reuse,
                progress=_progress,
            )
        if act == "deliver":
            return deliver(
                db, args.cut, reviewer=args.reviewer, checks=args.checks, video_sha=args.video_sha
            )
        if act == "packet":
            plan, _ = _plan(planner, args)
            return packet_for(db, plan, args.approve)
        if act == "loop":
            plan, _ = _plan(Planner(db, "loop"), args)
            if not plan["jobs"]:
                return {"backend": "loop", "skipped": plan["skipped"], "submitted": 0}
            p = packet_for(db, plan, plan["approval"])
            r = loopback(db, p)
            return {
                **receive(db, p["ticket"], r["return_folder"]),
                "backend": "loop",
                "submitted": len(plan["jobs"]),
            }
        if act == "receive":
            return receive(db, args.ticket, args.folder)
        if act == "lost":
            db.abandon(args.task, args.reason)
            return {"state": "LOST", "task": args.task}
        if act == "snapshot":
            return snapshot(db, args.archive)
        raise StudioError("COMMAND", act)


def preview(db, args):
    from .board import review_page

    try:
        plan = Planner(db, "sim").plan()
    except StudioError as exc:
        if exc.code != "CHOOSE_AVAILABLE":
            raise
        ticket = db.task(exc.details["take"])["ticket"]
        return _selection_needed(db, ticket, [], review_page(db, "sim")["file"])
    run = local_run(db, plan, progress=_progress)
    if any(not r["selected"] for r in run["rendered"]):
        return _selection_needed(db, run["ticket"], run["rendered"], review_page(db, "sim")["file"])
    voices = "system" if args.voices == "auto" else args.voices
    burn = not args.sidecar_only
    notices = []
    while True:
        try:
            r = edit(
                db,
                "sim",
                voices=voices,
                burn=burn,
                otio=args.otio,
                progress=_progress,
                cache_mib=args.cache_mib,
                reuse=not args.fresh,
            )
            break
        except StudioError as exc:
            if exc.code == "NO_SYSTEM_VOICE" and args.voices == "auto" and voices == "system":
                voices = "guide"
                notices.append("本机系统语音不可用，未合成对白。" + str(exc))
            elif exc.code == "FONT" and burn:
                burn = False
                notices.append("缺少可验证的中文字体，已改用独立字幕。")
            else:
                raise
    page = review_page(db, "sim")
    folder = db.root / r["folder"]
    return {
        **db.film.summary(),
        "ok": r["ok"],
        "backend": "sim",
        "state": r["state"],
        "cut": r["id"],
        "technical": r["technical"],
        "issues": r["issues"],
        "cache": r["cache"],
        "reused_export": r["reused_export"],
        "generated": len(run["rendered"]),
        "reused": len(run["skipped"]),
        "video": r["video"],
        "board": page["file"],
        "notices": notices,
        "files": {name: str(folder / name) for name in r["files"]},
        "gpu_seconds": 0,
    }


def _selection_needed(db, ticket, rendered, page):
    from .health import health
    from .selection import propose

    response = {
        "ok": False,
        "code": "NEEDS_SELECTION",
        "state": "HOLD",
        "backend": "sim",
        "ticket": ticket,
        "generated": len(rendered),
        "board": page,
        "gpu_seconds": 0,
        "message": "匹配的新候选已保留，先审片并明确选用，再继续预演。",
        "applied": False,
    }
    try:
        response["proposal"] = propose(db, "sim", ticket=ticket)
    except StudioError as ex:
        response["selection_issue"] = ex.as_dict()
        response["health"] = health(db, "sim")
    return response


def main(argv=None):
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    try:
        args = parser().parse_args(argv)
        out = dispatch(args)
    except StudioError as e:
        out = e.as_dict()
    except (OSError, sqlite3.Error, ValueError, KeyError, TypeError, zipfile.BadZipFile) as e:
        out = {"ok": False, "code": "INPUT_OR_IO", "message": str(e)}
    except KeyboardInterrupt:
        out = {"ok": False, "code": "INTERRUPTED", "message": "操作已中断。先查 status 再恢复"}
    out = {"ok": True, "engine": __version__, **out}
    print(json.dumps(out, ensure_ascii=False, indent=2, allow_nan=False))
    return 0 if out["ok"] else 1
