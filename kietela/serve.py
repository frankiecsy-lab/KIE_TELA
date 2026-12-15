# -*- coding: utf-8 -*-
"""KIETELA serve 管理:v0.5.18 `tela serve` 常駐 HTTP 推理服務的生命週數。

官方(README + cli.md「Persistent Server」):serve 保持 DiT 權重、codecs、
Qwen3-VL KV prefix cache 常駐,10 次渲染 0 MiB VRAM 漂移;OpenAI 兼容 /v1/*。
端點:/v1/models、/v1/images/generations、/v1/images/edits、/v1/videos、
/content、/metrics、/render(v0.5.18 實測;較新引擎另有 /health、/free)。
API key:--api-key 旗標為較新引擎;v0.5.18 用 TELA_API_KEY 環境變數
(用戶端可用 Authorization: Bearer <key> 或 x-api-key 標頭)。

本模組只管理程序與探測;实际渲染請求由外部客戶端(Curl/ComfyUI 節點/MCP)送出。
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Optional

from .config import LOGS_DIR
from .engine import build_serve_cmd, engine_env

SERVE_LOG = LOGS_DIR / "serve.log"

_proc: Optional[subprocess.Popen] = None
_lock = threading.Lock()
_started_at: float = 0.0
_url: str = ""
_api_key: str = ""
_cmd_display: str = ""


def _http_get(url: str, api_key: str = "", timeout: float = 3.0) -> tuple[int, str]:
    """GET 回傳 (status, body_snippet)。失敗回 (0, error)。"""
    req = urllib.request.Request(url)
    if api_key:
        req.add_header("Authorization", f"Bearer {api_key}")
        req.add_header("x-api-key", api_key)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read(4096).decode("utf-8", "replace")
            return r.status, body
    except urllib.error.HTTPError as e:
        try:
            body = e.read(512).decode("utf-8", "replace")
        except Exception:
            body = ""
        return e.code, body
    except Exception as exc:
        return 0, str(exc)


def probe(url: str = "", api_key: str = "") -> dict[str, Any]:
    """探測 serve 狀態。v0.5.18 無 /health → 依序試 /v1/models、/metrics。

    全部是轻量 HTTP GET,不觸發 GPU 工作。
    """
    base = (url or _url or "http://127.0.0.1:8765").rstrip("/")
    out: dict[str, Any] = {"url": base, "reachable": False}
    for path in ("/health", "/v1/models", "/metrics"):
        code, body = _http_get(f"{base}{path}", api_key)
        out[path] = {"status": code}
        if code == 200:
            out["reachable"] = True
            out["endpoint"] = path
            if path == "/health":
                try:
                    j = json.loads(body)
                    out["health"] = {"status": j.get("status"), "version": j.get("version"),
                                     "vram": j.get("vram"), "queue": j.get("queue")}
                except Exception:
                    pass
            elif path == "/v1/models":
                try:
                    j = json.loads(body)
                    models = j.get("data") or []
                    out["models"] = [m.get("id") for m in models if isinstance(m, dict)][:8]
                except Exception:
                    pass
            break
        if code == 401:
            out["auth_required"] = True
            break
    return out


def status() -> dict[str, Any]:
    with _lock:
        proc = _proc
        running = bool(proc and proc.poll() is None)
        pid = proc.pid if proc else None
        started = _started_at
        url = _url
        key = _api_key
        cmd_disp = _cmd_display
    out: dict[str, Any] = {"running": running, "pid": pid, "url": url,
                           "api_key": bool(key), "cmd": cmd_disp,
                           "uptime_s": int(time.time() - started) if running else 0}
    if running:
        out["probe"] = probe(url, key)
    return out


def start(params: dict[str, Any] | None = None) -> dict[str, Any]:
    """啟動 serve(常駐佔 GPU;與 render 佇列獨立)。回傳 status() 或 error。"""
    global _proc, _started_at, _url, _api_key, _cmd_display
    params = params or {}
    with _lock:
        if _proc and _proc.poll() is None:
            return {"ok": False, "error": "serve 已在執行中", "status": status()}
        try:
            cmd, meta = build_serve_cmd(params)
        except Exception as exc:
            return {"ok": False, "error": f"命令組建失败: {exc}"}
        env = engine_env(meta.get("env") or {}, params)
        SERVE_LOG.parent.mkdir(parents=True, exist_ok=True)
        try:
            logfh = open(SERVE_LOG, "ab")
            logfh.write(f"\n===== serve start {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n".encode("utf-8"))
            logfh.flush()
            _proc = subprocess.Popen(
                cmd, stdout=logfh, stderr=subprocess.STDOUT, env=env,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception as exc:
            return {"ok": False, "error": f"启动失败: {exc}"}
        _started_at = time.time()
        _url = meta.get("url") or "http://127.0.0.1:8765"
        _api_key = (meta.get("env") or {}).get("TELA_API_KEY", "")
        _cmd_display = meta.get("cmd_display") or " ".join(cmd)
    return {"ok": True, "pid": _proc.pid if _proc else None, "url": _url,
            "cmd": _cmd_display, "note": "載入權重需時(首次數秒至數分鐘);日誌見 outputs/logs/serve.log"}


def stop() -> dict[str, Any]:
    """終止 serve(Windows 用 taskkill /T 連子程序一起收)。"""
    global _proc
    with _lock:
        proc = _proc
        if not proc or proc.poll() is not None:
            _proc = None
            return {"ok": True, "note": "serve 本來就沒在執行"}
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
    with _lock:
        _proc = None
    return {"ok": True, "note": f"已終止 serve (PID {pid})"}


def logs(lines: int = 80) -> str:
    """serve.log 尾端 N 行(程序未跑也顯示歷史)。"""
    try:
        if not SERVE_LOG.is_file():
            return "(尚無 serve 日誌)"
        text = SERVE_LOG.read_text(encoding="utf-8", errors="replace")
        tail = text.splitlines()[-max(1, int(lines)):]
        return "\n".join(tail)
    except Exception as exc:
        return f"(讀取失敗: {exc})"