"""UI smoke: 作品庫縮圖比例(預設正方形裁切 / 四模式)+ 詳細彈窗圖片等比、影片寬度填滿.

需本機 WEBUI(17872/17871)。Usage: python tests/_smoke_lib_aspect.py
"""
from __future__ import annotations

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
        b = pw.chromium.launch(headless=True, args=["--lang=zh-TW"])
        pg = b.new_page(viewport={"width": 1600, "height": 900})
        pg.goto(base, wait_until="domcontentloaded", timeout=60000)
        pg.evaluate("""async () => {
          const r = await fetch('/api/auth/login', {method:'POST', headers:{'Content-Type':'application/json'},
            body: JSON.stringify({username:'admin', password:'admin'})});
          const j = await r.json(); localStorage.ktAt = j.access_token; localStorage.ktRt = j.refresh_token;
        }""")
        pg.reload(wait_until="domcontentloaded")
        pg.wait_for_timeout(2500)
        pg.evaluate("goTab('lib')")
        pg.wait_for_timeout(2200)

        # 1. 控制列存在且預設正方形
        ok(pg.evaluate("!!document.getElementById('libAspect')"), "aspect switcher present")
        ok(pg.evaluate("document.getElementById('lib-grid').dataset.aspect") == "square",
           "default aspect = square")
        ok(pg.evaluate("[...document.querySelectorAll('#libAspect button')].find(b=>b.classList.contains('on')).dataset.a") == "square",
           "square button active by default")
        m = pg.evaluate("""() => { const e=document.querySelector('#lib-grid .hcard video, #lib-grid .hcard img');
          return {ar:getComputedStyle(e).aspectRatio, fit:getComputedStyle(e).objectFit}; }""")
        ok(m["ar"].startswith("1") and m["fit"] == "cover", f"square mode crops ({m})")

        # 2. 四模式切換
        for a, ar_want, fit in (("land", "16", "cover"), ("port", "9 / 16", "cover"), ("auto", "16 / 9", "contain")):
            pg.evaluate(f"libAspectSet('{a}')")
            pg.wait_for_timeout(400)
            st = pg.evaluate("""() => { const e=document.querySelector('#lib-grid .hcard video, #lib-grid .hcard img');
              return {attr:document.getElementById('lib-grid').dataset.aspect,
                      ar:getComputedStyle(e).aspectRatio, fit:getComputedStyle(e).objectFit}; }""")
            ok(st["attr"] == a, f"{a}: grid attr")
            ok(ar_want in st["ar"], f"{a}: aspect {st['ar']} contains {ar_want}")
            ok(st["fit"] == fit, f"{a}: object-fit {st['fit']}")

        # 3. 選擇記憶
        pg.evaluate("libAspectSet('port')")
        pg.wait_for_timeout(200)
        pg.reload(wait_until="domcontentloaded")
        pg.wait_for_timeout(2500)
        ok(pg.evaluate("document.getElementById('lib-grid').dataset.aspect") == "port", "aspect persisted after reload")
        pg.evaluate("libAspectSet('square')")

        # 4. 詳細彈窗:圖片等比不變形
        pg.evaluate("goTab('lib');libKind='image';loadGallery()")
        pg.wait_for_timeout(2000)
        idx = pg.evaluate(r"() => (LIB_ITEMS||[]).findIndex(it=>/\.(png|jpg|jpeg|webp)$/i.test(it.file))")
        ok(idx >= 0, "image item found")
        pg.evaluate(f"showDetail(LIB_ITEMS[{idx}].dir, LIB_ITEMS[{idx}].file)")
        pg.wait_for_timeout(1500)
        img = pg.evaluate("""() => { const im=document.getElementById('detBody').querySelector('img');
          const r=im.getBoundingClientRect();
          return {nat:[im.naturalWidth,im.naturalHeight], box:[Math.round(r.width),Math.round(r.height)],
                  fit:getComputedStyle(im).objectFit}; }""")
        nw, nh = img["nat"]
        bw, bh = img["box"]
        ok(abs((nw / nh) - (bw / bh)) < 0.02, f"image keeps aspect (natural {nw}x{nh}, box {bw}x{bh})")
        ok(img["fit"] == "contain", "image uses contain")
        pg.evaluate("closeDetail()")

        # 5. 詳細彈窗:影片寬度填滿(無左右黑邊)
        pg.evaluate("libKind='all';loadGallery()")
        pg.wait_for_timeout(2000)
        idx = pg.evaluate("""() => (LIB_ITEMS||[]).findIndex(it=>{
          const s=String((it.computed||{}).size||''); const a=s.split('x').map(Number);
          return a[0]&&a[1]&&a[1]>a[0]; })""")
        ok(idx >= 0, "portrait video found")
        pg.evaluate(f"showDetail(LIB_ITEMS[{idx}].dir, LIB_ITEMS[{idx}].file)")
        pg.wait_for_timeout(1600)
        v = pg.evaluate("""() => { const v=document.getElementById('detBody').querySelector('video');
          const card=document.querySelector('.dcard'); const cs=getComputedStyle(card);
          const vr=v.getBoundingClientRect(), cr=card.getBoundingClientRect();
          return {vw:vr.width, vh:vr.height, content:cr.width-parseFloat(cs.paddingLeft)-parseFloat(cs.paddingRight),
            nat:[v.videoWidth,v.videoHeight], dar:v.style.getPropertyValue('--dar')}; }""")
        ok(abs(v["vw"] - v["content"]) < 6, f"video fills card width ({v['vw']:.0f} vs {v['content']:.0f})")
        ok(v["dar"] and abs(float(v["dar"]) - v["nat"][0] / v["nat"][1]) < 0.02,
           f"--dar matches real aspect ({v['dar']} vs {v['nat']})")
        ok(abs(v["vw"] / v["vh"] - v["nat"][0] / v["nat"][1]) < 0.05, "video box aspect equals source (no letterbox)")
        pg.evaluate("closeDetail()")
        b.close()
    print(f"OK — {PASS} assertions passed")


if __name__ == "__main__":
    main()
