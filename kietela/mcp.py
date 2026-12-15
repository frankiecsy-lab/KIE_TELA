# -*- coding: utf-8 -*-
"""KIETELA MCP:JSON-RPC 2.0 (Streamable HTTP) 工具註冊與派發。

v0.3.0:完整對照官方說明書 — 21 個工具(生成四式 video/image/swap/upscale、
潜空间 request、RefMod 編譯/列表/刪除、quantize、presets、serve 起/停/狀態、
下載目錄/下載、任務與作品庫、完整日誌)。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from . import downloader, engine, library, logdb, serve
from .config import (APP_NAME, APP_VERSION, AUDIO_CHOICES, KNOTS_PRESETS,
                     MP_LADDER, MULTISTEP_SAMPLERS, NEW_ENGINE_FEATURES,
                     QUANT_PART_CHOICES, RETENTION_CHOICES, SAMPLERS, get_config)
from .jobs import QUEUE

# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------
GEN_VIDEO_SCHEMA = {
    "type": "object",
    "properties": {
        "prompt": {"type": "string", "description": "影片提示詞(Ref2VA 建議六段式結構;中英文皆可)"},
        "prompt_neg": {"type": "string", "description": "負面提示詞(可選)"},
        "submode": {"type": "string", "enum": ["standard", "firstlast", "multiref"],
                    "default": "standard",
                    "description": "standard=T2V;firstlast=首尾幀 FL2VA;multiref=多參考(Ref2VA,≤9圖+多影片)"},
        "seconds": {"type": "number", "default": 5, "description": "時長(自動對齊 17k+5 幀 ≈24.8fps)"},
        "frames": {"type": "integer", "description": " explicit 幀數(覆蓋 seconds 換算)"},
        "aspect": {"type": "string", "enum": list(engine.ASPECTS.keys()), "default": "16:9"},
        "megapixels": {"type": "string", "enum": MP_LADDER, "default": "0.98"},
        "width": {"type": "integer", "description": "顯式寬(32 倍數;與 height 同用時覆蓋 aspect/megapixels)"},
        "height": {"type": "integer", "description": "顯式高(32 倍數)"},
        "seed": {"type": "integer", "default": -1},
        "audio": {"type": "string", "enum": AUDIO_CHOICES, "default": "generate"},
        "audio_file": {"type": "string", "description": "指定音軌檔(覆蓋 audio 模式)"},
        "ref_images": {"type": "array", "items": {"type": "string"},
                       "description": "multiref:參考圖絕對路徑,可附 :0.92mp 或 :736x1024 尺寸後綴(順序=<Picture N>)"},
        "ref_video": {"type": "string", "description": "multiref:參考影片絕對路徑(<Video 1>;可附 :Xmp)"},
        "ref_videos": {"type": "array", "items": {"type": "string"},
                       "description": "多條參考影片(<Video 1..K>;多影片預設 --audio generate)"},
        "first_frame": {"type": "string", "description": "firstlast:首幀圖片絕對路徑"},
        "last_frame": {"type": "string", "description": "firstlast:尾幀圖片絕對路徑"},
        "refmods": {"type": "array", "items": {"type": "string"},
                    "description": "--refmod <name|path>[:strength[:copies]](可重用主體 latent;none 清空)"},
        "checkpoint": {"type": "string", "description": "DiT checkpoint 檔名(預設依 submode 從設定取)"},
        "lora": {"type": "string", "description": "LoRA 檔名(none=停用)"},
        "loras": {"type": "array", "items": {"type": "object",
                  "properties": {"path": {"type": "string"}, "strength": {"type": "number"},
                                 "mode": {"type": "string", "enum": ["", "fold", "branch", "ref"]}}},
                  "description": "多條 LoRA(:fold 需 INT8/BF16 base;INT4/NVFP4 用 :branch)"},
        "preset": {"type": "string", "description": "官方 preset(anyflow2-ref2va / anyflow2-t2va / viggle-remake;preset 自帶模型參數)"},
        "steps": {"type": "integer", "description": "取樣步數(明確設定會覆蓋 preset)"},
        "sampler": {"type": "string", "enum": SAMPLERS,
                    "description": "取樣器(res_2s 為較新引擎功能);multistep 類分窗只能 pin"},
        "cfg": {"type": "number", "description": "CFG(蒸餾 LoRA/preset/DWD 用 1.0;分窗必須 1.0)"},
        "shift": {"type": "string", "description": "shift vid/aud(例 6/3、12/3)"},
        "knots": {"type": "string", "description": "knots csv(蒸餾調度;knots_presets 有官方速查)"},
        "vram_budget": {"type": "string", "default": "auto"},
        "window_mode": {"type": "string", "enum": ["auto", "custom", "off"], "default": "auto",
                        "description": "auto=單次全片;custom=自訂 window_frames/overlap;off=引擎自行分窗"},
        "window_frames": {"type": "integer"},
        "window_overlap": {"type": "integer"},
        "window_rope": {"type": "string", "enum": ["", "local", "global"]},
        "window_blend": {"type": "string",
                         "description": "auto|average|pin[:carry]|warmup[:steps[:carry]](multistep 取樣器只能 pin)"},
        "shots_file": {"type": "string", "description": "多鏡分鏡 JSON 檔路徑(--shots @file)"},
        "guides_file": {"type": "string", "description": "--guides <list.txt> 批次模式(每條 guide 一個輸出;不能與 --ref 影片併用)"},
        "crf": {"type": "integer", "default": 16, "description": "編碼品質 0..51(0=無損)"},
        "controlnet": {"type": "string",
                       "description": "結構控制權重(ControlNet-Union;隨引擎版本或檔名;須 dit=int8/bf16、不可分窗)"},
        "control_path": {"type": "string",
                         "description": "控制圖/影片絕對路徑(Depth 用近白遠黑灰階;可用 kietela_video_to_depth 先產)"},
        "control_strength": {"type": "number", "default": 1.0, "description": "控制強度(0..1+,預設 1)"},
        "control_start": {"type": "number", "default": 0.0, "description": "控制生效起始(0..1)"},
        "control_end": {"type": "number", "default": 1.0, "description": "控制生效結束(0..1;範圍外不再施加控制)"},
        "extra_args": {"type": "string", "description": "附加 tela CLI 參數(進階;shlex 分割)"},
    },
    "required": ["prompt"],
}

GEN_IMAGE_SCHEMA = {
    "type": "object",
    "properties": {
        "prompt": {"type": "string"},
        "prompt_neg": {"type": "string"},
        "megapixels": {"type": "string", "enum": ["1", "2", "4", "8", "16"], "default": "4"},
        "aspect": {"type": "string", "enum": list(engine.ASPECTS.keys()), "default": "1:1"},
        "seed": {"type": "integer", "default": -1},
        "steps": {"type": "integer", "default": 6},
        "ref_image": {"type": "string", "description": "可選人臉/主體參考圖絕對路徑(<Picture 1>)"},
        "refmods": {"type": "array", "items": {"type": "string"}},
        "checkpoint": {"type": "string", "description": "可選 H3-Image / FastH3 / Ostris checkpoint 檔名"},
        "lora": {"type": "string", "description": "LoRA 檔名(none=停用)"},
        "image_vae": {"type": "string", "enum": ["auto", "off"], "default": "auto",
                      "description": "auto=優先用 ostris 2D Image VAE;off=强制 3D Video VAE"},
        "canvas_path": {"type": "string", "description": "圖生圖/局部編輯底圖(可選,搭配 mask)"},
        "mask_path": {"type": "string", "description": "黑白遮罩(白=重繪)"},
        "denoise": {"type": "number", "description": "編輯強度 0..1(需 canvas)"},
        "facefix": {"type": "boolean", "description": "FaceFix 裁剪重繪(需 canvas+mask)"},
        "extra_args": {"type": "string"},
    },
    "required": ["prompt"],
}

GEN_IMGEDIT_SCHEMA = {
    "type": "object",
    "properties": {
        "image_path": {"type": "string", "description": "來源圖片絕對路徑"},
        "ops": {"type": "array", "items": {"type": "object"},
                "description": "依序套用:crop{x,y,w,h} / ratio{ratio,mode:cover|contain,long_edge} / scale{w,h} / rotate{deg} / flip{h,v} / pad{w,h,color} / format{ext}"},
        "ratio": {"type": "string", "description": "簡化入口:主流比例 1:1 / 4:5 / 9:16 / 16:9 / 3:2 / 2:3 / 21:9 …"},
        "mode": {"type": "string", "enum": ["cover", "contain"], "default": "cover"},
        "long_edge": {"type": "integer", "description": "長邊縮放到此像素(等比)"},
        "target_w": {"type": "integer"}, "target_h": {"type": "integer"},
        "ext": {"type": "string", "enum": ["png", "jpg", "webp"], "default": "png"},
        "quality": {"type": "integer", "default": 92},
        "title": {"type": "string"},
    },
    "required": ["image_path"],
}

GEN_CLIP_SCHEMA = {
    "type": "object",
    "properties": {
        "video_path": {"type": "string", "description": "來源影片絕對路徑"},
        "clips": {"type": "array", "items": {"type": "object", "properties": {
            "name": {"type": "string"}, "start": {"type": "number"}, "end": {"type": "number"}},
            "required": ["start", "end"]},
            "description": "多段裁切(秒);每段各自輸出"},
        "codec": {"type": "string", "enum": ["h264", "h265", "copy"], "default": "h264"},
        "crf": {"type": "integer", "default": 18},
        "merge": {"type": "boolean", "default": False, "description": "各段依序合併成一支"},
        "merge_name": {"type": "string", "default": "merged"},
        "title": {"type": "string"},
    },
    "required": ["video_path", "clips"],
}

GEN_SHOTS_SCHEMA = {
    "type": "object",
    "properties": {
        "video_path": {"type": "string", "description": "長影片絕對路徑(或 uploads/videos/downloads/shots 內檔名)"},
        "threshold": {"type": "number", "default": 0.30, "description": "場景切換門檻 0..1(越大越保守)"},
        "min_shot_seconds": {"type": "number", "default": 0.6, "description": "最短鏡長(秒),避免碎鏡"},
        "max_shots": {"type": "integer", "default": 80, "description": "最多鏡數(超出按分數保留)"},
        "codec": {"type": "string", "enum": ["h264", "h265", "copy"], "default": "h264",
                  "description": "copy=無損快切(邊界可能偏幾幀);h264/h265=精確重編"},
        "crf": {"type": "integer", "default": 18},
        "cuts": {"type": "array", "items": {"type": "number"},
                 "description": "手動切點(秒);提供時略過場景偵測"},
        "equal_segments": {"type": "integer", "default": 0,
                           "description": "強制等分 N 段(>1 時略過場景偵測)"},
        "copy_fallback": {"type": "boolean", "default": True,
                          "description": "codec=copy 且切點不對齊關鍵幀時自動改重編該段"},
        "title": {"type": "string"},
    },
    "required": ["video_path"],
}

GEN_YTDL_SCHEMA = {
    "type": "object",
    "properties": {
        "url": {"type": "string", "description": "影片網址(YouTube/Bilibili/其他 yt-dlp 支援站點)"},
        "dest": {"type": "string", "default": "downloads",
                 "description": "目標資料夾(相對 outputs/,例 downloads、downloads/我的片、media/<user>/…)"},
        "format": {"type": "string", "enum": ["best", "1080", "720", "audio", "mp4_single"],
                   "default": "best", "description": "畫質/格式預設"},
        "playlist": {"type": "boolean", "default": False, "description": "允許整個播放清單"},
        "subtitle": {"type": "boolean", "default": False, "description": "下載字幕(zh-Hans/zh-Hant/zh/en)"},
        "cookie_file": {"type": "string", "description": "cookies.txt 絕對路徑(可選;登入/年齡限制內容)"},
        "proxy": {"type": "string", "description": "HTTP/SOCKS 代理(可選)"},
        "title": {"type": "string"},
    },
    "required": ["url"],
}

GEN_VID2TXT_SCHEMA = {
    "type": "object",
    "properties": {
        "video_path": {"type": "string", "description": "來源影片絕對路徑(或 uploads/videos 內檔名)"},
        "text_content": {"type": "string", "description": "可選:直接貼入逐段描述/分鏡 JSON,不抽格"},
        "window_seconds": {"type": "number", "default": 5, "description": "每窗秒數(輸出 || 分窗數 = 片長/此值)"},
        "max_frames": {"type": "integer", "default": 12, "description": "抽樣影格上限(6 張/批送視覺 LLM)"},
        "keep_audio": {"type": "boolean", "default": True, "description": "是否描述環境聲/對白/配樂"},
        "brief": {"type": "boolean", "default": False, "description": "精簡模式"},
        "style": {"type": "string", "description": "可選風格備註(35mm film look 等)"},
        "profile_id": {"type": "string", "description": "視覺 LLM 設定檔 id(空=默認)"},
        "title": {"type": "string"},
    },
}

GEN_IMGSWAP_SCHEMA = {
    "type": "object",
    "properties": {
        "prompt": {"type": "string", "description": "換人提示詞(建議先用 /api/prompt-opt/run mode=imgswap 生成;或手寫六段式/精簡句)"},
        "original_image": {"type": "string", "description": "原圖絕對路徑(被換人的來源圖,<Picture 1> / --canvas)"},
        "newcomer_images": {"type": "array", "items": {"type": "string"},
                            "description": "新人參考圖絕對路徑(Picture 2..N;預設 :0.92mp;可附 :size 後綴)"},
        "model": {"type": "string", "default": "h3img_pure",
                  "description": "模型 id(見 kietela_capabilities.imgswap_models):h3img_pure/h3img_anyflow/h3img_pika6/h3img_acc8"},
        "mode": {"type": "string", "enum": ["whole", "mask"], "default": "whole",
                 "description": "whole=整圖重繪(原圖作 <Picture 1>);mask=遮罩換臉(原圖作 --canvas;新人從 <Picture 1> 起)"},
        "mask_image": {"type": "string", "description": "黑白遮罩 PNG(白=重繪區域;mode=mask 必填)"},
        "mask_grow": {"type": "integer", "default": 0},
        "mask_feather": {"type": "integer", "default": 12},
        "facefix": {"type": "boolean", "default": False, "description": "FaceFix 裁切重繪(需 mask;3-7× 快)"},
        "denoise": {"type": "number", "description": "遮罩重繪強度 0.45..0.95(低=只換臉,高=連構圖一起變)"},
        "megapixels": {"type": "string", "enum": ["1", "2", "4", "8", "16"], "default": "4"},
        "aspect": {"type": "string", "enum": list(engine.ASPECTS.keys()), "default": "16:9"},
        "image_vae": {"type": "string", "enum": ["auto", "off"], "default": "auto"},
        "refmods": {"type": "array", "items": {"type": "string"},
                    "description": "--refmod <name|path>[:strength[:copies]](可重用身份 latent)"},
        "seed": {"type": "integer", "default": -1},
        "extra_args": {"type": "string"},
    },
    "required": ["prompt", "original_image", "newcomer_images"],
}

GEN_SWAP_SCHEMA = {
    "type": "object",
    "properties": {
        "prompt": {"type": "string", "description": "例:Replace the person in <Video 1> with the woman from <Picture 1>."},
        "variant": {"type": "string", "enum": ["swap", "edit", "remake_swap", "remake_edit"],
                    "default": "swap",
                    "description": "swap/edit=Ref2VA 經典(需 sheet+guide);remake_*=Viggle Remake(官方守衛:1 guide + ≥1 sheet/RefMod + ≥5幀 + 明示 checkpoint)"},
        "sheet_image": {"type": "string", "description": "角色設定圖/人臉圖絕對路徑(<Picture 1>)"},
        "guide_video": {"type": "string", "description": "動作參考影片絕對路徑(<Video 1>)"},
        "sheet_mp": {"type": "string", "default": "0.92mp", "description": "sheet 解析度標記"},
        "guide_mp": {"type": "string", "description": "guide 解析度標記(remake 預設 1:1 cover-crop,除非給 :Xmp)"},
        "seconds": {"type": "number", "default": 5},
        "audio": {"type": "string", "enum": ["forced", "generate", "none"], "default": "forced"},
        "refmods": {"type": "array", "items": {"type": "string"},
                    "description": "RefMod 计入参考(remake 模式可取代 raw sheet)"},
        "keyframe_until": {"type": "number", "description": "0..1(remake 常用 0.9;分窗時必須 0)"},
        "pins": {"type": "string", "description": "幀指針 pin(例 f0,none;空字串=清空)"},
        "checkpoint": {"type": "string", "description": "remake checkpoint(預設 viggle-remake-swap/edit-int4)"},
        "seed": {"type": "integer", "default": -1},
        "extra_args": {"type": "string"},
    },
    "required": ["prompt", "guide_video"],
}

GEN_UPSCALE_SCHEMA = {
    "type": "object",
    "properties": {
        "input_path": {"type": "string", "description": "輸入圖/影片絕對路徑(保留原始 FPS 與音軌)"},
        "upscaler": {"type": "string",
                     "enum": ["relayvsr", "relayvsr-x2", "relayvsr-x4", "seedvr2", "seedvr2-7b"],
                     "default": "relayvsr", "description": "⚠ 較新引擎功能(本機 v0.5.18 無 --upscaler)"},
        "upscaler_mods": {"type": "string",
                          "description": "修飾::x<scale>、:vae=<path>、:quant=auto|int8|bf16、:seed=<n>、relayvsr :detail=<0..1>"},
        "vram_budget": {"type": "string", "default": "auto"},
        "extra_args": {"type": "string"},
    },
    "required": ["input_path"],
}

GEN_REQUEST_SCHEMA = {
    "type": "object",
    "properties": {
        "request_file": {"type": "string", "description": "预编码 request.safetensors 絕對路徑"},
        "output_name": {"type": "string", "description": "潜空间輸出檔名(預設 latent_<task>.safetensors,存 outputs/latents/)"},
        "dit_quant": {"type": "string"}, "text_quant": {"type": "string"},
        "extra_args": {"type": "string", "description": "--key value ... 配對(shlex)"},
    },
    "required": ["request_file"],
}

REFMOD_CREATE_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description": "RefMod 名稱(寫入 $TELA_MODELS/refmods/)"},
        "ref_images": {"type": "array", "items": {"type": "string"}, "description": "參考圖/影片/音訊路徑(可附 :size)"},
        "label": {"type": "string", "description": "--name 標籤"},
        "concept": {"type": "string", "description": "--concept 類型(例 character)"},
        "description": {"type": "string", "description": "--description 文字"},
        "mask_path": {"type": "string", "description": "--mask(衰减背景 tokens)"},
        "retention": {"type": "string", "enum": ["", "fully_preserved", "partially_preserved",
                                                  "attribute_transfer", "weak_reference"],
                      "default": "", "description": "保留強度預設(或 0..1)"},
        "dtype": {"type": "string", "enum": ["f32", "f16", "bf16"], "default": "f32"},
        "max_seconds": {"type": "number", "description": "音訊 RefMod 上限秒(預設 30)"},
        "frames": {"type": "integer", "description": "影片 RefMod 幀數上限"},
        "size": {"type": "string", "description": "--size <WxH|Xmp>"},
    },
    "required": ["name", "ref_images"],
}

GEN_DEPTH_SCHEMA = {
    "type": "object",
    "properties": {
        "video_path": {"type": "string", "description": "來源影片絕對路徑(或 outputs/ 內相對路徑)"},
        "model": {"type": "string", "description": "HF Depth-Anything repo(預設 Depth-Anything-V2-Small-hf;CPU 推理)"},
        "res": {"type": "integer", "default": 518, "description": "推理長邊(px,14 的倍數;越小越快)"},
        "every": {"type": "integer", "default": 1, "description": "每 N 幀算一次深度,其餘沿時序補值(>1 加速)"},
        "smooth": {"type": "boolean", "default": True, "description": "沿時間軸平滑(抑制逐幀閃爍)"},
        "max_frames": {"type": "integer", "default": 0, "description": "輸出上限幀數(0=不限)"},
    },
    "required": ["video_path"],
}

MCP_TOOLS = [
    {"name": "kietela_capabilities",
     "description": "KIETELA 狀態:引擎版本、模型目錄、GPU、全部可用選項(samplers/knots/quant/presets)、新引擎功能清單、serve 狀態、缺漏。",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "kietela_doctor",
     "description": "tela doctor 硬件/模型健康檢查(含 CUDA VRAM 空閒;可指定 --device/--models)。",
     "inputSchema": {"type": "object", "properties": {"device": {"type": "integer"},
                                                      "models_dir": {"type": "string"}}}},
    {"name": "kietela_generate_video",
     "description": "提交視頻生成(非同步,回 task_id;kietela_task_status 輪詢)。支援 T2V/FL2VA/Ref2VA/分鏡/guides 批次/preset。",
     "inputSchema": GEN_VIDEO_SCHEMA},
    {"name": "kietela_generate_image",
     "description": "提交 H3 生圖(1-16MP;支援 canvas+mask 局部編輯與 facefix;非同步)。",
     "inputSchema": GEN_IMAGE_SCHEMA},
    {"name": "kietela_edit_image",
     "description": "提交圖片編輯(非同步 kind=imgedit):裁切/主流比例 cover|contain/縮放/旋轉/翻轉/PNG-JPG-WebP;結果在 outputs/edits/<任務id>/,作品庫「圖片編輯」。",
     "inputSchema": GEN_IMGEDIT_SCHEMA},
    {"name": "kietela_trim_video",
     "description": "提交視頻裁切(非同步 kind=clipsplit):多段 start/end(秒)→ 每段獨立檔到 outputs/clips/<任務id>/ + clips.json;可選合併;純 CPU。",
     "inputSchema": GEN_CLIP_SCHEMA},
    {"name": "kietela_split_shots",
     "description": "提交鏡頭拆分(非同步 kind=shotsplit):ffmpeg 逐幀 scene_score → 自適應切點 → 逐鏡輸出到 outputs/shots/<任務id>/shot_XXX.mp4 + shots.json;純 CPU。結果 GET /api/shots/{group}。",
     "inputSchema": GEN_SHOTS_SCHEMA},
    {"name": "kietela_download_url",
     "description": "提交 yt-dlp 下載(非同步 kind=dlurl):YouTube/Bilibili 等 → 指定資料夾(相對 outputs/);佇列內與 GPU 任務序執行,進度用 kietela_task_status;完成後檔案在 dest 且自動複製到媒體庫 Output/。",
     "inputSchema": GEN_YTDL_SCHEMA},
    {"name": "kietela_vid2txt",
     "description": "視頻轉文字(非同步,kind=vid2txt):ffprobe 規格 → 抽樣影格 → 視覺 LLM 逐段描述 → H3 六段式 || 分窗 T2V 提示詞(英文+中文譯本+JSON,落盤 outputs/vid2txt/);任務完成後用 GET /api/vid2txt/result/{task_id} 取文。",
     "inputSchema": GEN_VID2TXT_SCHEMA},
    {"name": "kietela_video_to_depth",
     "description": "視頻轉深度(非同步,kind=depth;純 CPU、不需 tela 引擎):Depth-Anything 逐幀單目深度 → 近白遠黑灰階 mp4(8-bit R=G=B)→ outputs/depth/;可直接作 --control 給 ControlNet。結果 GET /api/depth/result/{task_id}。",
     "inputSchema": GEN_DEPTH_SCHEMA},
    {"name": "kietela_generate_imgswap",
     "description": "提交圖片換人(多模型;非同步,回 task_id):原圖 + 新人圖1-3張 → 選模型(H3-Image 純參考/AnyFlow2 4步/Pika 6步/Acc8)→ 可選遮罩換臉或整圖重繪。",
     "inputSchema": GEN_IMGSWAP_SCHEMA},
    {"name": "kietela_generate_swap",
     "description": "提交角色替換(Ref2VA swap/edit 或 Viggle Remake;非同步)。",
     "inputSchema": GEN_SWAP_SCHEMA},
    {"name": "kietela_generate_upscale",
     "description": "提交 2D 圖/3D 影片放大(RelayVSR/SeedVR2;⚠ 較新引擎功能,v0.5.18 不支援;非同步)。",
     "inputSchema": GEN_UPSCALE_SCHEMA},
    {"name": "kietela_render_request",
     "description": "潜空间模式:tela render --request <file> -o <latent>(吃预编码 request 档;非同步)。",
     "inputSchema": GEN_REQUEST_SCHEMA},
    {"name": "kietela_extract_last_frame",
     "description": "抽取影片最後一幀為 PNG(作為下一段首幀;ffmpeg,非 GPU)。",
     "inputSchema": {"type": "object",
                     "properties": {"video_path": {"type": "string", "description": "輸出影片絕對路徑或 uploads/videos/upscale 內檔案"}},
                     "required": ["video_path"]}},
    {"name": "kietela_task_status",
     "description": "任務狀態 queued/running/done/failed/cancelled + 進度 + 日誌(full=true 回完整 log)。",
     "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"},
                                                      "full": {"type": "boolean", "default": False}},
                     "required": ["task_id"]}},
    {"name": "kietela_queue_list",
     "description": "佇列與近期任務。",
     "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "default": 20}}}},
    {"name": "kietela_task_cancel",
     "description": "取消排队/執行中任務。",
     "inputSchema": {"type": "object", "properties": {"task_id": {"type": "string"}},
                     "required": ["task_id"]}},
    {"name": "kietela_history_list",
     "description": "作品庫(video/image/swap/upscale + 提示詞 + 參數)。",
     "inputSchema": {"type": "object", "properties": {"limit": {"type": "integer", "default": 20},
                                                      "kind": {"type": "string",
                                                               "enum": ["all", "video", "image", "swap", "upscale"],
                                                               "default": "all"}}}},
    {"name": "kietela_refmod_create",
     "description": "編譯 RefMod(可重用主體 latent;GPU 任務;寫入模型根 refmods/)。",
     "inputSchema": REFMOD_CREATE_SCHEMA},
    {"name": "kietela_refmod_list",
     "description": "列出已編譯 RefMod(名稱+大小)。",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "kietela_refmod_delete",
     "description": "刪除 RefMod。",
     "inputSchema": {"type": "object", "properties": {"name": {"type": "string"}},
                     "required": ["name"]}},
    {"name": "kietela_quantize",
     "description": "tela quantize:把 INT8/BF16 checkpoint 校准成 INT4/NVFP4(GPU 任務,數十分鐘;act-scales/hessians/hadamard/lora 烘焙可選)。",
     "inputSchema": {"type": "object",
                     "properties": {"input_path": {"type": "string", "description": "來源 checkpoint 絕對路徑(或 checkpoint 檔名)"},
                                    "output": {"type": "string", "description": "輸出檔名(預設 <stem>-<format>.safetensors)"},
                                    "format": {"type": "string", "enum": ["int4", "nvfp4"], "default": "int4"},
                                    "act_scales": {"type": "string", "description": "--act-scales 檔(引擎 assets/ 自帶 h3-act-scales)"},
                                    "hessians": {"type": "string", "description": "--hessians <dir>(Full-Hessian GPTQ)"},
                                    "hadamard": {"type": "string", "enum": ["none", "16"]},
                                    "lora_bake": {"type": "array", "items": {"type": "string"},
                                                  "description": "--lora 烘焙进权重(可多條)"},
                                    "checkpoint": {"type": "string", "description": "input_path 的備選(模型根 diffusion_models 檔名)"},
                                    "title": {"type": "string"}},
                     "required": []}},
    {"name": "kietela_presets_list",
     "description": "列出可用官方 preset(引擎 presets/ 與模型根;含 key=value 內容)。",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "kietela_serve_status",
     "description": "tela serve 常駐伺服器狀態(程序 + HTTP 探測 /health→/v1/models→/metrics;轻量,不觸發 GPU)。",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "kietela_serve_start",
     "description": "啟動 tela serve(⚠ 常駐佔 GPU:權重/KV cache 常駐,與 render 佇列獨立;OpenAI 兼容 /v1/*;API key 走 TELA_API_KEY 環境)。",
     "inputSchema": {"type": "object",
                     "properties": {"listen": {"type": "string", "description": "host:port(預設設定值 serve_listen:serve_port)"},
                                    "checkpoint": {"type": "string"}, "preset": {"type": "string"},
                                    "api_key": {"type": "string", "description": "寫入 TELA_API_KEY(不會出现在 ps)"},
                                    "crf": {"type": "integer"}, "pix_fmt": {"type": "string", "enum": ["yuv420p", "yuv444p"]},
                                    "extra_args": {"type": "string"}}}},
    {"name": "kietela_serve_stop",
     "description": "終止 tela serve(連子程序;釋放 GPU)。",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "kietela_downloads_catalog",
     "description": "官方模型下載目錄(VAE/text encoder/INT4/NVFP4/AnyFlow2/CodecOPSD/pi-H3/Viggle 全系 + 本機缺漏狀態)。",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "kietela_download_start",
     "description": "提交下載任務(hf-mirror 優先;非 GPU,可與生成并行)。",
     "inputSchema": {"type": "object",
                     "properties": {"item_id": {"type": "string", "description": "目錄卡 id(kietela_downloads_catalog)"},
                                    "file_index": {"type": "integer", "default": 0, "description": "卡內第幾個檔"}},
                     "required": ["item_id"]}},
]


def _ytdl_status() -> dict[str, Any]:
    try:
        from . import ytdl
        return ytdl.status()
    except Exception:
        return {}


def _imgswap_catalog() -> list[dict[str, Any]]:
    try:
        from . import imgswap
        return imgswap.catalog()
    except Exception:
        return []


def _norm_path(p: str) -> str:
    return str(Path(str(p)))


def _ref_items(args: dict[str, Any]) -> list[dict[str, Any]]:
    """ref_images(可带 :size 後綴)/ ref_video(s) → ref_items。"""
    refs: list[dict[str, Any]] = []
    for r in (args.get("ref_images") or []):
        s = str(r).strip()
        if not s:
            continue
        # path:0.92mp / path:736x1024 後綴拆成 size
        if ":" in s:
            head, tail = s.rsplit(":", 1)
            if tail and (tail.endswith("mp") or "x" in tail) and Path(head).suffix:
                refs.append({"path": head, "size": tail})
                continue
        refs.append({"path": s})
    if args.get("ref_video"):
        refs.append({"path": _norm_path(args["ref_video"])})
    for rv in (args.get("ref_videos") or []):
        if str(rv).strip():
            refs.append({"path": _norm_path(rv)})
    return refs


def mcp_tool_call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    cfg = get_config()
    if name == "kietela_capabilities":
        scan = engine.scan_models()
        return {
            "app": f"{APP_NAME} {APP_VERSION}", "engine_version": engine.engine_version(),
            "engine_path": cfg.get("engine_path"), "models_dir": cfg.get("models_dir"),
            "tela_models_dir": cfg.get("tela_models_dir"),
            "gpu": engine.gpu_quick(), "vram_free_cuda_mb": engine.doctor_vram_free_mb(),
            "queue": QUEUE.counts(), "serve": serve.status(),
            "models_missing": scan["missing"],
            "refmods": [r["name"] for r in scan["refmods"]],
            "presets": [p["name"] for p in engine.presets_list()],
            "aspects": list(engine.ASPECTS.keys()), "megapixels": MP_LADDER,
            "samplers": SAMPLERS, "multistep_samplers": MULTISTEP_SAMPLERS,
            "knots_presets": KNOTS_PRESETS,
            "quant_parts": {k: v for k, v in QUANT_PART_CHOICES.items()},
            "new_engine_features": NEW_ENGINE_FEATURES,
            "imgswap_models": [m.get("id") for m in _imgswap_catalog()],
            "vid2txt": {"window_seconds": 5.0, "max_frames": 12,
                        "note": "kind=vid2txt: 影片→文生視頻提示詞(純 CPU+LLM)"},
            "shotsplit": {"dir": "outputs/shots", "note": "kind=shotsplit: 場景切換逐鏡"},
            "clipsplit": {"dir": "outputs/clips", "note": "kind=clipsplit: 多段裁切"},
            "imgedit": {"dir": "outputs/edits", "note": "kind=imgedit: 圖片裁切/比例/縮放"},
            "ytdl": {"mode": _ytdl_status().get("mode"), "version": _ytdl_status().get("version"),
                     "note": "kind=dlurl: yt-dlp 下載(YouTube 等)到 outputs/downloads 或子夾"},
            "tools": [t["name"] for t in MCP_TOOLS], "mcp_endpoint": "/mcp",
        }
    if name == "kietela_doctor":
        info = engine.doctor_info(force=True, device=args.get("device"),
                                  models=args.get("models_dir"))
        return {"doctor": info.get("json")} if info.get("json") else {"doctor_text": info.get("raw", "")[:4000]}
    if name == "kietela_generate_video":
        params: dict[str, Any] = {
            "prompt": args.get("prompt", ""), "prompt_neg": args.get("prompt_neg", ""),
            "video_submode": args.get("submode", "standard"),
            "seconds": args.get("seconds", 5), "aspect": args.get("aspect", "16:9"),
            "megapixels": args.get("megapixels", "0.98"), "seed": args.get("seed", -1),
            "audio_mode": args.get("audio", "generate"), "crf": args.get("crf", 16),
            "vram_budget": args.get("vram_budget", "auto"), "extra_args": args.get("extra_args", ""),
            "ref_items": _ref_items(args),
            "first_frame": _norm_path(args["first_frame"]) if args.get("first_frame") else "",
            "last_frame": _norm_path(args["last_frame"]) if args.get("last_frame") else "",
        }
        if args.get("controlnet"):
            params["controlnet"] = str(args["controlnet"])
        if args.get("control_path"):
            params["control_path"] = _norm_path(args["control_path"])
            params["control_strength"] = float(args.get("control_strength", 1.0))
            params["control_start"] = float(args.get("control_start", 0.0))
            params["control_end"] = float(args.get("control_end", 1.0))
        if args.get("frames"):
            params["frames"] = int(args["frames"])
        if args.get("width") and args.get("height"):
            params["width"] = int(args["width"])
            params["height"] = int(args["height"])
        if args.get("audio_file"):
            params["audio_file"] = _norm_path(args["audio_file"])
        if args.get("refmods"):
            params["refmods"] = [str(x) for x in args["refmods"]]
        if args.get("preset"):
            params["preset"] = str(args["preset"])
        if args.get("checkpoint"):
            params["checkpoint"] = str(args["checkpoint"])
            params["checkpoint_explicit"] = True
        if args.get("lora"):
            params["lora"] = str(args["lora"])
            params["lora_explicit"] = True
        if args.get("loras"):
            params["loras"] = [l for l in args["loras"] if isinstance(l, dict)]
            params["lora_explicit"] = True
        if args.get("steps") is not None:
            params["steps"] = int(args["steps"])
            params["steps_explicit"] = True
        if args.get("sampler"):
            params["sampler"] = str(args["sampler"])
            params["sampler_explicit"] = True
        for k in ("cfg", "shift", "knots", "window_mode", "window_frames", "window_overlap",
                  "window_rope", "window_blend", "shots_file", "guides_file"):
            if args.get(k) not in (None, ""):
                params[k] = args[k]
        library.prompt_note_submission(params["prompt"])
        return QUEUE.submit("video", params)
    if name == "kietela_generate_image":
        params = {"prompt": args.get("prompt", ""), "prompt_neg": args.get("prompt_neg", ""),
                  "megapixels": args.get("megapixels", "4"),
                  "aspect": args.get("aspect", "1:1"), "seed": args.get("seed", -1),
                  "steps": args.get("steps", 6), "steps_explicit": True,
                  "image_vae": args.get("image_vae", "auto"),
                  "ref_items": [{"path": _norm_path(args["ref_image"])}] if args.get("ref_image") else []}
        if args.get("refmods"):
            params["refmods"] = [str(x) for x in args["refmods"]]
        if args.get("checkpoint"):
            params["checkpoint"] = str(args["checkpoint"])
            params["checkpoint_explicit"] = True
        if args.get("lora"):
            params["lora"] = str(args["lora"])
        for k in ("canvas_path", "mask_path", "denoise", "extra_args"):
            if args.get(k) not in (None, ""):
                params[k] = args[k]
        if args.get("facefix"):
            params["facefix"] = True
        library.prompt_note_submission(params["prompt"])
        return QUEUE.submit("image", params)
    if name == "kietela_edit_image":
        return QUEUE.submit("imgedit", {
            "image_path": _norm_path(args["image_path"]),
            "ops": args.get("ops") or [],
            "ratio": str(args.get("ratio") or ""),
            "mode": str(args.get("mode") or "cover"),
            "long_edge": int(args.get("long_edge") or 0),
            "target_w": int(args.get("target_w") or 0),
            "target_h": int(args.get("target_h") or 0),
            "ext": str(args.get("ext") or "png"),
            "quality": int(args.get("quality") or 92),
            "title": str(args.get("title") or "圖片編輯"), "flow": "🖌 圖片編輯"})
    if name == "kietela_trim_video":
        clips = []
        for c in (args.get("clips") or []):
            if not isinstance(c, dict):
                continue
            try:
                st, en = float(c.get("start") or 0), float(c.get("end") or 0)
            except (TypeError, ValueError):
                continue
            if en - st > 0.02:
                clips.append({"name": str(c.get("name") or ""), "start": st, "end": en})
        if not clips:
            raise ValueError("clips 為空(start/end 需相差 > 0.02 秒)")
        return QUEUE.submit("clipsplit", {
            "video_path": _norm_path(args["video_path"]), "clips": clips,
            "codec": str(args.get("codec") or "h264"), "crf": int(args.get("crf") or 18),
            "merge": bool(args.get("merge")), "merge_name": str(args.get("merge_name") or "merged"),
            "title": str(args.get("title") or "視頻裁切"), "flow": "✂ 視頻裁切"})
    if name == "kietela_split_shots":
        params = {"video_path": _norm_path(args["video_path"]),
                  "threshold": float(args.get("threshold") or 0.30),
                  "min_shot_seconds": float(args.get("min_shot_seconds") or 0.6),
                  "max_shots": int(args.get("max_shots") or 80),
                  "codec": str(args.get("codec") or "h264"),
                  "crf": int(args.get("crf") or 18),
                  "cuts": [float(x) for x in (args.get("cuts") or [])],
                  "equal_segments": int(args.get("equal_segments") or 0),
                  "copy_fallback": bool(args.get("copy_fallback", True)),
                  "title": str(args.get("title") or "鏡頭拆分"), "flow": "🎬 鏡頭拆分"}
        return QUEUE.submit("shotsplit", params)
    if name == "kietela_download_url":
        from . import ytdl
        params = {"url": str(args.get("url") or "").strip(),
                  "dest": str(args.get("dest") or "downloads"),
                  "format": str(args.get("format") or "best"),
                  "playlist": bool(args.get("playlist")),
                  "subtitle": bool(args.get("subtitle")),
                  "cookie_file": str(args.get("cookie_file") or ""),
                  "proxy": str(args.get("proxy") or ""),
                  "title": str(args.get("title") or "下載"), "flow": "🌐 影片下載"}
        ytdl._safe_dir(params["dest"])
        return QUEUE.submit("dlurl", params)
    if name == "kietela_vid2txt":
        params = {"video_path": _norm_path(args["video_path"]) if args.get("video_path") else "",
                  "text_content": str(args.get("text_content") or ""),
                  "window_seconds": args.get("window_seconds", 5),
                  "max_frames": args.get("max_frames", 12),
                  "keep_audio": bool(args.get("keep_audio", True)),
                  "brief": bool(args.get("brief", False)),
                  "style": str(args.get("style") or ""),
                  "profile_id": str(args.get("profile_id") or ""),
                  "title": str(args.get("title") or "視頻轉文字")}
        return QUEUE.submit("vid2txt", params)
    if name == "kietela_video_to_depth":
        params = {"input_path": _norm_path(args["video_path"]) if args.get("video_path") else "",
                  "model": str(args.get("model") or ""),
                  "res": int(args.get("res") or 518),
                  "every": int(args.get("every") or 1),
                  "smooth": bool(args.get("smooth", True)),
                  "max_frames": int(args.get("max_frames") or 0),
                  "title": "視頻轉深度"}
        if not params["input_path"] or not Path(params["input_path"]).is_file():
            raise RuntimeError("找不到影片: " + (params["input_path"] or "(空)"))
        from . import depth as _depth
        info = _depth.probe(params["input_path"])
        params["frames"] = info["frames"]
        return QUEUE.submit("depth", params)
    if name == "kietela_generate_imgswap":
        from . import imgswap
        params = {"prompt": args.get("prompt", ""), "model": args.get("model") or "h3img_pure",
                  "original_path": _norm_path(args["original_image"]) if args.get("original_image") else "",
                  "ref_images": [_norm_path(x) for x in (args.get("newcomer_images") or []) if str(x).strip()],
                  "megapixels": args.get("megapixels", "4"), "aspect": args.get("aspect", "16:9"),
                  "seed": args.get("seed", -1), "image_vae": args.get("image_vae", "auto")}
        if str(args.get("mode") or "whole") == "mask":
            if args.get("mask_image"):
                params["mask_path"] = _norm_path(args["mask_image"])
            params["mask_grow"] = int(args.get("mask_grow") or 0)
            params["mask_feather"] = int(args.get("mask_feather") or 12)
            if args.get("facefix"):
                params["facefix"] = True
            if args.get("denoise") not in (None, ""):
                params["denoise"] = args["denoise"]
        if args.get("refmods"):
            params["refmods"] = [str(x) for x in args["refmods"]]
        if args.get("extra_args"):
            params["extra_args"] = str(args["extra_args"])
        params = imgswap.normalize_params(params)
        library.prompt_note_submission(params["prompt"])
        return QUEUE.submit("imgswap", params)
    if name == "kietela_generate_swap":
        variant = str(args.get("variant") or ("remake_swap" if args.get("remake") else "swap"))
        params = {"prompt": args.get("prompt", ""), "swap_variant": variant,
                  "sheet_path": _norm_path(args["sheet_image"]) if args.get("sheet_image") else "",
                  "guide_path": _norm_path(args["guide_video"]) if args.get("guide_video") else "",
                  "sheet_mp": args.get("sheet_mp", "0.92mp"),
                  "seconds": args.get("seconds", 5), "audio_mode": args.get("audio", "forced"),
                  "seed": args.get("seed", -1)}
        if args.get("guide_mp"):
            params["guide_mp"] = str(args["guide_mp"])
        if args.get("refmods"):
            params["refmods"] = [str(x) for x in args["refmods"]]
        if args.get("keyframe_until") not in (None, ""):
            params["keyframe_until"] = args["keyframe_until"]
        if args.get("pins"):
            params["pins"] = str(args["pins"])
        if args.get("checkpoint"):
            params["checkpoint"] = str(args["checkpoint"])
        if args.get("extra_args"):
            params["extra_args"] = str(args["extra_args"])
        library.prompt_note_submission(params["prompt"])
        return QUEUE.submit("swap", params)
    if name == "kietela_generate_upscale":
        params = {"input_path": _norm_path(args["input_path"]),
                  "upscaler": args.get("upscaler", "relayvsr"),
                  "upscaler_mods": args.get("upscaler_mods", ""),
                  "vram_budget": args.get("vram_budget", "auto"),
                  "extra_args": args.get("extra_args", ""),
                  "title": f"放大 {Path(str(args['input_path'])).name}"}
        return QUEUE.submit("upscale", params)
    if name == "kietela_render_request":
        params = {"request_file": _norm_path(args["request_file"]),
                  "output_name": args.get("output_name", ""),
                  "extra_args": args.get("extra_args", ""),
                  "dit_quant": args.get("dit_quant", "auto"),
                  "text_quant": args.get("text_quant", "auto"),
                  "title": f"request {Path(str(args['request_file'])).name}"}
        return QUEUE.submit("request", params)
    if name == "kietela_extract_last_frame":
        vp = _norm_path(args.get("video_path", ""))
        p = Path(vp)
        if not p.is_file():
            p = Path(cfg.get("models_dir") or "") / vp
        if not p.is_file():
            from .config import OUTPUT_DIR
            cand = OUTPUT_DIR / vp
            p = cand if cand.is_file() else p
        return QUEUE.submit("frame", {"video_path": str(p), "title": f"尾幀 {p.name}"})
    if name == "kietela_task_status":
        t = QUEUE.get_task(str(args.get("task_id", "")))
        if not t:
            return {"error": "task not found"}
        if args.get("full"):
            t["log_full"] = QUEUE.full_log(str(args.get("task_id", "")))
        return t
    if name == "kietela_queue_list":
        return {"tasks": QUEUE.list_tasks(int(args.get("limit", 20) or 20)), "counts": QUEUE.counts()}
    if name == "kietela_task_cancel":
        return {"cancelled": QUEUE.cancel(str(args.get("task_id", "")))}
    if name == "kietela_history_list":
        return {"items": library.gallery(str(args.get("kind", "all")), int(args.get("limit", 20) or 20))}
    if name == "kietela_refmod_create":
        refs = []
        for r in (args.get("ref_images") or []):
            s = str(r).strip()
            if ":" in s:
                head, tail = s.rsplit(":", 1)
                if tail and Path(head).suffix:
                    refs.append({"path": head, "size": tail})
                    continue
            refs.append({"path": _norm_path(s)})
        params: dict[str, Any] = {"name": args.get("name", ""), "ref_items": refs,
                                  "description": args.get("description", ""),
                                  "title": f"RefMod {args.get('name', '')}"}
        for k in ("label", "concept", "mask_path", "retention", "dtype", "max_seconds", "frames", "size"):
            if args.get(k) not in (None, ""):
                params[k] = args[k]
        return QUEUE.submit("refmod", params)
    if name == "kietela_refmod_list":
        return {"refmods": library.refmods_list()}
    if name == "kietela_refmod_delete":
        return {"deleted": library.refmod_delete(str(args.get("name", "")))}
    if name == "kietela_quantize":
        params = {"format": args.get("format", "int4"),
                  "title": args.get("title") or f"量化 {args.get('checkpoint') or args.get('input_path') or ''}"}
        if args.get("input_path"):
            params["input_path"] = _norm_path(args["input_path"])
        if args.get("checkpoint"):
            params["checkpoint"] = str(args["checkpoint"])
        if args.get("output"):
            params["output"] = str(args["output"])
        for k in ("act_scales", "hessians", "hadamard"):
            if args.get(k) not in (None, ""):
                params[k] = str(args[k])
        if args.get("lora_bake"):
            params["lora_bake"] = [str(x) for x in args["lora_bake"]]
        return QUEUE.submit("quantize", params)
    if name == "kietela_presets_list":
        return {"presets": engine.presets_list()}
    if name == "kietela_serve_status":
        return serve.status()
    if name == "kietela_serve_start":
        sp: dict[str, Any] = {}
        for k in ("listen", "checkpoint", "preset", "api_key", "crf", "pix_fmt", "extra_args"):
            if args.get(k) not in (None, ""):
                sp[k] = args[k]
        return serve.start(sp)
    if name == "kietela_serve_stop":
        return serve.stop()
    if name == "kietela_downloads_catalog":
        return {"catalog": downloader.catalog_status()}
    if name == "kietela_download_start":
        return downloader.submit_download_job(QUEUE, str(args.get("item_id", "")),
                                              int(args.get("file_index", 0) or 0))
    raise ValueError(f"unknown tool: {name}")


def handle_jsonrpc(msg: Any) -> dict[str, Any] | None:
    if not isinstance(msg, dict) or "method" not in msg:
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "invalid request"}}
    method = msg.get("method")
    msg_id = msg.get("id")
    params = msg.get("params") or {}
    if method == "initialize":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {
            "protocolVersion": params.get("protocolVersion") or "2024-11-05",
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "kietela", "version": APP_VERSION},
            "instructions": "KIETELA:tela 引擎工作台。generate_* 提交 → task_id → task_status 輪詢。"}}
    if str(method).startswith("notifications/") or "id" not in msg:
        return None
    if method == "ping":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": msg_id, "result": {"tools": MCP_TOOLS}}
    if method == "tools/call":
        name = str(params.get("name") or "")
        try:
            payload = mcp_tool_call(name, params.get("arguments") or {})
            text = json.dumps(payload, ensure_ascii=False, indent=2, default=str)
            logdb.log("", "mcp", "tool:" + name,
                      json.dumps(params.get("arguments") or {}, ensure_ascii=False, default=str)[:200])
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": text}], "isError": False}}
        except Exception as exc:
            logdb.log("", "mcp", "tool:" + name, f"失敗: {exc}", "error")
            return {"jsonrpc": "2.0", "id": msg_id, "result": {
                "content": [{"type": "text", "text": f"Error: {exc}"}], "isError": True}}
    return {"jsonrpc": "2.0", "id": msg_id, "error": {"code": -32601, "message": f"method not found: {method}"}}