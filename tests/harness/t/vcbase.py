# vCenter cards before/after: each view's HTML (ids normalized, BMC readings left out) and a screenshot, with the clock frozen
import sys, re, json, datetime
from playwright.sync_api import sync_playwright
tag = sys.argv[1]
FIX = datetime.datetime(2026, 12, 18, 20, 40, 0, tzinfo=datetime.timezone.utc)
out = {}
def norm(h):
    h = re.sub(r'data-(tl|chart)="[ct]\d+"', r'data-\1="X"', h)
    h = re.sub(r'<div class="section hw-sec">[\s\S]*?(?=<div class="section"|$)', "<HW/>", h)
    return h
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for W in (1440, 390):
        pg = b.new_page(viewport={"width": W, "height": 1000})
        pg.clock.set_fixed_time(FIX)
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(2500)
        pg.goto("http://127.0.0.1:8099/#servers"); pg.reload(); pg.wait_for_timeout(3500)
        keys = [k for k in pg.eval_on_selector_all(".sv-side [data-sv]" if W == 1440 else "[data-m-open]", "e=>[...new Set(e.map(x=>x.dataset.sv||x.dataset.mOpen))]") if k is not None and not k.startswith("pve:")]
        for k in keys:
            if W == 1440:
                pg.locator(f".sv-side [data-sv='{k}']").first.click(); pg.wait_for_timeout(700)
                sel = ".sv-view"
            else:
                pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(1200)
                loc = pg.locator(f"[data-m-open='{k}']")
                if not loc.count(): continue
                loc.first.click(); pg.wait_for_timeout(900)
                sel = "xpath=//*[@data-m-back]/.."
            el = pg.locator(sel).first
            try:
                out[f"{W}|{k}"] = norm(el.inner_html(timeout=4000))
            except Exception:
                out[f"{W}|{k}"] = "MISSING"
                continue
            el.screenshot(timeout=8000, path=f"/tmp/t/vcb/{tag}-{W}-{re.sub(r'[^a-zA-Z0-9]', '_', k)}.png")
        pg.close()
json.dump(out, open(f"/tmp/t/vcb/{tag}.json", "w"))
print(tag, len(out), "views")
