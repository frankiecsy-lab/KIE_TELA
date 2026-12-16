# -*- coding: utf-8 -*-
"""
KIETELA WEBUI v0.3.0 — FastAPI 路由層。
功能匯合自 Tela-H3-Studio v0.4.5(網頁版)與 tela-studio 1.2.5(Electron 版),
完整對照官方說明書(official_docs/):文生視頻(standard/firstlast/multiref/
分鏡 --shots/guides 批次/preset)、H3 生圖(含局部編輯/FaceFix)、Ref2VA/Viggle
角色替換(swap/edit/remake)、RelayVSR/SeedVR2 放大(新引擎)、潜空间 --request、
局部重繪+FaceFix、RefMod 編譯、量化(含 act-scales/hessians/hadamard)、
tela serve 常駐伺服器管理、模型下載目錄(官方全 catalog)、提示詞庫、工作流卡
(含 ComfyUI 匯入)、佇列控制、媒體庫(縮圖/重跑/刪除)、上傳、LLM 提示詞助手、
tela doctor、MCP(21 工具)。
"""
from __future__ import annotations

import asyncio
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from fastapi import Body, FastAPI, File, Form, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles

from kietela import (auth, comfy, comfyflow, downloader, engine, imgswap, library, llm, logdb, mcp, serve,
                     sysmon, updater, userdata, vid2txt, ytdl)
from kietela import clips as clips_mod
from kietela import imgedit as imgedit_mod
from kietela import shots as shots_mod
from kietela.config import (APP_NAME, APP_VERSION, ASPECTS, AUDIO_CHOICES, DEFAULT_CONFIG,
                            app_version_live,
                            IMG_MP_CHOICES,
                            IMAGES_DIR, IMGSWAP_DIR, KNOTS_PRESETS, MEDIA_DIR, MP_LADDER, MULTISTEP_SAMPLERS,
                            NEW_ENGINE_FEATURES, OUTPUT_DIR, QUANT_PART_CHOICES,
                            COLORMATCH_DIR, DEPTH_DIR, COMFY_OUT_DIR,
                            REF_TOKEN_CHOICES, RETENTION_CHOICES, SAMPLERS,
                            STEP_CACHE_CHOICES, SWAPS_DIR, THUMBS_DIR, UPSCALE_DIR,
                            UPLOADS_DIR, UPSCALER_CHOICES, VIDEOS_DIR, VRAM_CHOICES,
                            WINDOW_BLEND_CHOICES, get_config, update_config)
from kietela.jobs import QUEUE, RAW_SUBCOMMANDS, extract_frames

app = FastAPI(title="KIETELA WEBUI", version=APP_VERSION)
from kietela.ytdl import DL_ROOT as _DL_ROOT
for _name, _d in (("videos", VIDEOS_DIR), ("images", IMAGES_DIR), ("imgswaps", IMGSWAP_DIR),
                  ("swaps", SWAPS_DIR), ("upscale", UPSCALE_DIR), ("uploads", UPLOADS_DIR),
                  ("thumbs", THUMBS_DIR), ("media", MEDIA_DIR), ("downloads", _DL_ROOT),
                  ("shots", shots_mod.SHOTS_DIR), ("clips", clips_mod.CLIPS_DIR),
                  ("edits", imgedit_mod.EDITS_DIR), ("depth", DEPTH_DIR), ("comfy", COMFY_OUT_DIR)):
    app.mount(f"/{_name}", StaticFiles(directory=str(_d)), name=_name)
app.mount("/static", StaticFiles(directory=str(Path(__file__).resolve().parent / "static")), name="static")

# 登入:啟動時建帳號庫(kietela_auth.db)並以設定檔同步唯一帳號
auth.init_auth()
# 每用戶資料層(同庫):用戶設置/提示詞/工作流卡/作品所有權 + 舊 JSON 遷移
userdata.init_userdata()


def _user_of(request: Request) -> str:
    """當前請求的用戶(中介層已解析);auth 關閉時 → 預設帳號。"""
    return getattr(request.state, "user", None) or ""


@app.middleware("http")
async def auth_middleware(request: Request, call_next):
    """保護 /api/*(除 /api/auth/* 與 /api/status);/mcp 與靜態資源開放。

    Token 來源:Authorization: Bearer <access> 或 ?token=(EventSource 帶不了 Header)。
    """
    path = request.url.path
    if (not path.startswith("/api/") or path.startswith("/api/auth/")
            or path == "/api/status" or not auth.auth_enabled()):
        return await call_next(request)
    h = request.headers.get("authorization", "")
    tok = h[7:].strip() if h.lower().startswith("bearer ") else ""
    tok = tok or request.query_params.get("token", "")
    user = auth.token_user(tok)
    if user:
        request.state.user = user
        return await call_next(request)
    return JSONResponse({"error": "unauthorized"}, status_code=401)


@app.middleware("http")
async def no_cache_ui(request: Request, call_next):
    """UI 入口與 /static 一律 no-cache:瀏覽器每次都以 ETag 向伺服器驗證
    (/static 未變回 304;/ 重取本機 HTML,成本可忽略),徹底避免改版後
    Ctrl+F5 仍看到舊頁面的問題。"""
    response = await call_next(request)
    p = request.url.path
    if p == "/" or p.startswith("/static/"):
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.get("/")
def index() -> FileResponse:
    return FileResponse(str(Path(__file__).resolve().parent / "static" / "index.html"))


# ---------------------------------------------------------------------------
# 登入(JWT access + refresh;帳號庫 kietela_auth.db)
# ---------------------------------------------------------------------------
def _client_flight(request: Request) -> tuple[str, str]:
    """請求來源 IP 與 UA(X-Forwarded-For 優先,便於反代部署)。"""
    ip = (request.headers.get("x-forwarded-for", "").split(",")[0].strip()
          or request.headers.get("x-real-ip", "").strip()
          or getattr(request.client, "host", "") or "")
    ua = request.headers.get("user-agent", "")
    return ip, ua


@app.post("/api/auth/login")
def api_auth_login(request: Request, body: dict = Body(...)) -> Any:
    u = str(body.get("username") or "")
    ip, ua = _client_flight(request)
    r = auth.login(u, str(body.get("password") or ""), ip=ip, ua=ua)
    if not r:
        logdb.log(u, "auth", "login_failed", f"帳號或密碼錯誤 · IP {ip or '-'}", "warn")
        return JSONResponse({"error": "帳號或密碼錯誤"}, status_code=401)
    if r.get("error"):
        logdb.log(u, "auth", "login_blocked", f"{r['error']} · IP {ip or '-'}", "warn")
        return JSONResponse({"error": r["error"]}, status_code=403)
    logdb.log(u, "auth", "login",
              f"登入成功 · IP {ip or '-'} · {auth.client_info(ip, ua)['device']}")
    return r


@app.post("/api/auth/refresh")
def api_auth_refresh(request: Request, body: dict = Body(...)) -> Any:
    ip, ua = _client_flight(request)
    r = auth.refresh(str(body.get("refresh_token") or ""), ip=ip, ua=ua)
    if not r:
        return JSONResponse({"error": "unauthorized"}, status_code=401)
    return r


@app.post("/api/auth/logout")
def api_auth_logout(request: Request, body: dict = Body(...)) -> dict[str, Any]:
    ok = auth.logout(str(body.get("refresh_token") or ""))
    logdb.log(str(body.get("username") or ""), "auth", "logout",
              f"登出 · 會話已撤銷(IP {_client_flight(request)[0] or '-'})" if ok else "登出")
    return {"ok": ok}


@app.get("/api/auth/status")
def api_auth_status() -> dict[str, Any]:
    return {"enabled": auth.auth_enabled()}


@app.post("/api/auth/change_password")
def api_auth_change_password(body: dict = Body(...)) -> Any:
    old, new = str(body.get("old_password") or ""), str(body.get("new_password") or "")
    if len(new) < 4:
        return JSONResponse({"error": "新密碼至少 4 個字"}, status_code=400)
    u = str(body.get("username") or "") or _user_of(request)
    if not auth.change_password(u, old, new, keep_refresh=str(body.get("refresh_token") or "")):
        logdb.log(u, "auth", "password_failed", "更改密碼失敗(當前密碼錯誤)", "warn")
        return JSONResponse({"error": "當前密碼錯誤"}, status_code=401)
    logdb.log(u, "auth", "password_changed", "登入密碼已更改 · 其他裝置會話已撤銷", "info")
    return {"ok": True}


# ---------------------------------------------------------------------------
# 帳號管理(群組 / 用戶 / 會話審計)—— 需 admin_console 或對應權限
# ---------------------------------------------------------------------------
PERM_LABELS = {"admin_console": "管理員", "manage_users": "帳號管理", "manage_groups": "群組管理",
               "delete_works": "刪除作品", "submit_gpu": "提交任務", "system_settings": "系統設置"}


def _require_perm(request: Request, perm: str) -> str | None:
    """回 None = 有權限;否則回錯誤字串(呼叫端直接回 403)。"""
    if not auth.auth_enabled():
        return None
    u = userdata.resolve(_user_of(request))
    if auth.has_perm(u, perm):
        return None
    return f"權限不足:需要「{PERM_LABELS.get(perm, perm)}」"


@app.get("/api/admin/summary")
def api_admin_summary(request: Request) -> Any:
    """帳號管理總覽(用戶數 / 群組數 / 在線會話 / 停用 / 快過期)。"""
    err = _require_perm(request, "admin_console")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    users = auth.users_list()
    now = time.time()
    soon = 0
    for u in users:
        e = str(u.get("expires_at") or "")
        if e:
            try:
                t = time.mktime(time.strptime(e[:16], "%Y-%m-%d %H:%M"))
                if 0 < t - now < 7 * 86400:
                    soon += 1
            except Exception:
                pass
    return {"users": len(users), "enabled": sum(1 for u in users if u["enabled"]),
            "disabled": sum(1 for u in users if not u["enabled"]),
            "admins": sum(1 for u in users if u["group_id"] == "admin" and u["enabled"]),
            "groups": len(auth.groups_list()),
            "sessions": auth.session_count(),
            "expiring_soon": soon,
            "me": userdata.resolve(_user_of(request))}


@app.get("/api/admin/groups")
def api_admin_groups(request: Request) -> Any:
    err = _require_perm(request, "manage_groups") or _require_perm(request, "admin_console")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    return {"items": auth.groups_list(), "perm_keys": list(auth.PERM_KEYS),
            "perm_labels": PERM_LABELS}


@app.post("/api/admin/groups")
def api_admin_group_create(request: Request, body: dict = Body(...)) -> Any:
    err = _require_perm(request, "manage_groups")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    r = auth.group_create(str(body.get("id") or ""), str(body.get("name") or ""),
                          dict(body.get("perms") or {}), str(body.get("desc") or ""))
    if r.get("ok"):
        logdb.log(_user_of(request), "auth", "group_created",
                  f"新增群組 {r['group']['id']} · {r['group']['name']}")
        return r
    return JSONResponse(r, status_code=400)


@app.post("/api/admin/groups/{gid}")
def api_admin_group_update(request: Request, gid: str, body: dict = Body(...)) -> Any:
    err = _require_perm(request, "manage_groups")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    r = auth.group_update(gid, body.get("name"), body.get("perms"), body.get("desc"))
    if r.get("ok"):
        logdb.log(_user_of(request), "auth", "group_updated",
                  f"修改群組 {gid} · " + ",".join(k for k, v in (r["group"].get("perms") or {}).items() if v))
        return r
    return JSONResponse(r, status_code=400)


@app.delete("/api/admin/groups/{gid}")
def api_admin_group_delete(request: Request, gid: str) -> Any:
    err = _require_perm(request, "manage_groups")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    r = auth.group_delete(gid)
    if r.get("ok"):
        logdb.log(_user_of(request), "auth", "group_deleted", f"刪除群組 {gid}")
        return r
    return JSONResponse(r, status_code=400)


@app.get("/api/admin/users")
def api_admin_users(request: Request) -> Any:
    err = _require_perm(request, "manage_users") or _require_perm(request, "admin_console")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    return {"items": auth.users_list()}


@app.post("/api/admin/users")
def api_admin_user_create(request: Request, body: dict = Body(...)) -> Any:
    err = _require_perm(request, "manage_users")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    r = auth.user_create(str(body.get("username") or ""), str(body.get("password") or ""),
                         str(body.get("group_id") or auth.DEFAULT_GROUP),
                         str(body.get("display_name") or ""), str(body.get("expires_at") or ""),
                         str(body.get("note") or ""), str(body.get("avatar") or ""))
    if r.get("ok"):
        logdb.log(_user_of(request), "auth", "user_created",
                  f"新增用戶 {r['user']['username']} · 群組 {r['user']['group_id']}")
        return r
    return JSONResponse(r, status_code=400)


@app.post("/api/admin/users/{username}")
def api_admin_user_update(request: Request, username: str, body: dict = Body(...)) -> Any:
    err = _require_perm(request, "manage_users")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    r = auth.user_update(username, body.get("group_id"), body.get("display_name"),
                         body.get("enabled"), body.get("expires_at"), body.get("note"),
                         body.get("avatar"))
    if r.get("ok"):
        u = r.get("user") or {}
        logdb.log(_user_of(request), "auth", "user_updated",
                  f"修改用戶 {username} · 群組 {u.get('group_id')} · "
                  f"{'啟用' if u.get('enabled') else '停用'}"
                  + (f" · 有效期至 {u.get('expires_at')}" if u.get("expires_at") else ""))
        return r
    return JSONResponse(r, status_code=400)


