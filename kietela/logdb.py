# -*- coding: utf-8 -*-
"""KIETELA 系統日誌 + 任務持久化:與帳號庫同檔(kietela_auth.db),stdlib sqlite3,零新依賴。

- events:記錄所有使用者/系統操作(登入、登出、改密、任務提交/完成/失敗/取消、
  設定修改、服務重啟、serve 啟停、作品刪除、MCP 工具呼叫…),可供 /api/logs
  以關鍵字/類別/級別/用戶過濾、排序、分頁查詢。
- tasks:佇列任務快照(每次狀態變化落庫),重啟後歷史不丟失;啟動時把仍處於
  queued/running 的任務標記為 interrupted(服務重啟中斷)。
- 日誌寫入失敗不影響主流程(log/task_save 內部吞異常);events 超過 MAX_EVENTS
  自動丟棄最舊,防止無限膨脹。
"""
from __future__ import annotations

import sqlite3
import time
from typing import Any

from .config import ROOT

DB_PATH = ROOT / "kietela_auth.db"
MAX_EVENTS = 20000
LEVELS = ("info", "warn", "error")

TASK_COLS = ("id", "user", "kind", "title", "status", "created", "created_ts",
             "started_at", "finished_at", "elapsed_sec", "error", "out_rel",
             "params_display", "progress_text")


def _db() -> sqlite3.Connection:
    c = sqlite3.connect(str(DB_PATH), timeout=10)
    c.row_factory = sqlite3.Row
    return c


def init_logdb() -> None:
    """建表/索引(冪等,TaskQueue 初始化時呼叫)。"""
    with _db() as c:
        c.execute("CREATE TABLE IF NOT EXISTS events("
                  "id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, "
                  "user TEXT NOT NULL, kind TEXT NOT NULL, action TEXT NOT NULL, "
                  "level TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '')")
        c.execute("CREATE INDEX IF NOT EXISTS ix_events_ts ON events(ts)")
        c.execute("CREATE INDEX IF NOT EXISTS ix_events_kind ON events(kind)")
        c.execute("CREATE TABLE IF NOT EXISTS tasks("
                  "id TEXT PRIMARY KEY, user TEXT, kind TEXT, title TEXT, status TEXT,"
                  "created TEXT, created_ts REAL, started_at TEXT, finished_at TEXT,"
                  "elapsed_sec REAL, error TEXT, out_rel TEXT, params_display TEXT,"
                  "progress_text TEXT, updated TEXT)")
        c.execute("CREATE INDEX IF NOT EXISTS ix_tasks_cts ON tasks(created_ts)")


# ---------------------------------------------------------------------------
# 事件日誌
# ---------------------------------------------------------------------------
def log(user: str, kind: str, action: str, detail: str = "", level: str = "info") -> None:
    """寫一筆系統日誌;任何異常都吞掉(日誌不能拖垮主流程)。"""
    try:
        with _db() as c:
            c.execute("INSERT INTO events(ts,user,kind,action,level,detail) VALUES(?,?,?,?,?,?)",
                      (time.strftime("%Y-%m-%d %H:%M:%S"), str(user or "-"),
                       str(kind or "sys")[:40], str(action or "")[:300],
                       level if level in LEVELS else "info", str(detail or "")[:2000]))
            row = c.execute("SELECT MAX(id)-? AS cut FROM events", (MAX_EVENTS,)).fetchone()
            if row and row["cut"] and row["cut"] > 0:
                c.execute("DELETE FROM events WHERE id<=?", (row["cut"],))
    except Exception:
        pass


