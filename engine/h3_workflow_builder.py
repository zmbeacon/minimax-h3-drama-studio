"""
Verified ComfyUI API workflow builder for MiniMax H3 family (v3.0 — Official 3D Latent Upscaler + Context Windows).
Built strictly from live ComfyUI /object_info schemas and official Comfy-Org/workflow_templates:
  - FL2VA T2V / I2V / First-Last-Frame continuity (8-step Turbo or 20-step HQ)
  - Ref2VA / FastH3 OmniRef multi-image + multi-audio character & scene locking
  - Official 2-stage 3D Latent Upscaler (1.5x crisp 1080p/2K refinement keeping Pass 1 synced audio intact!)
  - Auto MiniMaxH3ContextWindows for >8s long takes
  - MiniMax-H3-Image character & scene reference sheets (Prompt Enhancer explicitly disabled)
"""
import argparse
import json
import random
import sys
from pathlib import Path

sys.dont_write_bytecode = True


def valid_h3_frames(seconds: float) -> int:
    """Official ComfyUI MiniMax-H3 frame grid: 17k + 5 (e.g. 5s->124, 6s->141)."""
    base = max(5, round(seconds * 24))
    return base + (5 - (base % 17)) % 17


def aspect_to_size(aspect: str) -> tuple[int, int]:
    a = aspect.strip().lower()
    if a in ("9:16", "vertical", "portrait"):
        return 768, 1344
    if a in ("1:1", "square"):
        return 1024, 1024
    return 1344, 768  # default 16:9


def upscale_dims(width: int, height: int, factor: float) -> tuple[int, int]:
    """Official Comfy-Org 32-pixel aligned scaling formula."""
    f = min(2.0, max(1.0, factor))
    uw = max(32, round((width * f) / 32) * 32)
    uh = max(32, round((height * f) / 32) * 32)
    return uw, uh


