"""End-to-end smoke for 視頻轉文字(VID2TXT). CPU-only; LLM calls are monkey-patched.

Usage: python tests/_smoke_vid2txt.py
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
from kietela import llm as _llm  # noqa: E402
from kietela import vid2txt  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PASS = 0


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def make_video(path: Path, seconds: float = 4.0) -> None:
    # 老舊 ffmpeg:沒有 libx264 / aac 需 -strict -2;用 mpeg4 + aac(-strict -2)最穩
    r = subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=teal:s=960x720:d={seconds}",
                        "-f", "lavfi", "-i", "anullsrc=r=32000:cl=stereo", "-shortest",
                        "-c:v", "mpeg4", "-c:a", "aac", "-strict", "-2", str(path)],
                       capture_output=True)
    if not path.is_file():
        subprocess.run(["ffmpeg", "-y", "-f", "lavfi", "-i", f"color=c=teal:s=960x720:d={seconds}",
                        "-c:v", "mpeg4", str(path)], capture_output=True)


def main() -> None:
    c = TestClient(app.app)
    tok = c.post("/api/auth/login", json={"username": "admin", "password": "admin"}).json()["access_token"]
    h = {"Authorization": f"Bearer {tok}"}
    up = ROOT / "outputs" / "uploads"
    vid = up / "_smoke_v2t.mp4"
    make_video(vid)
    ok(vid.is_file() and vid.stat().st_size > 0, "test video created")

    # 1. probe
    pr = c.post("/api/vid2txt/probe", headers=h, json={"video_path": str(vid), "window_seconds": 5}).json()
    ok(pr.get("video", {}).get("w") == 960 and pr["video"]["has_audio"], "probe: size + audio detected")
    ok(abs(pr["video"]["duration"] - 4.0) < 0.6, f"probe: duration ~4s (got {pr['video']['duration']})")
    ok(pr["windows"] == 1 and 2 <= len(pr["sample_points"]) <= 12, "probe: 1 window, 2..12 sample points")
    ok(pr["aligned"].get("frames", 0) >= 19 and pr["aligned"]["frames"] % 17 == 5,
       "probe: aligned frames = 17k+5")

    # 2. pure functions: plan/extract/build
    info = vid2txt.probe_video(vid)
    pts = vid2txt.plan_sample_points(info, 12, 5)
    got = vid2txt.extract_samples(vid, pts)
    ok(len(got) == len(pts), "extract: all points produce frames")
    segs = vid2txt.text_to_segments("0:00 女子走進咖啡店\n\n0:05 坐下微笑")
    ok(len(segs) == 2 and segs[1]["t_start"] == 5, "text_to_segments: timestamps parsed")

    sample_segs = [
        {"t_start": 0, "t_end": 2, "summary": "女子走入咖啡店", "camera": "35mm handheld",
         "subjects": [{"name": "Woman", "role": "main",
                       "look": "young Asian woman, black bob hair, beige trench coat",
                       "screen_pos": "center", "pose": "walking"},
                      {"name": "Barista", "role": "background", "look": "male barista in apron",
                       "screen_pos": "right"}],
         "background": {"location": "Milan cafe", "time_of_day": "afternoon",
                        "depth_layers": "tables foreground, window midground"},
         "lighting": {"key": "soft window light left", "mood": "warm"},
         "props": ["coffee cup"],
         "action_timeline": [{"t": 0.5, "what": "pushes door open"}, {"t": 1.6, "what": "smiles"}],
         "audio": {"ambience": "cafe murmur",
                   "speech": [{"speaker": "Woman", "text": "你好", "start": 0.8, "end": 1.2}]}},
        {"t_start": 2, "t_end": 5, "summary": "坐下", "camera": "static",
         "subjects": [{"name": "Woman", "role": "main", "screen_pos": "right", "pose": "sitting"}],
         "audio": {"ambience": "cafe murmur"}},
    ]
    built = vid2txt.build_text(sample_segs, {"duration": 5, "fps": 24.8, "w": 960, "h": 720,
                                             "aspect": "4:3", "has_audio": True})
    p = built["prompt"]
    for sec in ("subject_definitions", "summary", "retention_analysis",
                "detailed_description", "overall_soundscape", "non_diegetic_music"):
        ok(sec in p, f"build: six-section has {sec}")
    ok("<Woman>" in p and "<Barista>" in p, "build: all subjects incl. background")
    ok("<d>你好</d>" in p, "build: verbatim dialogue kept")
    ok("35mm handheld" in p and "Milan cafe" in p and "coffee cup" in p, "build: camera/bg/props kept")
    check = vid2txt.same_check(p)
    ok(check["ok"], f"build: same_check clean ({check['warnings']})")
    # multi-window
    built30 = vid2txt.build_text(sample_segs, {"duration": 30, "fps": 24.8, "w": 960, "h": 720,
                                               "aspect": "4:3", "has_audio": True})
    ok(built30["beats"] == 6 and built30["prompt"].count(" || ") == 5, "build: 30s → 6 windows, 5 || separators")
    for w in built30["prompt"].split("\n || \n"):
        ok("subject_definitions:" in w and "overall_soundscape:" in w, "build: each window self-contained")

    # 3. end-to-end task with fake LLM
    prompts_seen: list[str] = []

    def fake_optimize(prompt, mode="fl2va", profile_id="", refs="(無)", refmods="(無)",
                      seconds=5, beats=1, extra=None):
        prompts_seen.append(mode)
        ok(extra and int(extra.get("windows", 0)) >= 1, "runner: windows extra passed to optimize_prompt")
        body = "\n || \n".join([
            "subject_definitions:\n<Woman> is a young woman in a beige trench coat.\n"
            "summary:\n[text to video] A cafe scene.\n"
            "retention_analysis:\n<Woman> (Shot 1): fully_preserved.\n"
            "detailed_description:\n[Shot 1] 0:00–0:05 Woman walks in, sits.\n"
            "overall_soundscape:\ncafe murmur\nnon_diegetic_music:\nN/A"
        ] * 1)
        return body + "\n===ZH===\n女子走進咖啡店並坐下。"

    orig_opt = _llm.optimize_prompt
    _llm.optimize_prompt = fake_optimize
    orig_analyze = _llm.analyze_media
    def fake_analyze(image_path="", question="", profile_id="", image_paths=None):
        return json.dumps([sample_segs[0], sample_segs[1]], ensure_ascii=False)
    _llm.analyze_media = fake_analyze
    try:
        r = c.post("/api/vid2txt", headers=h, json={"video_path": str(vid), "window_seconds": 5,
                                                    "max_frames": 6, "keep_audio": True}).json()
        ok(r.get("task_id"), "submit: task_id returned")
        tid = r["task_id"]
        from kietela.jobs import QUEUE
        for _ in range(120):
            t = c.get(f"/api/task/{tid}", headers=h).json()
            if t.get("status") in ("done", "failed", "cancelled"):
                break
            time.sleep(0.25)
        ok(t.get("status") == "done", f"task finished ({t.get('status')} / {t.get('error')})")
        ok(t.get("out_rel", "").startswith("vid2txt/"), "task out_rel under vid2txt/")
        ok(t.get("computed", {}).get("windows") == 1, "task computed: windows")
        res = c.get(f"/api/vid2txt/result/{tid}", headers=h).json()
        ok(res.get("prompt", "").startswith("subject_definitions"), "result: prompt returned")
        ok(bool(res.get("task_id")), "result: task id echoed")
        ok("女子走進咖啡店" in res.get("zh", ""), "result: Chinese translation returned")
        ok(res.get("check", {}).get("ok") is True, "result: same_check ok")
        ok(res.get("structure", {}).get("segments"), "result: structure segments stored")
        ok(prompts_seen == ["vid2txt"], "runner: final prompt generated with vid2txt mode")
    finally:
        _llm.optimize_prompt = orig_opt
        _llm.analyze_media = orig_analyze

    # 4. text_content mode (no frames, no analysis)
    r2 = c.post("/api/vid2txt", headers=h, json={"text_content": "0:00 女子走入\n\n0:05 坐下"}).json()
    ok(r2.get("task_id"), "submit text_content mode")
    _llm.optimize_prompt = fake_optimize
    try:
        for _ in range(80):
            t2 = c.get(f"/api/task/{r2['task_id']}", headers=h).json()
            if t2.get("status") in ("done", "failed", "cancelled"):
                break
            time.sleep(0.25)
        ok(t2.get("status") == "done", "text_content task done")
    finally:
        _llm.optimize_prompt = orig_opt

    # 5. apply endpoint (align seconds)
    ap = c.post("/api/vid2txt/apply", headers=h, json={"duration": 7.2, "fps": 24.8, "aspect": "4:3"}).json()
    ok(ap.get("frames", 0) % 17 == 5 and ap.get("frames", 0) >= 19, "apply: frames snapped 17k+5")
    ok(abs(ap.get("seconds", 0) - ap["frames"] / 24.8) < 0.01, "apply: seconds consistent")

    # 6. MCP
    tl = c.post("/mcp", headers=h, json={"jsonrpc": "2.0", "id": 3, "method": "tools/list"}).json()
    names = [x["name"] for x in tl["result"]["tools"]]
    ok("kietela_vid2txt" in names, "MCP tool registered")

    # 7. template
    tpl = c.get("/api/prompt-opt/templates", headers=h).json()
    ok("{windows}" in tpl.get("vid2txt", "") and "{window_seconds}" in tpl["vid2txt"],
       "template: window placeholders present")

    for f in (vid, *[p for _, p in got]):
        try:
            f.unlink(missing_ok=True)
        except Exception:
            pass
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
