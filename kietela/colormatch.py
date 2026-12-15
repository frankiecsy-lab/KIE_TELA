# -*- coding: utf-8 -*-
"""後製色彩校準(color-match):banded Lab 校準 + 漂移制動(drift brake)。

修正多窗長影片的逐窗色偏(seam-continuation v5 配方,純 CPU,不動幾何與音軌):
- register = 開頭數幀(跳過前 10 幀)各帶 Lab 均值的中位數;
- 逐幀逐帶(上/中/下三段,smoothstep 行混合)把偏離 register 超過閾值 LIM 的部分拉回,
  閾值內保留(自然光變不被殺掉);
- 統計以 64px 寬低解析度解碼(帶均值足夠);套色單遍 python-rawvideo→x264
  (無 mp4v 中間檔雙重編碼),音軌 copy,-fps_mode cfr;色彩標籤完整鏡像來源
  (來源無標籤則輸出也不加,保證兩檔在播放器/量測裡走同一解碼路徑)。
"""
from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path
from typing import Any, Callable, Optional

import cv2
import numpy as np

BAND_EDGES = (0.40, 0.70)          # 上/中/下帶分界(影格高度比例)
BLEND = 0.06                       # 帶界 smoothstep 半寬
LIM = np.array([5.0, 4.0, 4.0])    # 漂移制動閾值(OpenCV 8-bit Lab 單位;L≈CIE 2,a/b≈CIE 1.6)
STAT_W = 64                        # 統計解碼寬度
_CF = getattr(subprocess, "CREATE_NO_WINDOW", 0)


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


def probe(src: str) -> dict[str, Any]:
    out = subprocess.run(
        [_ff("ffprobe.exe" if os.name == "nt" else "ffprobe"), "-v", "error",
         "-select_streams", "v:0",
         "-show_entries", "stream=width,height,r_frame_rate,nb_frames,"
                          "color_range,color_space,color_primaries,color_transfer",
         "-of", "json", src],
        capture_output=True, text=True, creationflags=_CF).stdout
    s = json.loads(out)["streams"][0]
    color = {k: s.get(k) for k in ("color_range", "color_space", "color_primaries", "color_transfer")
             if s.get(k) and s.get(k) not in ("unknown", "unspecified")}
    return {"width": int(s["width"]), "height": int(s["height"]),
            "fps": s.get("r_frame_rate") or "25",
            "frames": int(s.get("nb_frames") or 0) or None, "color": color}


def row_weights(h: int) -> np.ndarray:
    """(H,3) 三帶權重:帶界處 smoothstep 過渡,每列和為 1。"""
    y = (np.arange(h) + 0.5) / h
    def ss(x):
        x = np.clip(x, 0.0, 1.0)
        return x * x * (3.0 - 2.0 * x)
    e1, e2 = BAND_EDGES
    w0 = 1.0 - ss((y - (e1 - BLEND)) / (2 * BLEND))
    w2 = ss((y - (e2 - BLEND)) / (2 * BLEND))
    w1 = np.clip(1.0 - w0 - w2, 0.0, 1.0)
    return np.stack([w0, w1, w2], axis=1)


