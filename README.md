# StockFlow

**How many units can we promise a customer today?** StockFlow helps a small team answer that question from one screen. It tracks physical inventory, reserves items for open orders and flags products that need replenishment.

Built with **Python, FastAPI, SQLite and vanilla JavaScript**. The interface is in Turkish. The demo includes 12 products and 43 fictional orders for an office furniture store.

![StockFlow overview with inventory value, open orders, seven days of demand and low-stock warnings](dashboard.png)

## Operations dashboard

[View the mobile layout](dashboard-mobile.png)

- Select a warehouse and open a KPI card to inspect inventory, outstanding orders or replenishment needs. The stock ring filters the catalog by available units after reservations.
- Compare orders placed with orders shipped over **7, 14 or 30 days**. Toggle between TRY and order count. Hover, tap or focus a day for exact values.
- Review the five products with the most shipped revenue in the chosen period. Category bars show the current retail value of physical inventory. Recent orders and low-stock alerts stay visible across date ranges.
- Press **Ctrl+K** or **⌘K** to find a page, product or order. Navigation and quick actions reflect the signed-in user’s permissions.

The charts use inline SVG and CSS. The UI serves Inter locally ([SIL Open Font License](static/inter-LICENSE.txt)) and makes no external font or chart requests.

## Start the demo

From the repository root, with Docker Compose v2 running, start the service and generate a first-run code.

```sh
docker compose up --build -d --wait
docker compose exec stockflow python accounts.py --demo
```