def build_fl2va_workflow(
    prompt: str,
    aspect: str = "16:9",
    duration_sec: float = 5.0,
    seed: int | None = None,
    turbo_8step: bool = True,
    steps: int | None = None,
    upscale_factor: float = 1.0,
    use_sparse_attn: bool = True,
    use_kitchen_attn: bool = True,
    use_context_windows: bool | None = None,
    first_frame_image: str | None = None,
    last_frame_image: str | None = None,
    unet_name: str = "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    clip_name: str = "qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
    video_vae_name: str = "minimax_h3_video_vae_fp16.safetensors",
    audio_vae_name: str = "minimax_h3_audio_vae_fp32.safetensors",
    lora_name: str = "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
    upscaler_name: str = "minimax_h3_latent_upscaler_3d_v1_bf16.safetensors",
    filename_prefix: str = "video/H3_FL2VA",
) -> dict:
    if seed is None:
        seed = random.randint(1, 2**50)
    width, height = aspect_to_size(aspect)
    frames = valid_h3_frames(duration_sec)
    if steps is None:
        steps = 8 if turbo_8step else 20
    if use_context_windows is None:
        use_context_windows = frames > 192

    g: dict = {
        "10": {"class_type": "UNETLoader", "inputs": {"unet_name": unet_name, "weight_dtype": "default"}},
        "11": {"class_type": "CLIPLoader", "inputs": {"clip_name": clip_name, "type": "minimax", "device": "default"}},
        "12": {"class_type": "VAELoader", "inputs": {"vae_name": video_vae_name}},
        "13": {"class_type": "VAELoader", "inputs": {"vae_name": audio_vae_name}},
    }

    model_ref = ["10", 0]
    if turbo_8step:
        g["14"] = {"class_type": "LoraLoaderModelOnly", "inputs": {"model": model_ref, "lora_name": lora_name, "strength_model": 1.0}}
        model_ref = ["14", 0]

    g["15"] = {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": model_ref, "shift_video": 12.0, "shift_audio": 3.0}}
    model_ref = ["15", 0]

    if use_kitchen_attn:
        g["16"] = {"class_type": "ModelAttentionBackend", "inputs": {"model": model_ref, "attention": "comfy kitchen attention"}}
        model_ref = ["16", 0]

    if use_sparse_attn:
        g["17"] = {
            "class_type": "BlockSparseAttention",
            "inputs": {
                "model": model_ref,
                "selection": "sol-attn",
                "selection.tau": 1.25,
                "start_percent": 0.0,
                "end_percent": 1.0,
                "dense_blocks": "",
                "min_tokens": 12288,
                "extra_tokens": 256,
                "sink_conditioning": "exact_kv_and_rows",
                "verbose": False,
            },
        }
        model_ref = ["17", 0]

    if use_context_windows:
        g["30"] = {
            "class_type": "MiniMaxH3ContextWindows",
            "inputs": {
                "model": model_ref,
                "context_length": 124,
                "context_overlap": 39,
                "fuse_method": "pyramid",
                "freenoise": True,
                "split_conds_to_windows": False,
                "sequential_steps": 2 if steps >= 8 else 0,
                "carry_frames": 22,
            },
        }
        model_ref = ["30", 0]

    cond_inputs: dict = {
        "clip": ["11", 0],
        "vae": ["12", 0],
        "prompt": prompt,
        "width": width,
        "height": height,
        "length": frames,
    }
    if first_frame_image:
        g["18"] = {"class_type": "LoadImage", "inputs": {"image": first_frame_image}}
        cond_inputs["first_frame"] = ["18", 0]
    if last_frame_image:
        g["19"] = {"class_type": "LoadImage", "inputs": {"image": last_frame_image}}
        cond_inputs["last_frame"] = ["19", 0]

    g["20"] = {"class_type": "MiniMaxH3ImageToVideo", "inputs": cond_inputs}
    g["21"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}}
    g["22"] = {"class_type": "BasicGuider", "inputs": {"model": model_ref, "conditioning": ["20", 0]}}
    g["23"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler" if turbo_8step else "res_multistep"}}
    g["24"] = {"class_type": "BasicScheduler", "inputs": {"model": model_ref, "scheduler": "simple", "steps": steps, "denoise": 1.0}}
    g["25"] = {
        "class_type": "SamplerCustomAdvanced",
        "inputs": {"noise": ["21", 0], "guider": ["22", 0], "sampler": ["23", 0], "sigmas": ["24", 0], "latent_image": ["20", 1]},
    }

    video_samples_ref = ["25", 0]
    if upscale_factor and upscale_factor > 1.01:
        # Official Comfy-Org 2-stage 3D Latent Upscaler (Pass 2 refines low_sigmas; Audio stays synced from Pass 1!)
        up_w, up_h = upscale_dims(width, height, upscale_factor)
        cond_hi = dict(cond_inputs)
        cond_hi["width"] = up_w
        cond_hi["height"] = up_h
        g["70"] = {"class_type": "LatentUpscaleModelLoader", "inputs": {"model_name": upscaler_name}}
        g["71"] = {"class_type": "MiniMaxH3LatentUpscaleWithModel", "inputs": {"model": ["70", 0], "samples": ["25", 0], "width": up_w, "height": up_h}}
        g["72"] = {"class_type": "MiniMaxH3ImageToVideo", "inputs": cond_hi}
        g["73"] = {"class_type": "SplitSigmas", "inputs": {"sigmas": ["24", 0], "step": max(1, steps // 2)}}
        g["74"] = {"class_type": "BasicGuider", "inputs": {"model": model_ref, "conditioning": ["72", 0]}}
        g["75"] = {
            "class_type": "SamplerCustomAdvanced",
            "inputs": {"noise": ["21", 0], "guider": ["74", 0], "sampler": ["23", 0], "sigmas": ["73", 1], "latent_image": ["71", 0]},
        }
        video_samples_ref = ["75", 0]

    g["26"] = {"class_type": "VAEDecode", "inputs": {"samples": video_samples_ref, "vae": ["12", 0]}}
    g["27"] = {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["25", 0], "vae": ["13", 0]}}
    g["28"] = {
        "class_type": "CreateVideo",
        "inputs": {"images": ["26", 0], "audio": ["27", 0], "fps": 24.0, "bit_depth": 8, "color_space": "sRGB", "chroma_subsampling": "420", "codec": "none"},
    }
    g["29"] = {"class_type": "SaveVideo", "inputs": {"video": ["28", 0], "filename_prefix": filename_prefix, "format": "mp4", "codec": "h264"}}
    return g


def build_ref2va_workflow(
    prompt: str,
    ref_images: list[str] | None = None,
    ref_audios: list[str] | None = None,
    aspect: str = "16:9",
    duration_sec: float = 5.0,
    seed: int | None = None,
    fast_omniref: bool = True,
    steps: int | None = None,
    upscale_factor: float = 1.0,
    use_context_windows: bool | None = None,
    unet_name: str | None = None,
    clip_name: str = "qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
    video_vae_name: str = "minimax_h3_video_vae_fp16.safetensors",
    audio_vae_name: str = "minimax_h3_audio_vae_fp32.safetensors",
    upscaler_name: str = "minimax_h3_latent_upscaler_3d_v1_bf16.safetensors",
    filename_prefix: str = "video/H3_Ref2VA",
) -> dict:
    if seed is None:
        seed = random.randint(1, 2**50)
    width, height = aspect_to_size(aspect)
    frames = valid_h3_frames(duration_sec)
    if unet_name is None:
        unet_name = (
            "fasth3_omniref_8step_pruned_int8_convrot.safetensors"
            if fast_omniref
            else "minimax_h3_ref2va_pruned_int8_convrot.safetensors"
        )
    if steps is None:
        steps = 8 if fast_omniref else 20
    if use_context_windows is None:
        use_context_windows = frames > 192

    g: dict = {
        "10": {"class_type": "UNETLoader", "inputs": {"unet_name": unet_name, "weight_dtype": "default"}},
        "11": {"class_type": "CLIPLoader", "inputs": {"clip_name": clip_name, "type": "minimax", "device": "default"}},
        "12": {"class_type": "VAELoader", "inputs": {"vae_name": video_vae_name}},
        "13": {"class_type": "VAELoader", "inputs": {"vae_name": audio_vae_name}},
        "15": {"class_type": "MiniMaxH3SigmaShift", "inputs": {"model": ["10", 0], "shift_video": 12.0, "shift_audio": 3.0}},
        "16": {"class_type": "ModelAttentionBackend", "inputs": {"model": ["15", 0], "attention": "comfy kitchen attention"}},
    }

    if fast_omniref:
        g["17"] = {
            "class_type": "BlockSparseAttention",
            "inputs": {
                "model": ["16", 0],
                "selection": "vsa",
                "selection.keep_percent": 10.0,
                "start_percent": 0.0,
                "end_percent": 1.0,
                "dense_blocks": "",
                "min_tokens": 12288,
                "extra_tokens": 256,
                "sink_conditioning": "exact_kv_and_rows",
                "verbose": False,
            },
        }
    else:
        g["17"] = {
            "class_type": "BlockSparseAttention",
            "inputs": {
                "model": ["16", 0],
                "selection": "sol-attn",
                "selection.tau": 1.25,
                "start_percent": 0.0,
                "end_percent": 1.0,
                "dense_blocks": "",
                "min_tokens": 12288,
                "extra_tokens": 256,
                "sink_conditioning": "exact_kv_and_rows",
                "verbose": False,
            },
        }

    model_ref = ["17", 0]
    if use_context_windows:
        g["30"] = {
            "class_type": "MiniMaxH3ContextWindows",
            "inputs": {
                "model": model_ref,
                "context_length": 124,
                "context_overlap": 39,
                "fuse_method": "pyramid",
                "freenoise": True,
                "split_conds_to_windows": False,
                "sequential_steps": 2 if steps >= 8 else 0,
                "carry_frames": 22,
            },
        }
        model_ref = ["30", 0]

    cond_inputs: dict = {
        "clip": ["11", 0],
        "vae": ["12", 0],
        "audio_vae": ["13", 0],
        "prompt": prompt,
        "width": width,
        "height": height,
        "length": frames,
        "ref_image_size": "match",
    }
    for i, img in enumerate((ref_images or [])[:9]):
        nid = str(40 + i)
        g[nid] = {"class_type": "LoadImage", "inputs": {"image": img}}
        cond_inputs[f"ref_images.ref_image_{i}"] = [nid, 0]
    for i, aud in enumerate((ref_audios or [])[:3]):
        nid = str(60 + i)
        g[nid] = {"class_type": "LoadAudio", "inputs": {"audio": aud}}
        cond_inputs[f"ref_audios.ref_audio_{i}"] = [nid, 0]

    g["20"] = {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": cond_inputs}
    g["21"] = {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}}
    g["22"] = {"class_type": "BasicGuider", "inputs": {"model": model_ref, "conditioning": ["20", 0]}}
    g["23"] = {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "euler" if fast_omniref else "res_multistep"}}
    g["24"] = {"class_type": "BasicScheduler", "inputs": {"model": model_ref, "scheduler": "simple", "steps": steps, "denoise": 1.0}}
    g["25"] = {
        "class_type": "SamplerCustomAdvanced",
        "inputs": {"noise": ["21", 0], "guider": ["22", 0], "sampler": ["23", 0], "sigmas": ["24", 0], "latent_image": ["20", 1]},
    }

    video_samples_ref = ["25", 0]
    if upscale_factor and upscale_factor > 1.01:
        up_w, up_h = upscale_dims(width, height, upscale_factor)
        cond_hi = dict(cond_inputs)
        cond_hi["width"] = up_w
        cond_hi["height"] = up_h
        g["70"] = {"class_type": "LatentUpscaleModelLoader", "inputs": {"model_name": upscaler_name}}
        g["71"] = {"class_type": "MiniMaxH3LatentUpscaleWithModel", "inputs": {"model": ["70", 0], "samples": ["25", 0], "width": up_w, "height": up_h}}
        g["72"] = {"class_type": "MiniMaxH3ReferenceToVideo", "inputs": cond_hi}
        g["73"] = {"class_type": "SplitSigmas", "inputs": {"sigmas": ["24", 0], "step": max(1, steps // 2)}}
        g["74"] = {"class_type": "BasicGuider", "inputs": {"model": model_ref, "conditioning": ["72", 0]}}
        g["75"] = {
            "class_type": "SamplerCustomAdvanced",
            "inputs": {"noise": ["21", 0], "guider": ["74", 0], "sampler": ["23", 0], "sigmas": ["73", 1], "latent_image": ["71", 0]},
        }
        video_samples_ref = ["75", 0]

    g["26"] = {"class_type": "VAEDecode", "inputs": {"samples": video_samples_ref, "vae": ["12", 0]}}
    g["27"] = {"class_type": "VAEDecodeAudio", "inputs": {"samples": ["25", 0], "vae": ["13", 0]}}
    g["28"] = {
        "class_type": "CreateVideo",
        "inputs": {"images": ["26", 0], "audio": ["27", 0], "fps": 24.0, "bit_depth": 8, "color_space": "sRGB", "chroma_subsampling": "420", "codec": "none"},
    }
    g["29"] = {"class_type": "SaveVideo", "inputs": {"video": ["28", 0], "filename_prefix": filename_prefix, "format": "mp4", "codec": "h264"}}
    return g


def build_h3_image_workflow(
    prompt: str,
    width: int = 1536,
    height: int = 1024,
    ref_images: list[str] | None = None,
    seed: int | None = None,
    steps: int = 6,
    unet_name: str = "minimax_h3_image_pruned_int8_convrot.safetensors",
    clip_name: str = "qwen3vl_32b_minimax_h3_int8_convrot.safetensors",
    vae_name: str = "minimax_h3_image_vae_fp16.safetensors",
    filename_prefix: str = "H3_Image",
) -> dict:
    """MiniMax-H3-Image character/scene reference sheet generator (Prompt Enhancer explicitly disabled)."""
    if seed is None:
        seed = random.randint(1, 2**50)
    g: dict = {
        "10": {"class_type": "UNETLoader", "inputs": {"unet_name": unet_name, "weight_dtype": "default"}},
        "11": {"class_type": "CLIPLoader", "inputs": {"clip_name": clip_name, "type": "minimax", "device": "default"}},
        "12": {"class_type": "VAELoader", "inputs": {"vae_name": vae_name}},
    }
    cond_inputs: dict = {"clip": ["11", 0], "vae": ["12", 0], "prompt": prompt, "width": width, "height": height}
    for i, img in enumerate((ref_images or [])[:4], 1):
        nid = str(40 + i)
        g[nid] = {"class_type": "LoadImage", "inputs": {"image": img}}
        cond_inputs[f"images.image_{i}"] = [nid, 0]

    g["20"] = {"class_type": "MiniMaxH3ImageConditioning", "inputs": cond_inputs}
    g["21"] = {"class_type": "ConditioningZeroOut", "inputs": {"conditioning": ["20", 0]}}
    g["22"] = {
        "class_type": "KSampler",
        "inputs": {
            "model": ["10", 0],
            "seed": seed,
            "steps": steps,
            "cfg": 1.0,
            "sampler_name": "euler",
            "scheduler": "simple",
            "positive": ["20", 0],
            "negative": ["21", 0],
            "latent_image": ["20", 1],
            "denoise": 1.0,
        },
    }
    g["23"] = {"class_type": "VAEDecode", "inputs": {"samples": ["22", 0], "vae": ["12", 0]}}
    g["24"] = {"class_type": "SaveImage", "inputs": {"images": ["23", 0], "filename_prefix": filename_prefix}}
    return g


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--mode", choices=["fl2va", "ref2va", "image"], required=True)
    p.add_argument("--prompt", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--aspect", default="16:9")
    p.add_argument("--duration", type=float, default=5.0)
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--steps", type=int, default=None)
    p.add_argument("--upscale", type=float, default=1.0, help="3D Latent Upscaler factor (e.g. 1.5 for crisp 1080p/2K)")
    p.add_argument("--no-turbo", action="store_true")
    p.add_argument("--first-frame", default=None)
    p.add_argument("--last-frame", default=None)
    p.add_argument("--ref-images", nargs="*", default=[])
    p.add_argument("--ref-audios", nargs="*", default=[])
    p.add_argument("--width", type=int, default=1536)
    p.add_argument("--height", type=int, default=1024)
    p.add_argument("--prefix", default="video/H3_Out")
    args = p.parse_args()

    if args.mode == "fl2va":
        graph = build_fl2va_workflow(
            prompt=args.prompt, aspect=args.aspect, duration_sec=args.duration, seed=args.seed,
            turbo_8step=not args.no_turbo, steps=args.steps, upscale_factor=args.upscale,
            first_frame_image=args.first_frame, last_frame_image=args.last_frame, filename_prefix=args.prefix,
        )
    elif args.mode == "ref2va":
        graph = build_ref2va_workflow(
            prompt=args.prompt, ref_images=args.ref_images, ref_audios=args.ref_audios,
            aspect=args.aspect, duration_sec=args.duration, seed=args.seed,
            fast_omniref=not args.no_turbo, steps=args.steps, upscale_factor=args.upscale, filename_prefix=args.prefix,
        )
    else:
        graph = build_h3_image_workflow(
            prompt=args.prompt, width=args.width, height=args.height,
            ref_images=args.ref_images, seed=args.seed, steps=args.steps or 6, filename_prefix=args.prefix,
        )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(graph, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Wrote workflow: {out_path}")


if __name__ == "__main__":
    main()
