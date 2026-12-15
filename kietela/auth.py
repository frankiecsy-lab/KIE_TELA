# -*- coding: utf-8 -*-
"""KIETELA 登入:SQLite 帳號庫 + HS256 JWT(access + refresh)—— 多用戶 / 群組 / 會話審計。

- 零依賴:stdlib sqlite3 + hmac/hashlib/base64 手刻 JWT(不引入 PyJWT)。
- 帳號來源:
  * 設定檔 login_user / login_password 是「啟動帳號」的權威來源(首次自動建在 admin 群組;
    改設定檔密碼 → 下次啟動同步;改 login_user 名稱 → 另建新帳號,不再刪除其他帳號)。
  * 其餘帳號由「帳號管理」新增/編輯/停用/重置密碼/設有效期。
- 群組(groups):admin / users / viewer / editor 為內置權限檔,可自建;每個用戶只屬一個群組。
  群組自帶權限旗標(admin_console / manage_users / manage_groups / delete_works / submit_gpu /
  system_settings);「admin」群組的旗標不可被改掉,確保總有管理員可用。
- 會話(sessions):refresh token 落庫並記錄 IP / 地區 / UA / 裝置 / 最後使用;每次刷新輪換。
  可列出全部會話、踢單一會話、踢某用戶全部會話、一鍵全踢;停用/刪除用戶即時撤銷其全部會話。
- access token 短效(無狀態驗證簽名+到期);每次驗證順帶確認帳號仍存在/啟用/未過有效期。
- 前端 EventSource 無法帶 Header,故 app.py 中介層亦接受 ?token= 查詢參數。
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import sqlite3
import time
from pathlib import Path
from typing import Any

from .config import ROOT, get_config, update_config

AUTH_DB_PATH = ROOT / "kietela_auth.db"

# 權限旗標:群組設定即權限;缺的鍵視為 False
PERM_KEYS = ("admin_console", "manage_users", "manage_groups", "delete_works",
             "submit_gpu", "system_settings")

# 內置群組(冪等建立;admin 的旗標強制全開且不可改)
BUILTIN_GROUPS: list[dict[str, Any]] = [
    {"id": "admin", "name": "管理員", "desc": "完整權限:帳號/群組管理、系統設置、任務提交、刪作品",
     "perms": {"admin_console": 1, "manage_users": 1, "manage_groups": 1,
               "delete_works": 1, "submit_gpu": 1, "system_settings": 1}, "builtin": 1},
    {"id": "editor", "name": "編輯者", "desc": "可提交任務與管理自己的作品,不能改系統設置或管帳號",
     "perms": {"admin_console": 0, "manage_users": 0, "manage_groups": 0,
               "delete_works": 1, "submit_gpu": 1, "system_settings": 0}, "builtin": 1},
    {"id": "viewer", "name": "檢視者", "desc": "只看作品庫與日誌,不能提交任務、不能刪除",
     "perms": {"admin_console": 0, "manage_users": 0, "manage_groups": 0,
               "delete_works": 0, "submit_gpu": 0, "system_settings": 0}, "builtin": 1},
]
DEFAULT_GROUP = "admin"


# ---------------------------------------------------------------------------
# 資料庫
# ---------------------------------------------------------------------------
def _db() -> sqlite3.Connection:
    c = sqlite3.connect(str(AUTH_DB_PATH), timeout=10)
    c.row_factory = sqlite3.Row
    return c


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def _hash_pw(pw: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", pw.encode("utf-8"), bytes.fromhex(salt), 200_000).hex()


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M:%S")


def _cols(c: sqlite3.Connection, table: str) -> set[str]:
    try:
        return {r["name"] for r in c.execute(f"PRAGMA table_info({table})")}
    except Exception:
        return set()


def _ensure_col(c: sqlite3.Connection, table: str, col: str, decl: str) -> None:
    if col not in _cols(c, table):
        try:
            c.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
        except Exception:
            pass


def init_auth() -> None:
    """建表 + 欄位自愈遷移 + 內置群組 + 啟動帳號同步 + JWT 密鑰(冪等,啟動時呼叫)。"""
    cfg = get_config()
    boot_user = str(cfg.get("login_user") or "admin").strip() or "admin"
    boot_pw = str(cfg.get("login_password") or "") or "kietela"
    with _db() as c:
        # ---- users ----
        c.execute("CREATE TABLE IF NOT EXISTS users("
                  "username TEXT PRIMARY KEY, pw_hash TEXT NOT NULL, "
                  "salt TEXT NOT NULL, updated TEXT NOT NULL)")
        for col, decl in (("group_id", "TEXT NOT NULL DEFAULT 'admin'"),
                          ("display_name", "TEXT NOT NULL DEFAULT ''"),
                          ("avatar", "TEXT NOT NULL DEFAULT ''"),
                          ("enabled", "INTEGER NOT NULL DEFAULT 1"),
                          ("expires_at", "TEXT NOT NULL DEFAULT ''"),
                          ("created", "TEXT NOT NULL DEFAULT ''"),
                          ("last_login", "TEXT NOT NULL DEFAULT ''"),
                          ("login_count", "INTEGER NOT NULL DEFAULT 0"),
                          ("note", "TEXT NOT NULL DEFAULT ''"),
                          ("must_change", "INTEGER NOT NULL DEFAULT 0")):
            _ensure_col(c, "users", col, decl)
        # ---- groups ----
        c.execute("CREATE TABLE IF NOT EXISTS groups("
                  "group_id TEXT PRIMARY KEY, name TEXT NOT NULL, "
                  "perms TEXT NOT NULL, desc TEXT NOT NULL DEFAULT '', "
                  "builtin INTEGER NOT NULL DEFAULT 0, created TEXT NOT NULL DEFAULT '')")
        for col, decl in (("perms", "TEXT NOT NULL DEFAULT '{}'"), ("desc", "TEXT NOT NULL DEFAULT ''"),
                          ("builtin", "INTEGER NOT NULL DEFAULT 0"), ("created", "TEXT NOT NULL DEFAULT ''")):
            _ensure_col(c, "groups", col, decl)
        # ---- sessions(refresh token 落庫 + 審計欄位)----
        c.execute("CREATE TABLE IF NOT EXISTS sessions("
                  "token_hash TEXT PRIMARY KEY, username TEXT NOT NULL, expires REAL NOT NULL)")
        for col, decl in (("ip", "TEXT NOT NULL DEFAULT ''"), ("location", "TEXT NOT NULL DEFAULT ''"),
                          ("ua", "TEXT NOT NULL DEFAULT ''"), ("device", "TEXT NOT NULL DEFAULT ''"),
                          ("created", "TEXT NOT NULL DEFAULT ''"), ("last_used", "TEXT NOT NULL DEFAULT ''"),
                          ("last_ip", "TEXT NOT NULL DEFAULT ''"), ("revoked", "INTEGER NOT NULL DEFAULT 0")):
            _ensure_col(c, "sessions", col, decl)
        # 舊表名 refresh_tokens → sessions(有資料就搬)
        if "refresh_tokens" in {r["name"] for r in c.execute(
                "SELECT name FROM sqlite_master WHERE type='table'")}:
            try:
                c.execute("INSERT OR IGNORE INTO sessions(token_hash,username,expires)"
                          " SELECT token_hash,username,expires FROM refresh_tokens")
                c.execute("DROP TABLE IF EXISTS refresh_tokens")
            except Exception:
                pass
        # ---- meta ----
        c.execute("CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        if not c.execute("SELECT value FROM meta WHERE key='jwt_secret'").fetchone():
            c.execute("INSERT INTO meta VALUES('jwt_secret', ?)", (secrets.token_hex(32),))

        # 內置群組(admin 旗標強制全開)
        for g in BUILTIN_GROUPS:
            row = c.execute("SELECT group_id FROM groups WHERE group_id=?", (g["id"],)).fetchone()
            if row is None:
                c.execute("INSERT INTO groups VALUES(?,?,?,?,?,?)",
                          (g["id"], g["name"], json.dumps(g["perms"]), g["desc"], 1, _now()))
            elif g["id"] == "admin":
                c.execute("UPDATE groups SET perms=? WHERE group_id='admin'",
                          (json.dumps(g["perms"]),))

        # 啟動帳號:不存在就建;存在且設定檔改了密碼就同步;永不刪除其他帳號
        row = c.execute("SELECT pw_hash, salt FROM users WHERE username=?", (boot_user,)).fetchone()
        if row is None:
            salt = secrets.token_hex(16)
            c.execute("INSERT INTO users(username,pw_hash,salt,updated,group_id,created) "
                      "VALUES(?,?,?,?,?,?)",
                      (boot_user, _hash_pw(boot_pw, salt), salt, _now(), DEFAULT_GROUP, _now()))
        elif not hmac.compare_digest(row["pw_hash"], _hash_pw(boot_pw, row["salt"])):
            salt = secrets.token_hex(16)
            c.execute("UPDATE users SET pw_hash=?, salt=?, updated=? WHERE username=?",
                      (_hash_pw(boot_pw, salt), salt, _now(), boot_user))
        # 舊版遺留:users 沒有 group_id 值 → 補 admin
        c.execute("UPDATE users SET group_id=? WHERE group_id IS NULL OR group_id=''", (DEFAULT_GROUP,))
        c.execute("UPDATE users SET expires_at='', enabled=1 WHERE enabled IS NULL")
        c.execute("DELETE FROM sessions WHERE expires < ?", (time.time(),))


def _secret() -> str:
    with _db() as c:
        row = c.execute("SELECT value FROM meta WHERE key='jwt_secret'").fetchone()
    return row["value"] if row else ""


# ---------------------------------------------------------------------------
# HS256 JWT(手刻,零依賴)
# ---------------------------------------------------------------------------
def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _b64d(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _sign(seg: str, secret: str) -> str:
    return _b64e(hmac.new(secret.encode("utf-8"), seg.encode("ascii"), hashlib.sha256).digest())


def _jwt_encode(payload: dict[str, Any], secret: str) -> str:
    head = _b64e(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    body = _b64e(json.dumps(payload, separators=(",", ":")).encode())
    seg = head + "." + body
    return seg + "." + _sign(seg, secret)


def _jwt_decode(token: str, secret: str) -> dict[str, Any] | None:
    """驗簽名 + 驗到期;合法回 payload dict,否則 None。"""
    try:
        head, body, sig = str(token).split(".")
        seg = head + "." + body
        if not hmac.compare_digest(_sign(seg, secret), sig):
            return None
        pl = json.loads(_b64d(body))
        if not isinstance(pl, dict) or float(pl.get("exp", 0)) < time.time():
            return None
        return pl
    except Exception:
        return None


# ---------------------------------------------------------------------------
# 群組 / 權限
# ---------------------------------------------------------------------------
def _perm_dict(raw: Any) -> dict[str, bool]:
    try:
        d = json.loads(raw) if isinstance(raw, str) else dict(raw or {})
    except Exception:
        d = {}
    return {k: bool(d.get(k)) for k in PERM_KEYS}


def groups_list() -> list[dict[str, Any]]:
    with _db() as c:
        rows = c.execute("SELECT * FROM groups ORDER BY builtin DESC, group_id").fetchall()
        members = {r["group_id"]: r["n"] for r in c.execute(
            "SELECT group_id, COUNT(*) AS n FROM users GROUP BY group_id")}
    out = []
    for r in rows:
        out.append({"id": r["group_id"], "name": r["name"], "desc": r["desc"] or "",
                    "perms": _perm_dict(r["perms"]), "builtin": bool(r["builtin"]),
                    "members": int(members.get(r["group_id"], 0))})
    return out


def group_get(group_id: str) -> dict[str, Any] | None:
    with _db() as c:
        r = c.execute("SELECT * FROM groups WHERE group_id=?", (str(group_id),)).fetchone()
    if not r:
        return None
    return {"id": r["group_id"], "name": r["name"], "desc": r["desc"] or "",
            "perms": _perm_dict(r["perms"]), "builtin": bool(r["builtin"])}


def group_create(group_id: str, name: str, perms: dict[str, Any], desc: str = "") -> dict[str, Any]:
    gid = str(group_id or "").strip()
    if not gid:
        # 留空 = 自動建立一個「管理員」級新群組(全權限),用 g_<序號> 作 ID
        gid = "admins_" + secrets.token_hex(3)
        perms = {k: 1 for k in PERM_KEYS}
        name = str(name or "").strip() or "管理員群組"
    if len(gid) > 32:
        return {"error": "群組 ID 必需 1–32 字(英文/數字/底線)"}
    if not (gid.replace("_", "").replace("-", "").isalnum()):
        return {"error": "群組 ID 只能用英文、數字、底線或連字號"}
    if gid in {g["id"] for g in BUILTIN_GROUPS}:
        return {"error": "此 ID 是內置群組,請換一個"}
    with _db() as c:
        if c.execute("SELECT 1 FROM groups WHERE group_id=?", (gid,)).fetchone():
            return {"error": "群組已存在"}
        c.execute("INSERT INTO groups VALUES(?,?,?,?,?,?)",
                  (gid, str(name or gid)[:60], json.dumps(_perm_dict(perms)),
                   str(desc or "")[:300], 0, _now()))
    return {"ok": True, "group": group_get(gid)}


def group_update(group_id: str, name: str | None = None, perms: dict[str, Any] | None = None,
                 desc: str | None = None) -> dict[str, Any]:
    g = group_get(group_id)
    if not g:
        return {"error": "群組不存在"}
    if g["id"] == "admin":
        return {"error": "admin 群組權限固定為全開,不可修改"}
    new_name = str(name)[:60] if name is not None else g["name"]
    new_desc = str(desc or "")[:300] if desc is not None else g["desc"]
    new_perms = g["perms"] if perms is None else _perm_dict(perms)
    with _db() as c:
        c.execute("UPDATE groups SET name=?, perms=?, desc=? WHERE group_id=?",
                  (new_name, json.dumps(new_perms), new_desc, g["id"]))
    return {"ok": True, "group": group_get(g["id"])}


def group_delete(group_id: str) -> dict[str, Any]:
    gid = str(group_id or "")
    g = group_get(gid)
    if not g:
        return {"error": "群組不存在"}
    if g["id"] in ("admin",):
        return {"error": "admin 群組不可刪除(系統必需)"}
    with _db() as c:
        n = c.execute("SELECT COUNT(*) AS n FROM users WHERE group_id=?", (gid,)).fetchone()["n"]
        if n:
            return {"error": f"此群組仍有 {n} 個用戶,請先移動到其他群組"}
        c.execute("DELETE FROM groups WHERE group_id=?", (gid,))
    return {"ok": True}


def user_group(username: str) -> str:
    with _db() as c:
        r = c.execute("SELECT group_id FROM users WHERE username=?", (str(username),)).fetchone()
    return (r["group_id"] if r and r["group_id"] else DEFAULT_GROUP)


def user_perms(username: str) -> dict[str, bool]:
    g = group_get(user_group(username)) or {}
    p = _perm_dict((g or {}).get("perms") or {})
    if user_group(username) == "admin":
        p = {k: True for k in PERM_KEYS}
    # 啟動帳號:config.account_manage(預設 True)額外授予帳號/群組管理權
    try:
        boot = str(get_config().get("login_user") or "admin").strip()
        if username == boot and bool(get_config().get("account_manage", True)):
            p["manage_users"] = True
            p["manage_groups"] = True
    except Exception:
        pass
    return p


def has_perm(username: str, perm: str) -> bool:
    """auth 關閉 → 一律視為管理員(與單用戶版行為相同)。"""
    if not auth_enabled():
        return True
    return bool(user_perms(str(username or "")).get(perm))


def is_admin(username: str) -> bool:
    return has_perm(username, "admin_console")


# ---------------------------------------------------------------------------
# 用戶管理
# ---------------------------------------------------------------------------
def users_list() -> list[dict[str, Any]]:
    with _db() as c:
        rows = c.execute("SELECT * FROM users ORDER BY username").fetchall()
    out = []
    for r in rows:
        u = r["username"]
        out.append({
            "username": u,
            "display_name": r["display_name"] or "",
            "group_id": r["group_id"] or DEFAULT_GROUP,
            "avatar": r["avatar"] or "",
            "enabled": bool(r["enabled"]),
            "expires_at": r["expires_at"] or "",
            "created": r["created"] or "",
            "updated": r["updated"] or "",
            "last_login": r["last_login"] or "",
            "login_count": int(r["login_count"] or 0),
            "note": r["note"] or "",
            "must_change": bool(r["must_change"]),
            "perms": user_perms(u),
        })
    return out


def user_get(username: str) -> dict[str, Any] | None:
    for u in users_list():
        if u["username"] == str(username):
            return u
    return None


def _expired(expires_at: str) -> bool:
    s = str(expires_at or "").strip()
    if not s:
        return False
    try:
        t = time.mktime(time.strptime(s[:16], "%Y-%m-%d %H:%M")) if len(s) > 10 else \
            time.mktime(time.strptime(s[:10], "%Y-%m-%d")) + 86399
        return t < time.time()
    except Exception:
        return False


def user_create(username: str, password: str, group_id: str = DEFAULT_GROUP, display_name: str = "",
                expires_at: str = "", note: str = "", avatar: str = "") -> dict[str, Any]:
    u = str(username or "").strip()
    if not u or len(u) > 40:
        return {"error": "帳號必需 1–40 字"}
    if not u.replace("_", "").replace("-", "").replace(".", "").isalnum():
        return {"error": "帳號只能用英文、數字、底線、連字號或點"}
    if len(str(password or "")) < 4:
        return {"error": "密碼至少 4 個字"}
    if not group_get(group_id):
        return {"error": "群組不存在"}
    with _db() as c:
        if c.execute("SELECT 1 FROM users WHERE username=?", (u,)).fetchone():
            return {"error": "帳號已存在"}
        salt = secrets.token_hex(16)
        c.execute("INSERT INTO users(username,pw_hash,salt,updated,group_id,display_name,avatar,"
                  "enabled,expires_at,created,note) VALUES(?,?,?,?,?,?,?,1,?,?,?)",
                  (u, _hash_pw(str(password), salt), salt, _now(), str(group_id),
                   str(display_name or "")[:60], str(avatar or "")[:300], str(expires_at or "")[:19],
                   _now(), str(note or "")[:300]))
    return {"ok": True, "user": user_get(u)}


def _count_admins(exclude: str = "") -> int:
    with _db() as c:
        rows = c.execute("SELECT username, group_id FROM users WHERE enabled=1").fetchall()
    return sum(1 for r in rows if (r["group_id"] == "admin") and r["username"] != exclude)


def user_update(username: str, group_id: str | None = None, display_name: str | None = None,
                enabled: bool | None = None, expires_at: str | None = None,
                note: str | None = None, avatar: str | None = None) -> dict[str, Any]:
    u = user_get(username)
    if not u:
        return {"error": "帳號不存在"}
    target_group = u["group_id"] if group_id is None else str(group_id)
    if group_id is not None and not group_get(target_group):
        return {"error": "群組不存在"}
    target_enabled = u["enabled"] if enabled is None else bool(enabled)
    target_exp = u["expires_at"] if expires_at is None else str(expires_at or "")[:19]
    # 最後一個管理員保護:不可降級 / 停用 / 設過期
    if u["group_id"] == "admin" and (target_group != "admin" or not target_enabled
                                     or _expired(target_exp)):
        with _db() as c:
            others = c.execute("SELECT username, enabled, expires_at FROM users "
                               "WHERE group_id='admin'").fetchall()
        alive = sum(1 for r in others if r["username"] != u["username"] and r["enabled"]
                    and not _expired(r["expires_at"]))
        if alive == 0:
            return {"error": "這是唯一的管理員帳號,不可降級/停用/設有效期(否則沒人能進後台)"}
    with _db() as c:
        sets, vals = [], []
        if group_id is not None:
            sets.append("group_id=?"); vals.append(target_group)
        if display_name is not None:
            sets.append("display_name=?"); vals.append(str(display_name or "")[:60])
        if avatar is not None:
            sets.append("avatar=?"); vals.append(str(avatar or "")[:300])
        if enabled is not None:
            sets.append("enabled=?"); vals.append(1 if target_enabled else 0)
        if expires_at is not None:
            sets.append("expires_at=?"); vals.append(target_exp)
        if note is not None:
            sets.append("note=?"); vals.append(str(note or "")[:300])
        if not sets:
            return {"ok": True, "user": user_get(username)}
        sets.append("updated=?"); vals.append(_now())
        c.execute(f"UPDATE users SET {','.join(sets)} WHERE username=?", vals + [u["username"]])
    if not target_enabled or _expired(target_exp):
        revoke_user(str(username))
    return {"ok": True, "user": user_get(username)}


def user_delete(username: str) -> dict[str, Any]:
    u = user_get(username)
    if not u:
        return {"error": "帳號不存在"}
    boot = str(get_config().get("login_user") or "admin").strip()
    if u["username"] == boot:
        return {"error": "啟動帳號(設定檔 login_user)不可刪除;可停用或改用其他管理員"}
    if u["group_id"] == "admin":
        with _db() as c:
            others = c.execute("SELECT username, enabled, expires_at FROM users "
                               "WHERE group_id='admin' AND username<>?", (u["username"],)).fetchall()
        if not any(r["enabled"] and not _expired(r["expires_at"]) for r in others):
            return {"error": "這是唯一的管理員帳號,不可刪除"}
    with _db() as c:
        c.execute("DELETE FROM users WHERE username=?", (u["username"],))
    revoke_user(u["username"])
    return {"ok": True}


def user_reset_password(username: str, new_pw: str, must_change: bool = False) -> dict[str, Any]:
    if len(str(new_pw or "")) < 4:
        return {"error": "新密碼至少 4 個字"}
    u = user_get(username)
    if not u:
        return {"error": "帳號不存在"}
    salt = secrets.token_hex(16)
    with _db() as c:
        c.execute("UPDATE users SET pw_hash=?, salt=?, updated=?, must_change=? WHERE username=?",
                  (_hash_pw(str(new_pw), salt), salt, _now(), 1 if must_change else 0, u["username"]))
    cfg = get_config()
    if u["username"] == str(cfg.get("login_user") or "admin").strip():
        update_config({"login_password": str(new_pw)})
    revoke_user(u["username"])
    return {"ok": True}


# ---------------------------------------------------------------------------
# 對外 API(login / refresh / logout / verify)
# ---------------------------------------------------------------------------
def auth_enabled() -> bool:
    return bool(get_config().get("auth_enabled", True))


_GEO_CACHE: dict[str, tuple[float, str]] = {}
_GEO_TTL = 86400  # 地區查詢結果快取 24h


def _private_ip(ip: str) -> bool:
    """本機/內網地址:沒有可查的公開歸屬,直接標成「本機」。"""
    import ipaddress
    try:
        a = ipaddress.ip_address(str(ip).split("%")[0])
    except Exception:
        return True
    return bool(a.is_private or a.is_loopback or a.is_link_local or a.is_unspecified)


def geo_lookup(ip: str) -> str:
    """IP → 「城市, 國家」(離線安全:查不到就空字串,絕不阻塞登入超過 1.5 秒)。"""
    ip = str(ip or "").strip()
    if not ip:
        return ""
    if _private_ip(ip):
        return "本機/內網"
    hit = _GEO_CACHE.get(ip)
    if hit and time.time() - hit[0] < _GEO_TTL:
        return hit[1]
    out = ""
    try:
        import requests
        r = requests.get(f"http://ip-api.com/json/{ip}",
                         params={"fields": "status,country,city,isp", "lang": "zh-CN"},
                         timeout=1.5)
        if r.ok:
            j = r.json() or {}
            if j.get("status") == "success":
                parts = [p for p in (j.get("city"), j.get("country")) if p]
                out = ", ".join(parts)
                if j.get("isp"):
                    out += f" ({j.get('isp')})"
    except Exception:
        out = ""
    _GEO_CACHE[ip] = (time.time(), out)
    return out


def client_info(ip: str = "", ua: str = "") -> dict[str, str]:
    """把 IP / UA 變成可讀的裝置與地區(離線安全:地區查詢失敗就留空)。"""
    ip = str(ip or "").strip()[:64]
    ua = str(ua or "").strip()[:400]
    dev = "未知裝置"
    low = ua.lower()
    if "iphone" in low:
        dev = "iPhone"
    elif "ipad" in low:
        dev = "iPad"
    elif "android" in low:
        dev = "Android"
    elif "windows" in low:
        dev = "Windows"
    elif "macintosh" in low or "mac os" in low:
        dev = "macOS"
    elif "linux" in low:
        dev = "Linux"
    for b in ("edge", "chrome", "firefox", "safari", "opera"):
        if b in low:
            dev += " · " + b.capitalize()
            break
    if "curl" in low or "python-requests" in low:
        dev = "API 客戶端"
    return {"ip": ip, "ua": ua, "device": dev}


def _issue_pair(username: str, ip: str = "", ua: str = "") -> dict[str, Any]:
    cfg = get_config()
    try:
        at_min = max(1, int(cfg.get("access_ttl_min") or 60))
    except (TypeError, ValueError):
        at_min = 60
    try:
        rt_days = max(1, int(cfg.get("refresh_ttl_days") or 30))
    except (TypeError, ValueError):
        rt_days = 30
    now = time.time()
    access = _jwt_encode({"sub": username, "typ": "access",
                          "iat": int(now), "exp": int(now + at_min * 60),
                          "g": user_group(username)}, _secret())
    refresh = secrets.token_urlsafe(48)
    ci = client_info(ip, ua)
    with _db() as c:
        c.execute("INSERT OR REPLACE INTO sessions(token_hash,username,expires,ip,location,ua,"
                  "device,created,last_used,last_ip,revoked) VALUES(?,?,?,?,?,?,?,?,?,?,0)",
                  (_sha(refresh), username, now + rt_days * 86400, ci["ip"], geo_lookup(ci["ip"]),
                   ci["ua"], ci["device"], _now(), _now(), ci["ip"]))
        c.execute("DELETE FROM sessions WHERE expires < ?", (now,))
    return {"access_token": access, "refresh_token": refresh,
            "token_type": "Bearer", "expires_in": at_min * 60, "username": username,
            "group_id": user_group(username), "display_name": (user_get(username) or {}).get("display_name", ""),
            "avatar": (user_get(username) or {}).get("avatar", ""),
            "must_change": bool((user_get(username) or {}).get("must_change"))}


def login(username: str, password: str, ip: str = "", ua: str = "") -> dict[str, Any] | None:
    u = str(username or "")
    with _db() as c:
        row = c.execute("SELECT pw_hash, salt, enabled, expires_at, group_id FROM users "
                        "WHERE username=?", (u,)).fetchone()
    if row is None:
        return None
    if not row["enabled"]:
        return {"error": "帳號已停用"}
    if _expired(row["expires_at"]):
        return {"error": "帳號已超過有效期"}
    if not hmac.compare_digest(row["pw_hash"], _hash_pw(str(password or ""), row["salt"])):
        return None
    with _db() as c:
        c.execute("UPDATE users SET last_login=?, login_count=login_count+1 WHERE username=?",
                  (_now(), u))
    return _issue_pair(u, ip, ua)


def refresh(refresh_token: str, ip: str = "", ua: str = "") -> dict[str, Any] | None:
    """驗證並輪換 refresh token(舊的立即作廢),回新雙 token。"""
    rt = str(refresh_token or "")
    if not rt:
        return None
    h = _sha(rt)
    with _db() as c:
        row = c.execute("SELECT username, expires, revoked FROM sessions WHERE token_hash=?",
                        (h,)).fetchone()
        if row is None or row["revoked"]:
            return None
        c.execute("UPDATE sessions SET revoked=1 WHERE token_hash=?", (h,))
        if float(row["expires"]) < time.time():
            return None
    u = user_get(row["username"])
    if u is None or not u["enabled"] or _expired(u["expires_at"]):
        return None
    return _issue_pair(row["username"], ip, ua)


def logout(refresh_token: str) -> bool:
    rt = str(refresh_token or "")
    if not rt:
        return False
    with _db() as c:
        cur = c.execute("UPDATE sessions SET revoked=1 WHERE token_hash=?", (_sha(rt),))
        return cur.rowcount > 0


def change_password(username: str, old_pw: str, new_pw: str, keep_refresh: str = "") -> bool:
    """驗證當前密碼後改密:同時寫 DB(與設定檔,若此人是啟動帳號)。"""
    with _db() as c:
        row = c.execute("SELECT pw_hash, salt FROM users WHERE username=?",
                        (str(username or ""),)).fetchone()
    if row is None or not hmac.compare_digest(row["pw_hash"], _hash_pw(str(old_pw or ""), row["salt"])):
        return False
    new_pw = str(new_pw or "")
    salt = secrets.token_hex(16)
    with _db() as c:
        c.execute("UPDATE users SET pw_hash=?, salt=?, updated=?, must_change=0 WHERE username=?",
                  (_hash_pw(new_pw, salt), salt, _now(), str(username)))
    if str(username) == str(get_config().get("login_user") or "admin").strip():
        update_config({"login_password": new_pw})
    # 改密後撤銷本人其他裝置的會話;keep_refresh 給「本人正在用的這一台」留一條
    revoke_user(str(username), keep_token=str(keep_refresh or ""))
    return True


# ---------------------------------------------------------------------------
# 會話審計(列表 / 踢單一 / 踢某用戶 / 一鍵全踢 / 查 token)
# ---------------------------------------------------------------------------
def sessions_list(active_only: bool = True) -> list[dict[str, Any]]:
    now = time.time()
    with _db() as c:
        rows = c.execute("SELECT * FROM sessions ORDER BY created DESC").fetchall()
        users = {r["username"]: dict(r) for r in c.execute("SELECT * FROM users").fetchall()}
    out = []
    for r in rows:
        exp = float(r["expires"] or 0)
        active = (not r["revoked"]) and exp > now
        if active_only and not active:
            continue
        u = users.get(r["username"]) or {}
        out.append({
            "id": _sha(r["token_hash"])[:16],
            "token": str(r["token_hash"] or "")[:16],
            "username": r["username"],
            "display_name": u.get("display_name", ""),
            "group_id": u.get("group_id", ""),
            "group_name": (group_get(u.get("group_id") or "") or {}).get("name", ""),
            "ip": r["ip"] or r["last_ip"] or "",
            "location": r["location"] or "",
            "device": r["device"] or "",
            "ua": r["ua"] or "",
            "created": r["created"] or "",
            "last_used": r["last_used"] or "",
            "expires_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(exp)) if exp else "",
            "active": active,
            "revoked": bool(r["revoked"]),
            "remaining_sec": max(0, int(exp - now)),
        })
    return out


def session_count(username: str = "", active_only: bool = True) -> int:
    return len([s for s in sessions_list(active_only) if not username or s["username"] == username])


def revoke_session(session_id: str) -> dict[str, Any]:
    key = str(session_id or "")
    with _db() as c:
        rows = c.execute("SELECT token_hash FROM sessions").fetchall()
        hit = next((r["token_hash"] for r in rows if r["token_hash"][:16] == key or _sha(r["token_hash"])[:16] == key), "")
        if not hit:
            return {"error": "找不到此會話(可能已過期)"}
        c.execute("UPDATE sessions SET revoked=1 WHERE token_hash=?", (hit,))
    return {"ok": True}


def revoke_user(username: str, keep_current: bool = False, keep_token: str = "") -> int:
    u = str(username or "")
    keep = _sha(keep_token) if keep_token else ""
    with _db() as c:
        if keep:
            cur = c.execute("UPDATE sessions SET revoked=1 WHERE username=? AND token_hash<>?",
                            (u, keep))
        else:
            cur = c.execute("UPDATE sessions SET revoked=1 WHERE username=?", (u,))
        return cur.rowcount


def revoke_all(keep_token: str = "") -> int:
    keep = _sha(keep_token) if keep_token else ""
    with _db() as c:
        if keep:
            cur = c.execute("UPDATE sessions SET revoked=1 WHERE token_hash<>?", (keep,))
        else:
            cur = c.execute("UPDATE sessions SET revoked=1")
        return cur.rowcount


def verify_access(token: str) -> bool:
    return token_user(token) is not None


def token_user(token: str) -> str | None:
    """合法 access token → 回 username(sub),否則 None;同時檢查帳號仍存在/啟用/未過期。"""
    pl = _jwt_decode(str(token or ""), _secret())
    if not (pl and pl.get("typ") == "access" and pl.get("sub")):
        return None
    u = str(pl["sub"])
    with _db() as c:
        row = c.execute("SELECT enabled, expires_at FROM users WHERE username=?", (u,)).fetchone()
    if row is None or not row["enabled"] or _expired(row["expires_at"]):
        return None
    return u