@app.delete("/api/admin/users/{username}")
def api_admin_user_delete(request: Request, username: str) -> Any:
    err = _require_perm(request, "manage_users")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    r = auth.user_delete(username)
    if r.get("ok"):
        logdb.log(_user_of(request), "auth", "user_deleted", f"刪除用戶 {username}(會話已撤銷)")
        return r
    return JSONResponse(r, status_code=400)


@app.post("/api/admin/users/{username}/reset-password")
def api_admin_user_reset_pw(request: Request, username: str, body: dict = Body(...)) -> Any:
    err = _require_perm(request, "manage_users")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    r = auth.user_reset_password(username, str(body.get("new_password") or ""),
                                 bool(body.get("must_change")))
    if r.get("ok"):
        logdb.log(_user_of(request), "auth", "password_reset",
                  f"重置用戶 {username} 的密碼 · 已撤銷其全部會話")
        return r
    return JSONResponse(r, status_code=400)


@app.post("/api/admin/users/{username}/avatar")
async def api_admin_user_avatar(request: Request, username: str, file: UploadFile = File(...)) -> Any:
    """上傳頭像(存 outputs/uploads,回傳 /uploads 相對路徑;寫回用戶資料)。"""
    err = _require_perm(request, "manage_users")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    data = await file.read()
    if len(data) > 8 * 1024 * 1024:
        return JSONResponse({"error": "頭像不可超過 8MB"}, status_code=400)
    name = file.filename or "avatar.png"
    if Path(name).suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp", ".gif"):
        return JSONResponse({"error": "頭像只能是 PNG/JPG/WEBP/GIF"}, status_code=400)
    saved = library.save_upload("avatar_" + str(username) + Path(name).suffix.lower(), data)
    rel = "/" + str(saved.get("rel") or "")
    r = auth.user_update(username, avatar=rel)
    if r.get("ok"):
        logdb.log(_user_of(request), "auth", "user_avatar", f"更換用戶 {username} 的頭像 → {rel}")
        return {"ok": True, "avatar": rel, "user": r.get("user")}
    return JSONResponse(r, status_code=400)


@app.get("/api/admin/sessions")
def api_admin_sessions(request: Request, active_only: bool = True, user: str = "") -> Any:
    err = _require_perm(request, "admin_console")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    items = [x for x in auth.sessions_list(active_only) if not user or x["username"] == user]
    return {"items": items, "total": len(items)}


@app.post("/api/admin/sessions/revoke")
def api_admin_session_revoke(request: Request, body: dict = Body(...)) -> Any:
    err = _require_perm(request, "admin_console")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    r = auth.revoke_session(str(body.get("id") or body.get("token") or ""))
    if r.get("ok"):
        logdb.log(_user_of(request), "auth", "session_kicked",
                  f"踢出會話 {body.get('id') or body.get('token')}"
                  + (f"(用戶 {body.get('username')})" if body.get("username") else ""))
        return r
    return JSONResponse(r, status_code=400)


@app.post("/api/admin/sessions/revoke-user")
def api_admin_session_revoke_user(request: Request, body: dict = Body(...)) -> Any:
    err = _require_perm(request, "admin_console")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    u = str(body.get("username") or "")
    if not u:
        return JSONResponse({"error": "需要 username"}, status_code=400)
    n = auth.revoke_user(u)
    logdb.log(_user_of(request), "auth", "session_user_kicked", f"踢出用戶 {u} 的全部會話({n} 條)")
    return {"ok": True, "revoked": n}


@app.post("/api/admin/sessions/revoke-all")
def api_admin_session_revoke_all(request: Request, body: dict = Body(...)) -> Any:
    """一鍵全踢(keep_self=true + refresh_token 可保留自己這一台)。"""
    err = _require_perm(request, "admin_console")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    keep = str(body.get("refresh_token") or "") if body.get("keep_self") else ""
    n = auth.revoke_all(keep_token=keep)
    logdb.log(_user_of(request), "auth", "session_all_kicked",
              f"一鍵踢出全部會話({n} 條)" + ("(保留本人)" if keep else ""))
    return {"ok": True, "revoked": n}


@app.get("/api/admin/audit")
def api_admin_audit(request: Request, user: str = "", q: str = "", limit: int = 500) -> Any:
    """帳號審計視角:只查 auth 類別事件(登入/登出/改密/踢出/管理動作)。"""
    err = _require_perm(request, "admin_console")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    return logdb.query(q=q, kind="auth", user=user, limit=limit)


# ---------------------------------------------------------------------------
# 用戶資料(每用戶:介面設置自動保存;語言/主題/分頁)
# ---------------------------------------------------------------------------
@app.get("/api/me")
def api_me(request: Request) -> dict[str, Any]:
    """目前登入者:群組 / 顯示名 / 頭像 / 權限旗標(前端據此藏按鈕)。"""
    u = _user_of(request)
    name = userdata.resolve(u)
    info = auth.user_get(name) or {}
    return {"username": name,
            "group_id": info.get("group_id") or auth.DEFAULT_GROUP,
            "group_name": (auth.group_get(info.get("group_id") or "") or {}).get("name", ""),
            "display_name": info.get("display_name", ""),
            "avatar": info.get("avatar", ""),
            "enabled": info.get("enabled", True),
            "expires_at": info.get("expires_at", ""),
            "must_change": info.get("must_change", False),
            "perms": info.get("perms") or auth.user_perms(name),
            "auth_enabled": auth.auth_enabled()}


@app.get("/api/me/settings")
def api_me_settings(request: Request) -> dict[str, Any]:
    return userdata.get_settings(_user_of(request))


@app.post("/api/me/settings")
def api_me_settings_patch(request: Request, patch: dict = Body(...)) -> dict[str, Any]:
    return userdata.patch_settings(_user_of(request), dict(patch or {}))


# ---------------------------------------------------------------------------
# 狀態 / doctor / 模型
# ---------------------------------------------------------------------------
@app.get("/api/status")
def api_status() -> dict[str, Any]:
    cfg = get_config()
    exe_ok = bool(cfg.get("engine_path")) and Path(cfg["engine_path"]).is_file()
    return {
        "app": APP_NAME, "version": app_version_live(),
        "engine": {"path": cfg.get("engine_path"), "ok": exe_ok, "version": engine.engine_version()},
        "models_dir": cfg.get("models_dir"), "tela_models_dir": cfg.get("tela_models_dir"),
        "imgswap_models": [m.get("id") for m in imgswap.presets()],
        "imgswap_models_detail": [{k: m.get(k) for k in
                                   ("id", "label", "kind", "steps", "is_viggle", "checkpoint_ok")}
                                  for m in imgswap.catalog()],
        "gpu": engine.gpu_quick(),
        "vram_free_cuda_mb": engine.doctor_vram_free_mb(),
        "queue": QUEUE.counts(), "outputs_dir": str(OUTPUT_DIR),
        "serve": {"running": serve.status().get("running", False),
                  "url": serve.status().get("url", "")},
    }


@app.get("/api/doctor")
def api_doctor(force: bool = False, device: int | None = None,
               models_dir: str | None = None) -> dict[str, Any]:
    info = engine.doctor_info(force=force, device=device, models=models_dir)
    return {"json": info.get("json") or {}, "raw": info.get("raw", ""),
            "gpu": engine.gpu_quick(),
            "engine": {"path": get_config().get("engine_path"), "version": engine.engine_version()}}


@app.get("/api/models")
def api_models() -> dict[str, Any]:
    return engine.scan_models()


@app.get("/api/check-features")
def api_check_features() -> dict[str, Any]:
    """檢查所有功能所需的模型是否齊全。"""
    return engine.check_feature_requirements()


@app.get("/api/presets")
def api_presets() -> dict[str, Any]:
    return {"items": engine.presets_list()}


@app.get("/api/settings")
def api_settings_get() -> dict[str, Any]:
    cfg = get_config()
    cfg.update({"aspects": list(ASPECTS.keys()), "megapixels": MP_LADDER,
                "img_megapixels": IMG_MP_CHOICES, "vram_choices": VRAM_CHOICES,
                "audio_choices": AUDIO_CHOICES, "samplers": SAMPLERS,
                "multistep_samplers": MULTISTEP_SAMPLERS,
                "quant_parts": QUANT_PART_CHOICES,
                "window_blend_choices": WINDOW_BLEND_CHOICES,
                "ref_token_choices": REF_TOKEN_CHOICES,
                "retention_choices": RETENTION_CHOICES,
                "step_cache_choices": STEP_CACHE_CHOICES,
                "upscaler_choices": UPSCALER_CHOICES,
                "latent_upscaler_choices": engine.latent_upscaler_scan(),
                "knots_presets": KNOTS_PRESETS,
                "new_engine_features": NEW_ENGINE_FEATURES})
    return cfg


@app.post("/api/settings")
def api_settings_set(request: Request, patch: dict = Body(...)) -> dict[str, Any]:
    err = _require_perm(request, "system_settings")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    cfg = update_config(patch)
    logdb.log(_user_of(request), "settings", "settings_saved",
              ",".join(sorted(str(k) for k in (patch or {}).keys()))[:300])
    return {"ok": True, "config": cfg}


@app.post("/api/restart")
def api_restart(request: Request) -> dict[str, Any]:
    err = _require_perm(request, "system_settings")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    """重啟 KIETELA 本進程(os.execv 原地替換:同一終端視窗與 port)。
    進行中的佇列任務會被中斷;tela 引擎與模型不受影響。"""
    import threading
    import time as _time

    def _go():
        _time.sleep(0.6)  # 讓本回應先送出
        argv = [str(a) for a in sys.argv]
        if argv and argv[0].lower().endswith((".py", ".exe")):
            try:  # 常規啟動(python xxx.py):原地替換,同一終端視窗
                os.execv(sys.executable, [sys.executable] + argv)
            except OSError:
                pass
        # 非標準啟動(python -c / uvicorn CLI 等):重現完整命令列到新的分離進程
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        cmdline = None
        try:
            import ctypes
            ctypes.windll.kernel32.GetCommandLineW.restype = ctypes.c_wchar_p  # 不宣告會拿到截斷的 int
            got = ctypes.windll.kernel32.GetCommandLineW()
            if isinstance(got, str) and got.strip():
                cmdline = got
        except Exception:
            cmdline = None
        try:
            if cmdline:
                subprocess.Popen(cmdline, creationflags=flags)
            else:
                subprocess.Popen([sys.executable] + argv, creationflags=flags)
        except Exception:
            pass
        finally:
            os._exit(0)

    threading.Thread(target=_go, daemon=True).start()
    logdb.log(_user_of(request), "svc", "restart_requested", "請求重啟 WEBUI 後端")
    return {"ok": True, "note": "進程約 1 秒後重啟"}


# ---------------------------------------------------------------------------
# 命令預覽 / 生成提交
# ---------------------------------------------------------------------------
def _probe(kind: str, params: dict[str, Any]) -> dict[str, Any]:
    probe = dict(params)
    probe["prompt"] = probe.get("prompt") or "(預覽)"
    tmp = str(OUTPUT_DIR / "cache" / "_preview.txt")
    out = OUTPUT_DIR / "cache" / "_preview_out"
    if kind == "image":
        cmd, meta = engine.build_image_cmd(probe, tmp, tmp, out.with_suffix(".png"))
    elif kind == "imgswap":
        probe = imgswap.normalize_params(probe)
        cmd, meta = imgswap.build_cmd(probe, tmp, tmp, out.with_suffix(".png"))
    elif kind == "swap":
        cmd, meta = engine.build_swap_cmd(probe, tmp, tmp, out.with_suffix(".mp4"))
    elif kind == "upscale":
        cmd, meta = engine.build_upscale_cmd(probe, out.with_suffix(".mp4"))
    elif kind == "request":
        cmd, meta = engine.build_request_cmd(probe, out.with_suffix(".safetensors"))
    elif kind == "refmod":
        name = str(probe.get("name") or "preview_refmod")
        cmd, meta = engine.build_refmod_cmd(probe, name), {}
    elif kind == "quantize":
        cmd, meta = engine.build_quantize_cmd(probe, str(probe.get("output") or "preview_int4.safetensors")), {}
    elif kind == "serve":
        cmd, meta = engine.build_serve_cmd(probe)
    else:
        cmd, meta = engine.build_video_cmd(probe, tmp, tmp, out.with_suffix(".mp4"))
    result: dict[str, Any] = {"cmd_display": engine.display_cmd(cmd), **meta}
    try:
        warns = engine.validate_params(kind, probe)
        if warns:
            result["warnings"] = warns
    except Exception:
        pass
    return result


@app.post("/api/imgswap/probe")
def api_imgswap_probe(body: dict = Body(...)) -> Any:
    """原圖尺寸探測(圖片換人面板:auto 長寬比、全幅遮罩、框選換算)。"""
    try:
        p = Path(str(body.get("path") or ""))
        if not p.is_file():
            p = UPLOADS_DIR / Path(str(body.get("path") or "")).name
        if not p.is_file():
            return JSONResponse({"error": "檔案不存在"}, status_code=400)
        info = engine.probe_media(p)
        w, h = int(info.get("w") or 0), int(info.get("h") or 0)
        return {"path": str(p), "w": w, "h": h,
                "aspect": engine.aspect_from_dims(w, h) if (w and h) else "",
                "kind": info.get("kind")}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.get("/api/imgswap/models")
