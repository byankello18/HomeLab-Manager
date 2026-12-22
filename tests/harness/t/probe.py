from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    pg = b.new_page(viewport={"width": 390, "height": 844})
    pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(600)
    pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1500)
    pg.goto("http://127.0.0.1:8099/#servers"); pg.wait_for_timeout(3000); pg.locator(".m-row").first.click(); pg.wait_for_timeout(500)
    print(pg.evaluate("""() => { const e = [...document.querySelectorAll('.m-open-card *')].find(x => x.tagName === 'DT' && x.textContent.trim() === 'Kernel'); 
      const g = e.parentElement; return [e.tagName, e.className, g.tagName, g.className, getComputedStyle(g).gridTemplateColumns]; }"""))
    b.close()
