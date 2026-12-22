"""Browser checks for a disposable demo stack. Creates orders and inventory."""

from playwright.sync_api import sync_playwright

with sync_playwright() as pl:
    browser = pl.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 1090})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("http://127.0.0.1:8000")
    page.wait_for_selector(".bar")
    assert page.locator(".bar").count() == 7
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.body.scrollWidth") == 390

    def click(action):
        page.locator('[data-act="' + action + '"]').first.click()

    def fill(key, value):
        page.locator('[name="' + key + '"]').fill(value)

    def submit():
        with page.expect_response(lambda r: r.url.endswith("/api/overview")):
            page.locator("#submit").click()
        page.wait_for_selector("#modal", state="hidden")
        page.locator("#toast").wait_for(state="visible")

    click("stock")
    click("product")
    for k, v in [
        ("sku", "DEMO-1"),
        ("name", "Test Ürün"),
        ("category", "Test"),
        ("price", "15.35"),
        ("stock", "8"),
    ]:
        fill(k, v)
    submit()
    page.locator("#search").fill("DEMO-1")
    assert page.locator("#content tbody tr").count() == 1
    click("receive")
    page.locator("select[name=pid]").select_option(label="Test Ürün · 8 adet")
    fill("quantity", "2")
    submit()
    click("orders")
    click("order")
    fill("customer", "Test Şirket")
    page.locator("#lines select").first.select_option(label="Test Ürün · 10 adet")
    click("addline")
    assert page.locator("#lines select").count() == 2
    submit()
    click("orders")
    assert "Test Şirket" in page.locator("#content tbody tr").first.inner_text()
    click("detail")
    submit()
    assert "Sevk edildi" in page.locator("#content tbody tr").first.inner_text()
    click("orders")
    click("order")
    fill("customer", "İptal işlemi")
    submit()
    click("detail")
    click("cancel")
    submit()
    assert "İptal edildi" in page.locator("#content tbody tr").first.inner_text()
    click("moves")
    page.locator("#search").fill("DEMO-1")
    assert page.locator("#content tbody tr").count() == 3
    print("PASS mobile product, receipt, multi-item shipment, cancellation and ledger")
    assert not errors, errors
    browser.close()
