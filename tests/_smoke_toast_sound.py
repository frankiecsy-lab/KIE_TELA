"""UI smoke for TOAST 通知音(WebAudio 合成 / 模式切換 / 帳號同步 / 設定面板).

需本機 WEBUI(17872 或 17871)。Usage: python tests/_smoke_toast_sound.py
"""
from __future__ import annotations

import json
import urllib.request

PASS = 0


def ok(cond: bool, label: str) -> None:
    global PASS
    if not cond:
        raise AssertionError(f"FAIL: {label}")
    PASS += 1


def main() -> None:
    base = None
    for p in (17872, 17871):
        try:
            urllib.request.urlopen(f"http://127.0.0.1:{p}/api/status", timeout=3)
            base = f"http://127.0.0.1:{p}"
            break
        except Exception:
            pass
    if not base:
        raise RuntimeError("找不到執行中的 WEBUI")

    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        b = pw.chromium.launch(headless=True, args=["--lang=zh-TW", "--autoplay-policy=no-user-gesture-required"])
        pg = b.new_page(viewport={"width": 1400, "height": 900})
        pg.goto(base, wait_until="domcontentloaded", timeout=60000)
        pg.evaluate("""async () => {
          const r = await fetch('/api/auth/login', {method:'POST', headers:{'Content-Type':'application/json'},
            body: JSON.stringify({username:'admin', password:'admin'})});
          const j = await r.json(); localStorage.ktAt = j.access_token; localStorage.ktRt = j.refresh_token;
        }""")
        pg.reload(wait_until="domcontentloaded")
        pg.wait_for_timeout(2200)

        # 前置:必須存在 WebAudio 與通知音模組;清掉上一輪留下的逐項停用
        ok(pg.evaluate("typeof KT_SOUND === 'object'"), "KT_SOUND module present")
        pg.evaluate("KT_SOUND.setOffSet([]);saveMe({sound_off:[]})")
        pg.wait_for_timeout(700)
        ok(pg.evaluate("!!(window.AudioContext||window.webkitAudioContext)"), "AudioContext available")

        # 用 prototype 攔截 createOscillator 計數,證明 toast 真的發聲
        pg.evaluate("""() => {
          window.__osc = 0;
          const AC = window.AudioContext || window.webkitAudioContext;
          const orig = AC.prototype.createOscillator;
          AC.prototype.createOscillator = function () { window.__osc++; return orig.apply(this, arguments); };
        }""")

        expect = {"on": (2, 2), "err": (0, 2), "off": (0, 0)}
        for mode, (e_ok, e_err) in expect.items():
            pg.evaluate(f"sndSet('{mode}')")
            pg.wait_for_timeout(250)
            n0 = pg.evaluate("window.__osc")
            pg.evaluate("toast('ok toast sound test')")
            pg.wait_for_timeout(300)
            d_ok = pg.evaluate("window.__osc") - n0
            pg.evaluate("toast('err toast sound test', true)")
            pg.wait_for_timeout(300)
            d_err = pg.evaluate("window.__osc") - n0 - d_ok
            ok(d_ok == e_ok, f"mode {mode}: success toast tones = {d_ok} (expect {e_ok})")
            ok(d_err == e_err, f"mode {mode}: error toast tones = {d_err} (expect {e_err})")

        # 設定面板存在且可切換
        pg.evaluate("goTab('settings');setPanel('snd')")
        pg.wait_for_timeout(500)
        ok(pg.evaluate("document.getElementById('set-snd').offsetParent !== null"), "settings panel visible")
        ok(pg.evaluate("document.querySelectorAll('input[name=sndMode]').length") == 3, "three sound modes")
        ok(pg.evaluate("document.querySelector('input[name=sndMode]:checked').value") == "off",
           "radio reflects current mode")

        # 右上角 🔔 圖示存在、循環切換並同步標題
        ok(pg.evaluate("!!document.getElementById('sndBtn')"), "header sound icon present")
        seq = []
        for _ in range(3):
            pg.evaluate("sndCycle()")
            pg.wait_for_timeout(200)
            seq.append(pg.evaluate("KT_SOUND.state()"))
        ok(seq in (["err", "off", "on"], ["on", "err", "off"], ["off", "on", "err"]),
           f"icon cycles the three states ({seq})")
        icon = pg.evaluate("[document.getElementById('sndBtn').textContent, document.getElementById('sndBtn').title]")
        ok(icon[0] in ("🔔", "🔉", "🔇"), f"icon glyph reflects state ({icon[0]})")
        ok("提示音" in icon[1], f"icon tooltip present ({icon[1]})")

        # 逐項事件音效(設定面板)
        pg.evaluate("goTab('settings');setPanel('snd')")
        pg.wait_for_timeout(500)
        n_rows = pg.evaluate("document.querySelectorAll('#snd-ev-rows select').length")
        ok(n_rows == 7, f"7 event rows in settings ({n_rows})")
        evs = pg.evaluate("[...document.querySelectorAll('#snd-ev-rows select')].map(s=>s.dataset.sndev)")
        ok(evs == ["toast_ok", "toast_err", "prompt_opt", "task_done", "task_done_multi", "error", "warning"],
           f"event ids ({evs})")
        ok(pg.evaluate("Object.keys(KT_SOUND.PRESETS).length") >= 10, "10+ sound presets")
        pg.evaluate("sndSet('on')")
        pg.evaluate("""() => { const s=[...document.querySelectorAll('#snd-ev-rows select')].find(x=>x.dataset.sndev==='prompt_opt');
          s.value='pop'; s.dispatchEvent(new Event('change')); }""")
        pg.wait_for_timeout(400)
        ok(pg.evaluate("KT_SOUND.eventMap().prompt_opt") == "pop", "per-event preset saved locally")
        pg.wait_for_timeout(800)
        ok(pg.evaluate("ME.sound_events && ME.sound_events.prompt_opt") == "pop", "per-event preset synced to account")
        # 試聽按鈕(每項都有)
        ok(pg.evaluate("document.querySelectorAll('#snd-ev-rows button').length") >= 7, "preview buttons for each event")
        pg.evaluate("""() => { window.__pv = 0; const AC = window.AudioContext||window.webkitAudioContext;
          const o = AC.prototype.createOscillator; AC.prototype.createOscillator = function(){ window.__pv++; return o.apply(this,arguments); }; KT_SOUND.unlock(); }""")
        pg.evaluate("sndEventPreview('task_done')")
        pg.wait_for_timeout(300)
        ok(pg.evaluate("window.__pv") > 0, "preview plays a tone")
        # 恢復預設
        pg.evaluate("sndEventReset('prompt_opt')")
        pg.wait_for_timeout(300)
        ok(pg.evaluate("!('prompt_opt' in KT_SOUND.eventMap())"), "per-event reset removes override")
        pg.evaluate("sndResetAll()")
        pg.wait_for_timeout(300)
        ok(pg.evaluate("Object.keys(KT_SOUND.eventMap()).length") == 0, "reset all clears overrides")

        # 設回 on → 存檔 → 重新載入仍生效
        pg.evaluate("sndSet('on')")
        pg.wait_for_timeout(900)
        ok(pg.evaluate("localStorage.ktSnd") == "on", "localStorage persisted")
        pg.reload(wait_until="domcontentloaded")
        pg.wait_for_timeout(2500)
        ok(pg.evaluate("KT_SOUND.state()") == "on", "preference survives reload (account sync)")

        # 試聽按鈕(direct play)也會發聲(重新裝計數器,因為 reload 清掉了)
        pg.evaluate("""() => {
          window.__osc2 = 0;
          const AC = window.AudioContext || window.webkitAudioContext;
          const o2 = AC.prototype.createOscillator;
          AC.prototype.createOscillator = function () { window.__osc2++; return o2.apply(this, arguments); };
        }""")
        n1 = pg.evaluate("window.__osc2") or 0
        pg.evaluate("sndTest('ok')")
        pg.wait_for_timeout(300)
        ok((pg.evaluate("window.__osc2") or 0) > n1, "preview button plays a tone")

        b.close()
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
