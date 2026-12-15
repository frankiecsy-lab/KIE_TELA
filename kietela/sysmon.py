# -*- coding: utf-8 -*-
"""系統監控:CPU / 記憶體 / VRAM(Windows ctypes + nvidia-smi,零新依賴)。
CPU 使用率為兩次取樣差值(GetSystemTimes),首次呼叫回 None。"""
from __future__ import annotations

import ctypes
import threading
from typing import Any, Optional

from . import engine

_lock = threading.Lock()
_prev: Optional[tuple[int, int, int]] = None


class _MEMORYSTATUSEX(ctypes.Structure):
    _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]


def _cpu_pct() -> Optional[float]:
    global _prev
    idle = ctypes.c_ulonglong()
    kern = ctypes.c_ulonglong()
    user = ctypes.c_ulonglong()
    if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kern),
                                                 ctypes.byref(user)):
        return None
    cur = (idle.value, kern.value, user.value)
    with _lock:
        prev, _prev = _prev, cur
    if prev is None:
        return None
    d_idle = cur[0] - prev[0]
    d_total = (cur[1] - prev[1]) + (cur[2] - prev[2])
    if d_total <= 0:
        return None
    return max(0.0, min(100.0, round(100.0 * (1.0 - d_idle / d_total), 1)))


def stats() -> dict[str, Any]:
    out: dict[str, Any] = {"cpu": None, "mem_used": None, "mem_total": None,
                           "vram_used": None, "vram_total": None, "gpu_util": None}
    try:
        out["cpu"] = _cpu_pct()
    except Exception:
        pass
    try:
        m = _MEMORYSTATUSEX()
        m.dwLength = ctypes.sizeof(m)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
            out["mem_total"] = round(m.ullTotalPhys / 2**30, 1)
            out["mem_used"] = round((m.ullTotalPhys - m.ullAvailPhys) / 2**30, 1)
    except Exception:
        pass
    try:
        g = engine.gpu_quick()
        out["gpu_util"] = g.get("util_pct")
        if g.get("total_mib"):
            out["vram_total"] = round(g["total_mib"] / 1024, 1)
            out["vram_used"] = round(max(0, g["total_mib"] - g.get("free_mib", 0)) / 1024, 1)
    except Exception:
        pass
    return out
