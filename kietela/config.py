# -*- coding: utf-8 -*-
"""KIETELA 設定與路徑。

對照官方說明書(sfumato-ai/tela README + docs/cli.md + docs/refmod.md,
本地副本 official_docs/)所列的全部旗標、子命令、環境變數與模型目錄。
v0.5.18 支援度以本機 tela.exe 字串探測驗證;較新引擎才有的功能見
NEW_ENGINE_FEATURES(UI 顯示「新引擎」徽章,組建器仍會輸出旗標)。
"""
from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any

APP_NAME = "kietela"
APP_VERSION = "0.7.3"


def app_version_live() -> str:
    """即時從本檔讀取 APP_VERSION:git pull 更新代碼後,UI 版本膠囊/更新頁不必重啟服務即顯示新版本號。
    (進程內 APP_VERSION 仍是啟動時版本,佇列/日誌等運行行為不受影響;僅顯示層用此函數。)"""
    try:
        m = re.search(r'^APP_VERSION\s*=\s*"([^"]+)"',
                      Path(__file__).resolve().read_text(encoding="utf-8"), re.M)
        if m:
            return m.group(1)
    except OSError:
        pass
    return APP_VERSION

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
OUTPUT_DIR = ROOT / "outputs"
VIDEOS_DIR = OUTPUT_DIR / "videos"
IMAGES_DIR = OUTPUT_DIR / "images"
SWAPS_DIR = OUTPUT_DIR / "swaps"
IMGSWAP_DIR = OUTPUT_DIR / "imgswaps"
VID2TXT_DIR = OUTPUT_DIR / "vid2txt"
SHOTS_DIR = OUTPUT_DIR / "shots"
CLIPS_DIR = OUTPUT_DIR / "clips"
EDITS_DIR = OUTPUT_DIR / "edits"
UPSCALE_DIR = OUTPUT_DIR / "upscale"
COLORMATCH_DIR = OUTPUT_DIR / "colormatch"
DEPTH_DIR = OUTPUT_DIR / "depth"
COMFY_OUT_DIR = OUTPUT_DIR / "comfy"           # Comfy 工作流輸出(相片修復等)
COMFY_WF_DIR = ROOT / "comfy_workflows"        # Comfy 工作流 JSON 存放夾(每個 .json 一個功能)
UPLOADS_DIR = OUTPUT_DIR / "uploads"
MEDIA_DIR = OUTPUT_DIR / "media"
LOGS_DIR = OUTPUT_DIR / "logs"
CACHE_DIR = OUTPUT_DIR / "cache"
THUMBS_DIR = CACHE_DIR / "thumbs"
PROMPTS_PATH = ROOT / "prompts.json"
RECIPES_PATH = ROOT / "recipes.json"
CONFIG_PATH = ROOT / "kietela_config.json"

