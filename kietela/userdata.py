# -*- coding: utf-8 -*-
"""KIETELA 每用戶資料層(與登入庫同一個 kietela_auth.db)。

- user_settings:每用戶介面偏好(語言/主題/最後分頁…),前端自動保存
- user_data:每用戶 JSON 資料(提示詞庫 prompts、工作流卡 recipes)
- works:作品所有權(每個作品只有擁有者看得到;未登記的既有檔歸預設帳號)

無用戶上下文(auth 關閉 / MCP / 舊呼叫)→ 一律用預設帳號(config.login_user),
行為與單用戶版相同。
"""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .auth import _db
from .config import PROMPTS_PATH, RECIPES_PATH, get_config


def default_user() -> str:
    return str(get_config().get("login_user") or "admin").strip() or "admin"


def resolve(user: str | None) -> str:
    u = str(user or "").strip()
    return u or default_user()


def init_userdata() -> None:
    """建表 + 一次性遷移(舊 prompts.json/recipes.json 匯入預設帳號;檔案保留)。"""
    with _db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS user_settings("
                  "username TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, "
                  "updated TEXT NOT NULL, PRIMARY KEY(username, key))")
        c.execute("CREATE TABLE IF NOT EXISTS user_data("
                  "username TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, "
                  "PRIMARY KEY(username, key))")
        c.execute("CREATE TABLE IF NOT EXISTS works("
                  "dir TEXT NOT NULL, file TEXT NOT NULL, username TEXT NOT NULL, "
                  "created TEXT NOT NULL, PRIMARY KEY(dir, file))")
    _migrate_json(PROMPTS_PATH, "prompts")
    _migrate_json(RECIPES_PATH, "recipes")


def _migrate_json(path: Path, key: str) -> None:
    if not path.is_file():
        return
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return
    if data is not None and get_json(default_user(), key, None) is None:
        set_json(default_user(), key, data)


# ---------------------------------------------------------------------------
# 用戶設置(語言/主題/分頁…;前端變更時自動保存)
# ---------------------------------------------------------------------------
def get_settings(user: str) -> dict[str, Any]:
    with _db() as c:
        rows = c.execute("SELECT key, value FROM user_settings WHERE username=?",
                         (resolve(user),)).fetchall()
    out: dict[str, Any] = {}
    for r in rows:
        try:
            out[r["key"]] = json.loads(r["value"])
        except Exception:
            pass
    return out


def patch_settings(user: str, patch: dict[str, Any]) -> dict[str, Any]:
    u = resolve(user)
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    with _db() as c:
        for k, v in dict(patch or {}).items():
            c.execute("INSERT OR REPLACE INTO user_settings VALUES(?,?,?,?)",
                      (u, str(k)[:64], json.dumps(v, ensure_ascii=False)[:20000], now))
    return get_settings(u)


# ---------------------------------------------------------------------------
# 每用戶 JSON 資料(提示詞庫/工作流卡)
# ---------------------------------------------------------------------------
def get_json(user: str, key: str, default: Any) -> Any:
    with _db() as c:
        r = c.execute("SELECT value FROM user_data WHERE username=? AND key=?",
                      (resolve(user), str(key))).fetchone()
    if r is None:
        return default
    try:
        return json.loads(r["value"])
    except Exception:
        return default


def set_json(user: str, key: str, data: Any) -> None:
    with _db() as c:
        c.execute("INSERT OR REPLACE INTO user_data VALUES(?,?,?)",
                  (resolve(user), str(key), json.dumps(data, ensure_ascii=False)))


# ---------------------------------------------------------------------------
# 作品所有權
# ---------------------------------------------------------------------------
def register_work(dir_name: str, file_name: str, user: str) -> None:
    with _db() as c:
        c.execute("INSERT OR REPLACE INTO works VALUES(?,?,?,?)",
                  (str(dir_name), str(file_name), resolve(user),
                   time.strftime("%Y-%m-%d %H:%M:%S")))


def all_owners() -> dict[tuple[str, str], str]:
    with _db() as c:
        rows = c.execute("SELECT dir, file, username FROM works").fetchall()
    return {(r["dir"], r["file"]): r["username"] for r in rows}


def owner_of(dir_name: str, file_name: str) -> str | None:
    with _db() as c:
        r = c.execute("SELECT username FROM works WHERE dir=? AND file=?",
                      (str(dir_name), str(file_name))).fetchone()
    return r["username"] if r else None


def ensure_owner(dir_name: str, file_name: str) -> str:
    """未登記的既有檔 → 歸預設帳號(一次性補登記)。"""
    o = owner_of(dir_name, file_name)
    if o is None:
        register_work(dir_name, file_name, default_user())
        o = default_user()
    return o
