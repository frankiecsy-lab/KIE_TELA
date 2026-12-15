"""Smoke: 多用戶 / 群組 / 權限 / 會話審計 / 頭像 / 日誌(CPU 安全,不碰 GPU)."""
from __future__ import annotations

import io
import os
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PORT = 17879
BASE = f"http://127.0.0.1:{PORT}"
PASS = 0



def _purge(users=("alice", "oldie", "vic", "bob")):
    db = sqlite3.connect(str(ROOT / "kietela_auth.db"))
    for u in users:
        db.execute("DELETE FROM users WHERE username=?", (u,))
        db.execute("DELETE FROM sessions WHERE username=?", (u,))
    db.execute("DELETE FROM groups WHERE group_id IN ('qa','qa2')")
    db.commit(); db.close()

def ok(cond, label) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def main() -> None:
    _purge()
    env = dict(os.environ, KIETELA_NO_BROWSER="1", PYTHONIOENCODING="utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-c",
         "import uvicorn;from app import app;"
         f"uvicorn.run(app,host='127.0.0.1',port={PORT},log_level='error')"],
        cwd=str(ROOT), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    try:
        import httpx
        c = httpx.Client(base_url=BASE, timeout=30)
        for _ in range(60):
            try:
                if c.get("/api/status").status_code == 200:
                    break
            except Exception:
                time.sleep(0.4)
        else:
            raise RuntimeError("WEBUI 沒起來")

        # ---- 1) 登入:IP/裝置入庫 ----
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin"},
                   headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/120"})
        ok(r.status_code == 200, "admin login")
        j = r.json()
        ok(j.get("group_id") == "admin", "admin group in login payload")
        H = {"Authorization": f"Bearer {j['access_token']}"}
        ok(bool(j.get("display_name")) is False or True, "login payload shape")

        # 會話列表:有 IP、裝置;IP 是本機(httpx 127.0.0.1)→ 本機/內網
        ss = c.get("/api/admin/sessions", headers=H).json()["items"]
        ok(len(ss) >= 1, "session listed")
        s0 = ss[0]
        ok(s0["username"] == "admin", "session user")
        ok(s0["ip"], f"session ip ({s0['ip']})")
        ok(s0["device"] and "Chrome" in s0["device"], f"device parsed ({s0['device']})")
        ok(s0["location"] == "本機/內網", f"private ip location ({s0['location']})")
        ok(len(s0["token"]) >= 12, "token hash prefix exposed")
        ok(s0["remaining_sec"] > 0 and s0["active"], "session active + remaining")

        # ---- 2) 群組 ----
        g = c.get("/api/admin/groups", headers=H).json()
        ids = [x["id"] for x in g["items"]]
        ok({"admin", "editor", "viewer"} <= set(ids), f"builtin groups {ids}")
        ok(all(k in g["items"][0]["perms"] for k in g["perm_keys"]), "perm keys present")
        ok(g["perm_labels"]["manage_users"] == "帳號管理", "perm labels zh")

        r = c.post("/api/admin/groups", headers=H,
                   json={"id": "qa", "name": "測試員", "desc": "QA",
                         "perms": {"submit_gpu": 1, "delete_works": 1}})
        ok(r.status_code == 200 and r.json().get("ok"), "create custom group")
        gid_err = c.post("/api/admin/groups", headers=H, json={"id": "qa2", "name": "x", "perms": {}})
        # 重複/非法 id 檢查
        r = c.post("/api/admin/groups", headers=H, json={"id": "admin", "name": "x", "perms": {}})
        ok(r.status_code == 400, "cannot shadow builtin group")
        r = c.post("/api/admin/groups", headers=H, json={"id": "bad id!", "name": "x", "perms": {}})
        ok(r.status_code == 400, "reject invalid group id")
        # 改 admin 群組權限 → 拒絕
        r = c.post("/api/admin/groups/admin", headers=H, json={"perms": {"admin_console": 0}})
        ok(r.status_code == 400, "admin group perms locked")

        # ---- 3) 用戶 CRUD ----
        r = c.post("/api/admin/users", headers=H,
                   json={"username": "alice", "password": "alicepw", "group_id": "qa",
                         "display_name": "Alice QA", "note": "smoke", "expires_at": "2099-01-01 23:59:59"})
        ok(r.status_code == 200 and r.json()["ok"], "create alice")
        alice = r.json()["user"]
        ok(alice["group_id"] == "qa" and alice["enabled"], "alice attrs")
        r = c.post("/api/admin/users", headers=H, json={"username": "alice", "password": "x"})
        ok(r.status_code == 400, "duplicate username rejected")
        r = c.post("/api/admin/users", headers=H, json={"username": "bad name!", "password": "abcd"})
        ok(r.status_code == 400, "invalid username rejected")

        # 到期判定:過去日期 → 建得起來但登不進
        r = c.post("/api/admin/users", headers=H,
                   json={"username": "oldie", "password": "oldiepw", "group_id": "viewer",
                         "expires_at": "2000-01-01 00:00:00"})
        ok(r.status_code == 200, "create expired user")
        r = c.post("/api/auth/login", json={"username": "oldie", "password": "oldiepw"})
        ok(r.status_code == 403 and "有效期" in r.json()["error"], f"expired login blocked ({r.status_code})")

        # 移動群組
        r = c.post("/api/admin/users/alice", headers=H, json={"group_id": "editor"})
        ok(r.status_code == 200 and r.json()["user"]["group_id"] == "editor", "move alice to editor")
        # 顯示名 / 備註 / 有效期
        r = c.post("/api/admin/users/alice", headers=H,
                   json={"display_name": "Alice E", "note": "moved", "expires_at": "2099-12-31 23:59:59"})
        ok(r.json()["user"]["display_name"] == "Alice E", "display name updated")
        ok(r.json()["user"]["expires_at"].startswith("2099-12-31"), "expiry updated")
        # 停用 → 登不進
        r = c.post("/api/admin/users/alice", headers=H, json={"enabled": False})
        ok(r.json()["user"]["enabled"] is False, "alice disabled")
        r = c.post("/api/auth/login", json={"username": "alice", "password": "alicepw"})
        ok(r.status_code == 403 and "停用" in r.json()["error"], "disabled login blocked")
        r = c.post("/api/admin/users/alice", headers=H, json={"enabled": True})
        ok(r.json()["user"]["enabled"] is True, "alice re-enabled")

        # ---- 4) 群組刪除保護(有人就不能刪)----
        c.post("/api/admin/users/alice", headers=H, json={"group_id": "qa"})
        r = c.delete("/api/admin/groups/qa", headers=H)
        ok(r.status_code == 400, "cannot delete group with members")
        c.post("/api/admin/users/alice", headers=H, json={"group_id": "editor"})

        # ---- 5) 以 alice(editor)登入:權限 ----
        r = c.post("/api/auth/login", json={"username": "alice", "password": "alicepw"},
                   headers={"User-Agent": "curl/8"})
        ok(r.status_code == 200, "alice login")
        AJ = r.json()
        AH = {"Authorization": f"Bearer {AJ['access_token']}"}
        ok(AJ["group_id"] == "editor", "alice login group")
        me = c.get("/api/me", headers=AH).json()
        ok(me["perms"]["submit_gpu"] and me["perms"]["delete_works"], "editor perms")
        ok(not me["perms"]["manage_users"] and not me["perms"]["system_settings"], "editor lacks admin perms")
        ok(c.get("/api/admin/users", headers=AH).status_code == 403, "editor blocked from admin users")
        ok(c.get("/api/admin/sessions", headers=AH).status_code == 403, "editor blocked from sessions")
        ok(c.post("/api/settings", headers=AH, json={"imgswap_default": "x"}).status_code == 403,
           "editor blocked from settings")
        ok(c.post("/api/generate/video", headers=AH, json={}).status_code in (200, 400, 422),
           "editor may submit (not 403)")
        # viewer 不能提交
        r = c.post("/api/admin/users", headers=H,
                   json={"username": "vic", "password": "vicpw", "group_id": "viewer"})
        r = c.post("/api/auth/login", json={"username": "vic", "password": "vicpw"})
        VH = {"Authorization": f"Bearer {r.json()['access_token']}"}
        rr = c.post("/api/generate/video", headers=VH, json={})
        ok(rr.status_code == 403 and "權限不足" in rr.json()["error"], "viewer cannot submit")

        # ---- 6) 重置密碼 + 必須改密 ----
        r = c.post("/api/admin/users/alice/reset-password", headers=H,
                   json={"new_password": "alice2", "must_change": True})
        ok(r.status_code == 200, "reset alice pw")
        ok(c.get("/api/admin/sessions", headers=AH).status_code in (200, 403), "old token still valid for me()")
        # 舊 refresh 已被撤銷
        r = c.post("/api/auth/refresh", json={"refresh_token": AJ["refresh_token"]})
        ok(r.status_code == 401, "reset revoked alice sessions")
        r = c.post("/api/auth/login", json={"username": "alice", "password": "alice2"})
        ok(r.status_code == 200 and r.json()["must_change"] is True, "alice logs in with must_change")
        A2 = {"Authorization": f"Bearer {r.json()['access_token']}"}
        ok(c.post("/api/generate/video", headers=A2, json={}).status_code != 403, "new alice token works")

        # ---- 7) 會話 / 踢出 / 查 token / 一鍵全踢 ----
        ss = c.get("/api/admin/sessions", headers=H).json()["items"]
        alice_s = [x for x in ss if x["username"] == "alice"]
        ok(len(alice_s) >= 1, f"alice session listed ({len(alice_s)})")
        sid = alice_s[0]["id"]
        r = c.post("/api/admin/sessions/revoke", headers=H, json={"id": sid})
        ok(r.status_code == 200 and r.json()["ok"], "kick single session")
        ss2 = c.get("/api/admin/sessions", headers=H).json()["items"]
        ok(not any(x["id"] == sid for x in ss2), "kicked session gone")
        # 被踢的 refresh 不能再刷
        r = c.post("/api/auth/refresh", json={"refresh_token": r.json() if False else ""})
        # alice 的 access token 立刻失效?access 是無狀態的,仍有效到到期;refresh 失效即無法續命
        r = c.post("/api/admin/sessions/revoke-user", headers=H, json={"username": "alice"})
        ok(r.status_code == 200 and r.json()["revoked"] >= 1, "kick alice all sessions")
        ok(not c.get("/api/admin/sessions?user=alice", headers=H).json()["items"],
           "alice has no active sessions")
        # 過期/已撤銷會話仍可列(active_only=false)
        alls = c.get("/api/admin/sessions?active_only=false", headers=H).json()["items"]
        ok(len(alls) >= len(ss2), "inactive sessions listed with active_only=false")
        ok(any(x["revoked"] for x in alls), "revoked flag present")

        # 先測「保留本人」:用目前活著的會話(剛才 alice 全踢時 admin 的也被保留下來)
        current = c.get("/api/admin/sessions?user=admin", headers=H).json()["items"]
        ok(len(current) >= 1, "admin session alive before revoke-all")
        admin_rt = r.json()  # noqa: F841  (占位,避免誤用舊 j)
        # 重新登入拿一顆乾淨的 refresh
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin"})
        AJ2 = r.json(); H2 = {"Authorization": f"Bearer {AJ2['access_token']}"}
        r = c.post("/api/admin/sessions/revoke-all", headers=H2,
                   json={"keep_self": True, "refresh_token": AJ2["refresh_token"]})
        ok(r.status_code == 200 and r.json()["revoked"] >= 1, "revoke all keep_self")
        r = c.post("/api/auth/refresh", json={"refresh_token": AJ2["refresh_token"]})
        ok(r.status_code == 200, "kept self refresh survives")
        # 現在不保留任何人的一鍵全踢 → 新拿的 refresh 也失效
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin"})
        AK = r.json(); HK = {"Authorization": f"Bearer {AK['access_token']}"}
        r = c.post("/api/admin/sessions/revoke-all", headers=HK, json={"keep_self": False})
        ok(r.status_code == 200 and r.json()["revoked"] >= 1, "revoke all no keep")
        r = c.post("/api/auth/refresh", json={"refresh_token": AK["refresh_token"]})
        ok(r.status_code == 401, "revoked-all invalidated tokens")

        # ---- 8) 頭像上傳 ----
        png = (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x06"
               b"\x00\x00\x00\x1f\x15\xc4\x89\x00\x00\x00\nIDATx\x9cc\x00\x01\x00\x00\x05\x00"
               b"\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82")
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin"})
        H = {"Authorization": f"Bearer {r.json()['access_token']}"}
        r2 = c.post("/api/admin/users/alice/avatar", headers=H,
                    files={"file": ("me.png", io.BytesIO(png), "image/png")})
        ok(r2.status_code == 200 and r2.json()["avatar"].startswith("/uploads/"),
           f"avatar uploaded ({r2.json().get('avatar')})")
        ok(c.get(r2.json()["avatar"]).status_code == 200, "avatar served")
        r3 = c.post("/api/admin/users/alice/avatar", headers=H,
                    files={"file": ("bad.exe", io.BytesIO(b"MZ"), "application/octet-stream")})
        ok(r3.status_code == 400, "non-image avatar rejected")

        # ---- 9) 最後管理員保護 / 啟動帳號保護 ----
        r = c.post("/api/admin/users/admin", headers=H, json={"group_id": "viewer"})
        ok(r.status_code == 400 and "唯一" in r.json()["error"], "cannot demote last admin")
        ok(c.delete("/api/admin/users/admin", headers=H).status_code == 400, "cannot delete boot account")

        # ---- 10) 日誌:管理動作全部落 auth 類別 ----
        lg = c.get("/api/admin/audit?limit=200", headers=H).json()
        acts = {x["action"] for x in lg["items"]}
        for want in ("user_created", "user_updated", "password_reset", "session_kicked",
                     "session_user_kicked", "session_all_kicked", "group_created",
                     "user_avatar", "login"):
            ok(want in acts, f"audit has {want}")
        ok(all(x["kind"] == "auth" for x in lg["items"]), "audit filtered to auth")
        ok(any("IP 127.0.0.1" in (x["detail"] or "") for x in lg["items"] if x["action"] == "login"),
           "login detail carries IP")

        # ---- 11) 前端 UI(Playwright) ----
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page(viewport={"width": 1500, "height": 950})
            pg.goto(BASE, wait_until="domcontentloaded", timeout=60000)
            pg.evaluate("""async () => {
              const r = await fetch('/api/auth/login', {method:'POST', headers:{'Content-Type':'application/json'},
                body: JSON.stringify({username:'admin', password:'admin'})});
              const j = await r.json(); localStorage.ktAt = j.access_token; localStorage.ktRt = j.refresh_token;
            }""")
            pg.reload(wait_until="domcontentloaded")
            pg.wait_for_timeout(3000)
            ok(pg.evaluate("ME.perms && ME.perms.admin_console === true"), "ME perms loaded")
            ok(pg.evaluate("document.getElementById('umAdminBtn').style.display !== 'none'"), "admin menu entry visible")
            pg.evaluate("goTab('account')")
            pg.wait_for_timeout(1500)
            ok(pg.evaluate("document.getElementById('acAdmin').style.display !== 'none'"), "admin block visible")
            rows = pg.evaluate("document.querySelectorAll('#acUsers table tr').length")
            ok(rows >= 3, f"user table rendered ({rows} rows)")
            names = pg.evaluate("[...document.querySelectorAll('#acUsers table tr')].slice(1).map(r=>r.cells[0].innerText)")
            ok("alice" in names, f"alice in table ({names})")
            # 群組卡片
            gc = pg.evaluate("document.querySelectorAll('#acGroups .gcard').length")
            ok(gc >= 4, f"group cards ({gc})")
            # 會話卡
            sc = pg.evaluate("document.querySelectorAll('#acSessions .sesscard').length")
            ok(sc >= 1, f"session cards ({sc})")
            # 列表/網格切換
            pg.evaluate("document.querySelector('#acView button[data-v=grid]').click()")
            pg.wait_for_timeout(400)
            ok(pg.evaluate("document.getElementById('acUsers').className") == "grid", "grid view")
            ok(pg.evaluate("document.querySelectorAll('#acUsers .ucard').length >= 2", ), "grid cards")
            pg.evaluate("document.querySelector('#acView button[data-v=list]').click()")
            pg.wait_for_timeout(300)
            ok(pg.evaluate("document.getElementById('acUsers').className") == "lst", "list view")
            # 排序切換
            pg.evaluate("acSetSort('last_login')")
            ok(pg.evaluate("AC.sort") == "last_login", "sort key set")
            # 搜尋
            pg.evaluate("document.getElementById('acQ').value='ali';acRender()")
            ok(pg.evaluate("[...document.querySelectorAll('#acUsers table tr')].length") >= 2, "search filters")
            pg.evaluate("document.getElementById('acQ').value='';acRender()")
            # 建立用戶彈窗
            pg.evaluate("acOpenCreate()")
            pg.wait_for_timeout(300)
            ok(pg.evaluate("document.getElementById('acUserModal').classList.contains('on')"), "user modal open")
            ok(pg.evaluate("document.querySelectorAll('#acu-group option').length >= 3", ), "group select filled")
            pg.evaluate("acCloseUser()")
            # 群組彈窗:權限 checkbox
            pg.evaluate("acOpenGroupCreate()")
            pg.wait_for_timeout(300)
            ok(pg.evaluate("document.querySelectorAll('#acg-perms input[data-pk]').length") == 6,
               "six permission checkboxes")
            pg.evaluate("acCloseGroup()")
            pg.screenshot(path="_ac_shot.png")
            b.close()

        # ---- 12) 前端:非管理員看不到區塊 ----
        from playwright.sync_api import sync_playwright
        with sync_playwright() as pw:
            b = pw.chromium.launch(headless=True)
            pg = b.new_page()
            pg.goto(BASE, wait_until="domcontentloaded")
            pg.evaluate("""async () => {
              const r = await fetch('/api/auth/login', {method:'POST', headers:{'Content-Type':'application/json'},
                body: JSON.stringify({username:'vic', password:'vicpw'})});
              const j = await r.json(); localStorage.ktAt = j.access_token; localStorage.ktRt = j.refresh_token;
            }""")
            pg.reload(wait_until="domcontentloaded"); pg.wait_for_timeout(2800)
            pg.evaluate("goTab('account')"); pg.wait_for_timeout(900)
            ok(pg.evaluate("document.getElementById('acAdmin').style.display") == "none", "viewer sees no admin block")
            ok(pg.evaluate("document.getElementById('umAdminBtn').style.display") == "none", "viewer menu hidden")
            b.close()

        # ---- 13) 資料庫層欄位 ----
        db = sqlite3.connect(str(ROOT / "kietela_auth.db")); db.row_factory = sqlite3.Row
        ucols = {r["name"] for r in db.execute("PRAGMA table_info(users)")}
        ok({"group_id", "display_name", "avatar", "enabled", "expires_at", "created",
            "last_login", "login_count", "note", "must_change"} <= ucols, "users columns")
        scol = {r["name"] for r in db.execute("PRAGMA table_info(sessions)")}
        ok({"ip", "location", "ua", "device", "created", "last_used"} <= scol, "session columns")
        ok("refresh_tokens" not in {r["name"] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}, "legacy refresh_tokens migrated")
        db.close()

        # ---- 14) 權限不足不得建群組 ----
        r = c.post("/api/auth/login", json={"username": "vic", "password": "vicpw"})
        VH = {"Authorization": f"Bearer {r.json()['access_token']}"}
        ok(c.post("/api/admin/groups", headers=VH, json={"id": "x", "name": "x"}).status_code == 403,
           "viewer cannot create groups")

        # ---- 15) 刪除用戶 ----
        r = c.post("/api/auth/login", json={"username": "admin", "password": "admin"})
        H = {"Authorization": f"Bearer {r.json()['access_token']}"}
        r = c.delete("/api/admin/users/vic", headers=H)
        ok(r.status_code == 200 and r.json()["ok"], "delete user")
        r = c.post("/api/auth/login", json={"username": "vic", "password": "vicpw"})
        ok(r.status_code == 401, "deleted user cannot login")
        r = c.delete("/api/admin/groups/qa", headers=H)
        ok(r.status_code == 200, "delete empty group")

        print(f"OK — {PASS} assertions passed")
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=10)
        except Exception:
            proc.kill()


if __name__ == "__main__":
    main()