def api_imgswap_models() -> dict[str, Any]:
    """圖片換人模型清單(前端卡片 / MCP capabilities 共用)。"""
    cfg = get_config()
    return {"items": imgswap.catalog(),
            "default": str(cfg.get("default_imgswap_model") or "h3img_pure"),
            "denoise": {"min": imgswap.DENOISE_MIN, "max": imgswap.DENOISE_MAX}}

@app.post("/api/imgswap/check")
def api_imgswap_check(body: dict = Body(...)) -> dict[str, Any]:
    """提交前檢查:原圖/新人/遮罩是否齊全 + 必填欄位(不拋錯,回問題清單)。"""
    problems: list[str] = []
    try:
        imgswap.normalize_params(dict(body or {}))
    except ValueError as exc:
        problems.append(str(exc))
    try:
        problems += imgswap.check_paths(dict(body or {}))["problems"]
    except Exception:
        pass
    return {"ok": not problems, "problems": problems}


@app.post("/api/preview-cmd")
def api_preview_cmd(body: dict = Body(...)) -> dict[str, Any]:
    try:
        return _probe(str(body.get("kind") or "video"), body.get("params") or body)
    except Exception as exc:
        return {"error": str(exc)}


@app.post("/api/terminal")
def api_terminal(body: dict = Body(...)) -> dict[str, Any]:
    """終端模式:--help/--version 同步執行直接回傳;render/refmod/quantize/serve/doctor 入列(raw 任務,SSE 日誌)。"""
    import shlex
    cmd = str(body.get("command") or "").strip()
    if not cmd:
        return {"error": "命令是空的"}
    try:
        args = shlex.split(cmd)
    except ValueError as exc:
        return {"error": f"解析失敗: {exc}"}
    if args and args[0].lower() in ("tela", "tela.exe"):
        args = args[1:]
    if not args:
        return {"error": "命令是空的"}
    if args[0] in ("--help", "-h", "--version") or args[-1] in ("--help", "-h"):
        return {"mode": "inline", "output": engine.run_engine_cmd(args, timeout=60)}
    if args[0] not in RAW_SUBCOMMANDS:
        return {"error": f"不支援的子命令:{args[0]}(可用:render/refmod/quantize/serve/doctor;查參數請加 --help)"}
    try:
        r = QUEUE.submit("raw", {"command": cmd})
    except Exception as exc:
        return {"error": str(exc)}
    return {"mode": "queued", "task_id": r["task_id"]}


@app.post("/api/generate/{kind}")
def api_generate(request: Request, kind: str, params: dict = Body(...)) -> dict[str, Any]:
    if kind not in ("video", "image", "imgswap", "swap", "upscale", "request", "colormatch", "depth"):
        return JSONResponse({"error": f"unknown kind {kind}"}, status_code=400)
    err = _require_perm(request, "submit_gpu")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    user = _user_of(request)
    try:
        if kind == "imgswap":
            params = imgswap.normalize_params(params)
        prompt = str(params.get("prompt") or "")
        if prompt.strip():
            library.prompt_note_submission(prompt, user)
        if int(params.get("batch_count") or 1) > 1 and kind in ("video", "image", "imgswap", "swap"):
            return {"tasks": QUEUE.submit_batch(kind, params, user)}
        return QUEUE.submit(kind, params, user)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


# ---------------------------------------------------------------------------
# Storyboard(官方 --shots @storyboard.json)
# ---------------------------------------------------------------------------
@app.get("/api/storyboard/template")
def api_storyboard_template() -> dict[str, Any]:
    return {"template": library.storyboard_template(),
            "fields": sorted(library.STORYBOARD_FIELDS)}


@app.post("/api/storyboard/validate")
def api_storyboard_validate(body: dict = Body(...)) -> dict[str, Any]:
    shots, errors = library.storyboard_validate(str(body.get("text") or ""))
    return {"shots": shots, "errors": errors, "ok": not errors}


@app.post("/api/storyboard/save")
def api_storyboard_save(body: dict = Body(...)) -> dict[str, Any]:
    try:
        shots, errors = library.storyboard_validate(str(body.get("text") or ""))
        if errors:
            return JSONResponse({"error": "分鏡驗證失敗", "details": errors}, status_code=400)
        return library.storyboard_write(shots, str(body.get("name") or ""))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


# ---------------------------------------------------------------------------
# tela serve(常駐 OpenAI 兼容伺服器;獨立於 render 佇列)
# ---------------------------------------------------------------------------
@app.get("/api/serve/status")
def api_serve_status() -> dict[str, Any]:
    return serve.status()


@app.post("/api/serve/start")
def api_serve_start(request: Request, body: dict = Body(default={})) -> dict[str, Any]:
    r = serve.start(dict(body or {}))
    logdb.log(_user_of(request), "serve", "serve_start",
              str(r.get("note") or r.get("error") or r), "info" if r.get("ok") or r.get("running") else "warn")
    return r


@app.post("/api/serve/stop")
def api_serve_stop(request: Request) -> dict[str, Any]:
    r = serve.stop()
    logdb.log(_user_of(request), "serve", "serve_stop", str(r.get("note") or r))
    return r


@app.get("/api/serve/logs")
def api_serve_logs(lines: int = 120) -> dict[str, Any]:
    return {"log": serve.logs(int(lines))}


# ---------------------------------------------------------------------------
# 更新檢查(系統設置 › 更新;GitHub release/tag,純 stdlib、無 GPU)
# ---------------------------------------------------------------------------
@app.get("/api/update/config")
def api_update_config() -> dict[str, Any]:
    cfg = get_config()
    ev, _raw = updater.engine_version()
    return {"app_url": cfg.get("update_app_url", ""), "engine_url": cfg.get("update_engine_url", ""),
            "app_version": app_version_live(), "engine_version": ev}


@app.get("/api/changelog")
def api_changelog() -> dict[str, Any]:
    """CHANGELOG.md 內容(系統設置 › 更新 › 更新日誌;只讀倉庫根這一份)。"""
    p = Path(__file__).resolve().parent / "CHANGELOG.md"
    try:
        return {"text": p.read_text(encoding="utf-8", errors="replace")[:200_000]}
    except OSError:
        return {"text": ""}


@app.post("/api/update/check")
def api_update_check(request: Request, body: dict = Body(...)) -> dict[str, Any]:
    target = "app" if str(body.get("target") or "") == "app" else "engine"
    url = str(body.get("url") or "").strip()
    if url:  # 記住使用者輸入的 URL
        update_config({"update_app_url" if target == "app" else "update_engine_url": url})
    try:
        r = updater.check(target, url)
    except Exception as exc:
        r = {"error": str(exc)}
    logdb.log(_user_of(request), "system", "update_check",
              f"{target} → {r.get('latest') or r.get('error')}",
              "info" if r.get("ok") else "warn")
    return r


@app.post("/api/update/engine_start")
def api_update_engine_start(request: Request, body: dict = Body(default={})) -> dict[str, Any]:
    r = updater.start_engine_update(str((body or {}).get("url") or ""))
    logdb.log(_user_of(request), "system", "engine_update_start",
              str(r.get("error") or f"{r.get('version')} ({r.get('asset')})"),
              "info" if r.get("ok") else "warn")
    return r


@app.get("/api/update/engine_status")
def api_update_engine_status() -> dict[str, Any]:
    return updater.engine_status()


@app.post("/api/imgswap/mask-whole")
def api_imgswap_mask_whole(body: dict = Body(...)) -> Any:
    """全幅遮罩(等於全域重繪):依原圖尺寸生成全白遮罩 PNG。"""
    try:
        src = str(body.get("image_path") or "").strip()
        p = Path(src)
        if not p.is_file():
            p = UPLOADS_DIR / Path(src).name
        if not p.is_file():
            return JSONResponse({"error": f"找不到原圖: {src}"}, status_code=400)
        info = engine.probe_media(p)
        W, H = int(info.get("w") or 0), int(info.get("h") or 0)
        if not (W and H):
            return JSONResponse({"error": "原圖尺寸讀取失敗"}, status_code=400)
        out = UPLOADS_DIR / f"{p.stem}_maskall_{int(time.time())}.png"
        proc = subprocess.run(
            ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
             "-i", "-", "-frames:v", "1", str(out)],
            input=bytes([255, 255, 255]) * W * H, capture_output=True, timeout=180,
            env=engine.engine_env(), creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if not out.is_file() or out.stat().st_size == 0:
            return JSONResponse({"error": "遮罩產生失敗"}, status_code=400)
        return {"path": str(out), "url": f"/uploads/{out.name}", "name": out.name}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/imgswap/face-mask")
def api_imgswap_face_mask(body: dict = Body(...)) -> Any:
    """原圖 → 矩形遮罩(白=重繪、黑=保留)。rawvideo 直送 ffmpeg 編 PNG(相容老舊 ffmpeg,免 Pillow/OpenCV)。"""
    try:
        src = str(body.get("image_path") or "").strip()
        p = Path(src)
        if not p.is_file():
            p = UPLOADS_DIR / Path(src).name
        if not p.is_file():
            return JSONResponse({"error": f"找不到原圖: {src}"}, status_code=400)
        info = engine.probe_media(p)
        W, H = int(info.get("w") or 0), int(info.get("h") or 0)
        if not (W and H):
            return JSONResponse({"error": "原圖尺寸讀取失敗"}, status_code=400)
        x = max(0, min(W, int(body.get("x") or 0)))
        y = max(0, min(H, int(body.get("y") or 0)))
        w = max(0, min(W - x, int(body.get("w") or 0)))
        h = max(0, min(H - y, int(body.get("h") or 0)))
        if w <= 0 or h <= 0:
            return JSONResponse({"error": "矩形寬高需 > 0(且不能超出原圖)"}, status_code=400)
        out = UPLOADS_DIR / f"{p.stem}_mask_{int(time.time())}.png"
        row_black = bytes([0, 0, 0]) * W
        row_box = (bytes([0, 0, 0]) * x + bytes([255, 255, 255]) * w
                   + bytes([0, 0, 0]) * (W - x - w))
        buf = bytearray()
        for yy in range(H):
            buf += row_box if y <= yy < y + h else row_black
        proc = subprocess.run(
            ["ffmpeg", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
             "-i", "-", "-frames:v", "1", str(out)],
            input=bytes(buf), capture_output=True, timeout=180, env=engine.engine_env(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if not out.is_file() or out.stat().st_size == 0:
            return JSONResponse({"error": "遮罩產生失敗(ffmpeg)"}, status_code=400)
        return {"path": str(out), "url": f"/uploads/{out.name}", "name": out.name, "w": W, "h": H}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


# ---------------------------------------------------------------------------
# 圖片編輯(🖌 工具台):探測 / 比例清單 / 提交 / 讀取
# ---------------------------------------------------------------------------
@app.post("/api/imgedit/probe")
def api_imgedit_probe(body: dict = Body(...)) -> Any:
    """圖片規格 + 最接近的主流比例。"""
    try:
        p = Path(str(body.get("image_path") or "").strip())
        if not p.is_file():
            p = UPLOADS_DIR / Path(str(body.get("image_path") or "")).name
        if not p.is_file():
            return JSONResponse({"error": "找不到圖片"}, status_code=400)
        return imgedit_mod.probe(p)
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.get("/api/imgedit/ratios")
def api_imgedit_ratios() -> dict[str, Any]:
    return {"items": imgedit_mod.RATIOS, "pixels": imgedit_mod.PIXELS,
            "watermark_modes": list(imgedit_mod.WATERMARK_MODES.keys())}


@app.post("/api/imgedit")
def api_imgedit_submit(request: Request, body: dict = Body(...)) -> Any:
    """提交圖片編輯(非同步 kind=imgedit):ops 依序套用;或 ratio/mode/target_w/target_h 簡化欄位。"""
    try:
        src = str(body.get("image_path") or "").strip()
        if not src:
            raise ValueError("請選擇圖片")
        p = Path(src)
        if not p.is_file():
            p = UPLOADS_DIR / Path(src).name
        if not p.is_file():
            raise ValueError(f"找不到圖片: {src}")
        ops = body.get("ops") if isinstance(body.get("ops"), list) else []
        if not ops and not (body.get("ratio") or (body.get("target_w") and body.get("target_h"))):
            raise ValueError("沒有任何編輯操作(裁切/比例/縮放)")
        params = {"image_path": str(p), "ops": ops,
                  "ratio": str(body.get("ratio") or ""),
                  "mode": str(body.get("mode") or "cover"),
                  "long_edge": int(body.get("long_edge") or 0),
                  "target_w": int(body.get("target_w") or 0),
                  "target_h": int(body.get("target_h") or 0),
                  "ext": str(body.get("ext") or "png"),
                  "quality": int(body.get("quality") or 0),
                  "title": "圖片編輯 " + Path(p).name[:40],
                  "flow": "🖌 圖片編輯"}
        return QUEUE.submit("imgedit", params, _user_of(request))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/imgedit/{group}")
def api_imgedit_group(group: str) -> Any:
    g = Path(str(group)).name
    d = imgedit_mod.EDITS_DIR / g
    if not d.is_dir():
        return JSONResponse({"error": "找不到編輯結果"}, status_code=404)
    data: dict[str, Any] = {}
    jp = d / "edit.json"
    if jp.is_file():
        try:
            data = json.loads(jp.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            data = {}
    items = []
    for f in sorted(d.iterdir()):
        if f.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            continue
        items.append({"file": f.name, "dir": f"edits/{g}", "url": f"/edits/{g}/{f.name}",
                      "size_mb": round(f.stat().st_size / 1e6, 2)})
    return {"group": g, **data, "items": items}


# ---------------------------------------------------------------------------
# 視頻裁切(✂ 工具台):探測(含每幀時間)/ 提交多段剪切 / 讀取
# ---------------------------------------------------------------------------
@app.post("/api/clip/probe")
def api_clip_probe(body: dict = Body(...)) -> Any:
    """規格 + 每幀 PTS + 關鍵幀(前端時間軸縮放/逐幀移動用)。"""
    try:
        vp = str(body.get("video_path") or "").strip()
        p = Path(vp)
        if not p.is_file():
            base = {"videos": VIDEOS_DIR, "images": IMAGES_DIR, "swaps": SWAPS_DIR,
                    "upscale": UPSCALE_DIR, "uploads": UPLOADS_DIR, "downloads": ytdl.DL_ROOT,
                    "shots": shots_mod.SHOTS_DIR, "clips": clips_mod.CLIPS_DIR}.get(
                            vp.split("/")[0] if "/" in vp else "", OUTPUT_DIR)
            cand = base / Path(vp).name
            if cand.is_file():
                p = cand
        if not p.is_file():
            return JSONResponse({"error": f"找不到影片: {vp}"}, status_code=400)
        return clips_mod.probe(p)
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:400]}, status_code=400)


