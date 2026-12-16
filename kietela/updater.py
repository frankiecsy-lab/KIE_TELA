# -*- coding: utf-8 -*-
"""更新檢查(系統設置 › 更新):GitHub latest release / tags,純 stdlib、無 GPU。

兩個目標:app = KIETELA WEBUI 本身,engine = tela 引擎。
URL 可自訂(預設見 config.DEFAULT_CONFIG),解析出 owner/repo 後走
https://api.github.com/repos/<owner>/<repo>/releases/latest;
無 Releases 時退回 /tags。引擎當前版本用 `tela --version`(同步、不佔 GPU)。
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import threading
import urllib.error
import urllib.request
import zipfile
from pathlib import Path
from typing import Any, Optional

from . import engine
from .config import APP_VERSION, CACHE_DIR, app_version_live, get_config, update_config

GH_HEADERS = {"User-Agent": "KIETELA-WebUI", "Accept": "application/vnd.github+json"}


def parse_repo(url: str) -> tuple[Optional[str], Optional[str]]:
    """從 GitHub 網頁 URL(或 git URL)解析 owner/repo;失敗回 (None, None)。"""
    m = re.search(r"github\.com[/:]([^/\s]+)/([^/\s#?]+?)(?:\.git)?(?:[/#?].*)?$",
                  str(url or "").strip())
    return (m.group(1), m.group(2)) if m else (None, None)


def _gh(api: str) -> Any:
    req = urllib.request.Request("https://api.github.com" + api, headers=GH_HEADERS)
    with urllib.request.urlopen(req, timeout=15) as f:
        return json.loads(f.read().decode("utf-8", "replace"))


def _ver_key(s: str) -> list[int]:
    return [int(x) for x in re.findall(r"\d+", str(s or ""))[:4]] or [0]


def is_newer(candidate: str, current: str) -> bool:
    """candidate(tag)是否比 current 新;兩者皆解析為數字段比較。"""
    if not current:
        return bool(candidate)
    ka, kb = _ver_key(candidate), _ver_key(current)
    n = max(len(ka), len(kb))
    ka += [0] * (n - len(ka))
    kb += [0] * (n - len(kb))
    return ka > kb


def engine_version() -> tuple[str, str]:
    """(版本字串, --version 原始輸出前 200 字);引擎不存在時 ("", 提示)。"""
    raw = engine.run_engine_cmd(["--version"], timeout=60) or ""
    m = re.search(r"(\d+\.\d+(?:\.\d+)?)", raw)
    return (m.group(1) if m else ""), raw.strip()[:200]


def check(target: str, url: str = "") -> dict[str, Any]:
    cfg = get_config()
    target = "app" if target == "app" else "engine"
    url = str(url or "").strip() or str(cfg.get("update_app_url" if target == "app"
                                                else "update_engine_url") or "")
    owner, repo = parse_repo(url)
    if not owner:
        return {"error": "無法從 URL 解析 GitHub 倉庫(例:https://github.com/owner/repo)"}
    cur = app_version_live() if target == "app" else engine_version()[0]
    rel: Optional[dict[str, Any]] = None
    try:
        rel = _gh(f"/repos/{owner}/{repo}/releases/latest")
        if not isinstance(rel, dict):
            rel = None
    except urllib.error.HTTPError as exc:
        if exc.code not in (404, 451):
            return {"error": f"GitHub API {exc.code}(倉庫不存在或私有?)"}
    except Exception as exc:  # 離線 / 逾時 / 代理
        return {"error": f"無法連線 GitHub:{exc}"}
    if rel and rel.get("tag_name"):
        tag = str(rel.get("tag_name"))
        return {"ok": True, "source": "release", "repo": f"{owner}/{repo}", "page": url,
                "current": cur, "latest": tag, "has_update": is_newer(tag, cur),
                "name": str(rel.get("name") or tag), "prerelease": bool(rel.get("prerelease")),
                "published": str(rel.get("published_at") or "")[:10],
                "url": str(rel.get("html_url") or url),
                "notes": str(rel.get("body") or "")[:4000]}
    try:  # 無 Releases → 退回 tags
        tags = _gh(f"/repos/{owner}/{repo}/tags?per_page=5")
        if isinstance(tags, list) and tags:
            tag = str(tags[0].get("name") or "")
            return {"ok": True, "source": "tag", "repo": f"{owner}/{repo}", "page": url,
                    "current": cur, "latest": tag, "has_update": is_newer(tag, cur),
                    "name": tag, "prerelease": False, "published": "",
                    "url": url.rstrip("/") + "/tags", "notes": ""}
    except Exception:
        pass
    return {"error": "找不到 Releases/Tags(倉庫可能私有,或尚未發布版本)"}


# ---------------------------------------------------------------------------
# 引擎直接更新:下載 Windows zip → SHA256 校驗 → 解壓到現引擎同級目錄 → 切 engine_path
# ---------------------------------------------------------------------------
_STATE_LOCK = threading.Lock()
STATE: dict[str, Any] = {"state": "idle", "pct": 0, "msg": "", "version": "", "new_path": ""}


def _set_state(**kw: Any) -> None:
    with _STATE_LOCK:
        STATE.update(kw)


def engine_status() -> dict[str, Any]:
    with _STATE_LOCK:
        return dict(STATE)


def pick_asset(release: dict[str, Any], engine_path: str) -> Optional[dict[str, Any]]:
    """依現引擎變體(cu134/cu128/純版)選對應 windows zip 資產。"""
    ep = str(engine_path or "").lower()
    variant = "cu134" if "cu134" in ep else ("cu128" if "cu128" in ep else "")
    assets = [a for a in (release.get("assets") or [])
              if str(a.get("name") or "").lower().startswith("tela-windows-x86_64")
              and str(a.get("name") or "").lower().endswith(".zip")]
    if not assets:
        return None
    if variant:
        for a in assets:
            if variant in str(a.get("name")).lower():
                return a
    for a in assets:  # 退回通用版
        if str(a.get("name")).lower() == "tela-windows-x86_64.zip":
            return a
    return assets[0]


def _download(url: str, dest: Path, total_hint: int = 0) -> str:
    """串流下載並回 SHA256;進度寫入 STATE。"""
    req = urllib.request.Request(url, headers={"User-Agent": GH_HEADERS["User-Agent"]})
    h = hashlib.sha256()
    got = 0
    with urllib.request.urlopen(req, timeout=120) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0) or total_hint
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
            h.update(chunk)
            got += len(chunk)
            if total:
                _set_state(pct=min(99, int(got * 100 / total)),
                           msg=f"下載中 {got // 1048576} / {total // 1048576} MB")
    return h.hexdigest()


def _do_engine_update(owner: str, repo: str, tag: str, asset: dict[str, Any]) -> None:
    try:
        cfg = get_config()
        name = str(asset["name"])
        upd_dir = CACHE_DIR / "update"
        upd_dir.mkdir(parents=True, exist_ok=True)
        zip_path = upd_dir / name
        _set_state(state="downloading", pct=0, msg=f"下載 {name}…")
        digest = _download(str(asset.get("browser_download_url") or ""), zip_path,
                           int(asset.get("size") or 0))
        _set_state(state="verifying", pct=99, msg="校驗 SHA256…")
        try:  # SHA256SUMS.txt(同 Release 下載區;取不到則跳過校驗)
            sums_req = urllib.request.Request(
                f"https://github.com/{owner}/{repo}/releases/download/{tag}/SHA256SUMS.txt",
                headers={"User-Agent": GH_HEADERS["User-Agent"]})
            sums = urllib.request.urlopen(sums_req, timeout=30).read().decode("utf-8", "replace")
            want = ""
            for line in sums.splitlines():
                parts = line.split()
                if len(parts) >= 2 and parts[1].strip("*").split("/")[-1] == name:
                    want = parts[0].lower()
                    break
            if want and want != digest:
                raise RuntimeError("SHA256 校驗不符(下載可能損壞),已中止")
        except RuntimeError:
            raise
        except Exception:
            pass
        _set_state(state="extracting", pct=100, msg="解壓安裝中…")
        ep = str(cfg.get("engine_path") or "")
        # ep = <base>/<dist>/bin/tela.exe → base = 引擎發行版目錄的父目錄
        base = Path(ep).resolve().parents[2] if ep else (Path.cwd() / "engines")
        base.mkdir(parents=True, exist_ok=True)
        dist_name = name[:-4]  # 去 .zip(即 telа-windows-x86_64[-cuXXX])
        target = base / f"{dist_name}-{tag.lstrip('v')}"
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        tmp = base / f".{dist_name}-{tag.lstrip('v')}.tmp"
        if tmp.exists():
            shutil.rmtree(tmp, ignore_errors=True)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(tmp)
        src = tmp
        if not (src / "bin" / "tela.exe").is_file():  # zip 內可能多一層資料夾
            for cand in src.iterdir():
                if cand.is_dir() and (cand / "bin" / "tela.exe").is_file():
                    src = cand
                    break
        if not (src / "bin" / "tela.exe").is_file():
            raise RuntimeError("解壓後找不到 bin/tela.exe,已中止(engine_path 未動)")
        shutil.move(str(src), str(target))
        shutil.rmtree(tmp, ignore_errors=True)
        zip_path.unlink(missing_ok=True)
        new_exe = target / "bin" / "tela.exe"
        update_config({"engine_path": str(new_exe)})
        _set_state(state="done", pct=100, version=tag, new_path=str(new_exe),
                   msg=f"已安裝 {tag} → engine_path 已切換(舊版保留在原目錄,可回滾)")
    except Exception as exc:
        _set_state(state="error", msg=str(exc))


def start_engine_update(url: str = "") -> dict[str, Any]:
    from .jobs import QUEUE  # 延後 import 避免循環
    cfg = get_config()
    with _STATE_LOCK:
        if STATE.get("state") in ("downloading", "verifying", "extracting"):
            return {"error": "已有引擎更新在進行中,請等待完成"}
    try:
        if int((QUEUE.counts() or {}).get("running") or 0) > 0:
            return {"error": "佇列有任務執行中(引擎占用),請完成後再更新"}
    except Exception:
        pass
    url = str(url or "").strip() or str(cfg.get("update_engine_url") or "")
    owner, repo = parse_repo(url)
    if not owner:
        return {"error": "無法從 URL 解析 GitHub 倉庫(例:https://github.com/owner/repo)"}
    try:
        rel = _gh(f"/repos/{owner}/{repo}/releases/latest")
    except Exception as exc:
        return {"error": f"無法取得最新 Release:{exc}"}
    tag = str((rel or {}).get("tag_name") or "")
    if not tag:
        return {"error": "該 Release 沒有版本標籤"}
    asset = pick_asset(rel, str(cfg.get("engine_path") or ""))
    if not asset:
        return {"error": "該 Release 沒有 Windows zip 資產(僅含 DLL/SO?)"}
    _set_state(state="starting", pct=0, msg=f"準備更新 {tag}…", version="", new_path="")
    threading.Thread(target=_do_engine_update, args=(owner, repo, tag, asset), daemon=True).start()
    return {"ok": True, "version": tag, "asset": str(asset["name"]),
            "size_mb": round(int(asset.get("size") or 0) / 1048576, 1)}
