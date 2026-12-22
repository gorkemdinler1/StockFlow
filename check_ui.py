"""Browser checks for a disposable demo stack. Creates orders and inventory."""

import secrets
import subprocess

from playwright.sync_api import sync_playwright

code = subprocess.check_output(
    ["docker", "compose", "exec", "-T", "stockflow", "python", "accounts.py", "--demo"],
    text=True,
).strip()
owner_password = secrets.token_urlsafe(24)
viewer_password = secrets.token_urlsafe(24)

with sync_playwright() as pl:
    browser = pl.chromium.launch()
    page = browser.new_page(viewport={"width": 1440, "height": 1090})
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto("http://127.0.0.1:8000")
    page.set_default_timeout(8000)
    page.wait_for_selector("#setupCode")
    page.fill("#setupCode", code)
    page.fill("#loginName", "manager")
    page.fill("#loginPass", owner_password)
    page.click("#loginButton")
    page.wait_for_selector(".dayPoint")
    assert page.locator(".dayPoint").count() == 7
    page.locator(".dayPoint").first.focus()
    assert page.is_visible("#chartTip")
    page.select_option("#period", "14")
    assert page.locator(".dayPoint").count() == 14
    assert "159.330" in page.inner_text("#plotTotal")
    page.click('[data-unit="count"]')
    assert page.inner_text("#plotTotal") == "34 sipariş"
    page.select_option("#period", "30")
    assert page.locator(".dayPoint").count() == 30
    for width in (1024, 820, 390, 360, 320):
        page.set_viewport_size({"width": width, "height": 844})
        assert page.evaluate("document.body.scrollWidth") == width, width
    page.set_viewport_size({"width": 1440, "height": 1090})
    page.select_option("#period", "7")
    page.click('[data-unit="value"]')
    for key, count in (("ok", 8), ("low", 3), ("empty", 1)):
        page.click(f'button[data-stock="{key}"]')
        assert page.input_value("#filter") == key
        assert page.locator("#list tbody tr").count() == count
        page.click('#nav [data-act="home"]')
    page.keyboard.press("Control+k")
    page.fill("#lookup", "MOB-208")
    page.press("#lookup", "Enter")
    assert page.locator("#list tbody tr").count() == 1
    assert "Vera" in page.inner_text("#list")
    page.click('#nav [data-act="home"]')
    print(
        "PASS sales periods, shipping totals, mobile widths, stock filters and search"
    )
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.body.scrollWidth") == 390

    def click(action):
        button = page.locator('[data-act="' + action + '"]').first
        if action == "logout":
            page.click("#profile summary")
        elif (
            not button.is_visible()
            and page.locator('#nav [data-act="' + action + '"]').count()
        ):
            page.click("#menu")
        button.click()

    def fill(key, value):
        page.locator('[name="' + key + '"]').fill(value)

    def submit():
        with page.expect_response(
            lambda r: r.url.split("?")[0].endswith("/api/overview")
        ):
            page.locator("#submit").click()
        page.wait_for_selector("#modal", state="hidden")
        page.locator("#toast").wait_for(state="visible")

    click("reports")
    page.wait_for_selector("#reportBody")
    assert page.evaluate("document.body.scrollWidth") == 390
    assert page.locator("#reportBody tbody tr").count() == 43
    for name, ext, magic in [
        ("Excel indir", "xlsx", b"PK"),
        ("PDF indir", "pdf", b"%PDF"),
    ]:
        with page.expect_download() as download:
            page.get_by_text(name, exact=True).click()
        assert download.value.suggested_filename.endswith("." + ext)
        assert download.value.path().read_bytes().startswith(magic)
    page.locator(".reportTabs button").last.click()
    assert page.locator("#reportBody tbody tr").count() == 12
    print("PASS reports, Excel and PDF downloads")
    click("scanner")
    page.select_option("#pickSku", "MOB-208")
    page.wait_for_selector(".labelPreview")
    page.wait_for_function(
        "Array.from(document.querySelectorAll('.labelPreview img')).every(img=>img.naturalWidth>0)"
    )
    assert page.evaluate("document.body.scrollWidth") == 390
    for label, ext, signature in [
        ("Barkod PNG", "png", b"\x89PNG"),
        ("QR PNG", "png", b"\x89PNG"),
        ("Etiket PDF", "pdf", b"%PDF"),
    ]:
        with page.expect_download() as download:
            page.get_by_text(label, exact=True).click()
        file = download.value
        assert file.suggested_filename.endswith(ext)
        assert file.path().read_bytes().startswith(signature)
        if ext == "png":
            page.fill("#scanCode", "")
            with page.expect_response(lambda r: "/api/scan?" in r.url) as lookup:
                page.set_input_files(
                    "#scanFile",
                    {
                        "name": "label.png",
                        "mimeType": "image/png",
                        "buffer": file.path().read_bytes(),
                    },
                )
            assert lookup.value.json()["sku"] == "MOB-208"
            page.wait_for_selector(".labelPreview")
    page.click("#aliasEdit")
    fill("code", "0000012345678")
    submit()
    page.locator(".packaging b").get_by_text("0000012345678").wait_for()
    page.fill("#scanCode", "0000012345678")
    page.press("#scanCode", "Enter")
    page.wait_for_selector(".labelPreview")
    assert "Vera çalışma sandalyesi" in page.inner_text("#scanResult")
    page.fill("#scanCode", "NO_SUCH_PRODUCT")
    page.press("#scanCode", "Enter")
    page.get_by_text("Bu kodla eşleşen ürün yok.").wait_for()
    # Inject an actual video stream of a rendered label into the isolated browser.
    page.evaluate("""async () => {
        const img=new Image();
        img.src='/api/products/1/label/qr';
        await img.decode();
        const canvas=document.createElement('canvas');
        canvas.width=640;canvas.height=480;
        const ctx=canvas.getContext('2d');
        ctx.fillStyle='white';ctx.fillRect(0,0,640,480);
        ctx.drawImage(img,140,60);
        navigator.mediaDevices.getUserMedia=async()=>{
            window.testTrack=canvas.captureStream(10).getVideoTracks()[0];
            ctx.drawImage(img,140,60);
            return new MediaStream([window.testTrack]);
        };
    }""")
    page.click("#startCam")
    page.locator(".labelPreview").get_by_text("AYD-101").wait_for()
    assert page.evaluate("window.testTrack.readyState") == "ended"
    page.evaluate(
        """()=>{navigator.mediaDevices.getUserMedia=async()=>{throw new DOMException("Denied","NotAllowedError")}}"""
    )
    page.click("#startCam")
    page.get_by_text("Kamera izni verilmedi.", exact=False).wait_for()
    print(
        "PASS PNG barcode and QR round trips, PDF, packaging alias, simulated camera and permission denial"
    )
    click("users")
    click("invite")
    fill("username", "reader")
    fill("password", viewer_password)
    page.select_option("select[name=role]", "viewer")
    submit()
    page.get_by_text("reader", exact=True).wait_for()
    click("logout")
    page.wait_for_selector("#loginButton")
    page.fill("#loginName", "reader")
    page.fill("#loginPass", viewer_password)
    page.click("#loginButton")
    page.wait_for_selector(".dayPoint")
    assert (
        page.locator(
            '[data-act="customers"],[data-act="users"],[data-act="receive"],[data-act="order"]'
        ).count()
        == 0
    )
    click("orders")
    click("detail")
    assert not page.locator("#submit").is_visible()
    assert page.locator('[data-act="cancel"]').count() == 0
    click("close")
    assert page.locator('[data-act="profit"],[data-act="procurement"]').count() == 0
    click("reports")
    page.wait_for_selector("#reportBody")
    assert page.locator("#actions button").count() == 0
    click("logout")
    page.wait_for_selector("#loginButton")
    page.fill("#loginName", "manager")
    page.fill("#loginPass", owner_password)
    page.click("#loginButton")
    page.wait_for_selector(".dayPoint")
    print(
        "PASS initial setup, admin creation of a viewer, logout and read-only controls"
    )
    click("customers")
    page.click("#newCustomer")
    fill("name", "Test Şirket")
    fill("contact", "ofis@example.com")
    fill("address", "Çankaya, Ankara")
    submit()
    page.wait_for_selector("#addEntry")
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
    page.select_option("#buyerId", value="1")
    assert page.input_value('[name="customer"]') == "Test Şirket"
    page.locator("#lines select").first.select_option(label="Test Ürün · 10 adet")
    click("addline")
    assert page.locator("#lines select").count() == 2
    submit()
    click("orders")
    assert "Test Şirket" in page.locator("#content tbody tr").first.inner_text()
    click("detail")
    submit()
    assert "Sevk edildi" in page.locator("#content tbody tr").first.inner_text()
    click("detail")
    click("invoice")
    submit()
    page.wait_for_selector(".invoiceLink")
    with page.expect_download() as invoice:
        page.click(".invoiceLink")
    assert invoice.value.path().read_bytes().startswith(b"%PDF")
    for kind, amount, note in [
        ("payment", "500", "Banka havalesi"),
        ("debit", "80", "Nakliye"),
        ("credit", "25", "İndirim"),
    ]:
        page.click("#addEntry")
        page.select_option('[name="kind"]', value=kind)
        fill("amount", amount)
        fill("note", note)
        submit()
        page.locator("#billingView").get_by_text(note, exact=True).wait_for()
    assert page.locator("#billingView tbody tr").count() == 4
    assert page.evaluate("document.body.scrollWidth") == 390
    print("PASS customer account, invoicing, PDF and three account movement types")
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
    click("sites")
    click("newSite")
    fill("name", "Ankara şubesi")
    submit()
    click("transfer")
    page.select_option(
        "select[name=product_id]", label="Vera çalışma sandalyesi · 21 adet"
    )
    fill("quantity", "5")
    fill("note", "Şube açılışı")
    submit()
    page.locator("#history").get_by_text("−5").wait_for()
    assert page.evaluate("document.body.scrollWidth") == 390
    click("chooseSite")
    page.locator("#history").get_by_text("+5").wait_for()
    page.select_option("#direction", "out")
    assert "Kayıt bulunamadı" in page.inner_text("#history")
    page.select_option("#direction", "in")
    assert "Şube açılışı" in page.inner_text("#history")
    click("stock")
    page.fill("#search", "MOB-208")
    assert page.locator("#list tbody tr td").nth(3).inner_text() == "5"
    print(
        "PASS warehouse creation, transfer, history filters and destination inventory"
    )
    click("home")
    assert page.inner_text("#plotTotal") == "₺0"
    click("procurement")
    page.click('[data-buy="supplier"]')
    fill("name", "Anadolu Ofis")
    fill("contact", "satinalma@example.com")
    submit()
    page.get_by_text("Anadolu Ofis", exact=True).wait_for()
    page.click('[data-buy="new"]')
    page.fill(".qty", "4")
    page.fill(".cost", "750.25")
    page.click("#addPoLine")
    page.locator(".cost").last.fill("2400")
    submit()
    page.click('[data-buy="view"]')
    submit()
    page.locator("#poList").get_by_text("Teslim alındı").wait_for()
    assert page.evaluate("document.body.scrollWidth") == 390
    click("profit")
    page.wait_for_selector("#profitBody table")
    assert "Brüt kâr" in page.inner_text("#profitBody")
    assert "SA-0001" in page.inner_text("#profitBody")
    assert page.evaluate("document.body.scrollWidth") == 390
    print("PASS supplier, two-line purchase, receipt costs and profit dashboard")
    page.select_option("#site", value="1")
    page.wait_for_selector("#costHistory [data-buy=cost]")
    page.locator("[data-buy=cost]").first.click()
    fill("unit_cost", "12.50")
    submit()
    page.wait_for_selector("#costHistory")
    assert page.locator("[data-buy=cost]").count() == 1
    print("PASS manual receipt cost entry")
    assert not errors, errors
    browser.close()
