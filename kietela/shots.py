# -*- coding: utf-8 -*-
"""鏡頭拆分(SHOT SPLIT):長影片 → 依「場景切換」切成多段,每段一個鏡頭。

流程(純 ffmpeg,不佔 GPU):
1. `ffmpeg -i src -vf select=gte(scene,0.0),metadata=mode=print -f null -`
   取每幀 `lavfi.scene_score`(全幀解碼;10k 幀約 17 秒)。
2. 自適應切點:門檻 = max(使用者門檻, 全片 92 百分位);合併 < merge_gap 的連續峰;
   過濾 < min_shot_seconds 的碎鏡;超過 max_shots 依分數保留最重要的切點。
   也可由 UI 直接給「手動切點」或「強制等分 N 段」覆蓋。
3. 切檔(關鍵修正):
   - **精準重編(h264/h265,預設)**:`ffmpeg -ss st -i src -t dur …` 重編碼,
     `-ss` 在輸入前 + accurate_seek(預設開),畫面從第一個「>= st 的輸出幀」開始,
     切點誤差 < 1 幀;音訊一併重編。
   - **快速直切(copy)**:`-c copy` 只能從關鍵幀開始。若 st 不在關鍵幀上,
     舊版會退回上一個關鍵幀 → 每段開頭多出上一鏡的尾巴(「切的位置不對」的主因)。
     現在:偵測關鍵幀;誤差 > 0.05s 時**自動改為該段重編碼**(copy_fallback,預設開),
     並用 ffprobe 量輸出實際起點寫入 actual_start。
4. 輸出 outputs/shots/<任務id>/shot_001.mp4 … + shots.json(含 requested/actual 起點)。

參數:
  video_path | threshold | min_shot_seconds | max_shots | codec(copy|h264|h265) |
  crf | pad_seconds | cuts(手動切點 list) | equal_segments(強制等分 N 段) |
  copy_fallback(預設 True)
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Optional

from .config import SHOTS_DIR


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


def _run(cmd: list[str], timeout: int = 3600) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, timeout=timeout,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))


def probe(src: str | Path) -> dict[str, Any]:
    p = Path(str(src))
    if not p.is_file():
        raise RuntimeError(f"找不到影片: {p}")
    out = _run([_ffprobe(), "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height,r_frame_rate,nb_frames,codec_name:format=duration",
                "-of", "json", str(p)], timeout=60)
    j = json.loads((out.stdout or b"").decode("utf-8", "replace") or "{}")
    st = (j.get("streams") or [{}])[0]
    dur = float((j.get("format") or {}).get("duration") or 0)
    fps_s = str(st.get("r_frame_rate") or "24.8")
    try:
        a, b = fps_s.split("/")
        fps = float(a) / float(b or 1)
    except Exception:
        fps = 24.8
    frames = int(st.get("nb_frames") or 0) or int(round(dur * fps))
    a = _run([_ffprobe(), "-v", "error", "-select_streams", "a", "-show_entries",
              "stream=codec_type", "-of", "csv=p=0", str(p)], timeout=30).stdout or b""
    return {"path": str(p), "w": int(st.get("width") or 0), "h": int(st.get("height") or 0),
            "fps": round(fps, 3), "duration": round(dur, 3), "frames": frames,
            "vcodec": st.get("codec_name") or "", "has_audio": b"audio" in a}


def keyframes(src: str | Path) -> list[float]:
    """所有關鍵幀時間(秒);copy 直切只能從這些點開始。"""
    out = _run([_ffprobe(), "-v", "error", "-select_streams", "v:0",
                "-skip_frame", "nokey", "-show_entries", "frame=pts_time",
                "-of", "csv=p=0", str(src)], timeout=300)
    kfs: list[float] = []
    for line in (out.stdout or b"").decode("utf-8", "replace").splitlines():
        line = line.strip().rstrip(",")
        if not line:
            continue
        try:
            kfs.append(round(float(line), 3))
        except ValueError:
            pass
    return sorted(set(kfs))


def _count_frames(src: str | Path) -> Optional[int]:
    """輸出檔的實際幀數(用來核對切點有沒有吃掉一幀)。"""
    out = _run([_ffprobe(), "-v", "error", "-select_streams", "v:0",
                "-count_frames", "-show_entries", "stream=nb_read_frames",
                "-of", "csv=p=0", str(src)], timeout=300)
    txt = (out.stdout or b"").decode("utf-8", "replace").strip().rstrip(",")
    try:
        return int(txt)
    except ValueError:
        return None


def _first_pts(src: str | Path) -> Optional[float]:
    """輸出的第一幀 PTS(秒),用來量 copy 直切的實際起點。"""
    out = _run([_ffprobe(), "-v", "error", "-select_streams", "v:0",
                "-read_intervals", "%+#1", "-show_entries", "frame=pts_time",
                "-of", "csv=p=0", str(src)], timeout=60)
    for line in (out.stdout or b"").decode("utf-8", "replace").splitlines():
        line = line.strip().rstrip(",")
        try:
            return round(float(line), 3)
        except ValueError:
            continue
    return None


def _floor_us(t: float) -> float:
    """向下取整到微秒:切點必須 <= 該幀 PTS,否則 ffmpeg -ss 會跳到下一幀(漏掉新鏡第一幀)。"""
    return math.floor(float(t) * 1_000_000) / 1_000_000


def frame_pts(src: str | Path) -> list[float]:
    """所有畫面幀的實際 PTS(秒,微秒精度)。比 i/fps 準:24.8/29.97 這類 fps 用除法會漂移。

    讀不到時回空 list(呼叫端退回 i/fps)。
    """
    out = _run([_ffprobe(), "-v", "error", "-select_streams", "v:0",
                "-show_entries", "frame=pts_time", "-of", "csv=p=0", str(src)], timeout=300)
    pts: list[float] = []
    for line in (out.stdout or b"").decode("utf-8", "replace").splitlines():
        line = line.strip().rstrip(",")
        if not line:
            continue
        try:
            pts.append(float(line))
        except ValueError:
            pass
    return pts


def scene_scores(src: str | Path, progress: Optional[Callable[[str], None]] = None) -> list[float]:
    p = Path(str(src))
    if progress:
        progress("分析場景分數…")
    r = _run([_ff(), "-hide_banner", "-i", str(p),
              "-vf", "select=gte(scene\\,0.0),metadata=mode=print",
              "-an", "-f", "null", "-"], timeout=7200)
    text = (r.stderr or b"").decode("utf-8", "replace")
    scores = [float(x) for x in re.findall(r"lavfi\.scene_score=(\d+\.?\d*)", text)]
    if not scores:
        raise RuntimeError("場景分數讀取失敗(ffmpeg 解碼失敗)")
    return scores


def find_cuts(scores: list[float], fps: float, *,
              threshold: float = 0.30, min_shot_seconds: float = 0.6,
              merge_gap: float = 0.25, max_shots: int = 80,
              pts: Optional[list[float]] = None) -> list[float]:
    """scores(每幀)→ 切點時間(秒)。切點 = 該鏡第一幀(scene_score 高於門檻那一幀)。"""
    if not scores:
        return []
    n = len(scores)
    fps = fps or 24.8
    p92 = sorted(scores)[min(n - 1, int(n * 0.92))] if n else 0.0
    th = max(float(threshold), float(p92))
    gap = max(1, int(round(merge_gap * fps)))
    minf = max(1, int(round(min_shot_seconds * fps)))
    raw: list[int] = []
    for i, s in enumerate(scores):
        if s >= th:
            if raw and i - raw[-1] <= gap:
                continue
            raw.append(i)
    cuts: list[int] = []
    for i in raw:
        if not cuts or (i - cuts[-1]) >= minf:
            cuts.append(i)
    if len(cuts) > max_shots - 1:
        cuts = sorted(sorted(cuts, key=lambda i: scores[i], reverse=True)[:max_shots - 1])
    # 用實際幀 PTS(微秒向下取整);沒有 PTS 才退回 i/fps
    if pts and len(pts) >= n:
        return [_floor_us(pts[i]) for i in cuts]
    return [_floor_us(i / fps) for i in cuts]


def equal_cuts(duration: float, n: int) -> list[float]:
    """強制等分 N 段 → N-1 個切點。"""
    n = max(1, int(n))
    if n <= 1:
        return []
    step = float(duration) / n
    return [_floor_us(step * i) for i in range(1, n)]


def snap_to_frames(cuts: list[float], pts: list[float]) -> list[float]:
    """把手動/等分切點吸附到「>= 切點的第一幀 PTS」,並微向下取整,避免跨幀。"""
    if not pts:
        return [_floor_us(c) for c in cuts]
    out: list[float] = []
    for c in cuts:
        hit = next((p for p in pts if p >= c - 1e-9), None)
        out.append(_floor_us(hit if hit is not None else c))
    return out


def _encode_segment(src: Path, target: Path, st: float, en: float, *,
                    codec: str, crf: int, has_audio: bool) -> bool:
    """精準切段:重編碼;`-ss` 在 `-i` 前(accurate_seek)+ 輸出 `-t`。"""
    dur = max(0.02, en - st)
    cmd = [_ff(), "-hide_banner", "-y", "-ss", f"{st:.6f}", "-i", str(src),
           "-t", f"{dur:.6f}", "-map", "0:v:0"]
    if has_audio:
        cmd += ["-map", "0:a:0?"]
    # 明確把時間軸歸零:否則 MPA 起始偏移會留在輸出裡(start_time 0.066s,
    # 播放器/作品庫縮圖與後續剪輯會覺得「切點偏了」)
    cmd += ["-vf", "setpts=PTS-STARTPTS"]
    if has_audio:
        cmd += ["-af", "aresample=async=1:first_pts=0"]
    if codec == "h265":
        cmd += ["-c:v", "libx265", "-crf", str(crf), "-preset", "medium"]
    else:
        cmd += ["-c:v", "libx264", "-crf", str(crf), "-preset", "medium", "-pix_fmt", "yuv420p"]
    cmd += (["-c:a", "aac", "-b:a", "192k"] if has_audio else ["-an"])
    # 不要用 -avoid_negative_ts make_zero:重編後它會把 MP4 start_time 留在 0.066s,
    # 播放器/縮圖/剪輯會覺得切點偏半格。disabled = 時間軸從 0 開始。
    cmd += ["-avoid_negative_ts", "disabled", "-movflags", "+faststart", str(target)]
    _run(cmd, timeout=7200)
    return target.is_file() and target.stat().st_size > 0


def _copy_segment(src: Path, target: Path, st: float, en: float, has_audio: bool) -> bool:
    """快速直切(關鍵幀對齊);st 需對齊關鍵幀,否則由呼叫端改重編。"""
    dur = max(0.02, en - st)
    cmd = [_ff(), "-hide_banner", "-y", "-ss", f"{st:.6f}", "-i", str(src),
           "-t", f"{dur:.6f}", "-map", "0:v:0"]
    if has_audio:
        cmd += ["-map", "0:a:0?"]
    cmd += ["-c", "copy", "-avoid_negative_ts", "disabled", "-start_at_zero", str(target)]
    _run(cmd, timeout=7200)
    return target.is_file() and target.stat().st_size > 0


def split(src: str | Path, out_dir: Path, cuts: list[float], *,
          codec: str = "h264", crf: int = 18, pad: float = 0.0,
          progress: Optional[Callable[[str], None]] = None,
          copy_fallback: bool = True) -> list[dict[str, Any]]:
    """依切點切檔;回每鏡資訊(start/end/dur/file/actual_start/mode)。"""
    p = Path(str(src))
    info = probe(p)
    dur = info["duration"]
    kfs = keyframes(p) if codec == "copy" else []
    all_pts = frame_pts(p)          # 用來算每段「應有幀數」,核對 copy 是否多/少切了幀
    bounds = [0.0] + [max(0.0, min(dur, float(c))) for c in cuts] + [dur]
    bounds = sorted(set(_floor_us(x) for x in bounds))
    out_dir.mkdir(parents=True, exist_ok=True)
    shots: list[dict[str, Any]] = []
    total = max(1, len(bounds) - 1)
    for i in range(len(bounds) - 1):
        st = max(0.0, bounds[i] - (pad if i > 0 else 0.0))
        en = min(dur, bounds[i + 1] + (pad if i < len(bounds) - 2 else 0.0))
        if en - st < 0.05:
            continue
        if progress:
            progress(f"切鏡 {i + 1}/{total}")
        name = f"shot_{i + 1:03d}.mp4"
        target = out_dir / name
        mode = "copy" if codec == "copy" else codec
        okf = False
        exp = sum(1 for t in all_pts if st - 1e-9 <= t < en - 1e-9) if all_pts else None
        if codec == "copy":
            near = max([k for k in kfs if k <= st + 0.001], default=0.0) if kfs else 0.0
            aligned = abs(near - st) <= 0.05
            if aligned or not copy_fallback:
                okf = _copy_segment(p, target, st if aligned else near, en, info["has_audio"])
                if not aligned:
                    st = near
            else:
                okf = _encode_segment(p, target, st, en, codec="h264", crf=crf,
                                      has_audio=info["has_audio"])
                mode = "h264(fallback)"
        else:
            okf = _encode_segment(p, target, st, en, codec=codec, crf=crf,
                                  has_audio=info["has_audio"])
        if not okf:
            continue
        actual = _first_pts(target)
        nframes = _count_frames(target)
        # copy 模式用輸入時間戳截斷,-t 與實際關鍵幀起點可能差 1–2 幀 → 幀數對不上就改重編
        if mode == "copy" and exp and nframes is not None and nframes != exp:
            _encode_segment(p, target, st, en, codec="h264", crf=crf, has_audio=info["has_audio"])
            mode = "h264(framesync)"
            nframes = _count_frames(target)
            actual = _first_pts(target)
        shots.append({"index": i + 1, "start": round(st, 6), "end": round(en, 6),
                      "duration": round(en - st, 4), "file": name, "mode": mode,
                      "actual_start": actual, "frames": nframes, "expected_frames": exp,
                      "mb": round(target.stat().st_size / 1e6, 2)})
    return shots


def run(task: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """完整流程(任務 runner 用):探測 → 分數/手動切點 → 切檔 → shots.json。"""
    src = str(params.get("video_path") or "").strip()
    if not src or not Path(src).is_file():
        raise RuntimeError(f"找不到影片: {src or '(空)'}")
    t0 = time.time()
    info = probe(src)
    task["progress_text"] = f"規格 {info['w']}×{info['h']} · {info['duration']}s"
    task["cmd_display"] = (f"ffmpeg scene detect → {info['w']}x{info['h']} {info['fps']}fps "
                           f"{info['duration']}s → shots/")
    equal_n = int(params.get("equal_segments") or 0)
    manual = params.get("cuts") or []
    scores: list[float] = []
    task["progress_text"] = "讀取幀時間表…"
    pts = frame_pts(src)          # 實際 PTS(微秒)→ 切點永不跨幀
    info["frames"] = len(pts) or info["frames"]
    if equal_n > 1:
        cuts = snap_to_frames(equal_cuts(info["duration"], equal_n), pts)
        task["progress_text"] = f"強制等分 {equal_n} 段"
    elif manual:
        raw = sorted({max(0.0, min(info["duration"], float(c))) for c in manual})
        cuts = sorted(set(snap_to_frames(raw, pts)))
    else:
        scores = scene_scores(src, lambda m: task.update({"progress_text": m}))
        cuts = find_cuts(scores, fps=info["fps"], pts=pts,
                         threshold=float(params.get("threshold") or 0.30),
                         min_shot_seconds=float(params.get("min_shot_seconds") or 0.6),
                         max_shots=int(params.get("max_shots") or 80))
    out_dir = SHOTS_DIR / task["id"]
    shots = split(src, out_dir, cuts,
                  codec=str(params.get("codec") or "h264"),
                  crf=int(params.get("crf") or 18),
                  pad=float(params.get("pad_seconds") or 0.0),
                  progress=lambda m: task.update({"progress_text": m}),
                  copy_fallback=bool(params.get("copy_fallback", True)))
    if not shots:
        raise RuntimeError("沒有產生任何鏡頭(請降低門檻或放寬最短鏡長)")
    shots.sort(key=lambda s: s["start"])
    (out_dir / "shots.json").write_text(json.dumps(
        {"source": info, "threshold": params.get("threshold"),
         "min_shot_seconds": params.get("min_shot_seconds"),
         "codec": params.get("codec") or "h264",
         "scenes_scored": len(scores), "cuts": cuts, "shots": shots,
         "created": time.strftime("%Y-%m-%d %H:%M:%S")},
        ensure_ascii=False, indent=2), encoding="utf-8")
    return {"info": info, "shots": shots, "dir": str(out_dir), "rel": str(out_dir.name),
            "cuts": cuts, "elapsed": round(time.time() - t0, 1)}
