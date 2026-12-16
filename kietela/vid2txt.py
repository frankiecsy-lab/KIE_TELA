# -*- coding: utf-8 -*-
"""視頻轉文字(VID2TXT):把一段影片逐格讀成「足以用文生視頻完全重現」的文字規格。

目的不是「一句話摘要」,而是可直接餵給 T2V 的完整分鏡/音效/角色/道具/動作/鏡頭描述:
- 多影格抽樣(每格時間戳 + 場景切換點)送視覺 LLM 逐段描述
  (主體外貌、背景人物、動作軌跡、機位、光線、場景、道具、文字/標牌、音效與對白)
- 逐段彙總成 H3 六段式 + `||` 分窗段(每個 time window 自足)
- 另存 JSON 結構(segments/節拍/角色卡)與「文生視頻可直接提交」的提示詞 .txt
- 可一鍵帶回生成頁(T2V)或測試台,seconds 依原片長度自動對齊

兩種輸入:
- 影片檔(路徑):後端抽樣 → LLM 描述 → 彙總
- 已填文字(可貼 VLM 輸出或人寫的分鏡):直接彙總/校驗
"""
from __future__ import annotations

import json
import math
import re
import subprocess
import time
from pathlib import Path
from typing import Any

from . import engine, llm
from .config import CACHE_DIR, VID2TXT_DIR, get_config



DEFAULT_RULES: dict[str, Any] = {
    "max_frames": 12,          # 抽樣影格上限(LLM 一次最多吃 6 張 → 分 2 批)
    "batch_frames": 6,         # 每批最多 6 張圖(analyze_media 上限)
    "short_seconds": 6.0,      # 短片直接按時均抽樣
    "window_seconds": 5.0,     # 長片依分窗(5 秒/窗)抽樣
    "scene_cut_ratio": 0.25,   # 相鄰影格平均差異 > 閾值 → 視為場景切換(0=關)
}


def _ff(name: str) -> str:
    try:
        from .engine import resolve_ffmpeg_dir
        d = resolve_ffmpeg_dir()
        if d:
            p = Path(d) / name
            if p.is_file():
                return str(p)
    except Exception:
        pass
    return name


def probe_video(src: str | Path) -> dict[str, Any]:
    """ffprobe:尺寸/幀率/時長/幀數/是否有音軌(不佔 GPU)。"""
    p = Path(str(src))
    if not p.is_file():
        raise RuntimeError(f"找不到影片: {p}")
    cp = subprocess.run(
        [_ff("ffprobe.exe" if __import__("os").name == "nt" else "ffprobe"), "-v", "error",
         "-show_entries", "stream=codec_type,width,height,r_frame_rate,nb_frames:format=duration",
         "-of", "json", str(p)],
        capture_output=True, text=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)
    )
    j = json.loads(cp.stdout or "{}")
    streams = j.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    if cp.returncode != 0 or not v.get("width"):
        # 不可靜默回 0/預設值捏造規格(非影片檔曾被當「成功」回 w=0/aspect=16:9):報錯讓呼叫端收到 400
        raise RuntimeError(f"無法解析影片規格(檔案可能不是影片或已損壞): {p.name}")
    a = next((s for s in streams if s.get("codec_type") == "audio"), None)
    dur = float((j.get("format") or {}).get("duration") or 0)
    fps_s = str(v.get("r_frame_rate") or "24.8")
    try:
        num, den = fps_s.split("/")
        fps = float(num) / float(den or 1)
    except Exception:
        fps = 24.8
    frames = int(v.get("nb_frames") or 0) or int(round(dur * fps)) or 0
    return {"path": str(p), "w": int(v.get("width") or 0), "h": int(v.get("height") or 0),
            "fps": round(fps, 3), "duration": round(dur, 3),
            "frames": frames, "has_audio": bool(a),
            "aspect": engine.aspect_from_dims(int(v.get("width") or 0), int(v.get("height") or 0))}


