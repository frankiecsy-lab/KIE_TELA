# -*- coding: utf-8 -*-
"""KIETELA 任務佇列:video / image / swap / upscale / request / frame / refmod / quantize / download / raw(終端)。
單 GPU 序執行;支援暫停、重排、取消、清空;每任務獨立 log + 記憶體 tail。
"""
from __future__ import annotations

import json
import random
import re
import shlex
import subprocess
import threading
import time
import uuid
from collections import deque
from pathlib import Path
from typing import Any, Optional

from . import engine, imgswap, library, logdb, userdata
from .config import (CACHE_DIR, COLORMATCH_DIR, DEPTH_DIR, IMGSWAP_DIR, IMAGES_DIR, LOGS_DIR, OUTPUT_DIR,
                     SWAPS_DIR, THUMBS_DIR, UPSCALE_DIR, VIDEOS_DIR, get_config)

IMGSWAP_DEFAULT_PROMPT = ("A still image in the same framing as <Picture 1>. The main subject in <Picture 1> is fully "
                        "replaced by the person from <Picture 2>, standing in the same position with the same posture; "
                        "the composition, lighting, background and everything else stay unchanged.")
IMGSWAP_DEFAULT_PROMPT_MASK = ("Only the masked face/head region changes: it now matches <Picture 1>, while everything "
                               "outside the mask (body, clothes, background, lighting) stays exactly as in the source photo.")

GPU_KINDS = {"video", "image", "imgswap", "swap", "upscale", "request", "refmod", "quantize"}
LLM_KINDS = {"vid2txt", "dlurl", "shotsplit", "clipsplit", "imgedit"}  # 純 CPU(+外部 LLM / 網路下載 / 鏡頭拆分;不需 tela 引擎)
# 深度轉換(純 CPU torch 推理;不需 tela 引擎,可與 GPU 任務並行)
DEPTH_KINDS = {"depth"}
# Comfy 工作流(送到外部 Comfy 伺服器執行;本機不佔 VRAM,可與 GPU 任務並行)
COMFY_KINDS = {"comfy"}
RAW_SUBCOMMANDS = {"render", "refmod", "quantize", "serve", "doctor"}  # 終端模式白名單(--help 由 API 直接執行)


def extract_frames(src_path: str | Path, ratios: tuple = (0.2, 0.5, 0.8)) -> list[Path]:
    """從影片抽多影格(17862 原片分析等價:20%/50%/80%,短片單格),供視覺 LLM 辨別主體。
    相容舊版 ffmpeg:ffprobe 取時長 + -ss 放 -i 前;縮到高 512,輸出 cache/_vlm_*.jpg。"""
    src_path = Path(str(src_path))
    if not src_path.is_file():
        raise RuntimeError(f"找不到影片: {src_path}")
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    dur = 0.0
    try:
        pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                             "-of", "csv=p=0", str(src_path)],
                            capture_output=True, text=True, timeout=30, env=engine.engine_env())
        dur = float((pr.stdout or "").strip() or 0)
    except Exception:
        dur = 0.0
    stamps = [max(0.0, dur * r) for r in ratios] if dur > 1.5 else [0.0]
    tag = f"{uuid.uuid4().hex[:8]}_{int(time.time() * 1000)}"
    outs: list[Path] = []
    for i, ts in enumerate(stamps):
        out = CACHE_DIR / f"_vlm_{tag}_{i}.jpg"
        cmd = ["ffmpeg", "-y"]
        if ts > 0:
            cmd += ["-ss", f"{ts:.2f}"]
        cmd += ["-i", str(src_path), "-vf", "scale=-1:512", "-frames:v", "1",
                "-update", "1", "-q:v", "4", str(out)]
        try:
            subprocess.run(cmd, capture_output=True, timeout=60, env=engine.engine_env())
        except Exception:
            pass
        if out.is_file() and out.stat().st_size > 0:
            outs.append(out)
    if not outs:
        raise RuntimeError("抽取影片影格失敗")
    return outs


def _fmt_elapsed(sec: Optional[float]) -> str:
    if sec is None:
        return ""
    if sec < 60:
        return f"{round(sec, 1)}s"
    return f"{int(sec // 60)}m{int(sec % 60):02d}s"


