# -*- coding: utf-8 -*-
"""KIETELA 模型下載器:HF resolve URL 直連 + hf-mirror fallback。

目錄完整對照官方說明書(official_docs/cli.md「Downloading models」步驟 1..4c
與模型目錄樹):base VAE、4-bit text encoder、INT4/NVFP4 DiT、INT8 oracle、
2D Image VAE、pi-H3 DWD adapters、AnyFlow2、CodecOPSD、Viggle Remake 全系。
下載為佇列任務(kind=download),.part → rename;目標根 = TELA_MODELS(寫入根)
優先,否則 COMFYUI_MODELS(models_dir)。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

import requests

from .config import get_config

MIRRORS = ["https://hf-mirror.com", "https://huggingface.co"]

# group: required=基礎堆疊 / calibrated=官方校准 4-bit / optional=選配
# files: (hf 路徑, 目標子目錄, 目標档名|None=同名;hf 路徑的 dit/ int8/ 前缀会剥掉)
CATALOG: list[dict[str, Any]] = [
    # ---- 基礎堆疊(必要) ----
    {"id": "vae_base", "group": "required", "label": "Video VAE(INT8 ConvRot)+ Audio VAE(BigVGAN)",
     "repo": "Comfy-Org/MiniMax-H3", "gb": 2.9,
     "files": [("vae/minimax_h3_video_vae_int8_convrot.safetensors", "vae", None),
               ("vae/minimax_h3_audio_vae_fp32.safetensors", "vae", None)],
     "note": "官方步驟 1。video VAE INT8 已內含完整 F16/F32 編碼器權重"},
    {"id": "text_int4", "group": "required", "label": "Qwen3-VL 32B INT4 W4A8 text encoder(通用)",
     "repo": "sfumato-ai/MiniMax-H3-INT4", "gb": 14.73,
     "files": [("text_encoders/qwen3vl_32b_minimax_h3_int4.safetensors", "text_encoders", None)],
     "note": "官方步驟 1a。sm_86/89/120 全 GPU 自動 text=w4a8(編碼 0.49–0.58s)"},
    # ---- 官方校准 4-bit DiT ----
    {"id": "dit_int4_trio", "group": "calibrated", "label": "MiniMax-H3 INT4 DiT 三件套(ref2va/fl2va/image,1.37s 載入)",
     "repo": "sfumato-ai/MiniMax-H3-INT4", "gb": 35.34,
     "files": [("dit/minimax-h3-ref2va-int4.safetensors", "diffusion_models", None),
               ("dit/minimax-h3-fl2va-int4.safetensors", "diffusion_models", None),
               ("dit/minimax-h3-image-int4.safetensors", "diffusion_models", None)],
     "note": "官方步驟 2。通用 sm_86/89/120/121;搭配 --quant dit=w4a8"},
    {"id": "dit_nvfp4_trio", "group": "calibrated", "label": "MiniMax-H3 NVFP4 DiT 三件套(Blackwell 限定)",
     "repo": "sfumato-ai/MiniMax-H3-NVFP4", "gb": 38.49,
     "files": [("dit/minimax-h3-ref2va-nvfp4.safetensors", "diffusion_models", None),
               ("dit/minimax-h3-fl2va-nvfp4.safetensors", "diffusion_models", None),
               ("dit/minimax-h3-image-nvfp4.safetensors", "diffusion_models", None)],
     "note": "官方步驟 2a。僅 sm_120(RTX 5090/PRO 6000)/sm_121(DGX Spark)"},
    {"id": "fl2va_int8_turbo768", "group": "calibrated", "label": "FL2VA INT8 oracle + Turbo 8步 768p LoRA",
     "repo": "Comfy-Org/MiniMax-H3", "gb": 24.0,
     "files": [("diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors", "diffusion_models", None),
               ("loras/minimax_h3_fl2v_turbo_8step_v1.0_768p_comfyui_bf16.safetensors", "loras", None)],
     "note": "官方步驟 2b。INT8 基準(純 T2V 與 pi-H3 基底);768p Turbo LoRA"},
    # ---- Image VAE ----
    {"id": "image_vae_ostris", "group": "optional", "label": "Ostris 2D Image VAE(生圖預設,自動 preference)",
     "repo": "ostris/ostris_h3_image_vae", "gb": 1.11,
     "files": [("ostris_h3_image_vae_fp16.safetensors", "vae", None)],
     "note": "官方步驟 3。--image-vae auto 優先用這個"},
    {"id": "image_vae_official", "group": "optional", "label": "官方 MiniMax 2D Image VAE(auto 回退)",
     "repo": "Comfy-Org/MiniMax-H3-Image", "gb": 1.11,
     "files": [("vae/minimax_h3_image_vae_fp16.safetensors", "vae", None)],
     "note": "官方步驟 3 選配;ostris 缺席時 --image-vae auto 的回退"},
    # ---- 選配 LoRA / adapters ----
    {"id": "pika_ref2va", "group": "optional", "label": "Pika Flex Ref2VA 6步 LoRA",
     "repo": "Comfy-Org/MiniMax-H3", "gb": 1.8,
     "files": [("loras/pika_h3_flex_ref2va_v1_bf16.safetensors", "loras", None)],
     "note": "官方模型樹所列;lora 檔名以 repo 頁面為準(若 404 請至 HF 核對路徑)"},
    {"id": "anyflow2", "group": "optional", "label": "AnyFlow 2.0 4-step basis LoRA(ref2va+t2va,Apache-2.0)",
     "repo": "sfumato-ai/AnyFlow2-H3-safetensors", "gb": 3.6,
     "files": [("anyflow2_h3_ref2va_33b_4step_bf16.safetensors", "loras", None),
               ("anyflow2_h3_t2va_33b_4step_bf16.safetensors", "loras", None)],
     "note": "官方步驟 4a。搭配 --preset anyflow2-ref2va / anyflow2-t2va;INT8/BF16 用 :fold,INT4/NVFP4 用 :branch"},
    {"id": "codecopsd", "group": "optional", "label": "CodecOPSD Ref2VA :ref LoRA(--ref-tokens codec 必要)",
     "repo": "HikariDawn/CodecOPSD-H3-Ref2VA", "gb": 2.62,
     "files": [("codecopsd_minimax_h3_ref2va.safetensors", "loras", None)],
     "note": "官方步驟 4b。只給 --ref-tokens codec 用;RTX 4090 参考 tokens 剪到 18.9s DiT"},
    {"id": "pi_h3_dwd", "group": "optional", "label": "Stanford pi-H3 1.5 DWD adapters(免 Video VAE 解碼)",
     "repo": "Lakonik/pi-H3", "gb": 3.0,
     "files": [("pi_h3_1_5_2step_dwd_adapter_int8_convrot.safetensors", "loras", None),
               ("pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors", "loras", None),
               ("pi_h3_1_5_4step_adapter/diffusion_pytorch_model.safetensors", "loras",
                "pi_h3_1_5_4step_adapter.safetensors")],
     "note": "官方步驟 4。--dwd-adapter 需要 --cfg 1.0 且不分窗;基底用 FL2VA INT8"},
    # ---- Viggle Remake 全系 ----
    {"id": "viggle_int4", "group": "calibrated", "label": "Viggle-Remake INT4/W4A8 swap+edit(通用)",
     "repo": "sfumato-ai/Viggle-Remake-INT4", "gb": 23.56,
     "files": [("dit/viggle-remake-swap-int4.safetensors", "diffusion_models", None),
               ("dit/viggle-remake-edit-int4.safetensors", "diffusion_models", None)],
     "note": "官方步驟 4c。--preset viggle-remake 角色替換/剪辑;swap=11.78GB、edit=11.78GB"},
    {"id": "viggle_nvfp4", "group": "calibrated", "label": "Viggle-Remake NVFP4 swap+edit(Blackwell 限定)",
     "repo": "sfumato-ai/Viggle-Remake-NVFP4", "gb": 25.66,
     "files": [("dit/viggle-remake-swap-nvfp4.safetensors", "diffusion_models", None),
               ("dit/viggle-remake-edit-nvfp4.safetensors", "diffusion_models", None)],
     "note": "官方步驟 4c 選配。僅 sm_120/sm_121;自動 dit=nvfp4"},
    {"id": "viggle_int8", "group": "optional", "label": "Viggle-Remake INT8 oracle swap+edit",
     "repo": "Viggle/Viggle-Remake", "gb": 42.0,
     "files": [("int8/viggle_remake_swap_pruned_int8_convrot.safetensors", "diffusion_models", None),
               ("int8/viggle_remake_edit_pruned_int8_convrot.safetensors", "diffusion_models", None)],
     "note": "官方步驟 4c 選配。21GB×2 基準版"},
    # ---- 其他選配 ----
    {"id": "video_vae_fp16", "group": "optional", "label": "Video VAE FP16 編碼器 override(選配)",
     "repo": "Comfy-Org/MiniMax-H3", "gb": 5.2,
     "files": [("vae/minimax_h3_video_vae_fp16.safetensors", "vae", None)],
     "note": "官方目錄樹所列選配;INT8 ConvRot 已含完整編碼器權重,通常不需要"},
    # ---- ControlNet 結構控制(引擎 0.5.20) ----
    {"id": "controlnet_union2", "group": "optional", "label": "MiniMax-H3 Fun ControlNet-Union 2.0(10 blocks / 8 條件;Depth/Pose/Canny…)",
     "repo": "Comfy-Org/MiniMax-H3", "gb": 8.38,
     "files": [("model_patches/minimax_h3_fun_controlnet_union_2.0_pruned_bf16.safetensors",
                "model_patches", None)],
     "note": "引擎 0.5.20 起 --controlnet 用;需搭配 dit=int8/bf16 底座、不可分窗。bare name 由引擎在 model_patches/ 解析"},
    {"id": "controlnet_union1", "group": "optional", "label": "MiniMax-H3 Fun ControlNet-Union v1(5 blocks;相容後備)",
     "repo": "Comfy-Org/MiniMax-H3", "gb": 4.22,
     "files": [("model_patches/minimax_h3_fun_controlnet_union_pruned_bf16.safetensors",
                "model_patches", None)],
     "note": "舊版(5 blocks);已裝的話可直接用,但官方建議改用 2.0"},
    # ---- Comfy 相片修復(Qwen Image Edit 2511;給「🧩 Comfy › 相片修復」用) ----
    {"id": "cq_unet_2511_int8", "group": "comfy_qwen", "label": "Qwen-Image-Edit-2511 UNET(INT8 ConvRot,20.5GB;4090 首選)",
     "repo": "Comfy-Org/Qwen-Image-Edit_ComfyUI", "gb": 20.5,
     "files": [("split_files/diffusion_models/qwen_image_edit_2511_int8_convrot.safetensors",
                "diffusion_models", None)],
     "note": "「相片修復(原生節點)」預設就用這個檔;20.5GB、載入與推理都比 bf16(40.9GB)省一半顯存"},
    {"id": "cq_unet_2511_fp8", "group": "comfy_qwen", "label": "Qwen-Image-Edit-2511 UNET(FP8 mixed,20.5GB)",
     "repo": "Comfy-Org/Qwen-Image-Edit_ComfyUI", "gb": 20.5,
     "files": [("split_files/diffusion_models/qwen_image_edit_2511_fp8mixed.safetensors",
                "diffusion_models", None)],
     "note": "FP8 替代(與 INT8 二選一,同樣 20.5GB)"},
    {"id": "cq_unet_2511_bf16", "group": "comfy_qwen", "label": "Qwen-Image-Edit-2511 UNET(BF16 原版,40.9GB)",
     "repo": "Comfy-Org/Qwen-Image-Edit_ComfyUI", "gb": 40.9,
     "files": [("split_files/diffusion_models/qwen_image_edit_2511_bf16.safetensors",
                "diffusion_models", None)],
     "note": "原工作流寫的檔名;顯存充足才選(24GB 4090 建議用 INT8 版)"},
    {"id": "cq_clip_q25vl", "group": "comfy_qwen", "label": "Qwen 2.5 VL 7B FP8 文字編碼器(9.4GB)",
     "repo": "Comfy-Org/Qwen-Image_ComfyUI", "gb": 9.4,
     "files": [("split_files/text_encoders/qwen_2.5_vl_7b_fp8_scaled.safetensors",
                "text_encoders", None)],
     "note": "原工作流 CLIPLoader 指定檔名"},
    {"id": "cq_lightning4", "group": "comfy_qwen", "label": "Lightning 4 步 LoRA(bf16,0.85GB)",
     "repo": "lightx2v/Qwen-Image-Edit-2511-Lightning", "gb": 0.85,
     "files": [("Qwen-Image-Edit-2511-Lightning-4steps-V1.0-bf16.safetensors", "loras", None)],
     "note": "4 步蒸餾(原工作流配方;8 步版另在同 repo)"},
]

GROUP_LABELS = {"required": "基礎(必要)", "calibrated": "官方校准 4-bit", "optional": "選配",
                "comfy_qwen": "Comfy · Qwen 相片修復"}


def _roots() -> list[Path]:
    cfg = get_config()
    out = [Path(p) for p in (cfg.get("tela_models_dir"), cfg.get("models_dir")) if p]
    return out


def _target_root() -> Path:
    roots = _roots()
    return roots[0] if roots else Path(".")


def catalog_status() -> list[dict[str, Any]]:
    """每張卡的缺檔清單(兩個模型根都查;任一存在即算已下載)。"""
    roots = _roots()
    out = []
    for item in CATALOG:
        missing = []
        for hf_path, sub, rename in item["files"]:
            name = rename or Path(hf_path).name
            found = any((r / sub / name).is_file() for r in roots) if roots else False
            if not found:
                missing.append(name)
        out.append({**item, "group_label": GROUP_LABELS.get(item.get("group", ""), ""),
                    "missing": missing, "complete": not missing})
    return out


def stream_download(url: str, target: str,
                    progress: Optional[Callable[[float], None]] = None) -> str:
    t = Path(target)
    t.parent.mkdir(parents=True, exist_ok=True)
    part = t.with_suffix(t.suffix + ".part")
    total = 0
    with requests.get(url, stream=True, timeout=(15, 300)) as r:
        r.raise_for_status()
        total = int(r.headers.get("content-length") or 0)
        done = 0
        with part.open("wb") as fh:
            for chunk in r.iter_content(chunk_size=1 << 20):
                if not chunk:
                    continue
                fh.write(chunk)
                done += len(chunk)
                if progress and total:
                    progress(done * 100.0 / total)
    part.replace(t)
    return str(t)


def submit_download_job(queue, item_id: str, file_index: int = 0) -> dict[str, Any]:
    """下載目錄卡中的單檔(或 file_index=None 時全部檔,由 app 層逐檔送)。"""
    item = next((c for c in CATALOG if c["id"] == item_id), None)
    if not item:
        raise RuntimeError(f"未知下載項: {item_id}")
    hf_path, sub, rename = item["files"][int(file_index)]
    name = rename or Path(hf_path).name
    target = _target_root() / sub / name
    urls = [f"{m}/{item['repo']}/resolve/main/{hf_path}" for m in MIRRORS]
    return queue.submit("download", {
        "title": f"下載 {name}",
        "url": urls[0], "target": str(target), "mirrors": urls,
    })