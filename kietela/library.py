# -*- coding: utf-8 -*-
"""KIETELA 資產層:上傳、作品庫(含縮圖)、提示詞庫、工作流卡(recipes)、
RefMod 管理、輸出刪除、資料夾開啟、ComfyUI JSON 匯入。
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import threading
import time
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import quote

from . import engine, userdata
from .ytdl import DL_ROOT
from .config import (CLIPS_DIR, EDITS_DIR, IMGSWAP_DIR, IMAGES_DIR, MEDIA_DIR, OUTPUT_DIR, THUMBS_DIR,
                     SHOTS_DIR, VID2TXT_DIR,
                     STORYBOARD_TEMPLATE, UPLOADS_DIR, VIDEOS_DIR, SWAPS_DIR,
                     UPSCALE_DIR, COLORMATCH_DIR, CACHE_DIR, DEPTH_DIR, COMFY_OUT_DIR, get_config)

KIND_DIRS = {"video": VIDEOS_DIR, "images": IMAGES_DIR, "image": IMAGES_DIR,
             "imgswap": IMGSWAP_DIR, "imgswaps": IMGSWAP_DIR,
             "vid2txt": VID2TXT_DIR, "vid2txts": VID2TXT_DIR,
             "shots": SHOTS_DIR, "shot": SHOTS_DIR,
             "clips": CLIPS_DIR, "clip": CLIPS_DIR,
             "edits": EDITS_DIR, "edit": EDITS_DIR,
             "downloads": DL_ROOT, "download": DL_ROOT,
             "media": MEDIA_DIR,
             "swaps": SWAPS_DIR, "swap": SWAPS_DIR, "uploads": UPLOADS_DIR,
             "upload": UPLOADS_DIR, "upscale": UPSCALE_DIR, "upscales": UPSCALE_DIR,
             "colormatch": COLORMATCH_DIR, "colormatches": COLORMATCH_DIR,
             "depth": DEPTH_DIR, "depths": DEPTH_DIR,
             "comfy": COMFY_OUT_DIR, "comfys": COMFY_OUT_DIR}

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp")
# 下載器(yt-dlp)可產出的副檔名(與 ytdl.run 的識別清單一致)——作品庫/媒體庫都要看得到
DL_EXT = (".mp4", ".webm", ".mov", ".mkv", ".m4a", ".opus", ".mp3", ".wav", ".flac", ".aac") + IMAGE_EXT


def _work_dir(dir_name: str) -> Path | None:
    """dir 名 → 絕對路徑。除 KIND_DIRS 外支援巢狀:downloads/<子夾>、media(根層)、shots/<組>。"""
    sub = str(dir_name).replace("\\", "/").strip("/")
    if not sub or ".." in sub.split("/"):
        return None
    if sub.startswith("shots/"):
        return SHOTS_DIR / Path(sub.split("/")[1]).name
    if sub.startswith("clips/"):
        return CLIPS_DIR / Path(sub.split("/")[1]).name
    if sub.startswith("edits/"):
        return EDITS_DIR / Path(sub.split("/")[1]).name
    if sub == "edits":
        return EDITS_DIR
    if sub == "downloads":
        return DL_ROOT
    if sub.startswith("downloads/"):
        return DL_ROOT / sub[len("downloads/"):].strip("/")
    if sub == "media":
        return MEDIA_DIR
    return KIND_DIRS.get(sub.rstrip("s"))


def _dir_files(sub: str, d: Path) -> list[Path]:
    """作品庫掃描:downloads 遞迴含子資料夾(＋新資料夾)且放寬副檔名(下載器可產 mkv/webm/音訊);
    media 只取根層(下載器 dest=media 落點);其餘維持原一層掃描。"""
    if sub == "downloads":
        return [x for x in d.rglob("*") if x.is_file() and x.suffix.lower() in DL_EXT
                and not any(p.startswith(".") for p in x.relative_to(d).parts)]
    if sub == "media":
        return [x for x in d.iterdir() if x.is_file() and x.suffix.lower() in DL_EXT]
    return [x for x in d.iterdir() if x.is_file()
            and x.suffix.lower() in (".mp4",) + IMAGE_EXT]


# ---------------------------------------------------------------------------
# 上傳
# ---------------------------------------------------------------------------
def save_upload(filename: str, data: bytes) -> dict[str, Any]:
    safe = Path(str(filename)).name or f"file_{uuid.uuid4().hex[:6]}"
    stem = Path(safe).stem[:60]
    ext = Path(safe).suffix[:10] or ""
    name = f"{time.strftime('%m%d_%H%M%S')}_{uuid.uuid4().hex[:4]}_{stem}{ext}"
    target = UPLOADS_DIR / name
    target.write_bytes(data)
    probe = engine.probe_media(target)
    rel = f"uploads/{name}"
    out: dict[str, Any] = {"name": name, "path": str(target), "rel": rel,
                           "url": f"/uploads/{name}", "kb": round(len(data) / 1024, 1),
                           **probe}
    if probe.get("w") and probe.get("h"):
        out["aspect_guess"] = engine.aspect_from_dims(probe["w"], probe["h"])
    return out


# ---------------------------------------------------------------------------
# 作品庫
# ---------------------------------------------------------------------------
def gallery(kind: str = "all", limit: int = 120, user: str = "") -> list[dict[str, Any]]:
    """作品庫:只回傳屬於 user 的作品(未登記的既有檔一次性補登記給預設帳號)。"""
    me = userdata.resolve(user)
    if kind in ("all", ""):
        dirs = [("videos", VIDEOS_DIR), ("images", IMAGES_DIR), ("imgswaps", IMGSWAP_DIR),
                ("swaps", SWAPS_DIR), ("upscale", UPSCALE_DIR), ("colormatch", COLORMATCH_DIR),
                ("depth", DEPTH_DIR), ("comfy", COMFY_OUT_DIR),
                ("vid2txt", VID2TXT_DIR), ("shots", SHOTS_DIR), ("downloads", DL_ROOT),
                ("media", MEDIA_DIR), ("clips", CLIPS_DIR), ("edits", EDITS_DIR)]
    else:
        # kind 可能傳單數(video/image/swap);URL 與所有權登記一律用複數目錄名,
        # 否則會拼出 /video/xxx.mp4 這種 404(掛載點是 /videos)
        sub = {"video": "videos", "image": "images", "imgswap": "imgswaps",
               "imgswaps": "imgswaps", "swap": "swaps", "shot": "shots", "clip": "clips",
               "downloads": "downloads", "download": "downloads", "edit": "edits"}.get(str(kind).rstrip("s"), str(kind))
        dirs = [(sub, KIND_DIRS.get(kind, VIDEOS_DIR))]
    owners = userdata.all_owners()
    items: list[dict[str, Any]] = []
    for sub, d in dirs:
        if not d.is_dir():
            continue
        if sub == "edits":
            for gdir in sorted(d.iterdir(), key=lambda x: x.name):
                if not gdir.is_dir() or gdir.name.startswith("."):
                    continue
                data: dict[str, Any] = {}
                jp = gdir / "edit.json"
                if jp.is_file():
                    try:
                        data = json.loads(jp.read_text(encoding="utf-8", errors="replace"))
                    except Exception:
                        data = {}
                out = data.get("output") or {}
                for f in gdir.iterdir():
                    if f.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                        continue
                    dk = f"edits/{gdir.name}"
                    key = (dk, f.name)
                    if key not in owners:
                        userdata.register_work(dk, f.name, userdata.default_user())
                        owners[key] = userdata.default_user()
                    if owners[key] != me:
                        continue
                    items.append({
                        "file": f.name, "kind": "edits", "dir": dk, "group": gdir.name,
                        "url": f"/edits/{quote(gdir.name)}/{quote(f.name)}", "path": str(f),
                        "thumb": f"/edits/{quote(gdir.name)}/{quote(f.name)}",
                        "prompt": (data.get("source") or {}).get("path", ""),
                        "params": {"flow": "🖌 圖片編輯", "group": gdir.name},
                        "computed": {"output": out, "filter": data.get("filter") or ""},
                        "meta": bool(data), "elapsed_sec": None,
                        "created": data.get("created") or time.strftime("%Y-%m-%d %H:%M:%S"),
                        "size_mb": round(f.stat().st_size / 1e6, 2),
                    })
            continue
        if sub == "clips":
            # 裁切組:讀每組 clips.json,每段一張卡(可單獨播放/刪除)
            for gdir in sorted(d.iterdir(), key=lambda x: x.name):
                if not gdir.is_dir() or gdir.name.startswith("."):
                    continue
                data: dict[str, Any] = {}
                jp = gdir / "clips.json"
                if jp.is_file():
                    try:
                        data = json.loads(jp.read_text(encoding="utf-8", errors="replace"))
                    except Exception:
                        data = {}
                for c in (data.get("clips") or []):
                    fn = str(c.get("file") or "")
                    fp = gdir / fn
                    if not fp.is_file():
                        continue
                    dk = f"clips/{gdir.name}"
                    key = (dk, fn)
                    if key not in owners:
                        userdata.register_work(dk, fn, userdata.default_user())
                        owners[key] = userdata.default_user()
                    if owners[key] != me:
                        continue
                    items.append({
                        "file": fn, "kind": "clips", "dir": dk, "group": gdir.name,
                        "url": f"/clips/{quote(gdir.name)}/{quote(fn)}", "path": str(fp),
                        "thumb": f"/api/thumb?dir={quote(dk, safe='/')}&file={quote(fn)}",
                        "prompt": str(c.get("name") or fn), "params": {"flow": "✂ 視頻裁切", "group": gdir.name},
                        "computed": {"start": c.get("start"), "end": c.get("end"),
                                     "seconds": (c.get("end") or 0) - (c.get("start") or 0),
                                     "frames": c.get("frames"), "source": Path(str((data.get("source") or {}).get("path") or "")).name},
                        "meta": False, "elapsed_sec": None,
                        "created": data.get("created") or time.strftime("%Y-%m-%d %H:%M:%S"),
                        "size_mb": round(fp.stat().st_size / 1e6, 2),
                    })
            continue
        if sub == "shots":
            # 鏡頭組:讀每組 shots.json,以每組產生一張「組卡」+ 各鏡頭卡(group 欄位區分)
            for gdir in sorted(d.iterdir(), key=lambda x: x.name):
                if not gdir.is_dir() or gdir.name.startswith("."):
                    continue
                data: dict[str, Any] = {}
                jp = gdir / "shots.json"
                if jp.is_file():
                    try:
                        data = json.loads(jp.read_text(encoding="utf-8", errors="replace"))
                    except Exception:
                        data = {}
                shots_list = data.get("shots") or []
                src = (data.get("source") or {}).get("path", "")
                for sh in shots_list:
                    fn = str(sh.get("file") or "")
                    fp = gdir / fn
                    if not fp.is_file():
                        continue
                    key = (f"shots/{gdir.name}", fn)
                    if key not in owners:
                        userdata.register_work(*key, userdata.default_user())
                        owners[key] = userdata.default_user()
                    if owners[key] != me:
                        continue
                    items.append({
                        "file": fn, "kind": "shots", "dir": f"shots/{gdir.name}",
                        "group": gdir.name, "source": src,
                        "url": f"/shots/{quote(gdir.name)}/{quote(fn)}",
                        "path": str(fp),
                        "thumb": f"/api/thumb?dir={quote(f'shots/{gdir.name}')}&file={quote(fn)}",
                        "prompt": f"鏡頭 {sh.get('index')} · {sh.get('duration')}s",
                        "params": {"flow": "🎬 鏡頭拆分", "group": gdir.name},
                        "computed": {"start": sh.get("start"), "end": sh.get("end"),
                                     "seconds": sh.get("duration"), "size": "",
                                     "source": Path(src).name if src else ""},
                        "meta": False, "elapsed_sec": None,
                        "created": data.get("created") or time.strftime("%Y-%m-%d %H:%M:%S"),
                        "size_mb": round(fp.stat().st_size / 1e6, 2),
                        "shot_index": sh.get("index"),
                    })
            continue
        for f in _dir_files(sub, d):
            rel = f.relative_to(d)
            dir_key = sub if rel.parent == Path() else f"{sub}/{rel.parent.as_posix()}"
            key = (dir_key, f.name)
            if key not in owners:
                userdata.register_work(dir_key, f.name, userdata.default_user())
                owners[key] = userdata.default_user()
            if owners[key] != me:
                continue
            meta: dict[str, Any] = {}
            mp = f.with_name(f.stem + ".meta.json")
            if mp.is_file():
                try:
                    meta = json.loads(mp.read_text(encoding="utf-8"))
                except Exception:
                    meta = {}
            st = f.stat()
            comp = meta.get("computed") or {}
            # 二采作品:卡片尺寸欄顯示實際輸出(新檔用 actual,舊檔按參數推算),不是一採畫布
            try:
                _mp = meta.get("params") or {}
                _act = meta.get("actual") or {}
                if _act.get("width") and _act.get("height"):
                    comp = {**comp, "size": f"{_act['width']}x{_act['height']}"}
                elif str(_mp.get("latent_upscaler") or "").strip().lower() not in ("", "off", "none"):
                    _exp = engine.latent_expected_target(_mp, str(comp.get("size") or ""))
                    if _exp:
                        comp = {**comp, "size": _exp}
            except Exception:
                pass
            items.append({
                "file": f.name,
                "kind": ("downloads" if dir_key.startswith(("downloads", "media"))
                         else {"imgswaps": "imgswap", "vid2txt": "vid2txt", "shots": "shots",
                               "clips": "clips", "edits": "edits"}.get(sub)
                         or (sub.rstrip("s") if sub != "videos" else "video")),
                "dir": dir_key, "url": f"/{dir_key}/{quote(f.name)}", "path": str(f),
                "thumb": (f"/api/thumb?dir={quote(dir_key, safe='/')}&file={quote(f.name)}"
                          if f.suffix.lower() in VIDEO_EXT else f"/{dir_key}/{quote(f.name)}"),
                "prompt": meta.get("prompt", ""), "params": meta.get("params", {}),
                "computed": comp, "meta": bool(meta),
                "created": meta.get("created") or time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
                "elapsed_sec": meta.get("elapsed_sec"), "size_mb": round(st.st_size / 1e6, 2),
            })
    items.sort(key=lambda x: x["created"], reverse=True)
    return items[:limit]


def work_detail(dir_name: str, file_name: str, user: str = "") -> dict[str, Any] | None:
    """單個作品的完整詳細資料(meta.json 全文);非本人作品或檔不存在 → None。"""
    d = _work_dir(str(dir_name))
    if d is None:
        return None
    target = d / Path(str(file_name)).name
    if not target.is_file():
        return None
    if userdata.ensure_owner(str(dir_name), target.name) != userdata.resolve(user):
        return None
    meta: dict[str, Any] = {}
    mp = target.with_name(target.stem + ".meta.json")
    if mp.is_file():
        try:
            meta = json.loads(mp.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    st = target.stat()
    out = {"dir": str(dir_name), "file": target.name, "url": f"/{dir_name}/{quote(target.name)}",
           "path": str(target), "size_mb": round(st.st_size / 1e6, 2),
           "mtime": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
           "meta": meta}
    # 實際輸出寬高即時探測(舊作品 meta 未記也正確);二采摘要同由 params 即時推導
    try:
        actual = engine.probe_media_size(str(target))
        if actual:
            out["actual"] = {"width": actual[0], "height": actual[1]}
        note = engine.latent_note(meta.get("params") or {}, actual)
        if note:
            out["latent_note"] = note
    except Exception:
        pass
    return out


def delete_output(dir_name: str, file_name: str) -> bool:
    d = _work_dir(dir_name)
    if d is None:
        return False
    target = d / Path(str(file_name)).name
    if not target.is_file():
        return False
    # Windows: 縮圖/播放器可能還握著檔柄 → 重試數次
    import time as _t
    last: Exception | None = None
    for _ in range(8):
        try:
            target.unlink()
            last = None
            break
        except PermissionError as exc:
            last = exc
            _t.sleep(0.4)
    if last is not None:
        raise last
    for aux in (target.with_name(target.stem + ".meta.json"),
                THUMBS_DIR / f"{_thumb_name(target)}.jpg"):
        try:
            if aux.is_file():
                aux.unlink()
        except PermissionError:
            pass
    return True


def delete_many(items: list[dict[str, str]]) -> int:
    n = 0
    for it in items:
        if delete_output(str(it.get("dir", "")), str(it.get("file", ""))):
            n += 1
    return n


def open_folder(path_str: str) -> bool:
    p = Path(str(path_str)).resolve()
    allowed = [OUTPUT_DIR, UPLOADS_DIR, Path(get_config().get("models_dir") or ".")]
    if not any(str(p).startswith(str(a.resolve())) for a in allowed if a != Path(".")):
        return False
    if not p.exists():
        return False
    try:
        subprocess.Popen(["explorer", f"/select,{p}"] if p.is_file() else ["explorer", str(p)])
        return True
    except Exception:
        return False


def _thumb_name(video_path: Path) -> str:
    """縮圖檔名:一般檔用 stem;shots/<組>/、downloads/<子夾>/ 與 media 根層加前綴,防跨資料夾同名覆蓋。"""
    pp = video_path.parent
    if pp.parent.name == "shots":
        return f"shots_{pp.name}_{video_path.stem}"
    if pp.parent.name == "clips":
        return f"clips_{pp.name}_{video_path.stem}"
    if pp != DL_ROOT and "downloads" in video_path.parts:
        return f"dl_{pp.name}_{video_path.stem}"
    if pp == MEDIA_DIR:
        return f"media_{video_path.stem}"
    return video_path.stem


def make_thumb(video_path: Path) -> bool:
    out = THUMBS_DIR / f"{_thumb_name(video_path)}.jpg"
    if out.is_file():
        return True
    # 用新版 ffmpeg(Gyan 8.0);PATH 上 2013 版對現代 H.264/HEVC 會 decode 失敗
    from .ytdl import find_ffmpeg_dir
    ff = "ffmpeg"
    d = find_ffmpeg_dir()
    if d:
        cand = Path(d) / ("ffmpeg.exe" if __import__("os").name == "nt" else "ffmpeg")
        if cand.is_file():
            ff = str(cand)
    try:
        r = subprocess.run([ff, "-y", "-ss", "0.5", "-i", str(video_path),
                            "-frames:v", "1", "-vf", "scale=480:-1", str(out)],
                           capture_output=True, timeout=60,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0 and out.is_file()
    except Exception:
        return False


_THUMB_LOCK = threading.Lock()
VIDEO_EXT = (".mp4", ".webm", ".mov", ".mkv")


def ensure_thumb(dir_name: str, file_name: str) -> Path | None:
    """回傳影片縮圖 JPG 路徑(不存在則以 ffmpeg 產生;鎖防同檔併發重複轉)。"""
    d = _work_dir(dir_name)
    if d is None:
        return None
    video = d / Path(str(file_name)).name
    if not video.is_file() or video.suffix.lower() not in VIDEO_EXT:
        return None
    out = THUMBS_DIR / f"{_thumb_name(video)}.jpg"
    if out.is_file():
        return out
    with _THUMB_LOCK:
        if not out.is_file():
            make_thumb(video)
    return out if out.is_file() else None


# ---------------------------------------------------------------------------
# 提示詞庫(每用戶;存 user_data["prompts"],舊 prompts.json 開機已遷移)
# ---------------------------------------------------------------------------
def prompts_get(user: str = "") -> dict[str, Any]:
    data = userdata.get_json(user, "prompts", {"saved": [], "temp": []})
    if not isinstance(data, dict):
        data = {"saved": [], "temp": []}
    data.setdefault("saved", [])
    data.setdefault("temp", [])
    return data


def prompt_save(kind: str, text: str, label: str = "", user: str = "",
                en: str = "", zh: str = "", refmods: Any = None) -> dict[str, Any]:
    data = prompts_get(user)
    item = {"id": uuid.uuid4().hex[:8], "text": text, "label": label,
            "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
    if en.strip():
        item["en"] = en.strip()
    if zh.strip():
        item["zh"] = zh.strip()
    if isinstance(refmods, list) and refmods:
        # 清空提示詞前自動保存時,一併記錄 RefMod 掛載(名稱/強度/COPIES),填入時可掛回
        item["refmods"] = [{"n": str(x.get("n") or ""), "s": x.get("s", 1), "c": x.get("c", 1)}
                           for x in refmods if isinstance(x, dict) and str(x.get("n") or "").strip()][:16]
    bucket = "saved" if kind == "saved" else "temp"
    data[bucket].insert(0, item)
    data[bucket] = data[bucket][:200]
    userdata.set_json(user, "prompts", data)
    return item


def prompt_delete(kind: str, pid: str, user: str = "") -> bool:
    data = prompts_get(user)
    bucket = "saved" if kind == "saved" else "temp"
    before = len(data[bucket])
    data[bucket] = [x for x in data[bucket] if x.get("id") != pid]
    userdata.set_json(user, "prompts", data)
    return len(data[bucket]) < before


def prompt_update(kind: str, pid: str, text: str, label: str | None = None,
                  user: str = "", en: str | None = None, zh: str | None = None) -> dict[str, Any] | None:
    """編輯一則提示詞(text 必改;label=None 保留原標籤;en/zh=None 保留原值,傳字串則覆寫、空字串刪除該欄)。找不到 → None。"""
    data = prompts_get(user)
    bucket = "saved" if kind == "saved" else "temp"
    for x in data[bucket]:
        if x.get("id") == pid:
            x["text"] = text
            if label is not None:
                x["label"] = label
            if en is not None:
                if en.strip():
                    x["en"] = en.strip()
                else:
                    x.pop("en", None)
            if zh is not None:
                if zh.strip():
                    x["zh"] = zh.strip()
                else:
                    x.pop("zh", None)
            x["ts"] = time.strftime("%Y-%m-%d %H:%M:%S")
            userdata.set_json(user, "prompts", data)
            return x
    return None


def prompt_note_submission(text: str, user: str = "") -> None:
    data = prompts_get(user)
    if any(x.get("text") == text for x in data["temp"]):
        return
    data["temp"].insert(0, {"id": uuid.uuid4().hex[:8], "text": text, "label": "(提交自動記錄)",
                            "ts": time.strftime("%Y-%m-%d %H:%M:%S")})
    data["temp"] = data["temp"][:100]
    userdata.set_json(user, "prompts", data)


# ---------------------------------------------------------------------------
# 工作流卡 recipes(概念來自 Electron 版 workflows.json + Studio recipes)
# ---------------------------------------------------------------------------
DEFAULT_RECIPES = [
    {"id": "fl2va_turbo8", "label": "FL2VA Turbo 8步(預設)", "kind": "video",
     "checkpoint": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
     "lora": "minimax_h3_fl2v_turbo_8step_v1.0_comfyui_bf16.safetensors",
     "steps": 8, "sampler": "euler", "cfg": 1.0, "shift": "6/3", "knots": "",
     "megapixels": "0.98", "seconds": 5, "audio_mode": "generate",
     "video_submode": "standard", "extra_args": "",
     "note": "文生視頻預設。官方 FL2VA Turbo knots: 1.0,0.976744,0.947368,0.909091,0.857143,0.782609,0.666667,0.461538,0.0(選填)"},
    {"id": "ref2va_pika6", "label": "Ref2VA Pika Flex 6步", "kind": "video",
     "checkpoint": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
     "lora": "pika_h3_flex_ref2va_v1_bf16.safetensors",
     "steps": 6, "sampler": "lcm", "cfg": 1.0, "shift": "",
     "knots": "1.0,0.972973,0.923077,0.8,0.571429,0.333333,0.0",
     "megapixels": "0.98", "seconds": 5, "audio_mode": "generate",
     "video_submode": "multiref", "extra_args": "",
     "note": "多參考/角色一致性。knots 來自引擎 default.txt"},
    {"id": "ref2v_turbo4", "label": "Ref2V Turbo 4步(最快)", "kind": "video",
     "checkpoint": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
     "lora": "minimax_h3_ref2v_turbo_4step_v0.1_comfyui_bf16.safetensors",
     "steps": 4, "sampler": "euler", "cfg": 1.0, "shift": "6/3", "knots": "",
     "megapixels": "0.7", "seconds": 5, "audio_mode": "generate",
     "video_submode": "multiref", "extra_args": "", "note": "草稿/預覽用"},
    {"id": "acc8step", "label": "Ref2VA Acc-8Step", "kind": "video",
     "checkpoint": "minimax_h3_ref2va_pruned_int8_convrot.safetensors",
     "lora": "MiniMax-H3-Ref2VA-Acc-8Step_pruned_comfy_tela.safetensors",
     "steps": 8, "sampler": "lcm", "cfg": 1.0, "shift": "", "knots": "",
     "megapixels": "0.98", "seconds": 5, "audio_mode": "generate",
     "video_submode": "multiref", "extra_args": "", "note": "本機已有 LoRA(自 ComfyUI 原檔剝 final_layer bias/lora 10 條,保留 adaln diff_b;剝 adaln 會出雜訊)"},
    {"id": "taomate3step", "label": "FL2VA TaoMate 3步(超快)", "kind": "video",
     "checkpoint": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
     "lora": "minimax_h3_taomate_fl2va_3step_ema_comfyui.safetensors",
     "steps": 3, "sampler": "euler", "cfg": 1.0, "shift": "6/3", "knots": "",
     "megapixels": "0.5", "seconds": 5, "audio_mode": "none",
     "video_submode": "standard", "extra_args": "", "note": "極速測試;品質較低"},
    {"id": "h3_image", "label": "H3 生圖 6步", "kind": "image",
     "checkpoint": "minimax_h3_image_pruned_int8_convrot.safetensors",
     "lora": "none", "steps": 6, "sampler": "auto", "cfg": 1.0, "shift": "", "knots": "",
     "megapixels": "4", "audio_mode": "none", "extra_args": "",
     "note": "原生 still。選 16MP 可達 16.8MP"},
    {"id": "h3_image_fasth3", "label": "FastH3 Omni 8步生圖", "kind": "image",
     "checkpoint": "fasth3_omniref_8step_pruned_int8_convrot.safetensors",
     "lora": "none", "steps": 8, "sampler": "euler", "cfg": 1.0, "shift": "", "knots": "",
     "megapixels": "4", "audio_mode": "none", "extra_args": "",
     "note": "32-bin PDD 自動 knots"},
    {"id": "native25_teacache", "label": "Native 25步 + TeaCache", "kind": "video",
     "checkpoint": "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
     "lora": "none", "steps": 25, "sampler": "euler", "cfg": 4.5, "shift": "6/3", "knots": "",
     "megapixels": "0.98", "seconds": 5, "audio_mode": "generate",
     "video_submode": "standard", "step_cache": "tea",
     "extra_args": "",
     "note": "最高品質;--step-cache tea 已確認存在於 v0.5.18(二進位探測)。分窗時引擎自動停用"},
    {"id": "anyflow2_ref2va", "label": "AnyFlow2 Ref2VA 4步(preset)", "kind": "video",
     "preset": "anyflow2-ref2va", "checkpoint_explicit": False,
     "video_submode": "multiref",
     "note": "官方 preset(4 步 fold LoRA 組、euler、cfg 1.0、shift 12/3);preset 自帶 checkpoint/lora/knots,UI 選 preset 後勿再覆蓋"},
    {"id": "anyflow2_t2va", "label": "AnyFlow2 T2VA 4步(preset)", "kind": "video",
     "preset": "anyflow2-t2va", "checkpoint_explicit": False,
     "video_submode": "standard",
     "note": "官方 preset(文生 4 步);同上,preset 自帶全部模型參數"},
    {"id": "viggle_remake_swap", "label": "Viggle Remake Swap(preset)", "kind": "swap",
     "swap_variant": "remake_swap", "preset": "viggle-remake",
     "note": "官方 preset(remake=on、lora=none、knots、audio=forced、megapixels=0.38、keyframe-until=0.9);需先下載 viggle-remake-swap-int4 checkpoint"},
]


def recipes_get(user: str = "") -> list[dict[str, Any]]:
    data = userdata.get_json(user, "recipes", None)
    if not isinstance(data, list):
        userdata.set_json(user, "recipes", DEFAULT_RECIPES)
        return list(DEFAULT_RECIPES)
    # 内建卡补齐(照 id 合并;使用者已存的同 id 卡不覆盖)
    have = {x.get("id") for x in data if isinstance(x, dict)}
    missing = [r for r in DEFAULT_RECIPES if r.get("id") not in have]
    if missing:
        data = list(data) + missing
        userdata.set_json(user, "recipes", data)
    return data


def recipe_save(recipe: dict[str, Any], user: str = "") -> dict[str, Any]:
    items = recipes_get(user)
    rid = str(recipe.get("id") or uuid.uuid4().hex[:8])
    recipe["id"] = rid
    items = [x for x in items if x.get("id") != rid]
    items.insert(0, recipe)
    userdata.set_json(user, "recipes", items)
    return recipe


def recipe_delete(rid: str, user: str = "") -> bool:
    items = recipes_get(user)
    before = len(items)
    items = [x for x in items if x.get("id") != rid]
    userdata.set_json(user, "recipes", items)
    return len(items) < before


def recipe_from_comfy(workflow_json: Any) -> dict[str, Any]:
    """從 ComfyUI workflow JSON 抽取可用參數(bypassed strength=0 忽略)。"""
    draft: dict[str, Any] = {"label": "ComfyUI 匯入", "kind": "video", "note": "",
                             "loras_found": [], "steps": None, "cfg": None,
                             "sampler": None, "denoise": None}
    try:
        nodes = workflow_json
        if isinstance(nodes, dict) and "nodes" in nodes:
            nodes = nodes["nodes"]
        if isinstance(nodes, dict):
            iterable = nodes.values()
        elif isinstance(nodes, list):
            iterable = nodes
        else:
            iterable = []
        texts = json.dumps(list(iterable), ensure_ascii=False) if not isinstance(nodes, list) else json.dumps(nodes, ensure_ascii=False)
        import re as _re
        for m in _re.finditer(r'"lora_name"\s*:\s*"([^"]+)"', texts):
            name = m.group(1).split("\\")[-1].split("/")[-1]
            if name and name not in draft["loras_found"]:
                draft["loras_found"].append(name)
        for m in _re.finditer(r'"strength[_a-z]*"\s*:\s*([0-9.]+)', texts):
            pass
        m = _re.search(r'"steps"\s*:\s*(\d+)', texts)
        if m:
            draft["steps"] = int(m.group(1))
        m = _re.search(r'"cfg"\s*:\s*([0-9.]+)', texts)
        if m:
            draft["cfg"] = float(m.group(1))
        m = _re.search(r'"sampler_name"\s*:\s*"([^"]+)"', texts)
        if m:
            draft["sampler"] = m.group(1)
        m = _re.search(r'"denoise"\s*:\s*([0-9.]+)', texts)
        if m:
            draft["denoise"] = float(m.group(1))
        m = _re.search(r'"width"\s*:\s*(\d+)', texts)
        m2 = _re.search(r'"height"\s*:\s*(\d+)', texts)
        if m and m2:
            draft["size"] = f"{m.group(1)}x{m2.group(1)}"
        draft["note"] = (f"找到 {len(draft['loras_found'])} 個 LoRA"
                         + (f";steps={draft['steps']}" if draft.get("steps") else "")
                         + (f";cfg={draft['cfg']}" if draft.get("cfg") else ""))
    except Exception as exc:
        draft["note"] = f"解析失敗: {exc}"
    return draft


# ---------------------------------------------------------------------------
# RefMod(個人倉庫:附縮圖 = 編譯時第一張參考圖,存 thumbs/refmods/)
# ---------------------------------------------------------------------------
def refmod_desc(name: str) -> str:
    """讀 RefMod safetensors 標頭 __metadata__.refmod_meta 中 image 成員的 description
    (編譯時由視覺模型寫入;沒有則空字串)。"""
    import struct
    cfg = get_config()
    safe = Path(str(name)).name + ".safetensors"
    for root in (Path(p) for p in (cfg.get("tela_models_dir"), cfg.get("models_dir")) if p):
        f = root / "refmods" / safe
        if not f.is_file():
            continue
        try:
            with f.open("rb") as fh:
                hn = struct.unpack("<Q", fh.read(8))[0]
                head = json.loads(fh.read(min(hn, 1 << 20)))
            rm = json.loads((head.get("__metadata__") or {}).get("refmod_meta") or "{}")
            for m in rm.get("members") or []:
                if str(m.get("kind")) == "image" and m.get("description"):
                    return str(m["description"])[:240]
            if str(rm.get("kind")) == "image" and rm.get("description"):  # v4 單項格式:description 在頂層
                return str(rm["description"])[:240]
        except Exception:
            pass
        return ""
    return ""


def refmod_meta(name: str) -> dict[str, Any]:
    """讀 RefMod safetensors 標頭:refmod_meta 全文 + 張量形狀/精度/檔大小。

    回 {name,path,mb,dtype,shape,tensors[],members[],raw};找不到時 {name,error}。
    單一(v4)與 bundle(v5)皆有;bundle 的 members 逐項(圖/影片/音訊)各自參數。
    """
    import struct
    cfg = get_config()
    safe = Path(str(name)).name + ".safetensors"
    roots = [Path(p) for p in (cfg.get("tela_models_dir"), cfg.get("models_dir")) if p]
    for root in roots:
        for f in (root / "refmods" / safe, root / "refmods" / Path(str(name)).name):
            if not f.is_file() or f.suffix.lower() not in (".safetensors", ".safs"):
                continue
            out: dict[str, Any] = {"name": Path(str(name)).name, "file": f.name,
                                   "path": str(f), "mb": round(f.stat().st_size / 1e6, 3),
                                   "tensors": [], "members": [], "raw": {}}
            try:
                with f.open("rb") as fh:
                    hn = struct.unpack("<Q", fh.read(8))[0]
                    head = json.loads(fh.read(min(hn, 1 << 20)))
            except Exception as exc:
                out["error"] = f"標頭讀取失敗: {exc}"
                return out
            meta = head.get("__metadata__") or {}
            out["metadata_keys"] = list(meta.keys())
            rm_raw = str(meta.get("refmod_meta") or "")
            try:
                rm = json.loads(rm_raw) if rm_raw else {}
            except Exception:
                rm = {}
            out["raw"] = rm
            out["kind"] = rm.get("kind") or ("bundle" if rm.get("members") else "image")
            out["format_version"] = rm.get("_format_version")
            out["concept_type"] = rm.get("concept_type") or ""
            out["description"] = rm.get("description") or ""
            out["retention"] = rm.get("retention") or ""
            tps = list(out["raw"].get("tags") or [])
            out["tags"] = tps
            # 張量(單一:latent;bundle:ref_0..N)
            for k, v in head.items():
                if k == "__metadata__" or not isinstance(v, dict):
                    continue
                if "shape" in v:
                    out["tensors"].append({"key": k, "dtype": v.get("dtype"),
                                           "shape": v.get("shape"),
                                           "bytes": (v.get("data_offsets") or [0, 0])[1]
                                                    - (v.get("data_offsets") or [0, 0])[0]})
            out["dtype"] = (out["tensors"][0]["dtype"] if out["tensors"] else "")
            out["shape"] = (out["tensors"][0]["shape"] if out["tensors"] else [])
            out["latent_h"] = rm.get("latent_h")
            out["latent_w"] = rm.get("latent_w")
            out["latent_t"] = rm.get("latent_t")
            out["tokens"] = None
            if out["latent_h"] and out["latent_w"]:
                try:
                    out["tokens"] = int(out["latent_h"]) * int(out["latent_w"]) // 4
                except Exception:
                    pass
            members = rm.get("members") or []
            for i, mb in enumerate(members):
                if not isinstance(mb, dict):
                    continue
                out["members"].append({
                    "index": i, "name": mb.get("name") or "", "kind": mb.get("kind") or "",
                    "description": mb.get("description") or "",
                    "concept_type": mb.get("concept_type") or "",
                    "latent_h": mb.get("latent_h"), "latent_w": mb.get("latent_w"),
                    "latent_t": mb.get("latent_t"),
                    "source": mb.get("source") or "",
                    "source_shape": mb.get("source_shape") or "",
                    "sample_rate": mb.get("sample_rate"),
                    "pool": mb.get("pool") or "",
                    "optimize_steps": mb.get("optimize_steps"),
                    "format_version": mb.get("_format_version"),
                })
            return out
    return {"name": Path(str(name)).name, "file": safe, "mb": 0,
            "tensors": [], "members": [], "raw": {}, "error": "找不到 RefMod 檔"}


def refmod_patch_meta(name: str, patch: dict[str, Any]) -> dict[str, Any]:
    """只改 safetensors 標頭(張量原樣不動):name/label/tags/description/concept_type/retention。

    v4(單項):欄位直接寫在 refmod_meta;v5(bundle):description 寫到 image 成員,
    其他欄位寫到 bundle 頂層;同時回寫 metadata 的 name/tags(如存在)。
    回 {"ok": True, "meta": 更新後 refmod_meta} 或 {"error": ...}。
    """
    import struct
    cfg = get_config()
    safe = Path(str(name)).name + ".safetensors"
    roots = [Path(p) for p in (cfg.get("tela_models_dir"), cfg.get("models_dir")) if p]
    for root in roots:
        f = root / "refmods" / safe
        if not f.is_file():
            continue
        try:
            raw = f.read_bytes()
            hn = struct.unpack("<Q", raw[:8])[0]
            head = json.loads(raw[8:8 + hn])
            meta = head.get("__metadata__") or {}
            rm = json.loads(meta.get("refmod_meta") or "{}")
            # 寫入欄位(空字串 = 清除)
            for k, label in (("label", "name"), ("description", "description"),
                             ("concept_type", "concept_type"), ("retention", "retention")):
                if k not in patch:
                    continue
                v = str(patch.get(k) if patch.get(k) is not None else "").strip()
                if k == "description" and str(rm.get("kind")) != "image":
                    hit = False
                    for m in rm.get("members") or []:
                        if str(m.get("kind")) == "image":
                            m["description"] = v
                            hit = True
                    if not hit and rm.get("members"):
                        # 沒有 image 成員 → 不寫描述(音訊-only bundle 不適用)
                        continue
                else:
                    rm[label] = v if v else rm.get(label, "")
                    if not v:
                        rm.pop(label, None)
            if "tags" in patch:
                tags = patch.get("tags")
                if isinstance(tags, str):
                    tags = [x.strip() for x in tags.replace("、", ",").split(",") if x.strip()]
                rm["tags"] = [str(x)[:40] for x in (tags or [])][:24]
            meta["refmod_meta"] = json.dumps(rm, ensure_ascii=False)
            # 同步 metadata 中的慣用欄位(保留原樣其他 key)
            if "label" in patch:
                meta["name"] = str(patch.get("label") or "")
            head["__metadata__"] = meta
            hj = json.dumps(head, ensure_ascii=False).encode("utf-8")
            pad = (-len(hj)) % 8
            hj += b" " * (pad if pad else 8)
            tmp = f.with_name(safe + ".tmp")
            tmp.write_bytes(struct.pack("<Q", len(hj)) + hj + raw[8 + hn:])
            tmp.replace(f)
            return {"ok": True, "meta": rm}
        except Exception as exc:
            return {"error": f"標頭寫入失敗: {exc}"}
    return {"error": "找不到 RefMod 檔"}


def refmod_rename(name: str, new_name: str) -> dict[str, Any]:
    """改名(檔案名 + 標頭 label);同時搬移縮圖。"""
    import struct
    cfg = get_config()
    safe = Path(str(name)).name
    new = Path(str(new_name)).name
    if not new:
        return {"error": "新名稱不可為空"}
    if new == safe:
        return {"ok": True, "name": new}
    roots = [Path(p) for p in (cfg.get("tela_models_dir"), cfg.get("models_dir")) if p]
    for root in roots:
        d = root / "refmods"
        f = d / f"{safe}.safetensors"
        if not f.is_file():
            continue
        tgt = d / f"{new}.safetensors"
        if tgt.exists():
            return {"error": f"名稱已存在: {new}"}
        try:
            f.rename(tgt)
            # 標頭 label 同步
            try:
                raw = tgt.read_bytes()
                hn = struct.unpack("<Q", raw[:8])[0]
                head = json.loads(raw[8:8 + hn])
                meta = head.get("__metadata__") or {}
                rm = json.loads(meta.get("refmod_meta") or "{}")
                rm["name"] = new
                if str(rm.get("kind")) == "bundle":
                    pass
                meta["refmod_meta"] = json.dumps(rm, ensure_ascii=False)
                meta["name"] = new
                head["__metadata__"] = meta
                hj = json.dumps(head, ensure_ascii=False).encode("utf-8")
                pad = (-len(hj)) % 8
                hj += b" " * (pad if pad else 8)
                tmp = tgt.with_name(tgt.name + ".tmp")
                tmp.write_bytes(struct.pack("<Q", len(hj)) + hj + raw[8 + hn:])
                tmp.replace(tgt)
            except Exception:
                pass
            tp = THUMBS_DIR / "refmods" / f"{safe}.jpg"
            if tp.is_file():
                tp.rename(THUMBS_DIR / "refmods" / f"{new}.jpg")
            return {"ok": True, "name": new}
        except Exception as exc:
            return {"error": f"改名失敗: {exc}"}
    return {"error": "找不到 RefMod 檔"}


def refmods_list() -> list[dict[str, Any]]:
    items = engine.scan_models().get("refmods", [])
    for m in items:
        nm = str(m.get("name") or "")
        tp = THUMBS_DIR / "refmods" / (nm + ".jpg")
        m["thumb"] = f"/thumbs/refmods/{tp.name}" if tp.is_file() else ""
        m["desc"] = refmod_desc(nm)  # 描述存在 RefMod 檔案內(引擎語義欄位)
        # 卡片用:種類 / 格式版本 / 大小 / 張量數(滑鼠移到卡片即可看概要)
        try:
            meta = refmod_meta(nm)
            m["kind"] = meta.get("kind") or ""
            m["format_version"] = meta.get("format_version")
            m["dtype"] = meta.get("dtype") or ""
            m["tensors"] = len(meta.get("tensors") or [])
            m["members"] = len(meta.get("members") or [])
            m["concept_type"] = meta.get("concept_type") or ""
        except Exception:
            pass
    return items


def refmod_delete(name: str) -> bool:
    cfg = get_config()
    roots = [Path(p) for p in (cfg.get("tela_models_dir"), cfg.get("models_dir")) if p]
    safe = Path(str(name)).name
    for root in roots:
        d = root / "refmods"
        for f in (d / f"{safe}.safetensors", d / safe):
            if f.is_file():
                f.unlink()
                (THUMBS_DIR / "refmods" / f"{safe}.jpg").unlink(missing_ok=True)
                return True
        if d.is_dir():
            for f in d.iterdir():
                if f.stem == safe and f.suffix.lower() == ".safetensors":
                    f.unlink()
                    (THUMBS_DIR / "refmods" / f"{safe}.jpg").unlink(missing_ok=True)
                    return True
    return False


# ---------------------------------------------------------------------------
# 個人倉庫:自訂工作流(測試台配方欄位快照;每用戶,user_data["benchflows"])
# ---------------------------------------------------------------------------
def benchflows_get(user: str = "") -> list[dict[str, Any]]:
    data = userdata.get_json(user, "benchflows", [])
    return data if isinstance(data, list) else []


def benchflow_save(flow: dict[str, Any], user: str = "") -> dict[str, Any]:
    items = benchflows_get(user)
    fid = str(flow.get("id") or uuid.uuid4().hex[:8])
    flow["id"] = fid
    prev = next((x for x in items if isinstance(x, dict) and str(x.get("id")) == fid), None)
    if prev and prev.get("created"):
        flow["created"] = prev["created"]  # 覆蓋保存不重置建立時間
    else:
        flow.setdefault("created", time.strftime("%Y-%m-%d %H:%M:%S"))
    items = [x for x in items if isinstance(x, dict) and x.get("id") != fid]
    items.insert(0, flow)
    userdata.set_json(user, "benchflows", items[:200])
    return flow


def benchflow_delete(fid: str, user: str = "") -> bool:
    items = benchflows_get(user)
    keep = [x for x in items if isinstance(x, dict) and x.get("id") != fid]
    userdata.set_json(user, "benchflows", keep)
    return len(keep) < len(items)


# ---------------------------------------------------------------------------
# Storyboard(--shots @storyboard.json;官方 cli.md「Multi-Shot Storyboards」)
# ---------------------------------------------------------------------------
STORYBOARD_FIELDS = {"prompt", "prompt_neg", "frames", "seconds", "seed", "cfg",
                     "refmod", "ref", "first_frame", "last_frame", "chain", "continue"}


def storyboard_template() -> list[dict[str, Any]]:
    return [dict(s) for s in STORYBOARD_TEMPLATE]


def storyboard_validate(text: str) -> tuple[list[dict[str, Any]], list[str]]:
    """驗證分鏡 JSON(陣列或 {"shots": [...]});回傳 (shots, errors)。

    欄位:prompt(必填)、prompt_neg、frames/seconds、seed、cfg、refmod(字串或陣列;
    "none"/"off" 清空)、ref(字串或陣列)、first_frame/last_frame("prev"/"chain" 链式;
    "none"/"off" 停用)、chain/continue(布林;shot 1 後預設 true)。
    """
    errors: list[str] = []
    try:
        data = json.loads(text)
    except Exception as exc:
        return [], [f"JSON 解析失敗: {exc}"]
    if isinstance(data, dict):
        data = data.get("shots")
    if not isinstance(data, list) or not data:
        return [], ["必須為非空陣列(或 {\"shots\": [...]})"]
    shots: list[dict[str, Any]] = []
    for i, s in enumerate(data):
        tag = f"Shot {i + 1}"
        if not isinstance(s, dict):
            errors.append(f"{tag}:必須為物件")
            continue
        if not str(s.get("prompt") or "").strip():
            errors.append(f"{tag}:prompt 必填")
        unknown = set(s.keys()) - STORYBOARD_FIELDS
        if unknown:
            errors.append(f"{tag}:未知欄位 {sorted(unknown)}(支援:{sorted(STORYBOARD_FIELDS)})")
        fr = s.get("frames")
        if fr is not None:
            try:
                if int(fr) < 5:
                    errors.append(f"{tag}:frames 需 >=5(17k+5 對齊由引擎處理,但短片無效)")
            except (TypeError, ValueError):
                errors.append(f"{tag}:frames 需為整數")
        sec = s.get("seconds")
        if sec is not None:
            try:
                if float(sec) <= 0:
                    errors.append(f"{tag}:seconds 需 >0")
            except (TypeError, ValueError):
                errors.append(f"{tag}:seconds 需為數字")
        sd = s.get("seed")
        if sd is not None and not isinstance(sd, int):
            errors.append(f"{tag}:seed 需為整數(-1 隨機)")
        cf = s.get("cfg")
        if cf is not None:
            try:
                float(cf)
            except (TypeError, ValueError):
                errors.append(f"{tag}:cfg 需為數字")
        for key in ("first_frame", "last_frame"):
            v = s.get(key)
            if v is not None and not isinstance(v, str):
                errors.append(f"{tag}:{key} 需為路徑字串或 prev/chain/none/off")
        shots.append(s)
    return shots, errors


def storyboard_write(shots: list[dict[str, Any]], name: str = "") -> dict[str, Any]:
    """把分鏡寫到 cache/(供 --shots @<file>);回傳 {file, path}。"""
    safe = Path(name or f"storyboard_{time.strftime('%m%d_%H%M%S')}").name or "storyboard"
    if not safe.endswith(".json"):
        safe += ".json"
    path = CACHE_DIR / safe
    path.write_text(json.dumps(shots, ensure_ascii=False, indent=2), encoding="utf-8")
    return {"file": safe, "path": str(path), "shots": len(shots)}


# ---------------------------------------------------------------------------
# 個人倉庫 › 媒體:每用戶檔案庫(outputs/media/<user>/…),資料夾樹 + 上傳/移動/複製/刪除
# ---------------------------------------------------------------------------
MEDIA_KINDS = {"image": {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".svg", ".avif"},
               "video": {".mp4", ".webm", ".mov", ".mkv", ".avi", ".m4v"},
               "audio": {".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus"}}


MEDIA_DEFAULT_DIRS = ("RefMod", "Output")  # 每個使用者媒體庫的默認資料夾(參考素材 / 作品)


def _media_root(user: str = "") -> Path:
    u = re.sub(r"[^A-Za-z0-9_.-]", "_", userdata.resolve(user)) or "admin"
    root = MEDIA_DIR / u
    root.mkdir(parents=True, exist_ok=True)
    for d in MEDIA_DEFAULT_DIRS:
        (root / d).mkdir(exist_ok=True)
    return root


def _media_path(root: Path, rel: str) -> Path:
    """把相對路徑安全地解析到用戶根目錄內(拒絕越界/絕對路徑)。"""
    rel = str(rel or "").replace("\\", "/").strip("/")
    p = (root / rel).resolve()
    rr = root.resolve()
    if p != rr and rr not in p.parents:
        raise ValueError("路徑越界")
    return p


def _media_rel(root: Path, p: Path) -> str:
    return str(p.relative_to(root)).replace("\\", "/")


def _media_kind(p: Path) -> str:
    suf = p.suffix.lower()
    for k, exts in MEDIA_KINDS.items():
        if suf in exts:
            return k
    return "other"


def _media_unique(d: Path, name: str) -> Path:
    """同名自動加 (2)(3)… 後綴。"""
    target = d / name
    if not target.exists():
        return target
    stem, ext = Path(name).stem[:80], Path(name).suffix[:10]
    i = 2
    while (d / f"{stem}({i}){ext}").exists():
        i += 1
    return d / f"{stem}({i}){ext}"


def media_list(user: str = "", rel: str = "") -> dict[str, Any]:
    root = _media_root(user)
    d = _media_path(root, rel)
    if not d.is_dir():
        raise FileNotFoundError("資料夾不存在")
    folders: list[dict[str, Any]] = []
    files: list[dict[str, Any]] = []
    for e in sorted(d.iterdir(), key=lambda x: x.name.lower()):
        if e.name.startswith("."):
            continue
        if e.is_dir():
            folders.append({"name": e.name})
        else:
            st = e.stat()
            r = _media_rel(root, e)
            files.append({"name": e.name, "rel": r, "url": f"/media/{root.name}/{r}",
                          "size": st.st_size, "kind": _media_kind(e),
                          "ts": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime))})
    return {"dir": str(rel or "").strip("/"), "folders": folders, "files": files}


def media_tree(user: str = "", rel: str = "", depth: int = 6) -> dict[str, Any]:
    root = _media_root(user)
    out: dict[str, Any] = {"path": str(rel or "").strip("/"), "folders": []}
    d = _media_path(root, rel)
    if depth <= 0 or not d.is_dir():
        return out
    for e in sorted(d.iterdir(), key=lambda x: x.name.lower()):
        if e.is_dir() and not e.name.startswith("."):
            out["folders"].append(media_tree(user, _media_rel(root, e), depth - 1))
    return out


def media_save(user: str, rel_dir: str, filename: str, data: bytes) -> dict[str, Any]:
    root = _media_root(user)
    d = _media_path(root, rel_dir)
    d.mkdir(parents=True, exist_ok=True)
    safe = Path(str(filename)).name or f"file_{uuid.uuid4().hex[:6]}"
    target = _media_unique(d, safe[:120])
    target.write_bytes(data)
    r = _media_rel(root, target)
    return {"name": target.name, "rel": r, "url": f"/media/{root.name}/{r}"}


def media_import_work(user: str, src: Path) -> dict[str, Any]:
    """作品生成完成後自動複製到該使用者媒體庫的 Output/(同名自動加 (2))。"""
    root = _media_root(user)
    d = root / "Output"
    d.mkdir(parents=True, exist_ok=True)
    target = _media_unique(d, Path(src).name[:120])
    shutil.copy2(src, target)
    r = _media_rel(root, target)
    return {"name": target.name, "rel": r, "url": f"/media/{root.name}/{r}"}


def media_mkdir(user: str, rel_dir: str, name: str) -> dict[str, Any]:
    root = _media_root(user)
    safe = Path(str(name or "").replace("\\", "/")).name
    if not safe or safe.startswith("."):
        raise ValueError("資料夾名稱無效")
    d = _media_path(root, rel_dir) / safe
    if d.exists():
        raise FileExistsError("同名資料夾已存在")
    d.mkdir(parents=True, exist_ok=False)
    return {"path": _media_rel(root, d)}


def media_rename(user: str, rel: str, new: str) -> dict[str, Any]:
    root = _media_root(user)
    p = _media_path(root, rel)
    if not p.exists() or p == root.resolve():
        raise FileNotFoundError("來源不存在")
    safe = Path(str(new or "").replace("\\", "/")).name
    if not safe or safe.startswith("."):
        raise ValueError("名稱無效")
    t = p.with_name(safe)
    if t.exists():
        raise FileExistsError("同名項目已存在")
    p.rename(t)
    return {"path": _media_rel(root, t)}


def media_delete(user: str, rels: list[str]) -> dict[str, Any]:
    root = _media_root(user)
    n = 0
    for rel in rels or []:
        p = _media_path(root, rel)
        if p == root.resolve() or not p.exists():
            continue
        try:
            shutil.rmtree(p) if p.is_dir() else p.unlink()
            n += 1
        except OSError:
            pass
    return {"deleted": n}


def media_move(user: str, rels: list[str], dest: str, copy: bool = False) -> dict[str, Any]:
    root = _media_root(user)
    d = _media_path(root, dest)
    d.mkdir(parents=True, exist_ok=True)
    moved: list[str] = []
    for rel in rels or []:
        p = _media_path(root, rel)
        if not p.exists() or p == root.resolve() or p == d or d in p.parents:
            continue
        t = _media_unique(d, p.name)
        if copy:
            shutil.copytree(p, t) if p.is_dir() else shutil.copy2(p, t)
        else:
            shutil.move(str(p), str(t))
        moved.append(_media_rel(root, t))
    return {"moved": moved}
