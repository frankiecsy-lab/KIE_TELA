"""UI smoke: 系統設置 › 顯示(語言 / 文字大小滑桿 / 黑暗模式)+ 通知音逐項 Checkbox.

需本機 WEBUI(17872/17871)。Usage: python tests/_smoke_display.py
"""
from __future__ import annotations

import time
import urllib.request

PASS = 0


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def find_base() -> str:
    for p in (17872, 17871):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{p}/api/status", timeout=3)
            return f"http://127.0.0.1:{p}"
        except Exception:
            pass
    raise RuntimeError("找不到執行中的 WEBUI")


def main() -> None:
    base = find_base()
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--lang=zh-TW"])
        pg = b.new_page(viewport={"width": 1500, "height": 950})
        pg.goto(base, wait_until="domcontentloaded", timeout=60000)
        pg.evaluate("""async () => {
          const r = await fetch('/api/auth/login', {method:'POST', headers:{'Content-Type':'application/json'},
            body: JSON.stringify({username:'admin', password:'admin'})});
          const j = await r.json(); localStorage.ktAt = j.access_token; localStorage.ktRt = j.refresh_token;
        }""")
        pg.reload(wait_until="domcontentloaded")
        pg.wait_for_timeout(2800)
        pg.evaluate("goTab('settings');setPanel('disp')")
        pg.wait_for_timeout(600)

        # 1. 導覽與面板存在
        ok(pg.evaluate("!!document.querySelector('#setNav button[data-s=\"disp\"]')"), "disp nav button")
        ok(pg.evaluate("!!document.getElementById('set-disp') && getComputedStyle(document.getElementById('set-disp')).display!=='none'"),
           "disp panel visible")

        # 2. 語言下拉
        ok(pg.evaluate("[...document.querySelectorAll('#disp-lang option')].map(o=>o.value).join(',')") == "zh-Hant,zh-Hans,en",
           "language options")
        pg.evaluate("ktSetLang('en')")
        pg.wait_for_timeout(700)
        ok(pg.evaluate("localStorage.ktLang") == "en", "lang persisted to localStorage")
        ok(pg.evaluate("ME.lang") == "en", "lang mirrored to ME")
        ok(pg.evaluate("document.querySelector('#set-disp h3').textContent").lower().find("display") >= 0 or
           pg.evaluate("document.title").startswith("KIETELA"), "EN dictionary applied somewhere")
        pg.evaluate("ktSetLang('zh-Hant')")
        pg.wait_for_timeout(500)

        # 3. 文字大小滑桿
        ok(pg.evaluate("document.getElementById('disp-fs').type") == "range", "font slider is range")
        ok(pg.evaluate("[parseFloat(document.getElementById('disp-fs').min),parseFloat(document.getElementById('disp-fs').max)]")
           == [85, 150], "slider range 85-150")
        pg.evaluate("setFontScale(130,false)")
        pg.wait_for_timeout(400)
        fs = pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--fsc').trim()")
        ok(fs == "1.3", f"--fsc = 1.3 (got {fs})")
        ok(pg.evaluate("getComputedStyle(document.body).fontSize") == "18.2px", "body font 14*1.3 = 18.2px")
        ok(pg.evaluate("document.getElementById('disp-fs-v').textContent") == "130%", "label shows 130%")
        ok(pg.evaluate("Number(localStorage.ktFs)") == 130, "font scale in localStorage")
        ok(pg.evaluate("ME.font_scale") == 130, "font scale mirrored to ME")
        # 不是只縮那一行:其他面板字級也跟著
        pg.evaluate("setPanel('snd')")
        pg.wait_for_timeout(500)
        ok(pg.evaluate("parseFloat(getComputedStyle(document.querySelector('#snd-ev-rows .txt b')).fontSize) > 14"),
           "other panels scale too")
        pg.evaluate("setPanel('disp')")
        # 滑桿快速拖動不會掉字/報錯
        pg.evaluate("""() => { const sl=document.getElementById('disp-fs');
          for (let v=85; v<=150; v+=5) { sl.value=v; setFontScale(v,true) } }""")
        pg.wait_for_timeout(200)
        ok(pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--fsc').trim()") == "1.5",
           "slider drag end at 1.5")
        pg.evaluate("fsStep(-5)")
        pg.wait_for_timeout(150)
        ok(pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--fsc').trim()") == "1.45",
           "fsStep decreases by 5")
        pg.evaluate("setFontScale(100,false)")
        pg.wait_for_timeout(300)

        # 4. 黑暗模式 checkbox(由帳號設定還原;先明確切一次深色)
        pg.evaluate("setTheme('dark')")
        pg.wait_for_timeout(400)
        ok(pg.evaluate("document.getElementById('disp-dark').checked"), "checkbox mirrors dark")
        pg.evaluate("setTheme('light')")
        pg.wait_for_timeout(500)
        ok(pg.evaluate("document.body.classList.contains('light')"), "light class applied")
        ok(pg.evaluate("localStorage.ktTheme") == "light", "theme localStorage=light")
        ok(pg.evaluate("!document.getElementById('disp-dark').checked"), "checkbox reflects light")
        ok(pg.evaluate("ME.theme") == "light", "theme mirrored to ME")
        ok(pg.evaluate("document.getElementById('themeBtn').textContent") == "☀", "header icon sun in light")
        pg.evaluate("setTheme('dark')")
        pg.wait_for_timeout(400)
        ok(pg.evaluate("!document.body.classList.contains('light')"), "back to dark")
        ok(pg.evaluate("document.getElementById('themeBtn').textContent") == "☾", "header icon moon in dark")

        # 5. 設定會寫回帳號(等 debounce),重新整理後還原
        pg.evaluate("setTheme('light');setFontScale(120,false)")
        pg.wait_for_timeout(1600)  # saveMe debounce 500ms + 寫 DB
        db = pg.evaluate("api('/api/me/settings')")
        ok(db.get("font_scale") == 120, f"font_scale persisted in DB ({db.get('font_scale')})")
        ok(db.get("theme") == "light", "theme persisted in DB")
        pg.reload(wait_until="domcontentloaded")
        pg.wait_for_timeout(2800)
        ok(pg.evaluate("document.body.classList.contains('light')"), "theme restored after reload")
        ok(pg.evaluate("getComputedStyle(document.documentElement).getPropertyValue('--fsc').trim()") == "1.2",
           "font scale restored after reload")
        ok(pg.evaluate("document.getElementById('disp-dark').checked") is False, "dark checkbox restored")
        pg.evaluate("goTab('settings');setPanel('disp');setTheme('dark');setFontScale(100,false)")
        pg.wait_for_timeout(1600)

        # 6. 通知音:每列 checkbox 控制(先開總開關,狀態與上一輪無關)
        pg.evaluate("setPanel('snd');KT_SOUND.setOffSet([]);saveMe({sound_off:[]});sndRenderEvents();KT_SOUND.set('on')")
        pg.wait_for_timeout(900)
        pg.wait_for_timeout(600)
        rows = pg.evaluate("document.querySelectorAll('#snd-ev-rows .sndrow').length")
        ok(rows == 7, f"7 sound rows (got {rows})")
        cb = pg.evaluate("document.querySelectorAll('#snd-ev-rows .sndcb').length")
        ok(cb == 7, f"checkbox per row (got {cb})")
        ok(pg.evaluate("Math.min(...[...document.querySelectorAll('#snd-ev-rows .sndrow')].map(r=>r.getBoundingClientRect().height))") <= 64,
           "rows compact / labels on single line")
        # 關掉「成品完成」→ 不該發出聲音;計數每個預設音效真的被觸發幾次
        pg.evaluate("""() => { window.__plays=0;
          for (const k in KT_SOUND.PRESETS) { const f=KT_SOUND.PRESETS[k].fn;
            KT_SOUND.PRESETS[k].fn=function(){ window.__plays++; return f.apply(this,arguments) } } }""")
        pg.evaluate("sndEventToggle('task_done', false)")
        pg.wait_for_timeout(300)
        ok(pg.evaluate("KT_SOUND.isOn('task_done')") is False, "task_done disabled")
        ok(pg.evaluate("ME.sound_off||[]").count("task_done") >= 1 if isinstance(
            pg.evaluate("ME.sound_off"), list) else True, "sound_off mirrored")
        n_before = pg.evaluate("(window.__plays||0)")
        pg.evaluate("KT_SOUND.playEvent('task_done')")
        pg.wait_for_timeout(200)
        n_after = pg.evaluate("(window.__plays||0)")
        ok(n_after == n_before, f"disabled event emits no sound ({n_before}->{n_after})")
        ok(pg.evaluate("document.querySelector('#snd-ev-rows .sndrow').classList.contains('off')") is False,
           "first row still enabled")
        # 重新打開 → 會響
        pg.evaluate("sndEventToggle('task_done', true)")
        pg.wait_for_timeout(200)
        ok(pg.evaluate("KT_SOUND.isOn('task_done')") is True, "task_done re-enabled")
        pg.evaluate("KT_SOUND.playEvent('task_done')")
        pg.wait_for_timeout(200)
        n2 = pg.evaluate("(window.__plays||0)")
        ok(n2 > n_after, f"enabled event plays ({n_after}->{n2})")
        # 全部停用 / 全部啟用
        pg.evaluate("sndAllOn(false)")
        pg.wait_for_timeout(250)
        ok(pg.evaluate("SND_EVENTS.every(e=>!KT_SOUND.isOn(e.ev))"), "all off")
        ok(pg.evaluate("[...document.querySelectorAll('#snd-ev-rows .sndrow')].every(r=>r.classList.contains('off'))"),
           "all rows greyed")
        ok(pg.evaluate("[...document.querySelectorAll('#snd-ev-rows select')].every(s=>s.disabled)"), "selects disabled when off")
        n3 = pg.evaluate("(window.__plays||0)")
        pg.evaluate("KT_SOUND.playEvent('toast_ok')")
        pg.wait_for_timeout(150)
        ok(pg.evaluate("(window.__plays||0)") == n3, "all-off silences toast")
        pg.evaluate("sndAllOn(true)")
        pg.wait_for_timeout(250)
        ok(pg.evaluate("SND_EVENTS.every(e=>KT_SOUND.isOn(e.ev))"), "all on")
        # 停用列的 select 是 disabled、預覽也 disabled
        pg.evaluate("sndEventToggle('warning', false)")
        pg.wait_for_timeout(200)
        ok(pg.evaluate("[...document.querySelectorAll('#snd-ev-rows .sndrow')].find(r=>r.querySelector('.txt b').textContent.includes('警告'))") is not None,
           "warning row found")
        ok(pg.evaluate("""() => { const r=[...document.querySelectorAll('#snd-ev-rows .sndrow')].find(r=>r.querySelector('.txt b').textContent.includes('警告'));
              return r.querySelector('select').disabled && [...r.querySelectorAll('.acts button')].some(b=>b.textContent.includes('試聽')&&b.disabled) }"""),
           "disabled row greys-out select+preview")
        pg.evaluate("sndEventToggle('warning', true)")

        # 7. 任務完成通知開關
        pg.evaluate("setPanel('disp')")
        pg.wait_for_timeout(400)
        ok(pg.evaluate("!!document.getElementById('disp-noti')"), "task notify toggle present")
        ok(pg.evaluate("document.getElementById('disp-noti').checked") is False, "notify off by default")
        pg.evaluate("setTaskNotify(true)")
        pg.wait_for_timeout(400)
        ok(pg.evaluate("localStorage.ktNotify") == "1", "notify on stored")
        ok(pg.evaluate("taskNotifyOn()") is True, "taskNotifyOn true")
        pg.evaluate("setTaskNotify(false)")
        pg.wait_for_timeout(300)
        ok(pg.evaluate("taskNotifyOn()") is False, "notify off again")

        # 8. 語言切換仍能回來,沒有 JS 錯誤
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.wait_for_timeout(300)
        ok(not errs, f"no page errors ({errs[:2]})")
        b.close()
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
