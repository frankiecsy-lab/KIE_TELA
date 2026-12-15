"""Smoke for 視頻轉深度(depth):ffprobe → CPU 推理 → 灰階 mp4 → API/佇列/作品庫/MCP。

純 CPU(不碰 GPU、不需 tela 引擎);模型用本機 HF 快取(首次會下載 ~100MB)。
用法: python tests/_smoke_depth.py
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import app  # noqa: E402
from kietela import depth as depth_mod  # noqa: E402
from kietela import engine  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS = 0
FF = engine.resolve_ffmpeg_dir() or ""
FFBIN = (Path(FF) / "ffmpeg.exe") if FF else Path("ffmpeg")


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def make_video(path: Path, seconds: float = 1.5) -> None:
    # 老舊 ffmpeg 相容:mpeg4 編碼、無音軌(深度影片不需要)
    subprocess.run([str(FFBIN), "-y", "-f", "lavfi", "-i",
                    f"testsrc2=s=640x360:r=24:d={seconds}", "-c:v", "mpeg4", str(path)],
                   capture_output=True)


def frame_diff(a: Path, b: Path) -> float:
    """兩張 PNG 的像素平均差(0..255),用 ffmpeg 拉 rawvideo 比較。"""
    import numpy as np
    def raw(p):
        r = subprocess.run([str(FFBIN), "-v", "error", "-i", str(p), "-vf", "scale=64:36,format=gray",
                            "-f", "rawvideo", "-"], capture_output=True).stdout
        return np.frombuffer(r, np.uint8).astype(np.float32)
    return float(np.abs(raw(a) - raw(b)).mean())


def main() -> None:
    c = TestClient(app.app)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    up = ROOT / "outputs" / "uploads"
    vid = up / "_smoke_depth.mp4"
    make_video(vid)
    ok(vid.is_file() and vid.stat().st_size > 0, "test video created")

    # 1. probe
    info = depth_mod.probe(vid)
    ok((info["w"], info["h"]) == (640, 360), f"probe size 640x360 ({info['w']}x{info['h']})")
    ok(abs(info["duration"] - 1.5) < 0.4, f"probe duration ~1.5s ({info['duration']})")
    ok(info["frames"] >= 30, f"probe frames >= 30 ({info['frames']})")

    # 2. 純函數:平滑 / 拉伸方向(近白遠黑)
    import numpy as np
    d = np.array([[[1.0, 5.0]], [[2.0, 5.0]], [[3.0, 5.0]]], np.float32)  # 時間×H×W
    sm = depth_mod._smooth(d, radius=1)
    ok(sm.shape == d.shape and float(sm[1, 0, 0]) == float(d[1, 0, 0]), "smooth keeps mid sample")
    g = depth_mod._normalize_frames(d, near_white=True, pct=False)
    ok(int(g[2, 0, 0]) > int(g[0, 0, 0]), "normalize: larger depth = brighter (near=white)")
    g2 = depth_mod._normalize_frames(d, near_white=False, pct=False)
    ok(int(g2[2, 0, 0]) < int(g2[0, 0, 0]), "normalize: inverted map (near=black)")

    # 3. 完整 run(縮短:1.5s、392px、every=2)
    out = ROOT / "outputs" / "cache" / "_smoke_depth_out.mp4"
    t0 = time.time()
    r = depth_mod.run(str(vid), str(out), res=392, every=2, smooth=True, align=True)
    ok(out.is_file() and out.stat().st_size > 0, "depth output mp4 written")
    ok(r["frames"] == info["frames"] and r["keyframes"] < r["frames"],
       f"every=2: keyframes < frames ({r['keyframes']}/{r['frames']})")
    ok((r["width"], r["height"]) == (640, 360), "output keeps source resolution")
    ok(Path(r["poster"]).is_file(), "first-frame poster written")
    probed = depth_mod.probe(out)
    ok(probed["frames"] >= r["frames"] - 1, f"output decodable ({probed['frames']} frames)")
    ok(time.time() - t0 < 180, "run finished under 180s")

    # 4. 深度影片應與原片明顯不同(不是原樣複製),且是灰階(R≈G≈B)
    dsrc = ROOT / "outputs" / "cache" / "_smoke_depth_src.png"
    ddst = ROOT / "outputs" / "cache" / "_smoke_depth_grey.png"
    for p, srcq in ((dsrc, vid), (ddst, out)):
        subprocess.run([str(FFBIN), "-v", "error", "-y", "-i", str(srcq), "-frames:v", "1",
                        "-update", "1", str(p)], capture_output=True)
    ok(frame_diff(dsrc, ddst) > 5.0, "depth video differs from source")
    rgb = subprocess.run([str(FFBIN), "-v", "error", "-i", str(ddst), "-vf", "format=rgb24",
                          "-f", "rawvideo", "-"], capture_output=True).stdout
    a = np.frombuffer(rgb, np.uint8).reshape(-1, 3)
    # yuv420p 4:2:0 色度取樣會讓 R/B 有 ±1~2 的誤差(官方 depth 素材同樣是 yuv420p),用容差判定
    ok(float(np.abs(a[:, 0].astype(int) - a[:, 1].astype(int)).mean()) < 3.0 and
       float(np.abs(a[:, 1].astype(int) - a[:, 2].astype(int)).mean()) < 3.0,
       "output is grayscale R=G=B (yuv420p chroma tolerance)")

    # 5. API:probe + 提交 + 佇列(depth 為純 CPU kind)
    pr = c.post("/api/depth/probe", headers=h,
                json={"video_path": str(vid), "every": 2}).json()
    ok(pr.get("video", {}).get("w") == 640 and pr["keyframes"] >= 1, "API probe works")
    sub = c.post("/api/depth", headers=h, json={"input_path": str(vid), "every": 2, "res": 392}).json()
    ok(sub.get("task_id"), "API depth submit returns task_id")
    tid = sub["task_id"]
    st = {}
    for _ in range(120):
        st = c.get(f"/api/task/{tid}", headers=h).json()
        if st.get("status") in ("done", "failed", "cancelled"):
            break
        time.sleep(0.5)
    ok(st.get("status") == "done", f"queue: depth task done ({st.get('status')}:{(st.get('error') or '')[:120]})")
    res = c.get(f"/api/depth/result/{tid}", headers=h).json()
    ok(res.get("url", "").startswith("/depth/") and res.get("computed", {}).get("frames"),
       "API depth result returns url + computed")
    gal = c.get("/api/gallery?kind=depth", headers=h).json()
    ok(any(it.get("kind") == "depth" for it in gal.get("items", [])), "gallery: depth works listed")

    # 6. MCP 工具 schema
    from kietela import mcp as mcp_mod
    names = {t["name"] for t in mcp_mod.MCP_TOOLS}
    ok(len(mcp_mod.MCP_TOOLS) == len(names), "mcp: tool names unique")
    ok("kietela_video_to_depth" in names, "mcp: kietela_video_to_depth registered")
    ok(all(isinstance(t.get("inputSchema"), dict) for t in mcp_mod.MCP_TOOLS), "mcp: all schemas dict")
    ok("controlnet" in mcp_mod.GEN_VIDEO_SCHEMA["properties"], "mcp: video schema has controlnet")
    ok("control_path" in mcp_mod.GEN_VIDEO_SCHEMA["properties"], "mcp: video schema has control_path")

    # 7. 生成端組建器:controlnet + control 進 cmd + 守衛
    p = {"prompt": "x", "frames": 5,
         "controlnet": "minimax_h3_fun_controlnet_union_pruned_bf16.safetensors",
         "control_path": str(out)}
    cmd, _ = engine.build_video_cmd(p, "p.txt", "n.txt", ROOT / "outputs" / "cache" / "o.mp4")
    ok("--controlnet" in cmd and "--control" in cmd, "builder: emits --controlnet + --control")
    w = engine.validate_params("video", {"prompt": "x", "control_path": str(out)})
    ok(any("--controlnet" in x for x in w), "validate: control without controlnet warned")
    w = engine.validate_params("video", {"prompt": "x", "controlnet": "cn.safetensors",
                                         "control_path": str(out), "dit_quant": "w4a8"})
    ok(any("int8" in x or "bf16" in x for x in w), "validate: w4a8 + controlnet warned")

    # cleanup
    for f in (vid, out, dsrc, ddst, ROOT / "outputs" / "cache" / "_smoke_depth_out_first.png"):
        try:
            f.unlink(missing_ok=True)
        except Exception:
            pass
    # 佇列跑的結果落在 outputs/depth/(不會被上面的 cleanup 清到)→ 一併清掉,避免污染作品庫
    for f in ROOT.glob(f"outputs/depth/depth_{tid}*"):
        try:
            f.unlink(missing_ok=True)
        except Exception:
            pass
    print(f"\n全部通過:{PASS} 項斷言 ✅")


if __name__ == "__main__":
    main()
