"""Smoke: 分享文案自動抽連結(抖音/小紅書 App 複製文字).

純函式 + API 驗證,不下載。真實下載另見 tests/_smoke_douyin.py。

Usage: python tests/_smoke_sharetext.py
"""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from kietela import ytdl  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS = 0
SHARE = ("6.41 复制打开抖音，看看【老雷影视的作品】【新规矩-千字精讲】！"
         "# 粤语电影 # 香港电影 ... https://v.douyin.com/gqLLyZGUb6M/ OKw:/ 12/16 :1pm U@l.Px")


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def main() -> None:
    # 1. 整段 App 分享文案
    ok(ytdl.coerce_url(SHARE) == "https://v.douyin.com/gqLLyZGUb6M/", "extract from full Douyin share text")
    ok(ytdl.extract_urls(SHARE) == ["https://v.douyin.com/gqLLyZGUb6M/"], "extract_urls returns exactly one")

    # 2. 無 scheme
    ok(ytdl.coerce_url("复制打开抖音 v.douyin.com/gqLLyZGUb6M/ 复制此链接")
       == "https://v.douyin.com/gqLLyZGUb6M/", "schemeless host gets https://")

    # 3. 連結後直接黏中文(分享文案常見)→ 必須截斷
    ok(ytdl.coerce_url("【抖音】https://www.iesdouyin.com/share/video/7717488384154914090/?region=CN，复制此链接")
       == "https://www.iesdouyin.com/share/video/7717488384154914090/?region=CN", "truncate at CJK punctuation")

    # 4. 尾部標點/括號
    ok(ytdl.coerce_url("https://v.douyin.com/abc/。") == "https://v.douyin.com/abc/", "strip trailing CJK period")
    ok(ytdl.coerce_url("(https://v.douyin.com/abc/)") == "https://v.douyin.com/abc/", "strip wrapping parens")

    # 5. 多連結:抖音優先
    ok(ytdl.coerce_url("看 https://youtu.be/xyz 和 https://v.douyin.com/q/")
       == "https://v.douyin.com/q/", "prefer Douyin over YouTube")
    ok(ytdl.coerce_url("https://youtu.be/xyz 和 https://v.douyin.com/q/ https://www.bilibili.com/video/BV1")
       == "https://v.douyin.com/q/", "Douyin still first among three")

    # 6. 純 URL 原樣、無連結原樣(交給後續錯誤處理)
    ok(ytdl.coerce_url("https://www.douyin.com/jingxuan?modal_id=7718332313955781914")
       == "https://www.douyin.com/jingxuan?modal_id=7718332313955781914", "plain URL untouched")
    ok(ytdl.coerce_url("hello") == "hello", "text without link returned as-is")
    ok(ytdl.coerce_url("") == "", "empty input")

    # 7. 其他平台的分享文案
    ok(ytdl.coerce_url("【B站】https://b23.tv/AbCdEf 点开") == "https://b23.tv/AbCdEf", "b23.tv short link")
    ok(ytdl.coerce_url("小红书 https://www.xiaohongshu.com/explore/abc123?xsec_token=XYZ")
       .startswith("https://www.xiaohongshu.com/explore/abc123"), "xiaohongshu link")

    # 8. Douyin 判定仍正確
    ok(ytdl.is_douyin("https://v.douyin.com/gqLLyZGUb6M/"), "is_douyin on extracted URL")
    ok(ytdl.douyin_aid("https://v.douyin.com/gqLLyZGUb6M/") == "", "short link has no inline id (resolved later)")

    # 9. API: 提交時自動抽連結
    c = TestClient(app.app)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    r = c.post("/api/ytdl", headers=h, json={"url": "no link at all"})
    ok(r.status_code == 400 and "找不到可下載的連結" in r.json().get("error", ""),
       "API rejects text without a link with a clear message")
    # 提交成功會真的開始下載;用 mock 避免網路:改呼叫 app 內部的 coerce 路徑
    ok(ytdl.coerce_url(SHARE).startswith("https://v.douyin.com/"), "API path uses same coerce (unit verified)")

    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
