# -*- coding: utf-8 -*-
"""Comfy 工作流引擎:把 ComfyUI 的 workflow JSON 變成 WEBUI 可用的「功能」。

設計:
- 工作流放在專案根的 ``comfy_workflows/``(每個 ``.json`` = 一支功能,同一支可有多個變體)。
  檔名慣例:``<分類>__<功能>[_<變體>].json``,例 ``repair__old_photo_qwen2511.json``。
- 一個工作流靠「節點掃描」自動找出可參數化的控制點(不在 JSON 裡手寫設定):
  · 圖片輸入 = 帶 IMAGE 輸出的 ``LoadImage``(其 ``widgets_values[0]`` 就是要上傳的檔名)
  · 提示詞 = ``TextEncode*`` 家族的 ``prompt`` 文字 widget
  · 模型類 = ``UNETLoader`` / ``CLIPLoader`` / ``VAELoader`` / ``LoraLoader*`` 的檔名 + 強度
  · 取樣 = ``KSampler`` / ``KSamplerAdvanced`` 的 seed/steps/cfg/sampler/scheduler/denoise
  · 尺寸 = ``QwenEditConfigPreparer`` 的 ref/vl 長邊(或 latent 節點的寬高)
  · 輸出 = ``SaveImage`` 的檔名前綴(取回圖檔用)
- 執行:上傳輸入圖 → ``POST /prompt``(API 格式 graph)→ 輪詢 ``/history/<prompt_id>``
  → 從 ``/view`` 取回圖片。Comfy 的節點 id 直接用 workflow 的整數 id 當字串。
"""
from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

import requests

from .config import COMFY_OUT_DIR, COMFY_WF_DIR

# ---------------------------------------------------------------------------
# 參數分類(UI 的那一坨欄位就照這個順序排)
# ---------------------------------------------------------------------------
CAT_LABELS = {
    "prompt": "提示詞",
    "image": "輸入",
    "model": "模型",
    "lora": "LoRA",
    "sampler": "取樣",
    "size": "尺寸",
    "output": "輸出",
    "other": "其他",
}

LOADER_TYPES = {
    "UNETLoader": ("unet_name", "weight_dtype"),
    "CheckpointLoaderSimple": ("ckpt_name", None),
    "CLIPLoader": ("clip_name", "type"),
    "VAELoader": ("vae_name", None),
    "DualCLIPLoader": ("clip_name1", "clip_name2"),
}

LORA_TYPES = ("LoraLoader", "LoraLoaderModelOnly")

SAMPLER_TYPES = ("KSampler", "KSamplerAdvanced")

SAMPLER_WIDGETS = {
    "seed": "種子",
    "steps": "步數",
    "cfg": "CFG",
    "sampler_name": "取樣器",
    "scheduler": "排程器",
    "denoise": "重繪強度",
    "noise_seed": "種子",
}

IMAGE_SOURCE_TYPES = ("LoadImage", "LoadImageMask", "VHS_LoadVideo")

TEXT_TYPES_PREFIX = ("TextEncode", "CLIPTextEncode", "CLIPTextEncodeSDXL")


# ---------------------------------------------------------------------------
# 工作流掃描
# ---------------------------------------------------------------------------
# 各類節點的 widget 順序(ComfyUI 前端實際 widgets_values 的排列;含 non-graph 的 meta 欄位)
WIDGET_ORDER: dict[str, list[str]] = {
    "KSampler": ["seed", "control_after_generate", "steps", "cfg", "sampler_name", "scheduler", "denoise"],
    "KSamplerAdvanced": ["add_noise", "noise_seed", "control_after_generate", "steps", "cfg",
                         "sampler_name", "scheduler", "start_at_step", "end_at_step",
                         "return_with_leftover_noise"],
    "UNETLoader": ["unet_name", "weight_dtype"],
    "CLIPLoader": ["clip_name", "type", "device"],
    "VAELoader": ["vae_name"],
    "CheckpointLoaderSimple": ["ckpt_name"],
    "DualCLIPLoader": ["clip_name1", "clip_name2", "type"],
    "LoraLoader": ["lora_name", "strength_model", "strength_clip"],
    "LoraLoaderModelOnly": ["lora_name", "strength_model"],
    "LoadImage": ["image", "upload"],
    "LoadImageMask": ["image", "channel", "upload"],
    "SaveImage": ["filename_prefix"],
    "PreviewImage": [],
}

# 不送進 graph 的前端 meta widget
META_WIDGETS = {"control_after_generate", "upload", "device"}


def _widget_positions(n: dict) -> dict[str, int]:
    """widget 名稱 → widgets_values 原始索引(含 meta 欄位,例 control_after_generate)。

    _widget_map 只回「可送進 graph 的 widget」,但寫回時需要原始索引,否則
    KSampler 這種含 meta 的節點會整體位移一格(denoise 寫進 scheduler)。
    """
    t = str(n.get("type") or "")
    order = WIDGET_ORDER.get(t)
    if order:
        vals = n.get("widgets_values")
        n_vals = len(vals) if isinstance(vals, list) else 0
        return {name: i for i, name in enumerate(order) if i < n_vals} if n_vals else {}
    vals = n.get("widgets_values")
    if not isinstance(vals, list):
        return {}
    names = [str((i.get("widget") or {}).get("name") or "") for i in (n.get("inputs") or [])
             if isinstance(i.get("widget"), dict) and (i.get("widget") or {}).get("name")]
    meta_vals = {"randomize", "fixed", "increment", "decrement"}
    pos: dict[str, int] = {}
    vi = 0
    for name in names:
        if vi >= len(vals):
            break
        # seed 後若跟著 randomize/fixed,那個 meta 值先跳過
        if name in ("seed", "noise_seed") and vi + 1 < len(vals) and vals[vi + 1] in meta_vals:
            vi += 1
        pos.setdefault(name, vi)
        vi += 1
    return pos


