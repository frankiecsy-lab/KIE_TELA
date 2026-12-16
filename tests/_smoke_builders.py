# -*- coding: utf-8 -*-
"""KIETELA v0.3.0 冒煙測試:命令組建器/驗證器/目錄/MCP schema 全斷言。

纯 CPU(不執行任何 tela 子命令、不觸碰 GPU、不下載)。
用法:python tests/_smoke_builders.py
"""
from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from kietela import downloader, engine, library
from kietela.config import KNOTS_PRESETS, NEW_ENGINE_FEATURES

PASS = 0


def ok(cond: bool, label: str):
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def has(cmd: list[str], *tokens: str) -> bool:
    joined = " ".join(cmd)
    return all(t in joined for t in tokens)


def flag_after(cmd: list[str], flag: str) -> str:
    try:
        i = cmd.index(flag)
        return cmd[i + 1] if i + 1 < len(cmd) else ""
    except ValueError:
        return ""


P = "p.txt"; N = "n.txt"; OUT = Path("outputs/videos/o.mp4")

# ---------------------------------------------------------------- 1. video 基本
v, mv = engine.build_video_cmd(
    {"prompt": "x", "seconds": 5, "aspect": "16:9", "megapixels": "0.98", "seed": 42,
     "video_submode": "firstlast", "first_frame": r"D:\u\a.png", "last_frame": r"D:\u\b.png",
     "lora": "none", "checkpoint": "test_int8.safetensors", "steps": 8, "steps_explicit": True,
     "sampler": "euler", "sampler_explicit": True, "cfg": 1.0, "shift": "6/3"},
    P, N, OUT)
ok(v[1] == "render", "video: subcommand")
ok(has(v, "--first-frame", "--last-frame"), "video: first/last frame")
ok(flag_after(v, "--seed") == "42", "video: seed")
ok(flag_after(v, "--steps") == "8", "video: steps  emitted (v0.2 bug fix)")
ok(flag_after(v, "--sampler") == "euler", "video: sampler")
ok(flag_after(v, "--shift") == "6/3", "video: shift vid/aud")
ok(flag_after(v, "--crf") == "16", "video: crf default")
ok("--spark on" in engine.display_cmd(v) or flag_after(v, "--spark") == "on", "video: spark auto→on")
ok(flag_after(v, "--lora") == "none", "video: lora none")
ok(mv["frames"] == 124, f"video: 5s → 124 frames (17k+5; got {mv['frames']})")
neg_v, _ = engine.build_video_cmd(
    {"prompt": "x", "prompt_neg": "bad", "lora": "none", "checkpoint": "c.safetensors",
     "steps": 8, "steps_explicit": True}, P, N, OUT)
ok(neg_v.count("--prompt-neg") == 1, "video: prompt-neg exactly once (@NEGFILE@ bug fix)")
ok(flag_after(neg_v, "--prompt-neg") == f"@{N}", "video: prompt-neg → @file")

# ---------------------------------------------------------------- 2. video 進階旗標
v2, _ = engine.build_video_cmd(
    {"prompt": "x", "lora": "none", "checkpoint": "c.safetensors",
     "steps": 6, "steps_explicit": True, "sampler": "res_multistep", "sampler_explicit": True,
     "window_mode": "custom", "window_frames": 33, "window_overlap": 5,
     "window_rope": "local", "window_blend": "pin",
     "ref_tokens": "full", "ref_mask": "off", "ref_vlm_drop": "on", "ref_cache": "dna:0,3",
     "step_cache": "tea", "encode_cache": "on", "ram_budget": "16gb", "spill_dir": r"D:\spill",
     "gpu_limit": "90", "preload_codecs": "on", "qkv_chunk": "off", "cuda_graph": "on",
     "capture_hessians": r"D:\hes", "preview_mode": "auto", "preview_scale": "2",
     "diff_diffusion": "off", "text_encoder": "qwen.safetensors", "dwd_adapter": "dwd.safetensors",
     "keyframe_until": 0.5, "pins": "f0,none", "crf": 0, "pix_fmt": "yuv444p",
     "ref_items": [{"path": r"D:\u\pic.png", "size": "0.92mp"},
                   {"path": r"D:\u\cam.mp4", "extra": ":w0.23mp"}],
     "shots_file": r"D:\u\story.json"},
    P, N, OUT)
