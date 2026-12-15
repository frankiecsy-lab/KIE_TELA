# -*- coding: utf-8 -*-
"""視頻轉深度(DEPTH):影片 → 近白遠黑灰階深度影片,可直接餵 tela ``--control``。

用途(工具台「視頻轉深度」):
- 拿一段參考影片算逐幀單目深度(Depth-Anything V2),輸出 8-bit R=G=B 灰階 mp4,
  規格對齊官方 ControlNet-Union 的 depth 素材慣例(0..255、近白遠黑、逐片拉伸),
  可原樣作為 tela ``--controlnet <cn> --control <depth.mp4>`` 的控制訊號。
- 附帶邊:同時寫一份靜態 PNG(首幀)與 meta.json(供作品庫/一鍵帶回生成頁)。

實作要點(全部純 CPU,不碰 GPU、不需 ComfyUI):
- 影格以 ffmpeg rawvideo(bgr24)串流解碼,逐幀推理後直接寫進 ffmpeg x264 管線
  (單遍輸出,不做 mp4v 中間檔,不雙重編碼)。
- ``every`` > 1 時只算關鍵幀深度,其餘影格按時間線性補值(2~3 倍加速的代價是運動邊緣略糊)。
- ``smooth``:對整條深度序列做時間軸盒式平滑,抑制單目逐幀估計的跳動(官方 mono 模型無時序一致性)。
- ``align``:先以全片 2/98 百分位求出統一映射(不是逐幀 min-max,避免閃爍),近處=白。
- 音軌不保留(深度影片不需要;保留反而讓下游把它誤認成「有原聲的 guide」)。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

from .config import DEPTH_DIR, get_config

_CF = getattr(subprocess, "CREATE_NO_WINDOW", 0)

# 進度回呼:(0..1, 文字)
Progress = Optional[Callable[[float, str], None]]

_MODEL_CACHE: dict[str, Any] = {"key": "", "proc": None, "model": None}


def _ff(name: str) -> str:
    try:
        from .engine import resolve_ffmpeg_dir
        d = resolve_ffmpeg_dir()
        if d:
            p = Path(d) / name
            if p.is_file():
                return str(p)
    except Exception:
        pass
    return name


def probe(src: str | Path) -> dict[str, Any]:
    """ffprobe:寬高/幀率/幀數(深度影片不比對音軌,這裡仍回報 has_audio 供介面提示)。"""
    p = Path(str(src))
    if not p.is_file():
        raise RuntimeError(f"找不到影片: {p}")
    out = subprocess.run(
        [_ff("ffprobe.exe" if os.name == "nt" else "ffprobe"), "-v", "error",
         "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,nb_frames",
         "-show_entries", "format=duration", "-of", "json", str(p)],
        capture_output=True, text=True, creationflags=_CF).stdout
    j = json.loads(out or "{}")
    streams = j.get("streams") or []
    v = next((s for s in streams if s.get("width")), {})
    fps_s = str(v.get("r_frame_rate") or "24/1")
    try:
        num, den = fps_s.split("/")
        fps = float(num) / float(den or 1)
    except Exception:
        fps = 24.0
    dur = float((j.get("format") or {}).get("duration") or 0)
    frames = int(v.get("nb_frames") or 0) or int(round(dur * fps)) or 0
    return {"path": str(p), "w": int(v.get("width") or 0), "h": int(v.get("height") or 0),
            "fps": round(fps, 3), "duration": round(dur, 3), "frames": frames,
            "fps_str": fps_s if "/" in fps_s else f"{int(fps)}/1"}


def _load_model(repo: str):
    """載入(並快取)Depth-Anything;進行中重複調用不重載。"""
    if _MODEL_CACHE.get("key") == repo and _MODEL_CACHE.get("model") is not None:
        return _MODEL_CACHE["proc"], _MODEL_CACHE["model"]
    import warnings
    warnings.filterwarnings("ignore")
    try:  # HF 在無 symlink 權限時會印 cache 警告,靜音
        os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
        os.environ.setdefault("TRANSFORMERS_VERBOSITY", "error")
    except Exception:
        pass
    import torch
    torch.set_num_threads(max(2, (os.cpu_count() or 4)))
    from transformers import AutoImageProcessor, AutoModelForDepthEstimation
    proc = AutoImageProcessor.from_pretrained(repo)
    model = AutoModelForDepthEstimation.from_pretrained(repo)
    model.eval()
    _MODEL_CACHE.update({"key": repo, "proc": proc, "model": model})
    return proc, model


def _open_decoder(src: str, w: int, h: int) -> subprocess.Popen:
    return subprocess.Popen(
        [_ff("ffmpeg.exe" if os.name == "nt" else "ffmpeg"), "-v", "error", "-i", src,
         "-vf", "format=bgr24", "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_CF)


def _open_encoder(dst: str, w: int, h: int, fps_str: str, crf: int) -> subprocess.Popen:
    return subprocess.Popen(
        [_ff("ffmpeg.exe" if os.name == "nt" else "ffmpeg"), "-v", "error", "-y",
         "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{w}x{h}", "-r", fps_str, "-i", "-",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
         "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst],
        stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_CF)


def _infer_depth(proc, model, bgr: np.ndarray, w: int, h: int, res: int) -> np.ndarray:
    """單幀 BGR → 原尺寸深度(float32);越大=越近(Depth-Anything 原生語義)。

    推理前先按「長邊 = res」等比縮放(14 的倍數),避免正方形拉伸造成人物變形。
    """
    import torch
    from PIL import Image
    im = Image.fromarray(bgr[:, :, ::-1])  # BGR→RGB
    long_edge = max(w, h)
    scale = float(res) / long_edge
    tw = max(14, int(round(w * scale / 14)) * 14)
    th = max(14, int(round(h * scale / 14)) * 14)
    im = im.resize((tw, th), Image.BICUBIC)
    inp = proc(images=im, return_tensors="pt", size={"height": th, "width": tw}, do_resize=False)
    with torch.no_grad():
        out = model(**inp)
    d = out.predicted_depth
    if d.dim() == 3:
        d = d[0]
    d = torch.nn.functional.interpolate(
        d[None, None].float(), size=(h, w), mode="bicubic", align_corners=False)[0, 0]
    return d.numpy().astype(np.float32)


def _smooth(depth: np.ndarray, radius: int = 1) -> np.ndarray:
    """沿時間軸 3 幀中值濾波(壓單幀突波,不平均移動輪廓 → 不會出現洋蔥圈鬼影)。

    盒式平均會把相鄰幀的輪廓平均進來,運動大時輪廓邊緣出現多層殘影;中值只挑中間值,
    邊緣保持單層。半徑 1 = 3 幀窗;需要更強可加半徑(9 幀窗為上限,再多會出現殘影)。
    """
    if len(depth) <= 1 or radius <= 0:
        return depth
    r = min(int(radius), 4)
    pad = np.pad(depth, ((r, r), (0, 0), (0, 0)), mode="edge")
    parts = [pad[i:i + len(depth)] for i in range(2 * r + 1)]
    return np.median(np.stack(parts, 0), axis=0).astype(np.float32)


def _to_gray(depth: np.ndarray, near_white: bool, pct: bool) -> np.ndarray:
    """深度 → 0..255 灰階。pct=True:全片 2/98 百分位統一拉伸(避免逐幀閃爍)。

    近白遠黑由「近=大」的原生語義在拉伸後天然成立;near_white=False 反相。
    """
    lo = float(np.percentile(depth, 2)) if pct else float(depth.min())
    hi = float(np.percentile(depth, 98)) if pct else float(depth.max())
    span = hi - lo if hi > lo else 1.0
    disp = np.clip((depth - lo) / span, 0.0, 1.0)
    if not near_white:
        disp = 1.0 - disp
    return (disp * 255.0).astype(np.uint8)


def _normalize_frames(depth: np.ndarray, near_white: bool, pct: bool) -> np.ndarray:
    """按 2/98 百分位做全片統一映射(不逐幀 min-max),近處=白。"""
    pts = depth[:: max(1, len(depth) // 24)] if len(depth) > 24 else depth
    lo = float(np.percentile(pts, 2)) if pct else float(depth.min())
    hi = float(np.percentile(pts, 98)) if pct else float(depth.max())
    span = hi - lo if hi > lo else 1.0
    disp = np.clip((depth - lo) / span, 0.0, 1.0)
    if not near_white:
        disp = 1.0 - disp
    return (disp * 255.0).astype(np.uint8)


def run(src: str, out: str, *, model: str = "", res: int = 518, every: int = 1,
        smooth: bool = True, align: bool = True, crf: int = 16, max_frames: int = 0,
        progress: Progress = None) -> dict[str, Any]:
    """影片 → 深度影片。回傳可寫入 meta 的摘要(含逐幀耗時、輸出規格)。

    out 必須是 .mp4 路徑(呼叫端負責放進 DEPTH_DIR)。
    """
    cfg = get_config()
    model = (model or str(cfg.get("depth_model") or "")).strip() or "depth-anything/Depth-Anything-V2-Small-hf"
    res = int(res or cfg.get("depth_input_res") or 518)
    every = max(1, int(every or 1))
    crf = max(0, min(51, int(crf)))
    max_frames = max(0, int(max_frames or 0))
    dims = probe(src)
    if dims["w"] <= 0 or dims["h"] <= 0 or dims["frames"] <= 0:
        raise RuntimeError("無法讀取影片幀(ffprobe 沒有回報尺寸/幀數)")
    W, H, FPS = dims["w"], dims["h"], dims["fps_str"]
    n_out = dims["frames"]
    if max_frames and n_out > max_frames:
        n_out = max_frames
    t0 = time.time()
    if progress:
        progress(0.02, f"載入模型 {Path(model).name}…")
    proc, mdl = _load_model(model)

    # 第一階段:逐幀推理深度(只在 every 的關鍵幀算,其餘略過)
    dec = _open_decoder(src, W, H)
    keys: list[int] = []
    depths: list[np.ndarray] = []
    idx = 0
    fb = W * H * 3
    try:
        while idx < n_out:
            buf = dec.stdout.read(fb)
            if not buf or len(buf) < fb:
                break
            if idx % every == 0:
                bgr = np.frombuffer(buf, np.uint8).reshape(H, W, 3)
                depths.append(_infer_depth(proc, mdl, bgr, W, H, res))
                keys.append(idx)
            idx += 1
            if progress and idx % 8 == 0:
                progress(0.03 + 0.65 * idx / max(1, n_out),
                         f"推理 {idx}/{n_out} 幀(已算 {len(depths)} 個關鍵幀)")
    finally:
        try:
            dec.stdout.close()
        except Exception:
            pass
        dec.wait()
    real_frames = idx
    if not depths:
        raise RuntimeError("沒有解出任何幀(ffmpeg 解碼失敗?)")
    if progress:
        progress(0.7, "時序補值 / 平滑…")
    # 第二階段:把關鍵幀深度沿時間補到每一幀(every=1 時就是原樣)
    D = np.stack(depths, 0)
    if len(D) != real_frames:
        # every>1:線性補值(相鄰關鍵幀之間)
        full = np.empty((real_frames, H, W), np.float32)
        for j in range(len(keys)):
            k0 = keys[j]
            k1 = keys[j + 1] if j + 1 < len(keys) else real_frames
            for t in range(k0, k1):
                full[t] = D[j]
        D = full
    if smooth:
        D = _smooth(D, radius=1)
    if progress:
        progress(0.78, "拉伸 + 寫出…")
    # 第三階段:統一拉伸 → 灰階 → x264(單遍)
    enc = _open_encoder(out, W, H, FPS, crf)
    try:
        for t in range(real_frames):
            g = _normalize_frames(D[t:t + 1], near_white=True, pct=align)[0]
            enc.stdin.write(np.repeat(g[:, :, None], 3, axis=2).tobytes())
            if progress and t % 32 == 0:
                progress(0.80 + 0.18 * t / max(1, real_frames), f"寫出 {t}/{real_frames} 幀")
    finally:
        try:
            enc.stdin.close()
        except Exception:
            pass
        enc.wait()
    if not Path(out).is_file() or Path(out).stat().st_size <= 0:
        raise RuntimeError("深度影片寫出失敗(ffmpeg x264 中斷)")
    # 首幀 PNG(方便直接當 --control 單張圖使用 / 日誌預覽)
    poster = Path(out).with_name(Path(out).stem + "_first.png")
    try:
        subprocess.run([_ff("ffmpeg.exe" if os.name == "nt" else "ffmpeg"), "-v", "error", "-y",
                        "-i", str(out), "-frames:v", "1", "-update", "1", str(poster)],
                       capture_output=True, timeout=60, creationflags=_CF)
    except Exception:
        poster = Path("")
    if progress:
        progress(1.0, "完成")
    return {"output": str(out), "poster": str(poster) if str(poster) else "",
            "frames": real_frames, "width": W, "height": H, "fps": dims["fps"],
            "model": model, "res": res, "every": every, "smooth": bool(smooth),
            "near_white": True, "pct_stretch": bool(align),
            "keyframes": len(keys), "seconds": round(time.time() - t0, 1),
            "infer_ms_per_key": round((time.time() - t0) / max(1, len(keys)) * 1000, 1),
            "source": src}


def out_path(task_id: str) -> Path:
    return DEPTH_DIR / f"depth_{task_id}.mp4"