def _widget_map(n: dict) -> dict[str, Any]:
    """節點 widgets_values → {widget 名稱: 值}(優先用節點類型的已知順序)。"""
    vals = n.get("widgets_values")
    if vals is None:
        return {}
    if isinstance(vals, dict):  # 少數節點用 dict
        return dict(vals)
    t = str(n.get("type") or "")
    order = WIDGET_ORDER.get(t)
    out: dict[str, Any] = {}
    if order is not None:
        for name, v in zip(order, vals):
            out[name] = v
        return {k: v for k, v in out.items() if k not in META_WIDGETS}
    # 自訂節點:依 inputs 的 widget 定義對位,並跳過「randomize/fixed」這類 meta 值
    names = [str((i.get("widget") or {}).get("name") or "") for i in (n.get("inputs") or [])
             if isinstance(i.get("widget"), dict) and (i.get("widget") or {}).get("name")]
    meta_vals = {"randomize", "fixed", "increment", "decrement"}
    vi = 0
    for name in names:
        if vi >= len(vals):
            break
        v = vals[vi]
        # 下一個值若像 meta(固定/隨機控制),跳過再取
        if name in ("seed", "noise_seed") and vi + 1 < len(vals) and vals[vi + 1] in meta_vals:
            vi += 1
        out[name] = v
        vi += 1
    return {k: v for k, v in out.items() if k not in META_WIDGETS}


def _pick_text_widget(n: dict, wm: dict[str, Any]) -> str | None:
    for key in ("prompt", "text", "positive", "wildcard_text", "string"):
        if key in wm and isinstance(wm[key], str) and len(wm[key]) > 3:
            return wm[key]
    # 退回:找最長字串 widget(通常是提示詞)
    cand = [v for v in wm.values() if isinstance(v, str) and len(v) > 40]
    return cand[0] if cand else None


def _is_prompt_node(n: dict) -> bool:
    t = str(n.get("type") or "")
    if any(t.startswith(p) for p in TEXT_TYPES_PREFIX):
        return True
    # 自訂 TextEncode 家族(例 TextEncodeQwenImageEditPlusCustom_lrzjason)
    return "TextEncode" in t


def _param_kind_from_value(v: Any, widget: str) -> str:
    if widget in ("sampler_name", "scheduler", "weight_dtype", "type", "device", "ref_crop",
                  "ref_upscale", "vl_crop", "vl_upscale"):
        return "combo"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "number"
    return "text"


LABELS = {
    "prompt": "提示詞", "instruction": "指令(系統提示)", "text": "文字",
    "image": "輸入圖檔", "seed": "種子", "noise_seed": "種子", "steps": "步數", "cfg": "CFG",
    "sampler_name": "取樣器", "scheduler": "排程器", "denoise": "重繪強度",
    "start_at_step": "起始步", "end_at_step": "結束步", "add_noise": "加入噪聲",
    "return_with_leftover_noise": "保留殘留噪聲", "step": "步數",
    "unet_name": "UNET 模型", "clip_name": "CLIP 模型", "clip_name1": "CLIP 模型 1",
    "clip_name2": "CLIP 模型 2", "vae_name": "VAE 模型", "ckpt_name": "Checkpoint",
    "type": "載入類型", "weight_dtype": "權重精度", "device": "裝置",
    "lora_name": "LoRA", "strength_model": "LoRA 強度", "strength_clip": "CLIP 強度",
    "width": "寬", "height": "高", "batch_size": "批次", "length": "幀數",
    "ref_longest_edge": "參考圖長邊", "vl_target_size": "VLM 長邊",
    "ref_crop": "參考圖裁切", "ref_upscale": "參考圖縮放", "vl_crop": "VLM 裁切",
    "vl_upscale": "VLM 縮放", "to_ref": "送參考", "to_vl": "送 VLM",
    "ref_main_image": "主圖作參考", "vl_resize": "VLM 重設尺寸",
    "filename_prefix": "輸出檔名前綴", "return_full_refs_cond": "回傳完整參考條件",
    "normalize": "正規化", "apply_sky_clip": "天空裁切",
}

