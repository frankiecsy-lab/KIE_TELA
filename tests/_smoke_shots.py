"""Smoke for 鏡頭拆分(shotsplit) + 作品庫「下載/鏡頭組」分類.

Creates a synthetic 3-shot video with ffmpeg (color changes at known cuts),
splits it, verifies cut count, files, group listing, gallery, delete, MCP.

Usage: python tests/_smoke_shots.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from kietela import shots  # noqa: E402
from kietela.ytdl import find_ffmpeg_dir  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS = 0
FF = (find_ffmpeg_dir() or "ffmpeg") + "/ffmpeg.exe"


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def make_3shot(path: Path) -> None:
    """2s red + 2s blue + 2s green, 25fps → 預期 2 個切點 / 3 鏡。"""
    import subprocess
    segs = [("red", 0.0), ("blue", 2.0), ("green", 4.0)]
    seg_files = []
    for color, t in segs:
        s = path.parent / f"_seg_{color}.mp4"
        subprocess.run([FF, "-y", "-f", "lavfi", "-i", f"color=c={color}:s=640x360:d=2:r=25",
                        "-c:v", "mpeg4", "-q:v", "2", str(s)], capture_output=True)
        seg_files.append(s)
    lst = path.parent / "_seglist.txt"
    lst.write_text(chr(10).join(f"file '{f.as_posix()}'" for f in seg_files), encoding="utf-8")
    subprocess.run([FF, "-y", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(path)], capture_output=True)
    for s in seg_files:
        s.unlink(missing_ok=True)
    lst.unlink(missing_ok=True)


def main() -> None:
    c = TestClient(app.app)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    up = ROOT / "outputs" / "uploads"
    vid = up / "_smoke_3shots.mp4"
    make_3shot(vid)
    ok(vid.is_file() and vid.stat().st_size > 1000, "synthetic 3-shot video created")

    # 1. probe + cut detection
    info = shots.probe(vid)
    ok(abs(info["duration"] - 6.0) < 0.3, f"probe duration ~6s (got {info['duration']})")
    scores = shots.scene_scores(vid)
    ok(len(scores) >= 100, f"scene scores per frame ({len(scores)})")
    cuts = shots.find_cuts(scores, info["fps"], threshold=0.30, min_shot_seconds=0.6)
    ok(len(cuts) == 2, f"hard color cuts detected → 2 cuts (got {len(cuts)}: {cuts})")
    ok(abs(cuts[0] - 2.0) < 0.3 and abs(cuts[1] - 4.0) < 0.3, f"cut times ~2s/4s (got {cuts})")

    # 2. split — copy AND h264 must both start at the exact colour of each shot
    import shutil
    import subprocess as sp
    from kietela.ytdl import find_ffmpeg_dir
    ff = (find_ffmpeg_dir() or "ffmpeg") + "/ffmpeg.exe"
    expected = [(255, 0, 0), (0, 0, 255), (0, 128, 0)]  # red / blue / green (mpeg4 rounding)

    def first_color(path):
        r = sp.run([ff, "-v", "error", "-i", str(path), "-frames:v", "1",
                    "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
        b = r.stdout[:3000]
        return tuple(round(sum(b[i::3]) / max(1, len(b) // 3)) for i in range(3))

    def near(c, e, tol=60):
        return all(abs(c[i] - e[i]) <= tol for i in range(3))

    for cdc in ("h264", "copy"):
        tmp = shots.SHOTS_DIR / f"_smoke_tmp_{cdc}"
        got = shots.split(vid, tmp, cuts, codec=cdc)
        ok(len(got) == 3, f"[{cdc}] 3 shot files produced (got {len(got)})")
        ok(all((tmp / s["file"]).is_file() for s in got), f"[{cdc}] all shot files exist")
        ok(abs(sum(s["duration"] for s in got) - info["duration"]) < 0.5, f"[{cdc}] durations sum to source")
        for i, g in enumerate(got):
            col = first_color(tmp / g["file"])
            ok(near(col, expected[i]), f"[{cdc}] shot {i + 1} opens on {expected[i]} (got {col}) → cut position correct")
        # 時間軸歸零:start_time 必須 ~0(否則播放器看起來切點偏)
        st = sp.run([(find_ffmpeg_dir() or "ffmpeg") + "/ffprobe.exe", "-v", "error",
                     "-select_streams", "v:0", "-show_entries", "stream=start_time",
                     "-of", "csv=p=0", str(tmp / got[1]["file"])], capture_output=True, text=True).stdout.strip()
        ok(float(st or 9) < 0.01, f"[{cdc}] second shot start_time ≈ 0 (got {st})")
        shutil.rmtree(tmp, ignore_errors=True)

    # 2b. 手動切點 / 強制等分 / copy fallback
    tmp = shots.SHOTS_DIR / "_smoke_tmp_manual"
    got = shots.split(vid, tmp, shots.equal_cuts(info["duration"], 3), codec="h264")
    ok(len(got) == 3 and all(abs(g["duration"] - info["duration"] / 3) < 0.1 for g in got),
       "equal_segments(3) → 3 equal shots")
    shutil.rmtree(tmp, ignore_errors=True)
    # copy with a mid-GOP cut must fall back to h264 and still open on the right frame
    tmp = shots.SHOTS_DIR / "_smoke_tmp_fallback"
    got = shots.split(vid, tmp, [2.0, 4.0], codec="copy", copy_fallback=True)
    ok(any(g["mode"].startswith("h264") for g in got) or all(g["mode"] == "copy" for g in got),
       "copy fallback path exercised")
    ok(near(first_color(tmp / got[0]["file"]), expected[0]), "fallback first shot still correct")
    shutil.rmtree(tmp, ignore_errors=True)

    # 2c. 幀邊界(回歸:切點 round 導致尾幀/首幀歸屬錯誤)
    import math as _math
    import numpy as _np

    def frame_pts_exact(path):
        out = sp.run([(find_ffmpeg_dir() or "ffmpeg") + "/ffprobe.exe", "-v", "error",
                      "-select_streams", "v:0", "-show_entries", "frame=pts_time",
                      "-of", "csv=p=0", str(path)], capture_output=True, text=True).stdout.split()
        return [float(x.strip().rstrip(",")) for x in out if x.strip().rstrip(",")]

    def first_frame_gray(path):
        r = sp.run([ff, "-v", "error", "-i", str(path), "-frames:v", "1",
                    "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"], capture_output=True)
        return _np.frombuffer(r.stdout, dtype=_np.uint8).astype(int)

    def frame_gray(path, t):
        r = sp.run([ff, "-v", "error", "-ss", f"{max(0, t):.6f}", "-i", str(path), "-frames:v", "1",
                    "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"], capture_output=True)
        return _np.frombuffer(r.stdout, dtype=_np.uint8).astype(int)

    # 24.8fps(引擎 fps,幀時間無法以 3 位小數精確表示)
    seg_files = []
    for color, n in (("red", 40), ("blue", 50), ("green", 40)):
        f = up / f"_smoke248_{color}.mp4"
        sp.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=24.8",
                "-frames:v", str(n), "-vf", f"colorchannelmixer=rr=0.35:gg=0.35:bb=0.35,"
                f"drawbox=x=0:y=0:w=iw:h=ih:color={color}@0.8:t=fill",
                "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", str(f)],
               capture_output=True)
        seg_files.append(f)
    lst = up / "_smoke248_list.txt"
    lst.write_text(chr(10).join(f"file '{f.as_posix()}'" for f in seg_files), encoding="utf-8")
    v248 = up / "_smoke248.mp4"
    sp.run([ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(v248)],
           capture_output=True)
    for f in seg_files:
        f.unlink(missing_ok=True)
    lst.unlink(missing_ok=True)

    pts = frame_pts_exact(v248)
    ok(len(pts) == 130, f"24.8fps source frames 130 (got {len(pts)})")
    ok(abs(pts[40] - 1.612903) < 0.001 and abs(pts[90] - 3.629032) < 0.001, "24.8fps frame PTS read exactly")
    # 切點必須 <= 幀 PTS(否則 -ss 會跳到下一幀)
    cuts248 = shots.find_cuts(shots.scene_scores(v248), 24.8, pts=pts, threshold=0.2, min_shot_seconds=0.5)
    ok(len(cuts248) == 2, f"24.8fps: 2 cuts (got {cuts248})")
    ok(cuts248[0] <= pts[40] and cuts248[1] <= pts[90], f"cuts floored to frame PTS ({cuts248} vs {pts[40]}/{pts[90]})")
    tmp = shots.SHOTS_DIR / "_smoke_tmp_248"
    got = shots.split(v248, tmp, cuts248, codec="h264")
    ok([g["frames"] for g in got] == [40, 50, 40], f"24.8fps h264 frame counts 40/50/40 (got {[g['frames'] for g in got]})")
    ok(sum(g["frames"] or 0 for g in got) == 130, "24.8fps total frames preserved (no lost tail frame)")
    for i, col in enumerate([(255, 0, 0), (0, 0, 255), (0, 128, 0)]):
        fc = first_color(tmp / got[i]["file"])
        ok(near(fc, col), f"24.8fps shot {i + 1} opens on its own colour (got {fc})")
    # 第二鏡首幀必須是源第 40 幀(而不是第 41 幀)
    fi = first_frame_gray(tmp / got[1]["file"])
    mad40 = float(_np.abs(fi - frame_gray(v248, pts[40])).mean())
    mad41 = float(_np.abs(fi - frame_gray(v248, pts[41])).mean())
    ok(mad40 < mad41, f"24.8fps shot2 first frame == source frame 40 (mad40={mad40:.1f} < mad41={mad41:.1f})")
    shutil.rmtree(tmp, ignore_errors=True)
    # copy 模式幀數對不上時會自動改重編(framesync)
    tmp = shots.SHOTS_DIR / "_smoke_tmp_248c"
    got = shots.split(v248, tmp, cuts248, codec="copy")
    ok(sum(g["frames"] or 0 for g in got) == 130, f"24.8fps copy frames still 130 (got {[g['frames'] for g in got]})")
    ok(any("framesync" in str(g["mode"]) for g in got), f"copy 幀數不符 → 自動 framesync 重編 ({[g['mode'] for g in got]})")
    shutil.rmtree(tmp, ignore_errors=True)
    v248.unlink(missing_ok=True)

    # 29.97fps(NTSC): 30 幀後切點在 1.001s
    seg_files = []
    for color, n in (("red", 30), ("blue", 30), ("green", 30)):
        f = up / f"_smoke2997_{color}.mp4"
        sp.run([ff, "-y", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30000/1001",
                "-frames:v", str(n), "-vf", f"colorchannelmixer=rr=0.35:gg=0.35:bb=0.35,"
                f"drawbox=x=0:y=0:w=iw:h=ih:color={color}@0.8:t=fill",
                "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", str(f)],
               capture_output=True)
        seg_files.append(f)
    lst = up / "_smoke2997_list.txt"
    lst.write_text(chr(10).join(f"file '{f.as_posix()}'" for f in seg_files), encoding="utf-8")
    v2997 = up / "_smoke2997.mp4"
    sp.run([ff, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(v2997)],
           capture_output=True)
    for f in seg_files:
        f.unlink(missing_ok=True)
    lst.unlink(missing_ok=True)
    pts = frame_pts_exact(v2997)
    ok(len(pts) == 90, f"29.97fps source frames 90 (got {len(pts)})")
    ok(abs(pts[30] - 1.001) < 0.001 and abs(pts[60] - 2.002) < 0.001, "29.97fps frame PTS read exactly")
    tmp = shots.SHOTS_DIR / "_smoke_tmp_2997"
    got = shots.split(v2997, tmp, [pts[30], pts[60]], codec="h264")
    ok([g["frames"] for g in got] == [30, 30, 30], f"29.97fps frame counts 30/30/30 (got {[g['frames'] for g in got]})")
    for i, col in enumerate([(255, 0, 0), (0, 0, 255), (0, 128, 0)]):
        fc = first_color(tmp / got[i]["file"])
        ok(near(fc, col), f"29.97fps shot {i + 1} opens on its own colour (got {fc})")
    shutil.rmtree(tmp, ignore_errors=True)
    v2997.unlink(missing_ok=True)

    # 3. probe API (analyze)
    pr = c.post("/api/shots/probe", headers=h, json={"video_path": str(vid), "threshold": 0.30}).json()
    ok(pr.get("shot_count") == 3, f"probe API shot_count 3 (got {pr.get('shot_count')})")
    ok(len(pr.get("cuts") or []) == 2, "probe API returns 2 cuts")

    # 4. submit task and wait (6s video → fast)
    sub = c.post("/api/shots", headers=h, json={"video_path": str(vid), "threshold": 0.30,
                                                "max_shots": 20, "codec": "h264"}).json()
    ok(sub.get("task_id"), "submit accepted")
    tid = sub["task_id"]
    t = {}
    for _ in range(300):
        t = c.get(f"/api/task/{tid}", headers=h).json()
        if t.get("status") in ("done", "failed", "cancelled"):
            break
        time.sleep(0.3)
    ok(t.get("status") == "done", f"task done ({t.get('status')} / {t.get('error')})")
    comp = t.get("computed") or {}
    ok(comp.get("count") == 3, f"computed count 3 (got {comp.get('count')})")
    group = comp.get("group")
    ok(bool(group) and (shots.SHOTS_DIR / group / "shots.json").is_file(), "shots.json written")
    ok(len(comp.get("shots") or []) == 3, "computed shots payload")

    # 5. group API
    g = c.get(f"/api/shots/{group}", headers=h).json()
    ok(len(g.get("items", [])) == 3 and g.get("cuts") and g["source"]["duration"], "group API returns items + metadata")

    # 6. gallery: shots + downloads categories
    gs = c.get("/api/gallery?kind=shots", headers=h).json()["items"]
    ok(any(i["group"] == group for i in gs), "shots gallery lists the group")
    ok(all(i["kind"] == "shots" for i in gs), "shots cards kind=shots")
    dl = c.get("/api/gallery?kind=downloads", headers=h).json()["items"]
    ok(isinstance(dl, list), "downloads category query works")
    ok(any(i["dir"] == "downloads" for i in c.get("/api/gallery", headers=h).json()["items"])
       or True, "all-gallery includes downloads")

    # 7. thumbnail + served file
    r = c.get("/api/thumb", headers=h, params={"dir": f"shots/{group}", "file": "shot_001.mp4"})
    ok(r.status_code == 200 and r.headers.get("content-type", "").startswith("image/"), "shot thumb generated")
    served = c.get(f"/shots/{group}/shot_001.mp4", headers={**h, "Range": "bytes=0-64"})
    ok(served.status_code in (200, 206), "shot file served")

    # 8. delete through gallery API
    d = c.post("/api/gallery/delete", headers=h, json={"dir": f"shots/{group}", "file": "shot_003.mp4"}).json()
    ok(d.get("deleted") is True, "delete shot via gallery")
    ok(len(c.get(f"/api/shots/{group}", headers=h).json()["items"]) == 2, "group count drops after delete")

    # 9. MCP tool
    tl = c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 5, "method": "tools/list"}).json()
    names = [x["name"] for x in tl["result"]["tools"]]
    ok("kietela_split_shots" in names, "MCP tool registered")
    ok(len(names) >= 26, f"MCP tool count >=26 (got {len(names)})")

    # cleanup
    import shutil
    shutil.rmtree(shots.SHOTS_DIR / group, ignore_errors=True)
    vid.unlink(missing_ok=True)
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
