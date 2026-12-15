"""Smoke for 媒體下載器(dlurl). Does one real 720p download of ~21MB (network).

Usage: python tests/_smoke_ytdl.py
"""
from __future__ import annotations

import re
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS = 0
URL = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def main() -> None:
    c = TestClient(app.app)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}

    # 1. status
    st = c.get("/api/ytdl/status", headers=h).json()
    ok(st.get("mode") in ("python", "exe"), f"yt-dlp runner available ({st.get('mode')})")
    ok(bool(st.get("version")), "yt-dlp version reported")
    ok(bool(st.get("ffmpeg_dir")), "ffmpeg dir resolved")
    ok(any(f["id"] == "720" for f in st.get("formats", [])), "format presets include 720")

    # 2. folders + save preference via me/settings
    fold = c.get("/api/ytdl/folders", headers=h).json()["items"]
    ok(any(f["rel"] == "downloads" for f in fold), "default downloads folder listed")
    c.post("/api/me/settings", headers=h, json={"dl_dest": "downloads"})
    ok(c.get("/api/me/settings", headers=h).json().get("dl_dest") == "downloads", "dl_dest persisted in user settings")

    # 3. probe
    pr = c.post("/api/ytdl/probe", headers=h, json={"url": URL}).json()
    ok(bool(pr.get("title")) and pr.get("id") == "dQw4w9WgXcQ", "probe: title/id")
    ok((pr.get("max_height") or 0) >= 1080, f"probe: max height >=1080 (got {pr.get('max_height')})")
    ok(pr.get("duration") == 213, "probe: duration")
    ok(str(pr.get("extractor")).lower().startswith("youtube"), "probe: extractor")

    # 4. validations
    ok(c.post("/api/ytdl", headers=h, json={"url": "nope"}).status_code == 400, "reject non-URL")
    ok(c.post("/api/ytdl", headers=h, json={"url": URL, "dest": "../x"}).status_code == 400, "reject path escape")
    mk = c.post("/api/ytdl/mkdir", headers=h, json={"rel": "downloads/_smoke子夾"}).json()
    ok(mk.get("ok"), "mkdir under downloads")
    ok(any(f["rel"] == "downloads/_smoke子夾" for f in c.get("/api/ytdl/folders", headers=h).json()["items"]),
       "new folder appears in folder list")
    ok(c.post("/api/ytdl/mkdir", headers=h, json={"rel": "videos/hack"}).status_code == 400, "mkdir outside downloads rejected")

    # 5. real download (720p, ~21MB)
    sub = c.post("/api/ytdl", headers=h, json={"url": URL, "dest": "downloads/_smoke子夾",
                                               "format": "720"}).json()
    ok(sub.get("task_id"), "submit accepted")
    tid = sub["task_id"]
    t = {}
    for _ in range(600):
        t = c.get(f"/api/task/{tid}", headers=h).json()
        if t.get("status") in ("done", "failed", "cancelled"):
            break
        time.sleep(0.5)
    ok(t.get("status") == "done", f"download finished ({t.get('status')} / {t.get('error')})")
    comp = t.get("computed") or {}
    files = comp.get("files") or []
    ok(bool(files) and Path(files[0]["path"]).is_file(), "file exists on disk")
    ok((comp.get("w") or 0) >= 720, f"probed width ({comp.get('w')}x{comp.get('h')})")
    ok(comp.get("h") == 720, "720 requested → 720 delivered")
    ok(abs((comp.get("duration") or 0) - 213) < 1.0, "duration preserved")
    ok(str(t.get("out_rel") or "").startswith("downloads/_smoke子夾/"), "out_rel points into dest folder")

    # 6. served over HTTP (static mount /downloads)
    rel = t["out_rel"]
    r = c.get("/" + "/".join(rel.split("/")), headers=h)
    ok(r.status_code == 200 and len(r.content) > 10000, "download file served at /downloads/...")

    # 7. MCP
    tl = c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 4, "method": "tools/list"}).json()
    names = [x["name"] for x in tl["result"]["tools"]]
    ok("kietela_download_url" in names, "MCP tool registered")
    ok(len(names) >= 26, f"MCP tool count >=26 (got {len(names)})")

    # cleanup
    import shutil
    shutil.rmtree(ROOT / "outputs" / "downloads" / "_smoke子夾", ignore_errors=True)
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
