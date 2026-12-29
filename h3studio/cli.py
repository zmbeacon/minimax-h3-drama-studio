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
    p.add_argument(
        "--task",
        choices=["plan", "qc", "simulate", "edit", "packet", "layers", "scan", "kite", "reframe"],
        default="edit",
    )
    p.add_argument("--stems", action="store_true", help="edit 任务额外检查 FLAC 和分轨滤镜")
    for name, help in (
        ("scan", "分析本地视频切点和静音，保留原文件"),
        ("import-video", "按帧切分本地影片到独立的 local 工程"),
    ):
        p = op(name, help, project=name == "import-video")
        p.add_argument("source", type=Path)
        p.add_argument("--threshold", type=float, default=15)
        p.add_argument("--min-frames", type=int, default=15)
        p.add_argument(
            "--cuts", type=_ids, help="人工切点，24 fps 帧号，逗号分隔。用 none 取消自动切点。"
        )
        if name == "import-video":
            p.add_argument("--rights", required=True)
            p.add_argument("--title")
            p.add_argument("--approve", help="可选，指定 scan 输出的完整确认码")
    p = op("models", "查看锁定清单或只读核对缓存。默认全部，--project 只看待执行计划", False)
    p.add_argument("--project", type=Path)
    p.add_argument("--cache", type=Path)
    p.add_argument("--verify", action="store_true", help="逐字节校验，可能需要较长时间")
    scope(p)
    p = op("preflight", "只读估算下一批权重搬运、临时盘、准备时间与可用 CU，不会预约或联网")
    scope(p)
    p.add_argument("--cache", type=Path, help="已授权的本机只读模型仓")
    p.add_argument("--verify", action="store_true")
    p.add_argument("--read-mib-s", type=float, help="持续有效搬运速度 MiB/s")
    p.add_argument("--setup-s", type=float, default=120, help="模型传输之外的准备秒数")
    p.add_argument("--free-gib", type=float, help="装好软件后的临时盘剩余 GiB")
    p.add_argument("--cu-per-hour", type=float, help="手工提供的费率，单位 CU 每小时")
    p.add_argument("--available-cu", type=float, help="手工提供的本次可用 CU")
    p = op("new", "新建空白或示例工程")
    src = p.add_mutually_exclusive_group(required=True)
    src.add_argument("--demo", action="store_true")
    src.add_argument("--minute", action="store_true", help="《留一分钟》人物走位示例")
    src.add_argument("--kite", action="store_true", help="《风停以后》本机生成多图层、音效和双语字幕")
    src.add_argument("--idea")
    src.add_argument("--story", type=Path, help="UTF-8 story draft")
    src.add_argument("--screenplay", type=Path, help="Fountain 子集或中文剧本")
    p.add_argument(
        "--resolution", choices=["720p", "1080p"], help="本地成片目标尺寸，图层工程预演也使用此尺寸"
    )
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
    p = op("handoff", "导出独立后期包，含干净画面、分轨、全部字幕、切点和可选 OTIO")
    p.add_argument("cut")
    p.add_argument("archive", type=Path)
    p.add_argument("--otio", action="store_true")
    p = op("notes", "登记审片意见，仅记录，不调度")
    p.add_argument("file", type=Path)
    p = op("reframe", "从无压字剪辑另存新画幅，按镜移动裁切窗口并保留原始音频流")
    p.add_argument("cut")
    p.add_argument("destination", type=Path)
    p.add_argument("--aspect", choices=["landscape", "portrait", "square"], required=True)
    p.add_argument("--resolution", choices=["720p", "1080p"], default="720p")
    p.add_argument("--fit", choices=["blur", "pad", "cover"], default="blur")
    p.add_argument("--focus", type=Path, help="cover 模式镜号到 [相对帧,x,y] 列表的 JSON")
    p.add_argument("--subtitle-lang")
    p.add_argument("--sidecar-only", action="store_true")
    p = op("feedback", "预览审片页的字幕建议，仅用完整确认码应用，不执行文字意见")
    p.add_argument("file", type=Path)
    p.add_argument("--apply", metavar="DIGEST")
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
    p = op("compose", "只合成 layers 图层镜头，在 local 轨道保留候选")
    scope(p, auto=False)
    p = op("preview", "一键 CPU 分镜、配音、剪辑、质检和审片。不会连接外部服务")
    examples = p.add_mutually_exclusive_group()
    examples.add_argument("--demo", action="store_true", help="新建并预演横屏《末班渡轮》")
    examples.add_argument("--minute", action="store_true", help="新建并预演竖屏《留一分钟》")
    examples.add_argument("--kite", action="store_true", help="新建并预演横屏《风停以后》")
    p.add_argument("--resolution", choices=["720p", "1080p"], help="新建 --kite 的图层尺寸，默认 720p")
    p.add_argument("--voices", choices=["auto", "guide", "system"], default="auto")
    p.add_argument("--fresh", action="store_true", help="即使成片完全匹配也新增剪辑版本")
    p.add_argument("--stems", action="store_true", help="同时导出独立 FLAC 分轨")
    p.add_argument("--subtitle-lang", default="original", help="选择主字幕轨，默认原文")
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
    p = op("edit", "合成新剪辑、SRT、WebVTT 和技术检查报告", backend=True)
    p.add_argument("--stems", action="store_true", help="同时导出独立 FLAC 分轨")
    p.add_argument("--subtitle-lang", default="original", help="选择主字幕轨，默认原文")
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
    p = op("inspect-return", "只读核对回传目录、提交编号和文件，不结算或重发")
    p.add_argument("ticket")
    p.add_argument("folder", type=Path)
    p = op("resume-loop", "仅继续本项目的本机模拟回环，拒绝真实批次或不确定的提交")
    p.add_argument("ticket")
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
    if act in ("import-video", "scan"):
        from .recut import analyze, import_video

        options = {
            "threshold": args.threshold,
            "min_frames": args.min_frames,
            "manual": []
            if args.cuts == ["none"]
            else [int(v) for v in args.cuts]
            if args.cuts
            else None,
        }
        if act == "scan":
            return analyze(args.source, **options)
        return import_video(
            args.project,
            args.source,
            rights=args.rights,
            title=args.title,
            approval=args.approve,
            progress=_progress,
            **options,
        )
    if act == "schema":
        if args.out:
            save(args.out, FILM)
            return {"file": str(args.out)}
        return {"schema": FILM}
    if act == "doctor":
        require(not args.stems or args.task == "edit", "TASK", "--stems 用于 doctor --task edit")
        result = capabilities(args.task, stems=args.stems)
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
    if act == "preview":
        require(0 <= args.cache_mib <= 1048576, "CACHE_BUDGET", "缓存限额超出范围")
        if args.kite or args.demo or args.minute:
            require(
                args.subtitle_lang == "original" or args.kite and args.subtitle_lang == "en",
                "LANGUAGE",
                "内置图层样例有 original 和 en 字幕，其他样例仅有 original",
            )
            if args.otio:
                from .timeline import require_otio

                require_otio()
        if args.stems:
            tools = capabilities("edit", stems=True, burn=False, duck=False)
            require(tools["ok"], "TOOL_MISSING", f"预演分轨缺少 {tools['missing']}")
    if act in ("new", "preview") and args.kite:
        from .kite import create_kite

        f = create_kite(root, progress=_progress, resolution=args.resolution or "720p")
        if act == "new":
            return {
                **f.summary(),
                "file": str(f.root / "film.json"),
                "needs_story_review": True,
                "gpu_seconds": 0,
            }
        with Ledger(f) as db:
            return preview(db, args)
    if act == "preview":
        require(
            not args.resolution,
            "RESOLUTION",
            "已有项目使用 film.json 里的 resolution，只有新建 --kite 能从这里指定尺寸",
        )
    if act == "new":
        if args.demo:
            data = demo()
        elif args.minute:
            data = minute()
        elif args.screenplay:
            from .screenplay import import_script

            data = import_script(
                args.screenplay.read_text("utf-8-sig"), title=args.title, aspect=args.aspect
            )
        elif args.manifest:
            data = read_json(args.manifest)
        else:
            idea = args.story.read_text("utf-8-sig") if args.story else args.idea
            data = draft(idea, args.title, args.seconds, args.aspect)
        if args.resolution:
            data["resolution"] = args.resolution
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
        if act == "preflight":
            from .preflight import preflight

            real = Planner(db, "h3")
            if args.next_batch is None and not any(_kwargs(args).values()):
                args.next_batch = "*"
            scenario, _ = _plan(real, args)
            return preflight(
                scenario,
                cache=args.cache,
                verify=args.verify,
                read_mib_s=args.read_mib_s,
                setup_s=args.setup_s,
                free_gib=args.free_gib,
                cu_per_hour=args.cu_per_hour,
                available_cu=args.available_cu,
            )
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
        if act == "reframe":
            from .reframe import reframe

            return reframe(
                db,
                args.cut,
                args.destination,
                aspect=args.aspect,
                resolution=args.resolution,
                fit=args.fit,
                focus=read_json(args.focus) if args.focus else None,
                language=args.subtitle_lang,
                burn=not args.sidecar_only,
            )
        if act == "handoff":
            from .handoff import handoff

            return handoff(db, args.cut, args.archive, otio=args.otio)
        if act == "feedback":
            from .board import feedback

            return feedback(db, args.file, args.apply)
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
        if act == "compose":
            require(not args.casting, "SCOPE", "图层合成只接受具体镜头")
            units = (
                args.only
                or args.redo
                or [k for k in f.scope(args.chapter) if f.shots[k]["mode"] == "layers"]
            )
            require(
                units and all(k in f.shots and f.shots[k]["mode"] == "layers" for k in units),
                "LAYER_MODE",
                "请指定使用 layers 模式的镜头",
            )
            return local_run(
                db,
                Planner(db, "local").plan(**{"redo" if args.redo else "only": units}),
                progress=_progress,
            )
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
                stems=args.stems,
                subtitle_lang=args.subtitle_lang,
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
        if act == "inspect-return":
            from .recovery import inspect_return

            return inspect_return(db, args.ticket, args.folder)
        if act == "resume-loop":
            from .recovery import resume_loop

            return resume_loop(db, args.ticket)
        if act == "lost":
            db.abandon(args.task, args.reason)
            return {"state": "LOST", "task": args.task}
        if act == "snapshot":
            return snapshot(db, args.archive)
        raise StudioError("COMMAND", act)


def preview(db, args):
    from .board import review_page
    from .captions import check_language

    check_language(db.film, args.subtitle_lang)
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
                stems=args.stems,
                subtitle_lang=args.subtitle_lang,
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
