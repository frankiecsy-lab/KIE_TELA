"""Smoke for 圖片編輯(imgedit):裁切/比例/縮放/旋轉/格式 + API + 作品庫 + MCP.

Usage: python tests/_smoke_imgedit.py
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from kietela import imgedit  # noqa: E402
from kietela.ytdl import find_ffmpeg_dir  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS = 0
FF = (find_ffmpeg_dir() or "ffmpeg") + "/ffmpeg.exe"


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def main() -> None:
    up = ROOT / "outputs" / "uploads"
    src = up / "_smoke_ie.png"
    subprocess.run([FF, "-y", "-f", "lavfi", "-i", "testsrc2=s=1920x1080", "-frames:v", "1", str(src)],
                   capture_output=True)
    ok(src.is_file(), "source image created")

    # 1. probe + ratio table
    pr = imgedit.probe(src)
    ok((pr["w"], pr["h"]) == (1920, 1080), f"probe 1920x1080 ({pr['w']}x{pr['h']})")
    ok(pr["ratio_id"] == "16:9", f"nearest ratio 16:9 ({pr['ratio_id']})")
    ok(len(imgedit.RATIOS) >= 10, f"ratio table has {len(imgedit.RATIOS)} entries")
    ok(any(r["id"] == "9:16" for r in imgedit.RATIOS) and any(r["id"] == "4:5" for r in imgedit.RATIOS),
       "ratios include 9:16 (Reels) and 4:5 (IG)")

    # 2. ratio math
    ok(imgedit.ratio_dims("1:1", 1920, 1080, "cover") == (1080, 1080), "1:1 cover → 1080x1080")
    w, h = imgedit.ratio_dims("9:16", 1920, 1080, "cover")
    ok(abs(w / h - 9 / 16) < 0.01, f"9:16 cover ratio correct ({w}x{h})")

    # 3. ops → filter + output
    task = {"id": "_smoke_ie", "progress_text": ""}
    cases = {
        "square": ([{"op": "ratio", "ratio": "1:1"}], (1080, 1080)),
        "reels": ([{"op": "ratio", "ratio": "9:16", "long_edge": 1080}], (608, 1080)),
        "crop": ([{"op": "crop", "x": 100, "y": 100, "w": 800, "h": 600}], (800, 600)),
        "scale": ([{"op": "scale", "w": 1080, "h": 0}], (1080, 608)),
        "rotate": ([{"op": "rotate", "deg": 90}], (1080, 1920)),
        "contain": ([{"op": "ratio", "ratio": "1:1", "mode": "contain"}], (1080, 1080)),
    }
    for name, (ops, exp) in cases.items():
        r = imgedit.run(task, {"image_path": str(src), "ops": ops, "ext": "png"})
        o = r["output"]
        ok((o["w"], o["h"]) == exp, f"{name}: {o['w']}x{o['h']} == {exp[0]}x{exp[1]}")
    # 4. formats
    for ext in ("png", "jpg", "webp"):
        r = imgedit.run(task, {"image_path": str(src), "ops": [{"op": "scale", "w": 640, "h": 0}], "ext": ext})
        ok(r["file"].endswith("." + ext), f"format {ext} extension")
        ok(r["output"]["w"] == 640, f"format {ext} width 640")
    ok((Path(task["id"]) if False else Path(imgedit.EDITS_DIR / "_smoke_ie" / "edit.json")).is_file(),
       "edit.json written")

    # 5. API
    c = TestClient(app.app)
    h = {"Authorization": f"Bearer {c.post('/api/auth/login', json={'username': 'admin', 'password': 'admin'}).json()['access_token']}"}
    ok(len(c.get("/api/imgedit/ratios", headers=h).json()["items"]) >= 10, "API returns ratio list")
    sub = c.post("/api/imgedit", headers=h, json={
        "image_path": str(src), "ratio": "4:5", "long_edge": 1080, "ext": "webp"}).json()
    ok(sub.get("task_id"), "API submit accepted")
    tid = sub["task_id"]
    t = {}
    for _ in range(300):
        t = c.get(f"/api/task/{tid}", headers=h).json()
        if t.get("status") in ("done", "failed", "cancelled"):
            break
        time.sleep(0.3)
    ok(t.get("status") == "done", f"API task done ({t.get('status')} / {t.get('error')})")
    comp = t.get("computed") or {}
    out = comp.get("output") or {}
    ok(out.get("w") == 864 and out.get("h") == 1080, f"4:5 long edge 1080 → 864x1080 (got {out.get('w')}x{out.get('h')})")
    ok(str(t.get("out_rel", "")).startswith("edits/"), "out_rel under edits/")

    # 6. gallery / served / thumb
    gs = c.get("/api/gallery?kind=edits", headers=h).json()["items"]
    ok(any(i["group"] == comp.get("group") for i in gs), "gallery lists edit group")
    ok(all(i["kind"] == "edits" for i in gs), "edit cards kind=edits")
    served = c.get("/" + t["out_rel"], headers=h)
    ok(served.status_code == 200, "edited image served")

    # 7. validation
    ok(c.post("/api/imgedit", headers=h, json={"image_path": str(src)}).status_code == 400,
       "no-op rejected")
    ok(c.post("/api/imgedit", headers=h, json={"image_path": "nope.png", "ratio": "1:1"}).status_code == 400,
       "missing file rejected")

    # 8. MCP
    tl = c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 11, "method": "tools/list"}).json()
    names = [x["name"] for x in tl["result"]["tools"]]
    ok("kietela_edit_image" in names, "MCP tool registered")
    ok(len(names) == 28, f"MCP tool count 28 (got {len(names)})")

    # 9. 主流像素規格表
    ok(len(imgedit.PIXELS) >= 12, f"pixel presets ({len(imgedit.PIXELS)})")
    ok(any(p["id"] == "story" and p["w"] == 1080 and p["h"] == 1920 for p in imgedit.PIXELS),
       "1080x1920 story preset")

    # 10. 去水印(三種模式)
    for mode in ("delogo", "blur", "pixel"):
        r = imgedit.run(task, {"image_path": str(src),
                               "ops": [{"op": "watermark", "x": 40, "y": 40, "w": 200, "h": 80, "mode": mode}],
                               "ext": "png"})
        ok((r["output"]["w"], r["output"]["h"]) == (1920, 1080), f"watermark {mode} keeps size")
        ok("delogo" in r["filter"] or "boxblur" in r["filter"] or "pixelize" in r["filter"],
           f"watermark {mode} filter built")

    # 11. 去背 → 透明 PNG(有 alpha);指定底色 → JPG;去背後縮放
    from PIL import Image
    r = imgedit.run(task, {"image_path": str(src), "ops": [{"op": "removebg"}], "ext": "png"})
    im = Image.open(Path(r["dir"]) / r["file"])
    ok("A" in im.getbands(), "removebg output has alpha")
    ok(im.split()[-1].getextrema() != (255, 255), "removebg alpha actually cut something")
    r = imgedit.run(task, {"image_path": str(src),
                           "ops": [{"op": "removebg"}, {"op": "bgcolor", "color": "#00aaff"}], "ext": "jpg"})
    rgb = Image.open(Path(r["dir"]) / r["file"]).convert("RGB")
    ok(rgb.getpixel((5, 5))[2] > 180, f"solid bg applied (corner {rgb.getpixel((5, 5))})")
    r = imgedit.run(task, {"image_path": str(src),
                           "ops": [{"op": "removebg"}, {"op": "scale", "w": 540, "h": 0}], "ext": "png"})
    ok(r["output"]["w"] == 540, "removebg + scale works")

    # 12. 去水印 + 裁切組合
    r = imgedit.run(task, {"image_path": str(src),
                           "ops": [{"op": "watermark", "x": 10, "y": 10, "w": 100, "h": 60},
                                   {"op": "crop", "x": 0, "y": 0, "w": 1200, "h": 900}], "ext": "png"})
    ok((r["output"]["w"], r["output"]["h"]) == (1200, 900), "watermark + crop combined")

    import shutil
    shutil.rmtree(imgedit.EDITS_DIR / "_smoke_ie", ignore_errors=True)
    shutil.rmtree(imgedit.EDITS_DIR / str(comp.get("group")), ignore_errors=True)
    src.unlink(missing_ok=True)
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