@app.post("/api/clip")
def api_clip_submit(request: Request, body: dict = Body(...)) -> Any:
    """提交多段裁切(非同步 kind=clipsplit):每段獨立輸出,可選合併。"""
    try:
        vp = str(body.get("video_path") or "").strip()
        if not vp:
            raise ValueError("請選擇影片")
        p = Path(vp)
        if not p.is_file():
            base = {"videos": VIDEOS_DIR, "images": IMAGES_DIR, "swaps": SWAPS_DIR,
                    "upscale": UPSCALE_DIR, "uploads": UPLOADS_DIR, "downloads": ytdl.DL_ROOT,
                    "shots": shots_mod.SHOTS_DIR, "clips": clips_mod.CLIPS_DIR}.get(
                            vp.split("/")[0] if "/" in vp else "", OUTPUT_DIR)
            cand = base / Path(vp).name
            if not cand.is_file():
                raise ValueError(f"找不到影片: {vp}")
            vp = str(cand)
        clips = body.get("clips") or []
        if not isinstance(clips, list) or not clips:
            raise ValueError("至少要有一段(左右手柄設定起訖)")
        clean = []
        for c in clips:
            if not isinstance(c, dict):
                continue
            try:
                st = float(c.get("start") or 0)
                en = float(c.get("end") or 0)
            except (TypeError, ValueError):
                continue
            if en - st < 0.02:
                continue
            clean.append({"name": str(c.get("name") or ""), "start": st, "end": en})
        if not clean:
            raise ValueError("所有片段的長度都為 0(請拉開左右手柄)")
        params = {"video_path": vp, "clips": clean,
                  "codec": str(body.get("codec") or "h264"),
                  "crf": int(body.get("crf") or 18),
                  "merge": bool(body.get("merge")),
                  "merge_name": str(body.get("merge_name") or "merged"),
                  "title": "視頻裁切 " + Path(vp).name[:40],
                  "flow": "✂ 視頻裁切"}
        return QUEUE.submit("clipsplit", params, _user_of(request))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/clip/{group}")
def api_clip_group(group: str) -> Any:
    g = Path(str(group)).name
    d = clips_mod.CLIPS_DIR / g
    if not d.is_dir():
        return JSONResponse({"error": "找不到裁切組"}, status_code=404)
    data: dict[str, Any] = {}
    jp = d / "clips.json"
    if jp.is_file():
        try:
            data = json.loads(jp.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            data = {}
    items = []
    for f in sorted(d.glob("*.mp4")):
        items.append({"file": f.name, "dir": f"clips/{g}", "name": f.stem,
                      "size_mb": round(f.stat().st_size / 1e6, 2),
                      "url": f"/clips/{g}/{f.name}",
                      "thumb": f"/api/thumb?dir=clips%2F{g}&file={f.name}"})
    return {"group": g, **data, "items": items}


# ---------------------------------------------------------------------------
# 鏡頭拆分(🎬 工具台):探測 / 提交
# ---------------------------------------------------------------------------
@app.post("/api/shots/probe")
def api_shots_probe(body: dict = Body(...)) -> Any:
    """ffprobe + 場景分數預覽(回切點與預估鏡數;可先調門檻再提交)。"""
    try:
        vp = str(body.get("video_path") or "").strip()
        p = Path(vp)
        if not p.is_file():
            base = {"videos": VIDEOS_DIR, "images": IMAGES_DIR, "swaps": SWAPS_DIR,
                    "upscale": UPSCALE_DIR, "uploads": UPLOADS_DIR, "downloads": ytdl.DL_ROOT,
                    "shots": shots_mod.SHOTS_DIR}.get(vp.split("/")[0], OUTPUT_DIR)
            cand = base / Path(vp).name
            if cand.is_file():
                p = cand
        if not p.is_file():
            return JSONResponse({"error": f"找不到影片: {vp}"}, status_code=400)
        info = shots_mod.probe(p)
        scores = shots_mod.scene_scores(p) if body.get("analyze", True) else []
        th = float(body.get("threshold") or 0.30)
        mins = float(body.get("min_shot_seconds") or 0.6)
        maxs = int(body.get("max_shots") or 80)
        cuts = shots_mod.find_cuts(scores, info["fps"], threshold=th, min_shot_seconds=mins, max_shots=maxs) if scores else []
        # 切點前後 0.1s 的畫面差異,讓 UI 能一眼判斷切點是否準(高分=真的場景切換)
        if scores and cuts and body.get("verify", True):
            import numpy as _np
            def _mad_at(t: float) -> float:
                cmd = [shots_mod._ff(), "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(p),
                       "-frames:v", "1", "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"]
                a = shots_mod._run(cmd, timeout=60).stdout
                cmd2 = [shots_mod._ff(), "-v", "error", "-ss", f"{max(0.0, t - 0.12):.3f}", "-i", str(p),
                        "-frames:v", "1", "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"]
                b = shots_mod._run(cmd2, timeout=60).stdout
                if not a or not b or len(a) != len(b):
                    return 0.0
                return round(float(_np.frombuffer(a, dtype=_np.uint8).astype(_np.int16).__sub__(
                    _np.frombuffer(b, dtype=_np.uint8)).__abs__().mean()), 1)
            info["cut_scores"] = [{"t": c, "mad": _mad_at(c)} for c in cuts[:60]]
        cut_scores = info.pop("cut_scores", None)
        return {"video": info, "cuts": cuts, "cut_scores": cut_scores, "scenes_scored": len(scores),
                "shot_count": len(cuts) + 1 if scores else None,
                "threshold": th, "min_shot_seconds": mins,
                "score_stats": ({"max": round(max(scores), 3),
                                 "p90": round(sorted(scores)[int(len(scores) * 0.9)], 3),
                                 "p95": round(sorted(scores)[int(len(scores) * 0.95)], 3)}
                                if scores else None)}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:400]}, status_code=400)


@app.post("/api/shots")
def api_shots_submit(request: Request, body: dict = Body(...)) -> Any:
    """提交鏡頭拆分(非同步 kind=shotsplit;純 CPU,可與 GPU 任務並行)。"""
    try:
        vp = str(body.get("video_path") or "").strip()
        if not vp:
            raise ValueError("請選擇影片")
        p = Path(vp)
        if not p.is_file():
            base = {"videos": VIDEOS_DIR, "images": IMAGES_DIR, "swaps": SWAPS_DIR,
                    "upscale": UPSCALE_DIR, "uploads": UPLOADS_DIR, "downloads": ytdl.DL_ROOT,
                    "shots": shots_mod.SHOTS_DIR}.get(vp.split("/")[0], OUTPUT_DIR)
            cand = base / Path(vp).name
            if not cand.is_file():
                raise ValueError(f"找不到影片: {vp}")
            vp = str(cand)
        params = {"video_path": vp,
                  "threshold": float(body.get("threshold") or 0.30),
                  "min_shot_seconds": float(body.get("min_shot_seconds") or 0.6),
                  "max_shots": int(body.get("max_shots") or 80),
                  "codec": str(body.get("codec") or "h264"),
                  "cuts": body.get("cuts") or [],
                  "equal_segments": int(body.get("equal_segments") or 0),
                  "copy_fallback": bool(body.get("copy_fallback", True)),
                  "crf": int(body.get("crf") or 18),
                  "pad_seconds": float(body.get("pad_seconds") or 0.0),
                  "title": "鏡頭拆分 " + Path(vp).name[:50],
                  "flow": "🎬 鏡頭拆分"}
        return QUEUE.submit("shotsplit", params, _user_of(request))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/shots/{group}")
def api_shots_group(group: str) -> Any:
    """讀回一組鏡頭(shots/<group>/shots.json + 檔案)。"""
    g = Path(str(group)).name
    d = shots_mod.SHOTS_DIR / g
    if not d.is_dir():
        return JSONResponse({"error": "找不到鏡頭組"}, status_code=404)
    js = d / "shots.json"
    data: dict[str, Any] = {}
    if js.is_file():
        try:
            data = json.loads(js.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            data = {}
    items = []
    for f in sorted(d.glob("shot_*.*")):
        if f.suffix.lower() not in (".mp4", ".mkv", ".mov", ".webm"):
            continue
        items.append({"file": f.name, "dir": f"shots/{g}", "name": f.stem,
                      "size_mb": round(f.stat().st_size / 1e6, 2),
                      "url": f"/shots/{g}/{f.name}",
                      "thumb": f"/api/thumb?dir=shots%2F{g}&file={f.name}"})
    return {"group": g, **data, "items": items}


# ---------------------------------------------------------------------------
# 媒體下載器(🌐 工具台):yt-dlp 狀態 / 解析 / 資料夾 / 提交
# ---------------------------------------------------------------------------
@app.get("/api/ytdl/status")
def api_ytdl_status() -> dict[str, Any]:
    return ytdl.status()


@app.get("/api/ytdl/folders")
def api_ytdl_folders(request: Request) -> dict[str, Any]:
    try:
        return ytdl.list_folders(_user_of(request))
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/ytdl/probe")
def api_ytdl_probe(body: dict = Body(...)) -> Any:
    """yt-dlp 解析(不寫盤):標題/片長/上傳者/最高畫質/縮圖。"""
    try:
        url = str(body.get("url") or "")
        if ytdl.is_douyin(url) and not ytdl._playwright_ready():
            return JSONResponse({"error": "抖音下載需要無頭瀏覽器:pip install playwright && playwright install chromium"}, status_code=400)
        return ytdl.probe(url, str(body.get("js_runtime") or ""))
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:400]}, status_code=400)


@app.post("/api/ytdl")
def api_ytdl_submit(request: Request, body: dict = Body(...)) -> Any:
    """提交下載(非同步 kind=dlurl,佇列內與 GPU 任務序執行;進度在佇列頁)。"""
    try:
        raw = str(body.get("url") or "").strip()
        if not raw:
            raise ValueError("請輸入 URL 或貼上分享文案")
        url = ytdl.coerce_url(raw)          # 自動從整段分享文案抽出連結
        if not re.match(r"^(https?://|www[.])", url, re.I):
            raise ValueError("找不到可下載的連結(請貼網址或含網址的分享文案)")
        dest = str(body.get("dest") or "downloads").strip()
        ytdl._safe_dir(dest)  # 驗證在 outputs/ 之下
        params = {"url": url, "dest": dest,
                  "format": str(body.get("format") or "best"),
                  "playlist": bool(body.get("playlist")),
                  "subtitle": bool(body.get("subtitle")),
                  "cookie_file": str(body.get("cookie_file") or ""),
                  "proxy": str(body.get("proxy") or ""),
                  "js_runtime": str(body.get("js_runtime") or ""),
                  "title": str(body.get("title") or "下載 " + url[:60]),
                  "flow": "🌐 影片下載"}
        return QUEUE.submit("dlurl", params, _user_of(request))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.post("/api/ytdl/mkdir")
def api_ytdl_mkdir(body: dict = Body(...)) -> Any:
    """在 outputs/ 之下建資料夾(下載器「＋新資料夾」用;只允許 outputs/downloads 內)。"""
    try:
        rel = str(body.get("rel") or "").strip().replace("\\", "/")
        if not rel or ".." in rel:
            raise ValueError("路徑不合法")
        if not rel.startswith("downloads/") and rel != "downloads":
            raise ValueError("新資料夾只能建在 downloads/ 之下")
        d = ytdl._safe_dir(rel)
        d.mkdir(parents=True, exist_ok=True)
        return {"ok": True, "rel": rel, "abs": str(d)}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/ytdl/open")
def api_ytdl_open(body: dict = Body(...)) -> dict[str, Any]:
    """在檔案總管打開下載資料夾(限制在 outputs/ 內)。"""
    try:
        rel = str(body.get("dest") or "downloads").strip()
        d = ytdl._safe_dir(rel)
        d.mkdir(parents=True, exist_ok=True)
        import subprocess as _sp
        _sp.Popen(["explorer", str(d)])
        return {"opened": True, "path": str(d)}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


