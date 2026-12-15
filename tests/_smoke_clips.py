"""Smoke for 視頻裁切(clipsplit):probe(幀 PTS)、snap、多段輸出、合併、API、作品庫、MCP.

Usage: python tests/_smoke_clips.py
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from kietela import clips  # noqa: E402
from kietela.ytdl import find_ffmpeg_dir  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS = 0
FF = (find_ffmpeg_dir() or "ffmpeg") + "/ffmpeg.exe"
FPR = (find_ffmpeg_dir() or "ffmpeg") + "/ffprobe.exe"


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    globals()["PASS"] = PASS + 1


def frame_count(p: Path) -> int:
    out = subprocess.run([FPR, "-v", "error", "-select_streams", "v:0", "-count_frames",
                          "-show_entries", "stream=nb_read_frames", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip().rstrip(",")
    return int(out or 0)


def first_color(p: Path) -> tuple:
    r = subprocess.run([FF, "-v", "error", "-i", str(p), "-frames:v", "1",
                        "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True)
    b = r.stdout[:3000]
    return tuple(round(sum(b[i::3]) / max(1, len(b) // 3)) for i in range(3))


def near(c, e, tol=60) -> bool:
    return all(abs(c[i] - e[i]) <= tol for i in range(3))


def make_src(path: Path) -> None:
    """6 秒 30fps:紅 0-2s、藍 2-4s、綠 4-6s(硬切在 2s/4s),帶音軌。"""
    segs = []
    for color, dur in (("red", 2), ("blue", 2), ("green", 2)):
        f = path.parent / f"_cl_{color}.mp4"
        subprocess.run([FF, "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c={color}:s=320x180:d={dur}:r=30",
                        "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-shortest",
                        "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
                        "-c:a", "aac", "-strict", "-2", str(f)], capture_output=True)
        segs.append(f)
    lst = path.parent / "_cl_list.txt"
    lst.write_text("\n".join(f"file '{f.as_posix()}'" for f in segs), encoding="utf-8")
    subprocess.run([FF, "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst),
                    "-c", "copy", str(path)], capture_output=True)
    for f in segs:
        f.unlink(missing_ok=True)
    lst.unlink(missing_ok=True)


def main() -> None:
    c = TestClient(app.app)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    up = ROOT / "outputs" / "uploads"
    src = up / "_smoke_clip.mp4"
    make_src(src)
    ok(src.is_file() and src.stat().st_size > 1000, "source video created")

    # 1. probe: 規格 + 逐幀 PTS
    pr = c.post("/api/clip/probe", headers=h, json={"video_path": str(src)}).json()
    ok(abs(pr["duration"] - 6.0) < 0.3, f"probe duration ~6s ({pr['duration']})")
    ok(pr["frames"] == 180, f"probe frames 180 ({pr['frames']})")
    ok(len(pr.get("pts") or []) == 180, "probe returns per-frame PTS")
    rel = pr["pts"][60] - pr["pts"][0]
    ok(abs(rel - 2.0) < 0.05, f"PTS[60] is 2.0s after PTS[0] ({rel})")

    # 2. snap: 手動秒數 → 幀邊界
    t0 = pr["pts"][0]
    snap = clips.snap_range(pr["pts"], t0 + 1.0, t0 + 2.5, pr["duration"])
    ok(snap["start_frame"] in (29, 30) and snap["end_frame"] in (73, 74),
       f"snap (t0+1.0)-(t0+2.5) → frames ~30..74 ({snap})")
    ok(44 <= snap["frames"] <= 46, f"snap frames ~45 ({snap['frames']})")
    ok(snap["start"] <= pr["pts"][snap["start_frame"]] + 1e-9, "snap start never past frame PTS")

    # 3. run: 兩段 + 合併
    task = {"id": "_smoke_clip_run", "progress_text": "", "tail": []}
    res = clips.run(task, {"video_path": str(src),
                           "clips": [{"name": "red", "start": t0 + 0.2, "end": t0 + 1.8},
                                     {"name": "blue", "start": t0 + 2.2, "end": t0 + 3.8}],
                           "codec": "h264", "merge": True, "merge_name": "all"})
    out = Path(res["dir"])
    cs = {x["name"]: x for x in res["clips"]}
    ok(set(cs) == {"red", "blue"}, f"two clips produced ({list(cs)})")
    ok(46 <= cs["red"]["frames"] <= 49 and 46 <= cs["blue"]["frames"] <= 49,
       f"each clip ~48 frames (got {cs['red']['frames']}/{cs['blue']['frames']})")
    ok(near(first_color(out / cs["red"]["file"]), (255, 0, 0)), "red clip opens on red")
    ok(near(first_color(out / cs["blue"]["file"]), (0, 0, 255)), "blue clip opens on blue")
    ok(res["merged"] == "all.mp4" and (out / "all.mp4").is_file(), "merged file created")
    mf = frame_count(out / "all.mp4")
    ok(cs["red"]["frames"] + cs["blue"]["frames"] - 2 <= mf <= cs["red"]["frames"] + cs["blue"]["frames"] + 2,
       f"merged ~96 frames (got {mf})")
    ok((out / "clips.json").is_file(), "clips.json written")

    # 4. API 提交
    sub = c.post("/api/clip", headers=h, json={"video_path": str(src),
                                               "clips": [{"name": "g", "start": t0 + 4.0, "end": t0 + 5.5}],
                                               "codec": "copy"}).json()
    ok(sub.get("task_id"), "API submit accepted")
    tid = sub["task_id"]
    t = {}
    for _ in range(300):
        t = c.get(f"/api/task/{tid}", headers=h).json()
        if t.get("status") in ("done", "failed", "cancelled"):
            break
        time.sleep(0.3)
    ok(t.get("status") == "done", f"clip task done ({t.get('status')} / {t.get('error')})")
    comp = t.get("computed") or {}
    ok(comp.get("count") == 1, "API clip count 1")
    g = c.get(f"/api/clip/{comp.get('group')}", headers=h).json()
    ok(len(g.get("items") or []) == 1 and g.get("clips"), "group API returns clips")
    ok(near(first_color(ROOT / "outputs" / "clips" / comp["group"] / comp["clips"][0]["file"]), (0, 128, 0)),
       "API clip opens on green")

    # 5. 作品庫 clips 分類 + 縮圖 + 檔案服務
    gs = c.get("/api/gallery?kind=clips", headers=h).json()["items"]
    ok(any(i["group"] == comp["group"] for i in gs), "gallery lists clip group")
    ok(all(i["kind"] == "clips" for i in gs), "clip cards kind=clips")
    r = c.get("/api/thumb", headers=h, params={"dir": f"clips/{comp['group']}", "file": comp["clips"][0]["file"]})
    ok(r.status_code == 200, "clip thumbnail generated")
    served = c.get(f"/clips/{comp['group']}/{comp['clips'][0]['file']}", headers={**h, "Range": "bytes=0-64"})
    ok(served.status_code in (200, 206), "clip file served")

    # 6. 驗證錯誤
    ok(c.post("/api/clip", headers=h, json={"video_path": str(src), "clips": []}).status_code == 400,
       "empty clips rejected")
    ok(c.post("/api/clip", headers=h, json={"video_path": str(src),
                                            "clips": [{"start": 1, "end": 1}]}).status_code == 400,
       "zero-length clip rejected")

    # 7. MCP
    tl = c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 9, "method": "tools/list"}).json()
    names = [x["name"] for x in tl["result"]["tools"]]
    ok("kietela_trim_video" in names, "MCP tool registered")
    ok(len(names) >= 27, f"MCP tool count >=27 (got {len(names)})")

    import shutil
    shutil.rmtree(out, ignore_errors=True)
    shutil.rmtree(ROOT / "outputs" / "clips" / comp["group"], ignore_errors=True)
    src.unlink(missing_ok=True)
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
