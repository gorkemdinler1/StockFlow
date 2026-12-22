# StockFlow

**How many units can we promise a customer today?** StockFlow helps a small team answer that question from one screen. It tracks physical inventory, reserves items for open orders and flags products that need replenishment.

Built with **Python, FastAPI, SQLite and vanilla JavaScript**. The interface is in Turkish. The demo includes 12 products and 43 fictional orders for an office furniture store.

![StockFlow overview with inventory value, open orders, seven days of demand and low-stock warnings](dashboard.png)

## Try it in one command

From the repository root, with Docker Compose v2 running:

```sh
docker compose up --build -d --wait
```

Open the [dashboard](http://127.0.0.1:8000/) or [interactive API documentation](http://127.0.0.1:8000/docs). Run `docker compose down` to stop. The demo database stays in a named volume. Records are seeded only when the product catalog is empty.

### A two-minute walkthrough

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

The chart counts orders by creation date, including later cancellations. Inventory value uses physical quantity times selling price. It estimates retail value. Profit and acquisition costs are outside the dashboard.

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

To start with an empty database, stop the demo and run `python -m uvicorn app:app --host 127.0.0.1 --port 8000`. The default app uses `data/stock.db` or the path set by `STOCKFLOW_DB`. The sample shop uses a separate `data/demo.db`.

## How inventory stays consistent

* The [SQL view](schema.sql) derives on-hand stock from movements and reserved stock from open order lines. Availability is their difference. An alert appears at or below the product's threshold.
* A write transaction starts before the availability check. Two customers competing for the last units cannot both reserve them. An invalid line rolls back the entire order.
* Each order carries a client-generated UUID. Retrying the same request returns the existing order ID. Reusing that ID with different contents returns HTTP 409.
* Shipping writes one movement per product. Repeating a shipment has no further effect. A shipped order cannot be cancelled.
* Prices are integer kuruş. Each order line stores its own price. The dashboard uses Türkiye time (UTC+3).

## REST endpoints

| Method | Path | Purpose |
| --- | --- | --- |
| GET | /api/overview | Read inventory, orders, lines and movements in one consistent snapshot |
| POST | /api/products | Add a product and optional opening quantity (use zero for none) |
| POST | /api/products/{id}/receipts | Record a delivery with a note |
| POST | /api/orders | Reserve one or more products for a customer |
| PUT | /api/orders/{id}/shipped | Deduct stock and close the order |
| PUT | /api/orders/{id}/cancelled | Release a reservation |

## Verification and scope

Run `python -m unittest -v` for isolated API tests. The concurrency test sends eight competing requests for the final five units and checks for exactly one success. [GitHub Actions](.github/workflows/ci.yml) also starts a fresh Docker demo and runs [Playwright](check_ui.py) through product creation, receipt, shipment, cancellation and movement history at mobile width.

StockFlow is a single-warehouse local demo with no user accounts or access control. Keep it on loopback and use fictional data. A shared deployment would need authentication, backups and paginated queries for the growing order and movement history.