# ---------------------------------------------------------------------------
# 視頻轉文字(🎥 工具台):規格/提交/讀取(與生成頁帶回)
# ---------------------------------------------------------------------------
@app.post("/api/vid2txt/probe")
def api_vid2txt_probe(body: dict = Body(...)) -> Any:
    """ffprobe 規格 + 推薦抽樣點/分窗(不抽格、不打 LLM、不佔 GPU)。"""
    try:
        vp = str(body.get("video_path") or "").strip()
        p = Path(vp)
        if not p.is_file():
            base = {"videos": VIDEOS_DIR, "images": IMAGES_DIR, "swaps": SWAPS_DIR,
                    "upscale": UPSCALE_DIR, "uploads": UPLOADS_DIR,
                    "vid2txt": vid2txt.VID2TXT_DIR}.get(vp.split("/")[0], OUTPUT_DIR)
            cand = base / Path(vp).name
            if cand.is_file():
                p = cand
        if not p.is_file():
            return JSONResponse({"error": f"找不到影片: {vp}"}, status_code=400)
        info = vid2txt.probe_video(p)
        cfg = get_config()
        ws = float(body.get("window_seconds") or cfg.get("vid2txt_window_seconds") or 5.0)
        maxf = int(body.get("max_frames") or cfg.get("vid2txt_max_frames") or 12)
        pts = vid2txt.plan_sample_points(info, maxf, ws)
        windows = max(1, math.ceil(info["duration"] / max(1.0, ws)))
        snaps = {}
        for k in range(0, 18):
            if 17 * k + 5 >= info["duration"] * info.get("fps", 24.8):
                snaps["aligned_seconds"] = round((17 * k + 5) / (info.get("fps") or 24.8), 2)
                snaps["frames"] = 17 * k + 5
                break
        return {"video": info, "window_seconds": ws, "windows": windows,
                "sample_points": pts, "aligned": snaps}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/vid2txt")
def api_vid2txt_submit(request: Request, body: dict = Body(...)) -> Any:
    """提交視頻轉文字(非同步 kind=vid2txt;完成後在 /api/vid2txt/result/{id} 取結果)。"""
    try:
        params = dict(body or {})
        if not str(params.get("text_content") or "").strip():
            vp = str(params.get("video_path") or "").strip()
            if not vp:
                raise ValueError("請選擇影片或提供 text_content")
            if not Path(vp).is_file():
                raise ValueError(f"找不到影片: {vp}")
        params.setdefault("title", "視頻轉文字 " + Path(str(params.get("video_path") or "text")).name)
        user = _user_of(request)
        return QUEUE.submit("vid2txt", params, user)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/vid2txt/result/{task_id}")
