# -*- coding: utf-8 -*-
"""KIETELA LLM 提示詞助手(OpenAI 兼容;deepseek / LM Studio / Ollama / 任何 OpenAI 格式 API)。
提示詞格式遵循官方 MiniMax-H3 指引:[Shot N] 分段、<Picture N> 主體引用、<d>...</d> 對白、
N/A 音樂段。
支援多設定檔(llm_profiles + llm_default,系統設置頁管理);解析順序:
明確 profile_id → 默認設定檔 → 舊版單一設定(llm_api_base)。
"""
from __future__ import annotations

import base64
import re
import time
import uuid
from pathlib import Path
from typing import Any, Optional

import requests

from .config import get_config, update_config

SYSTEM_PROMPT = """你是 MiniMax-H3 影片生成模型的專業提示詞工程師。
使用者給你一句想法,你寫出可直接使用的 H3 提示詞。規則:
1) 以 [Shot 1]、[Shot 2]... 分段(多於一個鏡頭時)。
2) 主體引用用 <Picture N>(N 從 1 起,對應參考圖順序);場景引用用 <Video 1>。
3) 角色對白以 <d>...</d> 逐字標出;無對白就不寫。
4) 結尾標註音樂:N/A(預設)或簡短描述。
5) 具體描述動作、鏡頭、光線、材質;避免形容詞堆疊。
只回傳提示詞本體,不要解釋。以使用者語言書寫。"""

POLISH_PROMPT = """潤飾以下 MiniMax-H3 提示詞:保留原意與語言,補齊鏡頭/動作/光線細節,
維持 [Shot N] / <Picture N> / <d> 格式。只回傳潤飾後文本。"""


# ---------------------------------------------------------------------------
# 設定檔(多 LLM)
# ---------------------------------------------------------------------------
def profiles() -> list[dict[str, Any]]:
    return [p for p in (get_config().get("llm_profiles") or [])
            if isinstance(p, dict) and p.get("id") and p.get("base")]


def profile_max_tokens(profile_id: str = "") -> int:
    """設定檔自訂的輸出 token 上限(0 = 未設定,用呼叫端默認值)。"""
    pid = str(profile_id or get_config().get("llm_default") or "")
    if pid:
        for p in profiles():
            if p.get("id") == pid:
                try:
                    return max(0, int(p.get("max_tokens") or 0))
                except (TypeError, ValueError):
                    return 0
    return 0


def resolve(profile_id: str = "") -> tuple[str, str, str]:
    """→ (base, key, model)。明確 id → 默認設定檔 → 舊版單一設定。"""
    cfg = get_config()
    pid = str(profile_id or cfg.get("llm_default") or "")
    if pid:
        for p in profiles():
            if p.get("id") == pid:
                base = str(p.get("base") or "").rstrip("/")
                if base:
                    return base, str(p.get("key") or ""), str(p.get("model") or "deepseek-chat")
    base = str(cfg.get("llm_api_base") or "").rstrip("/")
    if not base:
        raise RuntimeError("未設定 LLM(系統設置 → LLM 設置 → 新增,例如 http://localhost:1234/v1 或 https://api.deepseek.com/v1)")
    return base, str(cfg.get("llm_api_key") or ""), str(cfg.get("llm_model") or "deepseek-chat")


def _openai_request(method: str, base: str, headers: dict, path: str, timeout: int, **kw):
    """OpenAI 相容端點請求:base 漏寫 /v1 時 404 自動補一次;連線/協定錯誤給出可操作的訊息。"""
    url = f"{base}{path}"
    try:
        r = requests.request(method, url, headers=headers, timeout=timeout, **kw)
        if r.status_code == 404 and not base.endswith("/v1"):
            r2 = requests.request(method, f"{base}/v1{path}", headers=headers, timeout=timeout, **kw)
            if r2.status_code < 400:
                return r2
        if r.status_code == 404:
            raise RuntimeError(f"LLM 端點 404:{url} 不是 OpenAI 相容路徑 — base URL 需含 /v1(例 http://localhost:1234/v1)")
        return r
    except RuntimeError:
        raise
    except requests.exceptions.RequestException as exc:
        kind = ("請求逾時" if isinstance(exc, requests.exceptions.Timeout)
                else "無法連線" if isinstance(exc, requests.exceptions.ConnectionError)
                else type(exc).__name__)
        raise RuntimeError(f"LLM 端點{kind}:{url} — 請確認 LLM 服務已啟動,且 base URL 為 OpenAI 相容地址(含 /v1)") from exc