# 每個 widget 的「用途說明」(UI 滑過問號顯示;自訂節點查不到時用通用說明)
HINTS = {
    "prompt": "要模型怎麼改圖。例:修復老照片請保留身份、去塵、去刮痕、上色;寫得越具體越穩。",
    "instruction": "送給 Qwen VL 的系統指令(不是畫面內容)。通常不用改;它規定模型如何理解原圖與提示詞。",
    "text": "文字內容。",
    "image": "輸入圖:會先上傳到 Comfy 的 input/,再填進這支 LoadImage。",
    "seed": "隨機種子。同 seed + 同參數可重現同結果;要每次不同就改值。",
    "steps": "總取樣步數。4 步是 Lightning LoRA 的配方(約 1/10 時間);加到 8~20 會更細但慢很多,通常不需要。",
    "cfg": "引導強度。蒸餾/Lightning 模型必須維持 1.0;拉高會變糊、變髒。",
    "sampler_name": "取樣演算法。euler_ancestral 是有隨機性的通用首選;要完全穩定可試 euler。",
    "scheduler": "噪聲排程。beta57 是這套 2511 配方的預設;改別的會改變細節/對比傾向。",
    "denoise": "重繪程度。1.0 = 完全重新生成;調低保留更多原圖。實測:破損老照片需 0.85~0.95 才能清掉裂痕(0.55 幾乎沒修);想保留原片顆粒感可試 0.7。0.55 以下只會去噪。",
    "start_at_step": "從第幾步開始取樣(進階)。",
    "end_at_step": "到第幾步停止(進階)。",
    "add_noise": "是否在起始 latent 加入噪聲(進階)。",
    "unet_name": "UNET 主模型檔名(必須在 Comfy 的 models/diffusion_models/)。例:qwen_image_edit_2511_bf16.safetensors。",
    "weight_dtype": "權重精度。default 讓 Comfy 自動選;bf16 相容性最好。",
    "clip_name": "文字編碼器檔案(必須在 models/text_encoders/)。這支流程要 Qwen 2.5 VL 7B fp8。",
    "clip_name1": "文字編碼器 1。",
    "clip_name2": "文字編碼器 2。",
    "vae_name": "VAE 檔案(必須在 models/vae/)。Qwen Image 用 qwen_image_vae.safetensors。",
    "ckpt_name": "合一的 checkpoint 檔(必須在 models/checkpoints/)。",
    "type": "載入器類型。qwen_image 表示 Qwen Image 系列的文字編碼器格式。",
    "lora_name": "LoRA 檔案(必須在 models/loras/)。Lightning 4 步 LoRA 讓這支流程只用 4 步。",
    "strength_model": "LoRA 套用強度。1.0 = 照 LoRA 原意;太高會過曝/硬邊,太低則失去加速。",
    "strength_clip": "LoRA 套用到文字編碼器的強度(通常與主強度不同或為 0)。",
    "width": "輸出寬度(像素,建議 32 或 64 的倍數)。",
    "height": "輸出高度(像素)。",
    "ref_longest_edge": "參考圖長邊。調大 → 保留更多細節但 VRAM/時間上升;1536 是這支修復配方的平衡點。",
    "vl_target_size": "送給 Qwen VL 看的縮圖長邊。384 足夠讓模型理解構圖;調大只是更慢。",
    "ref_crop": "參考圖裁切方式。pad = 補邊不裁切(lz 會保留整張圖,修復老照片建議 pad)。",
    "ref_upscale": "參考圖縮放濾鏡。lanczos 最銳利,適合保留細節。",
    "vl_crop": "送 VL 的縮圖裁切方式(center = 置中裁)。",
    "vl_upscale": "送 VL 的縮圖縮放濾鏡。",
    "to_ref": "是否把輸入圖當「參考圖」(DiT 端會看到圖,是編輯的依據)。關掉就變成純文生圖。",
    "to_vl": "是否把輸入圖送給 Qwen VL(它會描述原圖,提示詞可據此改寫)。關掉可省時間但理解變弱。",
    "ref_main_image": "把原圖當主參考(採用它而不是其他參考圖)。",
    "vl_resize": "是否先把圖縮到 VL 的長邊再送 VL。",
    "return_full_refs_cond": "回傳完整參考條件(給後續節點用;這支流程必須開)。",
    "filename_prefix": "輸出檔名前綴(WEBUI 會自動改成 kietela_<任務id>)。",
    "batch_size": "一次生成幾張。",
    "length": "影片/序列長度(幀)。",
    "device": "執行裝置(通常留 default)。",
    "normalize": "是否正規化輸出。",
    "apply_sky_clip": "是否對天空區域做特殊處理。",
}

# 節點類型的補充說明(UI 標題滑過顯示)
NODE_HINTS = {
    "KSampler": "取樣器:從噪聲逐步去噪成圖。這支流程用 4 步 + Lightning LoRA。",
    "KSamplerAdvanced": "進階取樣器:可設定起始/結束步。",
    "UNETLoader": "載入 DiT 主模型。",
    "CLIPLoader": "載入文字編碼器。",
    "VAELoader": "載入 VAE(負責把 latent 解成圖片)。",
    "LoadImage": "輸入圖。",
    "SaveImage": "存檔節點;WEBUI 用它的檔名前綴找回結果。",
    "LoraLoaderModelOnly": "只套用到主模型的 LoRA。",
    "TextEncodeQwenImageEditPlusCustom_lrzjason": "Qwen 編輯專用編碼器:把提示詞 + 參考圖 configs 打包成 conditioning 與初始 latent。",
    "QwenEditConfigPreparer": "決定參考圖要怎麼預處理(裁切/縮放/長邊/是否送 VL)。",
    "ConditioningZeroOut": "把條件清零,當作負向提示(蒸餾模型用)。",
    "VAEDecode": "latent → 圖片。",
    "PreviewImage": "預覽(不寫檔)。",
}


def hint_for(p: dict[str, Any]) -> str:
    """給參數的文字提示:先查 widget 專屬說明,否則用節點類型說明。"""
    h = HINTS.get(str(p.get("widget") or ""))
    if h:
        return h
    nh = NODE_HINTS.get(str(p.get("node_type") or ""))
    if nh:
        return nh
    return f"節點 {p.get('node_type')} #{p.get('node')} 的 {p.get('widget')} 參數。"

# 由 widget 名稱推分類
SEM_BY_WIDGET = {
    "prompt": "prompt", "instruction": "prompt",
    "image": ("image", "input_image"),
    "seed": ("sampler", "seed"), "noise_seed": ("sampler", "seed"),
    "steps": ("sampler", "steps"), "step": ("sampler", "steps"),
    "cfg": ("sampler", "cfg"),
    "sampler_name": ("sampler", "sampler"), "scheduler": ("sampler", "scheduler"),
    "denoise": ("sampler", "denoise"),
    "unet_name": ("model", "model_file"), "clip_name": ("model", "model_file"),
    "clip_name1": ("model", "model_file"), "clip_name2": ("model", "model_file"),
    "vae_name": ("model", "model_file"), "ckpt_name": ("model", "model_file"),
    "weight_dtype": ("model", "weight_dtype"), "type": ("model", "model_type"),
    "lora_name": ("lora", "lora_file"), "strength_model": ("lora", "lora_strength"),
    "strength_clip": ("lora", "lora_strength"),
    "filename_prefix": ("output", "prefix"),
}
SIZE_WIDGETS = {"width", "height", "ref_longest_edge", "vl_target_size", "length"}
SAMPLER_EXTRA = {"start_at_step", "end_at_step", "add_noise", "return_with_leftover_noise"}