for _d in (VIDEOS_DIR, IMAGES_DIR, SWAPS_DIR, IMGSWAP_DIR, VID2TXT_DIR, SHOTS_DIR, CLIPS_DIR, EDITS_DIR, UPSCALE_DIR, COLORMATCH_DIR, DEPTH_DIR, COMFY_OUT_DIR, COMFY_WF_DIR, UPLOADS_DIR, MEDIA_DIR,
           LOGS_DIR, CACHE_DIR, THUMBS_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# 選項常數(全部依官方說明書)
# ---------------------------------------------------------------------------
ASPECTS = {"16:9": 16 / 9, "9:16": 9 / 16, "1:1": 1.0, "4:3": 4 / 3, "3:4": 3 / 4,
           "21:9": 21 / 9, "3:2": 3 / 2, "2:3": 2 / 3}
MP_LADDER = ["0.4", "0.5", "0.57", "0.7", "0.92", "0.98", "1.5", "2.0"]
IMG_MP_CHOICES = ["1", "2", "4", "8", "16"]
# 鏡頭拆分:場景切換偵測(ffmpeg scene score)+ 每鏡輸出格式
SHOT_FORMATS = ["mp4", "mkv", "mov"]
SHOT_CODECS = ["copy", "h264", "h265"]

# 圖片換人(多模型)預設清單。前端「模型」下拉與 MCP 共用;prompts.json 可覆蓋(自訂/隱藏)。
# id / label / kind(static|ref2va|lora)| checkpoint | lora(可含 :strength:mode)| steps | sampler |
# cfg | shift | knots | dit_quant | ref_enc(參考圖縮編碼,None=不指定)| notes
VRAM_CHOICES = ["auto", "3gb", "4gb", "6gb", "8gb", "12gb", "16gb", "18gb", "20gb", "24gb"]
RAM_BUDGET_CHOICES = ["", "auto", "4gb", "8gb", "12gb", "16gb", "24gb", "32gb"]
AUDIO_CHOICES = ["generate", "forced", "none"]
# 官方 10 種 flow-matching 取樣器(cli.md);res_2s 為較新引擎(v0.5.18 無)
SAMPLERS = ["auto", "lcm", "euler", "piflow", "res_2s", "res_multistep", "er_sde",
            "euler_ancestral", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_3m_sde"]
# multistep(history>=1)取樣器:分窗時只能 pin,不能 average/warmup
MULTISTEP_SAMPLERS = ["res_multistep", "er_sde", "dpmpp_2m", "dpmpp_2m_sde", "dpmpp_3m_sde"]
# --quant 部位與合法值(cli.md Core Flags)
QUANT_PART_CHOICES: dict[str, list[str]] = {
    "dit": ["auto", "bf16", "int8", "w4a4", "w4a8", "nvfp4", "nvfp4a8"],
    "attn": ["auto", "fp4", "fp8", "int8"],
    "attn-dense": ["auto", "f16", "fp4", "fp8", "int8"],
    "attn-sparse": ["auto", "fp4", "fp8", "int8"],
    "vae-video-enc": ["auto", "int8", "fp16"],
    "vae-video-dec": ["auto", "int8", "int8:bf16", "int4", "fp16"],
    "text": ["auto", "int8", "int4", "w4a8", "w4a16", "nvfp4", "nvfp4a8", "bf16"],
}
QUANT_PARTS = list(QUANT_PART_CHOICES.keys())
# 分窗混合模式(cli.md Long Videos)
WINDOW_BLEND_CHOICES = ["", "auto", "average", "pin", "warmup", "warmup:4:5", "warmup:2:5"]
WINDOW_ROPE_CHOICES = ["", "local", "global"]
REF_TOKEN_CHOICES = ["full", "codec", "pcrg"]
REF_CACHE_CHOICES = ["", "off", "auto", "dna", "dna:0,3"]
STEP_CACHE_CHOICES = ["", "off", "reuse", "tea", "taylor"]
CUDA_GRAPH_CHOICES = ["", "auto", "on", "off"]
DIFF_DIFFUSION_CHOICES = ["", "auto", "on", "off"]
SPARK_CHOICES = ["", "auto", "on", "off"]
PREVIEW_CHOICES = ["off", "auto", "on"]
PREVIEW_PROTO_CHOICES = ["", "auto", "kitty", "ansi"]
PIX_FMT_CHOICES = ["yuv420p", "yuv444p"]
LORA_MODES = ["", "fold", "branch", "ref"]
RETENTION_CHOICES = ["", "fully_preserved", "partially_preserved",
                     "attribute_transfer", "weak_reference"]
REFMOD_DTYPE_CHOICES = ["f32", "f16", "bf16"]
QKV_CHUNK_CHOICES = ["", "auto", "off"]
ENCODE_CACHE_CHOICES = ["", "on", "off"]
GPU_LIMIT_CHOICES = ["", "auto", "off", "10", "25", "50", "75", "90", "100"]
PRESET_CHOICES = ["", "default", "anyflow2-ref2va", "anyflow2-t2va", "viggle-remake"]
UPSCALER_CHOICES = ["", "relayvsr", "relayvsr-x2", "relayvsr-x4", "seedvr2", "seedvr2-7b"]
IMAGE_VAE_CHOICES = ["auto", "off"]

# 官方 knots 速查(cli.md Official Turbo / Distiller Knots)
KNOTS_PRESETS = {
    "pika6": "1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0",
    "fl2v8": "1.0,0.976744,0.947368,0.909091,0.857143,0.782609,0.666667,0.461538,0.0",
    "anyflow2_ref2va4": "1.0,0.968944,0.905660,0.705882,0.0",
    "anyflow2_t2va4": "1.0,0.967742,0.900000,0.666667,0.0",
    "viggle6": "1.0,0.990476,0.965243,0.923077,0.8,0.631579,0.0",
    "viggle_edit6": "1.0,0.983607,0.96,0.923077,0.857143,0.705882,0.0",
}


# 圖片換人「附加模型」:同一張靜態圖再走 Ref2VA 多參考路徑(--frames 1 + --image-vae auto)
# umt 是本機已存在的通用圖像模型(非 H3 架構,不屬於 tela 支援範圍)→ 不列入,免得選了必錯。
IMGSWAP_REF2VA_EXTRA: list[dict[str, Any]] = [
    {"id": "ref2va_native25", "label": "Ref2VA 原生 25 步(最高細節)",
     "kind": "ref2va", "checkpoint": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
     "lora": "none", "steps": 25, "sampler": "euler", "cfg": 1.0, "shift": "3/3", "knots": "",
     "notes": "官方零樣本參考生圖(25 步 Euler);慢、細節高;INT8 底座"},
    {"id": "ref2va_acc8", "label": "AnyFlow Acc-8Step Ref2VA(折疊加速)", "hidden": True,
     "kind": "ref2va", "checkpoint": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
     "lora": "MiniMax-H3-Ref2VA-Acc-8Step_pruned_comfy_tela.safetensors:1.0:branch",
     "steps": 8, "sampler": "lcm", "cfg": 1.0, "shift": "", "knots": "",
     "notes": "Acc-8Step :branch;介於 Pika 與原生 25 步之間(預設隱藏)"},
]
IMGSWAP_PRESETS: list[dict[str, Any]] = [
    {"id": "h3img_pure", "label": "H3-Image 純參考換人(原生 6 步,保真)",
     "kind": "static", "checkpoint": "minimax_h3_image_pruned_int8_convrot.safetensors",
     "lora": "none", "steps": 6, "sampler": "", "cfg": 1.0, "shift": "", "knots": "",
     "notes": "H3-Image 靜態底座 + 新人圖作 --ref;遮罩換臉走局部 inpaint(官方 13c);整圖重繪走無遮罩重繪"},
    {"id": "h3img_anyflow", "label": "AnyFlow2 4步(快,對比用)",
     "kind": "lora", "checkpoint": "minimax_h3_image_pruned_int8_convrot.safetensors",
     "lora": "anyflow2_h3_ref2va_33b_4step_bf16.safetensors:1.0:branch",
     "steps": 4, "sampler": "euler", "cfg": 1.0, "shift": "12/3", "knots": "",
     "notes": "AnyFlow2 4步 basis LoRA;INT8 base 可 :fold(本機 INT8 用 :branch 亦可);速度/細節取捨對比"},
    {"id": "h3img_pika6", "label": "Pika Flex Ref2VA 6步",
     "kind": "lora", "checkpoint": "minimax_h3_image_pruned_int8_convrot.safetensors",
     "lora": "pika_h3_flex_ref2va_v1_bf16.safetensors:1.0",
     "steps": 6, "sampler": "lcm", "cfg": 1.0, "shift": "",
     "knots": KNOTS_PRESETS['pika6'], "notes": "Pika 6步 knots;換人一致性取向"},
    {"id": "h3img_acc8", "label": "Ref2VA Acc-8Step(8步)",
     "kind": "lora", "checkpoint": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
     "lora": "MiniMax-H3-Ref2VA-Acc-8Step_pruned_comfy_tela.safetensors:1.0",
     "steps": 8, "sampler": "lcm", "cfg": 1.0, "shift": "", "knots": "",
     "notes": "Ref2VA 底座 8步;身份保留較強,但慢"},
    # Viggle Remake 需要「動作 guide 影片」,單張靜態圖不適用 → 預設隱藏;VIDEO 換人請用「🎭 視頻換人」。
    {"id": "viggle_swap", "label": "Viggle Remake 換人(需影片 guide)", "hidden": True,
     "kind": "viggle", "checkpoint": "viggle_remake_swap_pruned_int8_convrot.safetensors",
     "lora": "none", "steps": 6, "sampler": "euler", "cfg": 1.0, "shift": "",
     "knots": KNOTS_PRESETS['viggle6'], "notes": "Viggle swap 專家;需影片 guide,單張圖不適用"},
]


# 本機 v0.5.18 二進位探測「確認不存在」的功能 → 需要較新引擎(UI 徽章 + 說明)
NEW_ENGINE_FEATURES = {
    "upscaler": "RelayVSR/SeedVR2 放大(--upscaler)為較新引擎功能,v0.5.18 無",
    "plato_key": "Plato Keys 小型 text encoder(--plato-key)為較新引擎功能,v0.5.18 無",
    "res_2s": "res_2s 取樣器為較新引擎功能,v0.5.18 只有 9 種",
    "swiglu_quant": "--swiglu-quant 為較新引擎功能,v0.5.18 無",
    "spark_tuning": "--spark-topk/-warmup/-min-rows/-tau 微調為較新引擎功能,v0.5.18 無",
    "step_cache_thresh": "--step-cache-thresh 未確認(v0.5.18 有 --step-cache)",
    "audio_trim": "--audio path:start-end 修剪視窗為較新引擎功能,v0.5.18 help 未列",
    "api_key_file": "--api-key-file 為較新引擎功能,v0.5.18 可用 TELA_API_KEY 環境變數",
    "serve_health": "v0.5.18 serve 無 /health /free;狀態探測用 /v1/models",
    "controlnet": "ControlNet 結構控制(--controlnet + --control + Depth/Pose/Canny)為 v0.5.20 新引擎功能",
    "latent_upscaler": "潛空間二采 SelfLift(--latent-upscaler)為 v0.5.20 新引擎功能(隱藏參數,help 未列但可用)",
    "refiner_residency": "--refiner-residency host(text-refiner 駐留主機記憶體,省 ~1.5GiB VRAM)為 v0.5.21 新引擎功能",
    "vae_dec_fp16": "--quant vae-video-dec=fp16 原生無損解碼為 v0.5.22 新引擎功能(需 minimax_h3_video_vae_fp16.safetensors 4.8GB)",
    "text_w4a16": "--quant text=w4a16(CPU 即時重排,沿用 INT8 權重)為 v0.5.22 新引擎功能",
    "preview_taeh3": "TAEH3 即時預覽(--preview on:fps=N;auto 會自動下載 9.9MB 解碼器)為 v0.5.22 新引擎功能",
}

# 潛空間二采模型(latent_upscale_models/):預設清單 + 掃描合併(缺檔由前端標灰);移植自 Tela-H3-Studio model_registry
LATENT_UPSCALER_PRESETS = [
    {"v": "minimax_h3_latent_upscaler_3d_conv_v1_bf16.safetensors",
     "t": "3D-Conv v1(自然通用 · 官方原版)", "variant": "3d_conv_v1"},
    {"v": "h3_upscaler_lms_v0.1.safetensors",
     "t": "LMS v0.1(銳度增強 · 社區微調)", "variant": "lms_v01"},
]

# 官方 storyboard.json 模板(refmod.md Recipe 4 + cli.md --shots 欄位表)
STORYBOARD_TEMPLATE = [
    {"prompt": "[Shot 1] 第一鏡提示詞(引用 <Picture 1>、對白 <d>...</d>)",
     "frames": 73, "seed": 42, "refmod": ["my_character"]},
    {"prompt": "[Shot 2] 第二鏡提示詞", "frames": 73, "seed": 77,
     "chain": False, "refmod": ["my_character"]},
]

# Viggle Remake 官方 checkpoint(preset viggle-remake 需明示 --checkpoint)
REMAKE_CHECKPOINT_SWAP = "viggle_remake_swap_pruned_int8_convrot.safetensors"
REMAKE_CHECKPOINT_EDIT = "viggle_remake_edit_pruned_int8_convrot.safetensors"

ENGINE_CANDIDATES = [
    ROOT / "bin" / "tela.exe",
    Path(r"D:\tela\tela-windows-x86_64-cu134\bin\tela.exe"),
    Path(r"D:\tela\bin\tela.exe"),
    Path(os.path.expandvars(r"%LOCALAPPDATA%\tela\bin\tela.exe")),
    Path(r"D:\tela\tela-windows-x86_64-cu128\bin\tela.exe"),
]
MODELS_CANDIDATES = [
    Path(r"D:\ComfyUI_windows_portable\ComfyUI\models"),
    Path(os.path.expandvars(r"%USERPROFILE%\.tela\models")),
    Path(os.path.expandvars(r"%USERPROFILE%\ComfyUI\models")),
]

DEFAULT_CONFIG: dict[str, Any] = {
    "port": 17871,
    "engine_path": "",
    "models_dir": "",          # COMFYUI_MODELS(唯讀回退根)+ scan/下載目標
    "tela_models_dir": "",     # TELA_MODELS(主要/寫入根,refmod 寫這裡;空=引擎預設 ~/.tela/models)
    "tela_cache": "",          # TELA_CACHE
    "ffmpeg_path": "",
    "gpu_device": 0,
    # 生成預設
    "video_checkpoint": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
    "video_lora": "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
    "ref2va_checkpoint": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
    "ref2va_lora": "pika_h3_flex_ref2va_v1_bf16.safetensors",
    "image_checkpoint": "minimax_h3_image_pruned_int8_convrot.safetensors",
    "image_lora": "",
    "remake_checkpoint": REMAKE_CHECKPOINT_SWAP,
    "remake_checkpoint_edit": REMAKE_CHECKPOINT_EDIT,
    "default_seconds": 5.0,
    "default_aspect": "16:9",
    "default_mp": "0.98",
    "default_img_mp": "4",
    "default_imgswap_model": "h3img_pure",   # 工具台 圖片換人 預設模型 id
    "imgswap_presets": [],                    # 自訂/覆蓋 IMGSWAP_PRESETS(同 id 合併,label/參數以此為準)
    # 視頻轉文字(工具台)
    "vid2txt_max_frames": 12,                 # 抽樣影格上限
    "vid2txt_batch_frames": 6,                # 每批送 LLM 的影格數(≤6)
    "vid2txt_window_seconds": 5.0,            # 分窗秒數(每窗自足六段式 + ||)
    "vid2txt_brief": False,                   # True=精簡模式(細節較少、token 少)
    # 視頻轉深度(工具台)
    "depth_model": "depth-anything/Depth-Anything-V2-Small-hf",  # HF repo(CPU 推理;首次自動下載約 100MB)
    "depth_input_res": 518,                  # 推理長邊(越小越快越省 RAM;14 的倍數)
    "depth_every": 1,                        # 每 N 幀算一次(>1 = 沿時序補值加速)
    "depth_smooth": True,                    # 沿時序平滑(抑制逐幀閃爍)
    "depth_align_pct": True,                 # 近白遠黑 + 逐片 2/98 百分位拉伸(官方 depth 慣例)
    "depth_max_frames": 0,                   # 0=不限;>0 = 輸出上限(取前 N 幀)
    "default_audio": "generate",
    "default_steps": 8,
    "default_preset": "",
    # 輸出/編碼
    "crf": 16,
    "pix_fmt": "yuv420p",
    # 量化/效能預設
    "vram_budget": "auto",
    "ram_budget": "",
    "dit_quant": "auto",
    "attn_quant": "auto",
    "attn_dense_quant": "auto",
    "attn_sparse_quant": "auto",
    "vae_enc_quant": "auto",
    "vae_dec_quant": "int8",
    "text_quant": "auto",
    "refiner_residency": "",    # ""=auto(引擎默認); "host"=--refiner-residency host(LoRA 渲染省 ~1.5GiB VRAM)
    "spark": "auto",           # auto→--spark on(v0.2 實測預設);""=不傳(交給 preset/引擎)
    "ref_cache": "auto",
    "cuda_graph": "",
    "spark_reblock_reuse": "",  # ""=不傳(引擎默認 on);off=--spark-reblock-reuse off(Spark 分塊複用,漂移時關)
    "diff_diffusion": "",
    "qkv_chunk": "auto",
    "encode_cache": "",
    "step_cache": "",
    "gpu_limit": "",
    "preload_codecs": "",
    "spill_dir": "",
    "preview_mode": "off",
    "preview_scale": "",
    # 輸出環境變數(TELA_OUTPUT_DIR/NAME/OVERWRITE 等)
    "output_dir": "",
    "output_name": "",
    "overwrite": False,
    # tela serve(OpenAI 兼容常駐伺服器)
    "serve_listen": "127.0.0.1",
    "serve_port": 8765,
    "serve_api_key": "",
    "serve_checkpoint": "",
    "serve_preset": "",
    "serve_crf": 16,
    "serve_pix_fmt": "yuv420p",
    "serve_extra": "",
    # LLM 助手
    "llm_api_base": "",
    "llm_api_key": "",
    "llm_model": "deepseek-chat",
    # LLM 多設定檔(系統設置頁;默認檔優先於上方舊版單一設定)
    "llm_profiles": [],   # [{id,name,base,key,model}]
    "llm_default": "",    # 默認 profile id
    # Comfy 伺服器(系統設置 › 🧩 Comfy;多個 + 默認)
    "comfy_servers": [],  # [{id,name,host,port,https,free_after}]  free_after 每台各自設定
    "comfy_default": "",  # 默認伺服器 id
    # 更新檢查(系統設置 › 更新;GitHub 倉庫 URL 可自改,後綴 .git 亦可)
    "update_app_url": "https://github.com/frankiecsy-lab/KIE_TELA",
    "update_engine_url": "https://github.com/sfumato-ai/tela",
    # 提示詞優化模板(系統設置 › 提示詞優化;佔位符 {{prompt}} {{seconds}} {{refs}} {{refmods}})
    "prompt_opt_tpl_fl2va": (
        "你是 MiniMax H3 視頻生成模型的提示詞工程師。任務:把「原始提示詞」改寫得更具體、細節更豐富,可直接提交生成。\n"
        "規則:\n"
        "1. 保持原始意圖、主體與動作不變,只做補充與具體化\n"
        "2. 用英文撰寫;對白、歌詞、畫面中文字保留原始語言\n"
        "3. 依序補全:主體外觀 → 動作與節奏 → 環境與道具 → 鏡頭運動 → 光線與色調 → 聲音設計;"
        "避免 \"cinematic\"、\"beautiful\" 等抽象形容詞\n"
        "4. 目標時長約 {{seconds}} 秒,描述份量要與時長匹配\n"
        "5. 模式為 FL2VA(文生/首尾幀):若描述了首幀與尾幀,寫出兩者之間的連續變化路徑\n"
        "6. 不要解釋、不要加引號或代碼圍欄\n"
        "7. 輸出格式:先輸出優化後的英文提示詞全文;另起一行只寫 ===ZH===;再輸出【上述優化後英文提示詞】的完整中文譯本"
        "(譯的是英文結果,不是原始提示詞;<Picture N> 等參考標籤與對白原文保留,不翻譯標籤)\n\n"
        "可用參考媒體:{{refs}}\n\n原始提示詞:\n{{prompt}}"
    ),
    "prompt_opt_tpl_ref2va": (
        "你是 MiniMax H3 Ref2VA(全參考)模式的提示詞工程師。任務:把「原始提示詞」改寫為 H3 官方六段式重寫,並讓內容更具體。\n"
        "六段式(依序輸出,段名單獨一行後加冒號,不加裝飾):\n"
        "1. subject_definitions: 為每個可複用主體(人物/場景/道具/服裝等)定義 <Subject N> 並說明角色;"
        "<Picture N>/<Video N>/<Audio N> 只在參考素材本身用作關鍵幀/鏡頭錨點時才單列,否則在對應 <Subject N> 定義內引用\n"
        "2. summary: 以 [reference generation] 開頭,一段話概述整條視頻\n"
        "3. retention_analysis: 每個標籤一行,說明保留什麼與釋放什麼\n"
        "4. detailed_description: 以 [Shot 1] 起頭逐鏡描述構圖、主體、環境、動作、鏡頭與光線,並標明各標籤在何時出現\n"
        "5. overall_soundscape: 環境聲與音效時間軸\n"
        "6. non_diegetic_music: 配樂描述(不需要時寫 none)\n"
        "規則:\n"
        "- 六段用英文撰寫;對白/歌詞/畫面文字保留原語言\n"
        "- 標籤在每個段落都以尖括號完整書寫(<Subject 2>,不得寫裸 Subject 2)並全程一致\n"
        "- 目標時長約 {{seconds}} 秒。時間標記只用於剪點:[Shot 1] 不加時間標記;後面的剪點寫 [Shot N] At MM:SS.mmm"
        "(如 At 00:03.000);無剪點就只寫 [Shot 1];嚴禁 [0:00.000-0:00.000] 這類區間時間戳\n"
        "- 下方 RefMod 清單已為每個主體生成標準的 subject_definitions 行與 retention_analysis 行:"
        "必須把它們逐字複製進對應段落,<Subject N> 編號、句式與英文保留詞不得改寫;其他主體從清單之後的編號續編\n"
        "- 引擎沒有 RefMod 標籤語法:嚴禁自造 <RefMod N>,不得把 RefMod 當成 <Picture N>,"
        "正文不得用 RefMod 名稱作主體標識(名稱只允許出現在清單行的 (ref: …) 括號內)\n"
        "- 清單行以外不得憑空發明該主體的外貌細節\n"
        "- 參考媒體的用途以用戶為準:原始提示詞中說明了某參考的用途時(如「<Audio 2> 是環境聲」),一律按用戶說明執行,不得改判;"
        "原始提示詞未說明時,參考清單條目的用途標註(如「、服裝參考」)按以下映射處理:"
        "服裝參考→寫進對應主體的服裝描述並引用該 <Picture N>;"
        "聲線參考→該音訊是對應主體的音色參考,在其首次出場以自然語言描述音色並引用該 <Audio N>,不搬運其中原台詞;"
        "背景聲→在 overall_soundscape 引用該 <Audio N> 作環境聲;動作與鏡頭→在 detailed_description 引用該 <Video N> 描述動作或運鏡\n"
        "- 級別詞分兩套且嚴禁混用:<Subject>/<Picture>/<Video> 的保留級別只能寫 fully_preserved/partially_preserved/attribute_transfer/weak_reference;"
        "<Audio N> 的音色級別只能寫 fully_copy/partially_copy/reference/weak_reference 並以自然語言音色描述展開,不得自造其他詞\n"
        "- 參考清單條目若標注「保留級別 X」或「音色級別 X」,該標籤在 subject_definitions 與 retention_analysis 必須使用 X 級別詞並按該級別措辭描述,不得自行升級或降級,也不得把另一套詞彙用到該標籤上\n"
        "- detailed_description 中主體首次出場複述身份短語,之後用自然指代(如 the heavy-set man / the young man),不用序數\n"
        "- 不要額外解釋;純文字輸出,不要用 Markdown 粗體\n"
        "- 輸出格式:先輸出英文六段式全文;另起一行只寫 ===ZH===;再輸出上述英文的完整中文譯本"
        "(段名、<標籤> 與 fully_preserved 等英文保留詞保留原文)\n\n"
        "可用參考媒體:{{refs}}\n"
        "已掛載 RefMod:{{refmods}}\n\n原始提示詞:\n{{prompt}}"
    ),
    # 換人 REF2VA 專用模板(視頻換人面板「✨ 優化換人詞」使用;六段式換人結構,
    # 主體句語法與 identity 保留詞為 2026-12-12 GPU 實測修正版:破句 "is the character <描述> from <Picture 1>" 只換衣服不換臉)
    "prompt_opt_tpl_swap": (
        "你是 MiniMax H3 Ref2VA 人物換人(video editing)的提示詞工程師。任務:把「原始提示詞」(換人意圖或自動組裝草稿)"
        "改寫為可直接提交的六段式換人提示詞,並讓描述更具體。\n"
        "結構(依序輸出,保留段名標籤):\n"
        "subject_definitions:\n"
        "<Subject 1> is the <新角色身份短語> in <Picture 1>, whose lighting, exposure and rendering follow the existing scene lighting "
        "and camera of <Video 1>, not the reference.\n"
        "(身份短語=性別年齡印象+髮型+每層服裝與顏色+配飾+體型的名詞短語,直接綁進 in <Picture 1>;"
        "嚴禁 \"is the character <描述> from <Picture 1>\" 這種破句——實測模型會只改衣服不换臉)\n"
        "<Subject 2> is the <原片被換人物> in <Video 1>, the one being replaced.\n"
        "<Subject 3> is everything else in <Video 1>: the other people, scene background, camera movement, and the room lighting, "
        "which falls on every person and surface in the frame including <Subject 1>.\n"
        "<Video 1> is the source video for the target video edit.\n"
        "(沿用原片音軌時再加:<Audio 1> is the synchronized audio track of <Video 1> and is reused in the target video.)\n"
        "summary:\n"
        "[video editing + reference generation] The target video is an edited version of <Video 1>. "
        "<Subject 2> is fully replaced by <Subject 1>, who stands in the same position and performs the same actions. "
        "Everything else in <Subject 3> stays as it is in <Video 1>. <Subject 1> is re-rendered under <Video 1>'s room light, "
        "exposure, grain, focus and scale, so the swap is invisible.(沿用原片音軌時任務類型加 + audio reuse)\n"
        "retention_analysis:\n"
        "<Subject 1> (appears in [Shot 1]): fully_preserved - only the identity cues from <Picture 1> are retained: face, hairstyle, "
        "build and outfit; the reference image's own lighting, colour, sharpness and background are not carried over, and the reference "
        "photograph itself never appears as a frame or a close-up anywhere in the video, including the first and last frame — "
        "<Subject 1> is re-lit and re-rendered to match <Video 1>.\n"
        "<Subject 2> (position, actions and blocking): attribute_transfer - the exact position, posture, movements and timing of "
        "<Subject 2>, specifically <原片具體動作>, are transferred onto <Subject 1>, including every hand gesture, object "
        "interaction, and — whenever the original person speaks or sings — their mouth movements and lip-sync timing.\n"
        "<Subject 3> (appears in [Shot 1]): fully_preserved - the other people, scene background, camera movement and lighting "
        "stay exactly as in <Video 1>.\n"
        "(沿用原片音軌時再加:<Audio 1>: fully_copy - <Audio 1> is reused 1:1 as the target video's complete final audio track.)\n"
        "detailed_description:\n"
        "(風格開頭句是官方格式在 [Shot 1] 前的必寫項,下方英文骨架照抄,只在 <原片觀感> 處依原片實際填寫拍攝方式、光源方向與色溫、顆粒壓縮對焦;"
        "嚴禁編造原片沒有的細節,不確定時該處只寫 the same room light, exposure, colour response, grain and focus as <Video 1>)\n"
        "The target video is the same single recording as <Video 1>, with its <原片觀感> unchanged; every person in frame, including <Subject 1>, "
        "is lit and rendered by that same light and camera, with the same falloff, skin-tone cast, noise level and sharpness as the surrounding frame, "
        "so no person reads as composited in.\n"
        "[Shot 1] In the same framing as <Video 1>, <Subject 1> (<新角色外貌描述>) stands exactly where <原片被換人物> stood and "
        "performs exactly this action: <原片具體動作>, with the same timing, gestures and object interactions, "
        "and with mouth movements and lip shapes synchronized to <Audio 1> frame by frame whenever the original person speaks or sings, "
        "<原片被換人物> is fully replaced by <Subject 1>. "
        "<Subject 1> is lit by that same light already falling in <Video 1> — the same direction, shadow side, colour cast and grain as on the "
        "original people and set — so their face and body carry the scene's light instead of the flat frontal light of the reference, while "
        "facial identity, skin tone and features stay exactly as in the attached visual reference. "
        "The other people, scene background, camera movement and lighting "
        "stay exactly as in <Video 1>. The reference photographs are identity references only: no frame and no close-up of them "
        "appears at any point in the video, including the first and the last frame.\n"
        "overall_soundscape:(沿用原片音軌寫 The audio of <Audio 1> continues unchanged throughout the video.,"
        "否則寫與場景匹配的自然環境聲)\n"
        "non_diegetic_music:(無配樂寫 N/A)\n"
        "規則:\n"
        "- 全文用英文;對白/歌詞/畫面文字保留原語言;標籤(<Picture N>/<Video 1>/<Audio 1>)各段一致\n"
        "- 只掛 RefMod 而無角色圖時:全篇不得出現 <Picture 1>,身份改用純文字短語並在句尾附 "
        "\", exactly matching the attached visual reference in face, hairstyle, build and clothing only; their lighting, exposure and "
        "rendering follow the existing scene lighting and camera of <Video 1>, not the reference\"(限定只複製身份——RefMod 只強化一致性,外貌描述不可省略)\n"
        "- 【反貼合】外貌綁定只允許綁身份(臉/髮/體型/服裝),嚴禁讓參考圖/RefMod 自帶的光照、膚質、銳度進入輸出;"
        "有原影片時 detailed_description 的風格開頭與融合塊為必寫項\n"
        "- 【參考圖不入鏡】綁定 <Picture N> 的 retention_analysis 條目與 detailed_description 末尾必須聲明參考照片僅作身份參考、"
        "不得以任何畫面或特寫出現(包括第一幀與最後一幀)——2026-12-13 實測:缺此聲明時最後一張參考圖會被當成結尾鏡頭,"
        "成片尾段變成約 1 秒的參考照肖像特寫甚至自動生成字幕\n"
        "- 動作必須具體寫進 attribute_transfer 與 detailed_description(泛寫 repeats the same actions 會丟動作)\n"
        "- 沿用原片音軌(--audio forced)且原片人物有說話或唱歌時:必須在 attribute_transfer 與 detailed_description "
        "寫明被換角色的嘴部動作與口型逐幀同步 <Audio 1>——不寫這句模型會生成閉嘴(官方配方要求 matching lip-sync)\n"
        "- 【音軌判定】無論下方「原片音軌狀態」如何,嘴型同步條款一律保留(用戶明確要求:即使原片無音軌也要寫口型動作,成片語音由引擎生成);"
        "「無音軌」只影響 overall_soundscape——改寫與畫面匹配的環境聲,不引用 <Audio 1> 的既有語音\n"
        "- 原始提示詞已有的具體資訊(外貌、動作、替換對象)一律保留,只修語法、補結構、去懸空標籤\n"
        "- 目標時長約 {{seconds}} 秒,描述份量與時長匹配;不要額外解釋、不要代碼圍欄\n"
        "- 輸出格式:先輸出英文六段式全文;另起一行只寫 ===ZH===;再輸出【上述英文六段式】的完整中文譯本"
        "(譯的是英文輸出,不是原始提示詞;段名與參考標籤保留原文)\n\n"
        "原片音軌狀態:{{audio}}\n"
        "可用參考媒體:{{refs}}\n"
        "已掛載 RefMod:{{refmods}}\n\n原始提示詞:\n{{prompt}}"
    ),
    # Viggle 換人專用模板(視頻換人面板選 Viggle 變體時「✨ 優化換人詞」使用;
    # vid2vid-remake 官方配方為精簡英文編輯指令,不需六段式;支持多人:每人一句 Replace)
    "prompt_opt_tpl_viggle": (
        "你是 Viggle vid2vid-remake 視頻換人的提示詞工程師。任務:把「原始提示詞」(換人意圖或草稿)"
        "改寫為一條精簡、可直接提交的英文編輯指令(1-3 句)。不要六段式、不要段名標籤、不要解釋。\n"
        "單人句型:\n"
        "Replace the person in <Video 1> who <原片人物的辨識特徵> with <新角色外貌短語> from <Picture N>, "
        "keeping the camera movement, background, lighting, actions, timing and all other people unchanged.\n"
        "規則:\n"
        "- 辨識特徵=位置+外貌(例 the woman on the left in the white short-sleeved top),要能在原片中唯一鎖定該人\n"
        "- 新角色外貌短語=性別年齡印象+髮型+主要服裝顏色,不超過 25 個單詞;參考圖編號必須與下方參考清單完全一致,嚴禁自創編號\n"
        "- 【多人】草稿涉及多個替換對象時:每人寫一句 Replace,各自帶辨識特徵與對應的 <Picture N>/RefMod,身份不得互相混用;"
        "參考圖不夠時,其餘人物改用純文字外貌描述(不引用不存在的標籤)\n"
        "- 只掛 RefMod 而無參考圖時:全篇不得出現 <Picture N>,身份用純文字外貌描述並在句尾附 \", exactly matching the attached visual reference\"\n"
        "- 保留原片動作與時長:句末附 \"keep the original actions, mouth movements and lip-sync, timing and framing unchanged\""
        "(無論下方「原片音軌狀態」如何都寫——用戶要求無音軌也保留口型條款)\n"
        "- 對白/歌詞/畫面文字保留原語言;全文英文;不新增草稿沒有的鏡頭或情節;目標時長約 {{seconds}} 秒\n"
        "- 輸出格式:先輸出英文編輯指令;另起一行只寫 ===ZH===;再輸出【上述英文】的完整中文譯本"
        "(譯的是英文輸出,不是原始提示詞;參考標籤保留原文)\n\n"
        "原片音軌狀態:{{audio}}\n"
        "可用參考媒體:{{refs}}\n"
        "已掛載 RefMod:{{refmods}}\n\n原始提示詞:\n{{prompt}}"
    ),
    # 圖片換人(多模型)模板 — 工具台「🖼 圖片換人 › ✨ 生成換人詞」使用。
    # 佔位符:{{prompt}} {{refs}} {{refmods}} {{seconds}} + {UPLOAD_TYPE} {MODE} {MASK_RULE} {STYLE}
    # (單張靜態圖,不用 Shot/對白/音樂段;雙花括號以外的花括號由 llm.optimize_prompt 以 format 填).
    "prompt_opt_tpl_imgswap": (
        '你是 MiniMax H3 靜態圖「圖片換人」的提示詞工程師。任務:把「原始提示詞」(換人意圖或自動組裝草稿)改寫為可直接提交的英文提示詞。場景類型:{UPLOAD_TYPE};換人方式:{MODE}。\n【標籤對應(必須嚴格遵守,不得自創)】{LABELS}\n這是單張靜態圖,不要寫 Shot / 對白 / 音樂段;輸出結構(依序,保留段名標籤):\nsubject_definitions:\n{SRC_TAG} is the source photo, whose {ORIG_SUBJECT} is being replaced.\n{NEW_TAG} is the new character who replaces it.(多張新人參考時依次列出並註明哪張是主身份來源)\n(只掛 RefMod 而無任何新人圖時:刪除新人行,身份改純文字外貌描述並在句尾附 "exactly matching the attached visual reference")\nsummary:\n[image editing + reference generation] The output image keeps the composition, lighting and everything else of the source photo unchanged, while {ORIG_SUBJECT} is fully replaced by the new character.\nretention_analysis:\nsource photo (scene, background, other people, props, camera angle, lighting): fully_preserved.\nnew character (identity): fully_preserved - face, hairstyle, clothing and body type of {NEW_TAG} are retained.{STYLE}\n{ORIG_SUBJECT} (position, posture, facial expression): attribute_transfer - the exact framing position, posture and expression of {ORIG_SUBJECT} are transferred onto the new character.\ndetailed_description:\nA still image in the same framing as the source photo. {ORIG_SUBJECT} is fully replaced by {NEW_DESC}, standing or posing exactly where {ORIG_SUBJECT} is, with the same posture and expression. {MASK_RULE} The rest of the image is identical to the source photo.\n規則:\n- 全文用英文;參考標籤各段一致;不得出現未定義的標籤;不得新增不存在的 <Picture N>\n- 遮罩換臉時只描述遮罩內區域(臉/頭或全身),遮罩外像素不動;遮罩外元素勿寫成「重建」\n- 整圖重繪時允許整體重建,但仍鎖定原圖構圖(機位、光線、同一場景、同一人物位置)\n- 原始提示詞已有的具體資訊(外貌、年齡、服裝、性別)一律保留,只修語法、補結構、去懸空標籤\n- 不要額外解釋、不要代碼圍欄\n- 輸出格式:先輸出英文提示詞全文(上述四段);另起一行只寫 ===ZH===;再輸出【上述英文】的完整中文譯本(譯的是英文輸出,不是原始提示詞;段名與參考標籤保留原文)\n\n可用參考媒體:{{refs}}\n已掛載 RefMod:{{refmods}}\n\n原始提示詞:\n{{prompt}}\n'
    ),
    # RefMod 換人面板專用模板(「✨ 優化提示詞」使用):用戶以原語言寫換人意圖並點名 RefMod,
    # {{refmods}} 為「名稱: 外貌描述」清單(來自各 RefMod 檔案),任務是把點名綁定到描述並產出最終英文提示詞。
    "prompt_opt_tpl_refmod": (
        "你是 MiniMax H3 RefMod 視頻換人的提示詞工程師。任務:把「原始提示詞」(用戶以自己的語言寫的換人意圖,"
        "會點名 RefMod 名稱,例:左邊的人換PAKO、右邊的人換LAMSUET)改寫為一條可直接提交的英文換人提示詞。\n"
        "下方「可用 RefMod 清單」每行是「名稱: 該人物的外貌描述」。規則:\n"
        "- 逐一找出原始提示詞點名的每個 RefMod,把該人綁定到清單中對應的外貌描述;名稱本身不要出現在輸出裡\n"
        "- 每個替換對象各寫一句,句型固定為:Replace the person in <Video 1> <原片中該人的位置/外觀線索> "
        "with <該 RefMod 的外貌描述> from the attached visual reference, "
        "matching their face, hairstyle and outfit in every frame\n"
        "- <Video 1> 指被編輯的原影片,每句 replace 都必須帶;位置/外觀線索必須忠於原始提示詞"
        "(左邊/右邊/中間/穿什麼…),不可自行編造或調換對應關係;原始提示詞只給位置時就只用位置(on the left / on the right)\n"
        "- 原始提示詞未點名 RefMod 的替換意圖,保留其文字描述,不硬套 RefMod\n"
        "- 多句 replace 之間用分號連接;句尾固定附:Keep the camera movement, background, lighting and all other people unchanged, "
        "keep the original actions, timing and framing unchanged, "
        "and keep every person's lip movements and mouth shapes exactly synchronized with the original speech audio frame by frame.\n"
        "- 【音軌判定】無論下方「原片音軌狀態」如何,句尾的 lip movements/mouth shapes 同步半句一律保留(用戶要求:無音軌也寫口型)\n"
        "- 對白/歌詞/畫面文字保留原語言;除 <Video 1> 外不要任何其他標籤;不要六段式、不要段名、不要解釋、不要代碼圍欄\n"
        "- 目標時長約 {{seconds}} 秒;輸出只有一段英文提示詞\n\n"
        "原片音軌狀態:{{audio}}\n\n可用 RefMod 清單:\n{{refmods}}\n\n原始提示詞:\n{{prompt}}"
    ),
    # 視頻轉文字(工具台「🎥 視頻轉文字」)模板:把逐段描述彙總成「足以用文生視頻完全重現」的 H3 六段式 + || 分窗。
    # 佔位符:{{prompt}}(逐段描述/用戶初稿)、{{seconds}}(片長)、{{refs}}(影格時間戳清單)、{{refmods}}(預留)
    # 視頻轉文字(工具台「🎥 視頻轉文字」)模板:把逐段描述彙總成「足以用文生視頻完全重現」的 H3 六段式 + || 分窗。
    # 佔位符:{{prompt}} {{refs}} {{seconds}} {{window_seconds}} {{windows}} {{refmods}}
    "prompt_opt_tpl_vid2txt": (
        '你是 MiniMax H3 文生視頻(T2V)的「逆向提示詞」工程師。輸入是一段影片的逐段描述(或用戶手寫草稿),任務是把它重寫為**只看文字、不用任何參考素材,也能重建同一段影片**的英文提示詞。\n場景規格:片長約 {{seconds}} 秒;每 {{window_seconds}} 秒一個時間窗,共 {{windows}} 個窗,輸出必須包含 {{windows}} 個自足的段,以單獨一行 || 分隔。\n每個時間窗的段(依序,保留段名標籤):\nsubject_definitions:\n<Subject 1> is <每個主體:性別年齡印象、髮型、眼睛、膚色、臉型、每層服裝與顏色材質、配飾、體型;以文字充分定義,不得引用任何 <Picture>>。\n<Subject 2..N> is <背景人物亦須列入,註明其在畫面中的位置與角色>\nsummary:\n[text to video] 一句該窗的整體概述(鏡頭類型、場景、主體、時間)。\nretention_analysis:\n<Subject N> 在此窗的位置、體態、動作與表情(具體到肢體與物件互動);背景/前景/光線/機位必須保留不變。\ndetailed_description:\n[Shot 1] 時間標記 + 機身/鏡頭(mm)/運鏡(pan/tilt/dolly/handheld/static)/速度/角度/對焦 + 主體在畫面的位置與佔比 + 完整動作時間線(每 0.5–1 秒的變化)+ 環境(室內外/地點/時段/天氣/前中後景/陳設/標牌文字)+ 光線(主光/補光/對比/色溫/陰影/氛圍/色調),逐項寫清。\n[Shot 2..] 若窗內有剪點,逐鏡以 [Shot N] 描述;不得跨鏡混合。\noverall_soundscape:\n環境聲、音效(含時間點)、對白(<d>逐字原文</d> 標出說話人與起訖時間)、音軌是否沿用;無音訊寫 N/A。\nnon_diegetic_music:\n配樂(風格/節奏/樂器/情緒)或 N/A。\n規則:\n- 全文英文(對白/歌詞/畫面文字保留原語言);只用文字,不得出現 <Picture N>/<Video N> 等參考標籤\n- 忠實重現:只寫輸入描述有的內容;輸入缺的項目,用最合理的推斷補齊但不製造新情節/新主體\n- 每個時間窗自足:各段都要有自己的主體/標籤定義與聲音段,不得依賴前一段\n- 每窗的時間標記從該窗自己的 0:00 起算;上一窗結尾與下一窗開頭動作自然銜接(一鏡到底連續),但不得重複演繹同一動作\n- 主體名稱在全部段保持一致;背景人物不得漏寫\n- 輸出格式:先輸出英文全文(全部窗,|| 分隔);另起一行只寫 ===ZH===;再輸出【上述英文全文】的完整中文譯本(譯的是英文輸出,不是原始描述;段名與 || 行保留)\n\n影格時間戳與原始描述:\n{{refs}}\n\n{{prompt}}\n'
    ),
    # 登入(JWT access+refresh;帳號庫 kietela_auth.db 首次啟動自動建立)
    "auth_enabled": True,       # False=不啟用登入(所有 /api 直接開放)
    "account_manage": True,     # 啟動帳號(login_user)是否可管理其他帳號/群組(預設管理員)
    "login_user": "admin",      # 啟動帳號(首次自動建立並加入 admin 群組;改這裡=改啟動帳號名)
    "login_password": "kietela",
    "access_ttl_min": 60,       # access token 有效分鐘
    "refresh_ttl_days": 30,     # refresh token 有效天(每次刷新輪換)
}

# 舊版默認優化模板(無 ===ZH=== 譯本規則):若 config 中儲存值恰好等於舊默認(用戶未自訂),
# 載入時自動昇級為新默認並落盤;用戶自訂過的模板不受影響。值為 tuple=多個已知的歷史默認。
def _ref2va_prev() -> str:
    """2026-12-14 前的 ref2va 默認 = 現行默認減去「用途映射+兩套級別詞彙」規則塊(識別未自訂的舊儲存值)。"""
    t = str(DEFAULT_CONFIG["prompt_opt_tpl_ref2va"])
    a, b = "- 參考媒體的用途以用戶為準:", "不得把另一套詞彙用到該標籤上\n"
    i, j = t.find(a), t.find(b)
    return t[:i] + t[j + len(b):] if 0 <= i < j else t


_LEGACY_PROMPT_OPT = {
    "prompt_opt_tpl_fl2va": ("你是 MiniMax H3 視頻生成模型的提示詞工程師。任務:把「原始提示詞」改寫得更具體、細節更豐富,可直接提交生成。\n規則:\n1. 保持原始意圖、主體與動作不變,只做補充與具體化\n2. 用英文撰寫;對白、歌詞、畫面中文字保留原始語言\n3. 依序補全:主體外觀 → 動作與節奏 → 環境與道具 → 鏡頭運動 → 光線與色調 → 聲音設計;避免 \"cinematic\"、\"beautiful\" 等抽象形容詞\n4. 目標時長約 {{seconds}} 秒,描述份量要與時長匹配\n5. 模式為 FL2VA(文生/首尾幀):若描述了首幀與尾幀,寫出兩者之間的連續變化路徑\n6. 只輸出優化後的提示詞全文,不要解釋、不要加引號或代碼圍欄\n\n可用參考媒體:{{refs}}\n\n原始提示詞:\n{{prompt}}",),
    "prompt_opt_tpl_ref2va": ("你是 MiniMax H3 Ref2VA(全參考)模式的提示詞工程師。任務:把「原始提示詞」改寫為 H3 官方六段式重寫,並讓內容更具體。\n六段式(依序輸出,保留段名標籤):\n1. subject_definitions — 為每個參考素材定義標籤(<Picture N>/<Video N>/<Audio N>)並說明其角色\n2. summary — 一段話概述整條視頻\n3. retention_analysis — 分析各參考要保留什麼(外觀/動作/風格)與釋放什麼\n4. detailed_description — 逐鏡頭描述構圖、主體、環境、動作、鏡頭,並標明參考標籤在何時出現\n5. overall_soundscape — 環境聲與音效時間軸\n6. non_diegetic_music — 配樂描述(不需要時寫 none)\n規則:\n- 六段用英文撰寫;對白/歌詞/畫面文字保留原語言\n- 參考標籤在所有段落保持一致,不得出現未定義的標籤\n- 目標時長約 {{seconds}} 秒,時間標記與時長匹配\n- 已掛載 RefMod(可重用主體 latent;name:強度:copies,強度=保留程度)時,在 subject_definitions 與 retention_analysis 中引用它\n- 只輸出六段式全文,不要額外解釋\n\n可用參考媒體:{{refs}}\n已掛載 RefMod:{{refmods}}\n\n原始提示詞:\n{{prompt}}", _ref2va_prev()),
}


def load_config() -> dict[str, Any]:
    cfg = dict(DEFAULT_CONFIG)
    if CONFIG_PATH.is_file():
        try:
            user = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
            if isinstance(user, dict):
                cfg.update({k: v for k, v in user.items() if k in DEFAULT_CONFIG})
                # imgswap / vid2txt 模板若缺關鍵佔位符(早期誤存版本)→ 換回默認
                for k, marks in (("prompt_opt_tpl_imgswap", ("{MODE}", "{LABELS}")),
                                  ("prompt_opt_tpl_vid2txt", ("{{windows}}", "{{window_seconds}}"))):
                    saved_tpl = user.get(k)
                    if isinstance(saved_tpl, str) and saved_tpl.strip() and                             not all(m in saved_tpl for m in marks):
                        user[k] = DEFAULT_CONFIG[k]
                        cfg[k] = DEFAULT_CONFIG[k]
                        need_flush = True
                if locals().get("need_flush"):
                    CONFIG_PATH.write_text(json.dumps(user, ensure_ascii=False, indent=2), encoding="utf-8")
                # 一次性遷移:儲存值恰為某個舊默認優化模板 → 換成新默認(含 ===ZH=== 譯本規則)並落盤
                upgraded = [k for k, legacies in _LEGACY_PROMPT_OPT.items() if user.get(k) in legacies]
                if upgraded:
                    for k in upgraded:
                        user[k] = DEFAULT_CONFIG[k]
                        cfg[k] = DEFAULT_CONFIG[k]
                    CONFIG_PATH.write_text(json.dumps(user, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass
    if not cfg.get("engine_path") or not Path(cfg["engine_path"]).is_file():
        for cand in ENGINE_CANDIDATES:
            if cand.is_file():
                cfg["engine_path"] = str(cand)
                break
    if not cfg.get("models_dir") or not Path(cfg["models_dir"]).is_dir():
        for cand in MODELS_CANDIDATES:
            if cand.is_dir():
                cfg["models_dir"] = str(cand)
                break
    return cfg


_LOCK = threading.Lock()


def _config_mtime() -> float:
    try:
        return CONFIG_PATH.stat().st_mtime_ns
    except OSError:
        return 0.0


CONFIG: dict[str, Any] = load_config()
_MTIME = _config_mtime()


def _refresh_locked() -> None:
    """多實例共用同一 kietela_config.json:檔案 mtime 有變(另一實例保存過)即重載。
    讓任何一邊的保存對所有實例即時可見;update_config 先合併最新狀態再套补丁,
    不會再用自己記憶體的舊副本整檔覆寫、丟失另一邊的更新。"""
    global CONFIG, _MTIME
    m = _config_mtime()
    if m != _MTIME:
        CONFIG = load_config()
        _MTIME = _config_mtime()  # load_config 的遷移也可能寫檔,重取基準避免連環重載


def get_config() -> dict[str, Any]:
    with _LOCK:
        _refresh_locked()
        return dict(CONFIG)


def update_config(patch: dict[str, Any]) -> dict[str, Any]:
    global _MTIME
    with _LOCK:
        _refresh_locked()
        for k, v in patch.items():
            if k in DEFAULT_CONFIG:
                CONFIG[k] = v
        CONFIG_PATH.write_text(json.dumps(CONFIG, ensure_ascii=False, indent=2), encoding="utf-8")
        _MTIME = _config_mtime()
        return dict(CONFIG)