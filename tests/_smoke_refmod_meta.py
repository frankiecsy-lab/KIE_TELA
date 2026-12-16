"""Smoke for RefMod 參數彈窗後端:refmod_meta 解析 + list 補充欄位 + API.

Usage: python tests/_smoke_refmod_meta.py
"""
from __future__ import annotations

import json
import struct
import sys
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
    refmods = []
    for r in roots:
        d = r / "refmods"
        if d.is_dir():
            refmods += sorted(d.glob("*.safetensors"))
    ok(bool(refmods), f"found {len(refmods)} refmod files on disk")

    names = [f.stem for f in refmods]
    lst = library.refmods_list()
    ok(any(x["name"] in names for x in lst), "refmods_list covers disk files")
    ok(all("kind" in x for x in lst if x["name"] in names), "list items enriched with kind")
    ok(all("format_version" in x for x in lst if x["name"] in names), "list items enriched with format_version")
    ok(all("dtype" in x for x in lst if x["name"] in names), "list items enriched with dtype")

    # 找一個 bundle 與一個單檔做深入驗證(沒有就用第一個)
    bundle = next((n for n in names if len(library.refmod_meta(n).get("members") or []) > 1), None)
    single = next((n for n in names if not library.refmod_meta(n).get("members")), None)
    if single:
        m = library.refmod_meta(single)
        ok(m["kind"] in ("image", "audio", "video"), f"{single}: kind={m['kind']}")
        ok(m["format_version"] in (1, 2, 3, 4), f"{single}: v{m['format_version']}")
        ok(bool(m["tensors"]) and m["tensors"][0]["dtype"] in ("BF16", "F16", "F32"),
           f"{single}: tensor dtype readable")
        ok(bool(m["shape"]), f"{single}: shape readable")
        ok(m["mb"] > 0, f"{single}: file size")
    if bundle:
        m = library.refmod_meta(bundle)
        ok(m["kind"] == "bundle" and m["format_version"] == 5, f"{bundle}: bundle v5")
        ok(len(m["members"]) >= 2, f"{bundle}: {len(m['members'])} members")
        ok(all("kind" in x and "latent_t" in x for x in m["members"]), "bundle members parsed")
        kinds = {x["kind"] for x in m["members"]}
        ok(kinds <= {"image", "video", "audio"}, f"member kinds {kinds}")

    # 明文非法的名稱 → 明確錯誤
    bad = library.refmod_meta("__does_not_exist__")
    ok(bad.get("error"), "missing refmod returns error field")

    # API(直接簽發 token,不依賴 admin 密碼;與 _smoke_comfy 同法)
    c = TestClient(app.app)
    from kietela import auth
    h = {"Authorization": f"Bearer {auth._issue_pair('admin')['access_token']}"}
    n = (single or names[0])
    r = c.get(f"/api/refmods/{n}/meta", headers=h)
    ok(r.status_code == 200, "API meta 200")
    j = r.json()
    for k in ("name", "kind", "format_version", "dtype", "shape", "tensors", "members", "raw", "mb"):
        ok(k in j, f"API meta has {k}")
    r2 = c.get("/api/refmods/__nope__/meta", headers=h)
    ok(r2.status_code == 200 and r2.json().get("error"), "API missing refmod returns error")

    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
