# -*- coding: utf-8 -*-
"""KIETELA 引擎層(v0.3.0):tela.exe 呼叫、doctor、模型掃描、命令組建、媒體探測。

完整對照官方說明書(official_docs/README.md + cli.md + refmod.md):
- 子命令:render(含 --request 潛空间模式、--guides 批次、--shots 分鏡)、refmod、serve、doctor、quantize
- 全部旗標、環境變數(TELA_*)、不相容矩陣(validate_params 預先警告)
支援度以本機 tela.exe v0.5.18 `render --help` + 二進位字串探測驗證;
僅較新引擎有的功能(--upscaler/--plato-key/res_2s/--swiglu-quant/spark 微調/
--step-cache-thresh/--audio 修剪/serve --api-key)仍會輸出旗標,但 validate_params()
會提出「v0.5.18 不支援」警告(NEW_ENGINE_FEATURES)。
"""
from __future__ import annotations

import json
import math
import os
import re
import shlex
import struct
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Optional

from .config import (AUDIO_CHOICES, ASPECTS, KNOTS_PRESETS, LATENT_UPSCALER_PRESETS,
                     MULTISTEP_SAMPLERS, NEW_ENGINE_FEATURES,
                     REMAKE_CHECKPOINT_EDIT, REMAKE_CHECKPOINT_SWAP, get_config)

ENGINE_VERSION = "0.5.18"  # 本機實測版本(較新功能以 NEW_ENGINE_FEATURES 標記)

AUDIO_EXTS = (".wav", ".mp3", ".flac", ".ogg", ".m4a", ".aac", ".opus")
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
VIDEO_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".avi")

_ENGINE_VERSION: Optional[str] = None
_DOCTOR_CACHE: dict[str, Any] = {"at": 0.0, "data": None}
_VERSION_LOCK = threading.Lock()

# ffmpeg 解析(避免系統 PATH 中老舊/不能編 AAC 的 ffmpeg 卡住渲染合成)
_FFMPEG_DIR: Optional[str] = None
_FFMPEG_RESOLVED = False
_FFMPEG_LOCK = threading.Lock()
_FFMPEG_TPAD: Optional[str] = None  # 支援 tpad 的 ffmpeg(凍尾補齊用),空字串=找不到


# ---------------------------------------------------------------------------
# 引擎資訊
# ---------------------------------------------------------------------------
def engine_exe() -> Optional[Path]:
    p = get_config().get("engine_path") or ""
    if p and Path(p).is_file():
        return Path(p)
    return None


