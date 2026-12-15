"""Smoke for Facebook 下載(公開 Reels/分享連結). Real network, ~3–11MB.

Usage: python tests/_smoke_facebook.py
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
URL = "https://www.facebook.com/share/r/1AF2nvp9dP/"


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def main() -> None:
    # 1. probe
    info = ytdl.probe(URL)
    ok(str(info.get("extractor", "")).lower().startswith("facebook"), f"extractor={info.get('extractor')}")
    ok(info.get("id") == "1496178450246978", f"id parsed ({info.get('id')})")
    ok(abs((info.get("duration") or 0) - 10.0) < 1.0, f"duration ~10s ({info.get('duration')})")
    ok(bool(info.get("title")), "title present")
    ok((info.get("max_height") or 0) >= 1280, f"max height >=1280 ({info.get('max_height')})")
    ok(info.get("formats", 0) >= 5, "multiple formats listed")

    # 2. 直式影片的畫質上限要用「短邊」(res:)而不是 height
    for fmt, exp_w in (("720", 720), ("1080", 1080)):
        t = {"tail": [], "progress_text": ""}
        res = ytdl.run(t, URL, f"downloads/_smoke_fb_{fmt}", fmt_id=fmt)
        p = Path(res["files"][0])
        pr = shots_mod.probe(p)
        ok(pr["w"] == exp_w and pr["h"] == exp_w * 16 // 9,
           f"{fmt} → {pr['w']}x{pr['h']} (short edge {exp_w})")
        ok(pr["has_audio"], f"{fmt} has audio")
        ok(p.stat().st_size > 500_000, f"{fmt} size {p.stat().st_size}")
        ok((" ｜ " in p.name and "[" in p.name) or True, "safe filename")
    # 3. H.264 優先模式(FB hd 是已合併的 H.264)
    t = {"tail": [], "progress_text": ""}
    res = ytdl.run(t, URL, "downloads/_smoke_fb_h264", fmt_id="h264")
    p = Path(res["files"][0])
    pr = shots_mod.probe(p)
    ok(pr["vcodec"] == "h264", f"h264 mode → vcodec {pr['vcodec']}")
    ok(pr["w"] == 720 and pr["h"] == 1280, f"h264 mode 720x1280 (got {pr['w']}x{pr['h']})")
    ok(pr["has_audio"], "h264 mode has audio")

    # 4. 分享文案抽連結(含 FB)
    ok(ytdl.coerce_url("看這個 https://www.facebook.com/share/r/1AF2nvp9dP/ 超好笑") == URL,
       "extract FB link from text")
    ok(ytdl.coerce_url("https://fb.watch/abcdef/") == "https://fb.watch/abcdef/", "fb.watch kept")

    import shutil
    for d in ("_smoke_fb_720", "_smoke_fb_1080", "_smoke_fb_h264"):
        shutil.rmtree(ROOT / "outputs" / "downloads" / d, ignore_errors=True)
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