def _classify(n: dict, widget: str, val: Any) -> tuple[str, str, str]:
    """回傳 (category, semantic, label)。"""
    t = str(n.get("type") or "")
    if widget in ("prompt", "instruction"):
        return "prompt", "prompt", LABELS.get(widget, widget)
    if widget in SEM_BY_WIDGET and isinstance(SEM_BY_WIDGET[widget], tuple):
        cat, sem = SEM_BY_WIDGET[widget]
        if widget == "image" and t not in IMAGE_SOURCE_TYPES:
            return "other", "", LABELS.get(widget, widget)
        return cat, sem, LABELS.get(widget, widget)
    if widget in SIZE_WIDGETS:
        if widget in ("width", "height") and "LATENT" not in t.upper():
            return "other", "", LABELS.get(widget, widget)
        return "size", "", LABELS.get(widget, widget)
    if widget in SAMPLER_EXTRA and t in SAMPLER_TYPES:
        return "sampler", "", LABELS.get(widget, widget)
    if widget in ("text", "positive", "negative") and _is_prompt_node(n):
        return "prompt", "prompt", LABELS.get(widget, widget)
    return "other", "", LABELS.get(widget, widget)


def scan_workflow(doc: dict) -> dict[str, Any]:
    """掃描 workflow → 全面參數化的欄位清單(每個節點的每個 widget 都是一個可調項)。

    參數 id = ``<node_id>:<widget>``;分類決定 UI 分頁(提示詞/輸入/模型/取樣/尺寸/輸出/其他)。
    """
    nodes = doc.get("nodes") or []
    params: list[dict[str, Any]] = []
    roles: dict[str, Any] = {"image_node": None, "prompt_node": None, "save_node": None,
                             "sampler_node": None, "model_nodes": [], "lora_nodes": []}
    other_nodes: list[str] = []

    for n in nodes:
        if n.get("mode") in (2, 4):  # muted / bypass 節點不參與
            continue
        t = str(n.get("type") or "")
        wm = _widget_map(n)
        title = str(n.get("title") or t)
        node_id = str(n.get("id") or "")
        for widget, val in wm.items():
            if widget in META_WIDGETS:
                continue
            cat, sem, label = _classify(n, widget, val)
            kind = _param_kind_from_value(val, widget)
            if widget in ("denoise", "cfg", "strength_model", "strength_clip") and isinstance(val, int):
                kind = "number"  # KSampler 把 1.0 存成 1,型別需維持浮點
            p: dict[str, Any] = {
                "id": f"{node_id}:{widget}", "node": node_id, "widget": widget,
                "kind": kind, "label": label, "category": cat, "node_type": t,
                "node_title": title, "value": val,
                "hint": hint_for({"widget": widget, "node_type": t, "node": node_id}),
                "node_hint": NODE_HINTS.get(t, ""),
            }
            if sem:
                p["semantic"] = sem
            if kind == "int":
                p["min"], p["max"], p["step"] = 0, 2147483647 if widget in ("seed", "noise_seed") else 100000, 1
                if widget in ("width", "height"):
                    p.update(min=64, max=4096, step=64)
                elif widget in ("ref_longest_edge", "vl_target_size"):
                    p.update(min=256, max=2048, step=64)
            elif kind == "number":
                if widget in ("denoise", "strength_model", "strength_clip"):
                    p.update(min=0.0, max=2.0, step=0.01)
                elif widget == "cfg":
                    p.update(min=0.0, max=20.0, step=0.01)
                else:
                    p.update(min=0.0, max=20.0, step=0.01)
            elif kind == "bool":
                pass
            params.append(p)
            # 角色記錄
            if sem == "input_image" and roles["image_node"] is None:
                roles["image_node"] = node_id
            if sem == "prompt" and roles["prompt_node"] is None:
                roles["prompt_node"] = node_id
            if t in SAMPLER_TYPES and roles["sampler_node"] is None:
                roles["sampler_node"] = node_id
            if sem == "model_file" and node_id not in roles["model_nodes"]:
                roles["model_nodes"].append(node_id)
            if sem in ("lora_file",) and node_id not in roles["lora_nodes"]:
                roles["lora_nodes"].append(node_id)
            if t == "SaveImage" and roles["save_node"] is None:
                roles["save_node"] = node_id
        if not wm:
            other_nodes.append(f"{node_id}:{t}")

    uniq: dict[str, dict[str, Any]] = {}
    for p in params:
        uniq[p["id"]] = p
    order = list(CAT_LABELS.keys())
    params = sorted(uniq.values(), key=lambda p: (order.index(p["category"])
                                                  if p["category"] in order else 99, int(p["node"]) if p["node"].isdigit() else 0, p["widget"]))
    roles["widgetless_nodes"] = other_nodes
    roles["defaults"] = {p["id"]: p.get("value") for p in params}
    return {"params": params, "roles": roles}


# ---------------------------------------------------------------------------
# 工作流目錄(comfy_workflows/)
# ---------------------------------------------------------------------------
def _wf_files() -> list[Path]:
    return sorted(COMFY_WF_DIR.glob("*.json")) if COMFY_WF_DIR.is_dir() else []


def _wf_id(p: Path) -> str:
    return p.stem


