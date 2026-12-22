import json, re, sys
from playwright.sync_api import sync_playwright
SEL = ("h1,h2,h3,h4,h5,h6,.tn-h,.snav-title,[data-stab],.appnav button,.modal-head strong,.card-head,.sv-head,.section-head,.sect-title,"
       ".m-title,.integ-h,.integ-t,.chart-head,.sv-cat-h,.sv-attn-h,th,.mo-tl,.sv-unit b,.sv-unit .sv-name,.dn-head,.sp-head,.ht-head,summary,"
       ".sv-u-h,.tn-ch-h,.nics-h,.sch-t-h,.u-head,.ups-big-head,.ups-outs-head,.vb-job-h,.tn-pool-h,.sv-vm-h,.tn-dhead,.hm-h,.mo-live-h b,.tn-t,.sch-t,.tn-conf-t,.m-row-t,.sv-vhead")
JS = """(sel) => [...document.querySelectorAll(sel)].filter(e => e.offsetParent || e.tagName==='SUMMARY').map(e => {
  const c = e.cloneNode(true); c.querySelectorAll('.sub,.badge,svg,input,select,button:not(:only-child)').forEach(x => x.remove());
  return [(e.className||e.tagName)+'', c.textContent.replace(/\\s+/g,' ').trim()]; })"""
found = {}
def grab(pg, where):
    for cls, t in pg.evaluate(JS, SEL):
        if t and len(t) < 90: found.setdefault(t, set()).add(f"{where} [{cls[:30]}]")
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 1440, "height": 1000})
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(3000)
    for tab in ["", "servers", "sites", "dns", "monitoring"]:
        pg.evaluate(f"location.hash = '{tab}'"); pg.wait_for_timeout(2500); grab(pg, tab or "home")
        n = pg.locator("[data-sv], [data-mo-page], [data-dn-page], .sv-unit").count()
        for i in range(n):
            try:
                el = pg.locator("[data-sv], [data-mo-page], [data-dn-page], .sv-unit").nth(i)
                if not el.is_visible(): continue
                el.click(timeout=2000); pg.wait_for_timeout(1500); grab(pg, f"{tab}:{i}")
            except Exception as e: pass
    pg.evaluate("location.hash = 'settings'"); pg.wait_for_timeout(1500)
    n = pg.locator("[data-stab]").count()
    for i in range(n):
        try: pg.locator("[data-stab]").nth(i).click(timeout=2000); pg.wait_for_timeout(1200); grab(pg, f"settings:{i}")
        except Exception: pass
    pg.evaluate("location.hash = 'servers'"); pg.wait_for_timeout(1500)
    for opener in ["openAbout()", "openAdd && openAdd()"]:
        try: pg.evaluate(opener); pg.wait_for_timeout(2000); grab(pg, opener); pg.keyboard.press("Escape"); pg.evaluate("document.querySelectorAll('.modal.open,.modal[open]').forEach(m=>m.classList.remove('open'))")
        except Exception: pass
SMALL = {"a","an","the","and","or","of","in","on","to","for","by","at","from","with","as","vs","per","nor","but","into","via"}
for t in sorted(found):
    words = re.findall(r"[A-Za-z][\w'’-]*", t)
    bad = [w for k, w in enumerate(words) if k and w[0].islower() and w.lower() not in SMALL and not any(ch.isupper() for ch in w[1:])]
    print(("✗ " if bad else "  ") + t + "   <" + ", ".join(sorted(found[t]))[:80] + ">")