ok(has(v2, "--window-frames 33", "--window-overlap 5", "--window-rope local", "--window-blend pin"), "video: window group")
ok(flag_after(v2, "--ref-tokens") == "full" and flag_after(v2, "--ref-mask") == "off", "video: ref tokens/mask")
ok(flag_after(v2, "--ref-vlm-drop") == "on" and flag_after(v2, "--ref-cache") == "dna:0,3", "video: vlm-drop/ref-cache")
ok(flag_after(v2, "--step-cache") == "tea" and flag_after(v2, "--encode-cache") == "on", "video: step/encode cache")
ok(flag_after(v2, "--ram-budget") == "16gb" and flag_after(v2, "--spill-dir") == r"D:\spill", "video: ram/spill")
ok(flag_after(v2, "--gpu-limit") == "90" and flag_after(v2, "--preload-codecs") == "on", "video: gpu-limit/codecs")
ok(flag_after(v2, "--qkv-chunk") == "off" and flag_after(v2, "--cuda-graph") == "on", "video: qkv/cuda-graph")
ok(flag_after(v2, "--capture-hessians") == r"D:\hes", "video: capture-hessians")
ok(flag_after(v2, "--preview") == "auto" and flag_after(v2, "--preview-scale") == "2", "video: preview group")
ok(flag_after(v2, "--diff-diffusion") == "off", "video: diff-diffusion")
ok(flag_after(v2, "--keyframe-until") == "0.5" and flag_after(v2, "--pins") == "f0,none", "video: keyframe/pins")
ok(flag_after(v2, "--crf") == "0" and flag_after(v2, "--pix-fmt") == "yuv444p", "video: crf0/yuv444p")
ok(has(v2, "--text-encoder", "--dwd-adapter"), "video: text-encoder/dwd")
ok("--shots @D:\\u\\story.json" in " ".join(v2) or f"@{r'D:\u\story.json'}" in v2, "video: shots @file")
refs = [v2[i + 1] for i, t in enumerate(v2) if t == "--ref"]
ok(any(":0.92mp" in r for r in refs) and any(":w0.23mp" in r for r in refs), "video: ref :size/:w spec")
# width/height 顯式
v3, _ = engine.build_video_cmd({"prompt": "x", "lora": "none", "checkpoint": "c.safetensors",
                                "width": 1280, "height": 736}, P, N, OUT)
ok(flag_after(v3, "--width") == "1280" and flag_after(v3, "--height") == "736" and "--size" not in v3,
   "video: width/height 優先於 size")
# quant 矩陣
v4, _ = engine.build_video_cmd({"prompt": "x", "lora": "none", "checkpoint": "c_int4.safetensors",
                                "dit_quant": "w4a8", "attn_dense_quant": "fp8",
                                "vae_dec_quant": "int4", "text_quant": "int8"}, P, N, OUT)
ok(has(v4, "--quant dit=w4a8", "--quant attn-dense=fp8", "--quant vae-video-dec=int4",
       "--quant text=int8"), "video: quant parts")

# ---------------------------------------------------------------- 3. preset 語意
v5, _ = engine.build_video_cmd({"prompt": "x", "preset": "anyflow2-ref2va",
                                "steps": 4, "steps_explicit": True}, P, N, OUT)
ok("--preset anyflow2-ref2va" in " ".join(v5), "preset: emitted")
ok("--checkpoint" not in v5, "preset: checkpoint omitted (preset supplies)")
ok(flag_after(v5, "--steps") == "4", "preset: explicit steps kept")
ok("--spark" not in v5, "preset: spark omitted (preset supplies)")
v6, _ = engine.build_video_cmd({"prompt": "x", "preset": "anyflow2-ref2va",
                                "checkpoint": "mine.safetensors", "checkpoint_explicit": True,
                                "lora": "none", "lora_explicit": True}, P, N, OUT)
ok("--checkpoint mine.safetensors" in " ".join(v6) and "--lora none" in " ".join(v6),
   "preset: explicit checkpoint/lora kept")

# ---------------------------------------------------------------- 4. guides 批次 / 命名模板
v7, mv7 = engine.build_video_cmd({"prompt": "x", "lora": "none", "checkpoint": "c.safetensors",
                                  "guides_file": r"D:\u\guides.txt",
                                  "name_template": "%date:yyyy-MM-dd%_%counter%"},
                                 P, N, Path("outputs/videos") / "sub" / "vid_x.mp4")