Open the [dashboard](http://127.0.0.1:8000/) and enter the code within ten minutes. Choose an administrator username (3–32 ASCII letters, numbers, dots, underscores or hyphens) and a password (12–128 characters). A new code replaces the previous one. After setup, skip the second command and sign in with your account.

Upgrading an existing demo adds account tables to the same database. Keep the existing volume and complete first-run setup. Run `docker compose down` to stop. The demo database stays in a named volume. Records are seeded only when the product catalog is empty.

## Team access

Open **Kullanıcılar** as an administrator to add accounts, assign roles, reset passwords or disable access. All active users can see all warehouses, including prices, customer names and movement history. The API checks permissions inside each inventory transaction.

| Role | Permitted changes |
| --- | --- |
| Yönetici (admin) | All operations and management of other accounts |
| Depo görevlisi (warehouse) | Add products, manage barcodes, receive stock, transfer units and ship orders |
| Satış görevlisi (sales) | Open and cancel orders, manage customers, read statements and issue sample invoices |
| İzleyici (viewer) | Read only |

Use **Parolam** to change your own password. Changes to a user's role, status or password revoke that user's sessions. Keep access to an administrator account. The setup command cannot recover a lost password once accounts exist.

## Customers, statements and invoicing

![StockFlow customer ledger showing a sample invoice, a payment and two adjustments](customers.png)

1. Open **Müşteriler → Yeni müşteri** to create a shared customer card. Each card has a unique ID, so two businesses can have the same name. Search by name, contact or ID. Filter by balance or inactive status.
2. In **Yeni sipariş**, select the customer card. Existing free-text orders keep their original names. They require an explicit account choice when invoicing, with no automatic name matching.
3. Ship the order. In **Siparişler → İncele**, choose **Fatura oluştur**. Confirmation creates one invoice and one debit represented by the same immutable row. Repeated requests for that order and customer reuse the same invoice. Reopen the PDF from the order or the statement.
4. As an administrator, select **Cari hareket** to record a collection, debit or credit. Each submission has a UUID. A retry reuses the existing entry. To correct a manual posting, add a documented offsetting entry.

The account spans all warehouses. A positive balance means the customer owes the store. A negative balance means the customer has credit. Collections are included in credits. Inactive accounts can still receive settlements. Statements show the running balance after each posting, newest first.

| Example | Debit (TL) | Credit (TL) | Outstanding (TL) |
| --- | ---: | ---: | ---: |
| Shipped order invoiced | 1,305.35 | | 1,305.35 |
| Bank collection | | 500.00 | 805.35 |
| Delivery charge | 80.00 | | 885.35 |
| Discount | | 25.00 | 860.35 |

The PDF is a **demonstration invoice**. It uses order-line prices and snapshots the customer, location and products at issue. Later edits do not rewrite it. There is no separate tax calculation, fiscal submission, payment processing or e-invoicing integration. Manual entries do not affect stock or the shipment-based profit report. Collections are tracked at account level, without allocation to individual invoices.

## Product labels and scanning

![StockFlow scanner with warehouse balances, a Code 128 barcode and QR code](scanner.png)

1. Select the active warehouse. Open **Kod okut** and choose a product or use **Ürünler → Etiket**. Every existing SKU already works without relabeling the database.
2. Download the **Code 128** or **QR** PNG, or print **Etiket PDF** at actual size on a 110 × 60 mm label. Both symbols encode the stable SKU. The label contains no prices, quantities or login links.
3. Click **Kamerayı aç** to grant camera access, choose a PNG, JPEG or WebP image up to 12 MB, or use a keyboard-style scanner in the code field and press Enter. For a quick test, load one of the downloaded PNGs with **Görsel seç**.
4. Check physical, reserved and available quantities. A lookup never changes stock. Users with receipt permission can explicitly choose **Stok girişi** and confirm the amount.
5. Administrators and warehouse staff can assign one additional packaging barcode when creating a product or under **Ambalaj barkodu → Düzenle**. Save an empty value to remove the alias. The original label stays valid. Alias values are case-insensitive and unique across SKUs and aliases. Keep leading zeros. Use 2–48 ASCII letters, digits, hyphens or underscores.

The camera needs a supported browser and a secure context such as localhost. Docker binds to the host loopback interface. The demo does not expose a phone-accessible network service. Use a single clear symbol per frame. Frames stay in the browser and only the decoded text and warehouse ID go to the lookup endpoint. Scanning stops after a read, on navigation or when the page is hidden. The reader supports QR, Code 128, Code 39, EAN-8/13, UPC-A and ITF. Scanned URLs are never opened.

The scanner uses the local UMD build of `@zxing/library` 0.23.0 from npm, distributed as [zxing.min.js](static/zxing.min.js) with its [license](static/zxing-LICENSE.txt). Playwright checks both PNG formats, a camera stream simulated with a canvas, camera shutdown and permission denial.

## Purchasing and gross profit

**Satın alma** and **Kâr analizi** are administrator-only. Supplier records are shared across locations. Purchase orders, shipments and balances belong to a warehouse.

![Gross profit by product and FIFO inventory costs](profit.png)

1. In **Satın alma**, choose **+ Tedarikçi** to add a supplier. Edit contact details or mark the supplier inactive to prevent new orders while keeping earlier purchases.
2. Select the destination warehouse. Use **+ Satın alma** to enter products, quantities and unit costs in TL. An open purchase has no stock effect.
3. Use **İncele → Tümünü teslim al** after the full delivery arrives. Stock entries, unit costs and order closure commit together. Repeated confirmations are safe. Cancellation is available before receipt. Partial deliveries and returns are outside this version.
4. In **Kâr analizi**, select the shipment period. **Giriş maliyetleri** also lists manual and opening receipts. Use **Maliyet gir** to record an unknown unit cost once. This recalculates affected historical results, including transfers.

![Purchase order and supplier management](purchasing.png)

### How to read the figures

* Gross profit equals the shipped quantity times the original sales line price, less FIFO cost of the units shipped. Gross margin divides profit by shipped sales. Open and cancelled orders, payments, taxes and operating expenses are excluded.
* FIFO consumes receipt lots in ledger posting order per warehouse and SKU. A transfer carries its costs into the destination queue at arrival. The date range filters shipments only. Stock cost always reflects current physical inventory, including reserved units.
* A missing cost leaves the affected profit and margin blank. The API exposes partial known amounts alongside missing unit counts. An explicit zero is allowed when recording a free manual receipt.
* A fresh demo seeds fictional opening costs. Upgrading preserves existing receipts and leaves unknown costs unset. The local demo replays the full ledger for each analysis.

For example, receive five units at 10 TL and four at 18 TL. Transfer eight to a branch and ship six there at 25.99 TL each. The branch records 155.94 TL of sales, 68 TL of cost and 87.94 TL of gross profit. Two units worth 36 TL remain there and one worth 18 TL remains at the source.

## Warehouses and transfers

Use the warehouse selector in the top bar to switch the dashboard, stock, orders, movement history and reports to one location. The catalog, prices and reorder thresholds are shared. A new warehouse starts with zero units of every product. Each order reserves stock at one location and ships from that same location.

![Warehouse balances and searchable transfer history](warehouses.png)

1. As an administrator, open **Depolar → Yeni depo** and create a second location. **Düzenle** renames an existing location without changing its ID.
2. Select the source location. Choose **Transfer yap**, a destination, a product and a quantity. Confirm to move the units immediately.
3. Check **Transfer geçmişi**. The same transfer appears as outgoing at the source and incoming at the destination. Filter by direction or search by transfer number, SKU, product, user, warehouse or note. Warehouse names in history reflect later renames.

**Example** — With 10 physical units and 3 reserved, at most 7 can move. Moving 5 leaves the source with 5 physical and 2 available. The destination gains 5. The transfer record, actor and both ledger entries commit together. A failed receipt rolls back the deduction. A retry with the same UUID, payload and actor returns the original transfer ID.

Existing installations assign prior orders and movements to **Merkez depo** (ID 1) on startup. Keep the existing volume. Older clients default to warehouse 1. Pass `warehouse_id` in the JSON body for products, receipts and orders, or as a query parameter for overview and reports. Permissions apply across all locations.

## Reports and exports

Select a warehouse, open **Raporlar** and choose a date range. The default covers the last 30 calendar days, including today. All signed-in roles can view the report. Administrators can download all four sections with **Excel indir** or **PDF indir**.

![StockFlow report preview with order totals and inventory alerts](reports.png)

* **Sipariş özeti** groups orders by current status. Amounts use the original order-line prices. Shipped value does not measure payments received.
* **Siparişler** includes orders created in the selected period. Both boundary dates are included in Türkiye time.
* **Stok hareketleri** uses the movement date, so an order created in January and dispatched in February contributes to January orders and February stock deductions.
* **Güncel stok** always shows current physical, reserved and available units plus reorder alerts. It is independent of the date filter.

Excel has four filterable worksheets with numeric TL amounts and date cells. The landscape PDF repeats column headers across pages. The preview sends a revision identifier on download. If the underlying report changes, the API returns HTTP 409 and prompts the user to refresh. Files are generated in memory.

## A two-minute walkthrough as administrator

1. In **Stok uyarıları**, select **+ Ekle** beside **Nova lambader**. Receive 10 units. Its reorder threshold is 8, so the alert disappears.
2. Select **Yeni sipariş**. Enter a customer, select the same lamp, order 3 units and save.
3. Open **Ürünler**. Physical stock is still 10, reserved stock is 3 and 7 units are available to sell. The warning is back.
4. In **Siparişler**, choose **İncele** for the order. Confirm shipment and check **Hareketler** for the 3-unit deduction. Alternatively, cancel the order to release all 3 units.

| Stage | Physical | Reserved | Available |
| --- | ---: | ---: | ---: |
| Received | 10 | 0 | 10 |
| Order opened | 10 | 3 | 7 |
| Shipped | 7 | 0 | 7 |
| Cancelled instead | 10 | 0 | 10 |

Bars group all orders by creation date, including later cancellations. The line groups shipped orders by stock movement date, counting each order once even when it contains multiple items. Both series use the prices saved on the order. Inventory value uses physical quantity times selling price. It estimates retail value. See **Kâr analizi** for acquisition costs and gross profit.

## Local Python setup

Use Python 3.12 from the repository root.

```sh
python -m venv .venv
# Windows PowerShell
.venv\Scripts\Activate.ps1
# On macOS or Linux use: source .venv/bin/activate
python -m pip install -r requirements.txt
python demo.py
```

Generate the first code with `python accounts.py --demo` in a second terminal with the same virtual environment active.

To start with an empty database, stop the demo and run `python -m uvicorn app:app --host 127.0.0.1 --port 8000`. Generate its first code with `python accounts.py` without the demo flag. The default app uses `data/stock.db` or the path set by `STOCKFLOW_DB`. The sample shop uses a separate `data/demo.db`.

## How inventory stays consistent

* The [SQL view](schema.sql) derives on-hand stock from movements and reserved stock from open order lines. Availability is their difference. An alert appears at or below the product's threshold.
* A write transaction starts before the availability check. Two customers competing for the last units cannot both reserve them. An invalid line rolls back the entire order.
* Each order carries a client-generated UUID. Retrying the same request returns the existing order ID. Reusing that ID with different contents returns HTTP 409.
* Shipping writes one movement per product. Repeating a shipment has no further effect. A shipped order cannot be cancelled.
* Prices are integer kuruş. Each order line stores its own price. The dashboard uses Türkiye time (UTC+3).

## REST endpoints

See the [API schemas](http://127.0.0.1:8000/docs). Send `X-StockFlow: 1` on every POST and PUT, including login. Keep the session cookie for subsequent requests. Browser writes must come from the same origin. Missing or expired sessions return 401 and forbidden actions return 403.

Passwords use Argon2id. The server stores session token digests and issues an eight-hour HttpOnly, SameSite=Strict cookie with Secure enabled over HTTPS. Failed credential checks share a limit of ten attempts per minute per client IP.

| Method | Path | Purpose |
| --- | --- | --- |
| GET | /api/auth/me | Check setup state or retrieve the current account |
| POST | /api/auth/setup | Create the first administrator with a one-time code |
| POST | /api/auth/login | Start a session |
| POST | /api/auth/logout | Revoke this session |
| POST | /api/auth/password | Change your password and revoke all your sessions |
| GET, POST | /api/users | List accounts or create an account as administrator |
| PUT | /api/users/{uid} | Update another account as administrator |
| GET | /api/reports?start=2026-01-01&end=2026-01-31 | JSON preview in kuruş. Append `&format=xlsx` or `&format=pdf` as admin and optionally `&revision=…` from the preview |
| GET, POST | /api/warehouses | Read balances or create a warehouse with a name |
| PUT | /api/warehouses/{wid} | Rename a warehouse |
| GET | /api/transfers | List transfers, optionally filtered by warehouse_id |
| POST | /api/transfers | Transfer stock using reference (UUID), source and destination IDs, product_id, quantity and optional note |
| GET | /api/procurement?warehouse_id=1 | Suppliers and warehouse purchase orders |
| POST, PUT | /api/suppliers and /api/suppliers/{sid} | Create or update a supplier |
| POST | /api/purchases | Send a UUID reference, supplier_id, warehouse_id and lines with product_id, quantity and unit_cost in kuruş |
| PUT | /api/purchases/{oid}/received or /cancelled | Receive all lines or cancel |
| PUT | /api/receipt-costs/{mid} | Assign unit_cost in kuruş to an unpriced direct stock receipt |
| GET | /api/profit?warehouse_id=1&start=2026-01-01&end=2026-01-31 | Product and warehouse totals in kuruş, margin in percent |
| GET | /api/scan?code=MOB-208&warehouse_id=1 | Resolve a SKU or packaging code in the selected warehouse |
| GET | /api/products/{pid}/label/{kind} | Download a barcode or QR PNG, or a PDF using barcode, qr or pdf |
| PUT | /api/products/{pid}/barcode | Set or clear the additional code using the code field |
| GET, POST | /api/customers | Read shared balances or create a customer card |
| PUT | /api/customers/{cid} | Update name, contact, address and active status |
| GET | /api/customers/{cid}/ledger | Read the statement and running balances |
| POST | /api/customers/{cid}/entries | Admin only. Supply a UUID reference, kind (payment, debit or credit), positive amount in kuruş and note |
| POST | /api/orders/{oid}/invoice | Issue a sample invoice for a shipped order with customer_id |
| GET | /api/invoices/{iid}/pdf | Download the original invoice snapshot as PDF |
| GET | /api/overview | Read inventory, orders, lines and movements in one consistent snapshot |
| POST | /api/products | Add a product and optional opening quantity (use zero for none) |
| POST | /api/products/{id}/receipts | Record a delivery with a note |
| POST | /api/orders | Reserve products with a customer name and optional matching customer_id |
| PUT | /api/orders/{id}/shipped | Deduct stock and close the order |
| PUT | /api/orders/{id}/cancelled | Release a reservation |

## Verification and scope

Run `python -m unittest -v` for isolated API tests covering concurrent invoice issuance, ledger retries, customer permissions, concurrent goods receipt, FIFO transfer costs, missing costs, losses, date boundaries, export permissions, workbook contents, session lifecycle and inventory rules. The concurrency test sends eight competing requests for the final five units and checks for exactly one success. [GitHub Actions](.github/workflows/ci.yml) also starts a fresh Docker demo and runs [Playwright](check_ui.py) through setup, administrator and viewer access, both file downloads, product creation, receipt, shipment, cancellation, warehouse creation and transfer history at mobile width.

StockFlow is a multi-warehouse local demo. Keep it on loopback and use fictional data. A shared deployment would need HTTPS, a recovery process, backups and paginated queries for the growing order and movement history.
