r"""
Local Windows controller for H3 Drama Studio (v3.0 Hardened & On-Demand Profile Sync).
- Enforces HTTPS-only tunnel transport (prevents plaintext token leaks)
- Supports fast on-demand model profiles (`quick`, `casting`, `drama`, `drama_full`)
- Supports `clear-session` to wipe expired Bearer tokens cleanly
- Downloads ONLY ~100 KB QC previews or final approved videos to <STUDIO_ROOT>\
"""
import argparse
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True

REPO_ROOT = Path(__file__).resolve().parent.parent


def _resolve_studio_root() -> Path:
    if os.environ.get("H3_STUDIO_ROOT"):
        return Path(os.environ["H3_STUDIO_ROOT"])
    cfg_path = REPO_ROOT / "config.json"
    if cfg_path.exists():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            sr = cfg.get("studio_root")
            if sr:
                p = Path(sr)
                return p if p.is_absolute() else (REPO_ROOT / p).resolve()
        except Exception:
            pass
    return REPO_ROOT / "workspace"


STUDIO_ROOT = _resolve_studio_root()
STATE_FILE = REPO_ROOT / ".session_state.json"


def load_state() -> dict:
    if not STATE_FILE.exists():
        raise SystemExit(f"No active Colab session state at {STATE_FILE}")
    st = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    url = st.get("tunnel_url", "")
    if not (url.startswith("https://") or url.startswith("http://127.0.0.1")):
        raise SystemExit("Refusing to send Bearer token over non-HTTPS remote URL!")
    return st


def save_state(tunnel_url: str, auth_token: str):
    url = tunnel_url.strip().rstrip("/")
    if not (url.startswith("https://") or url.startswith("http://127.0.0.1")):
        raise SystemExit("Security error: tunnel_url must use https://")
    STATE_FILE.write_text(
        json.dumps({"tunnel_url": url, "auth_token": auth_token.strip(), "updated": time.time()}, indent=2),
        encoding="utf-8",
    )


def clear_state():
    if STATE_FILE.exists():
        STATE_FILE.unlink()
        print("Cleared expired session token.")
    else:
        print("No session state to clear.")


def api_request(method: str, path: str, payload: dict | None = None, timeout: int = 120):
    st = load_state()
    url = f"{st['tunnel_url']}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Authorization": f"Bearer {st['auth_token']}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def download_file(drive_rel: str, local_dest: Path):
    st = load_state()
    q = urllib.parse.urlencode({"drive_rel": drive_rel})
    url = f"{st['tunnel_url']}/download?{q}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {st['auth_token']}"})
    local_dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=300) as r, open(local_dest, "wb") as f:
        total = 0
        while True:
            chunk = r.read(1024 * 512)
            if not chunk:
                break
            f.write(chunk)
            total += len(chunk)
    print(json.dumps({"downloaded": str(local_dest), "size_mb": round(total / (1024**2), 2)}, ensure_ascii=False))


def wait_task(task_id: str, poll_sec: int = 5):
    while True:
        res = api_request("GET", f"/tasks/{task_id}")
        status = res.get("status")
        print(json.dumps({"task_id": task_id, "status": status, "current": res.get("current")}, ensure_ascii=False), flush=True)
        if status in ("done", "error"):
            print(json.dumps(res, ensure_ascii=False, indent=2), flush=True)
            if status == "error":
                sys.exit(1)
            return res
        time.sleep(poll_sec)


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest="cmd", required=True)

    s_set = sub.add_parser("set-session")
    s_set.add_argument("--url", required=True)
    s_set.add_argument("--token", required=True)

    sub.add_parser("clear-session")
    sub.add_parser("health")

    s_info = sub.add_parser("node-info")
    s_info.add_argument("node_name")

    s_log = sub.add_parser("comfy-log")
    s_log.add_argument("--tail", type=int, default=80)

    s_sync = sub.add_parser("sync-models")
    s_sync.add_argument("keys", nargs="+")

    s_prof = sub.add_parser("sync-profile")
    s_prof.add_argument("profile", choices=["quick", "quick_upscale", "casting", "drama", "drama_full"])

    s_run = sub.add_parser("run-graph")
    s_run.add_argument("--graph-file", required=True)
    s_run.add_argument("--archive-dir", default="02_quick_videos")
    s_run.add_argument("--basename", default=None)
    s_run.add_argument("--last-frame", action="store_true")
    s_run.add_argument("--preview-webp", action="store_true")
    s_run.add_argument("--qc-sheet", action="store_true")

    s_dl = sub.add_parser("download")
    s_dl.add_argument("--drive-rel", required=True)
    s_dl.add_argument("--dest", required=True)

    s_d2c = sub.add_parser("drive-to-comfy")
    s_d2c.add_argument("--drive-rel", required=True)
    s_d2c.add_argument("--name", default=None)

    s_free = sub.add_parser("free-ssd")
    s_free.add_argument("--subdir", required=True)
    s_free.add_argument("--filename", required=True)

    args = p.parse_args()
    if args.cmd == "set-session":
        save_state(args.url, args.token)
        print("Session saved securely.")
    elif args.cmd == "clear-session":
        clear_state()
    elif args.cmd == "health":
        print(json.dumps(api_request("GET", "/health"), ensure_ascii=False, indent=2))
    elif args.cmd == "node-info":
        print(json.dumps(api_request("GET", f"/comfy/object_info/{urllib.parse.quote(args.node_name)}"), ensure_ascii=False, indent=2))
    elif args.cmd == "comfy-log":
        print(api_request("GET", f"/comfy/log?tail={args.tail}")["log"])
    elif args.cmd == "sync-models":
        tid = api_request("POST", "/models/sync", {"keys": args.keys, "hot_copy": True})["task_id"]
        wait_task(tid, poll_sec=6)
    elif args.cmd == "sync-profile":
        tid = api_request("POST", "/models/sync", {"profile": args.profile, "hot_copy": True})["task_id"]
        wait_task(tid, poll_sec=6)
    elif args.cmd == "run-graph":
        graph = json.loads(Path(args.graph_file).read_text(encoding="utf-8"))
        tid = api_request("POST", "/comfy/run_graph", {
            "prompt_graph": graph,
            "archive_rel_dir": args.archive_dir,
            "output_basename": args.basename,
            "extract_last_frame": args.last_frame,
            "make_preview_webp": args.preview_webp,
            "make_qc_sheet": args.qc_sheet,
        })["task_id"]
        wait_task(tid, poll_sec=5)
    elif args.cmd == "download":
        download_file(args.drive_rel, Path(args.dest))
    elif args.cmd == "drive-to-comfy":
        q = {"drive_rel": args.drive_rel}
        if args.name:
            q["target_name"] = args.name
        qs = urllib.parse.urlencode(q)
        print(json.dumps(api_request("POST", f"/comfy/upload_from_drive?{qs}"), ensure_ascii=False, indent=2))
    elif args.cmd == "free-ssd":
        qs = urllib.parse.urlencode({"subdir": args.subdir, "filename": args.filename})
        print(json.dumps(api_request("POST", f"/runtime/free_ssd_model?{qs}"), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
