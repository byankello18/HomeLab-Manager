import sys
from playwright.sync_api import sync_playwright
exec(open("/tmp/t/mailapi.py").read().split("\ndef sess")[0])
src = open("/tmp/t/mailapi.py").read(); i = src.index("def sess"); j = src.index("return api", i) + len("return api"); exec(src[i:j])
a = sess("admin", "correct horse")

import urllib.parse as _up, urllib.request as _ur
def plex_signin(a, url="127.0.0.1", vm="jf.lan"):
    r = a("/api/plex/signin", {"url": url, "vm": vm})
    _ur.urlopen("http://127.0.0.1:32400/auth?" + _up.urlencode({"code": _up.parse_qs(r["link"].split("#?", 1)[1])["code"][0]})).read()
    return a("/api/plex/signin-check", {})
print("sign in:", plex_signin(a)["state"])
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        mob = W < 600
        pg = b.new_context(viewport={"width": W, "height": 900}, is_mobile=mob, has_touch=mob, device_scale_factor=1).new_page()
        errs = []; pg.on("pageerror", lambda e: errs.append(str(e))); pg.on("console", lambda m: m.type == "error" and errs.append(m.text))
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        pg.goto("http://127.0.0.1:8099/#dashboard"); pg.wait_for_timeout(2500)
        el = pg.locator(".db-plex")
        print(W, "dash card:", el.count())
        if el.count():
            el.scroll_into_view_if_needed(); pg.wait_for_timeout(800); el.screenshot(path=f"/tmp/px-dash{W}.png")
        imgs = pg.evaluate("() => [...document.querySelectorAll('.px-poster')].map(i => i.tagName === 'IMG' ? i.naturalWidth : -1)")
        print(W, "posters loaded:", imgs)
        pg.goto("http://127.0.0.1:8099/#servers/jf.lan"); pg.wait_for_timeout(2500)
        sec = pg.locator(".px-sec")
        print(W, "vm card section:", sec.count())
        if sec.count():
            sec.first.scroll_into_view_if_needed(); pg.wait_for_timeout(500); sec.first.screenshot(path=f"/tmp/px-vm{W}.png")
        if not mob:
            pg.goto("http://127.0.0.1:8099/#settings/integrations"); pg.wait_for_timeout(1800)
            c = pg.locator("#integ-plex"); c.scroll_into_view_if_needed(); c.screenshot(path="/tmp/px-set.png")
            pg.click("#px-edit"); pg.wait_for_timeout(400)
            print("vm options:", pg.evaluate("() => [...document.querySelectorAll('#px-vm option')].map(o => o.textContent).slice(0, 12)"), "selected:", pg.input_value("#px-vm"))
            pg.fill("#px-url", "https://127.0.0.1:32400"); pg.wait_for_timeout(200)
            print("verify shown for https:", pg.is_visible("#px-verify"))
            c.screenshot(path="/tmp/px-setform.png")
        print(W, "errors:", errs)