class TaskQueue:
    def __init__(self) -> None:
        self.tasks: dict[str, dict[str, Any]] = {}
        self.pending: list[str] = []
        self.paused = False
        self.current_proc: Optional[subprocess.Popen] = None
        self.current_id: Optional[str] = None
        self.lock = threading.Lock()
        self.cond = threading.Condition(self.lock)
        self._stop = False
        # 任務表落庫 + 啟動回收(上次進程遺留的 queued/running → interrupted)
        logdb.init_logdb()
        logdb.mark_interrupted()
        self.worker = threading.Thread(target=self._loop, daemon=True, name="kietela-worker")
        self.worker.start()

    # ---------------- 查詢 ----------------
    def list_tasks(self, limit: int = 200) -> list[dict[str, Any]]:
        """任務列表:以 DB 為準(跨重啟的歷史都在);執行中任務即時補 elapsed/progress。"""
        rows = logdb.tasks_list(limit)
        with self.lock:
            for d in rows:
                d["position"] = self.pending.index(d["id"]) + 1 if d["id"] in self.pending else 0
                t = self.tasks.get(d["id"])
                if t and t["status"] == "running":
                    d["elapsed_sec"] = round(time.time() - t.get("started_ts", time.time()), 1)
                    d["progress_text"] = t.get("progress_text", "")
        return rows

    def get_task(self, task_id: str) -> Optional[dict[str, Any]]:
        with self.lock:
            t = self.tasks.get(task_id)
            if not t:
                t = None
        if t is None:  # 歷史任務(重啟後不在記憶體)→ 從 DB 取,log 走 /api/logs/full
            row = logdb.task_get(task_id)
            if row is not None:
                row["log_tail"] = []
                row.setdefault("cmd_display", None)
            return row
        with self.lock:
            running = t["status"] == "running"
            return {
                "id": t["id"], "kind": t["kind"], "title": t["title"], "status": t["status"],
                "created": t["created"], "started_at": t.get("started_at"),
                "finished_at": t.get("finished_at"),
                "elapsed_sec": round(time.time() - t.get("started_ts", time.time()), 1) if running else t.get("elapsed_sec"),
                "progress_text": t.get("progress_text", ""), "error": t.get("error"),
                "out_rel": t.get("out_rel"), "params": t.get("params"),
                "params_display": t.get("params_display"), "cmd_display": t.get("cmd_display"),
                "log_tail": list(t.get("tail", deque()))[-60:],
                **({"computed": t["computed"]} if t.get("computed") else {}),
            }

    def full_log(self, task_id: str) -> str:
        safe = Path(str(task_id)).name
        p = LOGS_DIR / f"{safe}.log"
        if p.is_file():
            return p.read_text(encoding="utf-8", errors="replace")[-20000:]
        return ""

    def counts(self) -> dict[str, int]:
        with self.lock:
            paused = int(self.paused)
        return logdb.counts(paused)

    # ---------------- 提交 ----------------
    def submit(self, kind: str, params: dict[str, Any], user: str = "") -> dict[str, Any]:
        if kind not in GPU_KINDS | LLM_KINDS | DEPTH_KINDS | COMFY_KINDS | {"frame", "download", "raw", "colormatch"}:
            raise RuntimeError(f"unknown kind: {kind}")
        cfg = get_config()
        if (kind in GPU_KINDS or kind == "raw") and (not cfg.get("engine_path")
                                  or not Path(cfg["engine_path"]).is_file()):
            raise RuntimeError("找不到 tela 引擎,請在「系統模型」頁設定 engine_path")
        task_id = time.strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:6]
        # seed -1 → 提交時解析為真實隨機 seed:meta.json 記錄實際值,作品可完整重現
        if kind in ("video", "image", "imgswap", "swap"):
            try:
                _sd = int(params.get("seed", -1))
            except (TypeError, ValueError):
                _sd = -1
            if _sd < 0:
                params = dict(params)
                params["seed"] = random.randint(0, 2**31 - 1)
        title = str(params.get("prompt") or params.get("title") or params.get("command") or kind).replace("\n", " ")[:80]
        task: dict[str, Any] = {
            "id": task_id, "kind": kind, "status": "queued", "title": title,
            "created": time.strftime("%Y-%m-%d %H:%M:%S"), "created_ts": time.time(),
            "params": dict(params), "params_display": self._display(kind, params),
            "user": userdata.resolve(user),
            "tail": deque(maxlen=400),
        }
        with self.cond:
            self.tasks[task_id] = task
            self.pending.append(task_id)
            self.cond.notify_all()
        logdb.task_save(task)
        logdb.log(task["user"], "task", "submit", f"{kind} · {title}")
        return {"task_id": task_id, "status": "queued"}

    def submit_batch(self, kind: str, params: dict[str, Any], user: str = "") -> list[dict[str, Any]]:
        count = max(1, int(params.get("batch_count") or 1))
        mode = str(params.get("batch_seed_mode") or "random")
        base_seed = int(params.get("seed", -1))
        results = []
        for i in range(count):
            p = dict(params)
            p["batch_index"] = i + 1
            p["batch_total"] = count
            if count > 1:
                if mode == "fixed" and base_seed >= 0:
                    p["seed"] = base_seed + i
                elif mode == "fixed" and base_seed < 0:
                    p["seed"] = -1
            results.append(self.submit(kind, p, user))
        return results

    @staticmethod
    def _display(kind: str, params: dict[str, Any]) -> str:
        flow = str(params.get("flow") or "").strip()
        pre = ("🌊 " + flow + " · ") if flow else ""
        bits = [kind]
        if kind == "raw":
            return pre + "終端 · " + str(params.get("command", ""))[:120]
        if kind in ("video", "swap"):
            bits.append(f"{params.get('seconds', '?')}s")
            bits.append(str(params.get("megapixels", "")) + "MP")
            if params.get("video_submode"):
                bits.append(str(params["video_submode"]))
        if kind == "image":
            bits.append(str(params.get("megapixels", "")) + "MP")
        if kind == "imgswap":
            bits.append(str(params.get("model") or "")[:24])
            bits.append(str(params.get("megapixels", "")) + "MP")
            bits.append("遮罩" if str(params.get("mask_path") or "").strip() else "整圖")
        if kind == "upscale":
            bits.append(str(params.get("upscaler") or "relayvsr"))
        if kind == "vid2txt":
            bits.append(Path(str(params.get("video_path") or "")).name[:36])
            bits.append(f"{params.get('duration') or '?'}s")
            return pre + " · ".join(str(b) for b in bits if b)
        if kind == "dlurl":
            bits.append(str(params.get("url") or "")[:60])
            bits.append("→ " + str(params.get("dest") or "downloads"))
            return pre + " · ".join(str(b) for b in bits if b)
        if kind == "shotsplit":
            bits.append(Path(str(params.get("video_path") or "")).name[:40])
            bits.append(f"門檻 {params.get('threshold') or 0.30}")
            return pre + " · ".join(str(b) for b in bits if b)
        if kind == "clipsplit":
            bits.append(Path(str(params.get("video_path") or "")).name[:36])
            bits.append(f"{len(params.get('clips') or [])} 段")
            return pre + " · ".join(str(b) for b in bits if b)
        if kind == "imgedit":
            bits.append(Path(str(params.get("image_path") or "")).name[:40])
            bits.append("→ " + str(params.get("ext") or "png"))
            return pre + " · ".join(str(b) for b in bits if b)
        if kind == "colormatch":
            bits.append("強度 " + str(int(float(params.get("strength") or 1) * 100)) + "%")
            bits.append(Path(str(params.get("input_path") or "")).name[:40])
            return pre + " · ".join(str(b) for b in bits if b)
        if kind == "comfy":
            bits.append(str(params.get("workflow") or "?"))
            bits.append(Path(str(params.get("image_path") or "")).name[:32])
            return pre + " · ".join(str(b) for b in bits if b)
        if kind == "depth":
            bits.append(Path(str(params.get("input_path") or "")).name[:36])
            bits.append(f"{params.get('frames') or '?'} 幀")
            bits.append(str(params.get("model") or "").split("/")[-1][:28])
            return pre + " · ".join(str(b) for b in bits if b)
        if kind == "request":
            bits.append("latent")
        bits.append(f"seed {params.get('seed', -1)}")
        if int(params.get("batch_count") or 1) > 1:
            bits.append(f"batch x{params['batch_count']}")
        return pre + " · ".join(str(b) for b in bits if b)

    # ---------------- 控制 ----------------
    def set_paused(self, paused: bool) -> bool:
        with self.cond:
            self.paused = bool(paused)
            self.cond.notify_all()
            return self.paused

    def reorder(self, task_id: str, direction: str) -> bool:
        with self.cond:
            if task_id not in self.pending:
                return False
            i = self.pending.index(task_id)
            j = max(0, min(len(self.pending) - 1, i + (-1 if direction == "up" else 1)))
            if i == j:
                return False
            self.pending[i], self.pending[j] = self.pending[j], self.pending[i]
            return True

    def cancel(self, task_id: str) -> bool:
        with self.lock:
            t = self.tasks.get(task_id)
            if not t:
                return False
            if t["status"] == "queued":
                t["status"] = "cancelled"
                t["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                if task_id in self.pending:
                    self.pending.remove(task_id)
                snap = dict(t)
            elif task_id == self.current_id and self.current_proc is not None:
                try:
                    self.current_proc.terminate()
                except Exception:
                    pass
                return True
            else:
                return False
        logdb.task_save(snap)
        logdb.log(snap.get("user", ""), "task", "cancel", f"{snap.get('kind')} · {snap.get('title')}")
        return True

    def delete_queued(self, task_id: str) -> bool:
        return self.cancel(task_id)

    def clear_history(self) -> int:
        with self.lock:
            n = 0
            for t in self.tasks.values():
                if t["status"] in ("done", "failed", "cancelled"):
                    t["status"] = "cleared"
                    n += 1
        logdb.clear_finished()
        return n

    # ---------------- 執行 ----------------
    def _loop(self) -> None:
        while True:
            task_id = None
            with self.cond:
                while True:
                    if self._stop:
                        return
                    if self.paused or not self.pending:
                        self.cond.wait(1.0)
                        continue
                    task_id = self.pending.pop(0)
                    t = self.tasks.get(task_id)
                    if t and t["status"] == "queued":
                        break
                    task_id = None
                t["status"] = "running"
                t["started_ts"] = time.time()
                t["started_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
                logdb.task_save(t)
            self._run(t)

    def _spawn_stream(self, task: dict[str, Any], cmd: list[str], log_path: Path,
                      env: dict[str, str]) -> int:
        with log_path.open("wb") as logfh:
            try:
                proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except Exception as exc:
                task["tail"].append(f"[kietela] spawn error: {exc}")
                task["error"] = f"啟動失敗: {exc}"
                return -1
            with self.lock:
                self.current_proc = proc
                self.current_id = task["id"]
            buf = b""
            try:
                while True:
                    chunk = proc.stdout.read(4096) if proc.stdout else b""
                    if not chunk:
                        break
                    buf += chunk
                    while b"\n" in buf:
                        line_b, buf = buf.split(b"\n", 1)
                        line = line_b.decode("utf-8", "replace").rstrip("\r")
                        logfh.write((line + "\n").encode("utf-8"))
                        logfh.flush()
                        task["tail"].append(line)
                        self._parse_progress(task, line)
                proc.wait()
            except Exception as exc:
                task["tail"].append(f"[kietela] stream error: {exc}")
                try:
                    proc.kill()
                except Exception:
                    pass
            finally:
                with self.lock:
                    self.current_proc = None
                    self.current_id = None
            return proc.returncode

    @staticmethod
    def _parse_progress(task: dict[str, Any], line: str) -> None:
        m = re.search(r"step\s+(\d+)\s*/\s*(\d+)", line, re.I)
        if m:
            cur, tot = int(m.group(1)), int(m.group(2))
            task["progress_text"] = f"step {cur}/{tot} ({cur * 100 // max(tot, 1)}%)"
            return
        m = re.search(r"(\d+(?:\.\d+)?)%", line)
        if m:
            task["progress_text"] = line.strip()[:120]

    def _run(self, task: dict[str, Any]) -> None:
        kind = task["kind"]
        params = dict(task["params"])
        # 官方不相容矩陣 + 新引擎功能警告(寫進任務 log,不阻擋執行)
        try:
            for warn in engine.validate_params(kind, params):
                task["tail"].append(f"[kietela] ⚠ {warn}")
        except Exception:
            pass
        try:
            if kind in ("video", "image", "imgswap", "swap"):
                self._run_render(task, params, kind)
            elif kind == "vid2txt":
                self._run_vid2txt(task, params)
            elif kind == "dlurl":
                self._run_dlurl(task, params)
            elif kind == "shotsplit":
                self._run_shotsplit(task, params)
            elif kind == "clipsplit":
                self._run_clipsplit(task, params)
            elif kind == "imgedit":
                self._run_imgedit(task, params)
            elif kind == "upscale":
                self._run_upscale(task, params)
            elif kind == "colormatch":
                self._run_colormatch(task, params)
            elif kind == "depth":
                self._run_depth(task, params)
            elif kind == "comfy":
                self._run_comfy(task, params)
            elif kind == "request":
                self._run_request(task, params)
            elif kind == "frame":
                self._run_frame(task, params)
            elif kind == "refmod":
                self._run_refmod(task, params)
            elif kind == "quantize":
                self._run_quantize(task, params)
            elif kind == "download":
                self._run_download(task, params)
            elif kind == "raw":
                self._run_raw(task, params)
        except Exception as exc:  # 兜底:任何 runner 異常都標記 failed
            task["status"] = "failed"
            task["error"] = str(exc)
        finally:
            task["elapsed_sec"] = round(time.time() - task.get("started_ts", time.time()), 1)
            task["finished_at"] = time.strftime("%Y-%m-%d %H:%M:%S")
            logdb.task_save(task)
            st = task.get("status")
            who = task.get("user", "")
            if st == "done":
                logdb.log(who, "task", "done",
                          f"{task['kind']} · {task.get('out_rel') or task['title']} · {_fmt_elapsed(task.get('elapsed_sec'))}")
            elif st == "cancelled":
                logdb.log(who, "task", "cancel", f"{task['kind']} · {task['title']}")
            else:
                task["status"] = st if st in ("failed", "cancelled") else "failed"
                logdb.log(who, "task", "failed",
                          f"{task['kind']} · {task['title']} · {str(task.get('error') or '')[:200]}", "error")
            # Comfy「生成完成即時釋放資源」:設定 ON 時,每次任務收尾(成功/失敗/取消)都要求 Comfy /free。
            # 背景執行緒、絕不阻塞或影響任務結果。
            try:
                if st in ("done", "failed", "cancelled"):
                    from . import comfy as _comfy
                    _comfy.release_if_enabled()
            except Exception:
                pass

    # ---- render runners ----
    def _run_render(self, task: dict[str, Any], params: dict[str, Any], kind: str) -> None:
        prompt = str(params.get("prompt") or "").strip()
        if kind == "imgswap" and not prompt:
            prompt = (IMGSWAP_DEFAULT_PROMPT_MASK if str(params.get("mask_path") or "").strip()
                      else IMGSWAP_DEFAULT_PROMPT)
            task["tail"].append("[kietela] 提示詞空白 → 使用預設換人提示(可在工具台生成換人詞)")
        if not prompt:
            task["status"] = "failed"
            task["error"] = "提示詞不可為空"
            return
        out_dir = {"video": VIDEOS_DIR, "image": IMAGES_DIR, "imgswap": IMGSWAP_DIR,
                   "swap": SWAPS_DIR}[kind]
        ext = ".png" if kind in ("image", "imgswap") else ".mp4"
        stem = (("imgswap_" if kind == "imgswap" else "img_" if kind == "image"
                else "swap_" if kind == "swap" else "vid_") + task["id"])
        out_path = out_dir / f"{stem}{ext}"
        prompt_file = CACHE_DIR / f"prompt_{task['id']}.txt"
        neg_file = CACHE_DIR / f"neg_{task['id']}.txt"
        prompt_file.write_text(prompt, encoding="utf-8")
        neg = str(params.get("prompt_neg") or "").strip()
        if neg:
            neg_file.write_text(neg, encoding="utf-8")
        if kind == "image":
            cmd, meta = engine.build_image_cmd(params, str(prompt_file), str(neg_file), out_path)
        elif kind == "imgswap":
            params = imgswap.normalize_params(params)  # MCP/舊前端可能沒帶 _model
            cmd, meta = imgswap.build_cmd(params, str(prompt_file), str(neg_file), out_path)
        elif kind == "swap":
            cmd, meta = engine.build_swap_cmd(params, str(prompt_file), str(neg_file), out_path)
        else:
            cmd, meta = engine.build_video_cmd(params, str(prompt_file), str(neg_file), out_path)
        task["cmd_display"] = engine.display_cmd(cmd)
        task["params_display"] += (f" · {meta.get('size', '')} · {meta.get('frames', '')}幀"
                                   if kind != "image" else f" · {meta.get('size', '')}")
        if kind == "video" and str(params.get("latent_upscaler") or "").strip().lower() not in ("", "off"):
            try:  # 任務列表直接標出二采預期輸出(完成後明細顯示實際尺寸)
                _lt = engine.latent_expected_target(params, str(meta.get("size") or ""))
                if _lt:
                    task["params_display"] += f" · 二采→{_lt}"
            except Exception:
                pass
        if kind == "imgswap":
            task["params_display"] += (f" · {meta.get('model_label', '')}"
                                       + (" · 遮罩" if meta.get("mask") else " · 整圖"))
        log_path = LOGS_DIR / f"{task['id']}.log"
        rc = self._spawn_stream(task, cmd, log_path, engine.engine_env(params=params))
        if task.get("error"):
            task["status"] = "failed"
            return
        guides_batch = bool(str(params.get("guides_file") or "").strip())
        if guides_batch:
            # 官方 --guides 批次:每條 guide 一個輸出到資料夾,rc=0 即完成
            if rc == 0:
                task["status"] = "done"
                task["out_rel"] = f"({kind}s/ 資料夾批次輸出)"
                task["progress_text"] = "批次完成"
            else:
                task["status"] = "failed"
                tail = [ln for ln in task["tail"] if ln.strip()][-6:]
                task["error"] = f"引擎結束 (rc={rc}): " + " | ".join(tail)[:400] if rc >= 0 else "啟動失敗"
            return
        if rc == 0 and out_path.is_file():
            self._finish_done(task, params, out_path, meta, kind)
        else:
            task["status"] = "failed"
            tail = [ln for ln in task["tail"] if ln.strip()][-6:]
            task["error"] = (f"引擎結束 (rc={rc}): " + " | ".join(tail)[:400] if rc >= 0
                             else "找不到輸出檔")

    @staticmethod
    def _finish_done(task: dict[str, Any], params: dict[str, Any], out_path: Path,
                     meta: dict[str, Any], kind: str) -> None:
        rel = f"{kind}s/{out_path.name}" if kind != "video" else f"videos/{out_path.name}"
        meta_full = {
            "task_id": task["id"], "kind": kind, "prompt": str(params.get("prompt") or ""),
            "prompt_neg": str(params.get("prompt_neg") or ""),
            # 具體 TELA 指令原樣入檔:成片明細可直接複製重現(含 --prompt @檔 路徑)
            "cmd": task.get("cmd_display") or "",
            "params": params, "computed": meta,
            "engine": {"version": engine.engine_version(), "exe": get_config().get("engine_path")},
            "created": task["created"], "finished": task.get("finished_at") or time.strftime("%Y-%m-%d %H:%M:%S"),
            "elapsed_sec": task.get("elapsed_sec") or round(time.time() - task.get("started_ts", time.time()), 1),
            "returncode": 0,
            "gpu": engine.gpu_quick().get("name", ""),
        }
        try:  # 實際輸出尺寸 + 二采摘要入檔(作品明細直接可讀)
            _act = engine.probe_media_size(str(out_path))
            if _act:
                meta_full["actual"] = {"width": _act[0], "height": _act[1]}
            _note = engine.latent_note(params, _act)
            if _note:
                meta_full["latent_note"] = _note
        except Exception:
            pass
        (out_path.parent / (out_path.stem + ".meta.json")).write_text(
            json.dumps(meta_full, ensure_ascii=False, indent=2), encoding="utf-8")
        kind_dir = {"video": "videos", "image": "images", "imgswap": "imgswaps",
                    "swap": "swaps"}[kind]
        userdata.register_work(kind_dir, out_path.name, task.get("user") or "")
        try:  # 作品自動複製進使用者媒體庫 Output/(各使用者獨立,互不通用)
            library.media_import_work(task.get("user") or "", out_path)
        except Exception:
            pass
        task["status"] = "done"
        task["out_rel"] = f"{kind_dir}/{out_path.name}"
        task["progress_text"] = f"完成 · {_fmt_elapsed(task.get('elapsed_sec'))}"
        if kind == "video":  # 預建作品庫/工具台縮圖(背景轉檔,不阻斷任務收尾)
            threading.Thread(target=lambda: library.ensure_thumb(kind_dir, out_path.name),
                             daemon=True).start()

    # ---- colormatch runner(純後製:banded Lab 校準 + 漂移制動,不佔 GPU) ----
    def _run_colormatch(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        inp = str(params.get("input_path") or "").strip()
        if not inp or not Path(inp).is_file():
            task["status"] = "failed"
            task["error"] = f"找不到輸入檔: {inp}"
            return
        from . import colormatch
        out_path = COLORMATCH_DIR / f"cm_{task['id']}.mp4"
        task["params_display"] += f" · {Path(inp).name}"
        task["progress_text"] = "統計分析中…"

        def prog(frac: float, txt: str) -> None:
            task["progress_text"] = f"色彩校準 {int(frac * 100)}% {txt}"
        try:
            info = colormatch.run(inp, str(out_path),
                                  strength=float(params.get("strength") or 1.0),
                                  crf=int(get_config().get("crf") or 16), progress=prog)
        except Exception as exc:
            task["status"] = "failed"
            task["error"] = f"校準失敗: {exc}"
            return
        if not out_path.is_file():
            task["status"] = "failed"
            task["error"] = "找不到輸出檔(ffmpeg 中斷)"
            return
        task["status"] = "done"
        task["out_rel"] = f"colormatch/{out_path.name}"
        task["progress_text"] = f"完成 · 最大漂移 {info.get('drift_before')}→{info.get('drift_after')}"
        (out_path.parent / (out_path.stem + ".meta.json")).write_text(
            json.dumps({"task_id": task["id"], "kind": "colormatch", "computed": info,
                        "params": params, "created": task["created"],
                        "finished": time.strftime("%Y-%m-%d %H:%M:%S")},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        userdata.register_work("colormatch", out_path.name, task.get("user") or "")
        threading.Thread(target=lambda: library.ensure_thumb("colormatch", out_path.name),
                         daemon=True).start()

    # ---- depth runner(視頻轉深度:CPU torch 推理,不佔 GPU、不需 tela 引擎) ----
    def _run_depth(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        from . import depth
        log_path = LOGS_DIR / f"{task['id']}.log"
        inp = str(params.get("input_path") or "").strip()
        if not inp or not Path(inp).is_file():
            task["status"] = "failed"
            task["error"] = f"找不到輸入檔: {inp}"
            return
        cfg = get_config()
        out_path = DEPTH_DIR / f"depth_{task['id']}.mp4"
        task["params_display"] += f" · {Path(inp).name}"
        task["cmd_display"] = (f"depth: ffmpeg rawvideo → Depth-Anything ({params.get('model') or cfg.get('depth_model')}) "
                               f"→ x264 {out_path.name}")
        task["progress_text"] = "讀取規格…"

        def prog(frac: float, txt: str) -> None:
            task["progress_text"] = f"深度 {int(frac * 100)}% {txt}"
            try:
                with log_path.open("a", encoding="utf-8") as fh:
                    fh.write(f"[kietela] {txt}\n")
            except Exception:
                pass

        try:
            info = depth.run(
                inp, str(out_path),
                model=str(params.get("model") or cfg.get("depth_model") or ""),
                res=int(params.get("res") or cfg.get("depth_input_res") or 518),
                every=int(params.get("every") or cfg.get("depth_every") or 1),
                smooth=bool(params.get("smooth", cfg.get("depth_smooth", True))),
                align=bool(params.get("align", cfg.get("depth_align_pct", True))),
                crf=int(cfg.get("crf") or 16),
                max_frames=int(params.get("max_frames") or cfg.get("depth_max_frames") or 0),
                progress=prog)
        except Exception as exc:
            task["status"] = "failed"
            task["error"] = f"視頻轉深度失敗: {exc}"[:400]
            return
        task["status"] = "done"
        task["out_rel"] = f"depth/{out_path.name}"
        task["progress_text"] = (f"完成 · {info['frames']} 幀 · {info['width']}x{info['height']} · "
                                 f"{info['seconds']}s")
        (out_path.parent / (out_path.stem + ".meta.json")).write_text(
            json.dumps({"task_id": task["id"], "kind": "depth", "computed": info,
                        "params": params, "created": task["created"],
                        "finished": time.strftime("%Y-%m-%d %H:%M:%S")},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        task["computed"] = dict(info)
        userdata.register_work("depth", out_path.name, task.get("user") or "")
        try:
            library.media_import_work(task.get("user") or "", out_path)
        except Exception:
            pass
        threading.Thread(target=lambda: library.ensure_thumb("depth", out_path.name),
                         daemon=True).start()

    # ---- comfy 工作流 runner(送到 Comfy 伺服器;本機不佔 VRAM) ----
    def _run_comfy(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        from . import comfy, comfyflow
        log_path = LOGS_DIR / f"{task['id']}.log"
        wid = str(params.get("workflow") or "").strip()
        if not wid:
            task["status"] = "failed"
            task["error"] = "沒有指定工作流"
            return
        serv = comfy.resolve(str(params.get("sid") or ""))
        if not serv:
            task["status"] = "failed"
            task["error"] = "沒有可用的 Comfy 伺服器(請在 系統設置 › 🧩 Comfy 登記)"
            return
        base = comfy.base_url(serv)
        img = str(params.get("image_path") or "").strip()
        title = str(params.get("title") or f"Comfy {wid}")
        task["cmd_display"] = f"comfy: {base} · {wid} · POST /prompt"
        task["progress_text"] = "連線 Comfy…"

        def logln(line: str) -> None:
            task["tail"].append(line)
            try:
                with log_path.open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except Exception:
                pass

        def prog(frac: float, txt: str) -> None:
            task["progress_text"] = f"{int(frac * 100)}% {txt}"
            logln(f"[comfy] {txt}")

        # 參數:前端送的 values({param_id: 值})。image 類由 image_path 覆蓋。
        values = dict(params.get("values") or {})
        if img:
            if not Path(img).is_file():
                task["status"] = "failed"
                task["error"] = f"找不到輸入圖: {img}"
                return
            task["params_display"] += f" · {Path(img).name}"
        prefix = f"kietela_{task['id']}"
        try:
            prog(0.02, f"伺服器:{serv['name']} · {base}")
            pf = comfyflow.preflight(base, wid)
            if pf.get("error"):
                task["status"] = "failed"
                task["error"] = pf["error"][:500]
                return
            if not pf.get("ok"):
                miss_n = [f"{m['class']}(#{m['node']})" for m in pf.get("missing_nodes", [])]
                miss_m = [m.get("file") for m in pf.get("missing_models", [])]
                for x in miss_n:
                    logln(f"[comfy] ❌ 缺少節點:{x}")
                for m in pf.get("missing_models", []):
                    logln(f"[comfy] ❌ 缺少模型:{m.get('label')} = {m.get('file')}"
                          + (f"(可選:{', '.join(m.get('available') or [])})" if m.get("available") else ""))
                parts = []
                if miss_n:
                    parts.append("缺自訂節點: " + ", ".join(miss_n))
                if miss_m:
                    parts.append("缺模型檔: " + ", ".join(str(x) for x in miss_m))
                task["status"] = "failed"
                task["error"] = "Comfy 前置檢查失敗 —— " + "; ".join(parts)[:600]
                task["comfy_preflight"] = pf
                return
            res = comfyflow.run_workflow(
                base, wid, values, image_path=img, progress=prog,
                color_mode=str(params.get("color_mode") or "keep"),
                sharpen=float(params.get("sharpen") if params.get("sharpen") is not None else 28.0),
                timeout=float(params.get("timeout") or 900.0), keep_prefix=prefix)
        except Exception as exc:
            task["status"] = "failed"
            task["error"] = f"Comfy 執行失敗: {exc}"[:500]
            return
        files = [f for f in (res.get("files") or []) if Path(f).is_file()]
        if not files:
            task["status"] = "failed"
            task["error"] = "Comfy 沒有回傳可用的圖片"
            return
        first = Path(files[0])
        task["status"] = "done"
        task["out_rel"] = f"comfy/{first.name}"
        task["progress_text"] = f"完成 · {len(files)} 張"
        task["computed"] = {"files": [f"comfy/{Path(f).name}" for f in files],
                            "prompt_id": res.get("prompt_id"),
                            "workflow": wid, "server": base}
        (first.parent / (first.stem + ".meta.json")).write_text(
            json.dumps({"task_id": task["id"], "kind": "comfy", "workflow": wid,
                        "computed": task["computed"], "values": res.get("values"),
                        "params": params, "created": task["created"],
                        "finished": time.strftime("%Y-%m-%d %H:%M:%S")},
                       ensure_ascii=False, indent=2), encoding="utf-8")
        for f in files:
            try:
                userdata.register_work("comfy", Path(f).name, task.get("user") or "")
                library.media_import_work(task.get("user") or "", Path(f))
            except Exception:
                pass
        try:
            library.ensure_thumb("comfy", first.name)
        except Exception:
            pass

    # ---- upscale / request runners(官方 10d 放大、潜空间 --request) ----
    def _run_upscale(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        inp = str(params.get("input_path") or "").strip()
        if not inp or not Path(inp).is_file():
            task["status"] = "failed"
            task["error"] = f"找不到輸入檔: {inp}"
            return
        src = Path(inp)
        ext = src.suffix.lower() if src.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp", ".bmp") else ".mp4"
        out_path = UPSCALE_DIR / f"up_{task['id']}{ext}"
        cmd, meta = engine.build_upscale_cmd(params, out_path)
        task["cmd_display"] = engine.display_cmd(cmd)
        task["params_display"] += f" · {src.name} · {meta.get('upscaler', '')}"
        log_path = LOGS_DIR / f"{task['id']}.log"
        rc = self._spawn_stream(task, cmd, log_path, engine.engine_env(params=params))
        if task.get("error"):
            task["status"] = "failed"
            return
        if rc == 0 and out_path.is_file():
            task["status"] = "done"
            task["out_rel"] = f"upscale/{out_path.name}"
            task["progress_text"] = f"完成 → {out_path.name}"
            (out_path.parent / (out_path.stem + ".meta.json")).write_text(
                json.dumps({"task_id": task["id"], "kind": "upscale", "computed": meta,
                            "cmd": task.get("cmd_display") or "",
                            "params": params, "created": task["created"],
                            "finished": time.strftime("%Y-%m-%d %H:%M:%S")},
                           ensure_ascii=False, indent=2), encoding="utf-8")
            userdata.register_work("upscale", out_path.name, task.get("user") or "")
        else:
            task["status"] = "failed"
            tail = [ln for ln in task["tail"] if ln.strip()][-6:]
            task["error"] = (f"引擎結束 (rc={rc}): " + " | ".join(tail)[:400] if rc >= 0
                             else "找不到輸出檔")
            try:  # v0.5.18 無 -i/--upscaler:給出可操作的升級提示而非 usage 原文
                head = log_path.read_text(encoding="utf-8", errors="replace")[:4000] if log_path.is_file() else ""
            except Exception:
                head = ""
            if "unexpected -i" in head or ("usage: tela render" in head and "--upscaler" not in head):
                task["error"] = ("目前引擎不支援超分(-i/--upscaler 為 v0.5.19+ 新功能):"
                                 "請到「系統設置 › 🔄 更新」執行「⬇ 直接更新引擎」後重試") + \
                                "(原始錯誤:" + task["error"][:160] + ")"

    def _run_request(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        req = str(params.get("request_file") or "").strip()
        if not req or not Path(req).is_file():
            task["status"] = "failed"
            task["error"] = f"找不到 request 檔: {req}"
            return
        lat_dir = OUTPUT_DIR / "latents"
        lat_dir.mkdir(parents=True, exist_ok=True)
        out_name = str(params.get("output_name") or f"latent_{task['id']}.safetensors")
        out_path = lat_dir / Path(out_name).name
        cmd, meta = engine.build_request_cmd(params, out_path)
        task["cmd_display"] = engine.display_cmd(cmd)
        log_path = LOGS_DIR / f"{task['id']}.log"
        rc = self._spawn_stream(task, cmd, log_path, engine.engine_env(params=params))
        if task.get("error"):
            task["status"] = "failed"
            return
        if rc == 0 and out_path.is_file():
            task["status"] = "done"
            task["out_rel"] = f"latents/{out_path.name}"
            task["progress_text"] = f"潜空间輸出 → {out_path.name}"
        else:
            task["status"] = "failed"
            tail = [ln for ln in task["tail"] if ln.strip()][-6:]
            task["error"] = (f"引擎結束 (rc={rc}): " + " | ".join(tail)[:400] if rc >= 0
                             else "找不到輸出檔")

    # ---- 視頻轉文字(VID2TXT:純 CPU 抽格 + 外部 LLM;不佔 GPU) ----
    def _run_vid2txt(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        from . import vid2txt
        from . import llm as _llm
        cfg = get_config()
        log_path = LOGS_DIR / f"{task['id']}.log"
        task["progress_text"] = "讀取影片規格…"

        def logln(line: str) -> None:
            task["tail"].append(line)
            try:
                with log_path.open("a", encoding="utf-8") as fh:
                    fh.write(line + "\n")
            except Exception:
                pass
            self._parse_progress(task, line)

        user_text = str(params.get("text_content") or "").strip()
        vp = str(params.get("video_path") or "").strip()
        try:
            if vp and Path(vp).is_file():
                info = vid2txt.probe_video(vp)
            elif user_text:
                # 純文字模式:沒有影片 → 依文字時間標記推片長(fallback 5s)
                segs0 = vid2txt.text_to_segments(user_text)
                dur = max((float(s.get("t_end") or 0) for s in segs0), default=0) or 5.0
                info = {"path": "", "w": 0, "h": 0, "fps": 24.8, "duration": round(dur, 2),
                        "frames": int(round(dur * 24.8)), "has_audio": True, "aspect": "16:9"}
            else:
                raise RuntimeError("找不到影片: " + (vp or "(空)"))
        except Exception as exc:
            task["status"] = "failed"
            task["error"] = str(exc)
            return
        task["params"]["duration"] = info["duration"]
        task["cmd_display"] = (f"ffprobe {(Path(info['path']).name if info['path'] else '(text)')} · {info['w']}x{info['h']} · "
                               f"{info['fps']}fps · {info['duration']}s · "
                               f"{'有音軌' if info['has_audio'] else '無音軌'}")
        logln(f"[kietela] 規格: {info['w']}x{info['h']} {info['fps']}fps {info['duration']}s "
              f"音軌={'yes' if info['has_audio'] else 'no'}")

        profile = str(params.get("profile_id") or "")
        max_frames = int(params.get("max_frames") or cfg.get("vid2txt_max_frames") or 12)
        window_s = float(params.get("window_seconds") or cfg.get("vid2txt_window_seconds") or 5.0)
        brief = bool(params.get("brief") or cfg.get("vid2txt_brief"))
        style = str(params.get("style") or "").strip()
        keep_audio = bool(params.get("keep_audio", True))

        samples: list[Path] = []
        try:
            if user_text:
                segments = vid2txt.text_to_segments(user_text)
                logln("[kietela] 使用已提供的文字描述(不抽格)")
            else:
                task["progress_text"] = "抽取影格…"
                pts = vid2txt.plan_sample_points(info, max_frames, window_s)
                got = vid2txt.extract_samples(info["path"], pts)
                samples = [p for _, p in got]
                logln(f"[kietela] 抽樣 {len(got)} 幀: " + ", ".join(f"{t:.1f}s" for t, _ in got))
                task["progress_text"] = f"視覺 LLM 逐段描述({len(got)} 幀)…"
                segments = vid2txt.analyze_batch(got, info, profile, window_s, brief)
            if not segments:
                task["status"] = "failed"
                task["error"] = "LLM 沒有回傳可解析的分段(請確認視覺模型設定/額度)"
                return
            task["progress_text"] = "彙總六段式 + 分窗…"
            logln(f"[kietela] 分段 {len(segments)} 個")
            win_prompt = vid2txt.build_text(segments, info, style=style, keep_audio=keep_audio)
            windows = int(win_prompt["beats"])
            refs = "\n".join(
                f"{vid2txt._fmt_t(float(s.get('t_start') or 0))}–{vid2txt._fmt_t(float(s.get('t_end') or 0))}: "
                f"{str(s.get('summary') or '').strip() or '(片段)'}"
                for s in segments) or "(無)"
            raw_desc = "\n".join(
                f"[{vid2txt._fmt_t(float(s.get('t_start') or 0))}-{vid2txt._fmt_t(float(s.get('t_end') or 0))}] "
                f"{json.dumps(s, ensure_ascii=False)}" for s in segments)
            task["progress_text"] = "LLM 寫入最終提示詞(含中文譯本)…"
            logln(f"[kietela] 調用 LLM 彙總(mode=vid2txt windows={windows})")
            out = _llm.optimize_prompt(raw_desc, "vid2txt", profile, refs, "(無)",
                                       info["duration"], beats=1,
                                       extra={"windows": windows, "window_seconds": window_s})
            parts = re.split(r"\n?\s*={2,}\s*ZH\s*={2,}\s*\n?", out or "", maxsplit=1, flags=re.I)
            en = (parts[0] or "").strip()
            zh = (parts[1] or "").strip() if len(parts) > 1 else ""
            final_prompt = en or win_prompt["prompt"]
            structure = dict(win_prompt["structure"])
            structure["llm_mode"] = "vid2txt"
            structure["final_prompt_chars"] = len(final_prompt)
            path = vid2txt.save_outputs(task["id"], final_prompt, zh, structure)
            try:
                library.media_import_work(task.get("user") or "", path)
            except Exception:
                pass
            task["status"] = "done"
            task["out_rel"] = f"vid2txt/{path.name}"
            task["progress_text"] = f"完成 · {windows} 窗 · {len(final_prompt)} 字"
            (path.parent / (path.stem + ".meta.json")).write_text(
                json.dumps({"task_id": task["id"], "kind": "vid2txt", "video": info,
                            "params": params,
                            "computed": {"windows": windows, "segments": len(segments),
                                         "chars": len(final_prompt), "zh": bool(zh),
                                         "sample_frames": len(samples)},
                            "created": task["created"],
                            "finished": time.strftime("%Y-%m-%d %H:%M:%S")},
                           ensure_ascii=False, indent=2), encoding="utf-8")
            task["computed"] = {"windows": windows, "segments": len(segments),
                                "chars": len(final_prompt), "zh": bool(zh),
                                "prompt": final_prompt, "zh_prompt": zh,
                                "structure": structure}
        except Exception as exc:
            task["status"] = "failed"
            task["error"] = f"視頻轉文字失敗: {exc}"[:400]
        finally:
            for f in samples:
                try:
                    f.unlink(missing_ok=True)
                except Exception:
                    pass

    # ---- 影片下載(YT/其他站點;純網路+ffmpeg,不佔 GPU) ----
    def _run_dlurl(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        from . import ytdl
        task["progress_text"] = "解析 URL…"
        log_path = LOGS_DIR / f"{task['id']}.log"

        def logln(line: str) -> None:
            task["tail"].append(str(line)[:400])
            try:
                with log_path.open("a", encoding="utf-8") as fh:
                    fh.write(str(line) + "\n")
            except Exception:
                pass

        try:
            meta = ytdl.probe(str(params.get("url") or ""), str(params.get("js_runtime") or ""))
            task["params"]["title"] = meta.get("title") or task.get("title")
            task["params"]["duration"] = meta.get("duration")
            task["cmd_display"] = (f"yt-dlp {meta.get('extractor') or ''} · {meta.get('max_height') or '?'}p · "
                                   f"{meta.get('duration') or '?'}s · {meta.get('title') or ''}")
            logln(f"[kietela] {meta.get('title')} ({meta.get('duration')}s, 最高 {meta.get('max_height')}p)")
        except Exception as exc:
            task["status"] = "failed"
            task["error"] = f"解析失敗: {exc}"
            return
        try:
            res = ytdl.run(task, str(params.get("url") or ""), str(params.get("dest") or "downloads"),
                           str(params.get("format") or "best"),
                           playlist=bool(params.get("playlist")),
                           subtitle=bool(params.get("subtitle")),
                           cookie_file=str(params.get("cookie_file") or ""),
                           proxy=str(params.get("proxy") or ""),
                           js_runtime=str(params.get("js_runtime") or ""))
        except Exception as exc:
            task["status"] = "failed"
            task["error"] = str(exc)[:400]
            return
        files = res.get("files") or []
        for fp in files:
            try:
                userdata.register_work(str(params.get("dest") or "downloads").strip("/"),
                                       Path(fp).name, task.get("user") or "")
            except Exception:
                pass
        if not files:
            task["status"] = "failed"
            task["error"] = "下載結束但找不到輸出檔(檢查資料夾權限/磁碟)"
            return
        info = ytdl.clip_info(task, files)
        task["status"] = "done"
        rel_dir = str(params.get("dest") or "downloads").strip("/")
        main = Path(files[0]).name
        task["out_rel"] = f"{rel_dir}/{main}"
        task["progress_text"] = f"完成 · {info.get('w') or '?'}×{info.get('h') or '?'} · " + \
                                ", ".join(f"{s['name'][:40]} ({s['mb']}MB)" for s in res.get("sizes", [])[:2])
        task["computed"] = {"title": res.get("title") or meta.get("title"), "dest": res.get("dest"),
                            "dest_rel": rel_dir, "files": res.get("sizes") or [],
                            "w": info.get("w"), "h": info.get("h"),
                            "duration": info.get("duration"), "format": res.get("format")}
        try:
            library.media_import_work(task.get("user") or "", Path(files[0]))
        except Exception:
            pass
        logln(f"[kietela] 完成 → {res.get('dest')} ({len(files)} 檔)")

    # ---- 鏡頭拆分(SHOT SPLIT:場景切換偵測 + 逐鏡輸出;純 CPU,不佔 GPU) ----
    def _run_shotsplit(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        from . import shots
        log_path = LOGS_DIR / f"{task['id']}.log"

        def logln(line: str) -> None:
            task["tail"].append(str(line)[:400])
            try:
                with log_path.open("a", encoding="utf-8") as fh:
                    fh.write(str(line) + "\n")
            except Exception:
                pass

        try:
            res = shots.run(task, params)
        except Exception as exc:
            task["status"] = "failed"
            task["error"] = f"鏡頭拆分失敗: {exc}"[:400]
            return
        shots_list = res.get("shots") or []
        info = res.get("info") or {}
        group = res.get("rel") or task["id"]
        for sh in shots_list:
            try:
                userdata.register_work(f"shots/{group}", sh["file"], task.get("user") or "")
            except Exception:
                pass
        task["status"] = "done"
        task["out_rel"] = f"shots/{group}/shot_001.mp4"
        task["progress_text"] = (f"完成 · {len(shots_list)} 鏡 · {info.get('duration')}s → shots/{group}/")
        task["computed"] = {"shots": shots_list, "group": group, "info": info,
                            "threshold": params.get("threshold"),
                            "codec": params.get("codec") or "h264",
                            "count": len(shots_list)}
        logln(f"[kietela] 完成 {len(shots_list)} 鏡 → shots/{group}/")
        # 背景建縮圖(作品庫「鏡頭組」卡片用)
        def _thumbs() -> None:
            for sh in shots_list[:80]:
                try:
                    library.ensure_thumb(f"shots/{group}", sh["file"])
                except Exception:
                    pass
        threading.Thread(target=_thumbs, daemon=True).start()

    # ---- 視頻裁切(多段剪切 → 各段獨立保存;純 CPU,不佔 GPU) ----
    def _run_clipsplit(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        from . import clips as clips_mod
        log_path = LOGS_DIR / f"{task['id']}.log"

        def logln(line: str) -> None:
            task["tail"].append(str(line)[:400])
            try:
                with log_path.open("a", encoding="utf-8") as fh:
                    fh.write(str(line) + chr(10))
            except Exception:
                pass

        try:
            res = clips_mod.run(task, params)
        except Exception as exc:
            task["status"] = "failed"
            task["error"] = f"裁切失敗: {exc}"[:400]
            return
        group = res.get("rel") or task["id"]
        for c in res.get("clips") or []:
            try:
                userdata.register_work(f"clips/{group}", c["file"], task.get("user") or "")
            except Exception:
                pass
        task["status"] = "done"
        task["out_rel"] = f"clips/{group}/{res['clips'][0]['file']}"
        task["progress_text"] = (f"完成 · {len(res['clips'])} 段"
                                 + (f" · 合併 {res.get('merged')}" if res.get("merged") else ""))
        task["computed"] = {"clips": res["clips"], "group": group, "info": res.get("info"),
                            "merged": res.get("merged") or "", "count": len(res["clips"])}
        logln(f"[kietela] 完成 {len(res['clips'])} 段 → clips/{group}/")
        def _thumbs() -> None:
            for c in res["clips"][:80]:
                try:
                    library.ensure_thumb(f"clips/{group}", c["file"])
                except Exception:
                    pass
        threading.Thread(target=_thumbs, daemon=True).start()

    # ---- 圖片編輯(裁切/縮放/比例/旋轉;純 CPU) ----
    def _run_imgedit(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        from . import imgedit
        try:
            res = imgedit.run(task, params)
        except Exception as exc:
            task["status"] = "failed"
            task["error"] = f"圖片編輯失敗: {exc}"[:400]
            return
        group = res.get("rel") or task["id"]
        try:
            userdata.register_work(f"edits/{group}", res["file"], task.get("user") or "")
        except Exception:
            pass
        task["status"] = "done"
        task["out_rel"] = f"edits/{group}/{res['file']}"
        o = res["output"]
        task["progress_text"] = f"完成 · {o['w']}×{o['h']} · {o['mb']}MB"
        task["computed"] = {"output": o, "source": res["source"], "group": group,
                            "filter": res.get("filter")}
        try:
            library.media_import_work(task.get("user") or "", Path(res["dir"]) / res["file"])
        except Exception:
            pass

    # ---- 其它 runners ----    # ---- 其它 runners ----    # ---- 其它 runners ----
    def _run_frame(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        src = str(params.get("video_path") or "").strip()
        src_path = Path(src)
        if not src_path.is_file():
            task["status"] = "failed"
            task["error"] = f"找不到影片: {src}"
            return
        out_path = UPLOADS_OUT(params)
        # 相容舊版 ffmpeg(2013 前后無 -sseof):先 ffprobe 取時長、-ss 快seek 到接近尾;
        # 取不到時長則全解碼逐幀覆寫同一檔,停筆即尾幀。
        dur = 0.0
        try:
            pr = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                 "-of", "csv=p=0", str(src_path)],
                                capture_output=True, text=True, timeout=30, env=engine.engine_env())
            dur = float((pr.stdout or "").strip() or 0)
        except Exception:
            dur = 0.0
        if dur > 0.2:
            cmd = ["ffmpeg", "-y", "-ss", f"{max(0.0, dur - 0.1):.3f}", "-i", str(src_path),
                   "-frames:v", "1", "-update", "1", str(out_path)]
        else:
            cmd = ["ffmpeg", "-y", "-i", str(src_path), "-update", "1", str(out_path)]
        log_path = LOGS_DIR / f"{task['id']}.log"
        rc = self._spawn_stream(task, cmd, log_path, engine.engine_env())
        if rc == 0 and out_path.is_file():
            task["status"] = "done"
            task["out_rel"] = f"uploads/{out_path.name}"
            task["progress_text"] = f"尾幀 → {out_path.name}"
        else:
            task["status"] = "failed"
            task["error"] = f"ffmpeg rc={rc}"

    def _run_refmod(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        name = str(params.get("name") or f"refmod_{task['id']}").strip()
        cmd = engine.build_refmod_cmd(params, name)
        task["cmd_display"] = engine.display_cmd(cmd)
        log_path = LOGS_DIR / f"{task['id']}.log"
        rc = self._spawn_stream(task, cmd, log_path, engine.engine_env())
        if rc == 0:
            # 重烘焙:新檔覆蓋舊檔(改名時保留新檔,舊名刪除)
            replace = str(params.get("replace_name") or "").strip()
            if replace and replace != name:
                try:
                    cfg = get_config()
                    for root in (cfg.get("tela_models_dir"), cfg.get("models_dir")):
                        d = Path(root) / "refmods" if root else None
                        if not d or not d.is_dir():
                            continue
                        newf = d / f"{Path(name).name}.safetensors"
                        oldf = d / f"{Path(replace).name}.safetensors"
                        if newf.is_file() and not oldf.is_file():
                            newf.replace(oldf)
                            logger_note = f"replace → {replace}"
                            task["tail"].append(f"[kietela] RefMod 覆蓋舊檔: {replace}")
                            break
                except Exception:
                    pass
            task["status"] = "done"
            task["progress_text"] = f"RefMod 「{replace or name}」已編譯"
            task["out_rel"] = f"(models/refmods/{replace or name})"
            task["computed"] = {"name": replace or name}
            self._save_refmod_thumb(replace or name, params)
        else:
            task["status"] = "failed"
            tail = [ln for ln in task["tail"] if ln.strip()][-4:]
            task["error"] = f"tela refmod rc={rc}: " + " | ".join(tail)[:300]

    @staticmethod
    def _save_refmod_thumb(name: str, params: dict[str, Any]) -> None:
        """編譯成功:把第一張參考圖複製為 RefMod 縮圖(個人倉庫以縮圖顯示);
        並尽力用視覺模型生成一句外貌描述(多圖來源時全部一起送,最多 6 張,描述較全面),
        寫進 RefMod 檔案自身的 __metadata__.refmod_meta(image 成員的 description 欄,
        引擎預留的語義欄位),供「RefMod 換人」面板直接讀取。"""
        try:
            refs = params.get("ref_items") or ([params["ref"]] if params.get("ref") else [])
            imgs: list[Path] = []
            for rp in refs:
                p = Path(str(rp.get("path") if isinstance(rp, dict) else rp))
                if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                    imgs.append(p)
            if not imgs:
                return
            d = THUMBS_DIR / "refmods"
            d.mkdir(parents=True, exist_ok=True)
            (d / (Path(str(name)).name + ".jpg")).write_bytes(imgs[0].read_bytes())
            try:
                from . import llm
                q = ("These images are the identity reference(s) for one person in a video character swap. "
                     "Describe this person's appearance as ONE short English noun phrase suitable for a prompt: "
                     "apparent age range, gender, hairstyle and hair colour, facial hair if any, build, and visible clothing. "
                     "Output only the phrase — no sentence, no quotes, no preamble.")
                t = str(llm.analyze_media("", q, image_paths=[str(x) for x in imgs[:6]]) or "").strip().strip("\"'").split("\n")[0][:240]
                if t:
                    TaskQueue._write_refmod_desc(name, t)
            except Exception:
                pass  # 未配置視覺模型/分析失敗:不影響編譯,面板可事後按需提取
        except Exception:
            pass

    @staticmethod
    def _write_refmod_desc(name: str, desc: str) -> bool:
        """把外貌描述寫進 RefMod safetensors 標頭的 refmod_meta(image 成員 description)。
        只改標頭、張量資料原樣保留;標頭按規格補空格至 8 字元對齊。"""
        import struct
        cfg = get_config()
        safe = Path(str(name)).name + ".safetensors"
        for root in (Path(p) for p in (cfg.get("tela_models_dir"), cfg.get("models_dir")) if p):
            f = root / "refmods" / safe
            if not f.is_file():
                continue
            try:
                raw = f.read_bytes()
                hn = struct.unpack("<Q", raw[:8])[0]
                head = json.loads(raw[8:8 + hn])
                meta = head.get("__metadata__") or {}
                rm = json.loads(meta.get("refmod_meta") or "{}")
                hit = False
                for m in rm.get("members") or []:
                    if str(m.get("kind")) == "image":
                        m["description"] = desc
                        hit = True
                if not hit and str(rm.get("kind")) == "image":  # v4 單項格式:meta 本身就是那個 image 成員
                    rm["description"] = desc
                    hit = True
                if not hit:
                    return False
                meta["refmod_meta"] = json.dumps(rm, ensure_ascii=False)
                head["__metadata__"] = meta
                hj = json.dumps(head, ensure_ascii=False).encode("utf-8")
                pad = (-len(hj)) % 8  # 8 + len 對齊 8 → len 補至 8 的倍數
                hj += b" " * (pad if pad else 8)
                tmp = f.with_name(safe + ".tmp")
                tmp.write_bytes(struct.pack("<Q", len(hj)) + hj + raw[8 + hn:])
                tmp.replace(f)
                return True
            except Exception:
                return False
        return False

    def _run_quantize(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        ckpt = str(params.get("checkpoint") or "")
        out_name = str(params.get("output") or f"{Path(ckpt).stem}-{params.get('format', 'int4')}.safetensors")
        cmd = engine.build_quantize_cmd(params, out_name)
        task["cmd_display"] = engine.display_cmd(cmd)
        log_path = LOGS_DIR / f"{task['id']}.log"
        rc = self._spawn_stream(task, cmd, log_path, engine.engine_env())
        if rc == 0:
            task["status"] = "done"
            task["progress_text"] = f"已量化 → {out_name}"
        else:
            task["status"] = "failed"
            tail = [ln for ln in task["tail"] if ln.strip()][-4:]
            task["error"] = f"tela quantize rc={rc}: " + " | ".join(tail)[:300]

    def _run_raw(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        """終端模式:原樣執行使用者輸入的 tela 子命令(白名單;--help 不經佇列)。"""
        cmd_str = str(params.get("command") or "").strip()
        try:
            args = shlex.split(cmd_str)
        except ValueError as exc:
            task["status"] = "failed"
            task["error"] = f"解析失敗: {exc}"
            return
        if args and args[0].lower() in ("tela", "tela.exe"):
            args = args[1:]
        if not args or args[0] not in RAW_SUBCOMMANDS:
            task["status"] = "failed"
            task["error"] = "不支援的子命令(僅 render/refmod/quantize/serve/doctor)"
            return
        exe = str(get_config()["engine_path"])
        cmd = [exe, *args]
        task["cmd_display"] = engine.display_cmd(cmd)
        log_path = LOGS_DIR / f"{task['id']}.log"
        rc = self._spawn_stream(task, cmd, log_path, engine.engine_env())
        if rc == 0:
            task["status"] = "done"
            task["progress_text"] = f"tela {args[0]} 完成"
        else:
            task["status"] = "failed"
            tail = [ln for ln in task["tail"] if ln.strip()][-4:]
            task["error"] = f"tela {args[0]} rc={rc}: " + " | ".join(tail)[:300]

    def _run_download(self, task: dict[str, Any], params: dict[str, Any]) -> None:
        from . import downloader
        urls = params.get("mirrors") or [params.get("url") or ""]
        target = str(params.get("target") or "")
        last_err = None
        for url in urls:
            try:
                path = downloader.stream_download(
                    str(url), target,
                    lambda pct: task.update({"progress_text": f"下載 {pct:.1f}%"}))
                task["status"] = "done"
                task["out_rel"] = path
                task["progress_text"] = f"完成 → {Path(path).name}"
                return
            except Exception as exc:
                last_err = exc
        task["status"] = "failed"
        task["error"] = f"所有鏡像失敗: {last_err}"[:300]


def UPLOADS_OUT(params: dict[str, Any]) -> Path:
    from .config import UPLOADS_DIR
    name = str(params.get("out_name") or f"frame_{time.strftime('%m%d_%H%M%S')}.png")
    return UPLOADS_DIR / Path(name).name


QUEUE = TaskQueue()