def profiles_get() -> dict[str, Any]:
    cfg = get_config()
    return {"profiles": profiles(), "default": str(cfg.get("llm_default") or "")}


def profiles_save(body: dict[str, Any]) -> dict[str, Any]:
    out: list[dict[str, Any]] = []
    for p in (body.get("profiles") or []):
        if not isinstance(p, dict):
            continue
        base = str(p.get("base") or "").strip().rstrip("/")
        if not base:
            continue
        out.append({"id": str(p.get("id") or uuid.uuid4().hex[:8]),
                    "name": str(p.get("name") or "LLM").strip()[:40] or "LLM",
                    "base": base[:300], "key": str(p.get("key") or "").strip()[:200],
                    "model": str(p.get("model") or "").strip()[:200],
                    "max_tokens": max(0, min(131072, int(p.get("max_tokens") or 0)))})
    dflt = str(body.get("default") or "")
    if not any(p["id"] == dflt for p in out):
        dflt = out[0]["id"] if out else ""
    update_config({"llm_profiles": out, "llm_default": dflt})
    return {"profiles": out, "default": dflt}


def _model_ids(payload: Any) -> list[str]:
    """OpenAI /models 各變體容錯:data/models/model_list/裸清單;元素 dict.id/name 或字串。"""
    items = None
    if isinstance(payload, dict):
        items = payload.get("data") or payload.get("models") or payload.get("model_list")
    elif isinstance(payload, list):
        items = payload
    out: list[str] = []
    for m in items or []:
        if isinstance(m, str) and m:
            out.append(m)
        elif isinstance(m, dict):
            v = m.get("id") or m.get("name") or m.get("model")
            if v:
                out.append(str(v))
    return out[:100]


def profile_test(target: dict[str, Any]) -> dict[str, Any]:
    """連通性測試 + 模型清單。target = {base, key}(表單草稿,未儲存也可測)。"""
    base = str(target.get("base") or "").strip().rstrip("/")
    key = str(target.get("key") or "").strip()
    if not base:
        return {"ok": False, "error": "API Base URL 是空的"}
    try:
        headers = {"Content-Type": "application/json"}
        if key:
            headers["Authorization"] = f"Bearer {key}"
        r = _openai_request("GET", base, headers, "/models", 15)
        _ensure_ok(r)
        ids = _model_ids(r.json())
        return {"ok": True, "models": ids}
    except Exception as exc:
        return {"ok": False, "error": str(exc)[:300]}


def _ensure_ok(r, what: str = "") -> None:
    """raise_for_status 帶上供應商響應體:否則 400 只有「Bad Request」無法定位(實例:代理站已下架模型仍列於 /models,chat 一律 400「请求内容不合法」)。"""
    if r.status_code >= 400:
        snippet = ""
        try:
            snippet = str(r.json().get("error", {}).get("message") or "")[:180]
        except Exception:
            snippet = (r.text or "")[:180]
        raise RuntimeError(f"LLM 端點回 {r.status_code}{(' ' + what) if what else ''}:{snippet or r.reason}")


def list_models(profile_id: str = "") -> dict[str, Any]:
    base, key, _ = resolve(profile_id)
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    r = _openai_request("GET", base, headers, "/models", 30)
    _ensure_ok(r)
    data = r.json()
    return {"models": [m.get("id") for m in data.get("data", [])][:50]}