def query(q: str = "", kind: str = "", level: str = "", user: str = "",
          limit: int = 200, offset: int = 0, order: str = "desc") -> dict[str, Any]:
    """分級過濾查詢;回傳 {items,total,kinds,users}(kinds/users 餵下拉選單)。"""
    try:
        lim = max(10, min(2000, int(limit)))
        off = max(0, int(offset))
    except (TypeError, ValueError):
        lim, off = 200, 0
    where: list[str] = []
    args: list[Any] = []
    if str(q or "").strip():
        where.append("(action LIKE ? OR detail LIKE ? OR user LIKE ? OR kind LIKE ?)")
        args += [f"%{str(q).strip()}%"] * 4
    if kind:
        where.append("kind=?")
        args.append(str(kind))
    if level in LEVELS:
        where.append("level=?")
        args.append(level)
    if user:
        where.append("user=?")
        args.append(str(user))
    wsql = ("WHERE " + " AND ".join(where)) if where else ""
    dirn = "ASC" if str(order) == "asc" else "DESC"
    try:
        with _db() as c:
            total = c.execute(f"SELECT COUNT(*) AS n FROM events {wsql}", args).fetchone()["n"]
            rows = c.execute(
                f"SELECT id,ts,user,kind,action,level,detail FROM events {wsql} "
                f"ORDER BY id {dirn} LIMIT ? OFFSET ?", args + [lim, off]).fetchall()
            kinds = [r["kind"] for r in c.execute("SELECT DISTINCT kind FROM events ORDER BY kind")]
            users = [r["user"] for r in c.execute(
                "SELECT DISTINCT user FROM events WHERE user<>'-' ORDER BY user")]
        return {"items": [dict(r) for r in rows], "total": int(total),
                "kinds": kinds, "users": users}
    except Exception as exc:
        return {"items": [], "total": 0, "kinds": [], "users": [], "error": str(exc)}


def clear_events() -> int:
    with _db() as c:
        return c.execute("DELETE FROM events").rowcount


# ---------------------------------------------------------------------------
# 任務持久化(佇列歷史跨重啟)
# ---------------------------------------------------------------------------
def task_save(task: dict[str, Any]) -> None:
    """任務快照落庫(INSERT OR REPLACE);只存列表需要的欄位,log 在 LOGS_DIR 檔。"""
    try:
        vals = [task.get(k) for k in TASK_COLS]
        with _db() as c:
            c.execute("INSERT OR REPLACE INTO tasks(" + ",".join(TASK_COLS) + ",updated) "
                      "VALUES(" + ",".join(["?"] * (len(TASK_COLS) + 1)) + ")",
                      vals + [time.strftime("%Y-%m-%d %H:%M:%S")])
    except Exception:
        pass


def task_get(task_id: str) -> dict[str, Any] | None:
    try:
        with _db() as c:
            row = c.execute("SELECT * FROM tasks WHERE id=?", (str(task_id),)).fetchone()
        return dict(row) if row else None
    except Exception:
        return None


def tasks_list(limit: int = 200) -> list[dict[str, Any]]:
    try:
        lim = max(10, min(1000, int(limit)))
    except (TypeError, ValueError):
        lim = 200
    try:
        with _db() as c:
            rows = c.execute("SELECT * FROM tasks ORDER BY created_ts DESC LIMIT ?", (lim,)).fetchall()
        return [dict(r) for r in rows]
    except Exception:
        return []


def counts(paused: int = 0) -> dict[str, int]:
    out = {"queued": 0, "running": 0, "done": 0, "failed": 0,
           "cancelled": 0, "interrupted": 0, "paused": int(paused)}
    try:
        with _db() as c:
            for r in c.execute("SELECT status, COUNT(*) AS n FROM tasks GROUP BY status"):
                if r["status"] in out:
                    out[r["status"]] = int(r["n"])
    except Exception:
        pass
    return out


def mark_interrupted() -> int:
    """啟動回收:上次進程遺留的 queued/running → interrupted。"""
    try:
        with _db() as c:
            cur = c.execute(
                "UPDATE tasks SET status='interrupted', error='服務重啟中斷', finished_at=? "
                "WHERE status IN ('queued','running')", (time.strftime("%Y-%m-%d %H:%M:%S"),))
            return cur.rowcount
    except Exception:
        return 0


def clear_finished() -> int:
    try:
        with _db() as c:
            return c.execute("DELETE FROM tasks WHERE status IN "
                             "('done','failed','cancelled','interrupted')").rowcount
    except Exception:
        return 0
