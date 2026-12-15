"""Smoke for Comfy 伺服器設定(系統設置 › 🧩 Comfy):多個 IP/Port、默認、連通測試、每台各自的釋放策略。

純 CPU、不啟動 Comfy(用本機假 HTTP 伺服器模擬 /system_stats 與 /free)。
用法: python tests/_smoke_comfy.py
"""
from __future__ import annotations

import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from kietela import comfy  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS = 0


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


class StatsHandler(BaseHTTPRequestHandler):
    FREE_HITS: list[dict] = []

    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        if self.path == "/system_stats":
            self.wfile.write(json.dumps({
                "system": {"comfyui_version": "0.45.0", "python_version": "3.12"},
                "devices": [{"name": "cuda:0 NVIDIA GeForce RTX 4090",
                             "vram_total": 25757220864, "vram_free": 21000000000}],
            }).encode())
        else:
            self.wfile.write(b'{"x":1}')

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(n) if n else b""
        StatsHandler.FREE_HITS.append({"path": self.path, "body": raw.decode("utf-8", "replace")})
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, *a):
        pass


class OldHandler(BaseHTTPRequestHandler):
    """沒有 /system_stats 的舊版 / 反代。"""
    def do_GET(self):
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'{"x":1}')

    def log_message(self, *a):
        pass


