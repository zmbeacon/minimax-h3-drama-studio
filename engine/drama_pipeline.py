r"""
Reusable, Production-Grade AI Short Drama & Long-Film Pipeline v3.0 (MiniMax H3 + Colab A100 + Google Drive).
Upgrades:
  1. Stronger Prompt Hygiene: strips ghost-speech cues ("mouthing/whispering/reciting") in sfx_only shots,
     auto-enforces uninterrupted single takes, and warns if narration exceeds 26 Chinese chars per 5.8s shot.
  2. Official 2-stage 3D Latent Upscaler support (episode-level or per-shot `upscale_factor: 1.5`).
  3. Standard 6-Folder Cloud Project Taxonomy (01_script_and_bible / 02_character_and_scene_assets /
     03_shots_raw / 04_qc_and_rejected / 05_audio_vo_bgm / 06_final_exports) with legacy compatibility.
  4. Automatic Audio+Visual QC Telemetry printout + ~100 KB 3x2 contact sheet per shot.
  5. Full per-shot cinema transition grammar (`transition_out`, `transition_sec`, `vo_lead_sec`) sent to cloud assemble_v2.
  6. Zero Local Clutter: auto-cleans local fallback temp dirs (`TemporaryDirectory`) & optional `--clean-local-qc`.
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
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
TOOLS_DIR = Path(__file__).resolve().parent
STATE_FILE = REPO_ROOT / ".session_state.json"

sys.path.insert(0, str(TOOLS_DIR))
from h3_workflow_builder import build_fl2va_workflow, build_ref2va_workflow, build_h3_image_workflow


# ==============================================================================
# 1. PROMPT HYGIENE & ANTI-INTERFERENCE FILTER
# ==============================================================================
NOISY_PATTERNS = [
    r"(?i)\b(masterpiece|best quality|ultra detailed|8k uhd|absurdres|trending on artstation|award winning)\b,?\s*",
    r"(?i)^(shot\s*\d+|镜头\s*\d+|scene\s*\d+)[:：\.\-\s]*",
    r"[#*`>]+",
]

GHOST_SPEECH_CUES = [
    r"(?i)\b(mouthing|silently reciting|whispering|muttering|speaking softly|talking to (himself|herself|themselves))\b,?\s*",
]


def sanitize_prompt(
    raw: str,
    audio_mode: str = "sfx_only",
    sfx_desc: str = "",
    dialogue_zh: str = "",
    single_take: bool = True,
) -> str:
    """Clean prompt text to eliminate noisy boilerplate, ghost-speech triggers, and mid-shot cut glitches."""
    txt = raw.strip()
    for pat in NOISY_PATTERNS:
        txt = re.sub(pat, "", txt)
    if audio_mode == "sfx_only":
        for pat in GHOST_SPEECH_CUES:
            txt = re.sub(pat, "", txt)
    txt = re.sub(r"\s+", " ", txt).strip(" ,.;")
    txt = re.sub(r"(?i)\bAudio\s*:.*$", "", txt).strip(" .")

    if single_take and "uninterrupted" not in txt.lower() and "no scene cut" not in txt.lower():
        txt = f"{txt}. Continuous single uninterrupted shot, no scene cut"

    if audio_mode == "sfx_only":
        sfx = sfx_desc.strip() or "subtle realistic natural environmental ambience matching the visual action"
        audio_block = (
            f"Audio: No dialogue, no human speech, no singing, no background music. "
            f"Pure realistic natural foley and ambient sound effects only: {sfx}."
        )
    elif audio_mode == "dialogue_zh":
        sfx = sfx_desc.strip() or "subtle quiet environmental ambience"
        audio_block = (
            f'Audio: No background music. Character speaks clearly and naturally in Mandarin Chinese '
            f'with accurate lip-sync: "{dialogue_zh.strip()}". Accompanied by subtle ambient sound: {sfx}.'
        )
    else:
        sfx = sfx_desc.strip() or "realistic environmental ambience and soft cinematic piano score"
        audio_block = f"Audio: No dialogue, no human speech. {sfx}."

    return f"{txt}. {audio_block}"


# ==============================================================================
# 2. SECURE HTTPS CLOUD API CLIENT HELPERS
# ==============================================================================
def load_state() -> dict:
    if not STATE_FILE.exists():
        raise SystemExit(f"Missing active Colab session at {STATE_FILE}")
    st = json.loads(STATE_FILE.read_text(encoding="utf-8"))
    url = st.get("tunnel_url", "")
    if not (url.startswith("https://") or url.startswith("http://127.0.0.1")):
        raise SystemExit("Security error: refusing to send Bearer token over non-HTTPS tunnel!")
    return st


def api_req(method: str, path: str, payload: dict | None = None, timeout: int = 120) -> dict:
    st = load_state()
    url = f"{st['tunnel_url']}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Authorization": f"Bearer {st['auth_token']}"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


def wait_task(task_id: str, label: str = "", poll_sec: int = 6) -> dict:
    t0 = time.time()
    while True:
        res = api_req("GET", f"/tasks/{task_id}")
        status = res.get("status")
        elapsed = round(time.time() - t0, 1)
        print(f"[{label or task_id}] status={status} elapsed={elapsed}s current={res.get('current')}", flush=True)
        if status == "done":
            return res
        if status == "error":
            raise RuntimeError(f"Cloud task {task_id} failed: {res.get('error')}")
        time.sleep(poll_sec)


def download_drive_file(drive_rel: str, local_dest: Path) -> float:
    st = load_state()
    q = urllib.parse.urlencode({"drive_rel": drive_rel})
    url = f"{st['tunnel_url']}/download?{q}"
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {st['auth_token']}"})
    local_dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(req, timeout=300) as r, open(local_dest, "wb") as f:
        total = 0
        while True:
            chunk = r.read(512 * 1024)
            if not chunk:
                break
            f.write(chunk)
            total += len(chunk)
    return round(total / (1024**2), 2)


def copy_drive_to_comfy(drive_rel: str, target_name: str) -> str:
    qs = urllib.parse.urlencode({"drive_rel": drive_rel, "target_name": target_name})
    res = api_req("POST", f"/comfy/upload_from_drive?{qs}")
    return res["comfy_input_name"]


def upload_local_asset_to_cloud(local_file: Path, save_drive_rel: str, safe_name: str | None = None) -> dict:
    """Upload a pre-approved local anchor image (e.g. from 0-CU image-generator) directly to Colab + Google Drive."""
    import uuid as _uuid
    st = load_state()
    boundary = f"----H3Boundary{_uuid.uuid4().hex}"
    file_bytes = local_file.read_bytes()
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{safe_name or Path(save_drive_rel).name}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + file_bytes + f"\r\n--{boundary}--\r\n".encode("utf-8")
    qs = urllib.parse.urlencode({"save_drive_rel": save_drive_rel})
    url = f"{st['tunnel_url']}/comfy/upload_file?{qs}"
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {st['auth_token']}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=120) as r:
        res = json.loads(r.read().decode("utf-8"))
    return {"kind": "images", "drive_rel": save_drive_rel, "size_mb": round(len(file_bytes) / (1024**2), 2), **res}


# ==============================================================================
# 3. END-TO-END DRAMA PIPELINE EXECUTOR
# ==============================================================================
def run_episode(
    episode_path: Path,
    redo_shots: set[int] | None = None,
    skip_assets: bool = False,
    skip_assemble: bool = False,
    assets_only: bool = False,
    clean_local_qc: bool = False,
):
    ep = json.loads(episode_path.read_text(encoding="utf-8"))
    proj_name = ep["project_name"]
    aspect = ep.get("aspect_ratio", "16:9")
    default_upscale = float(ep.get("upscale_factor", 1.0))

    # Standard 6-folder cloud taxonomy (opt-in legacy_layout=True only for old projects)
    legacy = bool(ep.get("legacy_layout", False))
    assets_sub = "assets" if legacy else "02_character_and_scene_assets"
    shots_sub = "shots_raw" if legacy else "03_shots_raw"
    exports_sub = "exports" if legacy else "06_final_exports"

    local_proj = STUDIO_ROOT / "exports" / proj_name
    local_prev = local_proj / "previews"
    local_proj.mkdir(parents=True, exist_ok=True)

    manifest_path = local_proj / "manifest_sync.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        manifest = {"project_name": proj_name, "aspect_ratio": aspect, "assets": {}, "shots": {}, "exports": []}

    def save_manifest():
        manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

    # Pre-flight dynamic narration pace check (~4.2 Chinese chars/sec for natural 1.0x speech)
    for s in ep.get("shots", []):
        narr = s.get("narration_zh", "").strip()
        dur = float(s.get("duration", 6.0))
        max_chars = max(6, int(dur * 4.2))
        if len(narr) > max_chars:
            print(f"[PACE WARNING] shot_{int(s['id']):02d} has {len(narr)} chars for {dur}s (recommended <= {max_chars} chars for natural 1.0x speech)!", flush=True)

    # --- Stage 1: Prepare Character & Scene Anchors (local pre-approved image upload OR MiniMax-H3-Image T2I/Edit) ---
    if not skip_assets:
        for asset in ep.get("assets", []):
            aid = asset["id"]
            if aid in manifest["assets"] and not redo_shots:
                print(f"[Asset {aid}] already ready, reusing: {manifest['assets'][aid]['drive_rel']}", flush=True)
                continue
            if asset.get("local_path"):
                lp = Path(asset["local_path"])
                if not lp.exists():
                    raise FileNotFoundError(f"Asset {aid} local_path not found: {lp}")
                drel = f"03_drama_projects/{proj_name}/{assets_sub}/{aid}{lp.suffix or '.png'}"
                print(f"[Asset {aid}] Uploading pre-approved local anchor -> Google Drive ({drel})...", flush=True)
                out = upload_local_asset_to_cloud(lp, drel, safe_name=f"{aid}{lp.suffix or '.png'}")
                manifest["assets"][aid] = out
                save_manifest()
                continue
            ref_img_names = []
            for r_aid in asset.get("ref_assets", []):
                if r_aid not in manifest["assets"]:
                    raise RuntimeError(f"Asset {aid} edit references unknown asset: {r_aid}")
                ref_img_names.append(copy_drive_to_comfy(manifest["assets"][r_aid]["drive_rel"], f"{proj_name}_{r_aid}.png"))
            print(f"[Asset {aid}] Generating anchor via MiniMax-H3-Image (refs={len(ref_img_names)})...", flush=True)
            clean_p = re.sub(r"\s+", " ", asset["prompt"]).strip()
            graph = build_h3_image_workflow(
                prompt=clean_p,
                width=asset.get("width", 1536),
                height=asset.get("height", 1024),
                ref_images=ref_img_names or None,
                seed=asset.get("seed"),
                steps=asset.get("steps", 6),
                filename_prefix=f"assets/{proj_name}_{aid}",
            )
            tid = api_req("POST", "/comfy/run_graph", {
                "prompt_graph": graph,
                "archive_rel_dir": f"03_drama_projects/{proj_name}/{assets_sub}",
                "output_basename": aid,
                "extract_last_frame": False,
                "make_preview_webp": True,
            })["task_id"]
            res = wait_task(tid, label=f"asset:{aid}")
            out = res["outputs"][0]
            manifest["assets"][aid] = out
            save_manifest()
            if out.get("preview_drive_rel"):
                pv_dest = local_prev / f"{aid}_preview.webp"
                mb = download_drive_file(out["preview_drive_rel"], pv_dest)
                print(f"[Asset {aid}] Saved lightweight preview ({mb} MB): {pv_dest}", flush=True)

    if assets_only:
        print("[Assets-Only] Stopping after character/scene anchor generation.", flush=True)
        return

    # --- Stage 2: Render Shots Sequentially (Resume + Single-Shot Redo + 100KB QC Sheet + Audio Telemetry) ---
    shots_cfg = ep["shots"]
    for shot in shots_cfg:
        sid = int(shot["id"])
        skey = f"shot_{sid:02d}"
        if redo_shots:
            if sid not in redo_shots and skey in manifest["shots"]:
                print(f"[{skey}] Keeping existing shot.", flush=True)
                continue
        elif skey in manifest["shots"]:
            print(f"[{skey}] Already rendered, skipping.", flush=True)
            continue

        mode = shot.get("mode", "ref2va")
        dur = float(shot.get("duration", 6.0))
        audio_mode = shot.get("audio_mode", "sfx_only")
        shot_upscale = float(shot.get("upscale_factor", default_upscale))
        clean_prompt = sanitize_prompt(
            shot["visual_prompt"],
            audio_mode=audio_mode,
            sfx_desc=shot.get("sfx", ""),
            dialogue_zh=shot.get("on_camera_dialogue_zh", ""),
            single_take=bool(shot.get("single_take", True)),
        )

        if mode == "ref2va" and shot.get("subject_definitions"):
            clean_prompt = f"subject_definitions:\n{shot['subject_definitions'].strip()}\n\n{clean_prompt}"

        seed = shot.get("seed")
        if redo_shots and sid in redo_shots and seed is None:
            seed = int(time.time() * 1000) % (2**31)

        if mode == "ref2va":
            comfy_refs = []
            for r_aid in shot.get("ref_assets", []):
                if r_aid not in manifest["assets"]:
                    raise RuntimeError(f"Shot {sid} references unknown asset: {r_aid}")
                drel = manifest["assets"][r_aid]["drive_rel"]
                cname = copy_drive_to_comfy(drel, f"{proj_name}_{r_aid}.png")
                comfy_refs.append(cname)
            comfy_auds = []
            for a_idx, aud_rel in enumerate(shot.get("ref_audios", [])):
                comfy_auds.append(copy_drive_to_comfy(aud_rel, f"{proj_name}_{skey}_aud{a_idx}{Path(aud_rel).suffix or '.wav'}"))
            graph = build_ref2va_workflow(
                prompt=clean_prompt,
                ref_images=comfy_refs,
                ref_audios=comfy_auds or None,
                aspect=aspect,
                duration_sec=dur,
                seed=seed,
                fast_omniref=shot.get("fast_omniref", True),
                steps=shot.get("steps"),
                upscale_factor=shot_upscale,
                filename_prefix=f"video/{proj_name}_{skey}",
            )
        elif mode == "continue":
            prev_key = f"shot_{sid - 1:02d}"
            prev_lf = manifest["shots"][prev_key].get("last_frame_drive_rel")
            if not prev_lf:
                raise RuntimeError(f"Shot {sid} requested continue mode but {prev_key} has no last_frame_drive_rel")
            ff_name = copy_drive_to_comfy(prev_lf, f"{proj_name}_{prev_key}_lf.png")
            graph = build_fl2va_workflow(
                prompt=clean_prompt,
                aspect=aspect,
                duration_sec=dur,
                seed=seed,
                turbo_8step=shot.get("turbo_8step", True),
                steps=shot.get("steps"),
                upscale_factor=shot_upscale,
                first_frame_image=ff_name,
                filename_prefix=f"video/{proj_name}_{skey}",
            )
        else:
            graph = build_fl2va_workflow(
                prompt=clean_prompt,
                aspect=aspect,
                duration_sec=dur,
                seed=seed,
                turbo_8step=shot.get("turbo_8step", True),
                steps=shot.get("steps"),
                upscale_factor=shot_upscale,
                filename_prefix=f"video/{proj_name}_{skey}",
            )

        print(f"[{skey}] Rendering ({mode}, {dur}s, upscale={shot_upscale}x)...", flush=True)
        tid = api_req("POST", "/comfy/run_graph", {
            "prompt_graph": graph,
            "archive_rel_dir": f"03_drama_projects/{proj_name}/{shots_sub}",
            "backup_rejected_rel_dir": f"03_drama_projects/{proj_name}/04_qc_and_rejected" if not legacy else None,
            "output_basename": skey,
            "extract_last_frame": True,
            "make_preview_webp": False,
            "make_qc_sheet": True,
        })["task_id"]
        res = wait_task(tid, label=skey, poll_sec=6)
        out = res["outputs"][0]
        out["prompt_used"] = clean_prompt
        out["elapsed_sec"] = res.get("elapsed_sec")
        out["mode"] = mode
        if out.get("qc_sheet_drive_rel"):
            qc_dest = local_prev / "qc" / f"{skey}_qc.jpg"
            download_drive_file(out["qc_sheet_drive_rel"], qc_dest)
            out["local_qc_sheet"] = str(qc_dest)
        manifest["shots"][skey] = out
        save_manifest()
        qc_t = out.get("qc_telemetry", {})
        print(f"[{skey}] Done in {out['elapsed_sec']}s -> Google Drive: {out['drive_rel']} ({out['size_mb']} MB) | QC={qc_t}", flush=True)

    # --- Stage 3: Cloud 3-Layer Cinema Assembly (with zero-clutter local fallback) ---
    if not skip_assemble:
        ver = len(manifest.get("exports", [])) + 1
        out_name = f"{proj_name}_final_v{ver}.mp4"
        shot_specs = []
        for shot in shots_cfg:
            sid = int(shot["id"])
            skey = f"shot_{sid:02d}"
            shot_specs.append({
                "drive_rel": manifest["shots"][skey]["drive_rel"],
                "narration_zh": shot.get("narration_zh", ""),
                "subtitle_zh": shot.get("subtitle_zh") or shot.get("narration_zh", ""),
                "sfx_volume": shot.get("sfx_volume", 0.48),
                "transition_out": shot.get("transition_out"),
                "transition_sec": shot.get("transition_sec"),
                "vo_lead_sec": shot.get("vo_lead_sec", 0.0),
                "mode": shot.get("mode", "ref2va"),
            })

        payload = {
            "project_name": proj_name,
            "shots": shot_specs,
            "output_filename": out_name,
            "exports_subdir": exports_sub,
            "voice": ep.get("voice", "zh-CN-YunxiNeural"),
            "voice_rate": ep.get("voice_rate", "+0%"),
            "bgm_url": ep.get("bgm_url"),
            "bgm_drive_rel": ep.get("bgm_drive_rel"),
            "bgm_volume": ep.get("bgm_volume", 0.24),
            "trim_head_sec": ep.get("trim_head_sec", 0.10),
            "trim_tail_sec": ep.get("trim_tail_sec", 0.10),
            "transition_sec": ep.get("transition_sec", 0.0),
            "title_text": ep.get("title_text", ""),
        }
        print(f"[Assemble] Running cloud 3-layer cinema assembly -> {out_name}...", flush=True)
        try:
            tid = api_req("POST", "/drama/assemble_v2", payload)["task_id"]
            res = wait_task(tid, label="assemble_v2", poll_sec=4)
            exp = res["output"]
            manifest.setdefault("exports", []).append(exp)
            save_manifest()

            local_mp4 = local_proj / out_name
            mb = download_drive_file(exp["drive_rel"], local_mp4)
            print(f"[DONE] Final film downloaded ({mb} MB): {local_mp4}", flush=True)
            if exp.get("srt_drive_rel"):
                download_drive_file(exp["srt_drive_rel"], local_proj / f"{Path(out_name).stem}.srt")
        except Exception as cloud_err:
            print(f"[Assemble] Cloud assemble_v2 unavailable ({cloud_err}); running zero-clutter local FFmpeg/NVENC fallback...", flush=True)
            with tempfile.TemporaryDirectory(prefix="h3_asm_") as tmp_str:
                tmp_base = Path(tmp_str)
                raw_dir = tmp_base / "raw"
                work_dir = tmp_base / "work"
                raw_dir.mkdir(parents=True, exist_ok=True)
                for shot in shots_cfg:
                    skey = f"shot_{int(shot['id']):02d}"
                    download_drive_file(manifest["shots"][skey]["drive_rel"], raw_dir / f"{skey}.mp4")
                local_mp4 = local_proj / out_name
                local_srt = local_proj / f"{Path(out_name).stem}.srt"
                bgm_args = []
                if ep.get("bgm_drive_rel"):
                    bgm_tmp = tmp_base / Path(ep["bgm_drive_rel"]).name
                    download_drive_file(ep["bgm_drive_rel"], bgm_tmp)
                    bgm_args = ["--bgm-file", str(bgm_tmp)]
                py_cmd = (
                    ["uvx", "--with", "edge-tts", "python"]
                    if shutil.which("uvx")
                    else [sys.executable]
                )
                subprocess.run([
                    *py_cmd, str(TOOLS_DIR / "cinema_assembler.py"),
                    "--episode", str(episode_path),
                    "--raw-dir", str(raw_dir),
                    "--work-dir", str(work_dir),
                    "--out-mp4", str(local_mp4),
                    "--out-srt", str(local_srt),
                    *bgm_args,
                ], check=True)
                manifest.setdefault("exports", []).append({"local_path": str(local_mp4), "srt_path": str(local_srt)})
                save_manifest()
            # TemporaryDirectory auto-deletes ALL raw shots & WAV scratch files on exit!

    if clean_local_qc and (local_prev / "qc").exists():
        shutil.rmtree(local_prev / "qc", ignore_errors=True)
        print("[Clean] Purged local temporary QC contact sheets (Google Drive copies preserved).", flush=True)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--episode", required=True, help="Path to episode.json")
    p.add_argument("--redo-shots", type=int, nargs="*", default=None)
    p.add_argument("--skip-assets", action="store_true")
    p.add_argument("--skip-assemble", action="store_true")
    p.add_argument("--assets-only", action="store_true")
    p.add_argument("--clean-local-qc", action="store_true")
    args = p.parse_args()
    redo = set(args.redo_shots) if args.redo_shots else None
    run_episode(
        Path(args.episode),
        redo_shots=redo,
        skip_assets=args.skip_assets,
        skip_assemble=args.skip_assemble,
        assets_only=args.assets_only,
        clean_local_qc=args.clean_local_qc,
    )


if __name__ == "__main__":
    main()