def chat(messages: list[dict[str, Any]], temperature: float = 0.8,
         max_tokens: int = 1200, profile_id: str = "") -> str:
    base, key, model = resolve(profile_id)
    mt = profile_max_tokens(profile_id)
    if mt > 0:
        max_tokens = mt  # 設定檔自訂上限優先(LLM 管理可自行調大)
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    body = {"model": model, "messages": messages,
            "temperature": temperature, "max_tokens": max_tokens}
    for attempt in range(3):  # 代理站偶發 400「请求内容不合法,请重试」/429/5xx(實測同請求數秒後 6/6 成功):退避重試兩次才報錯
        r = _openai_request("POST", base, headers, "/chat/completions", 180, json=body)
        if r.status_code in (400, 429, 500, 502, 503, 504) and attempt < 2:
            time.sleep(2 * (attempt + 1))
            continue
        break
    _ensure_ok(r, f"(模型 {model})")
    j = r.json()
    try:
        ch = j["choices"][0]
        content = (ch.get("message", {}).get("content") or "").strip()
        if not content and ch.get("finish_reason") == "length":
            raise RuntimeError("LLM 思考過程耗盡輸出額度(推理模型正文為空),請減少 || 分段數或改用非推理模型")
        return content
    except RuntimeError:
        raise
    except Exception:
        return ""


def write_prompt(idea: str, mode: str = "video", profile_id: str = "") -> str:
    extra = ("這是靜態圖片(H3-Image),不用 Shot/對白/音樂,寫出細節豐富的圖像提示詞。"
             if mode == "image" else "")
    return chat([{"role": "system", "content": SYSTEM_PROMPT + "\n" + extra},
                 {"role": "user", "content": idea}], temperature=0.9, profile_id=profile_id)


def polish_prompt(prompt: str, profile_id: str = "") -> str:
    return chat([{"role": "system", "content": POLISH_PROMPT},
                 {"role": "user", "content": prompt}], temperature=0.5, profile_id=profile_id)


# ---------------------------------------------------------------------------
# 測試台提示詞優化(模板存於 config:prompt_opt_tpl_fl2va / prompt_opt_tpl_ref2va)
# ---------------------------------------------------------------------------
def format_refs(names: list) -> str:
    """參考媒體檔名 → 引擎標籤清單(<Picture N>/<Video N>/<Audio N> + 檔名),供優化模板注入。
    支援 `path::角色` 註記(前端角色快槽):角色文字附在類型提示後,如(參考圖、服裝參考)。
    條目也可為 dict {path, ret}:官方提示詞有兩套互斥級別詞彙(ref-en.txt §4)——
    <Picture>/<Video> 用視覺組(fully_preserved…weak_reference),<Audio> 用音訊組
    (fully_copy/partially_copy/reference/weak_reference);只認自家詞,錯套的 ret 忽略。"""
    ret_ok = ("fully_preserved", "partially_preserved", "attribute_transfer", "weak_reference")  # 與 config.RETENTION_CHOICES 後四項一致
    ret_ok_aud = ("fully_copy", "partially_copy", "reference", "weak_reference")  # ref-en.txt §4 <Audio N> 專用四詞
    img_ext = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")
    vid_ext = (".mp4", ".mov", ".webm", ".avi", ".mkv")
    aud_ext = (".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus")  # 三集合與 engine.py AUDIO/IMAGE/VIDEO_EXTS 及前端 renderSlot 逐字一致
    n_img = n_vid = n_aud = 0
    lines = []
    for raw in names or []:
        ret = ""
        if isinstance(raw, dict):
            ret = str(raw.get("ret") or "").strip().lower()
            s = str(raw.get("path") or "").strip()
        else:
            s = str(raw or "").strip()
        if not s:
            continue
        role = ""
        if "::" in s:  # 角色快槽註記(rsplit:Windows 路徑只有單冒號,不會誤切)
            s, rl = s.rsplit("::", 1)
            rl = rl.strip()
            if rl:
                role = "、" + rl
        low = s.lower()
        base = Path(s).name
        is_aud = low.endswith(aud_ext)
        if ret not in (ret_ok_aud if is_aud else ret_ok):
            ret = ""  # 各標籤只認自家詞彙(殘留的舊值/錯套值靜默忽略,不污染提示詞)
        retsfx = (f";音色級別 {ret}(以自然語言按此級別描述音色相似度,嚴禁對 <Audio> 使用視覺保留級別詞)" if is_aud else
                  f";保留級別 {ret}(該標籤在 subject_definitions/retention_analysis 必須按此級別描述,不得升降級)") if ret else ""
        if low.endswith(img_ext):
            n_img += 1
            lines.append(f"<Picture {n_img}> = {base}(參考圖{role})" + retsfx)
        elif low.endswith(vid_ext):
            n_vid += 1
            lines.append(f"<Video {n_vid}> = {base}(參考影片{role})" + retsfx)
        elif is_aud:
            n_aud += 1
            lines.append(f"<Audio {n_aud}> = {base}(參考音訊{role})" + retsfx)
        else:
            lines.append(base + role + retsfx)
    return "\n".join(lines) if lines else "(無)"


