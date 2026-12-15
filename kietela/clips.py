# -*- coding: utf-8 -*-
"""視頻裁切(TRIMMER):載入影片 → 時間軸放大/縮小 → 逐幀移動 → 多段剪輯 → 每段獨立保存。

前端(工具台 › ✂ 視頻裁切)提供:
- 時間軸可縮放到「一格 = 1 幀」,拖曳/方向鍵逐幀移動;
- 每段有左右兩個手柄可拖(起始/結束),可精確到幀;
- 多段(可重疊)各自命名,可「只保存這段」、「全部保存」、「合併成一支」;
- 儲存可選 copy(無損快切,關鍵幀對齊)或 h264(精確到幀,重編)。

後端本模組負責真正切檔:
- 用 shots.frame_pts() 取得實際幀 PTS(微秒),把手動輸入的秒數吸附到幀;
- 逐段輸出到 outputs/clips/<任務id>/,每段獨立檔案 + clips.json;
- codec=copy 且切點不對齊關鍵幀時自動改 h264(framesync),保證幀數正確;
- 「合併」用 ffmpeg concat demuxer 串成一檔(要求同尺寸/同編碼;不同則先統一重編)。
"""
from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any, Callable, Optional

from . import shots as _shots
from .config import CLIPS_DIR


def probe(src: str | Path) -> dict[str, Any]:
    """/api/clip/probe 的資料:規格 + 幀 PTS(前端時間軸對齊用)+ 關鍵幀。"""
    info = _shots.probe(src)
    pts = _shots.frame_pts(src)
    info["frames"] = len(pts) or info["frames"]
    info["pts"] = [round(p, 6) for p in pts]
    info["keyframes"] = _shots.keyframes(src)
    # 每幀時間(秒),前端用它把「幀號 ↔ 秒」換算成整數,避免浮點漂移
    info["frame_times"] = info["pts"]
    return info


def snap_range(pts: list[float], start: float, end: float, duration: float) -> dict[str, Any]:
    """把手動秒數吸附到「>= start 的第一幀」與「> end 的最後一幀」邊界。

    回 {start, end, start_frame, end_frame, frames}:
    - start/end 為 ffmpeg 用秒數(微秒向下取整,保證不跨幀)
    - start_frame / end_frame 為 0-based 幀號,end_frame 為「最後包含的幀」
    """
    st = _shots._floor_us(max(0.0, min(duration, float(start))))
    en = _shots._floor_us(max(st, min(duration, float(end))))
    if not pts:
        return {"start": st, "end": en, "start_frame": None, "end_frame": None, "frames": None}
    sf = next((i for i, p in enumerate(pts) if p >= st - 1e-9), len(pts) - 1)
    ef = max(sf, next((i - 1 for i, p in enumerate(pts) if p >= en - 1e-9), len(pts) - 1))
    return {"start": _shots._floor_us(pts[sf]), "end": _shots._floor_us(pts[ef + 1] if ef + 1 < len(pts) else duration),
            "start_frame": sf, "end_frame": ef, "frames": ef - sf + 1}


def _safe_name(name: str, fallback: str) -> str:
    import re
    s = re.sub(r'[\\/:*?"<>|\r\n\t]+', "_", str(name or "").strip())[:80]
    return s or fallback


def trim_one(task: dict[str, Any], src: Path, out_dir: Path, clip: dict[str, Any],
             pts: list[float], duration: float, *, codec: str, crf: int) -> dict[str, Any]:
    """切一段;回段資訊(含 start/end/frames/mode/file)。"""
    rng = snap_range(pts, clip.get("start") or 0, clip.get("end") or duration, duration)
    name = _safe_name(clip.get("name"), f"clip_{int(clip.get('index') or 1):02d}")
    target = out_dir / f"{name}.mp4"
    info = {"has_audio": True}
    mode = "copy" if codec == "copy" else codec
    okf = False
    if codec == "copy":
        kfs = _shots.keyframes(src)
        near = max([k for k in kfs if k <= rng["start"] + 0.001], default=0.0) if kfs else 0.0
        aligned = abs(near - rng["start"]) <= 0.05
        if aligned:
            okf = _shots._copy_segment(src, target, rng["start"], rng["end"], info["has_audio"])
        else:
            okf = _shots._encode_segment(src, target, rng["start"], rng["end"],
                                         codec="h264", crf=crf, has_audio=info["has_audio"])
            mode = "h264(fallback)"
    else:
        okf = _shots._encode_segment(src, target, rng["start"], rng["end"],
                                     codec=codec, crf=crf, has_audio=info["has_audio"])
    if not okf:
        raise RuntimeError(f"輸出失敗: {name}")
    n = _shots._count_frames(target)
    # 幀數不符(常見於 copy)→ 重編一次
    if rng["frames"] and n is not None and n != rng["frames"]:
        _shots._encode_segment(src, target, rng["start"], rng["end"],
                               codec="h264", crf=crf, has_audio=info["has_audio"])
        mode = "h264(framesync)"
        n = _shots._count_frames(target)
    return {"name": name, "file": target.name, "start": rng["start"], "end": rng["end"],
            "start_frame": rng["start_frame"], "end_frame": rng["end_frame"],
            "frames": n, "expected_frames": rng["frames"], "mode": mode,
            "mb": round(target.stat().st_size / 1e6, 2)}