def workflow_meta(doc: dict[str, Any]) -> dict[str, Any]:
    """讀取工作流內嵌的說明(extra.kietela):label / note / color_mode / requires。"""
    extra = doc.get("extra") or {}
    meta = extra.get("kietela") if isinstance(extra, dict) else None
    if not isinstance(meta, dict):
        meta = {}
    ls = meta.get("lora_switch") if isinstance(meta.get("lora_switch"), dict) else {}
    presets = []
    for it in (ls.get("presets") or []):
        if isinstance(it, dict) and it.get("file"):
            presets.append({"name": str(it.get("name") or it["file"])[:40],
                            "file": str(it["file"]), "strength": float(it.get("strength") or 0),
                            "note": str(it.get("note") or "")})
    # 通用參數預設(如「畫質 25 步 / 快速 4 步」):一組 name→{參數id:值},UI 一鍵切換
    pps = []
    for it in (meta.get("param_presets") or []):
        if isinstance(it, dict) and it.get("name") and isinstance(it.get("values"), dict) and it["values"]:
            pps.append({"name": str(it["name"])[:40],
                        "values": {str(k): v for k, v in it["values"].items()},
                        "note": str(it.get("note") or "")})
    return {
        "label": str(meta.get("label") or ""),
        "notes": [str(x) for x in (meta.get("notes") or []) if str(x).strip()],
        "color_mode": str(meta.get("color_mode") or ""),
        "color_note": str(meta.get("color_note") or ""),
        "requires": meta.get("requires") if isinstance(meta.get("requires"), dict) else {},
        "lora_switch": {
            "node": str(ls.get("node") or ""), "widget": str(ls.get("widget") or "strength_model"),
            "file_widget": str(ls.get("file_widget") or "lora_name"),
            "presets": presets,
        } if presets else {},
        "param_presets": pps,
    }