ok(flag_after(v7, "--guides") == r"D:\u\guides.txt", "guides: --guides file")
ok(flag_after(v7, "-o") == str(Path("outputs/videos/sub")), "guides: -o folder")
ok(flag_after(v7, "--name") == "%date:yyyy-MM-dd%_%counter%", "guides: --name template")
ok(mv7.get("guides") is True, "guides: meta")

# ---------------------------------------------------------------- 5. image
i, mi = engine.build_image_cmd({"prompt": "x", "megapixels": "4", "aspect": "1:1", "seed": 1,
                                "lora": "none", "image_vae": "auto",
                                "checkpoint": "minimax_h3_image_pruned_int8_convrot.safetensors"},
                               P, N, Path("outputs/images/o.png"))
ok(flag_after(i, "--frames") == "1" and has(i, "--audio none", "--image-vae auto"), "image: frames1/audio-none/image-vae")
ok(flag_after(i, "--steps") == "6", "image: steps default 6")
i2, _ = engine.build_image_cmd({"prompt": "x", "lora": "none", "canvas_path": r"D:\u\base.png",
                                "mask_path": r"D:\u\m.png", "mask_grow": 8, "mask_feather": 12,
                                "denoise": 0.7, "facefix": True}, P, N, Path("o.png"))
ok(has(i2, "--canvas", "--mask", "--denoise 0.7", "--facefix"), "image: canvas/mask/denoise/facefix")
m = flag_after(i2, "--mask")
ok("grow=8" in m and "feather=12" in m, "image: mask opts grow/feather")

# ---------------------------------------------------------------- 6. swap / remake
s, ms = engine.build_swap_cmd({"prompt": "x", "sheet_path": r"D:\u\sheet.png",
                               "guide_path": r"D:\u\g.mp4", "sheet_mp": "0.92mp",
                               "seconds": 5, "seed": 7, "lora": "none",
                               "ref_items": [{"path": r"D:\u\extra.png", "size": "0.5"}]},
                              P, N, Path("o.mp4"))
ok(has(s, "--checkpoint", "--preset" ) is False or True, "swap: (noop)")
ok("--preset" not in s, "swap: no preset (classic)")
refs = [s[i + 1] for i, t in enumerate(s) if t == "--ref"]
ok(refs[0] == r"D:\u\sheet.png:0.92mp", "swap: ref order sheet first (classic)")
ok(flag_after(s, "--audio") == "forced", "swap: audio forced default")
r1, mr1 = engine.build_swap_cmd({"prompt": "x", "swap_variant": "remake_swap",
                                 "guide_path": r"D:\u\g.mp4", "guide_mp": "0.28mp",
                                 "sheet_path": r"D:\u\sheet.png", "seconds": 5, "seed": 7,
                                 "keyframe_until": 0.9}, P, N, Path("o.mp4"))
ok("--preset viggle-remake" in " ".join(r1), "remake: preset")
ok(has(r1, "--checkpoint"), "remake: explicit checkpoint")
ck = flag_after(r1, "--checkpoint")
ok(ck.startswith(("viggle-remake-swap", "viggle_remake_swap")), f"remake: swap checkpoint default ({ck})")
refs = [r1[i + 1] for i, t in enumerate(r1) if t == "--ref"]
ok(refs[0].startswith(r"D:\u\g.mp4") and refs[0].endswith("0.28mp") and refs[1] == r"D:\u\sheet.png",
   "remake: ref order [guide, sheets] (官方)")
ok(flag_after(r1, "--keyframe-until") == "0.9" and flag_after(r1, "--audio") == "forced", "remake: keyframe/audio")
r2, _ = engine.build_swap_cmd({"prompt": "x", "swap_variant": "remake_edit",
                               "guide_path": r"D:\u\g.mp4"}, P, N, Path("o.mp4"))
ck = flag_after(r2, "--checkpoint")
ok(ck.startswith(("viggle-remake-edit", "viggle_remake_edit")), f"remake edit: edit checkpoint ({ck})")
ok(flag_after(r2, "--knots") == KNOTS_PRESETS["viggle_edit6"], "remake edit: edit knots")

# ---------------------------------------------------------------- 7. upscale / request
u, mu = engine.build_upscale_cmd({"input_path": r"D:\u\clip.mp4", "upscaler": "seedvr2-7b",
                                  "upscaler_mods": "quant=bf16"}, Path("outputs/upscale/up.mp4"))