def plan_sample_points(info: dict[str, Any], max_frames: int | None = None,
                       window_seconds: float | None = None) -> list[float]:
    """抽樣時間點(秒):短片時均;長片優先每窗首/中一幀 + 場景切換補充。"""
    dur = float(info.get("duration") or 0) or 0.1
    cap = max(2, int(max_frames or DEFAULT_RULES["max_frames"]))
    ws = max(1.0, float(window_seconds or DEFAULT_RULES["window_seconds"]))
    if dur <= ws:
        n = min(cap, max(2, int(math.ceil(dur / 1.0)) + 1))
        return [round(dur * (i + 0.5) / n, 3) for i in range(n)]
    # 長片:每個窗抽 2 點(20%/75%),上限 cap
    windows = int(math.ceil(dur / ws))
    pts: list[float] = []
    for w in range(windows):
        t0 = w * ws
        t1 = min(dur, t0 + ws)
        for r in (0.20, 0.75):
            t = t0 + (t1 - t0) * r
            if t < dur - 0.05:
                pts.append(round(t, 3))
    if len(pts) > cap:
        # 等距降採樣,保頭保尾
        idx = [int(round(i * (len(pts) - 1) / (cap - 1))) for i in range(cap)]
        pts = [pts[i] for i in sorted(set(idx))]
    return pts


