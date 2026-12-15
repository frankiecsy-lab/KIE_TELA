# -*- coding: utf-8 -*-
"""媒體下載器:YouTube / Bilibili / 其他 yt-dlp 支援的網站 → 指定資料夾。

設計:
- 首選 **Python 套件 yt_dlp**(同進程、progress hook 直接回報,不用解析 stderr);
  找不到時退回 **yt-dlp.exe** 子進程(progress 用模板行解析)。
- YouTube 2026 起需要 JS runtime 解 sig/n challenge:
  預設啟用 `--js-runtimes node`(本機有 Node 25)+ `--remote-components ejs:github`
  (yt-dlp 會自行下載 ejs 遠端元件;失敗時仍可用 360p 合併檔,只是高解析格式缺)。
- 合併固定 `mp4`;ffmpeg 用最新版(本機 Gyan 8.0)而非 PATH 上的 2013 舊版,
  解析順序:設定 ub_ffmpeg → Gyan 安裝路徑 → 其他 ffmpeg → PATH。
- 目標資料夾限制在 KIE_TELA 的 outputs/ 之下(防任意路徑寫入),可選:
  outputs/downloads、(各使用者媒體庫 media/<user>/下載)或既有 outputs 子目錄;
  前端「保存」= 記進 localStorage + 後端 /api/me/settings(dl_dir),跨裝置一致。
- 進度/速度/ETA 由 hook 寫進任務 progress_text;取消 = terminate 子進程(或 python 模式丟旗標)。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable, Optional

from .config import OUTPUT_DIR, get_config

# 下載根目錄(一律在 KIE_TELA/outputs 之下)
DL_ROOT = OUTPUT_DIR / "downloads"
DL_ROOT.mkdir(parents=True, exist_ok=True)

# 可選資料夾清單(前端下拉):相對 outputs/ 的路徑
DL_PRESETS = [
    ("downloads", "下載(downloads)"),
    ("videos", "影片庫(videos)"),
    ("uploads", "上傳(uploads)"),
    ("media", "媒體庫根"),
]

# Douyin(抖音)特別處理:yt-dlp 的 Douyin extractor 2026 起需要 Argus 簽名 Cookie,
# 直接抓不到;改用 **無頭 Chromium(Playwright)** 開頁面讓它自己完成 JS/Argus,
# 攔截 `aweme/v1/web/aweme/detail/` 回應取 play_addr,再直連 CDN 下載(CDN 本身不需 Cookie)。
DOUYIN_HOSTS = ("douyin.com", "iesdouyin.com", "v.douyin.com")
DOUYIN_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
             "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")


# 抖音/小紅書等 App 的「分享文案」是一整段文字,裡面夾著連結,例:
#   "6.41 复制打开抖音,看看【老雷影视的作品】… https://v.douyin.com/gqLLyZGUb6M/ OKw:/ 12/16 :1pm U@l.Px"
# 前端與後端都要能從整段文字自動抽出 URL(多個連結時取第一個可辨識站點的)。
_URL_RE = re.compile(r"https?://[^\s<>\"'「」【】]+", re.I)
_BARE_HOST_RE = re.compile(
    r"(?<![\w./-])((?:www\.|m\.|v\.|vm\.|vt\.|b23\.tv|bilibili\.com|douyin\.com|"
    r"iesdouyin\.com|youtube\.com|youtu\.be|xiaohongshu\.com|xhslink\.com|twitter\.com|x\.com|"
    r"instagram\.com|facebook\.com|fb\.watch|fb\.me|tiktok\.com|vimeo\.com|dailymotion\.com)[^\s<>\"'「」【】]*)",
    re.I)
_TRAIL = ".,;:!?、。，；!?)]}」』》>\"'"


_CJK_RE = re.compile(r"[⺀-鿿豈-﫿　-〿＀-￯]")


def _tidy_url(u: str) -> str:
    """去掉尾巴的中文標點/括號/句號,並補 schemeless 連結的 https://。

    分享文案常像「...?region=CN，复制此链接」→ 連結後面直接黏中文,
    所以遇到第一個中日韓字元就截斷(正常 URL 不會含這些字元)。
    """
    u = str(u or "").strip().strip("<>\"'「」【】")
    m = _CJK_RE.search(u)
    if m:
        u = u[:m.start()]
    while u and u[-1] in _TRAIL:
        u = u[:-1]
    if u and not re.match(r"^https?://", u, re.I):
        u = "https://" + u
    return u


def extract_urls(text: str) -> list[str]:
    """從整段分享文案抽出所有可下載連結(去重、保序)。"""
    t = str(text or "")
    found: list[str] = []
    for m in _URL_RE.finditer(t):
        u = _tidy_url(m.group(0))
        if u and u not in found:
            found.append(u)
    if not found:
        for m in _BARE_HOST_RE.finditer(t):
            u = _tidy_url(m.group(1))
            if u and u not in found:
                found.append(u)
    return found


def coerce_url(text: str) -> str:
    """輸入可能是純 URL、也可能是整段分享文案 → 回單一可下載 URL(抽不到時回原字串去空白)。"""
    t = str(text or "").strip()
    urls = extract_urls(t)
    if not urls:
        return t
    if len(urls) == 1:
        return urls[0]
    # 多個連結:按站點優先序(douyin 先),同站點取先出現的
    prefer = ("douyin.com", "iesdouyin.com", "bilibili.com", "b23.tv", "youtube.com",
              "youtu.be", "xiaohongshu.com", "xhslink.com", "tiktok.com",
              "facebook.com", "fb.watch", "fb.me", "instagram.com")
    for d in prefer:
        for u in urls:
            if d in u.lower():
                return u
    return urls[0]


def is_douyin(url: str) -> bool:
    host = re.sub(r"^https?://", "", str(url or "").strip().lower()).split("/")[0].split(":")[0]
    return any(host == h or host.endswith("." + h) for h in DOUYIN_HOSTS)


def douyin_aid(url: str) -> str:
    """從 /video/<id>、?modal_id=<id>、或短連結(v.douyin.com/xxx)取 aweme id。"""
    u = str(url or "")
    m = re.search(r"/video/(\d{8,})", u) or re.search(r"modal_id=(\d{8,})", u) or re.search(r"/note/(\d{8,})", u)
    return m.group(1) if m else ""


def _playwright_ready() -> bool:
    try:
        import playwright  # noqa: F401
        return True
    except Exception:
        return False


def douyin_detail(url: str, timeout_s: int = 90) -> dict[str, Any]:
    """無頭 Chromium 開 Douyin 頁 → 截取 aweme detail JSON。回 {"detail": {...}, "final_url": ...}。"""
    if not _playwright_ready():
        raise RuntimeError("需要 playwright(已安裝則略過):pip install playwright && playwright install chromium")
    from playwright.sync_api import sync_playwright
    captured: list[str] = []
    final_url = ""
    page_html = ""
    with sync_playwright() as pw:
        # 抖音會用 navigator.webdriver / CDP 特徵做 Argus 攔截:
        # 沒有這些開關時 detail 會直接 403。headless 也要關掉 AutomationControlled。
        browser = pw.chromium.launch(headless=True, args=[
            "--lang=zh-CN", "--mute-audio",
            "--disable-blink-features=AutomationControlled",
            "--disable-features=IsolateOrigins,site-per-process",
        ])
        ctx = browser.new_context(locale="zh-CN", user_agent=DOUYIN_UA,
                                  viewport={"width": 1400, "height": 900},
                                  extra_http_headers={"Accept-Language": "zh-CN,zh;q=0.9"})
        ctx.add_init_script(
            "Object.defineProperty(navigator,'webdriver',{get:()=>undefined});"
            "Object.defineProperty(navigator,'languages',{get:()=>['zh-CN','zh','en']});")
        page = ctx.new_page()

        def on_resp(resp: Any) -> None:
            if "aweme/v1/web/aweme/detail" not in resp.url:
                return
            try:
                if resp.status == 200:
                    captured.append(resp.text())
            except Exception:
                pass

        page.on("response", on_resp)
        last_err: Exception | None = None
        for attempt in range(4):          # 短連結偶發 ERR_CONNECTION_RESET → 重試
            try:
                page.goto(url, wait_until="domcontentloaded", timeout=timeout_s * 1000)
                last_err = None
                break
            except Exception as exc:
                last_err = exc
                time.sleep(2 + attempt * 2)
        if last_err is not None:
            try:
                browser.close()
            except Exception:
                pass
            raise RuntimeError(f"開啟抖音頁面失敗(網路重置,請重試): {str(last_err)[:160]}")
        final_url = page.url
        try:
            page_html = page.content()
        except Exception:
            page_html = ""
        # 等 detail 回應(最多 45s);同時處理「登入彈窗」:按 ESC;第一輪沒拿到就重新載入一次
        for _ in range(90):
            if any("aweme_detail" in t for t in captured):
                break
            try:
                page.keyboard.press("Escape")
            except Exception:
                pass
            page.wait_for_timeout(500)
        try:
            page_html = page.content() or page_html
        except Exception:
            pass
        browser.close()
    best = None
    for text in captured:
        try:
            j = json.loads(text)
        except Exception:
            continue
        if j.get("aweme_detail"):
            best = j["aweme_detail"]
            break
    if not best:
        # 保底:從頁面 HTML 找 play_addr(抖音有時把 detail 內嵌在 script 裡)
        try:
            html = page_html or ""
        except Exception:
            html = ""
        m = re.search(r'"play_addr"\s*:\s*\{.*?"url_list"\s*:\s*\[\s*"([^"]+)"', html, re.S)
        if m:
            return {"detail": {"aweme_id": douyin_aid(url),
                               "desc": "", "video": {"play_addr": {"url_list": [m.group(1).replace("\u0026", "&")]}}},
                    "final_url": url}
        raise RuntimeError("取不到抖音影片資訊(抖音驗證/登入攔截;稍後重試,或改用分享頁短連結 v.douyin.com/xxx)")
    return {"detail": best, "final_url": final_url}


def douyin_info(url: str) -> dict[str, Any]:
    """抖音 → 與 ytdl.probe 相同介面(mp4 直鏈清單另放在 variants)。"""
    data = douyin_detail(url)
    det = data["detail"]
    video = det.get("video") or {}
    variants: list[dict[str, Any]] = []
    seen: set[str] = set()

    def add_v(u: str, br: Any, label: str, w: Any = None, h: Any = None) -> None:
        if not u or u in seen:
            return
        seen.add(u)
        try:
            br = int(br or 0)
        except Exception:
            br = 0
        variants.append({"url": u, "bitrate": br, "label": label,
                         "height": int(h or 0), "width": int(w or 0)})

    play = video.get("play_addr") or {}
    for u in (play.get("url_list") or []):
        add_v(u, play.get("bit_rate") or 0, "default",
              play.get("width"), play.get("height"))
    for br in (video.get("bit_rate") or []):
        pa = br.get("play_addr") or {}
        for u in (pa.get("url_list") or []):
            add_v(u, br.get("bit_rate"), str(br.get("gear_name") or "gear"),
                  pa.get("width"), pa.get("height"))
    variants.sort(key=lambda v: (v["bitrate"], v["height"]), reverse=True)
    if not variants:
        raise RuntimeError("抖音回應沒有可下載的 mp4 直鏈")
    dur_ms = video.get("duration") or 0
    return {
        "ok": True, "id": str(det.get("aweme_id") or douyin_aid(url)),
        "title": (det.get("desc") or "").strip(),
        "duration": round(float(dur_ms) / 1000.0, 3) if dur_ms else None,
        "uploader": ((det.get("author") or {}).get("nickname") or ""),
        "extractor": "Douyin(web detail)", "max_height": max(v["height"] for v in variants),
        "formats": len(variants), "thumbnail": "",
        "webpage_url": data.get("final_url") or url, "douyin": True,
        "variants": variants,
    }


def _download_direct(task: dict[str, Any], url: str, dest: Path, name: str,
                     referer: str = "https://www.douyin.com/") -> list[str]:
    """CDN 直鏈下載(requests,分段寫檔,回呼進度);支援取消。"""
    import requests
    hdr = {"User-Agent": DOUYIN_UA, "Referer": referer, "Accept-Encoding": "identity"}
    target = dest / name
    tmp = target.with_suffix(target.suffix + ".part")
    # CDN 會斷流(台灣/香港線斷在 8MB 左右)→ Range 續傳最多 12 次
    last_err: Exception | None = None
    for attempt in range(1, 13):
        got = tmp.stat().st_size if tmp.is_file() else 0
        h = dict(hdr)
        if got:
            h["Range"] = f"bytes={got}-"
        try:
            with requests.get(url, headers=h, stream=True, timeout=60) as r:
                if got and r.status_code == 416:      # 已下完
                    break
                r.raise_for_status()
                total = int(r.headers.get("content-length") or 0) + got
                t0 = time.time()
                base = got
                with tmp.open("ab") as fh:
                    for chunk in r.iter_content(1 << 18):
                        if task.get("_cancel"):
                            raise RuntimeError("使用者取消")
                        if not chunk:
                            continue
                        fh.write(chunk)
                        got += len(chunk)
                        el = max(0.001, time.time() - t0)
                        pct = (got * 100.0 / total) if total else None
                        spd = (got - base) / el
                        task["progress_text"] = (f"下載 {pct:.1f}% · {_calc_size(spd)}/s"
                                                 f" ({_calc_size(got)}/{_calc_size(total)})"
                                                 + (f" · 續傳 {attempt}" if attempt > 1 else "")
                                                 if pct is not None else f"下載 {_calc_size(got)} · {_calc_size(spd)}/s")
                        task["progress"] = {"percent": pct, "speed": _calc_size(spd),
                                            "downloaded": got, "total": total}
            if total and got >= total:
                break
            if not total:
                break
        except requests.RequestException as exc:
            last_err = exc
            task["progress_text"] = f"連線中斷,續傳中…(第 {attempt} 次)"
            time.sleep(1.0)
            continue
    sz = tmp.stat().st_size if tmp.is_file() else 0
    if not sz:
        raise RuntimeError(f"下載失敗: {last_err or '無資料'}")
    if target.exists():
        target.unlink()
    tmp.replace(target)
    return [str(target)]


FORMAT_PRESETS: dict[str, dict[str, str]] = {
    "best": {"label": "最佳畫質(原始)", "fmt": "bv*+ba/b", "note": "自動選最高畫質+最佳音軌,合併 mp4"},
    # 用 -S res:N 而不是 [height<=N]:直式影片(FB Reels/抖音)的 height 是長邊,
    # [height<=720] 會挑到 405x720 這種寬度很小的檔;res:720 取「短邊=720」(720x1280)。
    "1080": {"label": "1080p 上限", "fmt": "bv*+ba/b", "sort": "res:1080",
             "note": "短邊上限 1080(直式影片=1080x1920);多數網站可合併"},
    "720": {"label": "720p 上限", "fmt": "bv*+ba/b", "sort": "res:720",
            "note": "短邊上限 720(直式影片=720x1280);更小更快,適合試片/轉文字"},
    "audio": {"label": "只存音軌(m4a)", "fmt": "ba/b", "note": "PP：= 不影響影片;存 .m4a"},
    "mp4_single": {"label": "單檔 mp4(兼容最高)", "fmt": "b[ext=mp4]/b", "note": "不需合併,老站點最穩"},
    # FB 的 hd/sd 是「已合併的 H.264」直檔(vcodec 欄位是 None,靠 [vcodec^=avc1] 篩不到),
    # 所以用 hd 優先;其他站點沒有 hd 時才退回一般最佳檔。
    "h264": {"label": "H.264 優先(兼容最好)", "fmt": "hd/bv*[vcodec^=avc1]+ba/b",
             "note": "FB/IG 常給 AV1;這個優先 Facebook hd(H.264)或 avc1 串流"},
}


def _calc_size(n: float) -> str:
    v = float(n or 0)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if abs(v) < 1024 or u == "TB":
            return f"{v:.0f}{u}" if u == "B" else f"{v:.1f}{u}"
        v /= 1024
    return f"{v:.1f}TB"


def find_ffmpeg_dir() -> Optional[str]:
    """找能合併 mp4 的新版 ffmpeg 目錄(優先 Gyan 8.0,避免 PATH 的 2013 舊版)。"""
    cfg = get_config()
    cands: list[str] = []
    ub = str(cfg.get("ub_ffmpeg") or "").strip() or str(cfg.get("ffmpeg_path") or "").strip()
    if ub:
        p = Path(ub)
        cands.append(str(p.parent if p.is_file() else p))
    # 已知的 WinGet Gyan 安裝
    for base in (Path(os.path.expandvars(r"%LOCALAPPDATA%\Microsoft\WinGet\Packages")),
                 Path(r"C:\Program Files")):
        if base.is_dir():
            for g in base.glob("Gyan.FFmpeg*"):
                for sub in g.glob("ffmpeg-*full_build-shared"):
                    cands.append(str(sub / "bin"))
                    cands.append(str(sub))
                for sub in g.glob("ffmpeg-*full_build"):
                    cands.append(str(sub / "bin"))
    # PATH
    for d in os.environ.get("PATH", "").split(os.pathsep):
        if "ffmpeg" in d.lower():
            cands.append(d)
    for d in cands:
        exe = Path(d) / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        if exe.is_file():
            return d
    return None


def _pick_runner() -> tuple[str, Any]:
    """→ ("python" , yt_dlp module) | ("exe", 路徑) | ("none", None)。"""
    try:
        import yt_dlp  # type: ignore
        return "python", yt_dlp
    except Exception:
        pass
    exe = shutil.which("yt-dlp") or shutil.which("yt-dlp.exe")
    if exe:
        return "exe", exe
    return "none", None


def _version() -> str:
    mode, mod = _pick_runner()
    try:
        if mode == "python":
            return getattr(mod.version, "__version__", "")
        if mode == "exe":
            out = subprocess.run([mod, "--version"], capture_output=True, text=True, timeout=20)
            return (out.stdout or "").strip()
    except Exception:
        pass
    return ""


def status() -> dict[str, Any]:
    mode, mod = _pick_runner()
    return {"mode": mode, "ok": mode != "none", "version": _version(),
            "douyin": _playwright_ready(),
            "ffmpeg_dir": find_ffmpeg_dir(), "root": str(DL_ROOT),
            "presets": [{"id": i, "label": l, "abs": str(_safe_dir(i))} for i, l in DL_PRESETS],
            "formats": [{"id": k, **v} for k, v in FORMAT_PRESETS.items()],
            "js_runtime": _js_runtime(),
            "remote_components": True}


def _js_runtime() -> str:
    """yt-dlp 2026 的 YouTube sig/n challenge 需要 JS runtime;有 node 用 node。"""
    cfg = get_config()
    v = str(cfg.get("ub_js_runtime") or "").strip()
    if v:
        return v
    if shutil.which("node"):
        return "node"
    if shutil.which("deno"):
        return "deno"
    return ""


def _safe_dir(rel: str) -> Path:
    """目標資料夾(一定要在 outputs/ 之下)。rel 可為 downloads / media/<user>/下載 / 空。"""
    rel = str(rel or "").replace("\\", "/").strip("/") or "downloads"
    if ".." in rel or rel.startswith("/"):
        raise ValueError("路徑不合法")
    d = (OUTPUT_DIR / rel).resolve()
    if d != OUTPUT_DIR.resolve() and OUTPUT_DIR.resolve() not in d.parents:
        raise ValueError("路徑越界")
    return d


def list_folders(user: str = "") -> dict[str, Any]:
    """資料夾清單:DL_PRESETS + outputs/ 一層子目錄 + 使用者媒體庫(media/<user>/)。"""
    out: list[dict[str, Any]] = [{"rel": i, "label": l, "abs": str(DL_ROOT.parent / i)} for i, l in DL_PRESETS]
    # downloads/ 下自訂子資料夾(下拉可直接選)
    try:
        for d in sorted(DL_ROOT.iterdir()):
            if d.is_dir() and not d.name.startswith("."):
                rel = f"downloads/{d.name}"
                out.append({"rel": rel, "label": f"下載 › {d.name}", "abs": str(d)})
    except Exception:
        pass
    try:
        from . import library
        ur = library._media_root(user)
        cands = [(f"media/{ur.name}", f"媒體庫({ur.name})")]
        for d in sorted(ur.iterdir()):
            if d.is_dir() and not d.name.startswith("."):
                cands.append((f"media/{ur.name}/{d.name}", f"媒體庫 › {d.name}"))
    except Exception:
        pass
    for rel, label in cands:
        if not any(x["rel"] == rel for x in out):
            out.append({"rel": rel, "label": label, "abs": str(_safe_dir(rel))})
    return {"items": out, "root": str(DL_ROOT)}


def probe(url: str, js_runtime: str = "") -> dict[str, Any]:
    """yt-dlp 解析(不佔 CPU/GPU、不下載):回 title/duration/uploader/最高畫質。"""
    url = coerce_url(url)
    if not url:
        raise ValueError("請輸入 URL")
    if is_douyin(url):
        return douyin_info(url)
    mode, mod = _pick_runner()
    if mode == "none":
        raise RuntimeError("未安裝 yt-dlp(pip install yt-dlp)")
    js = js_runtime or _js_runtime()
    if mode == "python":
        opts: dict[str, Any] = {"quiet": True, "no_warnings": True, "skip_download": True,
                                "noplaylist": True, "socket_timeout": 30}
        if js:
            opts["js_runtimes"] = {js: {}}
        try:
            opts["remote_components"] = ["ejs:github"]
            with mod.YoutubeDL(opts) as ydl:
                info = ydl.extract_info(url, download=False)
        except Exception as exc:
            raise RuntimeError(str(exc)[:300])
    else:
        cmd = [mod, "-J", "--no-playlist", "--skip-download"]
        if js:
            cmd += ["--js-runtimes", js, "--remote-components", "ejs:github"]
        cmd.append(url)
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
        if r.returncode != 0 or not (r.stdout or "").strip():
            raise RuntimeError((r.stderr or "解析失敗")[-300:])
        info = json.loads(r.stdout)
    fmts = info.get("formats") or []
    vids = [f for f in fmts if f.get("vcodec") not in (None, "none")]
    best = max((f.get("height") or 0) for f in vids) if vids else 0
    return {"ok": True, "id": info.get("id"), "title": info.get("title"),
            "duration": info.get("duration"), "uploader": info.get("uploader"),
            "extractor": info.get("extractor_key") or info.get("extractor"),
            "max_height": best, "formats": len(fmts),
            "thumbnail": info.get("thumbnail") or "",
            "webpage_url": info.get("webpage_url") or url}


# ---------------------------------------------------------------------------
# 下載(任務 runner 專用:同步阻塞、回呼進度)
# ---------------------------------------------------------------------------
def _progress_hook(task: dict[str, Any]) -> Callable[[dict[str, Any]], None]:
    def hook(d: dict[str, Any]) -> None:
        if task.get("_cancel"):
            raise RuntimeError("使用者取消")
        st = str(d.get("status") or "")
        if st == "downloading":
            raw = d.get("_percent_str") or d.get("percent")
            try:
                p = float(str(raw).replace("%", "").strip())
            except Exception:
                p = None
            spd = d.get("_speed_str") or (f"{d.get('speed') / 1e6:.1f}MB/s" if d.get("speed") else "")
            eta = d.get("_eta_str") or ""
            got = d.get("downloaded_bytes") or 0
            tot = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            pct_txt = (f"{p:.1f}%" if p is not None else "")
            task["progress_text"] = (f"下載 {pct_txt}"
                                     f"{(' · ' + spd) if spd else ''}{(' · ETA ' + eta) if eta else ''}"
                                     f" ({_calc_size(got)}/{_calc_size(tot)})")
            task["progress"] = {"percent": p, "speed": spd, "eta": eta,
                                "downloaded": got, "total": tot}
        elif st == "finished":
            task["progress_text"] = f"已下載 {_calc_size(d.get('downloaded_bytes') or 0)} · 合併中…"
        elif st == "postprocessing":
            task["progress_text"] = "後處理/合併中…"
    return hook


class _Logger:
    """yt_dlp logger → 任務 log(錯誤會出現在 tail,方便佇列頁排查)。"""

    def __init__(self, sink: Callable[[str], None]) -> None:
        self.sink = sink

    def debug(self, msg: Any) -> None:
        m = str(msg)
        if m.startswith("[debug]"):
            return
        self.sink(m)

    warning = debug

    def error(self, msg: Any) -> None:
        self.sink("ERR " + str(msg))


def _file_sizes(files: list[str]) -> list[dict[str, Any]]:
    out = []
    for f in files:
        try:
            out.append({"name": Path(f).name, "path": f, "mb": round(Path(f).stat().st_size / 1e6, 2)})
        except Exception:
            pass
    return out


def run(task: dict[str, Any], url: str, dest_rel: str, fmt_id: str = "best",
        playlist: bool = False, subtitle: bool = False,
        cookie_file: str = "", proxy: str = "", js_runtime: str = "") -> dict[str, Any]:
    """在任務 runner 內同步執行(阻塞);完成回 {files:[abs...], title, ...}。

    任務 dict 需有 tail(deque) + progress_text;取消:task["_cancel"]=True。
    """
    url = coerce_url(url)
    if not url:
        raise RuntimeError("URL 為空")
    dest0 = _safe_dir(dest_rel)
    dest0.mkdir(parents=True, exist_ok=True)
    if is_douyin(url):
        info = douyin_info(url)
        task["progress_text"] = "取得抖音直鏈,開始下載…"
        variants = info.get("variants") or []
        if fmt_id == "audio":
            raise RuntimeError("抖音直鏈只有 mp4;請選影片畫質")
        if fmt_id in ("720", "1080"):
            cap = 720 if fmt_id == "720" else 1080
            pool = [v for v in variants if v["height"] and v["height"] <= cap] or variants
        else:
            pool = variants
        best = pool[0]
        safe_title = re.sub(r'[\\/:*?"<>|\r\n]+', "_", (info.get("title") or "douyin").strip())[:100] or "douyin"
        name = f"{safe_title} [{info.get('id') or 'douyin'}].mp4"
        files = _download_direct(task, best["url"], dest0, name,
                                 referer=info.get("webpage_url") or "https://www.douyin.com/")
        task["progress_text"] = "下載完成"
        return {"files": files, "dest": str(dest0), "dest_rel": dest_rel, "title": info.get("title") or "",
                "count": len(files), "sizes": _file_sizes(files),
                "format": fmt_id, "format_label": f"{best.get('height') or '?'}p"}
    mode, mod = _pick_runner()
    if mode == "none":
        raise RuntimeError("未安裝 yt-dlp,請執行 pip install yt-dlp 後重試")
    dest = _safe_dir(dest_rel)
    dest.mkdir(parents=True, exist_ok=True)
    cfg = get_config()
    f = FORMAT_PRESETS.get(fmt_id) or FORMAT_PRESETS["best"]
    fdir = find_ffmpeg_dir()
    js = js_runtime or _js_runtime()
    log = task.setdefault("tail", [])

    def logln(s: str) -> None:
        log.append(str(s)[:400])

    out_tmpl = str(dest / "%(title).120B [%(id)s].%(ext)s")
    base: dict[str, Any] = {
        "noplaylist": not playlist,
        "outtmpl": out_tmpl,
        "restrictfilenames": False,
    }
    if fdir:
        base["ffmpeg_location"] = fdir
    if cookie_file:
        if Path(cookie_file).is_file():
            if mode == "python":
                base["cookiefile"] = cookie_file
            else:
                pass
    if proxy:
        base["proxy"] = proxy

    if mode == "python":
        opts = {**base, "quiet": True, "no_warnings": True, "skip_download": False,
                "format": f["fmt"], "merge_output_format": "mp4",
                **({"format_sort": [f["sort"]]} if f.get("sort") else {}),
                "progress_hooks": [_progress_hook(task)],
                "logger": _Logger(logln),
                "outtmpl": out_tmpl,
                "overwrites": False,
                "continuedl": True,
                "retries": 3, "fragment_retries": 3, "socket_timeout": 40}
        if js:
            opts["js_runtimes"] = {js: {}}
            opts["remote_components"] = ["ejs:github"]
        if fmt_id == "audio":
            opts["postprocessors"] = [{"key": "FFmpegExtractAudio", "preferredcodec": "m4a"}]
        if subtitle:
            opts["writesubtitles"] = True
            opts["writeautomaticsub"] = True
            opts["subtitleslangs"] = ["zh-Hans", "zh-Hant", "zh", "en"]
            opts["embedsubtitles"] = False
        if cookie_file and Path(cookie_file).is_file():
            opts["cookiefile"] = cookie_file
        with mod.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(url, download=True)
        files: list[str] = []
        for entry in (info.get("entries") or [info]):
            if not entry:
                continue
            fp = entry.get("requested_downloads") or []
            for d in fp:
                p = d.get("filepath") or d.get("filename")
                if p and Path(p).is_file():
                    files.append(str(Path(p)))
            p0 = entry.get("filepath")
            if p0 and Path(p0).is_file() and str(p0) not in files:
                files.append(str(p0))
    else:
        cmd = [mod, "--newline", "--no-playlist" if not playlist else "--yes-playlist",
               "--progress-template",
               "download:DL %(progress._percent_str)s|%(progress._speed_str)s|%(progress._eta_str)s",
               "-f", f["fmt"], "--merge-output-format", "mp4",
               *(["-S", f["sort"]] if f.get("sort") else []),
               "-o", out_tmpl, "--retries", "3", "--fragment-retries", "3"]
        if fdir:
            cmd += ["--ffmpeg-location", fdir]
        if js:
            cmd += ["--js-runtimes", js, "--remote-components", "ejs:github"]
        if subtitle:
            cmd += ["--write-subs", "--write-auto-subs", "--sub-langs", "zh-Hans,zh-Hant,zh,en"]
        if cookie_file and Path(cookie_file).is_file():
            cmd += ["--cookies", cookie_file]
        if proxy:
            cmd += ["--proxy", proxy]
        cmd.append(url)
        logln("$ " + " ".join(cmd))
        try:
            proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as exc:
            raise RuntimeError(f"啟動 yt-dlp 失敗: {exc}")
        last = ""
        for line_b in iter(proc.stdout.readline, b""):
            if task.get("_cancel"):
                proc.terminate()
                raise RuntimeError("使用者取消")
            line = line_b.decode("utf-8", "replace").rstrip()
            if not line:
                continue
            last = line
            m = re.search(r"DL\s*(\d+(?:\.\d+)?%)?\|([^|]*)\|([^|]*)", line)
            if m:
                task["progress_text"] = f"下載 {m.group(1) or ''} {('· ' + m.group(2).strip()) if m.group(2).strip() else ''}"
            elif "[Merger]" in line or "Destination" in line or "[ExtractAudio]" in line:
                logln(line)
                task["progress_text"] = line[:120]
            else:
                logln(line)
        rc = proc.wait()
        if rc != 0:
            err = "\n".join([x for x in log if "ERROR" in x or "error" in x][-3:]) or last
            raise RuntimeError(f"yt-dlp 結束 rc={rc}: {err}"[:400])
        files = []
        # 由 -o 模板推檔案:列出 dest 內今日新增檔(簡單可靠)
        now = time.time()
        for p in dest.iterdir():
            if p.is_file() and now - p.stat().st_mtime < 12 * 3600 and p.suffix.lower() in (
                    ".mp4", ".mkv", ".webm", ".mov", ".m4a", ".opus", ".mp3", ".wav"):
                files.append(str(p))
        files = sorted(files, key=lambda x: Path(x).stat().st_mtime, reverse=True)[:20]
    # 過濾掉 .part / .ytdl 暫存
    files = [p for p in files if not p.endswith((".part", ".ytdl", ".temp"))]
    title = ""
    if mode == "python":
        title = str(info.get("title") or "")
    return {"files": files, "dest": str(dest), "dest_rel": dest_rel, "title": title,
            "count": len(files), "sizes": _file_sizes(files),
            "format": fmt_id, "format_label": f.get("label")}


def _new_ffprobe() -> str:
    """優先使用新版 ffprobe(老 2013 版對 yt-dlp 產出的 4K/AV1/H.264-hi 檔常報 Operation not permitted)。"""
    d = find_ffmpeg_dir()
    if d:
        p = Path(d) / ("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if p.is_file():
            return str(p)
    return "ffprobe"


def clip_info(task: dict[str, Any], files: list[str]) -> dict[str, Any]:
    """完成後探測主檔資訊給任務顯示(ffprobe,不佔 GPU)。"""
    r: dict[str, Any] = {}
    exe = _new_ffprobe()
    for f in files:
        try:
            out = subprocess.run([exe, "-v", "error", "-select_streams", "v:0",
                                  "-show_entries", "stream=width,height:format=duration",
                                  "-of", "json", str(f)], capture_output=True, timeout=30,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            j = json.loads((out.stdout or b"").decode("utf-8", "replace") or "{}")
            st = (j.get("streams") or [{}])[0]
            r.update({"w": int(st.get("width") or 0) or None, "h": int(st.get("height") or 0) or None,
                      "duration": round(float((j.get("format") or {}).get("duration") or 0), 2) or None})
            if r.get("w"):
                break
        except Exception:
            pass
    return r