def api_vid2txt_result(task_id: str) -> Any:
    """讀回轉文字結果:英文提示詞 / 中文譯本 / 結構化 JSON / 原文可視化。"""
    safe = Path(str(task_id)).name
    base = vid2txt.VID2TXT_DIR / f"v2t_{safe}"
    txt = base.with_suffix(".txt")
    if not txt.is_file():
        return JSONResponse({"error": "尚無結果(任務未完成或失敗)"}, status_code=404)
    prompt = txt.read_text(encoding="utf-8", errors="replace")
    zt = base.with_name(base.name + "_zh.txt")
    zh = zt.read_text(encoding="utf-8", errors="replace") if zt.is_file() else ""
    js = base.with_suffix(".json")
    structure: dict[str, Any] = {}
    if js.is_file():
        try:
            structure = json.loads(js.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            structure = {}
    return {"task_id": safe, "out_rel": f"vid2txt/{txt.name}", "prompt": prompt, "zh": zh,
            "structure": structure, "beats": len([b for b in prompt.split(" || ") if b.strip()]),
            "chars": len(prompt), "check": vid2txt.same_check(prompt)}


@app.post("/api/vid2txt/apply")
def api_vid2txt_apply(body: dict = Body(...)) -> dict[str, Any]:
    """把結果套進生成頁:回建議的 seconds / aspect / frames(前端直接填)。"""
    dur = float(body.get("duration") or 0)
    aspect = str(body.get("aspect") or "").strip()
    fps = float(body.get("fps") or 24.8)
    # 對齊 17k+5(與前端 snapFrames 同式,但用原片 fps 值)
    k = max(1, int(round((dur * fps - 5) / 17)))
    frames = 17 * k + 5
    return {"ok": True, "seconds": round(frames / fps, 2), "frames": frames,
            "aspect": aspect or "16:9",
            "note": "已依原片時長對齊 17k+5;窗數/分窗請在生成頁依需要設定"}


@app.post("/api/extract-first-frame")
def api_extract_first_frame(body: dict = Body(...)) -> Any:
    """影片 → 首幀 PNG(工具台「圖片換人」可把影片原圖抽成靜態圖;ffmpeg,非 GPU)。"""
    try:
        vp = str(body.get("video_path") or "").strip()
        p = Path(vp)
        if not p.is_file():
            base = {"videos": VIDEOS_DIR, "images": IMAGES_DIR, "swaps": SWAPS_DIR,
                    "upscale": UPSCALE_DIR, "uploads": UPLOADS_DIR}.get(vp.split("/")[0], OUTPUT_DIR)
            cand = base / Path(vp).name
            if cand.is_file():
                p = cand
        if not p.is_file():
            return JSONResponse({"error": f"找不到影片: {vp}"}, status_code=400)
        out = UPLOADS_DIR / (p.stem + "_first.png")
        subprocess.run(["ffmpeg", "-y", "-i", str(p), "-frames:v", "1", "-update", "1", str(out)],
                       capture_output=True, timeout=120, env=engine.engine_env(),
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if not out.is_file() or out.stat().st_size == 0:
            return JSONResponse({"error": "抽取首幀失敗"}, status_code=400)
        return {"path": str(out), "rel": f"uploads/{out.name}", "url": f"/uploads/{out.name}"}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/extract-last-frame")
def api_extract_frame(body: dict = Body(...)) -> dict[str, Any]:
    try:
        vp = str(body.get("video_path") or "")
        p = Path(vp)
        if not p.is_file():
            base = {"videos": VIDEOS_DIR, "images": IMAGES_DIR, "swaps": SWAPS_DIR,
                    "upscale": UPSCALE_DIR, "uploads": UPLOADS_DIR}.get(vp.split("/")[0], OUTPUT_DIR)
            cand = base / Path(vp).name
            if cand.is_file():
                p = cand
        return QUEUE.submit("frame", {"video_path": str(p), "title": f"尾幀 {p.name}"})
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


# ---------------------------------------------------------------------------
# 視頻轉深度(🧰 工具台):規格 / 提交 / 結果(深度影片可直接當生成頁 --control)
# ---------------------------------------------------------------------------
def _resolve_input_video(vp: str) -> Path:
    """接受絕對路徑或 outputs/ 內相對路徑(與其它工具一致)。"""
    p = Path(str(vp or "").strip())
    if p.is_file():
        return p
    base = {"videos": VIDEOS_DIR, "images": IMAGES_DIR, "swaps": SWAPS_DIR,
            "upscale": UPSCALE_DIR, "uploads": UPLOADS_DIR, "colormatch": COLORMATCH_DIR,
            "depth": DEPTH_DIR, "media": MEDIA_DIR}.get(str(vp).split("/")[0], OUTPUT_DIR)
    cand = base / Path(str(vp)).name
    if cand.is_file():
        return cand
    raise FileNotFoundError(str(vp))


@app.post("/api/depth/probe")
def api_depth_probe(body: dict = Body(...)) -> Any:
    """ffprobe 規格 + 預估關鍵幀數 / 預估耗時(不推理、不佔 GPU)。"""
    try:
        from kietela import depth as depth_mod
        p = _resolve_input_video(str(body.get("video_path") or ""))
        info = depth_mod.probe(p)
        every = max(1, int(body.get("every") or 1))
        cfg = get_config()
        res = int(body.get("res") or cfg.get("depth_input_res") or 518)
        keys = max(1, -(-info["frames"] // every))
        # 實測基準(RTX 4090 機器 CPU:Small 392px 約 0.35s/幀、518px 約 0.45s/幀)
        est = round(keys * (0.30 if res <= 392 else 0.45 if res <= 518 else 0.8) + 3, 1)
        return {"video": info, "every": every, "keyframes": keys, "res": res,
                "model": str(body.get("model") or cfg.get("depth_model") or ""),
                "est_seconds": est,
                "note": "單目逐幀深度(無時序一致性);every>1 以關鍵幀補值加速"}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/depth")
def api_depth_submit(request: Request, body: dict = Body(...)) -> Any:
    """提交視頻轉深度(非同步 kind=depth;純 CPU,可與 GPU 任務並行)。"""
    try:
        from kietela import depth as depth_mod
        params = dict(body or {})
        p = _resolve_input_video(str(params.get("input_path") or params.get("video_path") or ""))
        info = depth_mod.probe(p)
        params["input_path"] = str(p)
        params["frames"] = info["frames"]
        params.setdefault("title", "視頻轉深度 " + p.name)
        params.setdefault("flow", "🕳 視頻轉深度")
        user = _user_of(request)
        return QUEUE.submit("depth", params, user)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/depth/result/{task_id}")
def api_depth_result(task_id: str) -> Any:
    safe = Path(str(task_id)).name
    mp4 = DEPTH_DIR / f"depth_{safe}.mp4"
    if not mp4.is_file():
        return JSONResponse({"error": "尚無結果(任務未完成或失敗)"}, status_code=404)
    meta: dict[str, Any] = {}
    mj = mp4.with_suffix(".meta.json")
    if mj.is_file():
        try:
            meta = json.loads(mj.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            meta = {}
    poster = mp4.with_name(mp4.stem + "_first.png")
    return {"task_id": safe, "out_rel": f"depth/{mp4.name}", "url": f"/depth/{mp4.name}",
            "poster": f"/depth/{poster.name}" if poster.is_file() else "",
            "computed": meta.get("computed") or {}, "params": meta.get("params") or {}}


# ---------------------------------------------------------------------------
# 佇列 / 任務 / 日誌
# ---------------------------------------------------------------------------
@app.get("/api/task/{task_id}")
def api_task(task_id: str) -> Any:
    t = QUEUE.get_task(task_id)
    return t if t else JSONResponse({"error": "not found"}, status_code=404)


@app.post("/api/task/{task_id}/cancel")
def api_task_cancel(task_id: str) -> dict[str, Any]:
    return {"cancelled": QUEUE.cancel(task_id)}


@app.get("/api/logs/full/{task_id}")
def api_logs_full(task_id: str) -> dict[str, Any]:
    return {"log": QUEUE.full_log(task_id)}


@app.get("/api/logs/stream/{task_id}")
async def api_logs_stream(task_id: str):
    async def gen():
        sent = 0
        while True:
            t = QUEUE.get_task(task_id)
            if not t:
                yield "event: end\ndata: task gone\n\n"
                return
            tail = t["log_tail"]
            if len(tail) > sent:
                for line in tail[sent:]:
                    yield f"data: {json.dumps(line, ensure_ascii=False)}\n\n"
                sent = len(tail)
            if t["status"] in ("done", "failed", "cancelled"):
                yield f"event: end\ndata: {t['status']}\n\n"
                return
            await asyncio.sleep(0.7)
    return StreamingResponse(gen(), media_type="text/event-stream")


@app.get("/api/queue")
def api_queue(limit: int = 80) -> dict[str, Any]:
    return {"tasks": QUEUE.list_tasks(limit), "counts": QUEUE.counts()}


@app.post("/api/queue/pause")
def api_queue_pause(body: dict = Body(default={})) -> dict[str, Any]:
    return {"paused": QUEUE.set_paused(bool(body.get("paused", True)))}


@app.post("/api/queue/{task_id}/reorder")
def api_queue_reorder(task_id: str, body: dict = Body(...)) -> dict[str, Any]:
    return {"moved": QUEUE.reorder(task_id, str(body.get("direction", "down")))}


@app.delete("/api/queue/{task_id}")
def api_queue_delete(task_id: str) -> dict[str, Any]:
    return {"deleted": QUEUE.delete_queued(task_id)}


@app.post("/api/history/clear")
def api_history_clear(request: Request) -> dict[str, Any]:
    n = QUEUE.clear_history()
    logdb.log(_user_of(request), "queue", "history_cleared", f"清除已完成任務歷史 {n} 筆")
    return {"cleared": n}


# ---------------------------------------------------------------------------
# 系統日誌(所有使用者操作:登入/任務/設定/錯誤…;落庫 kietela_auth.db.events)
# ---------------------------------------------------------------------------
@app.get("/api/logs")
def api_logs(q: str = "", kind: str = "", level: str = "", user: str = "",
             limit: int = 200, offset: int = 0, order: str = "desc") -> dict[str, Any]:
    return logdb.query(q=q, kind=kind, level=level, user=user,
                       limit=limit, offset=offset, order=order)


@app.post("/api/logs/clear")
def api_logs_clear(request: Request) -> dict[str, Any]:
    n = logdb.clear_events()
    logdb.log(_user_of(request), "sys", "logs_cleared", f"清空系統日誌 {n} 筆")
    return {"cleared": n}


# ---------------------------------------------------------------------------
# 媒體庫 / 上傳 / 資料夾
# ---------------------------------------------------------------------------
@app.get("/api/gallery")
def api_gallery(request: Request, kind: str = "all", limit: int = 120) -> dict[str, Any]:
    return {"items": library.gallery(kind, limit, _user_of(request))}


@app.get("/api/thumb")
def api_thumb(dir: str = "videos", file: str = "") -> Any:
    """影片縮圖(ffmpeg 按需產生 JPG 並快取於 outputs/thumbs/;img 標籤用 ?token= 通過鑑權)。"""
    p = library.ensure_thumb(dir, file)
    if p is None:
        return JSONResponse({"error": "no thumb"}, status_code=404)
    return FileResponse(p, media_type="image/jpeg",
                        headers={"Cache-Control": "public, max-age=604800"})


@app.get("/api/gallery/detail")
def api_gallery_detail(request: Request, dir: str = "", file: str = "") -> Any:
    d = library.work_detail(dir, file, _user_of(request))
    if d is None:
        return JSONResponse({"error": "作品不存在或不屬於你"}, status_code=404)
    return d


@app.post("/api/gallery/delete")
def api_gallery_delete(request: Request, body: dict = Body(...)) -> Any:
    d, f = str(body.get("dir", "")), str(body.get("file", ""))
    if not _may_touch(request, d, f):
        return JSONResponse({"error": "只能刪除自己的作品"}, status_code=403)
    try:
        ok = library.delete_output(d, f)
    except PermissionError:
        return JSONResponse({"error": f"檔案正被占用,請稍後再刪:{Path(f).name}"}, status_code=409)
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)
    if ok:
        logdb.log(_user_of(request), "works", "work_deleted", f"{d}/{f}")
    return {"deleted": ok}


@app.post("/api/gallery/delete-many")
def api_gallery_delete_many(request: Request, body: dict = Body(...)) -> dict[str, Any]:
    items = [it for it in list(body.get("items") or [])
             if _may_touch(request, str(it.get("dir", "")), str(it.get("file", "")))]
    n = library.delete_many(items)
    if n:
        logdb.log(_user_of(request), "works", "works_deleted", f"批次刪除 {n} 個作品")
    return {"deleted": n}


def _may_touch(request: Request, dir_name: str, file_name: str) -> bool:
    """auth 關閉 → 全可操作;開啟 → 擁有者本人,或有 delete_works 權限的管理者。"""
    if not auth.auth_enabled():
        return True
    me = userdata.resolve(_user_of(request))
    if auth.has_perm(me, "delete_works") and me != userdata.ensure_owner(dir_name, Path(str(file_name)).name):
        return True
    return userdata.ensure_owner(dir_name, Path(str(file_name)).name) == me


@app.post("/api/open-folder")
def api_open_folder(body: dict = Body(...)) -> dict[str, Any]:
    return {"opened": library.open_folder(str(body.get("path", "")))}


@app.post("/api/upload")
async def api_upload(files: list[UploadFile] = File(...)) -> dict[str, Any]:
    out = []
    for f in files:
        data = await f.read()
        if len(data) > 500 * 1024 * 1024:
            continue
        out.append(library.save_upload(f.filename or "file", data))
    return {"items": out}


# ---------------------------------------------------------------------------
# 個人倉庫 › 媒體(每用戶檔案庫:資料夾樹 / 上傳 / 移動 / 複製 / 刪除 / 改名)
# ---------------------------------------------------------------------------
@app.get("/api/media")
def api_media_list(request: Request, dir: str = "") -> dict[str, Any]:
    try:
        return library.media_list(_user_of(request), dir)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/media/tree")
def api_media_tree(request: Request) -> dict[str, Any]:
    return {"tree": library.media_tree(_user_of(request))}


@app.post("/api/media/upload")
async def api_media_upload(request: Request, dir: str = Form(""),
                          files: list[UploadFile] = File(...)) -> dict[str, Any]:
    out = []
    for f in files:
        data = await f.read()
        if len(data) > 500 * 1024 * 1024:
            continue
        try:
            out.append(library.media_save(_user_of(request), dir, f.filename or "file", data))
        except Exception as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
    logdb.log(_user_of(request), "repo", "media_upload", f"{len(out)} → /{dir}")
    return {"items": out}


@app.post("/api/media/mkdir")
def api_media_mkdir(request: Request, body: dict = Body(...)) -> dict[str, Any]:
    try:
        return library.media_mkdir(_user_of(request), str(body.get("dir") or ""),
                                   str(body.get("name") or ""))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.post("/api/media/rename")
def api_media_rename(request: Request, body: dict = Body(...)) -> dict[str, Any]:
    try:
        return library.media_rename(_user_of(request), str(body.get("path") or ""),
                                    str(body.get("name") or ""))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.post("/api/media/delete")
def api_media_delete(request: Request, body: dict = Body(...)) -> dict[str, Any]:
    r = library.media_delete(_user_of(request), [str(x) for x in body.get("paths") or []])
    logdb.log(_user_of(request), "repo", "media_delete", str(r.get("deleted")))
    return r


@app.post("/api/media/move")
def api_media_move(request: Request, body: dict = Body(...)) -> dict[str, Any]:
    try:
        r = library.media_move(_user_of(request), [str(x) for x in body.get("paths") or []],
                               str(body.get("dest") or ""), bool(body.get("copy")))
        logdb.log(_user_of(request), "repo", "media_move",
                  f"{'copy' if body.get('copy') else 'move'} {len(r.get('moved') or [])} → /{body.get('dest') or ''}")
        return r
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


# ---------------------------------------------------------------------------
# 提示詞庫 / 工作流卡
# ---------------------------------------------------------------------------
@app.get("/api/prompts")
def api_prompts(request: Request) -> dict[str, Any]:
    return library.prompts_get(_user_of(request))


@app.post("/api/prompts")
def api_prompts_save(request: Request, body: dict = Body(...)) -> dict[str, Any]:
    return library.prompt_save(str(body.get("kind", "saved")),
                               str(body.get("text", "")), str(body.get("label", "")),
                               _user_of(request),
                               en=str(body.get("en") or ""), zh=str(body.get("zh") or ""),
                               refmods=body.get("refmods"))


@app.delete("/api/prompts/{kind}/{pid}")
def api_prompts_delete(request: Request, kind: str, pid: str) -> dict[str, Any]:
    return {"deleted": library.prompt_delete(kind, pid, _user_of(request))}


@app.put("/api/prompts/{kind}/{pid}")
def api_prompts_update(request: Request, kind: str, pid: str, body: dict = Body(...)) -> Any:
    it = library.prompt_update(kind, pid, str(body.get("text") or ""),
                              body.get("label") if "label" in body else None,
                              _user_of(request),
                              en=body.get("en") if "en" in body else None,
                              zh=body.get("zh") if "zh" in body else None)
    return it or JSONResponse({"error": "not found"}, status_code=404)


@app.get("/api/recipes")
def api_recipes(request: Request) -> dict[str, Any]:
    return {"items": library.recipes_get(_user_of(request))}


@app.post("/api/recipes")
def api_recipes_save(request: Request, body: dict = Body(...)) -> dict[str, Any]:
    return library.recipe_save(body, _user_of(request))


@app.delete("/api/recipes/{rid}")
def api_recipes_delete(request: Request, rid: str) -> dict[str, Any]:
    return {"deleted": library.recipe_delete(rid, _user_of(request))}


@app.post("/api/recipes/parse-comfy")
def api_recipes_comfy(body: dict = Body(...)) -> dict[str, Any]:
    return library.recipe_from_comfy(body.get("workflow"))


# ---------------------------------------------------------------------------
# RefMod / 量化 / 下載
# ---------------------------------------------------------------------------
@app.post("/api/refmods/{name}/meta")
def api_refmod_patch_meta(request: Request, name: str, body: dict = Body(...)) -> Any:
    """編輯 RefMod 參數(只改 safetensors 標頭,張量不動):label/description/concept_type/tags/retention。"""
    try:
        r = library.refmod_patch_meta(name, dict(body or {}))
        if r.get("ok"):
            logdb.log(_user_of(request), "repo", "refmod_meta_edit", name)
        return r
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/refmods/{name}/rename")
def api_refmod_rename(request: Request, name: str, body: dict = Body(...)) -> Any:
    try:
        r = library.refmod_rename(name, str(body.get("new_name") or ""))
        if r.get("ok"):
            logdb.log(_user_of(request), "repo", "refmod_rename", f"{name} → {r.get('name')}")
        return r
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/refmods/{name}/rebuild")
def api_refmod_rebuild(request: Request, name: str, body: dict = Body(...)) -> Any:
    """重新烘焙(改參考內容/音訊/影片/擷取設定):按 body 的 ref_items+flags 重新 compile,
    完成後若給 replace_name,則用新檔覆蓋舊檔(標頭與張量一起換新)。"""
    try:
        refs = body.get("ref_items") or []
        if not isinstance(refs, list) or not refs:
            raise ValueError("至少要一張參考素材(圖片/影片/音訊)")
        params = {"ref_items": refs,
                  "label": str(body.get("label") or name),
                  "concept": str(body.get("concept") or ""),
                  "description": str(body.get("description") or ""),
                  "retention": body.get("retention"),
                  "dtype": str(body.get("dtype") or ""),
                  "max_seconds": body.get("max_seconds"),
                  "frames": body.get("frames"),
                  "size": str(body.get("size") or ""),
                  "replace_name": name,
                  "title": "RefMod 重烘焙 " + name}
        return QUEUE.submit("refmod", params, _user_of(request))
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/refmods/{name}/meta")
def api_refmod_meta(name: str) -> Any:
    """RefMod 完整參數(標頭 refmod_meta + 張量形狀/精度/大小;bundle 逐成員)。"""
    try:
        return library.refmod_meta(name)
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.get("/api/refmods")
def api_refmods() -> dict[str, Any]:
    return {"items": library.refmods_list()}


@app.post("/api/refmod")
def api_refmod(body: dict = Body(...)) -> Any:
    try:
        return QUEUE.submit("refmod", body)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.post("/api/refmod/desc")
def api_refmod_desc(body: dict = Body(...)) -> Any:
    """把外貌描述回填進 RefMod 檔案自身的 __metadata__(image.description 語義欄位)。"""
    name = str(body.get("name") or "").strip()
    desc = str(body.get("desc") or "").strip()[:240]
    if not name or not desc:
        return {"ok": False, "error": "需要 name 與 desc"}
    ok = QUEUE._write_refmod_desc(name, desc)
    if not ok:
        return {"ok": False, "error": "找不到該 RefMod 或標頭無法寫入"}
    return {"ok": True}


@app.delete("/api/refmods/{name}")
def api_refmod_delete(request: Request, name: str) -> dict[str, Any]:
    ok = library.refmod_delete(name)
    if ok:
        logdb.log(_user_of(request), "repo", "refmod_deleted", name)
    return {"deleted": ok}


# ---------------------------------------------------------------------------
# 個人倉庫:自訂工作流(測試台配方快照,每用戶)
# ---------------------------------------------------------------------------
@app.get("/api/benchflows")
def api_benchflows(request: Request) -> dict[str, Any]:
    return {"items": library.benchflows_get(_user_of(request))}


@app.post("/api/benchflows")
def api_benchflows_save(request: Request, body: dict = Body(...)) -> dict[str, Any]:
    if not str(body.get("label") or "").strip():
        return JSONResponse({"error": "工作流需要名稱"}, status_code=400)
    flow = library.benchflow_save(dict(body or {}), _user_of(request))
    logdb.log(_user_of(request), "repo", "workflow_saved", str(flow.get("label"))[:120])
    return flow


@app.delete("/api/benchflows/{bid}")
def api_benchflows_delete(request: Request, bid: str) -> dict[str, Any]:
    ok = library.benchflow_delete(str(bid), _user_of(request))
    if ok:
        logdb.log(_user_of(request), "repo", "workflow_deleted", str(bid))
    return {"deleted": ok}


@app.post("/api/quantize")
def api_quantize(body: dict = Body(...)) -> Any:
    if not body.get("confirm"):
        return JSONResponse({"error": "需 confirm=true(量化是重 GPU 任務,可能數十分鐘)"},
                            status_code=400)
    try:
        return QUEUE.submit("quantize", body)
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


@app.get("/api/downloads/catalog")
def api_download_catalog() -> dict[str, Any]:
    return {"items": downloader.catalog_status()}


@app.post("/api/downloads/start")
def api_download_start(body: dict = Body(...)) -> Any:
    cat = {c["id"]: c for c in downloader.CATALOG}
    item = cat.get(str(body.get("catalog_id", "")))
    if not item:
        return JSONResponse({"error": "unknown catalog_id"}, status_code=400)
    try:
        idx = body.get("file_index")
        if idx is not None:
            return {"tasks": [downloader.submit_download_job(QUEUE, item["id"], int(idx))]}
        return {"tasks": [downloader.submit_download_job(QUEUE, item["id"], i)
                          for i in range(len(item["files"]))]}
    except Exception as exc:
        return JSONResponse({"error": str(exc)}, status_code=400)


# ---------------------------------------------------------------------------
# LLM 助手(多設定檔:系統設置頁管理;默認檔供以下所有功能使用)
# ---------------------------------------------------------------------------
@app.get("/api/llm/profiles")
def api_llm_profiles() -> dict[str, Any]:
    return llm.profiles_get()


@app.post("/api/llm/profiles")
def api_llm_profiles_save(body: dict = Body(...)) -> dict[str, Any]:
    return llm.profiles_save(dict(body or {}))


@app.post("/api/llm/profiles/test")
def api_llm_profiles_test(body: dict = Body(...)) -> dict[str, Any]:
    return llm.profile_test(dict(body or {}))


# ---------------------------------------------------------------------------
# Comfy 伺服器設定(系統設置 › 🧩 Comfy:多個 IP/Port + 默認 + 連通測試)
# ---------------------------------------------------------------------------
@app.get("/api/comfy/servers")
def api_comfy_servers() -> dict[str, Any]:
    return comfy.servers_get()


@app.post("/api/comfy/servers")
def api_comfy_servers_save(body: dict = Body(...)) -> dict[str, Any]:
    return comfy.servers_save(dict(body or {}))


# ---------------------------------------------------------------------------
# Comfy 工作流(comfy_workflows/ 目錄;每個 .json 一支功能,全面參數化)
# ---------------------------------------------------------------------------
@app.get("/api/comfy/workflows")
def api_comfy_workflows() -> dict[str, Any]:
    return comfyflow.catalog()


@app.get("/api/comfy/workflows/{wid}")
def api_comfy_workflow_detail(wid: str) -> Any:
    try:
        wf = comfyflow.load(wid)
        return {"id": wf["id"], "file": wf["file"], "params": wf["params"], "roles": wf["roles"],
                # 顏色模式 / 工作流說明(前端據此顯示「原色/黑白/AI 調色」下拉)
                "has_colmode": bool(wf.get("has_colmode")),
                "color_mode": wf.get("color_mode") or "",
                "color_note": wf.get("color_note") or "",
                "label": wf.get("label") or "",
                "notes": wf.get("notes") or [],
                "requires": wf.get("requires") or {},
                "color_choices": [{"value": v, "label": t} for v, t in comfyflow.COLMODE_CHOICES],
                "lora_switch": wf.get("lora_switch") or {},
                "param_presets": wf.get("param_presets") or [],
                "categories": comfyflow.CAT_LABELS}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=404)


@app.post("/api/comfy/workflows/preset")
def api_comfy_workflow_preset(request: Request, body: dict = Body(...)) -> Any:
    """把「LoRA 預設」或「顏色預設」寫進工作流 JSON 的 extra.kietela,之後可在 UI 一鍵切換。"""
    err = _require_perm(request, "system_settings")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    try:
        wid = str(body.get("workflow") or "").strip()
        kind = str(body.get("kind") or "lora")
        pres = body.get("preset") or {}
        if not wid or not isinstance(pres, dict):
            raise ValueError("請提供 workflow 與 preset")
        wf = comfyflow.load(wid)
        doc = dict(wf["doc"])
        extra = dict(doc.get("extra") or {})
        kite = dict(extra.get("kietela") or {})
        if kind == "lora":
            ls = dict(kite.get("lora_switch") or {})
            cur = list(ls.get("presets") or [])
            name = str(pres.get("name") or "").strip()[:40]
            if not name or not pres.get("file"):
                raise ValueError("預設需要 name 與 file")
            cur = [p for p in cur if str(p.get("name")) != name]
            cur.append({"name": name, "file": str(pres["file"]),
                        "strength": float(pres.get("strength") or 0),
                        "note": str(pres.get("note") or "")})
            ls["presets"] = cur
            kite["lora_switch"] = ls
        elif kind == "param":
            # 通用參數預設:preset = {name, values:{參數id:值}, note}
            cur = [p for p in (kite.get("param_presets") or []) if isinstance(p, dict)]
            name = str(pres.get("name") or "").strip()[:40]
            vals = pres.get("values")
            if not name or not isinstance(vals, dict) or not vals:
                raise ValueError("預設需要 name 與 values")
            cur = [p for p in cur if str(p.get("name")) != name]
            cur.append({"name": name,
                        "values": {str(k): v for k, v in vals.items()},
                        "note": str(pres.get("note") or "")})
            kite["param_presets"] = cur
        else:
            kite[kind] = pres
        extra["kietela"] = kite
        doc["extra"] = extra
        comfyflow.save_workflow(wf["file"], doc)
        wf2 = comfyflow.load(wid)
        return {"ok": True, "lora_switch": wf2.get("lora_switch") or {},
                "param_presets": wf2.get("param_presets") or [],
                "workflow": wid, "presets": kind}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/comfy/workflows/import")
def api_comfy_workflow_import(request: Request, body: dict = Body(...)) -> Any:
    """把外部 workflow JSON 存進 comfy_workflows/(可改名)。body: {src 路徑 或 doc} + name。"""
    err = _require_perm(request, "system_settings")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    try:
        src = str(body.get("src") or "").strip()
        name = str(body.get("name") or "").strip()
        if src:
            r = comfyflow.import_workflow(src, name)
        elif isinstance(body.get("doc"), dict):
            r = comfyflow.save_workflow(name or "workflow.json", body["doc"])
        else:
            return JSONResponse({"error": "請提供 src 路徑或 doc"}, status_code=400)
        return {**r, "catalog": comfyflow.catalog()}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/comfy/run")
async def api_comfy_run(request: Request, body: dict = Body(...)) -> Any:
    """提交一支 Comfy 工作流(非同步 kind=comfy)。body: {workflow, sid?, image_path?,
    values?, title?}。values 的鍵是 param id(node:widget)。"""
    err = _require_perm(request, "submit_gpu")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    try:
        wid = str(body.get("workflow") or "").strip()
        if not wid:
            raise ValueError("請選擇工作流")
        comfyflow.load(wid)  # 早失敗:找不到就 400
        img = str(body.get("image_path") or "").strip()
        if img and not Path(img).is_file():
            # 支援 outputs/ 內相對路徑
            cand = OUTPUT_DIR / img
            if cand.is_file():
                img = str(cand)
            else:
                raise ValueError(f"找不到輸入圖: {img}")
        params = {"workflow": wid, "sid": str(body.get("sid") or ""),
                  "image_path": img, "values": body.get("values") or {},
                  "color_mode": str(body.get("color_mode") or "keep"),
                  "sharpen": float(body.get("sharpen") if body.get("sharpen") is not None else 28.0),
                  "timeout": float(body.get("timeout") or 900),
                  "title": str(body.get("title") or f"Comfy · {wid}")}
        # 上傳的圖片是 uploads/ 下的檔名 → 直接給絕對路徑即可
        return QUEUE.submit("comfy", params, _user_of(request))
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.get("/api/comfy/result/{task_id}")
def api_comfy_result(task_id: str) -> Any:
    safe = Path(str(task_id)).name
    meta_p = None
    for p in COMFY_OUT_DIR.glob(f"kietela_{safe}_*.meta.json"):
        meta_p = p
        break
    if meta_p is None:
        return JSONResponse({"error": "尚無結果(任務未完成或失敗)"}, status_code=404)
    try:
        meta = json.loads(meta_p.read_text(encoding="utf-8", errors="replace"))
    except Exception:
        meta = {}
    files = meta.get("computed", {}).get("files") or []
    return {"task_id": safe, "files": files,
            "urls": ["/" + f for f in files], "meta": meta}


@app.post("/api/comfy/preflight")
def api_comfy_preflight(body: dict = Body(...)) -> Any:
    """跑之前自檢:工作流節點/模型在 Comfy 上是否齊全(只讀 /object_info)。"""
    try:
        wid = str(body.get("workflow") or "").strip()
        if not wid:
            return JSONResponse({"error": "請選擇工作流"}, status_code=400)
        serv = comfy.resolve(str(body.get("sid") or ""))
        if not serv:
            return JSONResponse({"error": "沒有可用的 Comfy 伺服器"}, status_code=400)
        return comfyflow.preflight(comfy.base_url(serv), wid)
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.get("/api/comfy/status")
def api_comfy_status(sid: str = "") -> Any:
    """Comfy 狀態:WEBUI 啟動的進程 + /system_stats 探測(不佔 GPU)。"""
    return comfy.server_status(sid)


@app.post("/api/comfy/start")
def api_comfy_start(request: Request, body: dict = Body(default={})) -> Any:
    """由 WEBUI 啟動本機 Comfy(launcher .bat/.cmd 或 start_cmd)。"""
    err = _require_perm(request, "system_settings")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    try:
        return comfy.start_server(str((body or {}).get("sid") or ""))
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/comfy/stop")
def api_comfy_stop(request: Request) -> Any:
    err = _require_perm(request, "system_settings")
    if err:
        return JSONResponse({"error": err}, status_code=403)
    try:
        return comfy.stop_server()
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/comfy/free")
def api_comfy_free(body: dict = Body(...)) -> Any:
    """手動釋放:要求 Comfy 清顯存/卸模型(單一 sid,或全部)。"""
    try:
        sid = str((body or {}).get("sid") or "")
        if sid:
            s = comfy.resolve(sid)
            if not s:
                return JSONResponse({"error": "找不到該伺服器設定"}, status_code=400)
            return comfy.free_server(s)
        return comfy.free_all()
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/comfy/test")
def api_comfy_test(body: dict = Body(...)) -> Any:
    """連通測試:可測表單草稿(host/port/https)或已存的伺服器(sid)。"""
    try:
        target = dict(body or {})
        if not target.get("host") and target.get("sid"):
            s = comfy.resolve(str(target["sid"]))
            if not s:
                return JSONResponse({"error": "找不到該伺服器設定"}, status_code=400)
            target = s
        return comfy.probe(target)
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/llm/chat")
def api_llm_chat(body: dict = Body(...)) -> Any:
    """LLM 測試台:原樣訊息(無 system prompt),可指定 profile_id(空=默認)。"""
    try:
        reply = llm.chat([{"role": "user", "content": str(body.get("prompt", ""))}],
                         temperature=0.7, max_tokens=1024,
                         profile_id=str(body.get("profile_id", "")))
        return {"reply": reply}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/llm/test")
def api_llm_test() -> dict[str, Any]:
    try:
        return {"ok": True, **llm.list_models()}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:300]}


@app.post("/api/ai-write-prompt")
def api_ai_write(body: dict = Body(...)) -> Any:
    try:
        return {"prompt": llm.write_prompt(str(body.get("idea", "")),
                                           str(body.get("mode", "video")),
                                           str(body.get("profile_id", "")))}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/polish-prompt")
def api_polish(body: dict = Body(...)) -> Any:
    try:
        return {"prompt": llm.polish_prompt(str(body.get("prompt", "")),
                                            str(body.get("profile_id", "")))}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


@app.post("/api/analyze-media")
def api_analyze(body: dict = Body(...)) -> Any:
    try:
        q = str(body.get("question", "")) or "描述這張圖並給出 H3 提示詞。"
        pid = str(body.get("profile_id", ""))
        vp = str(body.get("video_path", "") or "").strip()
        if vp:  # 原片多影格分析(17862 等價):後端抽 20%/50%/80% 三影格一次送
            p = Path(vp)
            if not p.is_file():
                base = {"videos": VIDEOS_DIR, "images": IMAGES_DIR, "swaps": SWAPS_DIR,
                        "upscale": UPSCALE_DIR, "uploads": UPLOADS_DIR}.get(vp.split("/")[0], OUTPUT_DIR)
                cand = base / Path(vp).name
                if cand.is_file():
                    p = cand
            frames = extract_frames(p)
            try:
                return {"text": llm.analyze_media("", q, pid, image_paths=[str(f) for f in frames])}
            finally:
                for f in frames:
                    f.unlink(missing_ok=True)
        # 多圖(image_paths;如 原圖+新人 一起送,讓 LLM 一次比對)—— 最多 6 張
        raw_paths = [str(x) for x in (body.get("image_paths") or []) if str(x).strip()]
        if raw_paths:
            fixed: list[str] = []
            for x in raw_paths[:6]:
                p = Path(x)
                if not p.is_file():
                    p = UPLOADS_DIR / Path(x).name
                fixed.append(str(p))
            return {"text": llm.analyze_media("", q, pid, image_paths=fixed)}
        ip = str(body.get("image_path", "")).strip()
        p = Path(ip)
        if not p.is_file() and ip.startswith("/thumbs/"):  # RefMod 縮圖等:URL 路徑 → THUMBS_DIR 實體檔
            parts = [c for c in ip[len("/thumbs/"):].split("/") if c not in ("", ".", "..")]
            if parts:
                p = THUMBS_DIR.joinpath(*parts)
        if not p.is_file():
            p = UPLOADS_DIR / Path(ip).name
        return {"text": llm.analyze_media(str(p), q, pid)}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


# ---------------------------------------------------------------------------
# 系統監控(右上角 CPU/顯存/內存)與提示詞優化(測試台 + 系統設置模板)
# ---------------------------------------------------------------------------
@app.get("/api/sysmon")
def api_sysmon() -> dict[str, Any]:
    return sysmon.stats()


@app.get("/api/prompt-opt/templates")
def api_prompt_opt_templates() -> dict[str, Any]:
    cfg = get_config()
    return {"fl2va": cfg.get("prompt_opt_tpl_fl2va") or DEFAULT_CONFIG["prompt_opt_tpl_fl2va"],
            "ref2va": cfg.get("prompt_opt_tpl_ref2va") or DEFAULT_CONFIG["prompt_opt_tpl_ref2va"],
            "swap": cfg.get("prompt_opt_tpl_swap") or DEFAULT_CONFIG["prompt_opt_tpl_swap"],
            "viggle": cfg.get("prompt_opt_tpl_viggle") or DEFAULT_CONFIG["prompt_opt_tpl_viggle"],
            "imgswap": cfg.get("prompt_opt_tpl_imgswap") or DEFAULT_CONFIG["prompt_opt_tpl_imgswap"],
            "refmod": cfg.get("prompt_opt_tpl_refmod") or DEFAULT_CONFIG["prompt_opt_tpl_refmod"],
            "vid2txt": cfg.get("prompt_opt_tpl_vid2txt") or DEFAULT_CONFIG["prompt_opt_tpl_vid2txt"],
            "defaults": {"fl2va": DEFAULT_CONFIG["prompt_opt_tpl_fl2va"],
                         "ref2va": DEFAULT_CONFIG["prompt_opt_tpl_ref2va"],
                         "swap": DEFAULT_CONFIG["prompt_opt_tpl_swap"],
                         "viggle": DEFAULT_CONFIG["prompt_opt_tpl_viggle"],
                         "imgswap": DEFAULT_CONFIG["prompt_opt_tpl_imgswap"],
                         "refmod": DEFAULT_CONFIG["prompt_opt_tpl_refmod"],
                         "vid2txt": DEFAULT_CONFIG["prompt_opt_tpl_vid2txt"]}}


@app.post("/api/prompt-opt/templates")
def api_prompt_opt_save(body: dict = Body(...)) -> dict[str, Any]:
    patch = {}
    if isinstance(body.get("fl2va"), str):
        patch["prompt_opt_tpl_fl2va"] = body["fl2va"]
    if isinstance(body.get("ref2va"), str):
        patch["prompt_opt_tpl_ref2va"] = body["ref2va"]
    if isinstance(body.get("swap"), str):
        patch["prompt_opt_tpl_swap"] = body["swap"]
    if isinstance(body.get("viggle"), str):
        patch["prompt_opt_tpl_viggle"] = body["viggle"]
    if isinstance(body.get("imgswap"), str):
        patch["prompt_opt_tpl_imgswap"] = body["imgswap"]
    if isinstance(body.get("refmod"), str):
        patch["prompt_opt_tpl_refmod"] = body["refmod"]
    if isinstance(body.get("vid2txt"), str):
        patch["prompt_opt_tpl_vid2txt"] = body["vid2txt"]
    if patch:
        update_config(patch)
    return {"saved": bool(patch)}


@app.post("/api/prompt-opt/reset")
def api_prompt_opt_reset() -> dict[str, Any]:
    update_config({"prompt_opt_tpl_fl2va": DEFAULT_CONFIG["prompt_opt_tpl_fl2va"],
                   "prompt_opt_tpl_ref2va": DEFAULT_CONFIG["prompt_opt_tpl_ref2va"],
                   "prompt_opt_tpl_swap": DEFAULT_CONFIG["prompt_opt_tpl_swap"],
                   "prompt_opt_tpl_viggle": DEFAULT_CONFIG["prompt_opt_tpl_viggle"],
                   "prompt_opt_tpl_imgswap": DEFAULT_CONFIG["prompt_opt_tpl_imgswap"],
                   "prompt_opt_tpl_refmod": DEFAULT_CONFIG["prompt_opt_tpl_refmod"],
                   "prompt_opt_tpl_vid2txt": DEFAULT_CONFIG["prompt_opt_tpl_vid2txt"]})
    return {"reset": True}


@app.post("/api/prompt-opt/run")
def api_prompt_opt_run(request: Request, body: dict = Body(...)) -> Any:
    prompt = str(body.get("prompt") or "").strip()
    if not prompt:
        return JSONResponse({"error": "提示詞是空的"}, status_code=400)
    try:
        raw_refs = [x if isinstance(x, dict) else str(x) for x in (body.get("refs") or [])  # dict={path,ret?}:ret=用戶指定的保留級別,format_refs 會標注進參考清單
                    if (str(x.get("path") or "") if isinstance(x, dict) else str(x)).strip()]
        raw_rms = [str(x) for x in (body.get("refmods") or []) if str(x).strip()]
        mode = str(body.get("mode") or "fl2va")
        if mode not in ("ref2va", "swap", "viggle", "imgswap", "refmod", "vid2txt") and (raw_refs or raw_rms):
            mode = "ref2va"  # 有參考媒體/RefMod → 一律六段式(相容舊前端未帶 mode);swap/viggle 走各自的模板
        refs = llm.format_refs(raw_refs)
        refmods = "; ".join(raw_rms) or "(無)"
        if mode in ("refmod", "ref2va") and raw_rms:
            # 模板需要「名稱: 外貌描述」清單(ref2va 為「名稱 (保留級別): 外貌描述」)— 優先用前端各列現值(可能未存檔),
            # 缺的回落讀該 RefMod 檔案的 description(烘培/提取時寫入)。ref2va 項帶 :強度:copies 後綴,先剝掉再查描述,
            # 並在服務端把強度換算成保留級別詞(refmod.md 強度語義表),不讓輕量模型自己解析數字。
            dmap = body.get("refmods_desc") if isinstance(body.get("refmods_desc"), dict) else {}
            lines = []
            for nm in raw_rms:
                seg = str(nm).split(":")
                base = seg[0]
                d = str(dmap.get(nm) or dmap.get(base) or "").strip()
                if not d:
                    try:
                        d = library.refmod_desc(base)
                    except Exception:
                        d = ""
                if mode == "ref2va":
                    try:
                        s = float(seg[1]) if len(seg) > 1 and seg[1] else 1.0
                    except ValueError:
                        s = 1.0
                    flags: set[str] = set()
                    for part in seg[3:]:  # 第4段起=前端圖標開關 flags(outfit=不鎖服裝,novoice=音色聽提示詞)
                        flags.update(f.strip().lower() for f in str(part).split(",") if f.strip())
                    try:  # --concept 讀自 RefMod 標頭:scene=場景參考,鎖佈局/光線而非臉,且忽略服裝/聲線 flags
                        concept = str(library.refmod_meta(base).get("concept_type") or "").strip().lower()
                    except Exception:
                        concept = ""
                    scene = concept in ("scene", "background")  # background=用戶詞彙,scene 為別名,同處理
                    outfit = ("outfit" in flags) and not scene
                    novoice = ("novoice" in flags) and not scene
                    mk = ("fully_preserved" if s >= 0.95 else "partially_preserved" if s >= 0.55
                          else "attribute_transfer" if s >= 0.25 else "weak_reference")
                    ident = (str(d).strip() or ("a location" if scene else "a person"))
                    ident = ident[0].lower() + ident[1:] if ident[:1].isupper() else ident
                    idx = len([l for l in lines if l.startswith("subject_definitions:")]) + 1
                    if scene:
                        lines.append(f"subject_definitions: <Subject {idx}> is {ident}, exactly matching the attached "
                                     f"visual reference (ref: {base}) in layout, geometry, materials and lighting.")
                        lines.append(f"retention_analysis: <Subject {idx}> (appears in [Shot 1]): {mk} - layout, geometry, "
                                     f"materials and lighting from the attached visual reference, identical in every frame.")
                    elif concept == "audio":  # 音頻概念 RefMod:latent 只承載音色/語調,行內不得宣稱臉/服裝;級別詞仍用視覺組(<Subject> 行=引擎 --retention 同詞)
                        lines.append(f"subject_definitions: <Subject {idx}> is {ident}, whose voice and speaking timbre are carried by the attached audio reference (ref: {base}); do not infer face, hairstyle or clothing from it.")
                        lines.append(f"retention_analysis: <Subject {idx}> (appears in [Shot 1]): {mk} - voice timbre, delivery and pacing carried by the attached audio reference at this level; describe the voice in natural language.")
                    elif outfit or novoice:
                        sup = []
                        rel = []
                        if outfit:
                            sup.append("the wardrobe in the attached visual reference is superseded by the clothing "
                                       "reference stated in the prompt")
                            rel.append("clothing and wardrobe are released and follow the clothing reference in the prompt")
                        if novoice:
                            sup.append("voice and speaking timbre follow the audio reference stated in the prompt, "
                                       "not the attached reference")
                            rel.append("voice is released and follows the audio reference in the prompt")
                        lines.append(f"subject_definitions: <Subject {idx}> is {ident}, exactly matching the attached "
                                     f"visual reference (ref: {base}) in face, hairstyle and build only; " + "; ".join(sup) + ".")
                        lines.append(f"retention_analysis: <Subject {idx}> (appears in [Shot 1]): {mk} - face, hairstyle "
                                     f"and build from the attached visual reference, identical in every frame; " + "; ".join(rel) + ".")
                    else:
                        lines.append(f"subject_definitions: <Subject {idx}> is {ident}, exactly matching the attached "
                                     f"visual reference (ref: {base}) in face, hairstyle, build and clothing only.")
                        lines.append(f"retention_analysis: <Subject {idx}> (appears in [Shot 1]): {mk} - face, hairstyle, "
                                     f"build and clothing from the attached visual reference, identical in every frame.")
                elif d:
                    lines.append(f"{nm}: {d}")
                else:
                    lines.append(f"{nm}: (無描述 — 請在面板點 🤖 提取或手填)")
            refmods = "\n".join(lines) or "(無)"
        extra: dict[str, Any] = {}
        if mode == "vid2txt":
            extra = {"windows": int(body.get("windows") or 1),
                     "window_seconds": float(body.get("window_seconds") or 5.0)}
        if mode == "imgswap":
            kind = str(body.get("swap_mode") or "whole")
            # 標籤對應:遮罩模式原圖作 --canvas(不進 <Picture N>),新人從 <Picture 1> 起;
            # 整圖模式原圖是 <Picture 1>,新人從 <Picture 2> 起。
            nnew = int(body.get("newcomer_count") or 1)
            first = 1 if kind == "mask" else 2
            if kind == "mask":
                labels = "; ".join(f"<Picture {first + i}> = 新人參考圖 #{i + 1}" for i in range(max(1, nnew)))
                src_tag = "the source photo passed as --canvas(不佔用 <Picture N>)"
                new_tag = "<Picture 1>" if nnew <= 1 else "<Picture 1>(主身份)、<Picture 2..> 追加參考"
                mask_rule = ("Only the region inside the mask changes: the new face and head match "
                             "<Picture 1>, everything outside the mask (body, clothes, background, "
                             "lighting) stays pixel-identical to the source photo.")
            else:
                labels = "; ".join([f"<Picture 1> = 原圖(被換人)", *[f"<Picture {2 + i}> = 新人參考圖 #{i + 1}" for i in range(max(1, nnew))]])
                src_tag = "<Picture 1>"
                new_tag = "<Picture 2>" if nnew <= 1 else "<Picture 2>(主身份)、<Picture 3..> 追加參考"
                mask_rule = ("The entire image is re-rendered while keeping the same scene, camera "
                             "angle, lighting, background and the subject's position from <Picture 1>.")
            extra = {"UPLOAD_TYPE": str(body.get("upload_type") or "single still photo"),
                     "MODE": ("masked local inpaint (only the masked face/head region is regenerated)"
                              if kind == "mask" else "whole-image regeneration (full re-render, original composition locked)"),
                     "MASK_RULE": mask_rule,
                     "STYLE": str(body.get("style") or ""),
                     "LABELS": labels,
                     "SRC_TAG": src_tag,
                     "NEW_TAG": new_tag,
                     "ORIG_SUBJECT": str(body.get("orig_subject") or "the subject being replaced"),
                     "NEW_DESC": str(body.get("new_desc") or "the new character from the newcomer reference"),
                     }
        if mode in ("swap", "viggle", "refmod"):
            # 音軌檢測:前端選原影片時已用 ffprobe 探測(vid2txt.probe_video → has_audio),經 audio_mode 傳回。
            # 嘴型同步條款一律保留(用戶要求);狀態只供模板調整 overall_soundscape 的寫法(無音軌不引用既有語音)。
            extra["audio"] = {"silent": "無音軌", "forced": "有聲軌",
                              "unknown": "未偵測", "generate": "無原片(純文字生成)"}.get(
                str(body.get("audio_mode") or "").strip(), "未偵測")
        text = llm.optimize_prompt(prompt, mode,
                                   str(body.get("profile") or ""), refs, refmods,
                                   body.get("seconds") or 5, body.get("beats") or 1,
                                   extra=extra)
        if not text:
            return JSONResponse({"error": "LLM 沒有返回內容"}, status_code=400)
        # 模板以 ===ZH=== 分隔英文優化結果與中文譯本;無分隔符時僅有英文(舊模板/自訂模板相容)
        parts = re.split(r"\n?\s*={2,}\s*ZH\s*={2,}\s*\n?", text, maxsplit=1, flags=re.I)
        en = parts[0].strip()
        zh = parts[1].strip() if len(parts) > 1 else ""
        logdb.log(_user_of(request), "llm", "prompt_opt",
                  f"mode={mode} beats={body.get('beats') or 1} zh={'yes' if zh else 'no'} len={len(text)}")
        return {"text": en, "en": en, "zh": zh, "mode": mode}
    except Exception as exc:
        return JSONResponse({"error": str(exc)[:300]}, status_code=400)


# ---------------------------------------------------------------------------
# MCP 端點
# ---------------------------------------------------------------------------
@app.post("/mcp")
async def mcp_endpoint(request: Request) -> Response:
    try:
        body = await request.json()
    except Exception:
        return JSONResponse({"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32700, "message": "parse error"}}, status_code=400)
    if isinstance(body, list):
        responses = [r for r in (mcp.handle_jsonrpc(m) for m in body) if r is not None]
        return Response(status_code=202) if not responses else JSONResponse(responses)
    resp = mcp.handle_jsonrpc(body)
    return Response(status_code=202) if resp is None else JSONResponse(resp)


@app.get("/mcp")
def mcp_get() -> Response:
    return JSONResponse({"error": "use POST (streamable HTTP) or mcp_stdio_bridge.py"}, status_code=405)


@app.delete("/mcp")
def mcp_delete() -> dict[str, Any]:
    return {"ok": True}


if __name__ == "__main__":
    import uvicorn
    port = int(get_config().get("port", 17871))
    print(f"[KIETELA] http://127.0.0.1:{port}  |  MCP: http://127.0.0.1:{port}/mcp")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