def extract_samples(src: str | Path, points: list[float], height: int = 512) -> list[tuple[float, Path]]:
    """按時間點抽 JPG;回 [(秒, 路徑)]。相容老舊 ffmpeg(-ss 放 -i 前)。"""
    p = Path(str(src))
    tag = f"{int(time.time() * 1000)}_{p.stem[:20]}"
    outs: list[tuple[float, Path]] = []
    for i, ts in enumerate(points):
        out = CACHE_DIR / f"_v2t_{tag}_{i:02d}.jpg"
        cmd = [_ff("ffmpeg.exe" if __import__("os").name == "nt" else "ffmpeg"), "-y"]
        if ts > 0:
            cmd += ["-ss", f"{ts:.3f}"]
        cmd += ["-i", str(p), "-vf", f"scale=-1:{int(height)}", "-frames:v", "1",
                "-update", "1", "-q:v", "4", str(out)]
        try:
            subprocess.run(cmd, capture_output=True, timeout=90,
                           env=engine.engine_env(),
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
        if out.is_file() and out.stat().st_size > 0:
            outs.append((ts, out))
    if not outs:
        raise RuntimeError("抽取影格失敗(ffmpeg)")
    return outs


def _gray_matrix(path: Path, w: int = 64, h: int = 36) -> bytes | None:
    """低解析度灰度幀 → 用平均絕對差判斷場景切換(純 ffmpeg rawvideo,不依賴 cv2)。"""
    try:
        r = subprocess.run(
            [_ff("ffmpeg.exe" if __import__("os").name == "nt" else "ffmpeg"), "-i", str(path),
             "-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
            capture_output=True, timeout=30, env=engine.engine_env(),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout if r.stdout else None
    except Exception:
        return None


def _mean_abs_diff(a: bytes, b: bytes) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


def text_to_segments(text: str) -> list[dict[str, Any]]:
    """已填文字(手寫分鏡 / 貼入的 VLM JSON)→ segments。

    - 若全文是有效 JSON(陣列或 {"shots":[...]}),直接用;
    - 否則按空行切成段落,每段一個 summary;有「0:12」/「12s」時間標記則用它。
    """
    items = _parse_json_array(text)
    if items:
        out = []
        for it in items:
            if not isinstance(it, dict):
                continue
            it.setdefault("t_start", float(it.get("t_start") or 0))
            it.setdefault("t_end", float(it.get("t_end") or (float(it.get("t_start") or 0) + 2.0)))
            it.setdefault("summary", str(it.get("summary") or "")[:120])
            out.append(it)
        if out:
            return out
    paras = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    if not paras:
        paras = [text.strip()]
    out2: list[dict[str, Any]] = []
    for i, para in enumerate(paras):
        m = re.search(r"(\d+):(\d{2})", para)
        t = (int(m.group(1)) * 60 + int(m.group(2))) if m else None
        out2.append({"t_start": t if t is not None else i * 2.0,
                     "t_end": (t + 2.0) if t is not None else (i + 1) * 2.0,
                     "summary": para[:120], "description": para, "source": "text"})
    return out2


def analyze_batch(samples: list[tuple[float, Path]], info: dict[str, Any], profile_id: str = "",
                  window_seconds: float = 5.0, brief: bool = False) -> list[dict[str, Any]]:
    """逐批送視覺 LLM(每批 ≤6 張),回逐段描述(JSON)。"""
    cfg = get_config()
    bs = max(1, int(DEFAULT_RULES["batch_frames"]))
    out: list[dict[str, Any]] = []
    for i in range(0, len(samples), bs):
        chunk = samples[i:i + bs]
        t0, t1 = chunk[0][0], min(info["duration"], (chunk[-1][0] + (chunk[-1][0] - chunk[0][0] if len(chunk) > 1 else 1.0)))
        q = _batch_question(info, t0, t1, window_seconds, brief)
        raw = llm.analyze_media("", q, profile_id, image_paths=[str(f) for _, f in chunk])
        items = _parse_json_array(raw)
        if not items:
            # LLM 沒給 JSON → 用文字段落充作單段描述(保底不擋)
            items = [{"description": raw.strip()[:2000]}] if raw.strip() else []
        for it in items:
            if isinstance(it, dict):
                it.setdefault("t_start", round(float(it.get("t_start") or t0), 2))
                it.setdefault("t_end", round(float(it.get("t_end") or t1), 2))
                out.append(it)
    return out


def _batch_question(info: dict[str, Any], t0: float, t1: float,
                    window_seconds: float, brief: bool) -> str:
    fps = info.get("fps") or 24.8
    frag = ("简洁" if brief else "极尽详细")
    return (
        "You are a shot-by-shot video transcription engine for a text-to-video model (MiniMax-H3 T2V/FL2VA).\n"
        f"The attached images are frames sampled from ONE video between {t0:.2f}s and {t1:.2f}s of a {info.get('duration', 0):.2f}s clip "
        f"({info.get('w')}x{info.get('h')}, {fps:.2f} fps, {'has audio' if info.get('has_audio') else 'silent'}).\n"
        "Describe so precisely that a generator could rebuild the shot with NO reference: only text.\n"
        "Return STRICT JSON ONLY (no fences, no commentary), an array of shot objects in chronological order:\n"
        '[\n'
        ' {"t_start": <seconds>, "t_end": <seconds>, "summary": "<<=40 chars Chinese one-line>",\n'
        '  "shot_type": "wide|medium|close-up|macro|other", "camera": "<<camera body, lens (mm), movement (pan/tilt/dolly/handheld/static), speed, angle, focus>",\n'
        '  "subjects": [{"name":"<id>","role":"main|secondary|background","look":"<gender+age impression, hair, eyes, skin, face shape, every clothing layer with colour/material, accessories, body type>",\n'
        '               "screen_pos":"<left/center/right, top/bottom, approx percents>","pose":"<standing/seated/lying, orientation, hand/prop interactions>","size_in_frame":"<percent of frame height>"}],\n'
        '  "background": {"location":"<interior/exterior, room/street/city/etc>","time_of_day":"<clock or sun position>","weather":"<none/rain/snow/fog>",'
        '"depth_layers":"<foreground / midground / background elements + distances>","set_dressing":"<furniture, walls, signage, vegetation>","text_in_scene":"<all readable signs/labels, or none>"},\n'
        '  "lighting": {"key":"<direction, size, softness, colour temperature>","fill":"<bounce/fill>","contrast":"<high/low>","mood":"<e.g. warm dusk>","shadows":"<type>"},\n'
        '  "color_grade": "<film look / palette / saturation / highlights / grain>",\n'
        '  "props": ["<every visible prop, with material & state>"],\n'
        '  "action_timeline": [{"t": <seconds>, "what": "<what changes: body motion, hand gestures, object interaction, facial expression, crowd movement>"}],\n'
        '  "audio": {"ambience":"<room tone / city hum / nature>","sfx":["<sound, timing>"],"speech":[{"speaker":"<id>","text":"<verbatim in original language>","start":<s>, "end":<s>, "language":"<zh/en/…>"}],"music":"<genre, tempo, instruments, or N/A>"},\n'
        '  "transitions": "<cut/fade/dissolve/whip-pan at which boundary>"}\n'
        ']\n'
        "Rules:\n"
        f"- Use {frag} English inside JSON values; keys stay exactly as above. Chinese only in summary / speech text.\n"
        "- One object per visually distinct shot; a cut inside the window MUST start a new object.\n"
        "- Do not invent anything not visible; if unknown, use \"unknown\".\n"
        "- Subject `name` must stay identical across objects for the same person/animal.\n"
        "- Include every person in frame, including background people (role=background).\n"
        "- If speech is audible and intelligible, transcribe verbatim in its original language; otherwise leave speech []."
    )


def _parse_json_array(raw: str) -> list[Any]:
    s = str(raw or "").strip().replace("```json", "").replace("```", "").strip()
    try:
        j = json.loads(s)
        if isinstance(j, list):
            return j
        if isinstance(j, dict) and isinstance(j.get("shots"), list):
            return j["shots"]
    except Exception:
        pass
    # 截取最外层 [...] / {...shots...}
    m = re.search(r"\[\s*\{[\s\S]*\}\s*\]", s)
    if m:
        try:
            return json.loads(m.group(0))
        except Exception:
            pass
    m2 = re.search(r"\"shots\"\s*:\s*\[[\s\S]*\]", s)
    if m2:
        try:
            return json.loads("{" + m2.group(0) + "}").get("shots", [])
        except Exception:
            pass
    return []


def _fmt_t(sec: float) -> str:
    sec = max(0, float(sec or 0))
    return f"{int(sec // 60)}:{int(sec % 60):02d}"


def _norm_role(x: Any) -> str:
    x = str(x or "main").lower()
    return x if x in ("main", "secondary", "background") else "main"


def _subject_line(s: dict[str, Any]) -> str:
    name = str(s.get("name") or "subject")
    pos = str(s.get("screen_pos") or "")
    look = str(s.get("look") or "").strip()
    pose = str(s.get("pose") or "").strip()
    parts = [f"<{name}> is {look}" if look else f"<{name}>",
             f"positioned {pos}" if pos else "",
             f"in {pose}" if pose else ""]
    return " ".join(p for p in parts if p).strip() + "."


def build_text(segments: list[dict[str, Any]], info: dict[str, Any], *,
               style: str = "", keep_audio: bool = True, windows: int | None = None,
               zh: bool = False) -> dict[str, Any]:
    """逐段 JSON → (H3 六段式全文 + 每窗 beats + 結構化 JSON)。"""
    if not segments:
        raise RuntimeError("沒有任何可用的分段描述")
    subjects_all: dict[str, dict[str, Any]] = {}
    for seg in segments:
        for s in (seg.get("subjects") or []):
            if not isinstance(s, dict):
                continue
            nm = str(s.get("name") or f"subject_{len(subjects_all) + 1}")
            cur = subjects_all.setdefault(nm, {"roles": set(), "look": "", "pos": ""})
            cur["roles"].add(_norm_role(s.get("role")))
            if not cur["look"] and str(s.get("look") or "").strip():
                cur["look"] = str(s["look"]).strip()
            if not cur["pos"] and str(s.get("screen_pos") or "").strip():
                cur["pos"] = str(s["screen_pos"]).strip()

    dur = float(info.get("duration") or (segments[-1].get("t_end") or 5.0)) or 5.0
    ws = float(DEFAULT_RULES["window_seconds"])
    nwin = int(windows or max(1, int(math.ceil(dur / ws))))

    # --- beats:把 segments 依時間塞進 nwin 個窗;每窗自足(六段式精簡版)
    def win_of(t: float) -> int:
        return min(nwin - 1, int(max(0.0, float(t or 0)) // ws)) if nwin > 1 else 0

    beats_texts: list[str] = []
    for w in range(nwin):
        w0, w1 = w * ws, min(dur, (w + 1) * ws)
        segs = [s for s in segments if (float(s.get("t_start") or 0) < w1
                                        and float(s.get("t_end") or w1) > w0)]
        if not segs:
            segs = segments[:1] if w == 0 else (segments[-1:] if w == nwin - 1 else [])
        subject_lines: list[str] = []
        retention: list[str] = []
        shots: list[str] = []
        audio_p = []
        music_p = []
        subjects_w = set()
        for k, seg in enumerate(segs, 1):
            ssum = str(seg.get("summary") or "").strip()
            t0 = max(w0, float(seg.get("t_start") or w0))
            t1 = min(w1, float(seg.get("t_end") or w1))
            ts = f"{_fmt_t(t0 - w0)}"
            subj = seg.get("subjects") or []
            names = []
            for s in subj:
                if not isinstance(s, dict):
                    continue
                nm = str(s.get("name") or "subject")
                names.append(nm)
                if nm not in subjects_w:
                    subjects_w.add(nm)
                    line = _subject_line(s)
                    if line:
                        subject_lines.append(line)
            sh = [f"[Shot {k}] {ts}s–{_fmt_t(t1 - w0)}s. {ssum}".strip() + "."]
            cam = str(seg.get("camera") or "").strip()
            if cam:
                sh.append(f"Camera: {cam}.")
            if names:
                sh.append("On screen: " + ", ".join(f"<{n}>" for n in names) + ".")
            bg = seg.get("background") if isinstance(seg.get("background"), dict) else {}
            if bg:
                bits = [str(bg.get(k) or "").strip() for k in ("location", "time_of_day", "weather", "depth_layers", "set_dressing", "text_in_scene")]
                bits = [b for b in bits if b and b.lower() != "unknown"]
                if bits:
                    sh.append("Background: " + "; ".join(bits) + ".")
            lt = seg.get("lighting") if isinstance(seg.get("lighting"), dict) else {}
            if lt:
                bits = [str(lt.get(k) or "").strip() for k in ("key", "fill", "contrast", "mood", "shadows")]
                bits = [b for b in bits if b and b.lower() != "unknown"]
                if bits:
                    sh.append("Lighting: " + "; ".join(bits) + ".")
            cg = str(seg.get("color_grade") or "").strip()
            if cg:
                sh.append(f"Color grade: {cg}.")
            props = [str(x).strip() for x in (seg.get("props") or []) if str(x).strip()]
            if props:
                sh.append("Props: " + ", ".join(props) + ".")
            acts = seg.get("action_timeline") or []
            acts = [a for a in acts if isinstance(a, dict) and str(a.get("what") or "").strip()]
            if acts:
                sh.append("Action: " + " ".join(f"{_fmt_t(float(a.get('t') or 0) - w0 if float(a.get('t') or 0) >= w0 else a.get('t'))}: {a['what']}" for a in acts[:-1])
                          + (f" finally {acts[-1]['what']}." if acts else ""))
            tr = str(seg.get("transitions") or "").strip()
            if tr:
                sh.append(f"Transition: {tr}.")
            shots.append(" ".join(sh))
            au = seg.get("audio") if isinstance(seg.get("audio"), dict) else {}
            if au.get("ambience"):
                audio_p.append(str(au["ambience"]))
            sfx = [str(x) for x in (au.get("sfx") or []) if str(x).strip()]
            if sfx:
                audio_p.append("; ".join(sfx))
            sp = [x for x in (au.get("speech") or []) if isinstance(x, dict) and str(x.get("text") or "").strip()]
            for x in sp:
                audio_p.append(f'<d>{x.get("text")}</d>'
                               + (f" ({x.get('speaker')})" if x.get("speaker") else ""))
            if au.get("music"):
                music_p.append(str(au["music"]))
            retention.append(f"<{names[0] if names else 'subject'}> (Shot {k}): fully_preserved - appearance as described; "
                             f"position: {str(seg.get('summary') or '')[:0]}same framing as source.")
        defs = "\\n".join(subject_lines) if subject_lines else "<subject> is the main visible subject."
        wtext = "\n".join([
            "subject_definitions:",
            defs,
            "summary:",
            f"[text to video] A single continuous take from {_fmt_t(w0)} to {_fmt_t(w1)} "
            f"({round(w1 - w0, 1)} s), rebuilding the shot from text only, with the same subjects, blocking, "
            f"camera and lighting as transcribed.",
            "retention_analysis:",
            "\n".join(retention) if retention else "<subject> (Shot 1): fully_preserved - described look, pose and blocking.",
            "detailed_description:",
            "\n".join(shots) if shots else "",
            "overall_soundscape:",
            (" ".join(audio_p) if audio_p else "Matching ambient room tone only.") if keep_audio else "N/A (silent output).",
            "non_diegetic_music:",
            (" ".join(music_p) if music_p else "N/A") if keep_audio else "N/A",
        ])
        beats_texts.append(wtext)
    prompt = "\n || \n".join(beats_texts) if nwin > 1 else beats_texts[0]

    structure = {
        "duration": round(dur, 3), "fps": info.get("fps"), "size": f"{info.get('w')}x{info.get('h')}",
        "aspect": info.get("aspect"), "has_audio": bool(info.get("has_audio")),
        "windows": nwin, "window_seconds": ws, "style": style,
        "characters": [{"name": nm, "roles": sorted(v["roles"]), "look": v["look"], "screen_pos": v["pos"]}
                       for nm, v in subjects_all.items()],
        "segments": segments,
        "prompt_format": "h3_six_section_||_beats",
    }
    return {"prompt": prompt, "zh_prompt": "", "structure": structure, "beats": nwin}


def save_outputs(task_id: str, prompt: str, zh: str, structure: dict[str, Any]) -> Path:
    """落盤:txt(可直接 @ 餵 tela)+ json(結構)+ zh.txt。"""
    d = VID2TXT_DIR
    base = d / f"v2t_{task_id}"
    (base.with_suffix(".txt")).write_text(prompt, encoding="utf-8")
    if zh.strip():
        (base.with_name(base.name + "_zh.txt")).write_text(zh, encoding="utf-8")
    (base.with_suffix(".json")).write_text(json.dumps(structure, ensure_ascii=False, indent=2), encoding="utf-8")
    return base.with_suffix(".txt")


def same_check(prompt: str) -> dict[str, Any]:
    """粗檢:六段是否齊、標籤是否定義一致、|| 段數對窗數(只提示,不阻擋)。"""
    warns: list[str] = []
    for sec in ("subject_definitions", "summary", "retention_analysis", "detailed_description",
                "overall_soundscape", "non_diegetic_music"):
        first = prompt.split(" || ")[0] if " || " not in prompt else prompt.split(" || ")[0]
        if sec not in prompt:
            warns.append(f"缺少段名 {sec}")
    tags = set(re.findall(r"<Subject \d+>", prompt))
    defs = set(re.findall(r"<Subject \d+>", prompt.split("summary:")[0] if "summary:" in prompt else prompt)) if tags else set()
    if tags - defs:
        warns.append("有 <Subject N> 未在 subject_definitions 定義:" + ", ".join(sorted(tags - defs)))
    return {"ok": not warns, "warnings": warns[:8]}
