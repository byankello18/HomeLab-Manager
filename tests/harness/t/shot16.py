from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg=b.new_page(viewport={"width":1280,"height":900}); errs=[]; pg.on("pageerror",lambda e:errs.append(str(e)))
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(800)
    pg.fill("#l-user","admin"); pg.fill("#l-pass","correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
    pg.click("#about-btn"); pg.wait_for_timeout(700)
    pg.set_input_files("#ab-file","/tmp/t/up/slow.tar.gz"); pg.fill("#ab-pass","correct horse"); pg.click("#ab-install")
    pg.wait_for_timeout(2500)
    print("log visible:", pg.is_visible(".uplog summary"), "| status:", pg.inner_text(".up-live .t1"))
    pg.click(".uplog summary"); pg.wait_for_timeout(200)
    st=lambda: pg.evaluate("(()=>{const d=document.querySelector('.uplog'),p=document.querySelector('.up-log');return [d.open, p.textContent.trim().split('\\n').slice(-1)[0], p.scrollTop+p.clientHeight>=p.scrollHeight-20]})()")
    for i in range(4):
        pg.wait_for_timeout(2100); print(f"  after {2.1*(i+1):.1f}s: open={st()[0]} last line='{st()[1]}' at bottom={st()[2]}")
    pg.screenshot(path="/tmp/t/uplog_open.png")
    pg.evaluate("document.querySelector('.up-log').scrollTop = 0"); pg.wait_for_timeout(2300)
    print("  after scrolling up and another update: open=%s scrollTop=%d" % (st()[0], pg.evaluate("document.querySelector('.up-log').scrollTop")))
    try:
        with pg.expect_navigation(timeout=20000): pass
        pg.wait_for_timeout(1200); print("reloaded on:", pg.inner_text("#about-btn"))
    except Exception as e: print("no reload:", e)
    print("errors:", errs); b.close()
