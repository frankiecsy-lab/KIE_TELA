# -*- coding: utf-8 -*-
"""圖片編輯(IMAGE EDIT):裁切 / 縮放 / 主流比例 / 翻轉旋轉 / 格式轉換。

背景:
- 專案原本只用 ffmpeg 做圖(沒有 Pillow 依賴)。這裡同樣用 **ffmpeg** 完成:
  裁切(crop)、縮放(scale)、比例轉換(cover-crop / contain-pad)、旋轉(transpose)、
  格式(qwebp/png/jpg / 品質)。
- 輸出到 outputs/edits/<任務id>/,作品庫「圖片編輯」分類;每次編輯另存一份 meta.json
  記下完整操作序列,可重現。

操作(ops,依序套用):
  {"op": "crop",   "x":0,"y":0,"w":100,"h":100}        # 像素,左上原點
  {"op": "ratio",  "ratio":"1:1", "mode":"cover"}      # cover=裁切填滿 / contain=加邊
  {"op": "scale",  "w":1080, "h":1920}                 # 等比/指定;w 或 h 可為 0=自動
  {"op": "rotate", "deg":90}                           # 90/180/270
  {"op": "flip",   "h":true, "v":false}
  {"op": "pad",    "w":1080,"h":1080,"color":"black"}  # 置中加邊
  {"op": "format", "ext":"png"/"jpg"/"webp", "quality":90}
簡化入口(前端常用):
  size: "1080x1080" 或 ratio + mode + long_edge
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from .config import EDITS_DIR

# 主流比例(前端下拉與 API 共用)
RATIOS = [
    {"id": "1:1", "label": "1:1 方形(IG/頭像)", "w": 1, "h": 1},
    {"id": "4:5", "label": "4:5 直式(IG 貼文)", "w": 4, "h": 5},
    {"id": "9:16", "label": "9:16 全螢幕(Reels/Shorts/限動)", "w": 9, "h": 16},
    {"id": "16:9", "label": "16:9 橫式(YouTube/簡報)", "w": 16, "h": 9},
    {"id": "3:2", "label": "3:2 單眼相片", "w": 3, "h": 2},
    {"id": "2:3", "label": "2:3 直式相片", "w": 2, "h": 3},
    {"id": "4:3", "label": "4:3 傳統 4:3", "w": 4, "h": 3},
    {"id": "3:4", "label": "3:4 直式 3:4", "w": 3, "h": 4},
    {"id": "21:9", "label": "21:9 超寬(電影)", "w": 21, "h": 9},
    {"id": "2:1", "label": "2:1 橫幅", "w": 2, "h": 1},
    {"id": "5:4", "label": "5:4 大畫幅", "w": 5, "h": 4},
    {"id": "1.91:1", "label": "1.91:1 連結預覽(OG)", "w": 191, "h": 100},
]


# 主流像素規格(前端「主流像素」按鈕;id → 寬x高)
PIXELS = [
    {"id": "ig_post", "label": "IG 貼文 1080×1080", "w": 1080, "h": 1080},
    {"id": "ig_portrait", "label": "IG 直式 1080×1350", "w": 1080, "h": 1350},
    {"id": "story", "label": "限動/Reels 1080×1920", "w": 1080, "h": 1920},
    {"id": "yt_thumb", "label": "YouTube 縮圖 1280×720", "w": 1280, "h": 720},
    {"id": "yt_1080", "label": "YouTube 1080p 1920×1080", "w": 1920, "h": 1080},
    {"id": "hd720", "label": "HD 720p 1280×720", "w": 1280, "h": 720},
    {"id": "hd1080", "label": "FHD 1080p 1920×1080", "w": 1920, "h": 1080},
    {"id": "4k", "label": "4K 3840×2160", "w": 3840, "h": 2160},
    {"id": "avatar", "label": "頭像 512×512", "w": 512, "h": 512},
    {"id": "og", "label": "OG 1200×630", "w": 1200, "h": 630},
    {"id": "fb_cover", "label": "FB 封面 851×315", "w": 851, "h": 315},
    {"id": "x_post", "label": "X 貼文 1600×900", "w": 1600, "h": 900},
    {"id": "print_a4", "label": "A4 300dpi 2480×3508", "w": 2480, "h": 3508},
    {"id": "tshirt", "label": "T恤 4500×5400", "w": 4500, "h": 5400},
]

# 去水印/去 LOGO 模式 → ffmpeg 濾鏡
WATERMARK_MODES = {
    "delogo": "delogo",       # 內插,邊緣自然(推薦)
    "blur": "boxblur",        # 模糊
    "pixel": "pixelize",      # 馬賽克
}


def _ff() -> str:
    from .ytdl import find_ffmpeg_dir
    d = find_ffmpeg_dir()
    if d:
        p = Path(d) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        if p.is_file():
            return str(p)
    return "ffmpeg"


def _ffprobe() -> str:
    from .ytdl import find_ffmpeg_dir
    d = find_ffmpeg_dir()
    if d:
        p = Path(d) / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if p.is_file():
            return str(p)
    return "ffprobe"


def probe(src: str | Path) -> dict[str, Any]:
    """圖片尺寸/格式/檔案大小(ffprobe,不解碼整張)。"""
    p = Path(str(src))
    if not p.is_file():
        raise RuntimeError(f"找不到圖片: {p}")
    out = subprocess.run([_ffprobe(), "-v", "error", "-show_entries",
                          "stream=width,height,codec_name:format=format_name,size",
                          "-of", "json", str(p)], capture_output=True, timeout=60,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    j = json.loads((out.stdout or b"").decode("utf-8", "replace") or "{}")
    st = (j.get("streams") or [{}])[0]
    fmt = j.get("format") or {}
    w, h = int(st.get("width") or 0), int(st.get("height") or 0)
    return {"path": str(p), "w": w, "h": h,
            "codec": st.get("codec_name") or "",
            "format": (fmt.get("format_name") or "").split(",")[0],
            "mb": round(float(fmt.get("size") or p.stat().st_size) / 1e6, 2),
            "ratio": round(w / h, 4) if h else 0,
            "ratio_id": _nearest_ratio(w, h)}


def _nearest_ratio(w: int, h: int) -> str:
    if not w or not h:
        return ""
    r = w / h
    best, bd = "16:9", 9e9
    for x in RATIOS:
        d = abs(r - (x["w"] / x["h"]))
        if d < bd:
            best, bd = x["id"], d
    return best


def ratio_dims(ratio: str, base_w: int, base_h: int, mode: str = "cover") -> tuple[int, int]:
    """在 cover(裁切)模式下算出目標框;contain 用原圖完整塞入。"""
    r = next((x for x in RATIOS if x["id"] == ratio), None)
    if not r:
        aw = str(ratio).split(":")
        try:
            rw, rh = float(aw[0]), float(aw[1])
        except Exception:
            raise ValueError(f"不支援的比例: {ratio}")
    else:
        rw, rh = r["w"], r["h"]
    ar = rw / rh
    if mode == "contain":
        w = base_w
        h = int(round(w / ar))
        if h > base_h:
            h = base_h
            w = int(round(h * ar))
        return max(2, w), max(2, h)
    # cover:保留原圖最大可用區
    if base_w / base_h > ar:
        h = base_h
        w = int(round(h * ar))
    else:
        w = base_w
        h = int(round(w / ar))
    return max(2, w), max(2, h)


def build_filter(ops: list[dict[str, Any]], src_w: int, src_h: int) -> tuple[list[str], str, str]:
    """把操作序列轉成 ffmpeg filter 字串;回 (vf 清單, 輸出 ext, 說明)。"""
    vf: list[str] = []
    ext = "png"
    for op in ops:
        name = str(op.get("op") or "").lower()
        if name == "crop":
            x = int(op.get("x") or 0)
            y = int(op.get("y") or 0)
            w = int(op.get("w") or src_w)
            h = int(op.get("h") or src_h)
            x = max(0, min(src_w - 2, x))
            y = max(0, min(src_h - 2, y))
            w = max(2, min(src_w - x, w))
            h = max(2, min(src_h - y, h))
            if w % 2:
                w -= 1
            if h % 2:
                h -= 1
            vf.append(f"crop={w}:{h}:{x}:{y}")
            src_w, src_h = w, h
        elif name == "ratio":
            mode = str(op.get("mode") or "cover")
            rid = str(op.get("ratio") or "1:1")
            cw, ch = ratio_dims(rid, src_w, src_h, "cover")
            if mode == "contain":
                # 先等比縮進目標框(以原圖較長邊為框),再置中加邊到比例
                aw, ah = ratio_dims(rid, src_w, src_h, "contain")
                vf.append(f"scale={aw}:{ah}:force_original_aspect_ratio=decrease")
                vf.append(f"pad={cw}:{ch}:(ow-iw)/2:(oh-ih)/2:color={op.get('color') or 'black'}")
                src_w, src_h = cw, ch
            else:
                vf.append(f"crop={cw}:{ch}:(iw-{cw})/2:(ih-{ch})/2")
                src_w, src_h = cw, ch
            le = int(op.get("long_edge") or 0)
            if le > 0:
                if src_w >= src_h:
                    nw, nh = le, max(2, int(round(le * src_h / src_w)))
                else:
                    nh, nw = le, max(2, int(round(le * src_w / src_h)))
                vf.append(f"scale={nw}:{nh}")
                src_w, src_h = nw, nh
        elif name == "scale":
            w = int(op.get("w") or 0)
            h = int(op.get("h") or 0)
            if not w and not h:
                continue
            if w and not h:
                h = -2
            elif h and not w:
                w = -2
            vf.append(f"scale={w}:{h}")
            src_w = w if w > 0 else src_w
            src_h = h if h > 0 else src_h
        elif name == "rotate":
            deg = int(op.get("deg") or 0) % 360
            if deg == 90:
                vf.append("transpose=1")
                src_w, src_h = src_h, src_w
            elif deg == 180:
                vf.append("transpose=2,transpose=2")
            elif deg == 270:
                vf.append("transpose=2")
                src_w, src_h = src_h, src_w
        elif name == "flip":
            if op.get("h"):
                vf.append("hflip")
            if op.get("v"):
                vf.append("vflip")
        elif name == "pad":
            w = int(op.get("w") or src_w)
            h = int(op.get("h") or src_h)
            vf.append(f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:color={op.get('color') or 'black'}")
            src_w, src_h = w, h
        elif name == "watermark":
            # 由 _build_graph() 以 filter_complex 處理(需 split/overlay);這裡只更新尺寸紀錄
            pass
        elif name == "removebg":
            pass
        elif name == "bgcolor":
            pass
        elif name == "format":
            ext = str(op.get("ext") or "png").lower().lstrip(".")
            if ext not in ("png", "jpg", "jpeg", "webp"):
                ext = "png"
    return vf, ext, f"{src_w}x{src_h}"


_SESSION_CACHE: dict[str, Any] = {}


def _watermark_graph(watermarks: list[dict[str, Any]], base_label: str = "0:v") -> tuple[str, str]:
    """多個去水印矩形 → filter_complex;回 (graph, 輸出標籤)。"""
    parts: list[str] = []
    cur = base_label
    for i, wm in enumerate(watermarks):
        x = max(0, int(wm.get("x") or 0))
        y = max(0, int(wm.get("y") or 0))
        w = max(2, int(wm.get("w") or 0))
        h = max(2, int(wm.get("h") or 0))
        w -= w % 2
        h -= h % 2
        mode = str(wm.get("mode") or "delogo")
        strength = max(1, int(wm.get("strength") or 8))
        if mode == "blur":
            parts.append(f"[{cur}]split=2[wb{i}][wc{i}];"
                         f"[wc{i}]crop={w}:{h}:{x}:{y},boxblur={strength}:2[cw{i}];"
                         f"[wb{i}][cw{i}]overlay={x}:{y}[wm{i}]")
            cur = f"wm{i}"
        elif mode == "pixel":
            blk = max(2, w // max(2, strength))
            parts.append(f"[{cur}]split=2[wb{i}][wc{i}];"
                         f"[wc{i}]crop={w}:{h}:{x}:{y},pixelize={blk}:{max(2, h // max(2, strength))}[cw{i}];"
                         f"[wb{i}][cw{i}]overlay={x}:{y}[wm{i}]")
            cur = f"wm{i}"
        else:  # delogo 內插
            parts.append(f"[{cur}]delogo=x={x}:y={y}:w={w}:h={h}[wm{i}]")
            cur = f"wm{i}"
    return ";".join(parts), cur


def remove_background(src: Path, out_png: Path, *, model: str = "u2net", alpha_matting: bool = True) -> None:
    """rembg(U2Net ONNX,CPU)去背 → 帶 alpha 的 PNG。"""
    try:
        import io as _io
        from rembg import remove, new_session
        from PIL import Image
    except Exception as exc:
        raise RuntimeError("去背需要 rembg:pip install rembg onnxruntime") from exc
    sess = _SESSION_CACHE.get(model)
    if sess is None:
        _SESSION_CACHE[model] = sess = new_session(model)
    kwargs: dict[str, Any] = {"session": sess}
    if alpha_matting:
        kwargs.update(alpha_matting=True, alpha_matting_foreground_threshold=240,
                      alpha_matting_background_threshold=10, alpha_matting_erode_size=10)
    raw = remove(src.read_bytes(), **kwargs)
    Image.open(_io.BytesIO(raw)).convert("RGBA").save(out_png, "PNG")


def _flat_background(alpha_png: Path, out_path: Path, color: str, ext: str, quality: int = 92) -> None:
    """透明 PNG 疊到指定底色(Pillow;JPG/WebP 不支援透明時用)。"""
    try:
        from PIL import Image
    except Exception as exc:
        raise RuntimeError("需要 Pillow 處理底色") from exc
    col = (color or "#ffffff").strip()
    if not col.startswith("#"):
        col = "#" + col
    if len(col) != 7:
        col = "#ffffff"
    im = Image.open(alpha_png).convert("RGBA")
    w, h = im.size
    bg = Image.new("RGBA", (w, h), col)
    bg.alpha_composite(im)
    if ext in ("jpg", "jpeg"):
        bg.convert("RGB").save(out_path, "JPEG", quality=quality or 92, subsampling=0)
    elif ext == "webp":
        bg.convert("RGB").save(out_path, "WEBP", quality=quality or 92)
    else:
        bg.save(out_path, "PNG")


def run(task: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    src = str(params.get("image_path") or "").strip()
    if not src or not Path(src).is_file():
        raise RuntimeError(f"找不到圖片: {src or '(空)'}")
    p = Path(src)
    info = probe(p)
    ops = params.get("ops") or []
    if not isinstance(ops, list):
        ops = []
    if not ops:
        if params.get("ratio"):
            ops.append({"op": "ratio", "ratio": params["ratio"],
                        "mode": params.get("mode") or "cover",
                        "long_edge": params.get("long_edge") or 0})
        if params.get("target_w") and params.get("target_h"):
            ops.append({"op": "scale", "w": params["target_w"], "h": params["target_h"]})
    fmt = str(params.get("ext") or "").lower().lstrip(".")
    if not any(str(o.get("op") or "").lower() == "format" for o in ops):
        ops.append({"op": "format", "ext": fmt or "png"})

    watermarks = [o for o in ops if str(o.get("op")).lower() == "watermark"]
    removebg = next((o for o in ops if str(o.get("op")).lower() == "removebg"), None)
    bg = next((o for o in ops if str(o.get("op")).lower() == "bgcolor"), None)
    normal_ops = [o for o in ops
                  if str(o.get("op")).lower() not in ("watermark", "removebg", "bgcolor")]
    vf, ext, out_dim = build_filter(normal_ops, info["w"], info["h"])

    out_dir = EDITS_DIR / task["id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    stem = Path(p).stem[:60]

    work_src = p
    alpha_png: Path | None = None
    if removebg is not None:
        task["progress_text"] = "AI 去背中(rembg CPU)…"
        alpha_png = out_dir / f"_{stem}_alpha.png"
        remove_background(p, alpha_png,
                          model=str(removebg.get("model") or "u2net"),
                          alpha_matting=bool(removebg.get("alpha_matting", True)))
        work_src = alpha_png

    color = str((bg or {}).get("color") or "").strip()
    transparent = (bg is None) or color.lower() in ("", "transparent", "none", "alpha")
    if removebg is not None and not transparent and ext in ("jpg", "jpeg"):
        ext = "jpg"  # 有底色時 JPG 可以(底板會先合成)
    if transparent and removebg is not None and ext in ("jpg", "jpeg"):
        ext = "png"  # 透明只能 PNG/WebP

    out_path = out_dir / f"{stem}_edited.{ext}"
    q = int(params.get("quality") or 0)
    cmd = [_ff(), "-hide_banner", "-y", "-i", str(work_src)]
    fc = ""
    if watermarks:
        fc, last = _watermark_graph(watermarks)
        if vf:
            fc += f";[{last}]" + ",".join(vf) + "[outv]"
        else:
            fc += f";[{last}]null[outv]"
        cmd += ["-filter_complex", fc, "-map", "[outv]"]
    elif vf:
        cmd += ["-vf", ",".join(vf)]
    cmd += ["-frames:v", "1"]
    if ext in ("jpg", "jpeg"):
        cmd += ["-q:v", str(max(2, min(31, 31 - int((q or 92) * 0.29))))]
    elif ext == "webp":
        cmd += ["-quality", str(q or 92)]
    if ext == "png":
        cmd += ["-pix_fmt", "rgba" if removebg is not None else "rgb24"]
    tmp_out = out_dir / f"_{stem}_tmp.{ext}"
    cmd += [str(tmp_out)]
    task["progress_text"] = "輸出圖片…"
    r = subprocess.run(cmd, capture_output=True, timeout=600,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if not tmp_out.is_file() or tmp_out.stat().st_size == 0:
        raise RuntimeError("ffmpeg 輸出失敗: " + (r.stderr or b"").decode("utf8", "replace")[-300:])

    if removebg is not None and not transparent:
        _flat_background(tmp_out, out_path, color, ext, quality=q or 92)
        tmp_out.unlink(missing_ok=True)
    else:
        tmp_out.replace(out_path)
    if alpha_png is not None:
        alpha_png.unlink(missing_ok=True)

    out_info = probe(out_path)
    (out_dir / "edit.json").write_text(json.dumps(
        {"source": info, "ops": ops, "output": out_info,
         "filter": fc or ",".join(vf), "removebg": bool(removebg),
         "transparent": transparent,
         "created": time.strftime("%Y-%m-%d %H:%M:%S")}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    return {"source": info, "output": out_info, "file": out_path.name,
            "dir": str(out_dir), "rel": out_dir.name, "filter": fc or ",".join(vf)}
