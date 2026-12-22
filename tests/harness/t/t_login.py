# The sign-in page: desktop, phone, the glass theme, a wrong password and reduced motion. Prints OK or PROBLEM.
from playwright.sync_api import sync_playwright
bad = []
with sync_playwright() as pw:
    b = pw.chromium.launch(executable_path="/usr/bin/google-chrome")
    for name, vp, theme, rm in (("desk", (1440, 900), None, False), ("lap", (1280, 720), None, False), ("tab", (900, 1100), None, False),
                                 ("phone", (390, 844), None, False), ("glass", (1440, 900), "glass", False), ("still", (1440, 900), None, True)):
        ctx = b.new_context(viewport={"width": vp[0], "height": vp[1]}, reduced_motion="reduce" if rm else "no-preference")
        pg = ctx.new_page(); errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)))
        pg.on("console", lambda m: m.type == "error" and "401" not in m.text and errs.append(m.text))
        if theme: pg.add_init_script(f"localStorage.setItem('homelabmgr-theme','{theme}')")
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(1500)
        if name == "desk":
            pg.fill("#l-user", "admin"); pg.fill("#l-pass", "wrong"); pg.click("#l-submit"); pg.wait_for_timeout(1200)
            if not pg.inner_text("#l-err").strip(): bad.append("no error for a wrong password")
        pg.screenshot(path=f"/tmp/t/lg-{name}.png")
        box = lambda s: pg.locator(s).bounding_box()
        f, n = box("#login-form"), box(".lg-name")
        if f["x"] + f["width"] > vp[0] + 1 or f["x"] < -1: bad.append(f"{name}: form off screen {f}")
        if not (f["x"] > n["x"] + n["width"] or f["y"] > n["y"] + n["height"] or n["y"] > f["y"] + f["height"]): bad.append(f"{name}: name and form overlap")
        if pg.inner_text(".lg-name") != "HomeLab Manager": bad.append(f"{name}: name {pg.inner_text('.lg-name')!r}")
        if errs: bad.append(f"{name}: {errs[:2]}")
        if name == "desk":
            pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
            if not pg.locator("#login-view").is_hidden(): bad.append("didn't sign in")
        ctx.close()
print("OK" if not bad else "PROBLEM: " + " | ".join(bad))
