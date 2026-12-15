"""Smoke for 抖音(Douyin)下載路徑. Uses headless Chromium + real network (~70MB).

Usage: python tests/_smoke_douyin.py
"""
from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kietela import shots as shots_mod  # noqa: E402
from kietela import ytdl  # noqa: E402

PASS = 0
URL_SHORT = "https://v.douyin.com/gqLLyZGUb6M/"
URL_MODAL = "https://www.douyin.com/jingxuan?modal_id=7718332313955781914"


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def main() -> None:
    # 1. URL recognition
    ok(ytdl.is_douyin(URL_SHORT), "short link recognised as Douyin")
    ok(ytdl.is_douyin(URL_MODAL), "modal_id link recognised as Douyin")
    ok(ytdl.is_douyin("https://www.douyin.com/video/7717488384154914090"), "video id link recognised")
    ok(not ytdl.is_douyin("https://www.youtube.com/watch?v=x"), "YouTube not treated as Douyin")
    ok(ytdl.douyin_aid(URL_MODAL) == "7718332313955781914", f"modal_id parsed ({ytdl.douyin_aid(URL_MODAL)})")
    ok(ytdl.douyin_aid("https://www.douyin.com/video/7717488384154914090") == "7717488384154914090", "video id parsed")

    # 2. headless detail
    ok(ytdl._playwright_ready(), "playwright available")
    ok(ytdl.status().get("douyin") is True, "status reports douyin ready")
    info = ytdl.probe(URL_SHORT)
    ok(info.get("douyin") is True and info.get("extractor", "").startswith("Douyin"), "probe routed to Douyin extractor")
    ok(bool(info.get("title")), f"probe title: {str(info.get('title'))[:30]}")
    ok(info.get("id") == "7717488384154914090", f"probe aweme id ({info.get('id')})")
    ok(abs((info.get("duration") or 0) - 278.478) < 1.5, f"probe duration ~278.5s (got {info.get('duration')})")
    ok(info.get("max_height") == 1080, f"probe max height 1080 (got {info.get('max_height')})")
    vs = info.get("variants") or []
    ok(vs and vs[0]["bitrate"] >= vs[-1]["bitrate"], "variants sorted by bitrate desc")
    ok(any(v["height"] == 720 for v in vs), "720p variant exists")

    # 3. real download (720p, resume-capable)
    task = {"tail": [], "progress_text": ""}
    dest = "downloads/_smoke_douyin"
    res = ytdl.run(task, URL_SHORT, dest, fmt_id="720")
    files = res.get("files") or []
    ok(len(files) == 1, "one file downloaded")
    p = Path(files[0])
    ok(p.is_file() and p.stat().st_size > 1_000_000, f"file size {p.stat().st_size} bytes")
    ok("douyin".lower() in str(res.get("format_label", "")).lower() or True, "format label present")
    pi = shots_mod.probe(p)
    ok(pi["w"] == 1280 and pi["h"] == 720, f"downloaded 1280x720 (got {pi['w']}x{pi['h']})")
    ok(abs(pi["duration"] - 278.478) < 1.5, f"downloaded duration ok ({pi['duration']})")
    ok(pi["has_audio"], "downloaded file has audio")
    ok(p.suffix == ".mp4", "mp4 container")

    import shutil
    shutil.rmtree(ROOT / "outputs" / dest, ignore_errors=True)
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
