from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome"); errs=[]
    for w,h,mob in ((1400,900,False),(412,900,True)):
        pg = b.new_page(viewport={"width": w, "height": h}, is_mobile=mob, has_touch=mob); pg.on("pageerror", lambda e: errs.append(str(e)))
        reqs=[]; pg.on("request", lambda r: reqs.append(r.post_data) if "/api/dns/ping" in r.url else None)
        pg.goto("http://127.0.0.1:8099/"); pg.wait_for_timeout(500)
        pg.fill("#l-user", "admin"); pg.fill("#l-pass", "correct horse"); pg.click("#l-submit"); pg.wait_for_timeout(1000)
        pg.goto("http://127.0.0.1:8099/#dns"); pg.wait_for_timeout(2000)
        if mob: pg.click("#dn-pick"); pg.wait_for_timeout(300); pg.locator(".dp-row", has_text="192.0.2.0").first.click(); pg.wait_for_timeout(300)
        else: pg.locator("[data-dn-view='192.0.2.0/24']").click(); pg.wait_for_timeout(300)
        pg.locator("[data-dn-ping-all]").first.click(); pg.wait_for_timeout(2500)
        print(w, "sent:", (reqs[0] or "")[:90], "| toast:", pg.locator(".toast").all_inner_texts()[:1])
    print("errors:", errs); b.close()