def _beats_rule(n: int, seconds: Any) -> str:
    """長片 || 分段規則:要求輸出 n 個自足的完整結構塊,以單獨一行 || 分隔(官方 per-window beats 語義)。"""
    try:
        per = round(float(seconds or 0) / n, 1)
    except Exception:
        per = "?"
    return (
        f"\n\n【長片 || 分段】本次需要 {n} 個時間分段(beats),總時長約 {seconds} 秒,每段約 {per} 秒。\n"
        "嚴格要求:\n"
        f"- 把上述完整結構重複輸出 {n} 次,段與段之間用單獨一行 || 分隔(前後各留一個空格);除這 {n - 1} 行外,任何段內不得再出現 ||\n"
        "- 每一段都是自足的完整結構:各自包含主體/標籤定義與聲音段,不得依賴前一段的說明\n"
        "- 參考標籤(<Picture N>/<Video N>/<Audio N>)與 RefMod 名稱在所有段保持完全一致\n"
        "- 每段的時間標記從該段自己的 0:00 起算,只覆蓋該段時長\n"
        "- 上一段結尾的動作/鏡頭與下一段開頭自然銜接(一鏡到底式連續),但不得重複演繹同一動作\n"
        "- 【台詞分配】每段只演繹屬於該段時間範圍內的對白:原始提示詞以 || 分段時,第 k 段只包含第 k 段的台詞行,"
        "嚴禁把其他段的台詞重複或預先寫進本段(典型錯誤:第 1 段講完整部戲的台詞,後面各段再講一遍);"
        "一段通常一句,動作描述同理只覆蓋該段\n"
        "- 【開頭緩衝】第一窗沒有音頻歷史,嚴禁 0:00 開口:第 1 段必須寫明 0:00–0:01 無台詞(只有呼吸/環境聲),"
        "台詞嚴格從 0:01 之後開始,且第一句只是一個短感嘆詞(單字驚嘆/吶喊),完整句子放在它之後;"
        "第 2 段起台詞可從約 0:00.5 開始,不需緩衝;"
        "概述、保留分析、逐鏡描述與聲音段對台詞起始時間的描述必須完全一致,"
        "嚴禁 nonstop / filling the beat 與 0:02 開口並存(矛盾會令模型提前開口塞字,開頭含糊不清)\n"
        f"- 先輸出全部 {n} 段(以 || 行分隔),再另起一行只寫 ===ZH===,其後輸出全部段的完整中文譯本(保留 || 分隔行與段名標籤)\n")