def merge(clips: list[Path], target: Path, *, has_audio: bool = True) -> Path:
    """把多段依序合併(concat demuxer;同編碼/尺寸時無損)。"""
    if len(clips) == 1:
        import shutil
        shutil.copy2(clips[0], target)
        return target
    lst = target.with_suffix(".concat.txt")
    lst.write_text("\n".join(f"file '{p.as_posix()}'" for p in clips), encoding="utf-8")
    cmd = [_shots._ff(), "-hide_banner", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
           "-c", "copy", "-avoid_negative_ts", "disabled", str(target)]
    r = _shots._run(cmd, timeout=7200)
    if not target.is_file() or target.stat().st_size == 0:
        # 不同編碼/尺寸 → 統一重編
        cmd = [_shots._ff(), "-hide_banner", "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
               "-c:v", "libx264", "-crf", "18", "-preset", "medium", "-pix_fmt", "yuv420p"]
        cmd += (["-c:a", "aac", "-b:a", "192k"] if has_audio else ["-an"])
        cmd += [str(target)]
        _shots._run(cmd, timeout=7200)
    lst.unlink(missing_ok=True)
    return target


def run(task: dict[str, Any], params: dict[str, Any]) -> dict[str, Any]:
    """任務 runner:逐段切檔;可選合併;寫 clips.json。"""
    src = str(params.get("video_path") or "").strip()
    if not src or not Path(src).is_file():
        raise RuntimeError(f"找不到影片: {src or '(空)'}")
    clips_in = params.get("clips") or []
    if not isinstance(clips_in, list) or not clips_in:
        raise RuntimeError("沒有指定任何片段")
    p = Path(src)
    t0 = time.time()
    info = _shots.probe(p)
    pts = _shots.frame_pts(p)
    dur = info["duration"]
    codec = str(params.get("codec") or "h264")
    crf = int(params.get("crf") or 18)
    out_dir = CLIPS_DIR / task["id"]
    out_dir.mkdir(parents=True, exist_ok=True)
    task["cmd_display"] = (f"trim {info['w']}x{info['h']} {info['fps']}fps {dur}s · "
                           f"{len(clips_in)} 段 · codec={codec}")
    results: list[dict[str, Any]] = []
    for i, c in enumerate(clips_in, 1):
        if not isinstance(c, dict):
            continue
        task["progress_text"] = f"裁切 {i}/{len(clips_in)}"
        c = {**c, "index": i}
        results.append(trim_one(task, p, out_dir, c, pts, dur, codec=codec, crf=crf))
    if not results:
        raise RuntimeError("沒有任何片段輸出")
    merged = ""
    if params.get("merge"):
        task["progress_text"] = "合併所有片段…"
        mp = out_dir / (_safe_name(params.get("merge_name"), "merged") + ".mp4")
        merge([out_dir / r["file"] for r in results if r.get("file")], mp, has_audio=True)
        merged = mp.name
    (out_dir / "clips.json").write_text(json.dumps(
        {"source": info, "codec": codec, "clips": results, "merged": merged,
         "created": time.strftime("%Y-%m-%d %H:%M:%S")},
        ensure_ascii=False, indent=2), encoding="utf-8")
    return {"info": info, "clips": results, "dir": str(out_dir), "rel": out_dir.name,
            "merged": merged, "elapsed": round(time.time() - t0, 1)}