def serve(handler, port):
    srv = HTTPServer(("127.0.0.1", port), handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    time.sleep(0.3)
    return srv


def main() -> None:
    # 1. URL 組裝
    ok(comfy.base_url({"host": "http://192.168.1.8:8188", "port": 8188}) == "http://192.168.1.8:8188",
       "url: 貼完整網址會拆成主機")
    ok(comfy.base_url({"host": "127.0.0.1", "port": 8188}) == "http://127.0.0.1:8188", "url: host+port")
    ok(comfy.base_url({"host": "myhost", "port": 443, "https": True}) == "https://myhost", "url: https 443 省略端口")
    ok(comfy.base_url({"host": "10.0.0.5", "port": 7860}) == "http://10.0.0.5:7860", "url: 自訂端口")
    ok(comfy.base_url({"host": "", "port": 8188}) == "http://:8188", "url: 空主機(僅供邊界檢查)")

    # 2. 連通測試(假伺服器)
    srv_new = serve(StatsHandler, 18288)
    srv_old = serve(OldHandler, 18289)
    r = comfy.probe({"host": "127.0.0.1", "port": 18288})
    ok(r.get("ok") and r.get("version") == "0.45.0", f"probe: /system_stats 版本 ({r.get('version')})")
    ok(abs(float(r.get("vram_total_gb") or 0) - 25.8) < 0.2, f"probe: VRAM 總量 ({r.get('vram_total_gb')})")
    ok(r.get("gpu") and "4090" in r["gpu"], "probe: GPU 名稱")
    r2 = comfy.probe({"host": "127.0.0.1", "port": 18289})
    ok(r2.get("ok"), "probe: 無 /system_stats → /object_info 回退")
    r3 = comfy.probe({"host": "127.0.0.1", "port": 18290})
    ok(not r3.get("ok") and "連不上" in str(r3.get("error")), "probe: 未開端口 → 清楚的失敗訊息")

    # 3. 儲存與默認(透過 API)
    c = TestClient(app.app)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    body = {"servers": [
        {"name": "本機", "host": "http://127.0.0.1:8188", "port": 8188},
        {"name": "工作站", "host": "192.168.1.20", "port": 8188, "https": False},
        {"name": "跳過(空 host)", "host": "", "port": 8188},
    ], "default": "工作站"}
    sv = c.post("/api/comfy/servers", headers=h, json=body).json()
    ok(len(sv.get("servers", [])) == 2, f"save: 空 host 被略過 ({len(sv.get('servers', []))})")
    ok(all(s.get("id") for s in sv["servers"]), "save: 每筆都配 id")
    ok(sv["servers"][0]["host"] == "127.0.0.1", f"save: 主機已正規化 ({sv['servers'][0]['host']})")
    ok(sv.get("default") == sv["servers"][0]["id"], "save: 無效默認 → 回退第一筆")
    first = sv["servers"][0]["id"]
    sv2 = c.post("/api/comfy/servers", headers=h, json={"servers": sv["servers"], "default": first}).json()
    ok(sv2.get("default") == first, "save: 默認可指定")
    got = c.get("/api/comfy/servers", headers=h).json()
    ok(len(got.get("servers", [])) == 2 and got.get("default") == first, "get: 讀回一致")
    ok(comfy.default_base_url() == "http://127.0.0.1:8188", f"resolve: 默認 URL ({comfy.default_base_url()})")
    ok(comfy.resolve(sv["servers"][1]["id"])["name"] == "工作站", "resolve: 按 id 取")

    # 4. API 連通測試(表單草稿 / sid)
    t = c.post("/api/comfy/test", headers=h, json={"host": "127.0.0.1", "port": 18288}).json()
    ok(t.get("ok") and t.get("version") == "0.45.0", "API test: 草稿可直接測")

    # 5. 釋放資源(/free)
    live = c.post("/api/comfy/servers", headers=h, json={
        "servers": [{"name": "假 Comfy", "host": "127.0.0.1", "port": 18288, "free_after": True}],
        "default": ""}).json()
    sid_live = live["servers"][0]["id"]
    StatsHandler.FREE_HITS.clear()
    fr = c.post("/api/comfy/free", headers=h, json={"sid": sid_live}).json()
    ok(fr.get("ok") and fr.get("status") == 200, f"free: 單一伺服器 /free ({fr})")
    hit = StatsHandler.FREE_HITS[-1] if StatsHandler.FREE_HITS else {}
    ok(hit.get("path") == "/free" and "unload_models" in hit.get("body", ""),
       "free: POST /free 帶 unload_models/free_memory")

    # 6. 每台各自的 free_after(常駐 vs 完成即釋放)
    ok(live["servers"][0].get("free_after") is True, "per-server: 新增時帶 free_after=True 保留")
    ok(c.get("/api/comfy/servers", headers=h).json()["servers"][0].get("free_after") is True,
       "per-server: 讀回 ON")
    two = c.post("/api/comfy/servers", headers=h, json={"servers": [
        {**live["servers"][0], "name": "常駐", "free_after": False},
        {"name": "釋放", "host": "127.0.0.1", "port": 18288, "free_after": True},
    ], "default": sid_live}).json()
    ok(two["servers"][0].get("free_after") is False and two["servers"][1].get("free_after") is True,
       "per-server: 同一份清單可各自 ON/OFF")
    StatsHandler.FREE_HITS.clear()
    comfy.release_if_enabled()
    for _ in range(40):
        if StatsHandler.FREE_HITS:
            break
        time.sleep(0.1)
    ok(len(StatsHandler.FREE_HITS) == 1, f"per-server: 只釋放 ON 的那台(打了 {len(StatsHandler.FREE_HITS)} 次)")
    c.post("/api/comfy/servers", headers=h, json={"servers": [
        {**two["servers"][0], "free_after": False}, {**two["servers"][1], "free_after": False}],
        "default": sid_live})
    StatsHandler.FREE_HITS.clear()
    comfy.release_if_enabled()
    time.sleep(0.4)
    ok(len(StatsHandler.FREE_HITS) == 0, "per-server: 全 OFF 不觸發")

    # 7. 未開端口
    dead = comfy.free_server({"host": "127.0.0.1", "port": 18290})
    ok(not dead.get("ok") and dead.get("error"), "free: 未開端口 → 失敗訊息")

    # 8. 清理設定(避免汙染使用者的真實設定)
    c.post("/api/comfy/servers", headers=h, json={"servers": [], "default": ""})
    srv_new.shutdown()
    srv_old.shutdown()
    print(f"\n全部通過:{PASS} 項斷言 ✅")


if __name__ == "__main__":
    main()