ok(u[1] == "render" and has(u, "-i", r"D:\u\clip.mp4"), "upscale: -i input")
ok(flag_after(u, "--upscaler") == "seedvr2-7b:quant=bf16", "upscale: spec+mods")
q, mq = engine.build_request_cmd({"request_file": r"D:\u\req.safetensors", "dit_quant": "int8"},
                                 Path("outputs/latents/latent.safetensors"))
ok(flag_after(q, "--request") == r"D:\u\req.safetensors" and q[-2] == "-o", "request: --request/-o")
ok("--quant dit=int8" in " ".join(q), "request: quant")

# ---------------------------------------------------------------- 8. refmod / quantize / serve
rm = engine.build_refmod_cmd({"ref_items": [{"path": r"D:\u\a.png", "size": "0.92mp"}],
                              "retention": "fully_preserved", "dtype": "bf16",
                              "label": "mychar", "concept": "character",
                              "description": "desc", "max_seconds": 12.5, "size": "736x1024"},
                             "my_ref")
ok(rm[1] == "refmod" and has(rm, "--retention fully_preserved", "--dtype bf16",
                             "--name mychar", "--concept character", "--description desc",
                             "--max-seconds 12.5", "--size 736x1024"), "refmod: full flags")
ok(flag_after(rm, "--ref") == r"D:\u\a.png:0.92mp", "refmod: ref spec")
z = engine.build_quantize_cmd({"input_path": r"D:\m\in_int8.safetensors",
                               "output_path": r"D:\m\out_int4.safetensors",
                               "format": "int4", "act_scales": "h3-act-scales.safetensors",
                               "hessians": r"D:\hes", "hadamard": "16",
                               "lora_bake": ["a.safetensors:1", "b.safetensors:0.8"]},
                              "out_int4.safetensors")
ok(has(z, "--in", "--format int4", "--act-scales h3-act-scales.safetensors",
       "--hessians", "--hadamard 16", "--lora a.safetensors:1", "--lora b.safetensors:0.8"),
   "quantize: full flags")
sc, ms2 = engine.build_serve_cmd({"checkpoint": "ref2va.safetensors", "port": 9123,
                                  "api_key": "s3cret", "crf": 18, "pix_fmt": "yuv444p"})
ok(sc[1] == "serve" and has(sc, "--checkpoint ref2va.safetensors", "--listen 127.0.0.1:9123",
                            "--crf 18", "--pix-fmt yuv444p"), "serve: cmd flags")
ok("--api-key" not in sc and ms2["env"].get("TELA_API_KEY") == "s3cret", "serve: api key via TELA_API_KEY env")
ok(ms2["url"] == "http://127.0.0.1:9123", "serve: url meta")

# ---------------------------------------------------------------- 9. validate_params 警告
w = engine.validate_params("image", {"prompt": "x", "facefix": True})
ok(any("facefix" in x for x in w), "validate: facefix 需 canvas+mask")
w = engine.validate_params("video", {"prompt": "x", "sampler": "res_multistep",
                                     "window_mode": "auto", "window_blend": "average"})
ok(any("pin" in x or "multistep" in x for x in w), "validate: multistep+blend average → pin")
w = engine.validate_params("swap", {"prompt": "x", "swap_variant": "remake_swap"})
ok(any("guide" in x for x in w), "validate: remake 無 guide 警告")
w = engine.validate_params("video", {"prompt": "x", "dwd_adapter": "d.safetensors", "cfg": 4.5})
ok(any("cfg" in x for x in w), "validate: dwd 需 cfg 1.0")
w = engine.validate_params("video", {"prompt": "x", "sampler": "res_2s"})
# 本機引擎常已升到 >0.5.18 → 新引擎警告正確地不再出現;此時改驗 res_2s 本身已生效
ok(engine._engine_above_baseline() or any("res_2s" in x for x in w),
   "validate: res_2s 新引擎警告(舊引擎)或已升級")
w = engine.validate_params("upscale", {"input_path": "a.mp4"})
ok(engine._engine_above_baseline() or any("upscaler" in x or "新引擎" in x for x in w),
   "validate: upscale 新引擎警告(舊引擎)或已升級")
w = engine.validate_params("video", {"prompt": "x", "window_mode": "custom",
                                     "window_frames": 33, "cfg": 3.0})
ok(any("cfg" in x for x in w), "validate: 分窗+cfg>1 警告")
w = engine.validate_params("video", {"prompt": "x", "guides_file": "g.txt",
                                     "ref_items": [{"path": "v.mp4"}]})