def catalog_item(p: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads(p.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        return None
    parts = p.stem.split("__", 1)
    cat = parts[0] if len(parts) > 1 else "other"
    name = parts[1] if len(parts) > 1 else p.stem
    scan = scan_workflow(doc)
    meta = workflow_meta(doc)
    return {"id": _wf_id(p), "file": p.name, "category": cat, "name": name,
            "label": meta["label"] or name,
            "color_mode": meta["color_mode"],
            "color_note": meta["color_note"],
            "notes": meta["notes"],
            "node_count": len(doc.get("nodes") or []),
            "param_count": len(scan["params"]),
            "roles": scan["roles"], "mtime": int(p.stat().st_mtime)}


def catalog() -> dict[str, Any]:
    items = []
    for p in _wf_files():
        it = catalog_item(p)
        if it:
            items.append(it)
    cats: dict[str, list] = {}
    for it in items:
        cats.setdefault(it["category"], []).append(it)
    return {"dir": str(COMFY_WF_DIR), "items": items,
            "categories": [{"key": k, "items": v} for k, v in cats.items()]}


def load(wid: str) -> dict[str, Any]:
    p = COMFY_WF_DIR / f"{Path(str(wid)).stem}.json"
    if not p.is_file():
        raise FileNotFoundError(f"找不到工作流: {wid}")
    doc = json.loads(p.read_text(encoding="utf-8", errors="replace"))
    scan = scan_workflow(doc)
    meta = workflow_meta(doc)
    return {"id": _wf_id(p), "file": p.name, "doc": doc, "params": scan["params"],
            "roles": scan["roles"],
            "has_colmode": any(">COLMODE<" in str(x.get("value") or "") for x in scan["params"]),
            **meta}


def save_workflow(name: str, doc: dict[str, Any]) -> dict[str, Any]:
    """把(可能已改過參數的)workflow JSON 存回 comfy_workflows/。"""
    safe = re.sub(r"[^\w\-.]", "_", str(name or "workflow"))[:80]
    if not safe.lower().endswith(".json"):
        safe += ".json"
    p = COMFY_WF_DIR / safe
    p.write_text(json.dumps(doc, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"file": p.name, "id": p.stem}


def import_workflow(src: str, name: str = "") -> dict[str, Any]:
    srcp = Path(str(src))
    if not srcp.is_file():
        raise FileNotFoundError(str(src))
    doc = json.loads(srcp.read_text(encoding="utf-8", errors="replace"))
    return save_workflow(name or srcp.name, doc)


# ---------------------------------------------------------------------------
# 套用參數:把 UI 值寫進 workflow 的 widgets_values
# ---------------------------------------------------------------------------
def apply_params(doc: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    """values: {param_id: 值}(param_id = '<node>:<widget>')。就地修改並回傳。"""
    by_id = {str(n.get("id")): n for n in (doc.get("nodes") or [])}
    for pid, val in (values or {}).items():
        node_id, _, widget = str(pid).partition(":")
        n = by_id.get(node_id)
        if not n:
            continue
        vals = n.get("widgets_values")
        if isinstance(vals, dict):
            vals[widget] = val
            continue
        if not isinstance(vals, list):
            continue
        pos = _widget_positions(n)
        idx = pos.get(widget)
        if idx is None or idx >= len(vals):
            continue
        # combo 類(取樣器/排程器/模型檔)要留字串;數值類不轉字串
        vals[idx] = val
    return doc


def build_api_graph(doc: dict[str, Any]) -> dict[str, Any]:
    """UI workflow → Comfy API(graph)格式:只留連線 + widgets → inputs。"""
    nodes = doc.get("nodes") or []
    links = {l[0]: l for l in (doc.get("links") or []) if isinstance(l, list) and len(l) >= 5}
    graph: dict[str, Any] = {}
    for n in nodes:
        if n.get("mode") in (2, 4):  # muted / bypass
            continue
        nid = str(n.get("id"))
        inputs: dict[str, Any] = {}
        wm = _widget_map(n)
        for i, slot in enumerate(n.get("inputs") or []):
            link_id = slot.get("link")
            if link_id is not None and link_id in links:
                src = links[link_id]
                inputs[str(slot.get("name"))] = [str(src[1]), int(src[2])]
            else:
                w = slot.get("widget")
                if isinstance(w, dict) and w.get("name") in wm:
                    inputs[str(w["name"])] = wm[str(w["name"])]
        # 沒有 inputs 定義但有 widgets(老節點) → 直接以 widgets_values 順序寫入
        if not inputs and isinstance(n.get("widgets_values"), list) and wm:
            inputs.update(wm)
        graph[nid] = {"class_type": str(n.get("type")),
                      "inputs": inputs,
                      "_meta": {"title": n.get("title") or str(n.get("type"))}}
    return graph


# ---------------------------------------------------------------------------
# 執行(連 Comfy)
# ---------------------------------------------------------------------------
def _session(base: str) -> requests.Session:
    s = requests.Session()
    s.headers.update({"User-Agent": "KIETELA-comfy-run"})
    s.base_url = base.rstrip("/")  # type: ignore[attr-defined]
    return s


def upload_image(base: str, path: str, timeout: float = 30.0) -> str:
    """上傳圖片到 Comfy(/upload/image),回傳 Comfy 端的檔名(含子資料夾)。"""
    p = Path(str(path))
    if not p.is_file():
        raise FileNotFoundError(str(path))
    with open(p, "rb") as fh:
        files = {"image": (p.name, fh, "application/octet-stream")}
        data = {"type": "input", "overwrite": "true"}
        r = requests.post(base.rstrip("/") + "/upload/image", files=files, data=data, timeout=timeout)
    if r.status_code >= 300:
        raise RuntimeError(f"上傳失敗 HTTP {r.status_code}: {r.text[:300]}")
    j = r.json()
    name = str(j.get("name") or p.name)
    sub = str(j.get("subfolder") or "")
    return f"{sub}/{name}".lstrip("/") if sub else name


def submit(base: str, graph: dict[str, Any], client_id: str = "", timeout: float = 30.0) -> str:
    body = {"prompt": graph, "client_id": client_id or uuid.uuid4().hex}
    r = requests.post(base.rstrip("/") + "/prompt", json=body, timeout=timeout)
    if r.status_code >= 300:
        detail = ""
        try:
            j = r.json()
            detail = json.dumps(j.get("error") or j, ensure_ascii=False)[:600]
        except Exception:
            detail = r.text[:400]
        raise RuntimeError(f"Comfy 拒絕工作流(HTTP {r.status_code}):{detail}")
    j = r.json()
    if j.get("node_errors"):
        raise RuntimeError("Comfy 節點錯誤:" + json.dumps(j["node_errors"], ensure_ascii=False)[:600])
    pid = str(j.get("prompt_id") or "")
    if not pid:
        raise RuntimeError("Comfy 沒有回傳 prompt_id")
    return pid


def wait_history(base: str, prompt_id: str, total_seconds: float = 600.0,
                 poll: float = 2.0, progress=None) -> dict[str, Any]:
    """輪詢 /history/<prompt_id> 直到完成。progress(frac, text) 可回報。"""
    t0 = time.time()
    last_q = -1
    while time.time() - t0 < total_seconds:
        try:
            r = requests.get(base.rstrip("/") + f"/history/{prompt_id}", timeout=15)
            if r.status_code == 200:
                h = r.json() or {}
                if prompt_id in h:
                    item = h[prompt_id] or {}
                    st = (item.get("status") or {})
                    if st.get("completed") or st.get("status_str") == "success":
                        return item
                    if st.get("status_str") == "error":
                        raise RuntimeError("Comfy 執行錯誤:" + json.dumps(st.get("messages") or [], ensure_ascii=False)[:600])
        except requests.RequestException:
            pass
        try:  # /queue 取排隊位置(可選,失敗不影響)
            q = requests.get(base.rstrip("/") + "/queue", timeout=8).json() or {}
            running = q.get("queue_running") or []
            pending = q.get("queue_pending") or []
            pos = 0
            for i, it in enumerate(running + pending):
                if isinstance(it, list) and len(it) > 1 and str(it[1]) == prompt_id:
                    pos = i
                    break
            if pos != last_q:
                last_q = pos
                if progress:
                    progress(min(0.9, (time.time() - t0) / max(1.0, total_seconds)),
                             f"Comfy 佇列第 {pos + 1} 位…")
        except Exception:
            pass
        time.sleep(poll)
    raise RuntimeError(f"Comfy 逾時({int(total_seconds)}s 仍在執行)")


def outputs_of(item: dict[str, Any]) -> list[dict[str, Any]]:
    """history 結果 → [{filename, subfolder, type, node}]。"""
    out = []
    for node_id, res in (item.get("outputs") or {}).items():
        for img in (res.get("images") or []):
            if isinstance(img, dict) and img.get("filename"):
                out.append({**img, "node": str(node_id)})
    return out


def download_image(base: str, info: dict[str, Any], dest: Path, timeout: float = 60.0) -> Path:
    params = {"filename": info.get("filename", ""),
              "subfolder": info.get("subfolder", ""),
              "type": info.get("type", "output")}
    r = requests.get(base.rstrip("/") + "/view", params=params, timeout=timeout)
    if r.status_code >= 300:
        raise RuntimeError(f"取圖失敗 HTTP {r.status_code}")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return dest


def _pillow():
    """Pillow 延遲載入(只在需要色彩回接時用)。"""
    from PIL import Image  # noqa
    return Image


def color_transfer(src_path: str, dst_path: str, strength: float = 1.0) -> bool:
    """把修復圖的「亮度/結構」配上原圖的「色調」,讓顏色真正保留原片。

    Pillow 沒有內建 color transfer,這裡用簡化版 LAB 統計匹配:
    1. 原圖與修復圖各自轉 LAB
    2. 取原圖 a/b(色度)通道的 mean/std
    3. 把修復圖的 a/b 映射成同樣的分佈(mean+std 匹配),L(亮度)完全不動
    4. 以 strength 混合(0=不變,1=全量)
    這樣裂痕被抹掉、細節被補回,但整體色調/冷暖/飽和度回到原片,
    不會出現「AI 自己決定膚色」的偏色。
    """
    Image = _pillow()
    try:
        s = Image.open(src_path).convert("RGB")
        d = Image.open(dst_path).convert("RGB")
    except Exception:
        return False
    if s.size != d.size:
        s = s.resize(d.size, Image.LANCZOS)
    import numpy as np

    def lab(im):
        a = np.asarray(im, dtype=np.float32) / 255.0
        rgb = a.reshape(-1, 3)
        # sRGB -> linear -> XYZ -> LAB (D65)
        lin = np.where(rgb <= 0.04045, rgb / 12.92, ((rgb + 0.055) / 1.055) ** 2.4)
        m = np.array([[0.4124564, 0.3575761, 0.1914378],
                      [0.2126729, 0.7151522, 0.0721750],
                      [0.0193339, 0.1191920, 0.9503041]], np.float32)
        xyz = lin @ m.T
        xyz /= np.array([0.95047, 1.0, 1.08883], np.float32)
        f = np.where(xyz > 0.008856, xyz ** (1 / 3), 7.787 * xyz + 16 / 116)
        l = 116 * f[:, 1] - 16
        aa = 500 * (f[:, 0] - f[:, 1])
        bb = 200 * (f[:, 1] - f[:, 2])
        return l.reshape(a.shape[:2]), aa.reshape(a.shape[:2]), bb.reshape(a.shape[:2])

    def from_lab(l, aa, bb):
        l = l.astype(np.float32)
        fy = (l + 16) / 116
        fx = fy + aa / 500
        fz = fy - bb / 200
        xyz = np.stack([
            np.where(fx ** 3 > 0.008856, fx ** 3, (fx - 16 / 116) / 7.787),
            np.where(fy ** 3 > 0.008856, fy ** 3, (fy - 16 / 116) / 7.787),
            np.where(fz ** 3 > 0.008856, fz ** 3, (fz - 16 / 116) / 7.787),
        ], axis=-1)
        xyz *= np.array([0.95047, 1.0, 1.08883], np.float32)
        rgb = xyz @ np.linalg.inv(np.array([[0.4124564, 0.3575761, 0.1914378],
                                            [0.2126729, 0.7151522, 0.0721750],
                                            [0.0193339, 0.1191920, 0.9503041]], np.float32)).T
        out = np.where(rgb <= 0.0031308, 12.92 * rgb, 1.055 * np.power(np.clip(rgb, 0, None), 1 / 2.4) - 0.055)
        return Image.fromarray((np.clip(out, 0, 1) * 255).astype(np.uint8).reshape(np.asarray(d).shape))

    try:
        ls, asx, bsx = lab(s)
        ld, ad, bd = lab(d)
        k = float(max(0.0, min(1.0, strength)))
        # 完整 Reinhard 匹配:亮度 L 與色度 a/b 都對回原圖分佈
        # (只對 a/b 的話,AI 重建的明暗與整體色溫仍會偏,實測 RGB 均值差 17 以上)
        l2 = ld * (1 - k) + ((ld - float(ld.mean())) / float(ld.std() + 1e-6)
                             * float(ls.std() + 1e-6) + float(ls.mean())) * k
        a2 = ad * (1 - k) + ((ad - float(ad.mean())) / float(ad.std() + 1e-6)
                             * float(asx.std() + 1e-6) + float(asx.mean())) * k
        b2 = bd * (1 - k) + ((bd - float(bd.mean())) / float(bd.std() + 1e-6)
                             * float(bsx.std() + 1e-6) + float(bsx.mean())) * k
        from_lab(l2, a2, b2).save(dst_path)
        return True
    except Exception:
        return False


def preflight(base: str, wid: str) -> dict[str, Any]:
    """跑之前查:工作流用到的節點類型 / 模型檔在 Comfy 上是否都存在。

    回傳 {ok, missing_nodes:[{node,class}], missing_models:[{param,file,available}]}。
    只讀 /object_info(輕量,不佔 GPU)。
    """
    wf = load(wid)
    doc = wf["doc"]
    try:
        info = requests.get(base.rstrip("/") + "/object_info", timeout=20).json() or {}
    except Exception as exc:
        return {"ok": False, "error": f"讀不到 Comfy /object_info: {exc}",
                "missing_nodes": [], "missing_models": []}
    node_classes = set(info.keys())
    missing_nodes = []
    for n in doc.get("nodes") or []:
        if n.get("mode") in (2, 4):
            continue
        t = str(n.get("type") or "")
        if t and t not in node_classes:
            missing_nodes.append({"node": str(n.get("id")), "class": t})
    missing_models = []
    for p in wf["params"]:
        if p.get("semantic") not in ("model_file", "lora_file"):
            continue
        val = str(p.get("value") or "")
        cls = str(p.get("node_type") or "")
        if not val or cls not in node_classes:
            continue
        combo = None
        try:
            slots = info[cls].get("input") or {}
            req = (slots.get("required") or {}).get(p["widget"])
            opt = (slots.get("optional") or {}).get(p["widget"])
            combo = (req or opt or [None])[0]
        except Exception:
            combo = None
        if isinstance(combo, list) and combo and val not in combo:
            opts = [c for c in combo if isinstance(c, str)]
            key = val.lower().replace(".safetensors", "")
            near = [c for c in opts if any(tok and tok in c.lower() for tok in key.split("_")[:2])][:5]
            missing_models.append({"param": p["id"], "label": p["label"], "file": val,
                                   "available": near, "total": len(opts)})
    return {"ok": not missing_nodes and not missing_models,
            "missing_nodes": missing_nodes, "missing_models": missing_models}


# 提示詞裡的顏色模式佔位符:工作流作者寫 >COLMODE<,執行時按 UI 選項替換
#   keep    = 原色:只修損傷/補細節,顏色完全照原片(下載後再做一次 LAB 色彩回接,確保真的是原色)
#   bw      = 黑白:輸出純灰階,保留原片明暗層次(不上色)
#   recolor = AI 調色:模型自行重建自然色彩(適合褪色/發黃/泛黃的老照片)
COLMODE_MARK = ">COLMODE<"
COLMODE_TEXT = {
    "keep": "Preserve the exact colors of the original photograph: keep its existing color balance, tone, warmth, "
            "saturation and contrast exactly as they are. Do NOT recolorize, do NOT shift hues, do NOT de-saturate. "
            "Only repair damage and enhance detail.",
    "bw": "Keep this photograph black and white: pure grayscale output, no colorization, no tint, no hue of any kind. "
          "Preserve the original monochrome tonal range and contrast; only repair damage and restore detail.",
    "recolor": "Recolorize this faded photograph with lifelike natural colors: faithful skin tones, clothing and "
               "background colors, true-to-life saturation, neutral white balance, no stylization.",
}
COLMODE_CHOICES = [
    ("keep", "🎨 原色(只修損傷,色彩照原片)"),
    ("bw", "⬛ 黑白(灰階)"),
    ("recolor", "🌈 AI 調色(重新上色)"),
]


def has_colmode(wf: dict[str, Any]) -> bool:
    return any(COLMODE_MARK in str(p.get("value") or "") for p in (wf.get("params") or []))


def _substitute_colmode(vals: dict[str, Any], color_mode: str) -> None:
    for k, v in list(vals.items()):
        if isinstance(v, str) and COLMODE_MARK in v:
            vals[k] = v.replace(COLMODE_MARK, COLMODE_TEXT.get(color_mode, COLMODE_TEXT["keep"]))


def run_workflow(base: str, wid: str, values: dict[str, Any], image_path: str = "",
                 color_mode: str = "keep", sharpen: float = 28.0, post_enabled: bool = True,
                 progress=None, timeout: float = 600.0,
                 keep_prefix: str = "") -> dict[str, Any]:
    """一支工作流的完整執行:套參數 → (上傳輸入圖) → 提交 → 等待 → 取回圖。

    image_path:使用者選的輸入圖(會覆蓋 workflow 的輸入圖 widget 值)。
    keep_prefix:輸出檔名前綴(預設自動用 kietela_<task>)。
    """
    wf = load(wid)
    doc = wf["doc"]
    vals = dict(values or {})
    if has_colmode(wf):
        _substitute_colmode(vals, str(color_mode or "keep"))
        # 提示詞可能沒被 UI 改過(values 裡沒有它)→ 先把預設值(含佔位符)補進去再替換,
        # 否則 Comfy 會收到字面 >COLMODE< 並干擾生成。
        for p in wf["params"]:
            if COLMODE_MARK in str(p.get("value") or "") and p["id"] not in vals:
                vals[p["id"]] = str(p.get("value") or "")
        _substitute_colmode(vals, str(color_mode or "keep"))
    if image_path:
        # 找到 image 類參數並寫入(若有多個輸入圖,只覆蓋標 semantic=input_image 的第一個)
        img_params = [p for p in wf["params"] if p.get("semantic") == "input_image"]
        if not img_params:
            raise RuntimeError("這支工作流沒有可用的圖片輸入節點(需 LoadImage)")
        up = upload_image(base, image_path) if not str(image_path).startswith("__uploaded__") else str(image_path)[12:]
        vals[img_params[0]["id"]] = up
    for p in wf["params"]:
        if p.get("category") == "output" and not keep_prefix:
            continue
    if keep_prefix:
        out_params = [p for p in wf["params"] if p.get("category") == "output"]
        if out_params:
            vals[out_params[0]["id"]] = keep_prefix
    apply_params(doc, vals)
    graph = build_api_graph(doc)
    if progress:
        progress(0.05, "提交到 Comfy…")
    pid = submit(base, graph)
    if progress:
        progress(0.1, f"Comfy 執行中(prompt {pid[:8]}…)")
    item = wait_history(base, pid, total_seconds=timeout, progress=progress)
    outs = outputs_of(item)
    if not outs:
        raise RuntimeError("Comfy 完成但沒有輸出圖片(SaveImage / PreviewImage 都空)")
    dest_dir = COMFY_OUT_DIR
    files = []
    for i, o in enumerate(outs):
        name = Path(str(o.get("filename") or "out.png")).name
        safe = re.sub(r"[^\w\-.]", "_", name)[-120:]
        dest = dest_dir / f"{keep_prefix or 'comfy'}_{i}_{safe}" if keep_prefix else dest_dir / safe
        download_image(base, o, dest)
        # 不上色(keep):提示詞只能「要求」保留顏色,模型仍會重建色調 →
        # 原色(keep):提示詞只能「要求」,模型仍會重建色調 → 下載後再做 LAB 色彩回接(亮度+色度都對回原片)
        # 黑白(bw):提示詞通常夠,但模型偶爾殘留偏色 → 強制轉純灰階保險
        mode = str(color_mode or "keep")
        if mode == "keep" and image_path and Path(str(image_path)).is_file():
            try:
                ok = color_transfer(image_path, str(dest), strength=1.0)
                if progress:
                    progress(0.98, "色彩回接原圖…" if ok else "色彩回接失敗(保留模型輸出)")
            except Exception:
                pass
        elif mode == "bw":
            try:
                Image = _pillow()
                Image.open(str(dest)).convert("L").convert("RGB").save(str(dest))
                if progress:
                    progress(0.98, "轉純灰階…")
            except Exception:
                pass
        # 去膠感:模型在 1MP 上重建,皮膚細節天生偏軟。用 unsharp mask 還原高頻,
        # 比 4x 超分便宜(4x 超分在 24GB 卡上會爆 VRAM)。
        try:
            amt = float(sharpen or 0)
        except Exception:
            amt = 0.0
        if amt > 0 and post_enabled:
            try:
                Image = _pillow()
                from PIL import ImageFilter
                im = Image.open(str(dest)).convert("RGB")
                # radius 小、amount 中:只補毛孔/髮絲,不產生光暈
                im = im.filter(ImageFilter.UnsharpMask(radius=1.2, percent=int(amt), threshold=2))
                im.save(str(dest))
                if progress:
                    progress(0.99, f"銳化細節 +{int(amt)}%…")
            except Exception:
                pass
        files.append(str(dest))
    if progress:
        progress(1.0, "完成")
    return {"prompt_id": pid, "files": files, "outputs": outs,
            "workflow": wf["id"], "values": vals}