def engine_version() -> str:
    global _ENGINE_VERSION
    with _VERSION_LOCK:
        if _ENGINE_VERSION is not None:
            return _ENGINE_VERSION
        exe = engine_exe()
        if not exe:
            _ENGINE_VERSION = ""
            return ""
        try:
            out = subprocess.run([str(exe), "--version"], capture_output=True, timeout=30,
                                 creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            text = (out.stdout or b"").decode("utf-8", "replace").strip()
            m = re.search(r"tela\s+([\d.]+)", text)
            _ENGINE_VERSION = m.group(1) if m else (text.splitlines()[0] if text else "")
        except Exception:
            _ENGINE_VERSION = ""
        return _ENGINE_VERSION


def _engine_above_baseline() -> bool:
    """實際引擎版本是否高於 NEW_ENGINE_FEATURES 基準(ENGINE_VERSION)。
    讀不到版本時回 False(保守:照常顯示新引擎警告)。"""
    v = engine_version()
    nums = re.findall(r"\d+", v)[:3]
    if not nums:
        return False
    base = [int(x) for x in re.findall(r"\d+", ENGINE_VERSION)[:3]]
    cur = [int(x) for x in nums] + [0] * (3 - len(nums))
    return cur > base


def _engine_at_least(mn: tuple[int, int, int]) -> bool:
    """實際引擎版本是否 ≥ 指定版本(二采需 0.5.20,與 0.5.18 基準閘分開)。讀不到版本回 False(保守示警)。"""
    v = engine_version()
    nums = re.findall(r"\d+", v)[:3]
    if not nums:
        return False
    cur = [int(x) for x in nums] + [0] * (3 - len(nums))
    return cur >= list(mn)


def _ffmpeg_can_aac(exe: str) -> bool:
    """快速驗證此 ffmpeg 能否編 AAC(不需要 -strict -2)。老舊 build 會失敗。"""
    try:
        r = subprocess.run(
            [exe, "-hide_banner", "-loglevel", "error",
             "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
             "-t", "0.05", "-c:a", "aac", "-f", "null", "-"],
            capture_output=True, timeout=25,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.returncode == 0
    except Exception:
        return False


def resolve_ffmpeg_dir() -> Optional[str]:
    """找一個能編 AAC 的 ffmpeg 目錄(快取)。供 engine_env 前置到 PATH。"""
    global _FFMPEG_DIR, _FFMPEG_RESOLVED
    with _FFMPEG_LOCK:
        if _FFMPEG_RESOLVED:
            return _FFMPEG_DIR
        _FFMPEG_RESOLVED = True
        cand: list[str] = []
        ff = str(get_config().get("ffmpeg_path") or "").strip()
        if ff:
            p = Path(ff)
            cand.append(str(p.parent) if p.is_file() else ff)
        cand.extend(d for d in os.environ.get("PATH", "").split(os.pathsep) if d)
        seen: set[str] = set()
        for d in cand:
            key = os.path.normcase(d)
            if key in seen:
                continue
            seen.add(key)
            exe = Path(d) / "ffmpeg.exe"
            if exe.is_file() and _ffmpeg_can_aac(str(exe)):
                _FFMPEG_DIR = d
                return d
        _FFMPEG_DIR = None
        return None


def ffmpeg_info() -> dict[str, Any]:
    """目前渲染會用的 ffmpeg(供狀態頁/除錯)。"""
    d = resolve_ffmpeg_dir()
    out: dict[str, Any] = {"dir": d, "exe": str(Path(d) / "ffmpeg.exe") if d else None}
    if d:
        try:
            r = subprocess.run([str(Path(d) / "ffmpeg.exe"), "-version"],
                               capture_output=True, timeout=15,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            out["version"] = (r.stdout or b"").decode("utf-8", "replace").splitlines()[0] if r.stdout else ""
        except Exception:
            out["version"] = ""
    return out


def engine_env(extra: dict[str, str] | None = None, params: dict[str, Any] | None = None) -> dict[str, str]:
    """render/refmod/serve 共用的環境變數(官方 env 區;僅設非空值)。

    TELA_MODELS(主要/寫入根)、COMFYUI_MODELS(唯讀回退)、TELA_CACHE、
    TELA_OUTPUT_DIR/NAME/OVERWRITE、TELA_CRF、TELA_VRAM_BUDGET、
    TELA_GPU_LIMIT、TELA_PRELOAD_CODECS、TELA_PREVIEW_PROTO。
    """
    env = os.environ.copy()
    env["CUDA_DEVICE_ORDER"] = "PCI_BUS_ID"
    cfg = get_config()
    models_dir = cfg.get("models_dir") or ""
    if models_dir:
        env["COMFYUI_MODELS"] = models_dir
    tm = str(cfg.get("tela_models_dir") or "").strip()
    if tm:
        env["TELA_MODELS"] = tm
    for cfg_key, var in (("tela_cache", "TELA_CACHE"),
                         ("output_dir", "TELA_OUTPUT_DIR"),
                         ("output_name", "TELA_OUTPUT_NAME")):
        v = str(cfg.get(cfg_key) or "").strip()
        if v:
            env[var] = v
    if str(cfg.get("overwrite") or "") in (1, "1", "true", "on", True):
        env["TELA_OVERWRITE"] = "1"
    vram = str(cfg.get("vram_budget") or "").strip()
    if vram and vram != "auto":
        env["TELA_VRAM_BUDGET"] = vram
    gl = str(cfg.get("gpu_limit") or "").strip()
    if gl:
        env["TELA_GPU_LIMIT"] = gl
    pc = str(cfg.get("preload_codecs") or "").strip()
    if pc in ("on", "off"):
        env["TELA_PRELOAD_CODECS"] = pc
    crf = cfg.get("crf")
    if crf not in (None, ""):
        env["TELA_CRF"] = str(int(_num(crf, int, 16)))
    if params:
        pp = str(params.get("preview_proto") or "").strip()
        if pp and pp != "auto":
            env["TELA_PREVIEW_PROTO"] = pp
    ffdir = resolve_ffmpeg_dir()
    if ffdir:
        env["PATH"] = ffdir + os.pathsep + env.get("PATH", "")
    if extra:
        env.update(extra)
    return env


def run_engine_cmd(args: list[str], timeout: int = 120, env_extra: dict[str, str] | None = None) -> str:
    exe = engine_exe()
    if not exe:
        return "(engine not found)"
    try:
        proc = subprocess.run([str(exe), *args], capture_output=True, timeout=timeout,
                              env=engine_env(env_extra),
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        text = (proc.stdout or b"").decode("utf-8", "replace")
        err = (proc.stderr or b"").decode("utf-8", "replace")
        return (text + (("\n" + err) if err.strip() else "")).strip()
    except subprocess.TimeoutExpired:
        return "(timeout)"
    except Exception as exc:
        return f"(error: {exc})"


_HELP_FLAGS: dict[str, set[str]] = {}  # engine_exe -> render --help 出現的 flag 集合(Studio _probe_tela_cli_capabilities 等價)


def _engine_help_flags() -> set[str]:
    """探測當前引擎 render --help 支援的 flag(按引擎路徑緩存;探測失敗回空集合=未知)。"""
    exe = str(engine_exe() or "")
    if not exe:
        return set()
    if exe not in _HELP_FLAGS:
        out = run_engine_cmd(["render", "--help"], timeout=30)
        _HELP_FLAGS[exe] = set(re.findall(r"--[a-z][a-z0-9-]+", str(out))) if out and "(error" not in out and "(timeout" not in out else set()
    return _HELP_FLAGS[exe]


def _engine_has_flag(flag: str) -> bool | None:
    """True/False=探測結論;None=探測失敗(跳過守衛,不誤報)。"""
    s = _engine_help_flags()
    return None if not s else (flag in s)


def doctor_info(force: bool = False, device: Any = None, models: Any = None) -> dict[str, Any]:
    """tela doctor --json(可選 --device <n> / --models <dir>;官方 CLI)。"""
    now = time.time()
    if not force and _DOCTOR_CACHE["data"] and now - _DOCTOR_CACHE["at"] < 30:
        return _DOCTOR_CACHE["data"]  # type: ignore[return-value]
    args = ["doctor", "--json"]
    if device not in (None, "", "auto"):
        args += ["--device", str(device)]
    md = str(models or "").strip()
    if md:
        args += ["--models", md]
    raw = run_engine_cmd(args, timeout=180)
    data: dict[str, Any] = {"raw": raw, "json": None, "at": now}
    try:
        data["json"] = json.loads(raw)
    except Exception:
        pass
    _DOCTOR_CACHE.update({"at": now, "data": data})
    return data


def doctor_vram_free_mb() -> Optional[int]:
    j = (_DOCTOR_CACHE.get("data") or {}).get("json") or {}
    return (j.get("gpu") or {}).get("vram_free_mb")


def gpu_quick() -> dict[str, Any]:
    try:
        out = subprocess.run(["nvidia-smi",
                              "--query-gpu=name,memory.free,memory.total,utilization.gpu",
                              "--format=csv,noheader,nounits"], capture_output=True, timeout=20)
        line = (out.stdout or b"").decode("utf-8", "replace").strip().splitlines()
        if line:
            name, free, total, util = [x.strip() for x in line[0].split(",")]
            return {"name": name, "free_mib": int(float(free)),
                    "total_mib": int(float(total)), "util_pct": int(float(util))}
    except Exception:
        pass
    return {}


_GPU_CC: dict[str, int] = {}


def gpu_compute_cap() -> int:
    """主 GPU compute capability(86/89/90/120…);讀不到回 0(保守跳過架構守衛)。結果快取。"""
    if "v" in _GPU_CC:
        return _GPU_CC["v"]
    cc = 0
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=compute_cap",
                              "--format=csv,noheader"], capture_output=True, timeout=10)
        line = (out.stdout or b"").decode("utf-8", "replace").strip().splitlines()
        if line:
            cc = int(round(float(line[0].strip().replace(".", ""))))
    except Exception:
        cc = 0
    _GPU_CC["v"] = cc
    return cc


def _model_file_present(name: str) -> bool:
    """在 tela_models_dir/models_dir 下按檔名找模型檔(缺檔守衛用,僅在選到相關值時呼叫)。"""
    cfg = get_config()
    want = str(name or "").lower()
    for base in (str(cfg.get("tela_models_dir") or "").strip(), str(cfg.get("models_dir") or "").strip()):
        if not base:
            continue
        try:
            for p in Path(base).rglob("*.safetensors"):
                if p.name.lower() == want and p.is_file():
                    return True
        except OSError:
            pass
    return False


# ---------------------------------------------------------------------------
# 尺寸 / 幀數 / 小工具
# ---------------------------------------------------------------------------
def compute_size(aspect: str, megapixels: float) -> str:
    a = ASPECTS.get(aspect, 16 / 9)
    px = megapixels * 1_000_000
    h = math.sqrt(px / a)
    w = a * h
    # 引擎要求輸出尺寸為 32 的倍數(0.5MP 16:9 → 928x544,同官方表)
    w = max(32, int(round(w / 32)) * 32)
    h = max(32, int(round(h / 32)) * 32)
    return f"{int(w)}x{int(h)}"


def snap_frames(seconds: float) -> int:
    target = max(1.0, seconds) * 24.8
    k = max(1, int(round((target - 5) / 17)))
    return 17 * k + 5


def snap_anchor_span(frames: int, src_frames: int) -> int:
    """音畫鎖定顯式 :N 的引擎硬性幀格:錨定段長度必須 ∈ 39+51k(39/90/141/192…,0.5.22 實測
    "locked audio+video span requires length 39 + 51k, got N")。取最近格點並鉗到前段長度內;
    無法形成合法錨點(<39 幀)回 0。:no-audio / :soft 不受此限。"""
    n = int(frames)
    if src_frames > 0 and n > src_frames:
        n = src_frames  # 引擎會把錨點鉗到前段長度,先自行鉗制再對齊,避免被鉗回非格點
    k = max(0, int(round((n - 39) / 51.0)))
    g = 39 + 51 * k
    if src_frames > 0 and g > src_frames:
        g = 39 + 51 * max(0, (src_frames - 39) // 51)
    return g if (g >= 39 and (src_frames <= 0 or g <= src_frames)) else 0


def probe_video_frames(path: str) -> int:
    """Guide 引擎可用幀數。實測(2026-12-13):引擎以 24fps 取樣 guide——
    30fps/300 幀的 10.0s 片,引擎報 "guide has 240 frames"(=10×24)。
    故取 floor(duration×24),並與容器 nb_frames 取小(防低 fps 源或元數據虛報);失敗回 0。"""
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "stream=nb_frames,duration:format=duration",
                              "-of", "json", str(path)], capture_output=True, timeout=30)
        j = json.loads((out.stdout or b"").decode("utf-8", "replace") or "{}")
        st = (j.get("streams") or [{}])[0]
        dur = 0.0
        for src in (st, j.get("format") or {}):
            try:
                dur = float(src.get("duration") or 0)
            except (TypeError, ValueError):
                dur = 0.0
            if dur > 0:
                break
        cands: list[int] = []
        if dur > 0:
            cands.append(int(dur * 24))
        try:
            n = int(st.get("nb_frames") or 0)
            if n > 0:
                cands.append(n)
        except (TypeError, ValueError):
            pass
        return min(cands) if cands else 0
    except Exception:
        return 0


def cap_frames_to(frames: int, cap: int) -> int:
    """輸出幀數超過 cap 時縮到不超過 cap 的最大合法幀格(17k+5);cap<=0 或不超回原值。"""
    if cap <= 0 or frames <= cap:
        return frames
    return max(5, 17 * ((cap - 5) // 17) + 5)


def _clamp_to_guide(guide: str, frames: int) -> tuple[int, str]:
    """guide 比請求幀數短時自動縮幀(引擎否則硬拒:remake guide has N frames, M needed)。"""
    if not guide:
        return frames, ""
    cap = probe_video_frames(guide)
    capped = cap_frames_to(frames, cap)
    if capped != frames:
        return capped, (f"原片只有 {cap} 幀,不足 {frames} 幀:"
                        f"已自動縮至 {capped} 幀(≈{round(capped / 24.8, 1)} 秒)")
    return frames, ""


def _ffmpeg_tpad_exe() -> str:
    """找一個支援 tpad 濾鏡的 ffmpeg(凍尾補齊需要;PATH 上的舊 build 沒有)。
    依序試:引擎同目錄的 ffmpeg → 設定 ffmpeg_path → AAC 解析結果 → PATH → 常見安裝位置。
    探測方式:新版 `-h filter=tpad` 會輸出「Filter tpad」,舊版不會。結果快取。"""
    global _FFMPEG_TPAD
    if _FFMPEG_TPAD is not None:
        return _FFMPEG_TPAD
    import glob as _glob
    cands: list[str] = []
    ep = str(get_config().get("engine_path") or "").strip()
    if ep:
        cands.append(str(Path(ep).parent / "ffmpeg.exe"))
    ff = str(get_config().get("ffmpeg_path") or "").strip()
    if ff:
        p = Path(ff)
        cands.append(str(p) if p.is_file() else str(p / "ffmpeg.exe"))
    d = resolve_ffmpeg_dir()
    if d:
        cands.append(str(Path(d) / "ffmpeg.exe"))
    for pat in (r"D:\tela\*\bin\ffmpeg.exe",
                r"C:\Users\*\AppData\Local\Microsoft\WinGet\Packages\Gyan.FFmpeg*\ffmpeg*\bin\ffmpeg.exe"):
        cands.extend(sorted(_glob.glob(pat), reverse=True))
    seen: set[str] = set()
    for c in cands:
        key = os.path.normcase(c)
        if not c or key in seen:
            continue
        seen.add(key)
        if not Path(c).is_file():
            continue
        try:
            r = subprocess.run([c, "-hide_banner", "-h", "filter=tpad"], capture_output=True, timeout=20,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            if b"Filter tpad" in (r.stdout or b"") + (r.stderr or b""):
                _FFMPEG_TPAD = c
                return c
        except Exception:
            continue
    _FFMPEG_TPAD = ""
    return ""


def pad_guide_to(guide: str, frames: int) -> tuple[str, str]:
    """強制對齊:請求幀數超出原片取樣幀數時,把尾幀凍結+尾音靜音補到剛好夠,
    輸出即可覆蓋原片全長(引擎按 24fps 取樣 guide,補 D 秒即多 floor(D*24) 可用幀)。
    回傳 (補齊後 guide, 說明);任何原因不可行時回傳原 guide 與空字串(呼叫端退回縮幀)。"""
    if not guide:
        return guide, ""
    cap = probe_video_frames(guide)
    if not cap or frames <= cap:
        return guide, ""
    src = Path(guide)
    if not src.exists():
        return guide, ""
    need = frames - cap
    import hashlib

    from .config import OUTPUT_DIR
    cache = OUTPUT_DIR / "cache" / "guidepad"
    try:
        cache.mkdir(parents=True, exist_ok=True)
        tag = hashlib.sha1(f"{src}|{src.stat().st_mtime_ns}|{frames}".encode("utf-8", "ignore")).hexdigest()[:16]
    except OSError:
        return guide, ""
    out = cache / f"{src.stem[:40]}_{frames}f_{tag}.mp4"
    if not out.exists():
        exe = _ffmpeg_tpad_exe()
        if not exe:
            return guide, ""
        dur = need / 24.0 + 0.1  # 多補 0.1s 抵銷 floor 取整誤差
        cmd = [exe, "-y", "-i", str(src),
               "-vf", f"tpad=stop_mode=clone:stop_duration={dur:.3f}",
               "-af", f"apad=pad_dur={dur:.3f}",
               "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-movflags", "+faststart", str(out)]
        try:
            subprocess.run(cmd, capture_output=True, timeout=300, check=True)
        except Exception:
            try:
                out.unlink()
            except OSError:
                pass
            return guide, ""
    return str(out), (f"原片只有 {cap} 取樣幀,不足 {frames} 幀:"
                      f"已凍結尾幀補齊 {need} 幀(輸出 {frames} 幀 ≈ {round(frames / 24.8, 3)} 秒)")


def _fit_guide(guide: str, frames: int) -> tuple[str, int, str]:
    """原片太短時的統一入口:優先凍尾補齊(幀數不變、換補齊版 guide),不可行才退回縮幀。"""
    g2, note = pad_guide_to(guide, frames)
    if note:
        return g2, frames, note
    f2, note2 = _clamp_to_guide(guide, frames)
    return guide, f2, note2


def _q(params: dict[str, Any], key: str, default: Any = None) -> Any:
    v = params.get(key, default)
    return default if v in (None, "") else v


def _num(v: Any, cast=float, default=0.0):
    try:
        return cast(v)
    except (TypeError, ValueError):
        return default


def _safe_name(name: str) -> str:
    return Path(str(name)).name


def _is_video(path: str) -> bool:
    return str(path).lower().endswith(VIDEO_EXTS)


def _is_audio(path: str) -> bool:
    return str(path).lower().endswith(AUDIO_EXTS)


def _preset_name(params: dict[str, Any], cfg: dict[str, Any]) -> str:
    """生效的 preset:params 覆蓋設定(default_preset);空字串=停用。"""
    if "preset" in params:
        return str(params.get("preset") or "").strip()
    return str(cfg.get("default_preset") or "").strip()


# ---------------------------------------------------------------------------
# Presets(引擎 presets/*.txt 或模型根 presets/;key=value 格式)
# ---------------------------------------------------------------------------
def presets_list() -> list[dict[str, Any]]:
    """掃描可用 preset(官方 --preset <name|path>):引擎目錄與模型根都掃。"""
    cfg = get_config()
    dirs: list[Path] = []
    exe = engine_exe()
    if exe:
        # exe 在 <root>/bin/tela.exe → presets 在 <root>/presets
        dirs.append(exe.parent.parent / "presets")
        dirs.append(exe.parent / "presets")
    md = cfg.get("models_dir") or ""
    if md:
        dirs.append(Path(md) / "presets")
    tm = cfg.get("tela_models_dir") or ""
    if tm:
        dirs.append(Path(tm) / "presets")
    seen: set[str] = set()
    out: list[dict[str, Any]] = []
    for d in dirs:
        if not d.is_dir():
            continue
        for f in sorted(d.glob("*.txt")):
            if f.stem in seen:
                continue
            seen.add(f.stem)
            values: dict[str, str] = {}
            try:
                for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                    line = line.strip()
                    if not line or line.startswith("#") or "=" not in line:
                        continue
                    k, v = line.split("=", 1)
                    values[k.strip()] = v.strip()
            except Exception:
                pass
            out.append({"name": f.stem, "file": str(f), "values": values})
    return out


def preset_values(name: str) -> dict[str, str]:
    for p in presets_list():
        if p["name"] == name:
            return p["values"]
    return {}


# ---------------------------------------------------------------------------
# 共用 render 旗標
# ---------------------------------------------------------------------------
def _quant_flags(params: dict[str, Any], cfg: dict[str, Any], extra_parts: dict[str, str] | None = None) -> list[str]:
    """官方 --quant <part>=<type>(可重複):dit/attn/attn-dense/attn-sparse/
    vae-video-enc/vae-video-dec/text。"""
    flags: list[str] = []
    parts = [("dit", "dit_quant"), ("attn", "attn_quant"),
             ("attn-dense", "attn_dense_quant"), ("attn-sparse", "attn_sparse_quant"),
             ("vae-video-enc", "vae_enc_quant"), ("vae-video-dec", "vae_dec_quant"),
             ("text", "text_quant")]
    for part, key in parts:
        val = str(_q(params, key, cfg.get(key, "auto")) or "auto").strip()
        if val and val != "auto":
            flags += ["--quant", f"{part}={val}"]
    for part, val in (extra_parts or {}).items():
        v = str(val or "").strip()
        if v and v != "auto":
            flags += ["--quant", f"{part}={v}"]
    return flags


def _common_flags(params: dict[str, Any], cfg: dict[str, Any], preset_active: bool = False) -> list[str]:
    """render 通用旗標(不含 checkpoint/lora/prompt/輸出 — 由各 builder 處理)。

    preset_active=True 時:preset 自帶 checkpoint/lora/steps/sampler/spark,
    除非 params 带 <key>_explicit 標記(前端使用者明確設定),否則不重複發送,
    避免預設值覆蓋 preset。
    """
    flags: list[str] = []
    dev = int(_num(cfg.get("gpu_device"), int, 0))
    if dev > 0:
        flags += ["--device", str(dev)]
    # --- 量化矩陣 ---
    flags += _quant_flags(params, cfg)
    sw = str(_q(params, "swiglu_quant", "") or "").strip()
    if sw and sw != "auto":
        flags += ["--swiglu-quant", sw]  # 新引擎(警告由 validate_params 提出)
    # --- spark(v0.5.18 說明書外但實測可用;preset 自帶時不重複) ---
    spark = str(_q(params, "spark", cfg.get("spark", "auto")))
    if not preset_active or params.get("spark_explicit"):
        if spark == "auto":
            flags += ["--spark", "on"]
        elif spark in ("on", "off"):
            flags += ["--spark", spark]
    # spark 微調(新引擎)
    for key, flag in (("spark_topk", "--spark-topk"), ("spark_warmup", "--spark-warmup"),
                      ("spark_min_rows", "--spark-min-rows"), ("spark_tau", "--spark-tau")):
        v = str(_q(params, key, "") or "").strip()
        if v:
            flags += [flag, v]
    # --- step-cache / encode-cache(二進位探測:v0.5.18 有) ---
    sc = str(_q(params, "step_cache", cfg.get("step_cache", "")) or "").strip()
    if sc:
        flags += ["--step-cache", sc]
    sct = str(_q(params, "step_cache_thresh", "") or "").strip()
    if not sct and sc and sc != "off":
        sct = "0.15"  # 17862 配方預設(啟用 step-cache 時一併帶閾值,與官方 Studio 一致)
    if sct:
        flags += ["--step-cache-thresh", sct]
    ec = str(_q(params, "encode_cache", cfg.get("encode_cache", "")) or "").strip()
    if ec in ("on", "off"):
        flags += ["--encode-cache", ec]
    # --- VRAM / 記憶體管理(官方 vram 區) ---
    vram = str(_q(params, "vram_budget", cfg.get("vram_budget", "auto")))
    if vram and vram != "auto":
        flags += ["--vram-budget", vram]
    ram = str(_q(params, "ram_budget", "") or "").strip()
    if ram and ram != "auto":
        flags += ["--ram-budget", ram]
    spill = str(_q(params, "spill_dir", cfg.get("spill_dir", "")) or "").strip()
    if spill:
        flags += ["--spill-dir", spill]
    gl = str(_q(params, "gpu_limit", cfg.get("gpu_limit", "")) or "").strip()
    if gl and gl != "auto":
        flags += ["--gpu-limit", gl]
    pc = str(_q(params, "preload_codecs", cfg.get("preload_codecs", "")) or "")
    if pc in ("on", "off"):
        flags += ["--preload-codecs", pc]
    qkv = str(_q(params, "qkv_chunk", cfg.get("qkv_chunk", "auto")) or "auto")
    if qkv and qkv != "auto":
        flags += ["--qkv-chunk", qkv]
    cg = str(_q(params, "cuda_graph", cfg.get("cuda_graph", "")) or "")
    if cg in ("on", "off"):
        flags += ["--cuda-graph", cg]
    srbr = str(_q(params, "spark_reblock_reuse", cfg.get("spark_reblock_reuse", "")) or "").strip().lower()
    if srbr in ("on", "off"):
        flags += ["--spark-reblock-reuse", srbr]
    # --- 參考系統(官方 ref 區) ---
    rc = str(_q(params, "ref_cache", cfg.get("ref_cache", "auto")))
    if rc and rc != "auto":
        flags += ["--ref-cache", rc]
    rt = str(_q(params, "ref_tokens", "") or "").strip()
    if rt:
        flags += ["--ref-tokens", rt]
    rmask = str(_q(params, "ref_mask", "") or "").strip()
    if rmask and rmask.lower() not in ("auto",):
        flags += ["--ref-mask", rmask]
    rv = str(_q(params, "ref_vlm_drop", "") or "")
    if rv in ("on", "off"):
        flags += ["--ref-vlm-drop", rv]
    # --- 取樣器 / steps / cfg / shift / knots ---
    # (checkpoint/lora/steps/sampler 由 builder 依 preset_active 決定)
    sampler = str(_q(params, "sampler", ""))
    if not preset_active or params.get("sampler_explicit"):
        if sampler and sampler != "auto":
            flags += ["--sampler", sampler]
    st = _q(params, "steps", None)
    if not preset_active or params.get("steps_explicit"):
        stv = int(_num(st if st not in (None, "") else 0, int, 0))
        if stv > 0:
            flags += ["--steps", str(stv)]
    for key in ("cfg", "shift", "knots"):
        v = _q(params, key)
        if v not in (None, "", "auto"):
            flags += [f"--{key}", str(v)]
    # --- 组合引导 / 跳层引导 / 元数据输出(v0.5.21+;空/off/none=不传,同官方 Studio) ---
    g = str(_q(params, "guidance", "") or "").strip()
    if g and g.lower() not in ("off", "none"):
        flags += ["--guidance", g]
    slg = str(_q(params, "slg", "") or "").strip()
    if slg and slg.lower() not in ("off", "none"):
        flags += ["--slg", slg]
    mm = str(_q(params, "metadata_mode", "") or "").strip().lower()
    if mm in ("sidecar", "none"):  # embed=引擎默認不傳(Studio 同法)
        flags += ["--metadata", mm]
    dd = str(_q(params, "diff_diffusion", cfg.get("diff_diffusion", "")) or "")
    if dd in ("auto", "on", "off"):  # auto=羽化邊緣自動 Differential Diffusion(17862 重繪解析即傳 auto)
        flags += ["--diff-diffusion", dd]
    # --- 文字编码器 / DWD / Plato(新引擎) ---
    if _q(params, "text_encoder"):
        te = str(params["text_encoder"])
        flags += ["--text-encoder", te if (Path(te).is_file() or ":" in te) else _safe_name(te)]
    if _q(params, "dwd_adapter"):
        da = str(params["dwd_adapter"])
        flags += ["--dwd-adapter", da if Path(da).is_file() else _safe_name(da)]
    pk = str(_q(params, "plato_key", "") or "").strip()
    if pk:
        flags += ["--plato-key", pk]  # 新引擎
    # --- 通用 preset(由 builder 發;此處不重複) ---
    # --- keyframe-until / pins(官方:video/swap 通用) ---
    ku = _q(params, "keyframe_until")
    if ku not in (None, ""):
        kuv = _num(ku, float, -1)
        if 0 <= kuv <= 1:
            flags += ["--keyframe-until", str(kuv)]
    if params.get("pins") is not None and str(params.get("pins")) != "":
        flags += ["--pins", str(params["pins"])]
    # --- hessian 擷取(量化校用) ---
    ch = str(_q(params, "capture_hessians", "") or "").strip()
    if ch:
        flags += ["--capture-hessians", ch]
    # --- 輸出編碼 / 預覽 ---
    flags += ["--crf", str(int(_num(_q(params, "crf", cfg.get("crf", 16)), int, 16)))]
    pf = str(_q(params, "pix_fmt", cfg.get("pix_fmt", "yuv420p")))
    if pf in ("yuv420p", "yuv444p"):
        flags += ["--pix-fmt", pf]
    pv = str(_q(params, "preview_mode", cfg.get("preview_mode", "off")))
    # v0.5.22 --preview <auto|on|off|linear|vae|path>[:fps=N];taeh3_12/24 為友好值,
    # 映射 on:fps=N(引擎 auto/on 缺權重時自動下載 9.9MB taeh3_decoder_int8)
    pv = {"taeh3_12": "on:fps=12", "taeh3_24": "on:fps=24"}.get(pv, pv)
    if pv in ("auto", "on", "off", "linear", "vae") or (pv.startswith("on:fps=") and pv[7:].isdigit()):
        flags += ["--preview", pv]
    rr = str(_q(params, "refiner_residency", cfg.get("refiner_residency", "")) or "").strip().lower()
    if rr == "host":
        flags += ["--refiner-residency", "host"]  # v0.5.21:text-refiner 駐留系統 RAM,省 ~1.5GiB VRAM
    # --- 來源影片:無縫續拍 --extend(可重複)/ 無損配音 --dub(單槽 src_mode,兩者天然互斥) ---
    sm = str(_q(params, "src_mode", "") or "").strip().lower()
    if sm == "extend":
        vids = [str(v).strip() for v in (params.get("extend_videos") or []) if str(v).strip()]
        if not vids:
            v1 = str(params.get("extend_video") or "").strip()
            vids = [v1] if v1 else []
        fr = int(_num(params.get("extend_frames"), int, 0))
        # 引擎硬性要求:與 canvas/latent-upscaler 同用必須 :soft(自動補,不即死)
        soft = bool(params.get("extend_soft")) or bool(params.get("canvas_path")) or bool(params.get("latent_upscaler"))
        noaud = bool(params.get("extend_no_audio"))
        # E2E 實測(0.5.22,2026-12-17):音畫鎖定的硬拷貝模式只接受 39+51k 錨定段,且顯式 :N 錨定會跳過聲音生成
        # (sound_ms=0,成片無音軌);:soft 以整段前段為條件生成、保留音軌且不受幀格/覆蓋率限制
        # → 接續音軌(默認)一律自動 :soft;顯式 :N 自動對齊到引擎格點(後果由守衛提示);:no-audio 無幀格限制,原樣透傳
        if not noaud and fr <= 0:
            soft = True
        for i, vp in enumerate(vids):
            seg = [vp]
            n = fr
            if fr > 0 and not noaud:
                n = snap_anchor_span(fr, probe_video_frames(vp) if Path(vp).is_file() else 0)
                if n <= 0:  # 前段 <39 幀無法形成合法錨點 → 退回 :soft(守衛說明)
                    n = 0
                    soft = True
            if n > 0:
                seg.append(str(n))
            if len(vids) > 1:
                seg.append(f"at={i}")
            if noaud:
                seg.append("no-audio")
            if soft:
                seg.append("soft")
            flags += ["--extend", ":".join(seg)]
    elif sm == "dub":
        dv = str(params.get("dub_video") or "").strip()
        if dv:
            flags += ["--dub", dv]
    ps = str(_q(params, "preview_scale", cfg.get("preview_scale", "")) or "").strip()
    if ps:
        flags += ["--preview-scale", ps]
    return flags


def _lora_flags(params: dict[str, Any], cfg: dict[str, Any], preset_active: bool = False,
                default: str = "") -> list[str]:
    """--lora:支援 loras[] 多條(官方可重複)與舊版 lora/lora2 單雙條。

    語法:file[:strength[:fold|branch|ref]];none=清空。
    preset_active 且未明確設定時不發(preset 自帶 lora 語意,如 viggle-remake lora=none)。
    """
    items: list[dict[str, Any]] = []
    for it in (params.get("loras") or []):
        if isinstance(it, dict) and str(it.get("path") or "").strip():
            items.append(it)
    if not items:
        legacy = str(params.get("lora") or "").strip()
        if not legacy and not preset_active:
            legacy = str(default or "").strip()
        if legacy:
            items.append({"path": legacy,
                          "strength": params.get("lora_strength", 1.0),
                          "mode": params.get("lora_mode", "")})
        l2 = str(params.get("lora2") or "").strip()
        if l2:
            items.append({"path": l2,
                          "strength": params.get("lora2_strength", 0.8),
                          "mode": params.get("lora2_mode", "")})
    if preset_active and not params.get("lora_explicit"):
        return []
    out: list[str] = []
    for it in items:
        path = str(it.get("path") or "").strip()
        if not path:
            continue
        if path == "none":
            out += ["--lora", "none"]
            continue
        strength = it.get("strength", 1.0)
        mode = str(it.get("mode") or "")
        spec = f"{_safe_name(path)}:{_num(strength, float, 1.0)}"
        if mode in ("fold", "branch", "ref"):
            spec += f":{mode}"
        out += ["--lora", spec]
    return out


def _refmod_flags(params: dict[str, Any]) -> list[str]:
    """--refmod <name|path>[:strength[:copies]](可重複;none/off 清空)。"""
    out: list[str] = []
    rms = params.get("refmods")
    if isinstance(rms, str):
        rms = [rms]
    for rm in (rms or []):
        s = str(rm or "").strip()
        if s:
            out += ["--refmod", s]
    return out


def _mask_flags(params: dict[str, Any]) -> list[str]:
    """canvas/mask/denoise/facefix(官方局部重繪組)。

    --mask <path>[:invert][:grow=<px>][:feather=<px>]
    """
    out: list[str] = []
    canvas = str(params.get("canvas_path") or "").strip()
    mask = str(params.get("mask_path") or "").strip()
    if canvas:
        out += ["--canvas", canvas]
    if mask:
        spec = mask
        opts: list[str] = []
        if params.get("mask_invert"):
            opts.append("invert")
        grow = int(_num(params.get("mask_grow"), int, 0))
        if grow:
            opts.append(f"grow={grow}")
        feather = int(_num(params.get("mask_feather"), int, 0))
        if feather:
            opts.append(f"feather={feather}")
        if opts:
            spec += ":" + ":".join(opts)
        out += ["--mask", spec]
    denoise = params.get("denoise")
    if canvas and denoise is not None and str(denoise) != "":
        out += ["--denoise", str(_num(denoise, float, 0.85))]
    if params.get("facefix"):
        out += ["--facefix"]
    return out


def _controlnet_flags(params: dict[str, Any]) -> list[str]:
    """結構控制(官方 ControlNet-Union;引擎 v0.5.20 起)。

    --controlnet <file|名稱>[:strength[:start[:end]]] + --control <image|video>
    支援 Depth / Pose / Canny 控制圖;bare name 由引擎在 model_patches/ 解析。
    """
    out: list[str] = []
    cn = str(params.get("controlnet") or "").strip()
    ctl = str(params.get("control_path") or "").strip()
    if not cn and not ctl:
        return out
    if cn:
        spec = cn if (Path(cn).is_file() or "/" in cn or "\\" in cn) else _safe_name(cn)
        strength = _num(params.get("control_strength"), float, 1.0)
        start = _num(params.get("control_start"), float, 0.0)
        end = _num(params.get("control_end"), float, 1.0)
        if (strength, start, end) != (1.0, 0.0, 1.0):  # 非預設才附排程後綴
            spec += f":{strength:g}:{start:g}:{end:g}"
        out += ["--controlnet", spec]
    if ctl:
        out += ["--control", ctl]
    return out


def _auto_split_latent_steps(total: int) -> tuple[int, int]:
    """Split 模式步數分配 S1(一段·低解析高噪)+ S2(二段·高解析低噪);對齊 Tela-H3-Studio _auto_split_latent_steps。"""
    t = int(total or 0)
    if t < 2:
        return 2, 1
    preset = {2: (1, 1), 3: (2, 1), 4: (3, 1), 5: (3, 2), 6: (4, 2), 8: (6, 2), 15: (10, 5), 25: (17, 8)}
    if t in preset:
        return preset[t]
    s2 = max(1, int(round(t * 0.3)))
    return max(1, t - s2), s2


# 內建蒸餾/turbo 底座標籤(tela v0.5.22 k_fast_tags,同 Studio _BAKED_FAST_CKPT_TAGS):
# 無外部 LoRA 時按底座名推步數(Studio v0.5.3 PR #63:Turbo/6step/4step/distill 底座可直跑低步)
_BAKED_FAST_CKPT_TAGS = ("fasth3", "fast_h3", "fast-h3", "pdd", "turbo", "pika",
                         "4step", "4_step", "4-step", "6step", "6_step", "6-step",
                         "8step", "8_step", "8-step", "distill", "anyflow", "pi15")


def _infer_default_total_steps(params: dict[str, Any]) -> int:
    """steps 留空時按 LoRA 家族 / baked-fast 底座推總步數
    (對齊 Studio v0.5.3 _infer_default_total_steps,僅供 split 自動拆分)。"""
    loras = params.get("loras") or []
    lr = " ".join(str(x.get("path") if isinstance(x, dict) else x) for x in loras).lower()
    ck = str(params.get("checkpoint") or "").lower()
    sp = str(params.get("sampler") or "").lower()
    if params.get("remake") or str(params.get("swap_variant") or "").startswith("remake"):
        return 6  # remake 固定 6 步(Studio is_remake)
    if "anyflow2" in lr or "dwd" in lr or sp == "piflow":
        return 4
    if "lightx2v" in lr or "fasth3" in ck:
        return 4 if any(t in lr for t in ("4step", "4_step", "4-step")) else 8
    if "pika" in lr or "ref2va" in lr:
        return 6
    if not lr.strip():
        if ck and "image" not in ck and any(t in ck for t in _BAKED_FAST_CKPT_TAGS):
            if any(t in ck for t in ("4step", "4_step", "4-step", "anyflow", "pi15")):
                return 4
            if any(t in ck for t in ("6step", "6_step", "6-step", "pika", "pdd")):
                return 6
            return 8
        return 25  # 無 LoRA 官方配方
    return 0


def _latent_total_steps(params: dict[str, Any]) -> int:
    """推斷二采一段+二段的總步數:knots 節點數優先,其次 --steps,再按 LoRA 家族推斷
    (源碼 inferred_total 等價:eff_steps 為空時回退 default_total_steps)。"""
    knots = str(params.get("knots") or "").strip()
    if knots:
        k = len([x for x in knots.split(",") if x.strip()]) - 1
        if k >= 2:
            return k
    s = int(_num(params.get("steps"), int, 0))
    return s if s > 0 else _infer_default_total_steps(params)


def _latent_base(raw: str, scan: list[dict[str, Any]] | None = None) -> str:
    """模型 token 解析(源 app.py:6097-6126):檔名精確比對 → 變體別名(查 scan,不寫死檔名)→
    auto/default 取第一顆已裝 3D-Conv;未知值原樣透傳(允許任意路徑,源碼同款)。"""
    low = raw.strip().lower()
    if scan is None:
        try:
            scan = latent_upscaler_scan()
        except Exception:
            scan = []
    usable = [x for x in scan if x.get("present") and x.get("ok", True)]

    def pick(pred, fallback):
        for x in usable:
            if pred(str(x.get("v", "")).lower(), str(x.get("variant") or "")):
                return x["v"]
        return fallback
    for x in usable:
        if low == str(x.get("v", "")).lower():
            return x["v"]
    if low in ("lms", "lms_v01", "lms-v01"):
        return pick(lambda v, var: var == "lms_v01" or "lms" in v, "h3_upscaler_lms_v0.1.safetensors")
    if low in ("3d_conv_v1", "3dconv_v1", "3d-conv-v1"):
        return pick(lambda v, var: var == "3d_conv_v1" or "lms" not in v,
                    "minimax_h3_latent_upscaler_3d_conv_v1_bf16.safetensors")
    if low in ("auto", "default", "3dconv", "3d-conv"):
        return usable[0]["v"] if usable else "minimax_h3_latent_upscaler_3d_conv_v1_bf16.safetensors"
    return raw.strip().replace("\\", "/")


def _latent_flags(params: dict[str, Any]) -> list[str]:
    """潛空間二采 SelfLift(官方 --latent-upscaler;引擎 v0.5.20+ 隱藏參數,語法經 0.5.20 實測)。

    spec = <模型檔名|別名>[:S1+S2[:split=σ] | :denoise=d][:x<倍率>|:size=WxH]
    split=換模型二采(默認,步數留空自動拆分);refine=同模型精修(denoise 默認 0.45);
    upscale_only=純直放(無步數後綴)。倍率默認 ×2(引擎默認,不寫後綴);size 與 x 互斥。
    """
    raw = str(params.get("latent_upscaler") or "").strip()
    if not raw or raw.lower() in ("off", "none"):
        return []
    base = _latent_base(raw)
    mode = str(params.get("latent_mode") or "split").strip().lower()
    if mode == "denoise":  # 源碼兼容:denoise 是 refine 的舊名
        mode = "refine"
    if mode not in ("split", "refine", "upscale_only"):
        mode = "split"
    parts = [base]
    if mode == "split":
        s1 = int(_num(params.get("latent_s1"), int, 0))
        s2 = int(_num(params.get("latent_s2"), int, 0))
        total = _latent_total_steps(params)
        if s1 > 0 and s2 > 0:
            pass
        elif s1 > 0:
            s2 = max(1, total - s1) if total >= 2 else 1
        elif s2 > 0:
            s1 = max(1, total - s2) if total >= 2 else 2
        else:
            s1, s2 = _auto_split_latent_steps(total)
        parts.append(f"{s1}+{s2}")
        sigma = params.get("latent_sigma")
        sv = _num(sigma, float, 0.0) if sigma not in (None, "") else 0.0
        if 0.0 < sv < 1.0:  # 超出範圍由前端警告把關,此處按源碼忽略
            parts.append(f"split={sv:g}")
    elif mode == "refine":
        dn = _num(params.get("latent_denoise"), float, 0.45)
        if not (0.0 < dn <= 1.0):
            dn = 0.45
        parts.append(f"denoise={dn:g}")
    size = str(params.get("latent_size") or "").strip().lower()
    if size:
        m = re.fullmatch(r"(\d+)x(\d+)", size)
        if m and int(m.group(1)) > 0 and int(m.group(2)) > 0 \
                and int(m.group(1)) % 32 == 0 and int(m.group(2)) % 32 == 0:
            parts.append(f"size={size}")  # 非 32 倍數無效:按源碼回退到倍率路徑
    if not any(x.startswith(("size=", "x")) for x in parts[1:]):
        sc = _num(params.get("latent_scale"), float, 2.0)
        if 1.0 < sc <= 4.0 and abs(sc - 2.0) > 1e-3:  # ×2 是引擎默認,不寫後綴
            parts.append(f"x{sc:g}")
    return ["--latent-upscaler", ":".join(parts)]


def _latent_header_ok(path: Path) -> tuple[bool, str]:
    """Safetensors 檔頭校驗(等價源 model_registry.inspect_latent_upscaler_header,只讀檔頭不載權重):
    H3 二采權重須 conv_in.weight 為 5 維 [C,24,3,3,3](24=H3 VAE latent 通道);
    4 維=2D-Conv(LTX 等)不支持;無 conv_in=非 latent 二采模型。"""
    try:
        with open(path, "rb") as f:
            n = int.from_bytes(f.read(8), "little")
            if not 0 < n < 64 * 1048576:
                return False, "檔頭不可讀"
            hdr = json.loads(f.read(n).decode("utf-8", "replace"))
    except Exception:
        return False, "檔頭不可讀"
    ci = hdr.get("conv_in.weight")
    if not isinstance(ci, dict) or not ci.get("shape"):
        return False, "非 H3 二采模型(無 conv_in)"
    shape = [int(x) for x in ci["shape"]]
    if len(shape) == 4:
        return False, "2D-Conv 架構(H3 二采需 3D-Conv)"
    if len(shape) != 5 or shape[1] != 24 or shape[2:] != [3, 3, 3]:
        return False, f"latent 契約不符(輸入通道 {shape[1] if len(shape) > 1 else '?'},H3 需 24)"
    if str(ci.get("dtype", "")) not in ("BF16", "F16", "F32"):
        return False, "不支援的精度"
    if shape[0] % 32:
        return False, "輸出通道未對齊 32"
    return True, ""


def latent_upscaler_scan() -> list[dict[str, Any]]:
    """潛空間二采模型清單:預設清單與 latent_upscale_models/ 掃描合併。
    present=檔存在;ok=檔頭通過 H3 3D-Conv 契約(reason 說明原因);缺檔/不合規由前端標灰。"""
    cfg = get_config()
    roots = []
    for base in (str(cfg.get("tela_models_dir") or "").strip(), str(cfg.get("models_dir") or "").strip()):
        if base:
            roots.append(Path(base) / "latent_upscale_models")
    found: dict[str, dict[str, Any]] = {}
    for r in roots:
        if not r.is_dir():
            continue
        try:
            for f in sorted(r.rglob("*.safetensors")):
                key = f.name.lower()
                if not f.is_file() or key in found or f.stat().st_size < 1048576:
                    continue  # <1MiB 為佔位/損壞檔,跳過(源碼同)
                ok, reason = _latent_header_ok(f)
                rel = f.relative_to(r).as_posix()
                found[key] = {"size_mb": round(f.stat().st_size / 1048576), "ok": ok, "reason": reason,
                              "path": str(f) if rel != key else ""}
        except OSError:
            continue
    out: list[dict[str, Any]] = []
    for preset in LATENT_UPSCALER_PRESETS:
        hit = found.pop(preset["v"].lower(), None) or {}
        out.append(dict(preset, present=bool(hit), size_mb=hit.get("size_mb", 0),
                        ok=bool(hit.get("ok", True)), reason=hit.get("reason", "") if hit else "未下載"))
    for fn, info in sorted(found.items()):
        low = fn.lower()
        label = "LMS v0.1(銳度增強)" if "lms" in low else ("3D-Conv" if "3d" in low or "latent_upscaler" in low else "其他")
        out.append({"v": info.get("path") or fn, "t": f"{fn}({label})", "variant": "", "present": True,
                    "size_mb": info["size_mb"], "ok": info["ok"], "reason": info["reason"]})
    return out


def latent_expected_target(params: dict[str, Any], base_size: str) -> str:
    """二采後預期輸出寬高 "WxH"(源碼 _compute_pipeline_stage_sizes stage2 等價):
    size= 優先,其次倍率 x,默認 ×2。base_size 非法回空字串。"""
    m = re.match(r"^(\d+)x(\d+)$", str(base_size or "").strip(), re.I)
    if not m:
        return ""
    bw, bh = int(m.group(1)), int(m.group(2))
    msz = re.match(r"^(\d+)x(\d+)$", str(params.get("latent_size") or "").strip())
    if msz and int(msz.group(1)) % 32 == 0 and int(msz.group(2)) % 32 == 0:
        return f"{msz.group(1)}x{msz.group(2)}"
    try:
        sc = float(params.get("latent_scale") or 2.0)
    except (TypeError, ValueError):
        sc = 2.0
    if not (1.0 < sc <= 4.0):
        sc = 2.0
    return f"{max(1, round(bw * sc))}x{max(1, round(bh * sc))}"


def latent_note(params: dict[str, Any], actual: tuple[int, int] | None = None) -> str:
    """作品明細用二采摘要(二采未開回空字串):模型 · 模式與後綴 · 實際輸出尺寸。"""
    lu = str(params.get("latent_upscaler") or "").strip()
    if not lu or lu.lower() == "off":
        return ""
    try:
        flags = _latent_flags(params)
        tok = str(flags[1]) if len(flags) > 1 else lu
    except Exception:
        tok = lu
    low = tok.lower()
    i = low.find(".safetensors")
    name, rest = (tok[:i + 12], tok[i + 12:]) if i >= 0 else (tok, "")
    mode = str(params.get("latent_mode") or "split").strip().lower()
    mode_t = {"refine": "Refine 精修", "denoise": "Refine 精修",
              "upscale_only": "純放大直放"}.get(mode, "Split 兩段去噪")
    s = f"潛空間二采 {Path(str(name)).name or name} · {mode_t}"
    if rest:
        s += " · " + rest.lstrip(":")
    if actual:
        s += f" → 實際輸出 {actual[0]}x{actual[1]}"
    return s


def probe_media_size(path: str) -> tuple[int, int] | None:
    """輸出檔實際寬高:圖片走 PIL,影片走 ffprobe(引擎附錄優先);失敗回 None。"""
    p = Path(str(path))
    if not p.is_file():
        return None
    if p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp"):
        try:
            from PIL import Image
            with Image.open(p) as im:
                return int(im.width), int(im.height)
        except Exception:
            return None
    try:
        ff = "ffprobe.exe" if os.name == "nt" else "ffprobe"
        d = resolve_ffmpeg_dir()
        if d and (Path(d) / ff).is_file():
            ff = str(Path(d) / ff)
        out = subprocess.run([ff, "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "stream=width,height", "-of", "csv=p=0", str(p)],
                             capture_output=True, text=True, timeout=20)
        first = (out.stdout or "").strip().splitlines()
        if not first:
            return None
        w, h = first[0].split(",")[:2]
        return int(w), int(h)
    except Exception:
        return None


def _window_flags(params: dict[str, Any], frames: int) -> list[str]:
    """分窗組:--window-frames/overlap/rope/blend。

    單次直出為預設(與原 Studio 一致):window-frames = 全片幀數。
    blend: auto|average|pin[:carry]|warmup[:steps[:carry]];multistep 取樣器只能 pin。
    """
    wm = str(params.get("window_mode") or "auto")
    out: list[str] = []
    if wm == "auto":
        out += ["--window-frames", str(frames)]
    elif wm == "custom":
        wf = int(_num(params.get("window_frames"), int, 0))
        if wf > 0:
            out += ["--window-frames", str(wf)]
        ov = int(_num(params.get("window_overlap"), int, 0))
        if ov > 0:
            out += ["--window-overlap", str(ov)]
    elif wm == "off":
        return []  # 完全不傳,引擎自行決定
    rope = str(params.get("window_rope") or "")
    if rope in ("local", "global"):
        out += ["--window-rope", rope]
    blend = str(params.get("window_blend") or "")
    if blend and blend != "auto":
        out += ["--window-blend", blend]
    return out


def _ref_spec(item: Any) -> str:
    """--ref <path>[:<size>][:w<spec>] 組建;item 可為字串或 dict。"""
    if isinstance(item, str):
        return item.strip()
    if not isinstance(item, dict):
        return ""
    path = str(item.get("path") or "").strip()
    if not path:
        return ""
    spec = path
    size = str(item.get("size") or "").strip()
    if size:
        spec += f":{size}"
    extra = str(item.get("extra") or "").strip()
    if extra:
        spec += extra if extra.startswith(":") else f":{extra}"
    return spec


def _ref_flags(params: dict[str, Any]) -> list[str]:
    out: list[str] = []
    for item in (params.get("ref_items") or []):
        spec = _ref_spec(item)
        if spec:
            out += ["--ref", spec]
    return out


def _audio_flags(params: dict[str, Any], cfg: dict[str, Any], default: str = "generate") -> list[str]:
    """--audio generate|forced|none|<path>[:start-end](修剪為新引擎語法)。"""
    audio_file = str(params.get("audio_file") or "").strip()
    if audio_file:
        return ["--audio", audio_file]
    mode = str(_q(params, "audio_mode", cfg.get("default_audio", default)))
    if mode not in AUDIO_CHOICES:
        mode = default
    return ["--audio", mode]


def _size_flags(params: dict[str, Any], aspect: str, mp: float) -> list[str]:
    """--width/--height(32 倍數,官方)優先;再 --size WxH|Xmp;最後比例×MP 計算。"""
    w = int(_num(params.get("width"), int, 0))
    h = int(_num(params.get("height"), int, 0))
    if w > 0 and h > 0:
        return ["--width", str(w), "--height", str(h)]
    size_override = str(params.get("size") or "").strip()
    if size_override:
        return ["--size", size_override]
    return ["--size", compute_size(aspect, mp)]


def _size_meta(params: dict[str, Any], aspect: str, mp: float) -> str:
    w = int(_num(params.get("width"), int, 0))
    h = int(_num(params.get("height"), int, 0))
    if w > 0 and h > 0:
        return f"{w}x{h}"
    return str(params.get("size") or "").strip() or compute_size(aspect, mp)


def _extra_flags(params: dict[str, Any]) -> list[str]:
    extra = str(params.get("extra_args") or "").strip()
    return shlex.split(extra, posix=False) if extra else []


def _output_flags(params: dict[str, Any], out_path: Any) -> list[str]:
    """-o <file|folder/> + --name <template>(官方 output 區)。"""
    out: list[str] = []
    p = str(out_path or "").strip()
    if p:
        out += ["-o", p if p.endswith(("\\", "/")) else str(out_path)]
    name = str(params.get("name_template") or "").strip()
    if name:
        out += ["--name", name]
    return out


# ---------------------------------------------------------------------------
# 命令組建(回傳 cmd,不含執行)
# ---------------------------------------------------------------------------
def build_video_cmd(params: dict[str, Any], prompt_file: str, neg_file: str,
                    out_path: Path) -> tuple[list[str], dict[str, Any]]:
    """tela render:文生/首尾幀/多參考/分鏡/guides 批次/潛空间 --request 除外。"""
    cfg = get_config()
    exe = str(cfg["engine_path"])
    submode = str(params.get("video_submode") or "standard")
    aspect = str(_q(params, "aspect", cfg.get("default_aspect")))
    mp = _num(_q(params, "megapixels", cfg.get("default_mp")), float, 0.98)
    seconds = _num(_q(params, "seconds", cfg.get("default_seconds")), float, 5.0)
    frames = int(_num(params.get("frames"), int, 0)) or snap_frames(seconds)
    # 註:--extend 的 39+51k 約束在「錨定段」而非 --frames(E2E 實測,見 _common_flags);
    # 音畫鎖定默認自動 :soft 繞開該幀格,續拍輸出時長走普通 17k+5 對齊
    preset = _preset_name(params, cfg)
    preset_active = bool(preset)

    guides_file = str(params.get("guides_file") or "").strip()

    # checkpoint:explicit 或無 preset 時發送;多參考/換臉/掛 RefMod 一律用 ref2va 底座
    if submode in ("multiref", "swap") or params.get("refmods"):
        ckpt = str(_q(params, "checkpoint", cfg.get("ref2va_checkpoint")))
        lora_default = cfg.get("ref2va_lora")
    else:
        ckpt = str(_q(params, "checkpoint", cfg.get("video_checkpoint")))
        lora_default = cfg.get("video_lora")

    cmd = [exe, "render"]
    if preset:
        cmd += ["--preset", preset]
    if not preset_active or params.get("checkpoint_explicit") or params.get("checkpoint"):
        cmd += ["--checkpoint", _safe_name(ckpt)]
    cmd += _lora_flags(params, cfg, preset_active, default=lora_default)
    cmd += _common_flags(params, cfg, preset_active)
    cmd += _size_flags(params, aspect, mp)
    cmd += ["--frames", str(frames)]
    # refs(guides 批次模式不能带 --ref <video>;圖片参考仍可用)
    cmd += _ref_flags(params)
    ff = str(params.get("first_frame") or "").strip()
    lf = str(params.get("last_frame") or "").strip()
    if ff:
        cmd += ["--first-frame", ff]
    if lf:
        cmd += ["--last-frame", lf]
    shots = str(params.get("shots_file") or "").strip()
    if shots:
        cmd += ["--shots", f"@{shots}"]
    if guides_file:
        cmd += ["--guides", guides_file]
    cmd += _refmod_flags(params)
    cmd += _mask_flags(params)
    cmd += _controlnet_flags(params)
    cmd += _latent_flags(params)
    cmd += _audio_flags(params, cfg)
    cmd += _window_flags(params, frames)
    cmd += ["--seed", str(int(_num(params.get("seed", -1), int, -1)))]
    cmd += ["--prompt", f"@{prompt_file}"]
    neg = str(params.get("prompt_neg") or "").strip()
    if neg and neg_file:
        cmd += ["--prompt-neg", f"@{neg_file}"]
    cmd += _extra_flags(params)
    if guides_file:
        # 批次:輸出資料夾 + 命名模板(官方 --guides 語意:每 clip 一個輸出)
        out_dir = str(out_path.parent) if out_path else ""
        cmd += _output_flags(params, Path(out_dir) if out_dir else out_path)
    else:
        cmd += _output_flags(params, out_path)
    meta = {"size": _size_meta(params, aspect, mp), "frames": frames,
            "seconds": round(frames / 24.8, 2), "submode": submode,
            "preset": preset, "guides": bool(guides_file)}
    return cmd, meta


def build_image_cmd(params: dict[str, Any], prompt_file: str, neg_file: str,
                    out_path: Path) -> tuple[list[str], dict[str, Any]]:
    """tela render 靜態圖(H3-Image checkpoint;--frames 1、--audio none)。

    支援 mask/facefix/refmod(官方 13c 靜態 FaceFix、圖生圖編輯)。
    """
    cfg = get_config()
    exe = str(cfg["engine_path"])
    ckpt = str(_q(params, "checkpoint", cfg.get("image_checkpoint")))
    aspect = str(_q(params, "aspect", cfg.get("default_aspect")))
    mp = _num(_q(params, "megapixels", cfg.get("default_img_mp")), float, 4.0)
    preset = _preset_name(params, cfg)
    preset_active = bool(preset)
    cmd = [exe, "render"]
    if preset:
        cmd += ["--preset", preset]
    if not preset_active or params.get("checkpoint_explicit") or params.get("checkpoint"):
        cmd += ["--checkpoint", _safe_name(ckpt)]
    lora_items = params.get("loras")
    lora_explicit = bool(lora_items) or str(params.get("lora") or "").strip() != ""
    cmd += _lora_flags(params, cfg, preset_active and not lora_explicit,
                       default=cfg.get("image_lora") or "")
    p2 = dict(params)
    p2.setdefault("steps", 6)  # 生圖預設 6 步
    p2["steps_explicit"] = True
    cmd += _common_flags(p2, cfg, preset_active)
    cmd += ["--image-vae", str(params.get("image_vae") or "auto")]
    cmd += ["--audio", "none"]
    cmd += _size_flags(params, aspect, mp)
    cmd += ["--frames", "1"]
    cmd += _ref_flags(params)
    cmd += _refmod_flags(params)
    cmd += _mask_flags(params)
    cmd += _controlnet_flags(params)
    cmd += ["--seed", str(int(_num(params.get("seed", -1), int, -1)))]
    cmd += ["--prompt", f"@{prompt_file}"]
    neg = str(params.get("prompt_neg") or "").strip()
    if neg and neg_file:
        cmd += ["--prompt-neg", f"@{neg_file}"]
    cmd += _extra_flags(params)
    cmd += _output_flags(params, out_path)
    return cmd, {"size": _size_meta(params, aspect, mp), "mp": mp, "preset": preset}


def _resolve_remake_ckpt(name: str) -> str:
    """Remake checkpoint 存在性防呆:指定檔不存在時,依 swap/edit 角色在
    models/diffusion_models 找同角色別名檔(17862 _pick_dit 等價),避免整批任務即死。"""
    cfg = get_config()
    md = str(cfg.get("models_dir") or "").strip()
    if not md:
        return name
    dd = Path(md) / "diffusion_models"
    if not dd.is_dir() or (dd / name).is_file():
        return name
    key = re.sub(r"[^a-z0-9]", "", str(name).lower())
    want = "remakeedit" if "edit" in key else "remakeswap"
    try:
        cands = sorted(p.name for p in dd.iterdir()
                       if p.suffix == ".safetensors" and want in re.sub(r"[^a-z0-9]", "", p.name.lower()))
    except OSError:
        return name
    return cands[0] if cands else name


def build_swap_cmd(params: dict[str, Any], prompt_file: str, neg_file: str,
                   out_path: Path) -> tuple[list[str], dict[str, Any]]:
    """Ref2VA 角色替換;variant=swap|edit|remake_swap|remake_edit。

    remake:官方守衛需 [1 guide, >=1 sheet/RefMod, >=5 幀, 明示 --checkpoint];
    ref 順序 [guide, sheets...](官方 viggle-remake 配方);checkpoint 用
    REMAKE_CHECKPOINT_SWAP/EDIT(或 params 覆蓋);edit 預設 knots=viggle_edit6。
    """
    cfg = get_config()
    exe = str(cfg["engine_path"])
    variant = str(params.get("swap_variant") or ("remake" if params.get("remake") else "swap"))
    is_remake = variant.startswith("remake")
    cmd = [exe, "render"]
    # 17862 換人命令一律明示 --models(引擎預設目錄可能不同)
    models_dir = str(cfg.get("tela_models_dir") or cfg.get("models_dir") or "").strip()
    if models_dir:
        cmd += ["--models", models_dir]

    # refmods(sheet 可用 RefMod 取代;官方:visual RefMod 计入参考)
    if is_remake:
        ckpt = str(params.get("checkpoint") or "").strip()
        if not ckpt or params.get("checkpoint_explicit"):
            ckpt = str(params.get("remake_checkpoint") or
                       (REMAKE_CHECKPOINT_EDIT if variant == "remake_edit" else REMAKE_CHECKPOINT_SWAP))
        preset = str(params.get("preset") or "").strip() or "viggle-remake"
        cmd += ["--preset", preset]
        ckpt = _resolve_remake_ckpt(ckpt)  # 缺檔時按角色找別名,避免即死
        cmd += ["--checkpoint", _safe_name(ckpt)]  # remake 必須明示 checkpoint
        # remake:preset 自帶 lora=none;不發 lora(除非明確)
        cmd += _lora_flags(params, cfg, True, default="")
        p = dict(params)
        if not str(_q(p, "knots", "") or "").strip() and variant == "remake_edit":
            from .config import KNOTS_PRESETS as KP
            p["knots"] = KP.get("viggle_edit6", "")
        cmd += _common_flags(p, cfg, True)  # quant/vram/window/crf/preview/keyframe/pins 統一
        # ref 順序:guide 先、sheets/refmods 後(官方 [guide, sheets])
        ref_specs: list[str] = []
        guide = str(params.get("guide_path") or "").strip()
        seconds = _num(_q(params, "seconds", 5.0), float, 5.0)
        frames = int(_num(params.get("frames"), int, 0)) or snap_frames(seconds)
        guide, frames, frames_note = _fit_guide(guide, frames)  # 原片太短:優先凍尾補齊,不可行才縮幀
        if guide:
            gmp = str(params.get("guide_mp") or "").strip()
            ref_specs.append(f"{guide}:{gmp}" if gmp else guide)
        sheet = str(params.get("sheet_path") or "").strip()
        if sheet:
            sheet_mp = str(params.get("sheet_mp") or "").strip()
            ref_specs.append(f"{sheet}:{sheet_mp}" if sheet_mp else sheet)
        for item in (params.get("ref_items") or []):
            spec = _ref_spec(item)
            if spec:
                ref_specs.append(spec)
        for s in ref_specs:
            cmd += ["--ref", s]
        cmd += _refmod_flags(params)
        size = str(params.get("size") or "").strip()
        if not size:
            # 畫幅/解析度(17862 換人面板):兩者都明示才覆蓋,否則跟隨 guide
            asp = str(params.get("aspect") or "").strip()
            mpv = float(_num(params.get("megapixels"), float, 0) or 0)
            if asp and asp != "auto" and mpv > 0:
                size = compute_size(asp, mpv)
        if size:
            cmd += ["--size", size]
        cmd += ["--frames", str(frames)]
        # remake 預設 audio=forced(沿用 guide 音軌);使用者 audio_mode/audio_file 覆蓋
        am = str(params.get("audio_mode") or "").strip()
        cmd += _audio_flags({**params, "audio_mode": am or "forced"}, cfg)
        cmd += _window_flags(params, frames)
        cmd += ["--seed", str(int(_num(params.get("seed", -1), int, -1)))]
        cmd += ["--prompt", f"@{prompt_file}"]
        neg = str(params.get("prompt_neg") or "").strip()
        if neg and neg_file:
            cmd += ["--prompt-neg", f"@{neg_file}"]
        cmd += _extra_flags(params)
        cmd += _output_flags(params, out_path)
        meta = {"size": size or "(auto from guide)", "frames": frames,
                "seconds": round(frames / 24.8, 2), "remake": True, "variant": variant,
                "preset": preset}
        if frames_note:
            meta["frames_note"] = frames_note
        return cmd, meta

    # 一般 swap(Ref2VA):checkpoint + lora 預設 ref2va
    ckpt = str(_q(params, "checkpoint", cfg.get("ref2va_checkpoint")))
    cmd += ["--checkpoint", _safe_name(ckpt)]
    cmd += _lora_flags(params, cfg, False, default=cfg.get("ref2va_lora") or "")
    cmd += _common_flags(params, cfg, False)
    ref_specs = []
    sheet = str(params.get("sheet_path") or "").strip()
    extras = params.get("ref_items") or []
    if sheet:
        # 17862 官方上限:角色圖 0.92mp(有附加參考圖時 0.6mp),避免全解析度稀釋替換訊號
        sheet_mp = str(params.get("sheet_mp") or "").strip() or ("0.6mp" if extras else "0.92mp")
        ref_specs.append(f"{sheet}:{sheet_mp}")
    guide = str(params.get("guide_path") or "").strip()
    seconds = _num(_q(params, "seconds", 5.0), float, 5.0)
    frames = int(_num(params.get("frames"), int, 0)) or snap_frames(seconds)
    guide, frames, frames_note = _fit_guide(guide, frames)  # 同 remake:優先凍尾補齊
    if guide:
        ref_specs.append(guide)
    for item in extras:
        if isinstance(item, str):
            item = {"path": item}
        if isinstance(item, dict) and not str(item.get("size") or "").strip():
            item = {**item, "size": "0.5mp"}  # 17862:附加參考圖一律 0.5mp
        spec = _ref_spec(item)
        if spec:
            ref_specs.append(spec)
    for s in ref_specs:
        cmd += ["--ref", s]
    size_override = str(params.get("size") or "").strip()
    if not size_override:
        asp = str(params.get("aspect") or "").strip()
        mpv = float(_num(params.get("megapixels"), float, 0) or 0)
        if asp and asp != "auto" and mpv > 0:
            size_override = compute_size(asp, mpv)
    if size_override:
        cmd += ["--size", size_override]
    cmd += ["--frames", str(frames)]
    cmd += _refmod_flags(params)
    cmd += _mask_flags(params)
    cmd += _controlnet_flags(params)
    audio_file = str(params.get("audio_file") or "").strip()
    audio_mode = str(_q(params, "audio_mode", "forced"))
    cmd += ["--audio", audio_file or (audio_mode if audio_mode in AUDIO_CHOICES else "forced")]
    cmd += _window_flags(params, frames)
    cmd += ["--seed", str(int(_num(params.get("seed", -1), int, -1)))]
    cmd += ["--prompt", f"@{prompt_file}"]
    neg = str(params.get("prompt_neg") or "").strip()
    if neg and neg_file:
        cmd += ["--prompt-neg", f"@{neg_file}"]
    cmd += _extra_flags(params)
    cmd += _output_flags(params, out_path)
    meta = {"size": size_override or "(auto from guide)", "frames": frames,
            "seconds": round(frames / 24.8, 2), "remake": False, "variant": variant}
    if frames_note:
        meta["frames_note"] = frames_note
    return cmd, meta


def build_upscale_cmd(params: dict[str, Any], out_path: Path) -> tuple[list[str], dict[str, Any]]:
    """tela render -i <input> --upscaler <spec> -o <out>(官方 10d;新引擎功能)。

    spec:relayvsr[-x2|-x4]|seedvr2[-7b]|檔案路徑,可加修飾:
    :x<scale>、:vae=<path>、:quant=auto|int8|bf16、:seed=<n>、:detail=<0..1>
    -i/--input 為 --ref 别名;保留原始 FPS 與音軌。
    """
    cfg = get_config()
    exe = str(cfg["engine_path"])
    inp = str(params.get("input_path") or "").strip()
    ups = str(params.get("upscaler") or "relayvsr").strip()
    mods = str(params.get("upscaler_mods") or "").strip()
    spec = f"{ups}:{mods}" if mods else ups
    dev = int(_num(cfg.get("gpu_device"), int, 0))
    cmd = [exe, "render", "-i", inp, "--upscaler", spec]
    if dev > 0:
        cmd += ["--device", str(dev)]
    vram = str(params.get("vram_budget") or "").strip()
    if vram and vram != "auto":
        cmd += ["--vram-budget", vram]
    cmd += _extra_flags(params)
    cmd += ["-o", str(out_path)]
    return cmd, {"input": inp, "upscaler": spec, "note": "新引擎功能(v0.5.18 無 --upscaler)"}


def build_request_cmd(params: dict[str, Any], out_path: Path) -> tuple[list[str], dict[str, Any]]:
    """tela render --request request.safetensors -o latent.safetensors [--quant ...] [--key value ...]

    官方潜空间(latent)模式:直接吃预编码 request 档。
    """
    cfg = get_config()
    exe = str(cfg["engine_path"])
    req = str(params.get("request_file") or "").strip()
    cmd = [exe, "render", "--request", req]
    dev = int(_num(cfg.get("gpu_device"), int, 0))
    if dev > 0:
        cmd += ["--device", str(dev)]
    cmd += _quant_flags(params, cfg)
    cmd += _extra_flags(params)  # --key value ... 配對
    cmd += ["-o", str(out_path)]
    return cmd, {"request": req, "output": str(out_path), "mode": "latent"}


def build_refmod_cmd(params: dict[str, Any], out_name: str) -> list[str]:
    """tela refmod --ref <path>[:<size>] ... -o <name|path> [build flags](官方 refmod.md)。"""
    cfg = get_config()
    exe = str(cfg["engine_path"])
    cmd = [exe, "refmod"]
    for item in (params.get("ref_items") or []):
        if isinstance(item, dict) and item.get("path"):
            spec = str(item["path"])
            size = str(item.get("size") or "").strip()
            if size:
                spec += f":{size}"
            cmd += ["--ref", spec]
    models_dir = cfg.get("tela_models_dir") or cfg.get("models_dir") or ""
    if models_dir:
        cmd += ["--models", models_dir]
    dev = int(_num(cfg.get("gpu_device"), int, 0))
    if dev > 0:
        cmd += ["--device", str(dev)]
    cmd += ["-o", _safe_name(out_name)]
    if params.get("label"):
        cmd += ["--name", str(params["label"])]
    if params.get("mask_path"):
        cmd += ["--mask", str(params["mask_path"])]
    if params.get("concept"):
        cmd += ["--concept", str(params["concept"])]
    if params.get("description"):
        cmd += ["--description", str(params["description"])]
    ret = _q(params, "retention")
    if ret not in (None, ""):
        cmd += ["--retention", str(ret)]
    dt = str(_q(params, "dtype", "") or "")
    if dt in ("f32", "f16", "bf16"):
        cmd += ["--dtype", dt]
    ms = _q(params, "max_seconds")
    if ms not in (None, ""):
        cmd += ["--max-seconds", str(_num(ms, float, 0))]
    fr = _q(params, "frames")
    if fr not in (None, ""):
        cmd += ["--frames", str(int(_num(fr, int, 0)))]
    sz = str(_q(params, "size", "") or "").strip()
    if sz:
        cmd += ["--size", sz]
    return cmd


def build_quantize_cmd(params: dict[str, Any], out_name: str) -> list[str]:
    """tela quantize --in <ckpt> -o <out> [--format int4|nvfp4] [--act-scales]
    [--hessians <dir>] [--hadamard none|16] [--lora ...] [--models] [--device]。"""
    cfg = get_config()
    exe = str(cfg["engine_path"])
    models_dir = Path(cfg.get("models_dir") or cfg.get("tela_models_dir") or "")
    inp = str(params.get("input_path") or "").strip()
    if not inp:
        inp = str(models_dir / "diffusion_models" / _safe_name(str(params.get("checkpoint") or "")))
    outp = str(params.get("output_path") or "").strip()
    if not outp:
        outp = str(models_dir / "diffusion_models" / _safe_name(out_name))
    cmd = [exe, "quantize", "--in", inp, "-o", outp,
           "--format", str(params.get("format") or "int4")]
    if models_dir:
        cmd += ["--models", str(models_dir)]
    dev = int(_num(cfg.get("gpu_device"), int, 0))
    if dev > 0:
        cmd += ["--device", str(dev)]
    act = str(params.get("act_scales") or "").strip()
    if act:
        cmd += ["--act-scales", act]
    hes = str(params.get("hessians") or "").strip()
    if hes:
        cmd += ["--hessians", hes]
    had = str(params.get("hadamard") or "")
    if had in ("none", "16"):
        cmd += ["--hadamard", had]
    for lora in (params.get("lora_bake") or []):
        if str(lora).strip():
            cmd += ["--lora", str(lora).strip()]
    return cmd


def build_serve_cmd(params: dict[str, Any]) -> tuple[list[str], dict[str, Any]]:
    """tela serve [--models] [--checkpoint|--preset] [--port|--listen] [--crf]
    [--pix-fmt] [--key value ...](官方 serve 區)。

    v0.5.18 無 --api-key 旗標 → API key 走 TELA_API_KEY 環境變數(meta["env"])。
    """
    cfg = get_config()
    exe = str(cfg["engine_path"])
    cmd = [exe, "serve"]
    models_dir = cfg.get("tela_models_dir") or cfg.get("models_dir") or ""
    if models_dir:
        cmd += ["--models", models_dir]
    ckpt = str(params.get("checkpoint") or cfg.get("serve_checkpoint") or "").strip()
    preset = str(params.get("preset") or cfg.get("serve_preset") or "").strip()
    if preset:
        cmd += ["--preset", preset]
    elif ckpt:
        cmd += ["--checkpoint", ckpt]
    listen = str(params.get("listen") or "").strip()
    port = int(_num(params.get("port", cfg.get("serve_port", 8765)), int, 0))
    if listen:
        if ":" not in listen and port > 0:
            listen = f"{listen}:{port}"
        cmd += ["--listen", listen]
    elif port > 0:
        host = str(params.get("host") or cfg.get("serve_listen") or "127.0.0.1").strip()
        cmd += ["--listen", f"{host}:{port}"]
    crf = _q(params, "crf", cfg.get("serve_crf", 16))
    if crf not in (None, ""):
        cmd += ["--crf", str(int(_num(crf, int, 16)))]
    pf = str(params.get("pix_fmt") or cfg.get("serve_pix_fmt") or "").strip()
    if pf in ("yuv420p", "yuv444p"):
        cmd += ["--pix-fmt", pf]
    extra = str(params.get("extra_args") or "").strip()
    if extra:
        cmd.extend(shlex.split(extra, posix=False))
    env: dict[str, str] = {}
    api_key = str(params.get("api_key") or cfg.get("serve_api_key") or "").strip()
    if api_key:
        env["TELA_API_KEY"] = api_key
    url = f"http://{(listen.split(':')[0] if listen else '127.0.0.1')}:{port}"
    meta: dict[str, Any] = {"cmd_display": display_cmd(cmd), "url": url,
                            "env": env, "api_key": bool(api_key)}
    return cmd, meta


def display_cmd(cmd: list[str]) -> str:
    return " ".join(f'"{c}"' if (" " in c or not c) else c for c in cmd)


# ---------------------------------------------------------------------------
# 模型掃描
# ---------------------------------------------------------------------------
def scan_models() -> dict[str, Any]:
    cfg = get_config()
    roots = [Path(p) for p in (cfg.get("tela_models_dir"), cfg.get("models_dir")) if p]
    result: dict[str, Any] = {"models_dir": str(roots[0]) if roots else "", "roots": [str(r) for r in roots],
                              "exists": any(r.is_dir() for r in roots),
                              "checkpoints": [], "loras": [], "text_encoders": [],
                              "dwd_adapters": [], "controlnets": [],
                              "vaes": [], "refmods": [], "presets": [], "act_scales": [],
                              "plato_keys": [], "missing": []}
    if not any(r.is_dir() for r in roots):
        return result

    seen_names: set[str] = set()

    def listdir_sub(root: Path, sub: str, pattern: str) -> list[dict[str, Any]]:
        d = root / sub
        items = []
        if d.is_dir():
            for f in sorted(d.iterdir()):
                if f.is_file() and re.search(pattern, f.name, re.I) and f.name not in seen_names:
                    seen_names.add(f.name)
                    items.append({"name": f.name, "gb": round(f.stat().st_size / 1e9, 2),
                                  "mb": round(f.stat().st_size / 1e6, 2), "root": str(root)})
        return items

    h3_ckpt = r"(minimax[-_]?h3|h3|singularity|fasth3|viggle|fl2va|ref2va|anyflow).*\.safetensors$"
    for root in roots:
        result["checkpoints"] += listdir_sub(root, "diffusion_models", h3_ckpt)
        # DWD/pi-H3 介面卡先掃(從 loras/ 取,避免被 loras 模式先去重)
        result["dwd_adapters"] += listdir_sub(root, "loras", r"(dwd|pi_h3.*adapter).*\.safetensors$")
        result["loras"] += listdir_sub(root, "loras",
                                       r"(minimax[-_]?h3|h3|pika|anyflow|viggle|fl2v|ref2v|lightx2v|codecopsd|taomate|realism|dwd).*\.safetensors$")
        result["text_encoders"] += listdir_sub(root, "text_encoders", r"(qwen3vl|h3|plato).*\.safetensors$")
        result["vaes"] += listdir_sub(root, "vae", r"(minimax|h3|ostris|seedvr).*\.safetensors$")
        # ControlNet-Union 分支權重(引擎在 model_patches/ 以 bare name 解析;Comfy-Org *_pruned_*)
        result["controlnets"] += listdir_sub(root, "model_patches", r"(controlnet|control).*\.safetensors$")
        refmod_dir = root / "refmods"
        if refmod_dir.is_dir():
            for f in sorted(refmod_dir.iterdir()):
                if f.suffix.lower() in (".safetensors", ".safs") and f.name not in seen_names:
                    seen_names.add(f.name)
                    result["refmods"].append({"name": f.stem, "file": f.name,
                                              "gb": round(f.stat().st_size / 1e9, 2),
                                              "mb": round(f.stat().st_size / 1e6, 2)})
    # preset 目錄(引擎 + 模型根)
    result["presets"] = presets_list()
    # quantize --act-scales 候選(引擎 assets/ 自帶 h3-act-scales)
    exe = engine_exe()
    if exe:
        act_dir = exe.parent.parent / "assets"
        if act_dir.is_dir():
            for f in sorted(act_dir.glob("*act-scales*.safetensors")):
                result["act_scales"].append({"name": f.name, "file": str(f),
                                             "gb": round(f.stat().st_size / 1e9, 2)})
            for f in sorted(act_dir.glob("*plato*.safetensors")):
                result["plato_keys"].append({"name": f.name, "file": str(f)})
    # 缺漏檢查(設定引用但不存在的檔案)
    for key in ("video_checkpoint", "ref2va_checkpoint", "image_checkpoint"):
        if cfg.get(key):
            if not any((r / "diffusion_models" / cfg[key]).is_file() for r in roots):
                result["missing"].append(f"{key}: {cfg[key]}")
    for key in ("video_lora", "ref2va_lora"):
        if cfg.get(key):
            if not any((r / "loras" / cfg[key]).is_file() for r in roots):
                result["missing"].append(f"{key}: {cfg[key]}")
    for key in ("remake_checkpoint", "remake_checkpoint_edit"):
        if cfg.get(key):
            if not any((r / "diffusion_models" / cfg[key]).is_file() for r in roots):
                result["missing"].append(f"{key}(Viggle Remake): {cfg[key]}")
    if not result["text_encoders"]:
        result["missing"].append("text encoder: qwen3vl (H3)")
    if not result["vaes"]:
        result["missing"].append("vae: minimax h3 video/audio vae")
    return result


# ---------------------------------------------------------------------------
# 模型完整性檢查(確保所有功能可用)
# ---------------------------------------------------------------------------
def check_feature_requirements() -> dict[str, Any]:
    """檢查所有功能所需的模型是否齊全,回傳每個功能的可用性報告。"""
    cfg = get_config()
    roots = [Path(p) for p in (cfg.get("tela_models_dir"), cfg.get("models_dir")) if p]

    # 掃描所有模型
    scan = scan_models()
    if not scan["exists"]:
        return {"error": "模型目錄不存在", "roots": [str(r) for r in roots]}

    # 建立快速查詢集合
    ckpt_names = {c["name"].lower() for c in scan["checkpoints"]}
    lora_names = {l["name"].lower() for l in scan["loras"]}
    vae_names = {v["name"].lower() for v in scan["vaes"]}
    enc_names = {e["name"].lower() for e in scan["text_encoders"]}
    refmod_names = {r["name"] for r in scan["refmods"]}
    preset_names = {p["name"] for p in scan["presets"]}

    features = {}

    # 1. 文生視頻(T2V)— FL2VA INT8 或 INT4
    fl2va = any("fl2va" in n for n in ckpt_names)
    features["text_to_video"] = {
        "name": "文生視頻(T2V)",
        "required": ["FL2VA checkpoint (INT8/INT4/NVFP4)", "Video VAE", "Text encoder"],
        "available": fl2va and len(scan["vaes"]) > 0 and len(scan["text_encoders"]) > 0,
        "details": {
            "fl2va_checkpoint": fl2va,
            "video_vae": len(scan["vaes"]) > 0,
            "text_encoder": len(scan["text_encoders"]) > 0,
        }
    }

    # 2. 首尾幀(FL2VA)— 需要 FL2VA checkpoint
    features["first_last_frame"] = {
        "name": "首尾幀生成",
        "required": ["FL2VA checkpoint"],
        "available": fl2va,
        "details": {"fl2va_checkpoint": fl2va}
    }

    # 3. 多參考(Ref2VA)— 需要 Ref2VA checkpoint
    ref2va = any("ref2va" in n for n in ckpt_names)
    features["multiref"] = {
        "name": "多參考生成(Ref2VA)",
        "required": ["Ref2VA checkpoint"],
        "available": ref2va,
        "details": {"ref2va_checkpoint": ref2va}
    }

    # 4. 靜態圖(H3-Image)— 需要 Image checkpoint + Image VAE
    img_ckpt = any("image" in n and ("h3" in n or "minimax" in n) for n in ckpt_names)
    ostris_vae = any("ostris" in n for n in vae_names)
    official_img_vae = any("image" in n for n in vae_names)
    features["image"] = {
        "name": "靜態圖(H3-Image)",
        "required": ["Image checkpoint", "Image VAE (Ostris 或官方)"],
        "available": img_ckpt and (ostris_vae or official_img_vae),
        "details": {
            "image_checkpoint": img_ckpt,
            "ostris_vae": ostris_vae,
            "official_image_vae": official_img_vae,
        }
    }

    # 5. 角色替換(Ref2VA 經典)— 需要 Ref2VA + 參考圖
    features["swap_classic"] = {
        "name": "角色替換(Ref2VA 經典)",
        "required": ["Ref2VA checkpoint", "設定圖", "動作參考影片"],
        "available": ref2va,
        "details": {"ref2va_checkpoint": ref2va, "note": "需要上傳參考圖和影片"}
    }

    # 5b. 圖片換人(多模型)— 需要 Image/Ref2VA 底座 + Image VAE
    models_catalog = []
    try:
        from . import imgswap as _imgswap
        models_catalog = _imgswap.catalog()
    except Exception:
        models_catalog = []
    features["imgswap"] = {
        "name": "圖片換人(多模型)",
        "required": ["Image / Ref2VA checkpoint", "Image VAE (Ostris 或官方)"],
        "available": bool(img_ckpt or ref2va) and (ostris_vae or official_img_vae),
        "details": {"models": [m.get("id") for m in models_catalog],
                    "checkpoints_ok": sum(1 for m in models_catalog if m.get("checkpoint_ok")),
                    "models_total": len(models_catalog)}
    }

    # 6. Viggle Remake — 需要 Remake checkpoint + preset
    viggle_swap = any("viggle" in n and "remake" in n and "swap" in n for n in ckpt_names)
    viggle_edit = any("viggle" in n and "remake" in n and "edit" in n for n in ckpt_names)
    viggle_preset = "viggle-remake" in preset_names
    features["viggle_remake"] = {
        "name": "Viggle Remake",
        "required": ["Viggle Remake Swap checkpoint", "Viggle Remake Edit checkpoint", "viggle-remake preset"],
        "available": viggle_swap and viggle_edit and viggle_preset,
        "details": {
            "swap_checkpoint": viggle_swap,
            "edit_checkpoint": viggle_edit,
            "preset": viggle_preset,
        }
    }

    # 7. AnyFlow2 presets — 需要 AnyFlow2 LoRA
    anyflow2_ref = any("anyflow" in n and "ref2va" in n for n in lora_names)
    anyflow2_t2v = any("anyflow" in n and "t2va" in n for n in lora_names)
    anyflow2_ref_preset = "anyflow2-ref2va" in preset_names
    anyflow2_t2v_preset = "anyflow2-t2va" in preset_names
    features["anyflow2"] = {
        "name": "AnyFlow2 4步加速",
        "required": ["AnyFlow2 Ref2VA LoRA", "AnyFlow2 T2VA LoRA", "presets"],
        "available": anyflow2_ref and anyflow2_t2v and anyflow2_ref_preset and anyflow2_t2v_preset,
        "details": {
            "ref2va_lora": anyflow2_ref,
            "t2va_lora": anyflow2_t2v,
            "ref2va_preset": anyflow2_ref_preset,
            "t2va_preset": anyflow2_t2v_preset,
        }
    }

    # 8. RefMod 編譯 — 需要至少一個 RefMod(或使用現有 RefMod)
    features["refmod"] = {
        "name": "RefMod 編譯",
        "required": ["tela refmod 子命令", "至少一個參考檔"],
        "available": True,  # refmod 子命令永遠可用,只需上傳參考
        "details": {"refmods_available": len(refmod_names), "note": "需要上傳參考圖/影片/音訊"}
    }

    # 9. 量化 — 需要來源 checkpoint + act-scales(可選)
    features["quantize"] = {
        "name": "Checkpoint 量化",
        "required": ["來源 checkpoint", "act-scales(可選,引擎 assets/ 自帶)"],
        "available": len(scan["checkpoints"]) > 0,
        "details": {
            "checkpoints_available": len(scan["checkpoints"]),
            "act_scales_available": len(scan.get("act_scales", [])),
        }
    }

    # 10. 放大(RelayVSR/SeedVR2)— 需要新引擎(v0.5.18 無)
    features["upscale"] = {
        "name": "RelayVSR/SeedVR2 放大",
        "required": ["較新引擎(非 v0.5.18)"],
        "available": False,  # v0.5.18 不支援
        "details": {"note": "⚠ 新引擎功能,v0.5.18 無 --upscaler", "engine_version": "0.5.18"}
    }

    # 11. 潜空间 Request — 需要新引擎
    features["request"] = {
        "name": "潜空间 Request 模式",
        "required": ["較新引擎(非 v0.5.18)", "request.safetensors 檔案"],
        "available": False,  # v0.5.18 不支援
        "details": {"note": "⚠ 新引擎功能,v0.5.18 無 --request", "engine_version": "0.5.18"}
    }

    # 12. Tela Serve — 需要 checkpoint 或 preset
    features["serve"] = {
        "name": "Tela Serve 常駐伺服器",
        "required": ["checkpoint 或 preset"],
        "available": len(scan["checkpoints"]) > 0 or len(preset_names) > 0,
        "details": {
            "checkpoints_available": len(scan["checkpoints"]),
            "presets_available": len(preset_names),
        }
    }

    # 13. 分鏡(--shots)— 需要 FL2VA + storyboard.json
    features["storyboard"] = {
        "name": "分鏡模式(--shots)",
        "required": ["FL2VA checkpoint", "storyboard.json 檔案"],
        "available": fl2va,
        "details": {"fl2va_checkpoint": fl2va, "note": "需要準備 storyboard.json"}
    }

    # 14. 批次(--guides)— 需要 FL2VA + guides.txt
    features["guides_batch"] = {
        "name": "批次模式(--guides)",
        "required": ["FL2VA checkpoint", "guides.txt 檔案"],
        "available": fl2va,
        "details": {"fl2va_checkpoint": fl2va, "note": "需要準備 guides.txt"}
    }

    # 統計
    total = len(features)
    available = sum(1 for f in features.values() if f["available"])

    return {
        "total_features": total,
        "available_features": available,
        "unavailable_features": total - available,
        "coverage_percent": round(available * 100 / total, 1),
        "features": features,
        "models_summary": {
            "checkpoints": len(scan["checkpoints"]),
            "loras": len(scan["loras"]),
            "vaes": len(scan["vaes"]),
            "text_encoders": len(scan["text_encoders"]),
            "refmods": len(scan["refmods"]),
            "presets": len(scan["presets"]),
        },
        "missing": scan.get("missing", []),
    }


# ---------------------------------------------------------------------------
# 媒體探測(stdlib + ffprobe)
# ---------------------------------------------------------------------------
def probe_image(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as fh:
            head = fh.read(64)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", head[16:24])
                return {"w": int(w), "h": int(h)}
            if head[:3] == b"\xff\xd8\xff":
                fh.seek(2)
                while True:
                    marker = fh.read(2)
                    if len(marker) < 2 or marker[0] != 0xFF:
                        break
                    m = marker[1]
                    if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7:
                        continue
                    size_bytes = fh.read(2)
                    if len(size_bytes) < 2:
                        break
                    seglen = struct.unpack(">H", size_bytes)[0]
                    if 0xC0 <= m <= 0xCF and m not in (0xC4, 0xC8, 0xCC):
                        seg = fh.read(17)
                        if len(seg) >= 5:
                            h, w = struct.unpack(">HH", seg[3:7])
                            return {"w": int(w), "h": int(h)}
                        break
                    fh.seek(seglen - 2, 1)
            if head[:6] in (b"GIF87a", b"GIF89a"):
                w, h = struct.unpack("<HH", head[6:10])
                return {"w": int(w), "h": int(h)}
            if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                if head[12:16] == b"VP8X" and len(head) >= 30:
                    w = int.from_bytes(head[24:27], "little") + 1
                    h = int.from_bytes(head[27:30], "little") + 1
                    return {"w": w, "h": h}
        return {}
    except Exception:
        return {}


def probe_media(path: Path) -> dict[str, Any]:
    """image/video/audio 探測(ffprobe;無 Pillow 依賴)。"""
    ext = path.suffix.lower()
    if ext in IMAGE_EXTS:
        info = probe_image(path)
        if info:
            return {"kind": "image", **info}
    if ext in AUDIO_EXTS:
        try:
            out = subprocess.run(["ffprobe", "-v", "error",
                                  "-show_entries", "format=duration",
                                  "-of", "json", str(path)], capture_output=True, timeout=30)
            j = json.loads((out.stdout or b"").decode("utf-8", "replace") or "{}")
            dur = float((j.get("format") or {}).get("duration") or 0)
            return {"kind": "audio", "duration": round(dur, 2)}
        except Exception:
            return {"kind": "audio"}
    try:
        out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0",
                              "-show_entries", "stream=width,height:format=duration",
                              "-of", "json", str(path)], capture_output=True, timeout=30)
        j = json.loads((out.stdout or b"").decode("utf-8", "replace") or "{}")
        st = (j.get("streams") or [{}])[0]
        w, h = int(st.get("width") or 0), int(st.get("h") or st.get("height") or 0)
        dur = float((j.get("format") or {}).get("duration") or 0)
        if w and h:
            return {"kind": "video" if ext not in (".png",) else "image",
                    "w": w, "h": h, "aspect": round(w / h, 3), "duration": round(dur, 2)}
    except Exception:
        pass
    return {}


def aspect_from_dims(w: int, h: int) -> str:
    if not w or not h:
        return "16:9"
    r = w / h
    best, bestd = "16:9", 9e9
    for name, val in ASPECTS.items():
        d = abs(r - val)
        if d < bestd:
            best, bestd = name, d
    return best


# ---------------------------------------------------------------------------
# 參數驗證(官方不相容矩陣 → 中文警告;不阻擋,僅預覽顯示)
# ---------------------------------------------------------------------------
# 需 sm_120+(RTX 50 系)的量化值(Studio extra_quant_nvfp4_gpu 同集;
# text=nvfp4 例外:引擎 v0.5.11+ 起 Ampere sm_86+ 可用)
_NVFP4_ARCH_VALUES = {"dit=nvfp4", "dit=nvfp4a8", "attn=fp4", "attn-dense=fp4",
                      "attn-sparse=fp4", "text=nvfp4", "text=nvfp4a8"}


def _quant_arch_warnings(qvals: list[tuple[str, str]], cc: int) -> list[str]:
    """量化值 × GPU 架構硬守衛(等價 Studio _audit_extra_cli_args L0,防載入模型後才崩)。
    qvals = [(來源說明, "<part>=<type>")];cc=0(讀不到)時跳過架構類守衛,:tile 仍查。"""
    w: list[str] = []
    for src, raw in qvals:
        v = str(raw or "").strip().lower()
        part, _, typ = v.partition("=")
        if not typ or part not in ("dit", "attn", "attn-dense", "attn-sparse",
                                   "vae-video-enc", "vae-video-dec", "text"):
            continue
        if part == "vae-video-dec" and typ in ("int8:tile", "int4:tile"):
            w.append(f"--quant {v}({src}): :tile 變體引擎 v0.4.16+ 已移除(現為無縫羽化解碼),傳入會報錯")
        if cc <= 0:
            continue
        if part.startswith("attn") and typ == "fp8" and cc < 89:
            w.append(f"--quant {v}({src}): FP8 注意力需 sm_89+(RTX 40 系),本機 sm_{cc},引擎會崩潰")
        if v in ("dit=w4a4", "vae-video-dec=int4") and cc >= 90:
            w.append(f"--quant {v}({src}): sm_90+ 硬體已移除此路徑,會直接崩潰(請改用 w4a8 / int8)")
        if v in _NVFP4_ARCH_VALUES and cc < 120:
            if not (v == "text=nvfp4" and cc >= 86 and _engine_at_least((0, 5, 11))):
                w.append(f"--quant {v}({src}): NVFP4/FP4 僅支援 sm_120+(RTX 50 系),本機 sm_{cc},會直接崩潰")
    return w


def validate_params(kind: str, params: dict[str, Any]) -> list[str]:
    """回傳警告清單(官方 Incompatible Flags Matrix + 新引擎功能提示)。"""
    cfg = get_config()
    w: list[str] = []
    p = params if isinstance(params, dict) else {}

    def ref_videos() -> list[str]:
        out = []
        for it in (p.get("ref_items") or []):
            path = it.get("path") if isinstance(it, dict) else str(it)
            if path and _is_video(str(path)):
                out.append(str(path))
        return out

    def audio_refs() -> list[str]:
        out = []
        for it in (p.get("ref_items") or []):
            path = it.get("path") if isinstance(it, dict) else str(it)
            if path and _is_audio(str(path)):
                out.append(str(path))
        return out

    sampler = str(p.get("sampler") or "auto")
    cfg_val = _num(_q(p, "cfg", None), float, -1) if _q(p, "cfg", None) not in (None, "") else -1
    wm = str(p.get("window_mode") or "auto")
    # 「真分窗」的嚴謹判定:custom 且 0<window_frames<全片幀數,或 off(引擎自行分窗)。
    # window-frames == 全片幀數(auto 模式)= 單次直出,不觸發分窗守衛。
    _frames = int(_num(p.get("frames"), int, 0)) or snap_frames(_num(_q(p, "seconds", 5.0), float, 5.0))
    _wf = int(_num(p.get("window_frames"), int, 0))
    windowed = (wm == "off") or (wm == "custom" and 0 < _wf < _frames)
    single_pass = (wm == "auto") or (wm == "custom" and _wf >= _frames)
    blend = str(p.get("window_blend") or "")
    dwd = str(p.get("dwd_adapter") or "").strip()
    ckpt = str(p.get("checkpoint") or "").lower()

    # multistep + blend average/warmup 不相容(無論是否分窗,只要有 blend 就警告)
    if sampler in MULTISTEP_SAMPLERS and blend.startswith(("average", "warmup")):
        w.append(f"multistep 取樣器({sampler})+ window-blend {blend}:重疊平均會破壞求解器歷史,請改用 pin 或 0-history 取樣器(lcm/euler/piflow/euler_ancestral)")

    # --- 硬守衛(引擎 fail-fast) ---
    if p.get("facefix") and not (str(p.get("canvas_path") or "").strip() and str(p.get("mask_path") or "").strip()):
        w.append("--facefix 需要 --canvas + --mask(裁剪重繪);且不可與 --remake/首尾幀/--pins 併用")
    if p.get("facefix") and (p.get("remake") or str(p.get("swap_variant") or "").startswith("remake")):
        w.append("--facefix 與 --remake 不相容")
    if p.get("canvas_path") and not str(p.get("mask_path") or "").strip() and str(p.get("denoise") or "") != "":
        w.append("--denoise 需要 --canvas(已有)與 --mask 才有編輯範圍")
    if dwd and cfg_val > 1.0:
        w.append("--dwd-adapter 需要 --cfg 1.0(pi-H3 DWD 解碼蒸馏最終步)")
    if dwd and windowed:
        w.append("--dwd-adapter 與分窗不相容(需單次直出;window_mode=off 或 window-frames≥全片)")
    if windowed and cfg_val > 1.0:
        w.append("分窗渲染 + cfg>1.0 會被引擎拒絕:分窗時請用 --cfg 1.0 或單次直出")
    ku = _num(_q(p, "keyframe_until", None), float, 0) if _q(p, "keyframe_until", None) not in (None, "") else 0
    if windowed and ku > 0 and not single_pass:
        w.append("分窗 + --keyframe-until>0(有效關鍵幀)會被拒絕:分窗時請用 0 或單次直出")
    rt = str(p.get("ref_tokens") or "")
    if rt.startswith("codec"):
        lora_names = " ".join(str(i.get("path", "")) for i in (p.get("loras") or []) if isinstance(i, dict)).lower()
        lora_names += " " + str(p.get("lora") or "").lower()
        if "codecopsd" not in lora_names:
            w.append("--ref-tokens codec 需要 CodecOPSD :ref LoRA")
    vids = ref_videos()
    if len(vids) >= 2 and (rt.startswith("pcrg") or str(p.get("ref_mask") or "").strip()):
        w.append("多影片(>=2 --ref <video>)+ ref-tokens pcrg 或 ref-mask 會被拒絕:請用 full 或 codec(需 CodecOPSD LoRA)")
    if windowed and (rt.startswith("codec") or rt.startswith("pcrg") or str(p.get("ref_mask") or "").strip()):
        w.append("分窗 + 引导影片時 ref-tokens codec/pcrg 或 ref-mask 會被拒絕:分窗引导渲染請用 --ref-tokens full")
    if p.get("guides_file") and vids:
        w.append("--guides 批次模式不能與 --ref <video> 併用(每條 guide 一個輸出)")

    # --- remake 守衛 ---
    variant = str(p.get("swap_variant") or ("remake" if p.get("remake") else ""))
    if variant.startswith("remake"):
        guide = str(p.get("guide_path") or "").strip()
        sheet = str(p.get("sheet_path") or "").strip()
        refmods = p.get("refmods") or []
        if isinstance(refmods, str):
            refmods = [refmods]
        n_refs = len([i for i in (p.get("ref_items") or [])
                      if isinstance(i, dict) and not _is_video(str(i.get("path") or ""))])
        frames = int(_num(p.get("frames"), int, 0)) or snap_frames(_num(_q(p, "seconds", 5.0), float, 5.0))
        ck = str(p.get("checkpoint") or "").strip()
        if not guide:
            w.append("Viggle Remake 需要 1 條 guide 影片(--guide-path)")
        if not sheet and not refmods and n_refs == 0:
            w.append("Viggle Remake 需要至少 1 張 sheet/RefMod/參考圖")
        if frames < 5:
            w.append("Viggle Remake 需要 >=5 幀(影片輸出)")
        # checkpoint 由 builder 自動補預設(viggle-remake-swap/edit-int4);
        # 檔案是否存在由 scan_models 的 missing 清單負責,此处不重複警告

    # --- guide 時長守衛(輸出幀數 > 原片時引擎硬拒;builder 提交時會自動縮幀) ---
    if kind == "swap":
        _g = str(p.get("guide_path") or "").strip()
        if _g:
            _fr = int(_num(p.get("frames"), int, 0)) or snap_frames(_num(_q(p, "seconds", 5.0), float, 5.0))
            _cap = probe_video_frames(_g)
            if _cap and _fr > _cap:
                w.append(f"原片只有 {_cap} 取樣幀,不足 {_fr} 幀:提交時將自動凍結尾幀補齊 {_fr - _cap} 幀"
                         f"(輸出 {_fr} 幀 ≈ {round(_fr / 24.8, 3)} 秒,覆蓋原片全長)")

    # --- audio forced ---
    audio_mode = str(_q(p, "audio_mode", ""))
    audio_file = str(p.get("audio_file") or "").strip()
    if not variant.startswith("remake"):
        if audio_mode == "forced" and not audio_file:
            if kind == "swap" and not str(p.get("guide_path") or "").strip():
                w.append("--audio forced 需要干净的单一音軌(guide 影片);無 guide 請改用 generate/none")
            if len(audio_refs()) >= 2:
                w.append(">=2 条独立音訊参考時 --audio forced 不成立:請用 generate 或只传一条音轨")

    # --- fold 需要 INT8/BF16 base ---
    for it in (p.get("loras") or []):
        if isinstance(it, dict) and str(it.get("mode") or "") == "fold":
            if re.search(r"(int4|nvfp4|w4a)", ckpt):
                w.append(f":fold LoRA({it.get('path')})需要 INT8/BF16 base checkpoint;INT4/NVFP4 請改用 :branch")
    if dwd and re.search(r"(int4|nvfp4|w4a)", ckpt):
        w.append("DWD overlay 需要 INT8/BF16 base checkpoint(INT4/NVFP4 請用 :branch LoRA)")

    # --- 生圖 ---
    if kind == "image":
        fr = int(_num(p.get("frames"), int, 1))
        if fr > 1:
            w.append("H3-Image checkpoint 無時序/音訊頭:請用 --frames 1 與圖片輸出格式")

    # --- ControlNet(官方 0.5.20 結構控制;硬守衛先提示,免得 GPU 跑完才被拒) ---
    cn_file = str(p.get("controlnet") or "").strip()
    cn_ctl = str(p.get("control_path") or "").strip()
    if cn_file or cn_ctl:
        if not cn_file:
            w.append("--control 需要 --controlnet <ControlNet 權重>(僅傳控制圖無效)")
        if not cn_ctl:
            w.append("--controlnet 需要 --control <圖片|影片>(僅載入權重不會有控制效果)")
        if cn_file and cn_ctl:
            dq = str(p.get("dit_quant") or cfg.get("dit_quant") or "auto").lower()
            if dq.startswith(("w4a", "nvfp4")) or re.search(r"(int4|nvfp4|w4a)", ckpt):
                w.append("ControlNet 要求 --quant dit=int8 或 bf16:目前 DiT 量化為 INT4/NVFP4,w4a8 會被引擎拒絕")
            if windowed:
                w.append("ControlNet 不支援分窗(--window-frames):請用單次直出(window_mode=auto)並降低 frames/尺寸或提高 VRAM")
            if str(p.get("step_cache") or "").strip() not in ("", "off") or \
                    str(p.get("ref_cache") or "") not in ("", "auto", "off"):
                w.append("ControlNet 不支援 --step-cache / --ref-cache:請關閉或留 auto")
            if str(p.get("ref_tokens") or "").startswith("pcrg"):
                w.append("ControlNet 不支援 --ref-tokens pcrg(block reuse)")
            if p.get("canvas_path") or p.get("mask_path") or p.get("facefix"):
                w.append("ControlNet 不支援 --canvas / --mask / --facefix(目前引擎版本互斥)")
            lora_names = " ".join(str(i.get("path", "")) for i in (p.get("loras") or []) if isinstance(i, dict)).lower()
            lora_names += " " + str(p.get("lora") or "").lower()
            if "codecopsd" in lora_names:
                w.append("ControlNet 不支援 CodecOPSD :ref LoRA")
            ct_low = cn_ctl.lower()
            if "depth" in ct_low:
                w.append("Depth 控制素材要「近白遠黑」灰階(R=G=B):引擎不幫你正規化,太灰/太空會控制無力")
            if "gray" in cn_file.lower() and "depth" in ct_low:
                w.append("Gray 是亮度控制、不是 Depth:做深度控制請用 Depth 權重/素材")

    # --- 量化 × GPU 架構守衛(表單欄位 + 附加參數;防載入後崩,Studio L0 等價) ---
    qv: list[tuple[str, str]] = []
    for part, key in (("dit", "dit_quant"), ("attn", "attn_quant"),
                      ("attn-dense", "attn_dense_quant"), ("attn-sparse", "attn_sparse_quant"),
                      ("vae-video-enc", "vae_enc_quant"), ("vae-video-dec", "vae_dec_quant"),
                      ("text", "text_quant")):
        val = str(_q(p, key, cfg.get(key, "auto")) or "auto").strip().lower()
        if val and val != "auto":
            qv.append(("表單", f"{part}={val}"))
    exq = str(p.get("extra_args") or "").strip()
    if exq:
        try:
            toks = shlex.split(exq, posix=False)
        except ValueError:
            toks = []
        for i, t in enumerate(toks):
            if str(t).lower() == "--quant" and i + 1 < len(toks):
                qv.append(("附加參數", str(toks[i + 1])))
    if qv:
        w += _quant_arch_warnings(qv, gpu_compute_cap())

    # --- v0.5.21/0.5.22 量化與駐留守衛(引擎版本 + 缺檔;缺檔引擎會直接報錯) ---
    nf0 = NEW_ENGINE_FEATURES
    vdq = str(_q(p, "vae_dec_quant", cfg.get("vae_dec_quant", "auto")) or "").strip().lower()
    tq = str(_q(p, "text_quant", cfg.get("text_quant", "auto")) or "").strip().lower()
    if vdq == "fp16":
        if not _engine_at_least((0, 5, 22)):
            w.append(f"⚠ 新引擎:{nf0['vae_dec_fp16']}")
        elif not _model_file_present("minimax_h3_video_vae_fp16.safetensors"):
            w.append("⚠ vae-video-dec=fp16 需 minimax_h3_video_vae_fp16.safetensors(4.8GB):找不到檔,引擎會報錯;請先下載或改回 int8")
    if tq == "w4a16" and not _engine_at_least((0, 5, 22)):
        w.append(f"⚠ 新引擎:{nf0['text_w4a16']}")
    if tq == "int4" and _engine_at_least((0, 5, 22)) and not _model_file_present("qwen3vl_32b_minimax_h3_int4.safetensors"):
        w.append("⚠ text=int4 在 v0.5.22 嚴格要求預量化檔 qwen3vl_32b_minimax_h3_int4.safetensors(14.7GB):找不到檔會報錯;可改 w4a16(CPU 重排,沿用既有 INT8 權重)")
    if str(_q(p, "refiner_residency", cfg.get("refiner_residency", "")) or "").strip().lower() == "host":
        if not _engine_at_least((0, 5, 21)):
            w.append(f"⚠ 新引擎:{nf0['refiner_residency']}")
        rb = str(_q(p, "ram_budget", cfg.get("ram_budget", "")) or "").strip().lower()
        mrb = re.fullmatch(r"(\d+)gb", rb)
        if mrb and int(mrb.group(1)) <= 2:
            w.append("--refiner-residency host 約需 1.5GiB 系統 RAM:目前 RAM 預算過緊,請調高或改回 auto")
    pvm = str(_q(p, "preview_mode", cfg.get("preview_mode", "")) or "").strip().lower()
    if pvm in ("taeh3_12", "taeh3_24") and not _engine_at_least((0, 5, 22)):
        w.append(f"⚠ 新引擎:{nf0['preview_taeh3']}")
    srbr_v = str(_q(p, "spark_reblock_reuse", cfg.get("spark_reblock_reuse", "")) or "").strip().lower()
    if srbr_v in ("on", "off") and _engine_has_flag("--spark-reblock-reuse") is False:
        w.append("⚠ 新引擎:當前引擎不支援 --spark-reblock-reuse(較新引擎功能),請留「跟隨默認」")
    # --- 來源影片(無縫續拍 / 無損配音)守衛 ---
    sm = str(p.get("src_mode") or "").strip().lower()
    if sm == "extend":
        if _engine_has_flag("--extend") is False:
            w.append("⚠ 新引擎:當前引擎不支援 --extend 無縫續拍(需較新引擎)")
        vids = [str(v).strip() for v in (p.get("extend_videos") or []) if str(v).strip()]
        if not vids and str(p.get("extend_video") or "").strip():
            vids = [str(p.get("extend_video")).strip()]
        if not vids:
            w.append("已選「無縫續拍」但尚未選擇前段影片")
        for vp in vids:
            if not Path(vp).is_file():
                w.append(f"前段影片不存在:{vp}")
        if str(p.get("window_mode") or "").lower() == "custom":
            w.append("自訂分窗與 --extend 同用會被引擎拒絕:續拍請改用「單次直出」或留引擎默認")
        if (p.get("canvas_path") or p.get("latent_upscaler")) and not p.get("extend_soft"):
            w.append("續拍 + 二采/重繪:已自動改用軟掩碼(:soft,引擎硬性要求)")
        # --extend 模式語義(0.5.22 E2E 實測,2026-12-17):
        #   硬拷貝(無 :soft):原樣拷貝前段再接生成到 --frames;音畫鎖定要求拷貝段 ∈ 39+51k,
        #     顯式 :N 錨定會跳過聲音生成(sound_ms=0,成片無音軌);前段覆蓋 ≥100% 輸出報 zero generated frames
        #   :soft:以整段前段為條件生成整段輸出,保留音軌,不受幀格/覆蓋率限制
        # → 接續音軌(默認)自動 :soft;顯式 :N 與 :no-audio 尊重用戶選擇並提示後果
        if vids:
            fr_e = int(_num(p.get("extend_frames"), int, 0))
            if not p.get("extend_no_audio"):
                if fr_e > 0:
                    vp0 = next((v for v in vids if Path(v).is_file()), "")
                    n = snap_anchor_span(fr_e, probe_video_frames(vp0) if vp0 else 0)
                    if n <= 0:
                        w.append("⚠ 前段不足 39 幀,無法形成引擎要求的 :N 錨點(39+51k)——已自動改用 :soft 音軌續拍(帶音軌)")
                    else:
                        w.append(f"⚠ 錨定尾幀 {fr_e}{' 已自動對齊為 ' + str(n) if n != fr_e else ''} 幀(:N):"
                                 "引擎在該模式不生成音軌(E2E 實測,成片無聲音);要音軌續拍請將「錨定尾幀」留空(自動改用 :soft)")
                elif not (p.get("extend_soft") or p.get("canvas_path") or p.get("latent_upscaler")):
                    w.append("音軌續拍已自動使用軟掩碼(:soft):引擎硬拷貝模式不生成音軌(E2E 實測),"
                             ":soft 以整段前段為錨、帶音軌且不受 39+51k 幀格限制;需硬拷貝請開「不接續(:no-audio)」")
            else:
                copied = 0
                for vp in vids:
                    src = probe_video_frames(vp) if Path(vp).is_file() else 0
                    if src <= 0:
                        copied = -1
                        break
                    copied += min(fr_e, src) if fr_e > 0 else src
                if copied > 0 and _frames <= copied:
                    w.append(f"⚠ 硬拷貝續拍(:no-audio):前段將拷貝 {copied} 幀,輸出 {_frames} 幀未超出它,"
                             "引擎會報 zero generated frames——請加長「輸出時長」使其超過前段,"
                             "或改回「接續音軌」(自動 :soft,以整段前段為錨生成續拍)")
        if str(p.get("first_frame") or p.get("last_frame") or "").strip():
            w.append("--extend 已從前段末幀續拍,與首/尾幀指定語義衝突,請移除首尾幀")
    elif sm == "dub":
        if _engine_has_flag("--dub") is False:
            w.append("⚠ 新引擎:當前引擎不支援 --dub 配音(需較新引擎)")
        dv = str(p.get("dub_video") or "").strip()
        if not dv:
            w.append("已選「無損配音」但尚未選擇原影片")
        elif not Path(dv).is_file():
            w.append(f"配音原影片不存在:{dv}")
        if str(p.get("audio_mode") or "").strip().lower() in ("none", "forced"):
            w.append("--dub 需音軌模式 generate(只重配音軌;none/forced 會被引擎拒絕)")
        if p.get("canvas_path") or p.get("latent_upscaler") or p.get("controlnet") or p.get("dwd_adapter"):
            w.append("--dub 與重繪/二采超分/ControlNet/DWD 互斥(配音不改畫面,請先關閉這些)")
    # --- 組合引導 --guidance / 跳層引導 --slg / 元數據 --metadata 守衛(語義對齊官方 Studio) ---
    g = str(p.get("guidance") or "").strip()
    slg = str(p.get("slg") or "").strip()
    g_on = bool(g) and g.lower() not in ("off", "none")
    s_on = bool(slg) and slg.lower() not in ("off", "none")
    if g_on:
        if _engine_has_flag("--guidance") is False:
            w.append("⚠ 新引擎:當前引擎不支援 --guidance 組合引導(需較新引擎)")
        if (_num(p.get("cfg"), float, 1.0) or 1.0) <= 1.0:
            w.append("--guidance 僅在 CFG > 1.0 時生效(當前 CFG ≤ 1,引擎會直接拒絕;蒸餾配方不適用)")
    if s_on:
        if _engine_has_flag("--slg") is False:
            w.append("⚠ 新引擎:當前引擎不支援 --slg 跳層引導(需較新引擎)")
        if p.get("controlnet"):
            w.append("--slg 與 ControlNet 互斥:被跳過的層沒有殘差可注入,引擎會拒絕")
    if (g_on or s_on):
        wm = str(p.get("window_mode") or "").strip().lower()
        if wm == "custom":
            w.append("--guidance/--slg 僅支持單次整段直出,自訂分窗會被引擎拒絕(請改「單次直出」)")
        elif wm != "auto" and (_num(p.get("seconds"), float, 0) or 0) * 24.8 > 141:
            w.append("--guidance/--slg 不支持分窗:此時長超過 1 窗(141 幀),引擎默認會自動分窗而拒絕——請改「單次直出」或縮短時長")
    mm = str(p.get("metadata_mode") or "").strip().lower()
    if mm in ("sidecar", "none") and _engine_has_flag("--metadata") is False:
        w.append("⚠ 新引擎:當前引擎不支援 --metadata(需較新引擎)")

    # --- 新引擎功能(基準 v0.5.18;實際引擎版本更新時不再誤報) ---
    nf = NEW_ENGINE_FEATURES
    if not _engine_above_baseline():
        if cn_file or cn_ctl:
            w.append(f"⚠ 新引擎:{nf['controlnet']}")
        if kind == "upscale" or str(p.get("upscaler") or "").strip():
            w.append(f"⚠ 新引擎:{nf['upscaler']}")
        if sampler == "res_2s":
            w.append(f"⚠ 新引擎:{nf['res_2s']}")
        if str(p.get("swiglu_quant") or "").strip():
            w.append(f"⚠ 新引擎:{nf['swiglu_quant']}")
        if str(p.get("plato_key") or "").strip():
            w.append(f"⚠ 新引擎:{nf['plato_key']}")
        if any(str(p.get(k) or "").strip() for k in ("spark_topk", "spark_warmup", "spark_min_rows", "spark_tau")):
            w.append(f"⚠ 新引擎:{nf['spark_tuning']}")
        if str(p.get("step_cache_thresh") or "").strip():
            w.append(f"⚠ 新引擎:{nf['step_cache_thresh']}")
        if audio_file and ":" in audio_file:
            w.append(f"⚠ 新引擎:{nf['audio_trim']}(v0.5.18 --audio 不支援 path:start-end)")
    # --- 潛空間二采 SelfLift 守衛(源碼 conflicts 全集;功能需 v0.5.20+,獨立於 0.5.18 基準閘) ---
    lu = str(p.get("latent_upscaler") or "").strip()
    if lu and lu.lower() not in ("off", "none"):
        if not _engine_at_least((0, 5, 20)):
            w.append(f"⚠ 新引擎:{nf['latent_upscaler']}")
        try:
            lscan = latent_upscaler_scan()
        except Exception:
            lscan = []
        lbase = _latent_base(lu, lscan)
        if "/" in lbase or Path(lbase).is_absolute():
            if not Path(lbase).is_file():
                w.append(f"⚠ 找不到二采模型檔:{lbase}")
        elif not any(x.get("present") and x.get("ok", True) and str(x.get("v", "")).lower() == lbase.lower()
                     for x in lscan):
            w.append(f"⚠ 二采模型 {lbase} 未找到:請將權重放到 models/latent_upscale_models/ 或關閉二采")
        lu_mode = str(p.get("latent_mode") or "split").strip().lower()
        if lu_mode == "denoise":
            lu_mode = "refine"
        if lu_mode not in ("split", "refine", "upscale_only"):
            lu_mode = "split"
        if lu_mode == "split":
            s1 = int(_num(p.get("latent_s1"), int, 0))
            s2 = int(_num(p.get("latent_s2"), int, 0))
            total = _latent_total_steps(p)
            if s1 > 0 and s2 > 0 and total >= 2 and s1 + s2 != total:
                w.append(f"⚠ 二采 Split 步數 S1+S2={s1 + s2} 與採樣步數 {total} 不一致:引擎會拒絕(請對齊,或留空 S1/S2 自動拆分)")
            if s1 <= 0 and s2 <= 0 and total < 2:
                w.append("⚠ 二采 Split 自動拆分需要採樣步數:請填 Steps 或 S1/S2(現將發出 2+1,引擎可能拒絕)")
            sv_raw = p.get("latent_sigma")
            if sv_raw not in (None, ""):
                sv = _num(sv_raw, float, 0.0)
                if not 0.0 < sv < 1.0:
                    w.append(f"⚠ 二采分界噪訊 σ 須在 (0,1) 內(目前 {sv:g},已忽略並用引擎默認)")
        if lu_mode == "refine":
            dn_raw = p.get("latent_denoise")
            if dn_raw not in (None, ""):
                dn = _num(dn_raw, float, 0.45)
                if not 0.0 < dn <= 1.0:
                    w.append(f"⚠ 二采精修強度 denoise 須在 (0,1] 內(建議 0.35~0.55;目前 {dn:g},改用 0.45)")
        if lu_mode == "upscale_only" and str(p.get("dwd_adapter") or "").strip():
            w.append("⚠ 二采 upscale_only(純直放)與 DWD 適配器互斥:請改用 split 或取消 DWD")
        if str(p.get("video_submode") or "") == "shots":
            w.append("⚠ --latent-upscaler 暫不支持故事板連拍(--shots)")
        if audio_file and re.search(r":[0-9]+(\.[0-9]+)?-[0-9]+(\.[0-9]+)?$", str(audio_file)):
            w.append("⚠ 二采與分段裁切音軌(--audio 路徑:start-end)互斥:請去掉時間切片或關閉二采")
        if lu_mode == "split" and (str(p.get("canvas_path") or "").strip() or str(p.get("mask_path") or "").strip()):
            dnv = p.get("denoise")
            if dnv not in (None, "") and _num(dnv, float, 1.0) < 1.0 - 1e-4:
                w.append("⚠ 二采 Split 要求 --denoise=1.0:局部重繪請改用 refine 模式,或把 denoise 恢復為 1")
        lsz = str(p.get("latent_size") or "").strip().lower()
        size_ok = False
        if lsz:
            m = re.fullmatch(r"(\d+)x(\d+)", lsz)
            size_ok = bool(m) and int(m.group(1)) > 0 and int(m.group(2)) > 0 \
                and int(m.group(1)) % 32 == 0 and int(m.group(2)) % 32 == 0
            if not size_ok:
                w.append(f"⚠ 二采目標解析度 {lsz} 無效:寬高須皆為 32 的倍數(例 1920x1088),現已回退倍率模式")
        if not size_ok:
            sc_raw = p.get("latent_scale")
            if sc_raw not in (None, ""):
                sc = _num(sc_raw, float, 2.0)
                if not 1.0 < sc <= 4.0:
                    w.append(f"⚠ 二采倍率須在 (1,4] 內(常用 2×;目前 {sc:g},已回退 2×)")

    # --- 資訊性(引擎會自動處理) ---
    if windowed and (str(p.get("ref_cache") or "") not in ("", "auto") or str(p.get("step_cache") or "").strip()):
        w.append("分窗渲染會自動停用 --ref-cache/--step-cache(引擎行為,僅供參考)")
    return w


def knots_preset_names() -> dict[str, str]:
    return dict(KNOTS_PRESETS)