def optimize_prompt(prompt: str, mode: str = "fl2va", profile_id: str = "",
                    refs: str = "(無)", refmods: str = "(無)", seconds: Any = 5,
                    beats: Any = 1, extra: dict[str, str] | None = None) -> str:
    from .config import DEFAULT_CONFIG
    cfg = get_config()
    key = ("prompt_opt_tpl_swap" if mode == "swap"
           else "prompt_opt_tpl_viggle" if mode == "viggle"
           else "prompt_opt_tpl_imgswap" if mode == "imgswap"
           else "prompt_opt_tpl_vid2txt" if mode == "vid2txt"
           else "prompt_opt_tpl_refmod" if mode == "refmod"
           else "prompt_opt_tpl_ref2va" if mode == "ref2va" else "prompt_opt_tpl_fl2va")
    tpl = str(cfg.get(key) or "").strip() or str(DEFAULT_CONFIG[key])
    text = (tpl.replace("{{prompt}}", prompt)
               .replace("{{seconds}}", str(seconds))
               .replace("{{refs}}", refs or "(無)")
               .replace("{{refmods}}", refmods or "(無)"))
    # 任意 extra 佔位符:同時支援 {{KEY}} 與 {{key}} 寫法(vid2txt 的 {{windows}}/{{window_seconds}})
    for k, v in (extra or {}).items():
        text = text.replace("{{" + k + "}}", str(v or ""))
        text = text.replace("{{" + k.lower() + "}}", str(v or ""))
    # 單花括號佔位符:{UPLOAD_TYPE}/{MODE}/... (imgswap)或 {windows}/{window_seconds}(vid2txt)。
    # 只在模板確實含有已知單花括號鍵時才 format,避免普通提示詞裡的字面大括號觸發 ValueError。
    if extra:
        brace_keys = set(re.findall(r"(?<!\{)\{([A-Za-z_][A-Za-z0-9_]*)\}(?!\})", text))
        if brace_keys:
            try:
                text = text.format(**{k: (v or "") for k, v in extra.items()},
                                    **{k.lower(): (v or "") for k, v in extra.items()})
            except (KeyError, IndexError, ValueError):
                pass  # 用戶模板已刪掉部分佔位符 / 含字面大括號;保留原文,不擋提交
    try:
        n = int(beats or 1)
    except Exception:
        n = 1
    if n >= 2:
        text += _beats_rule(n, seconds)
    # 推理模型(deepseek-r1 類)會把 token 花在 reasoning 上,分段越多需要越多餘量
    # 注意:模板要求英文全文 + ===ZH=== + 完整中文譯本,預留約 1.6 倍長度,避免譯本被截斷
    # (可在「LLM 管理」設定檔的「輸出上限」覆蓋此默認值)
    budget = 8000 if n == 1 else (16000 if n < 4 else 24000)
    # 提示詞重寫是格式服從任務:低 temperature 顯著減少標籤/段名/時間戳漂移(2026-12-13 實測 0.7 下同一模板多次產出格式各異)
    return chat([{"role": "user", "content": text}], temperature=0.3,
                max_tokens=budget, profile_id=profile_id)


def analyze_media(image_path: str = "", question: str = "描述這張圖的構圖、光線、主體、風格,並給出可直接用於 H3 的提示詞。",
                  profile_id: str = "", image_paths: Optional[list[str]] = None) -> str:
    """單圖(image_path)或多圖(image_paths,如原片多影格)視覺分析。"""
    paths = [str(x) for x in (image_paths or [])][:6] or ([str(image_path)] if image_path else [])
    parts: list[dict[str, Any]] = [{"type": "text", "text": question}]
    for xp in paths:
        p = Path(xp)
        if not p.is_file():
            raise RuntimeError(f"找不到圖片: {xp}")
        b = p.read_bytes()
        if len(b) > 8 * 1024 * 1024:
            raise RuntimeError("圖片超過 8MB,請先壓縮")
        mime = "image/png" if p.suffix.lower() == ".png" else "image/jpeg"
        uri = f"data:{mime};base64," + base64.b64encode(b).decode()
        parts.append({"type": "image_url", "image_url": {"url": uri}})
    if len(parts) == 1:
        raise RuntimeError("找不到圖片")
    return chat([{"role": "user", "content": parts}], temperature=0.4, max_tokens=1500,
        profile_id=profile_id)
