# -*- coding: utf-8 -*-
"""Comfy 伺服器設定:多個連線條目(IP/Port)+ 默認選擇(系統設置 › 🧩 Comfy)。

不啟動、不安裝任何東西,只維護連線設定與連通性測試:
- ``comfy_servers``: [{id, name, host, port, https}] — host 可填 IP/主機名/完整網址
- ``comfy_default``: 默認伺服器 id(留空 = 無默認)

連通性測試打 Comfy(ComfyUI 兼容)的 ``/system_stats``(輕量、不需模型),回傳版本/GPU/VRAM;
舊版沒有該端點時退回 ``/object_info``(較重,只在需要時)。全程 3–10 秒超時,不佔 GPU。
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from .config import LOGS_DIR, get_config, update_config


def _norm_host(h: str) -> str:
    """把 'http://127.0.0.1:8188' / '127.0.0.1' / '192.168.1.8' 統一成純主機名。"""
    s = str(h or "").strip()
    if not s:
        return ""
    if "://" in s:
        s = urlparse(s).netloc or s.split("://", 1)[1]
    s = s.split("/", 1)[0]
    if s.count(":") == 1:  # host:port 把 port 剝出來
        s = s.split(":", 1)[0]
    return s.strip()[:200]


def _norm_port(v: Any, https: bool = False) -> int:
    try:
        p = int(v)
    except (TypeError, ValueError):
        p = 443 if https else 8188
    return max(1, min(65535, p))


def base_url(s: dict[str, Any]) -> str:
    """伺服器條目 → 可連線的 base URL(不含尾斜線)。"""
    host = _norm_host(s.get("host") or "")
    https = bool(s.get("https"))
    scheme = "https" if https else "http"
    port = _norm_port(s.get("port"), https)
    default_port = 443 if https else 80
    host_part = f"[{host}]" if ":" in host and not host.startswith("[") else host
    return f"{scheme}://{host_part}" + ("" if port == default_port else f":{port}")


def servers() -> list[dict[str, Any]]:
    cfg = get_config()
    out = [s for s in (cfg.get("comfy_servers") or []) if isinstance(s, dict) and s.get("host")]
    return out


def default_id() -> str:
    return str(get_config().get("comfy_default") or "")


def resolve(server_id: str = "") -> dict[str, Any] | None:
    """取指定/默認伺服器;未設默認但有條目 → 第一個。"""
    items = servers()
    sid = str(server_id or default_id())
    if sid:
        for s in items:
            if s.get("id") == sid:
                return s
    return items[0] if items else None


def default_base_url() -> str:
    s = resolve()
    return base_url(s) if s else ""


def servers_get() -> dict[str, Any]:
    return {"servers": servers(), "default": default_id()}


def servers_save(body: dict[str, Any]) -> dict[str, Any]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for s in (body.get("servers") or []):
        if not isinstance(s, dict):
            continue
        host = _norm_host(s.get("host") or "")
        if not host:
            continue
        https = bool(s.get("https"))
        sid = str(s.get("id") or uuid.uuid4().hex[:8])
        if sid in seen:
            sid = uuid.uuid4().hex[:8]
        seen.add(sid)
        out.append({"id": sid,
                    "name": (str(s.get("name") or "").strip()[:40] or host),
                    "host": host,
                    "port": _norm_port(s.get("port"), https),
                    "https": https,
                    # 本機啟動器(可選;Windows 用 launcher 路徑,其它平台用 start_cmd)
                    "launcher": str(s.get("launcher") or "").strip()[:600],
                    "start_cmd": str(s.get("start_cmd") or "").strip()[:600],
                    "workdir": str(s.get("workdir") or "").strip()[:600],
                    "listen": str(s.get("listen") or "").strip()[:60],
                    # 每台 Comfy 各自決定「生成完成後是否即時釋放資源」(常駐 = False)
                    "free_after": bool(s.get("free_after")),
                    "managed": bool(s.get("managed"))})
    dflt = str(body.get("default") or "")
    if not any(s["id"] == dflt for s in out):
        dflt = out[0]["id"] if out else ""
    update_config({"comfy_servers": out, "comfy_default": dflt})
    return {"servers": out, "default": dflt}


def free_server(s: dict[str, Any], timeout: float = 8.0) -> dict[str, Any]:
    """要求 Comfy 釋放全部資源(POST /free:{unload_models, free_memory})。

    這是 Comfy 官方端點:卸載模型到 CPU/RAM 並釋放顯存快取,之後下一次生成會重新載入。
    不動運行中的任務(Comfy 會排隊等當前任務跑完才真正釋放)。
    """
    import time
    from urllib.request import Request, urlopen
    base = base_url(s)
    t0 = time.time()
    body = json.dumps({"unload_models": True, "free_memory": True}).encode()
    req = Request(base + "/free", data=body, method="POST",
                  headers={"Content-Type": "application/json",
                           "Accept": "application/json",
                           "User-Agent": "KIETELA-comfy-free"})
    try:
        with urlopen(req, timeout=timeout) as r:
            code = int(getattr(r, "status", 200))
            try:
                raw = r.read()
                payload = json.loads(raw.decode("utf-8", "replace")) if raw.strip() else {}
            except Exception:
                payload = {}
        return {"ok": 200 <= code < 300, "base": base, "status": code,
                "latency_s": round(time.time() - t0, 2), "reply": payload}
    except Exception as exc:
        return {"ok": False, "base": base, "error": str(exc)[:200],
                "latency_s": round(time.time() - t0, 2)}


def free_all(timeout: float = 8.0) -> dict[str, Any]:
    return {"results": [free_server(s, timeout) for s in servers()]}


def release_if_enabled() -> None:
    """每台 Comfy 各自的 free_after=ON 時,於生成完成後非阻塞要求它釋放資源。

    常駐(free_after=False)的伺服器不動;背景執行緒 + 全異常吞掉:
    釋放是「盡力而為」,絕不能影響任務收尾。
    """
    targets = [s for s in servers() if s.get("free_after")]
    if not targets:
        return
    import threading

    def _worker() -> None:
        for s in targets:
            try:
                free_server(s)
            except Exception:
                pass

    threading.Thread(target=_worker, daemon=True, name="comfy-free-after").start()


# ---------------------------------------------------------------------------
# 本機啟動 / 停止(由 WEBUI 啟動 Comfy 程序)
# ---------------------------------------------------------------------------
_managed: dict[str, Any] = {"proc": None, "sid": "", "log": None, "started": 0.0, "cmd": ""}
_managed_lock = threading.Lock()


def _launcher_argv(s: dict[str, Any]) -> list[str] | None:
    """把 launcher 路徑變成 argv。.bat/.cmd 交給 cmd.exe;.sh 交給 sh;.py 用 python。"""
    p = Path(str(s.get("launcher") or ""))
    if not p.is_file():
        return None
    ext = p.suffix.lower()
    if os.name == "nt" and ext in (".bat", ".cmd"):
        return ["cmd.exe", "/c", str(p)]
    if os.name == "nt" and ext == ".py":
        py = p.parent / "python_embeded" / "python.exe"  # ComfyUI portable 慣例
        return [str(py if py.is_file() else "python"), str(p)]
    if ext == ".sh":
        return ["sh", str(p)]
    return [str(p)]


def start_server(sid: str = "") -> dict[str, Any]:
    """從 WEBUI 啟動本機 Comfy(只支援本機:127.0.0.1 / localhost)。"""
    s = resolve(sid)
    if not s:
        return {"ok": False, "error": "找不到伺服器設定"}
    if _norm_host(s.get("host")) not in ("127.0.0.1", "localhost", "::1"):
        return {"ok": False, "error": "只有本機(127.0.0.1 / localhost)可以在這裡啟動;遠端請自行啟動"}
    running = probe(s, timeout=2.0)
    if running.get("ok"):
        return {"ok": True, "already": True, "note": "已經在跑(連線成功)", "base": running.get("base")}
    with _managed_lock:
        proc = _managed.get("proc")
        if proc and proc.poll() is None:
            return {"ok": False, "error": f"已有 Comfy 程序在執行(PID {proc.pid})"}
        workdir = Path(str(s.get("workdir") or "") or ".")
        argv = _launcher_argv(s) if s.get("launcher") else None
        if s.get("start_cmd") and os.name != "nt":
            argv = ["sh", "-c", str(s["start_cmd"])]
        elif s.get("start_cmd") and os.name == "nt":
            argv = ["cmd.exe", "/c", str(s["start_cmd"])]
        if not argv:
            return {"ok": False, "error": "未設定啟動器(launcher / start_cmd)"}
        logpath = LOGS_DIR / "comfy.log"
        LOGS_DIR.mkdir(parents=True, exist_ok=True)
        try:
            logfh = open(logpath, "ab", buffering=0)
            logfh.write(f"\n===== comfy start {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n".encode("utf-8"))
            proc = subprocess.Popen(argv, cwd=str(workdir if workdir.is_dir() else Path(".")),
                                    stdout=logfh, stderr=subprocess.STDOUT,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as exc:
            return {"ok": False, "error": f"啟動失敗: {exc}"}
        _managed.update({"proc": proc, "sid": str(s.get("id") or ""), "log": logpath,
                         "started": time.time(), "cmd": " ".join(argv), "logfh": logfh})
    threading.Thread(target=_wait_start, args=(s, proc.pid), daemon=True).start()
    return {"ok": True, "pid": proc.pid, "cmd": " ".join(argv),
            "note": "已啟動,背景等它開機(首次載入節點/模型要數十秒);完成後會自動測一次 /system_stats"}


def _wait_start(s: dict[str, Any], pid: int, limit: float = 180.0) -> None:
    """背景等 Comfy 真正就緒,最多 3 分鐘;狀態寫進 _managed['ready']。"""
    t0 = time.time()
    _managed["ready"] = False
    while time.time() - t0 < limit:
        try:
            if probe(s, timeout=1.5).get("ok"):
                _managed["ready"] = True
                _managed["ready_at"] = time.time()
                return
        except Exception:
            pass
        time.sleep(2.0)


def stop_server() -> dict[str, Any]:
    """終止由 WEBUI 啟動的 Comfy(Windows 用 taskkill /T 連子程序一起收)。"""
    with _managed_lock:
        proc = _managed.get("proc")
        if not proc or proc.poll() is not None:
            _managed.update({"proc": None, "sid": "", "ready": False})
            return {"ok": True, "note": "沒有由 WEBUI 啟動的 Comfy 在跑"}
        pid = proc.pid
    try:
        if os.name == "nt":
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(pid)],
                           capture_output=True, timeout=20,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            proc.terminate()
            try:
                proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
    with _managed_lock:
        _managed.update({"proc": None, "sid": "", "ready": False})
    return {"ok": True, "note": f"已終止 Comfy (PID {pid})"}


def server_status(sid: str = "") -> dict[str, Any]:
    """伺服器狀態:webui 啟動的進程 + HTTP 探測(不佔 GPU)。"""
    s = resolve(sid)
    proc = _managed.get("proc")
    running = bool(proc and proc.poll() is None)
    out: dict[str, Any] = {"sid": str(s.get("id") or "") if s else "",
                           "managed_pid": proc.pid if running else None,
                           "managed": running, "ready": bool(_managed.get("ready")),
                           "uptime_s": int(time.time() - _managed.get("started", time.time())) if running else 0}
    if s:
        out.update(probe(s, timeout=3.0))
    return out


def _http_get_json(url: str, timeout: float = 6.0) -> Any:
    from urllib.request import Request, urlopen
    req = Request(url, headers={"Accept": "application/json", "User-Agent": "KIETELA-comfy-probe"})
    with urlopen(req, timeout=timeout) as r:
        raw = r.read()
    return json.loads(raw.decode("utf-8", "replace") or "{}")


_VER_RE = re.compile(r"(\d+(?:\.\d+){1,3})")


def probe(target: dict[str, Any], timeout: float = 6.0) -> dict[str, Any]:
    """連通性測試(表單草稿亦可,不需要先儲存)。回傳 {ok, base, version, gpu, vram_free_gb, latency_s}。"""
    import time
    s = {"host": target.get("host"), "port": target.get("port"), "https": target.get("https")}
    host = _norm_host(s.get("host") or "")
    if not host:
        return {"ok": False, "error": "IP / 主機名是空的"}
    base = base_url(s)
    t0 = time.time()
    out: dict[str, Any] = {"base": base}
    try:
        stats = _http_get_json(base + "/system_stats", timeout=timeout)
        out["ok"] = True
        sysinfo = stats.get("system") or {}
        out["version"] = str(sysinfo.get("comfyui_version") or sysinfo.get("os") or "") or "(未知)"
        ver = str(sysinfo.get("comfyui_version") or "")
        if not ver:
            m = _VER_RE.search(str(sysinfo.get("python_version") or ""))
            ver = m.group(1) if m else ""
        devs = stats.get("devices") or []
        if isinstance(devs, list) and devs:
            d = devs[0] or {}
            out["gpu"] = str(d.get("name") or "")
            tot = float(d.get("vram_total") or 0)
            free = float(d.get("vram_free") or 0)
            if tot:
                out["vram_total_gb"] = round(tot / 1e9, 1)
                out["vram_free_gb"] = round(free / 1e9, 1)
        out["latency_s"] = round(time.time() - t0, 2)
        return out
    except Exception as exc1:
        # 舊版 / 反代沒開 /system_stats → 退回 /object_info(只取是否有回應,不解析巨大 JSON)
        try:
            from urllib.request import Request, urlopen
            req = Request(base + "/object_info", headers={"Accept": "application/json",
                                                          "User-Agent": "KIETELA-comfy-probe"})
            with urlopen(req, timeout=max(8.0, timeout)) as r:
                head = r.read(4096)
            if head:
                out.update({"ok": True, "version": "(舊版 / 無 /system_stats)", "latency_s": round(time.time() - t0, 2)})
                return out
        except Exception:
            pass
        out["ok"] = False
        out["error"] = f"連不上 {base}:{str(exc1)[:200]}"
        return out
