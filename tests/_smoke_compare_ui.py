"""UI smoke for 作品庫 ⚖ 比較彈窗(滿屏/不滾動/等比例分格/獨立聲音/聯動/ESC).

需本機 WEBUI 已在 17872 或 17871 執行(會自動偵測)。
Usage: python tests/_smoke_compare_ui.py
"""
from __future__ import annotations

import json
import sys
import urllib.error
import urllib.request

PASS = 0


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def pick_base() -> str:
    for p in (17872, 17871):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{p}/api/status", timeout=3)
            return f"http://127.0.0.1:{p}"
        except Exception:
            continue
    raise RuntimeError("找不到執行中的 WEBUI(17872/17871)")


def main() -> None:
    base = pick_base()
    try:
        from playwright.sync_api import sync_playwright
    except Exception:
        raise RuntimeError("需要 playwright:pip install playwright && playwright install chromium")

    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--lang=zh-TW", "--autoplay-policy=no-user-gesture-required"])
        pg = b.new_page(viewport={"width": 1366, "height": 768})
        pg.goto(base, wait_until="domcontentloaded", timeout=60000)
        pg.evaluate("""async () => {
          const r = await fetch('/api/auth/login', {method:'POST', headers:{'Content-Type':'application/json'},
            body: JSON.stringify({username:'admin', password:'admin'})});
          const j = await r.json(); localStorage.ktAt = j.access_token; localStorage.ktRt = j.refresh_token;
        }""")
        pg.reload(wait_until="domcontentloaded")
        pg.wait_for_timeout(2200)
        pg.evaluate("goTab('lib')")
        pg.wait_for_timeout(2200)
        total = pg.evaluate("document.querySelectorAll('#lib-grid input[data-cmp]').length")
        ok(total >= 2, f"library has >=2 video cards ({total})")
        pg.evaluate("""() => {
          const cbs = [...document.querySelectorAll('#lib-grid input[data-cmp]')];
          cbs.slice(0, 3).forEach(c => { c.checked = true; c.dispatchEvent(new Event('change')); });
          libCmp();
        }""")
        pg.wait_for_timeout(1500)
        st = pg.evaluate("""() => {
          const m = document.getElementById('cmpModal');
          const box = m.querySelector('.cmpbox');
          const grid = document.getElementById('cmp-grid');
          const nV = grid.querySelectorAll('video').length;
          const cell = grid.querySelector('.cmpcell').getBoundingClientRect();
          return {open: m.classList.contains('on'),
                  boxW: Math.round(box.getBoundingClientRect().width), boxH: Math.round(box.getBoundingClientRect().height),
                  winW: innerWidth, winH: innerHeight,
                  modalOverflow: getComputedStyle(m).overflow,
                  bodyOverflow: getComputedStyle(document.body).overflow,
                  gridScroll: grid.scrollHeight > grid.clientHeight + 2,
                  videos: nV, sbtns: grid.querySelectorAll('.sbtn').length,
                  labels: grid.querySelectorAll('.labelline').length,
                  cols: getComputedStyle(grid).gridTemplateColumns.split(' ').length,
                  rows: getComputedStyle(grid).gridTemplateRows.split(' ').length,
                  cellW: Math.round(cell.width), cellH: Math.round(cell.height),
                  playing: !grid.querySelector('video').paused,
                  playTxt: document.getElementById('cmp-play').textContent,
                  loop: document.getElementById('cmp-loop').checked,
                  labelText: (grid.querySelector('.labelline') || {}).innerText || ''};
        }""")
        ok(st["open"], "compare modal opened")
        ok(st["boxW"] == st["winW"] and st["boxH"] == st["winH"], f"fullscreen {st['boxW']}x{st['boxH']} vs {st['winW']}x{st['winH']}")
        ok(st["modalOverflow"] == "hidden" and st["bodyOverflow"] == "hidden", "no scrolling (modal+body overflow hidden)")
        ok(not st["gridScroll"], "grid does not scroll")
        ok(st["sbtns"] == st["videos"], "every video has its own sound toggle")
        ok(st["labels"] == st["videos"], "every video has a meta line")
        ok("seed" in st["labelText"] and "⏱" in st["labelText"] and "🖼" in st["labelText"],
           f"meta line has seed/elapsed/resolution ({st['labelText']})")
        ok(st["playing"], "autoplay on open")
        ok(st["loop"], "loop enabled by default")
        ok(st["playTxt"].startswith("⏸"), "transport shows pause while playing")
        ok(st["cols"] * st["rows"] >= st["videos"], f"grid fits all videos ({st['cols']}x{st['rows']})")
        ok(st["cellW"] * st["cellH"] > 0, "cells sized")

        # 獨立聲音:第二支開聲,其餘靜音
        pg.evaluate("document.querySelectorAll('#cmp-grid .sbtn')[1].click()")
        pg.wait_for_timeout(250)
        muted = pg.evaluate("[...document.querySelectorAll('#cmp-grid video')].map(v => v.muted)")
        ok(muted[1] is False and all(muted[i] is True for i in range(len(muted)) if i != 1),
           f"per-video sound isolation ({muted})")

        # 聯動進度條
        pg.evaluate("() => { const s = document.getElementById('cmp-seek'); s.value = 500; s.dispatchEvent(new Event('input')); }")
        pg.wait_for_timeout(900)
        times = pg.evaluate("[...document.querySelectorAll('#cmp-grid video')].map(v => v.currentTime)")
        ok(max(times) - min(times) < 1.0, f"linked seek keeps time aligned ({times})")
        ok("0:0" in pg.evaluate("document.getElementById('cmp-time').textContent"), "time label updates")

        # 聯動停止
        pg.evaluate("cmpToggle()")
        pg.wait_for_timeout(300)
        ok(pg.evaluate(" [...document.querySelectorAll('#cmp-grid video')].every(v => v.paused)"), "linked pause stops all")
        ok(pg.evaluate("document.getElementById('cmp-play').textContent").startswith("▶"), "transport shows play after pause")

        # ESC 關閉 + 解鎖 body
        pg.keyboard.press("Escape")
        pg.wait_for_timeout(400)
        ok(pg.evaluate("!document.getElementById('cmpModal').classList.contains('on')"), "ESC closes compare modal")
        ok(pg.evaluate("getComputedStyle(document.body).overflow") != "hidden", "body scroll unlocked after ESC")
        b.close()
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
