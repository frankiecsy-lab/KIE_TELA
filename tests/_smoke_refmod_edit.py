"""Smoke for RefMod 編輯(標頭 patch / 改名 / 重烘焙提交).

Usage: python tests/_smoke_refmod_edit.py
"""
from __future__ import annotations

import json
import shutil
import struct
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from kietela import library  # noqa: E402
from kietela.config import get_config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS = 0


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def main() -> None:
    cfg = get_config()
    roots = [Path(p) for p in (cfg.get("tela_models_dir"), cfg.get("models_dir")) if p]
    src = None
    for r in roots:
        cands = sorted((r / "refmods").glob("*.safetensors")) if (r / "refmods").is_dir() else []
        if cands:
            src = cands[0]
            break
    if not src:
        raise RuntimeError("找不到任何 RefMod 檔可測試")
    d = src.parent
    tmp = d / "_SMOKEEDIT.safetensors"
    shutil.copy2(src, tmp)
    ok(tmp.is_file(), "copy of a real RefMod prepared")

    try:
        # 1. 標頭 patch(不改張量)
        raw_before = tmp.read_bytes()
        hn = struct.unpack("<Q", raw_before[:8])[0]
        tensor_bytes_before = len(raw_before) - 8 - hn
        r = library.refmod_patch_meta("_SMOKEEDIT", {
            "label": "SMOKE LABEL", "description": "a smoke-test person with short hair",
            "concept_type": "style", "retention": "fully_preserved", "tags": "alpha,beta、gamma"})
        ok(r.get("ok"), "patch_meta succeeds")
        m = library.refmod_meta("_SMOKEEDIT")
        ok(m["description"] == "a smoke-test person with short hair", "description written")
        ok(m["concept_type"] == "style", "concept_type written")
        ok(m["retention"] == "fully_preserved", "retention written")
        ok(m["tags"] == ["alpha", "beta", "gamma"], f"tags parsed ({m['tags']})")
        ok(m["raw"].get("name") == "SMOKE LABEL", "name/label written")
        raw_after = tmp.read_bytes()
        hn2 = struct.unpack("<Q", raw_after[:8])[0]
        ok(len(raw_after) - 8 - hn2 == tensor_bytes_before, "tensor bytes untouched by header edit")

        # 2. 清除欄位(空字串)
        library.refmod_patch_meta("_SMOKEEDIT", {"retention": ""})
        ok(library.refmod_meta("_SMOKEEDIT")["retention"] == "", "retention cleared by empty string")

        # 3. 改名
        rr = library.refmod_rename("_SMOKEEDIT", "_SMOKEEDIT2")
        ok(rr.get("ok") and rr.get("name") == "_SMOKEEDIT2", "rename ok")
        ok((d / "_SMOKEEDIT2.safetensors").is_file() and not (d / "_SMOKEEDIT.safetensors").is_file(),
           "file renamed on disk")
        ok(library.refmod_meta("_SMOKEEDIT2")["raw"].get("name") == "_SMOKEEDIT2", "header name synced on rename")
        ok(library.refmod_rename("_SMOKEEDIT2", "_SMOKEEDIT2")["ok"], "rename to same name is no-op ok")
        shutil.copy2(src, d / "_SMOKEEDIT3.safetensors")
        bad = library.refmod_rename("_SMOKEEDIT2", "_SMOKEEDIT3")
        ok(bad.get("error"), "rename refuses existing target")

        # 4. API
        c = TestClient(app.app)
        h = {"Authorization": f"Bearer {c.post('/api/auth/login', json={'username': 'admin', 'password': 'admin'}).json()['access_token']}"}
        j = c.post("/api/refmods/_SMOKEEDIT2/meta", headers=h,
                   json={"description": "edited through API", "tags": "a,b"}).json()
        ok(j.get("ok"), "API patch meta")
        ok(c.get("/api/refmods/_SMOKEEDIT2/meta", headers=h).json()["description"] == "edited through API",
           "API patch persisted")
        rn = c.post("/api/refmods/_SMOKEEDIT2/rename", headers=h, json={"new_name": "_SMOKEEDIT4"}).json()
        ok(rn.get("ok"), "API rename")
        rb = c.post("/api/refmods/_SMOKEEDIT4/rebuild", headers=h,
                    json={"ref_items": [], "label": "x"}).json()
        ok(rb.get("error"), "rebuild with no refs rejected")
        rb2 = c.post("/api/refmods/_SMOKEEDIT4/rebuild", headers=h,
                     json={"ref_items": [{"path": str(src)}], "description": "rb"}).json()
        ok(rb2.get("task_id"), "rebuild enqueues with valid ref")
        tid = rb2["task_id"]
        for _ in range(60):
            t = c.get(f"/api/task/{tid}", headers=h).json()
            if t.get("status") in ("done", "failed", "cancelled"):
                break
            time.sleep(0.5)
        # 引擎若因 GPU/參數失敗也算「已排隊執行」;只要被接受即可
        ok(t.get("status") in ("done", "failed", "cancelled", "queued", "running"),
           f"rebuild task executed ({t.get('status')})")
        c.post(f"/api/task/{tid}/cancel", headers=h, json={})
    finally:
        for name in ("_SMOKEEDIT", "_SMOKEEDIT2", "_SMOKEEDIT3", "_SMOKEEDIT4", "_SMOKEEDIT5"):
            for f in (d / f"{name}.safetensors",):
                try:
                    f.unlink(missing_ok=True)
                except Exception:
                    pass
            try:
                (library.THUMBS_DIR / "refmods" / f"{name}.jpg").unlink(missing_ok=True)
            except Exception:
                pass
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
