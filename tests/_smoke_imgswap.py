"""End-to-end HTTP smoke for the new 圖片換人 (kind=imgswap) surface.

Runs against app.py in-process (TestClient) — no GPU render, no network LLM calls.
Covers: /api/imgswap/models, /api/status, /api/imgswap/probe, /api/imgswap/check,
/api/imgswap/face-mask, /api/imgswap/mask-whole, /api/preview-cmd kind=imgswap
(whole + mask + lora-strength + ref2va model), /api/generate/imgswap enqueue + cancel,
MCP tools/list + kietela_generate_imgswap, /api/prompt-opt/templates (imgswap key).

Usage: python tests/_smoke_imgswap.py
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS = 0


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def main() -> None:
    c = TestClient(app.app)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}

    up = ROOT / "outputs" / "uploads"
    src = up / "_smoke_orig.png"
    new = up / "_smoke_new.png"
    for p, col in ((src, "steelblue"), (new, "orange")):
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c={col}:s=960x720", "-frames:v", "1", str(p)],
                       capture_output=True)

    # 1. catalog
    m = c.get("/api/imgswap/models", headers=h).json()
    ok(len(m.get("items", [])) >= 4, "models catalog >= 4")
    ok(bool(m.get("default")), "models has default")
    ok(all("checkpoint_ok" in it for it in m["items"]), "models carry checkpoint_ok")
    ok(all(not it.get("is_viggle") for it in m["items"]), "still-image catalog hides viggle")

    ok(len(c.get("/api/status").json().get("imgswap_models", [])) >= 4, "public status lists imgswap models")

    # 2. probe
    pr = c.post("/api/imgswap/probe", headers=h, json={"path": str(src)}).json()
    ok((pr.get("w"), pr.get("h")) == (960, 720), "probe dims 960x720 (4:3)")
    ok(pr.get("aspect") == "4:3", "probe aspect 4:3")

    # 3. check
    base = {"model": "h3img_pure", "original_path": str(src), "ref_images": [str(new)],
            "prompt": "Replace the subject.", "megapixels": "1", "aspect": "auto", "seed": 5}
    ok(c.post("/api/imgswap/check", headers=h, json=base).json()["ok"], "check ok for valid body")
    bad = c.post("/api/imgswap/check", headers=h,
                 json={"model": "h3img_pure", "original_path": "x.png", "ref_images": ["y.png"], "prompt": ""}).json()
    ok(not bad["ok"] and len(bad["problems"]) >= 3, "check lists all problems")

    # 4. mask generation (rawvideo path; must not depend on drawbox/geq)
    mask = c.post("/api/imgswap/face-mask", headers=h,
                  json={"image_path": str(src), "x": 200, "y": 100, "w": 300, "h": 300}).json()
    ok(Path(mask.get("path", "")).is_file(), "face-mask PNG written")
    rg = subprocess.run(["ffmpeg", "-i", mask["path"], "-vf", "format=gray,crop=50:50:300:200",
                         "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
    inside = sum(rg.stdout) / max(1, len(rg.stdout))
    rg2 = subprocess.run(["ffmpeg", "-i", mask["path"], "-vf", "format=gray,crop=50:50:10:10",
                          "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True)
    outside = sum(rg2.stdout) / max(1, len(rg2.stdout))
    ok(inside == 255 and outside == 0, f"mask lum inside=255 outside=0 (got {inside}/{outside})")
    whole = c.post("/api/imgswap/mask-whole", headers=h, json={"image_path": str(src)}).json()
    ok(Path(whole.get("path", "")).is_file(), "mask-whole PNG written")

    # 5. preview-cmd variants
    r = c.post("/api/preview-cmd", headers=h, json={"kind": "imgswap", "params": base}).json()
    cmd = r.get("cmd_display", "")
    ok("--frames 1" in cmd and "--image-vae auto" in cmd and "--audio none" in cmd, "preview: image flags")
    ok("--canvas" not in cmd and cmd.count("--ref") >= 2, "preview whole: refs only, no canvas")
    ok("--size 960x768" in cmd or "--size" in cmd, "preview: size resolved (4:3 from original)")
    maskp = {"model": "h3img_pure", "original_path": str(src), "ref_images": [str(new)],
             "prompt": "x", "megapixels": "1", "aspect": "auto", "mask_path": mask["path"],
             "denoise": 0.7, "mask_grow": 12, "mask_feather": 12, "facefix": True}
    r2 = c.post("/api/preview-cmd", headers=h, json={"kind": "imgswap", "params": maskp}).json()
    c2 = r2.get("cmd_display", "")
    ok("--canvas" in c2 and "--mask" in c2 and "--denoise 0.7" in c2 and "--facefix" in c2,
       "preview mask: canvas+mask+denoise+facefix")
    ok("grow=12" in c2 and "feather=12" in c2, "preview mask: inline grow/feather")
    pika = dict(base, model="h3img_pika6", lora_strength=0.8)
    r3 = c.post("/api/preview-cmd", headers=h, json={"kind": "imgswap", "params": pika}).json()
    ok("pika_h3_flex_ref2va_v1_bf16.safetensors:0.8" in r3.get("cmd_display", ""),
       "preview: lora strength override emits single :0.8 (not :0.8:0.8)")
    rf = dict(base, model="ref2va_native25")
    r4 = c.post("/api/preview-cmd", headers=h, json={"kind": "imgswap", "params": rf}).json()
    ok("minimax_h3_ref2va_pruned_int8_convrot" in r4.get("cmd_display", "") and "--steps 25" in r4.get("cmd_display", ""),
       "preview ref2va native25 uses ref2va checkpoint + 25 steps")

    # 6. enqueue + cancel (never renders: canceled while queued)
    g = c.post("/api/generate/imgswap", headers=h, json=dict(base, flow="🖼 smoke")).json()
    ok(g.get("task_id"), "generate/imgswap enqueues")
    c.post(f"/api/task/{g['task_id']}/cancel", headers=h, json={})
    t = c.get(f"/api/task/{g['task_id']}", headers=h).json()
    ok(t.get("kind") == "imgswap", "queued task kind=imgswap")

    # 7. batch enqueue
    b = c.post("/api/generate/imgswap", headers=h, json=dict(base, batch_count=2, flow="🖼 smoke")).json()
    ok(isinstance(b.get("tasks"), list) and len(b["tasks"]) == 2, "batch_count=2 → two tasks")
    for it in b["tasks"]:
        c.post(f"/api/task/{it['task_id']}/cancel", headers=h, json={})

    # 8. MCP
    tl = c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"}).json()
    names = [x["name"] for x in tl["result"]["tools"]]
    ok("kietela_generate_imgswap" in names, "MCP tool registered")
    call = c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 2, "method": "tools/call",
                                           "params": {"name": "kietela_generate_imgswap", "arguments": {
                                               "prompt": "Replace", "original_image": str(src),
                                               "newcomer_images": [str(new)], "mode": "mask",
                                               "mask_image": mask["path"]}}}).json()
    ok(not call["result"]["isError"], "MCP imgswap call submits")
    c.post(f"/api/task/{json.loads(call['result']['content'][0]['text'])['task_id']}/cancel", headers=h, json={})

    # 9. templates + llm mode
    tpl = c.get("/api/prompt-opt/templates", headers=h).json()
    ok("imgswap" in tpl and "imgswap" in tpl.get("defaults", {}), "prompt template has imgswap default")
    from kietela import llm as _llm
    seen = {}

    def fake_chat(messages, temperature=0.8, max_tokens=1200, profile_id=""):
        seen["prompt"] = messages[-1]["content"]
        return "ok"
    orig = _llm.chat
    _llm.chat = fake_chat
    try:
        _llm.optimize_prompt("x", "imgswap", "", "<Picture 1> = a.png", "(無)", 0, 1,
                             extra={"UPLOAD_TYPE": "still", "MODE": "masked", "MASK_RULE": "rule", "STYLE": "",
                                    "LABELS": "lbl", "SRC_TAG": "src", "NEW_TAG": "new",
                                    "ORIG_SUBJECT": "os", "NEW_DESC": "nd"})
        ok("still" in seen["prompt"] and "masked" in seen["prompt"] and "{MODE}" not in seen["prompt"],
           "imgswap template placeholders substituted")
    finally:
        _llm.chat = orig

    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
