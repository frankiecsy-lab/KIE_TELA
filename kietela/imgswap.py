# -*- coding: utf-8 -*-
"""圖片換人(多模型):靜態圖層面的主體替換。

與「🎭 視頻換人」互補 —— 本工具處理**單張圖片**:
原圖 + 新人圖(1~3 張)+ 可選遮罩(臉/頭/全身)→ tela render 靜態圖(`--frames 1 --image-vae auto`)。

兩種模式(同一管線,差在 --canvas/--mask/--denoise):
- **遮罩換臉(局部重繪)**:`--canvas 原圖 --mask 遮罩 --denoise 0.55~0.85`,
  遮罩外像素不動(官方 13c 語義)。可勾 **FaceFix** 走裁切重繪(3–7× 快、更銳利)。
- **整圖重繪**:原圖作為 `<Picture 1>` 一起送 `--ref`,不加 mask、denoise 1.0。
  整張重建但鎖原構圖,適合新人與原圖構圖差異大。

「多模型」= 同一輸入一次提交多個模型/配方,單 GPU 佇列串行;成品 meta 記 flow=模型 label,
方便肉眼與 ⚖ 比較。模型清單是資料(IMGSWAP_PRESETS + config.imgswap_presets),不是硬編碼分支:
- `kind=image`:MiniMax-H3-Image 靜態底座(`--image-vae auto`,純參考 T2I)。
- `kind=ref2va`:Ref2VA 底座 + `--frames 1 --image-vae auto`(官方零樣本參考生圖),
  可疊蒸餾 LoRA(Pika 6步 / AnyFlow2 4步 / Acc-8Step)或 25 步原生。
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import engine
from .config import IMGSWAP_PRESETS, IMGSWAP_REF2VA_EXTRA, get_config

# 遮罩換人 denoise 建議窗(低=只換臉,高=連構圖一起變)
DENOISE_MIN, DENOISE_MAX = 0.45, 0.95


def presets() -> list[dict[str, Any]]:
    """合併內建與自訂 imgswap 模型清單(同 id 覆蓋;config 可自訂/隱藏)。"""
    cfg = get_config()
    merge: dict[str, dict[str, Any]] = {}
    for p in IMGSWAP_PRESETS + IMGSWAP_REF2VA_EXTRA:
        if isinstance(p, dict) and p.get("id"):
            merge[str(p["id"])] = dict(p)
    for p in (cfg.get("imgswap_presets") or []):
        if not isinstance(p, dict) or not p.get("id"):
            continue
        pid = str(p["id"])
        base = dict(merge.get(pid) or {})
        base.update({k: v for k, v in p.items() if v not in (None, "")})
        base["id"] = pid
        merge[pid] = base
    out = []
    for pid, p in merge.items():
        if p.get("hidden"):
            continue
        p.setdefault("label", pid)
        p.setdefault("kind", "image")
        p.setdefault("steps", 6)
        out.append(p)
    return out


def model_by_id(model_id: str) -> dict[str, Any]:
    pid = str(model_id or "").strip()
    all_ = presets()
    for p in all_:
        if p["id"] == pid:
            return p
    cfg = get_config()
    for p in all_:
        if p["id"] == str(cfg.get("default_imgswap_model") or ""):
            return p
    return all_[0]


def lora_items(model: dict[str, Any]) -> list[dict[str, Any]]:
    """模型 lora 欄位(file[:strength[:fold|branch|ref]])→ _lora_flags 的 items。

    注意:不得把整串塞進 path —— _safe_name 會再拼 `:strength`,產生 `:1.0:1.0` 這種壞 spec。
    """
    raw = str(model.get("lora") or "").strip()
    if not raw or raw == "none":
        return []
    parts = raw.split(":")
    item: dict[str, Any] = {"path": parts[0]}
    if len(parts) > 1 and _is_num(parts[1]):
        item["strength"] = float(parts[1])
    if len(parts) > 2 and parts[2] in ("fold", "branch", "ref"):
        item["mode"] = parts[2]
    return [item]


def _checkpoint_exists(name: str) -> bool:
    """模型檔是否在本機任何模型根(只用來前端顯示 ⚠,不阻擋提交)。"""
    cfg = get_config()
    nm = Path(str(name or "")).name
    if not nm:
        return False
    for root in (cfg.get("tela_models_dir"), cfg.get("models_dir")):
        if not root:
            continue
        for sub in ("diffusion_models", "checkpoints"):
            if (Path(root) / sub / nm).is_file():
                return True
    return False


def catalog() -> list[dict[str, Any]]:
    """前端模型卡:預設清單 + checkpoint 是否本機存在。"""
    return [{**p, "checkpoint_ok": _checkpoint_exists(p.get("checkpoint") or ""),
             "is_viggle": p.get("kind") == "viggle"}
            for p in presets()]


def mask_spec(params: dict[str, Any]) -> str:
    """--mask <path>[:invert][:grow=N][:feather=N](與 engine._mask_flags 同語義)。"""
    path = str(params.get("mask_path") or "").strip()
    if not path:
        return ""
    opts = []
    if params.get("mask_invert"):
        opts.append("invert")
    grow = _int_or(params.get("mask_grow"), 0)
    if grow:
        opts.append(f"grow={grow}")
    feather = _int_or(params.get("mask_feather"), 0)
    if feather:
        opts.append(f"feather={feather}")
    return path + (":" + ":".join(opts) if opts else "")


def _int_or(v: Any, default: int = 0) -> int:
    try:
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _is_num(v: Any) -> bool:
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


is_num = _is_num


_ASPECT_PROBE: dict[str, str] = {}


def _orig_aspect(path: str) -> str:
    """原圖(或影片首幀)的長寬比 → ASPECTS 名稱(快取,避免每次 preview 都 probe)。"""
    key = str(path or "")
    if not key:
        return ""
    if key in _ASPECT_PROBE:
        return _ASPECT_PROBE[key]
    try:
        info = engine.probe_media(Path(key))
        w, h = int(info.get("w") or 0), int(info.get("h") or 0)
        out = engine.aspect_from_dims(w, h) if (w and h) else ""
    except Exception:
        out = ""
    _ASPECT_PROBE[key] = out
    return out


def _ref_with_size(path: str, size: str) -> str:
    """補 :size 後綴(已帶 :0.92mp / :WxH 後綴則不重複)。"""
    p = str(path).strip()
    if re.search(r":\s*(?:\d+x\d+|\d+(?:\.\d+)?mp)\s*$", p):
        return p
    return f"{p}:{size}"


def newcomer_items(params: dict[str, Any]) -> list[dict[str, Any]]:
    """新人參考圖(路徑或 dict{path,size});預設 0.92mp(17862 官方換人角色圖上限)。"""
    items = params.get("ref_images") or params.get("ref_items") or []
    out: list[dict[str, Any]] = []
    for it in items:
        if isinstance(it, str):
            spec = it.strip()
            if not spec:
                continue
            m = re.match(r"^(.+?):(\d+x\d+|\d+(?:\.\d+)?mp)$", spec)
            if m and Path(m.group(1)).suffix:
                out.append({"path": m.group(1), "size": m.group(2)})
            else:
                out.append({"path": spec, "size": "0.92mp"})
        elif isinstance(it, dict) and str(it.get("path") or "").strip():
            d: dict[str, Any] = {"path": it["path"], "size": str(it.get("size") or "0.92mp")}
            if it.get("extra"):
                d["extra"] = it["extra"]
            out.append(d)
    return out


def build_cmd(params: dict[str, Any], prompt_file: str, neg_file: str,
              out_path: Path) -> tuple[list[str], dict[str, Any]]:
    """tela render 靜態圖換人;模型與取樣參數取自 params._model(缺則按 model id 解析)。

    參數:
      model(id) | original_path(原圖) | ref_images/ref_items(新人) |
      mask_path / mask_grow / mask_feather / mask_invert / facefix | denoise |
      megapixels | aspect | size | width/height | seed | refmods | extra_args
    """
    cfg = get_config()
    exe = str(cfg["engine_path"])
    model = params.get("_model") if isinstance(params.get("_model"), dict) else None
    if not model:
        model = model_by_id(str(params.get("model") or ""))
    kind = str(model.get("kind") or "image")
    base = str(model.get("checkpoint") or cfg.get("image_checkpoint") or "").strip()
    lora = str(model.get("lora") or "").strip()
    steps = _int_or(model.get("steps"), 6) or 6

    aspect = str(params.get("aspect") or cfg.get("default_aspect") or "16:9")
    if aspect == "auto":  # 跟隨原圖:png 尺寸 → 最接近的 ASPECTS 名
        orig_guess = _orig_aspect(params.get("original_path") or "")
        aspect = orig_guess or cfg.get("default_aspect") or "16:9"
    mp = str(params.get("megapixels") or cfg.get("default_img_mp") or "4")
    mask = mask_spec(params)
    is_mask_mode = bool(mask)
    denoise = 0.68
    if is_mask_mode:
        try:
            denoise = float(params.get("denoise")) if str(params.get("denoise") or "").strip() else 0.68
        except (TypeError, ValueError):
            denoise = 0.68
        denoise = max(DENOISE_MIN, min(DENOISE_MAX, denoise))

    override_ckpt = str(params.get("checkpoint") or "").strip()
    if override_ckpt:
        base = override_ckpt
    cmd = [exe, "render"]
    cmd += ["--checkpoint", engine._safe_name(base)]
    # LoRA:確設定(不走基地預設),否則發 none;前端進階欄可統一覆寫強度
    items = lora_items(model)
    if items and _is_num(params.get("lora_strength")):
        items = [{**it, "strength": float(params["lora_strength"])} for it in items]
    if items:
        cmd += engine._lora_flags({"loras": items, "lora_explicit": True}, cfg, True, default="")
    else:
        cmd += ["--lora", "none"]
    p2 = dict(params)
    p2["steps"] = steps
    p2["steps_explicit"] = True
    if model.get("sampler"):
        p2["sampler"] = model["sampler"]
        p2["sampler_explicit"] = True
    p2["cfg"] = model.get("cfg", 1.0)
    if model.get("shift"):
        p2["shift"] = model["shift"]
    cmd += engine._common_flags(p2, cfg, False)
    cmd += ["--image-vae", str(params.get("image_vae") or "auto")]
    cmd += ["--audio", "none"]
    if model.get("knots"):
        cmd += ["--knots", str(model["knots"])]

    orig = str(params.get("original_path") or "").strip()
    # 遮罩模式:原圖作 canvas(鎖遮罩外像素);整圖模式:原圖作 <Picture 1> 參考
    if is_mask_mode and orig:
        cmd += ["--canvas", orig]
    elif orig:
        cmd += ["--ref", _ref_with_size(orig, "0.92mp")]
    n = 1
    for it in newcomer_items(params):
        spec = engine._ref_spec(it)
        if spec:
            cmd += ["--ref", spec]
            n += 1
    cmd += engine._refmod_flags(params)
    if is_mask_mode:
        cmd += ["--mask", mask]
        cmd += ["--denoise", str(denoise)]
        if params.get("facefix"):
            cmd += ["--facefix"]

    w = _int_or(params.get("width"), 0)
    h = _int_or(params.get("height"), 0)
    if w > 0 and h > 0:
        cmd += ["--width", str(w), "--height", str(h)]
        size = f"{w}x{h}"
    else:
        size = str(params.get("size") or "").strip() or \
            engine.compute_size(aspect, float(mp) if _is_num(mp) else 4.0)
        cmd += ["--size", size]
    cmd += ["--frames", "1"]
    cmd += ["--seed", str(int(params.get("seed", -1) if str(params.get("seed") or "").strip() else -1))]
    cmd += ["--prompt", f"@{prompt_file}"]
    neg = str(params.get("prompt_neg") or "").strip()
    if neg and neg_file:
        cmd += ["--prompt-neg", f"@{neg_file}"]
    cmd += engine._extra_flags(params)
    cmd += engine._output_flags(params, out_path)
    return cmd, {
        "model": model.get("id"), "model_label": model.get("label"), "kind": kind,
        "size": size, "mp": float(mp) if _is_num(mp) else 4.0, "steps": steps,
        "sampler": model.get("sampler") or "", "mode": "mask" if is_mask_mode else "whole",
        "mask": bool(is_mask_mode), "denoise": denoise if is_mask_mode else 1.0,
        "frames": 1, "pictures": n,
    }


# ---------------------------------------------------------------------------
# 提交參數組裝(前端 / MCP 共用)
# ---------------------------------------------------------------------------
def normalize_params(raw: dict[str, Any]) -> dict[str, Any]:
    """把前端/MCP 的寬鬆輸入整理成 build_cmd 可吃的 params(含 _model 快取)。

    驗證(缺一即 ValueError,由 /api/generate 轉成 400):
      原圖 original_path、至少 1 張新人 ref_images、提示詞 prompt。
    """
    p = dict(raw or {})
    # aspect="auto" 原樣保留給 build_cmd 依原圖判定;這裡不吞掉
    model = p.get("_model") if isinstance(p.get("_model"), dict) else None
    if not model:
        model = model_by_id(str(p.get("model") or ""))
    p["_model"] = model
    p["model"] = model.get("id") or p.get("model") or ""
    if not str(p.get("original_path") or "").strip():
        raise ValueError("缺少原圖 original_path")
    if not newcomer_items(p):
        raise ValueError("至少需要 1 張新人參考圖 ref_images")
    # 提示詞可留空(引擎 runner 會用預設換人詞);前端 isSubmit 仍會提醒先生成
    if str(p.get("mask_path") or "").strip():
        p["denoise"] = max(DENOISE_MIN, min(DENOISE_MAX, float(p.get("denoise") or 0.68)))
    for key in ("original_path", "mask_path"):
        path = str(p.get(key) or "").strip()
        if path and not Path(path).is_file():
            raise ValueError(f"找不到檔案 {key}: {path}")
    for it in newcomer_items(p):
        if not Path(it["path"]).is_file():
            raise ValueError(f"找不到新人圖: {it['path']}")
    return p


def check_paths(params: dict[str, Any]) -> dict[str, Any]:
    """前端提交前檢查:回 {ok, problems[]}(不拋錯,方便 UI 一次列全部缺檔)。"""
    problems: list[str] = []
    for key, label in (("original_path", "原圖"), ("mask_path", "遮罩")):
        path = str(params.get(key) or "").strip()
        if path and not Path(path).is_file():
            problems.append(f"找不到{label}:{path}")
    for it in newcomer_items(params):
        if not Path(it["path"]).is_file():
            problems.append(f"找不到新人圖:{it['path']}")
    return {"ok": not problems, "problems": problems}