def _stats(src: str, dims: dict) -> np.ndarray:
    """逐幀逐帶 Lab 均值 (F,3,3);低解析度解碼,只做統計。"""
    w = STAT_W
    h = max(8, round(dims["height"] * w / dims["width"]))
    dec = subprocess.Popen(
        [_ff("ffmpeg.exe" if os.name == "nt" else "ffmpeg"), "-v", "error", "-i", src,
         "-vf", f"scale={w}:{h},format=bgr24", "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_CF)
    frame = w * h * 3
    yw = row_weights(h)
    denom = (yw.sum(axis=0) * w)[:, None]   # 各帶權重總和 → 換算成均值
    rows = []
    while True:
        buf = dec.stdout.read(frame)
        if buf is None or len(buf) < frame:
            break
        lab = cv2.cvtColor(np.frombuffer(buf, np.uint8).reshape(h, w, 3), cv2.COLOR_BGR2LAB).astype(np.float32)
        rows.append(np.einsum("hb,hwc->bc", yw, lab) / denom)
    dec.stdout.close()
    dec.wait()
    if not rows:
        raise RuntimeError("無法解讀影片幀(ffmpeg 統計階段失敗)")
    return np.stack(rows)


def _smooth(delta: np.ndarray, stats: np.ndarray, k: int = 13, gate: float = 8.0) -> np.ndarray:
    """時間平滑:只平均與當前幀統計相近(≤gate,即同鏡)的修正量。
    普通滑動平均會跨硬切混合兩側的修正 → 切點兩邊過沖/欠沖;門控後切處立即切換。"""
    F = delta.shape[0]
    half = k // 2
    out = np.empty_like(delta)
    idx = np.arange(F)
    for t in range(F):
        lo, hi = max(0, t - half), min(F, t + half + 1)
        w = idx[lo:hi]
        keep = np.abs(stats[w] - stats[t]).max(axis=(1, 2)) <= gate
        if not keep.any():
            keep = np.ones(len(w), bool)
        out[t] = delta[lo:hi][keep].mean(axis=0)
    return out


def plan(stats: np.ndarray, strength: float = 1.0, lim=LIM) -> np.ndarray:
    """漂移制動:回傳逐幀逐帶 Lab 修正量 (F,3,3)。
    僅修正偏離 register 超過 lim 的部分(閾值內為 0);strength 縮放總體力度;
    時間上經門控平滑(_smooth),鏡內去抖、鏡間不串味。"""
    regwin = stats[10:40] if len(stats) > 60 else stats
    reg = np.median(regwin, axis=0)
    delta = (np.clip(stats, reg - lim, reg + lim) - stats) * float(np.clip(strength, 0.0, 1.0))
    return _smooth(delta, stats)


def _enc_tail(dims: dict, crf: int, out: str, with_audio: Optional[str] = None) -> list[str]:
    """編碼器尾段(最終渲染與探針共用,保證位元率/標籤行為一致)。"""
    col = dims.get("color", {})
    tag: list[str] = []
    for opt, key in (("-color_range", "color_range"), ("-colorspace", "color_space"),
                     ("-color_primaries", "color_primaries"), ("-color_trc", "color_transfer")):
        if key in col:
            tag += [opt, col[key]]
    if len(col) == 4:
        tag += ["-x264-params", f"colorprim={col['color_primaries']}:transfer={col['color_transfer']}"
                               f":colormatrix={col['color_space']}"]
    args = ["-y", "-v", "error",
            "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{dims['width']}x{dims['height']}",
            "-r", str(dims["fps"]), "-i", "-"]
    if with_audio:
        args += ["-i", with_audio, "-map", "0:v:0", "-map", "1:a?", "-c:a", "copy"]
    args += ["-c:v", "libx264", "-preset", "medium", "-crf", str(int(crf)), "-pix_fmt", "yuv420p",
             *tag, "-movflags", "+faststart", "-fps_mode", "cfr", out]
    return args


def _bias_probe(src: str, dims: dict, ff: str, crf: int, n: int = 40) -> np.ndarray:
    """後編碼探針:前 n 幀原樣直通重編一遍,量出解碼→bgr24→x264 往返的系統性帶偏移
    (實測為與亮度無關的常數,~L−1.5)。主渲染把這個常數預先扣掉,一次成型。"""
    import tempfile
    probe_out = os.path.join(tempfile.gettempdir(), f"kt_cmprobe_{os.getpid()}.mp4")
    try:
        dec = subprocess.Popen(
            [ff, "-v", "error", "-i", src, "-frames:v", str(n), "-vf", "format=bgr24",
             "-f", "rawvideo", "-"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_CF)
        enc = subprocess.Popen([ff, *_enc_tail(dims, crf, probe_out)],
                               stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_CF)
        frame = dims["width"] * dims["height"] * 3
        try:
            while True:
                buf = dec.stdout.read(frame)
                if buf is None or len(buf) < frame:
                    break
                enc.stdin.write(buf)
        finally:
            enc.stdin.close()
            dec.stdout.close()
            enc.wait()
            dec.wait()
        pd = probe(probe_out)
        got = _stats(probe_out, pd)
        want = _stats(src, dims)[:len(got)]
        if len(got) < 10 or len(want) < 10:
            return np.zeros((3, 3), np.float32)
        return (got - want).mean(axis=0).astype(np.float32)
    except Exception:
        return np.zeros((3, 3), np.float32)
    finally:
        try:
            os.remove(probe_out)
        except OSError:
            pass


def run(src: str, out: str, strength: float = 1.0, crf: int = 16,
        progress: Optional[Callable[[float, str], None]] = None) -> dict[str, Any]:
    """完整流程:統計 → 探針校偏 → 規劃 → 單遍重編套用。回傳可寫進 meta 的摘要。"""
    dims = probe(src)
    stats = _stats(src, dims)
    reg = np.median(stats[10:40] if len(stats) > 60 else stats, axis=0)
    drift_before = round(float(np.abs(stats - reg).max()), 1)
    drift_after = round(float(np.abs(np.clip(stats, reg - LIM, reg + LIM) - reg).max()), 1)

    ff = _ff("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
    bias = _bias_probe(src, dims, ff, crf)
    delta = plan(stats, strength)
    delta -= bias   # 預扣編碼往返的系統性偏移,使輸出實測落在規劃位置上

    w, h, n = dims["width"], dims["height"], dims["frames"]
    # 色彩標籤完整鏡像來源(含「來源無標籤」這種情況):來源與輸出必須走同一解碼路徑,
    # 否則同一 YUV 在播放器裡被按不同矩陣解 → 校準後反而整體變色(比殘留漂移更刺眼)。
    dec = subprocess.Popen(
        [ff, "-v", "error", "-i", src, "-vf", "format=bgr24", "-f", "rawvideo", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_CF)
    enc = subprocess.Popen([ff, *_enc_tail(dims, crf, out, with_audio=src)],
                           stdin=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=_CF)
    yw = row_weights(h)
    frame = w * h * 3
    t = 0
    try:
        while True:
            buf = dec.stdout.read(frame)
            if buf is None or len(buf) < frame:
                break
            lab = cv2.cvtColor(np.frombuffer(buf, np.uint8).reshape(h, w, 3), cv2.COLOR_BGR2LAB).astype(np.float32)
            lab += (yw @ delta[min(t, len(delta) - 1)])[:, None, :]
            enc.stdin.write(cv2.cvtColor(np.clip(lab, 0, 255).astype(np.uint8), cv2.COLOR_LAB2BGR).tobytes())
            t += 1
            if progress and t % 50 == 0:
                progress(t / n if n else 0.0, f"{t}/{n or '?'}")
    finally:
        try:
            enc.stdin.close()
        except Exception:
            pass
        dec.stdout.close()
        enc.wait()
        dec.wait()
    if t == 0:
        raise RuntimeError("無影格可處理")
    return {"frames": t, "size": f"{w}x{h}", "strength": strength,
            "drift_before": drift_before, "drift_after": drift_after}