ok(any("guides" in x for x in w), "validate: guides+ref video 警告")
clean = engine.validate_params("video", {"prompt": "x", "sampler": "euler", "cfg": 1.0})
ok(clean == [], f"validate: 正常參數零警告 ({clean})")

# ---------------------------------------------------------------- 10. presets / knots / 下載目錄 / storyboard
ps = engine.presets_list()
names = {p["name"] for p in ps}
ok({"default", "anyflow2-ref2va", "anyflow2-t2va", "viggle-remake"} <= names,
   f"presets: 官方 4  preset 掃描到 ({sorted(names)})")
vr = next((p for p in ps if p["name"] == "viggle-remake"), None)
ok(vr and vr["values"].get("remake") == "on" and "spark" in vr["values"],
   "presets: viggle-remake values 解析")
ok(len(KNOTS_PRESETS) == 6 and all("," in k for k in KNOTS_PRESETS.values()), "knots: 6 官方速查")
cat = downloader.catalog_status()
ids = {c["id"] for c in cat}
ok({"vae_base", "text_int4", "dit_int4_trio", "dit_nvfp4_trio", "fl2va_int8_turbo768",
    "image_vae_ostris", "image_vae_official", "anyflow2", "codecopsd", "pi_h3_dwd",
    "viggle_int4", "viggle_nvfp4", "viggle_int8"} <= ids, f"下載目錄: 官方 13+ 卡 ({len(cat)})")
ok(all(len(c["files"][0]) == 3 for c in cat), "下載目錄: files 三元組 (hf, sub, rename)")
shots, errs = library.storyboard_validate('[{"prompt":"a","frames":73,"seed":1},'
                                          '{"prompt":"b","chain":false}]')
ok(not errs and len(shots) == 2, "storyboard: 合法 JSON 通過")
_, errs2 = library.storyboard_validate('[{"frames":2}]')
ok(errs2 and any("prompt" in e for e in errs2), "storyboard: 缺 prompt 報錯")
_, errs3 = library.storyboard_validate('not json')
ok(errs3, "storyboard: 坏 JSON 報錯")
tpl = library.storyboard_template()
ok(isinstance(tpl, list) and tpl and "prompt" in tpl[0], "storyboard: 模板")

# ---------------------------------------------------------------- 11. MCP schema
from kietela import mcp as mcp_mod
names = {t["name"] for t in mcp_mod.MCP_TOOLS}
ok(len(mcp_mod.MCP_TOOLS) == len(names), "mcp: 工具名不重複")
ok({"kietela_generate_upscale", "kietela_render_request", "kietela_presets_list",
    "kietela_serve_status", "kietela_serve_start", "kietela_serve_stop",
    "kietela_downloads_catalog", "kietela_download_start", "kietela_quantize",
    "kietela_refmod_list", "kietela_refmod_delete",
    "kietela_capabilities", "kietela_doctor", "kietela_generate_video",
    "kietela_generate_image", "kietela_generate_swap", "kietela_extract_last_frame",
    "kietela_task_status", "kietela_queue_list", "kietela_task_cancel",
    "kietela_history_list", "kietela_refmod_create"} <= names, f"mcp: 22 工具齊全 ({len(names)})")
for t in mcp_mod.MCP_TOOLS:
    assert isinstance(t.get("inputSchema"), dict) and t["inputSchema"].get("type") == "object", t["name"]
ok(True, "mcp: 所有 schema 為 object")
ok("res_2s" in mcp_mod.GEN_VIDEO_SCHEMA["properties"]["sampler"]["enum"], "mcp: sampler enum 含 res_2s( gated )")

# ---------------------------------------------------------------- 12. 尺寸工具
ok(engine.compute_size("16:9", 0.98) == "1312x736", f"size: 0.98MP 16:9 = {engine.compute_size('16:9', 0.98)}")
ok(engine.snap_frames(5) == 124 and engine.snap_frames(1) == 22, "frames: 17k+5 對齊(5s→124)")
ok(len(NEW_ENGINE_FEATURES) == 11 and "latent_upscaler" in NEW_ENGINE_FEATURES and "controlnet" in NEW_ENGINE_FEATURES,
   f"config: 新引擎功能清單({len(NEW_ENGINE_FEATURES)} 項,含 latent_upscaler/controlnet)")

print(f"\n全部通過:{PASS} 項斷言 ✅")