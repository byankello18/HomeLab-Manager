from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome")
    for mode, W in (("light", 1100), ("dark", 390)):
        pg = b.new_context(viewport={"width": W, "height": 900}, color_scheme=mode).new_page()
        pg.goto(f"file:///tmp/plexmail-{mode}.html"); pg.wait_for_timeout(300)
        pg.screenshot(path=f"/tmp/plexmail-{mode}{W}.png", full_page=True)
