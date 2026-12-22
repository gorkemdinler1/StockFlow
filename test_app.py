import secrets
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient

import accounts
import app


class StockFlowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old = app.DATABASE
        self.addCleanup(setattr, app, "DATABASE", old)
        app.DATABASE = Path(tmp.name) / "test.db"
        self.client = self.enterContext(TestClient(app.app))
        self.client.headers["X-StockFlow"] = "1"
        with app.transaction(True) as db:
            code = accounts.new_code(db)
        self.login = {"username": "owner", "password": secrets.token_urlsafe(24)}
        self.setup = {**self.login, "code": code}
        created = self.client.post("/api/auth/setup", json=self.setup)
        self.assertEqual(created.status_code, 201, created.text)
        self.item = {
            "sku": "lamp-1",
            "name": "Lamba",
            "category": "Ofis",
            "stock": 5,
            "price": 2599,
            "minimum": 2,
        }
        response = self.client.post("/api/products", json=self.item)
        self.assertEqual(response.status_code, 201)
        self.pid = response.json()["id"]

    def overview(self):
        return self.client.get("/api/overview").json()

    def order(self, qty, ref=None, extra=None):
        lines = [{"product_id": self.pid, "quantity": qty}]
        if extra:
            lines.append(extra)
        return self.client.post(
            "/api/orders",
            json={"customer": "Demo", "reference": ref or str(uuid4()), "lines": lines},
        )

    def check_stock(self, stock, reserved):
        row = self.overview()["products"][0]
        self.assertEqual(
            (row["stock"], row["reserved"], row["available"]),
            (stock, reserved, stock - reserved),
        )

    def test_shipping_and_retries(self):
        ref = str(uuid4())
        order = self.order(3, ref).json()
        self.assertEqual(self.order(3, ref).json(), order)
        self.assertEqual(self.order(4, ref).status_code, 409)
        self.check_stock(5, 3)
        self.assertEqual(self.overview()["orders"][0]["total"], 7797)
        path = f"/api/orders/{order['id']}/"
        for _ in range(2):
            self.assertEqual(self.client.put(path + "shipped").status_code, 200)
        self.check_stock(2, 0)
        self.assertEqual(len(self.overview()["movements"]), 2)
        self.assertEqual(self.client.put(path + "cancelled").status_code, 409)

    def test_cancel_and_receive(self):
        oid = self.order(5).json()["id"]
        self.assertEqual(self.order(1).status_code, 409)
        self.client.put(f"/api/orders/{oid}/cancelled")
        self.check_stock(5, 0)
        self.assertEqual(len(self.overview()["movements"]), 1)
        self.client.post(
            f"/api/products/{self.pid}/receipts",
            json={"quantity": 7, "note": "Tedarik"},
        )
        self.check_stock(12, 0)

    def test_multiline_rollback(self):
        second = self.client.post(
            "/api/products", json=dict(self.item, sku="sku2", stock=1)
        ).json()["id"]
        result = self.order(3, extra={"product_id": second, "quantity": 2})
        self.assertEqual(result.status_code, 409)
        self.assertEqual(self.overview()["orders"], [])
        self.check_stock(5, 0)
        self.assertEqual(
            self.order(3, extra={"product_id": second, "quantity": 1}).status_code, 200
        )
        self.assertEqual(self.overview()["orders"][0]["total"], 4 * 2599)

    def test_concurrent_reservations(self):
        start = Barrier(8)

        def attempt(_):
            start.wait(timeout=10)
            return self.order(5).status_code

        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(attempt, range(8)))
        self.assertEqual(sorted(results), [200] + [409] * 7)
        self.check_stock(5, 5)

    def test_input_validation(self):
        self.assertEqual(
            self.client.post(
                "/api/products", json=dict(self.item, sku="LAMP-1")
            ).status_code,
            409,
        )
        self.assertEqual(self.order(0).status_code, 422)
        self.assertEqual(
            self.order(1, extra={"product_id": self.pid, "quantity": 1}).status_code,
            422,
        )
        self.assertEqual(self.client.get("/").status_code, 200)
        self.assertEqual(self.client.get("/static/app.js").status_code, 200)
        self.assertEqual(
            self.client.get("/api/overview").json()["products"][0]["sku"], "LAMP-1"
        )

    def add_role(self, role):
        account = {"username": role, "password": secrets.token_urlsafe(24)}
        created = self.client.post("/api/users", json={**account, "role": role})
        self.assertEqual(created.status_code, 201)
        c = self.enterContext(TestClient(app.app))
        c.headers["X-StockFlow"] = "1"
        self.assertEqual(c.post("/api/auth/login", json=account).status_code, 200)
        return c, created.json()["id"], account

    def test_roles_and_boundaries(self):
        sales, _, _ = self.add_role("sales")
        warehouse, _, _ = self.add_role("warehouse")
        viewer, _, _ = self.add_role("viewer")
        order = {
            "customer": "Mira",
            "reference": str(uuid4()),
            "lines": [{"product_id": self.pid, "quantity": 2}],
        }
        for c in (sales, warehouse, viewer):
            self.assertEqual(c.get("/api/overview").status_code, 200)
            self.assertEqual(c.get("/api/users").status_code, 403)
        for c in (viewer, sales):
            self.assertEqual(c.post("/api/products", json=self.item).status_code, 403)
            self.assertEqual(
                c.post(
                    f"/api/products/{self.pid}/receipts",
                    json={"quantity": 2, "note": "new"},
                ).status_code,
                403,
            )
        for c in (viewer, warehouse):
            self.assertEqual(c.post("/api/orders", json=order).status_code, 403)
        oid = sales.post("/api/orders", json=order).json()["id"]
        path = f"/api/orders/{oid}/"
        self.assertEqual(sales.put(path + "shipped").status_code, 403)
        self.assertEqual(warehouse.put(path + "cancelled").status_code, 403)
        self.assertEqual(viewer.put(path + "shipped").status_code, 403)
        self.assertEqual(warehouse.put(path + "shipped").status_code, 200)
        self.check_stock(3, 0)
        self.assertNotIn("password", self.client.get("/api/users").text)

    def test_role_change_and_disable_revoke_sessions(self):
        c, uid, account = self.add_role("warehouse")
        path = f"/api/users/{uid}"
        edit = {"role": "viewer", "active": True}
        self.assertEqual(self.client.put(path, json=edit).status_code, 200)
        self.assertEqual(c.get("/api/overview").status_code, 401)
        self.assertEqual(c.post("/api/auth/login", json=account).status_code, 200)
        self.assertEqual(c.post("/api/products", json=self.item).status_code, 403)
        self.client.put(path, json={**edit, "active": False})
        self.assertEqual(c.get("/api/overview").status_code, 401)
        self.assertEqual(c.post("/api/auth/login", json=account).status_code, 401)
        self.assertEqual(self.client.put("/api/users/1", json=edit).status_code, 409)

    def test_authentication_and_logout(self):
        self.assertEqual(
            self.client.post("/api/auth/setup", json=self.setup).status_code, 409
        )
        self.assertEqual(
            self.client.post(
                "/api/auth/logout", headers={"Origin": "https://invalid.example"}
            ).status_code,
            403,
        )
        cookie = self.client.cookies.get(accounts.COOKIE)
        self.client.post("/api/auth/logout")
        self.client.cookies.set(accounts.COOKIE, cookie)
        self.assertEqual(self.client.get("/api/overview").status_code, 401)
        self.assertEqual(
            self.client.post("/api/products", json=self.item).status_code, 401
        )
        self.client.cookies.clear()
        auth = self.client.post("/api/auth/login", json=self.login)
        self.assertIn("HttpOnly", auth.headers["set-cookie"])
        self.assertIn("samesite=strict", auth.headers["set-cookie"].lower())
        with app.transaction(True) as db:
            db.execute("UPDATE sessions SET expires=0")
            self.assertTrue(
                db.execute("SELECT password_hash FROM users")
                .fetchone()[0]
                .startswith("$argon2id$")
            )
        self.assertEqual(self.client.get("/api/overview").status_code, 401)

    def test_password_rotation(self):
        v, uid, cred = self.add_role("viewer")
        other = self.enterContext(TestClient(app.app))
        other.headers["X-StockFlow"] = "1"
        other.post("/api/auth/login", json=cred)
        new = secrets.token_urlsafe(24)
        self.assertEqual(
            v.post(
                "/api/auth/password",
                json={"current": cred["password"], "password": new},
            ).status_code,
            200,
        )
        self.assertEqual(other.get("/api/overview").status_code, 401)
        self.assertEqual(other.post("/api/auth/login", json=cred).status_code, 401)
        self.assertEqual(v.get("/api/overview").status_code, 200)
        self.assertEqual(
            self.client.put(
                f"/api/users/{uid}",
                json={"role": "viewer", "active": True, "password": cred["password"]},
            ).status_code,
            200,
        )
        self.assertEqual(v.get("/api/overview").status_code, 401)
        self.assertEqual(other.post("/api/auth/login", json=cred).status_code, 200)

    def test_rate_limit(self):
        with app.transaction(True) as db:
            db.executemany(
                "INSERT INTO failures VALUES('testclient',unixepoch())", [()] * 10
            )
        self.assertEqual(
            self.client.post("/api/auth/login", json=self.login).status_code, 429
        )

    def test_period_and_export(self):
        from io import BytesIO

        from openpyxl import load_workbook

        oid = self.order(2).json()["id"]
        self.client.put(f"/api/orders/{oid}/shipped")
        with app.transaction(True) as db:
            db.execute(
                "UPDATE orders SET created='2026-01-31T23:59:59+03:00',customer='=1+1'"
            )
            db.execute("UPDATE movements SET created='2026-02-01T00:00:00+03:00'")
        url = "/api/reports?start=2026-01-31&end=2026-01-31"
        result = self.client.get(url).json()
        overview, orders, moves, stock = result["groups"]
        self.assertEqual(overview["rows"][1], ["Sevk edildi", 1, 5198])
        self.assertEqual(len(orders["rows"]), 1)
        self.assertFalse(moves["rows"])
        self.assertEqual(stock["rows"][0][2], 3)
        url += "&revision=" + result["revision"]
        x = self.client.get(url + "&format=xlsx")
        book = load_workbook(BytesIO(x.content))
        self.assertEqual(len(book.worksheets), 4)
        ws = book["Siparişler"]
        self.assertEqual(ws["F4"].value, 51.98)
        self.assertEqual(ws["C4"].value, "=1+1")
        self.assertEqual(ws["C4"].data_type, "s")
        pdf = self.client.get(url + "&format=pdf")
        self.assertTrue(pdf.content.startswith(b"%PDF"))
        self.order(1)
        self.assertEqual(self.client.get(url + "&format=pdf").status_code, 409)

    def test_report_access(self):
        url = "/api/reports?start=2026-01-01&end=2026-01-31"
        self.assertEqual(
            self.client.get("/api/reports?start=2026-02-01&end=2026-01-01").status_code,
            422,
        )
        for role in ("viewer", "sales", "warehouse"):
            with app.transaction(True) as db:
                db.execute("UPDATE users SET role=?", (role,))
            self.assertEqual(self.client.get(url).status_code, 200)
            for ext in ("xlsx", "pdf"):
                self.assertEqual(
                    self.client.get(url + "&format=" + ext).status_code, 403
                )
        self.client.cookies.clear()
        self.assertEqual(self.client.get(url).status_code, 401)

    def transfer_data(self):
        r = self.client.post("/api/warehouses", json={"name": "Ankara"})
        self.assertEqual(r.status_code, 201)
        return {
            "source": 1,
            "destination": r.json()["id"],
            "reference": str(uuid4()),
            "product_id": self.pid,
            "quantity": 3,
        }

    def test_transfer_reservations_and_retry(self):
        payload = self.transfer_data()
        self.order(2)

        def post(**updates):
            return self.client.post("/api/transfers", json={**payload, **updates})

        self.assertEqual(post(quantity=4).status_code, 409)
        self.assertEqual(post(destination=1).status_code, 422)
        self.assertEqual(post(destination=999).status_code, 404)
        self.assertEqual(post(quantity=0).status_code, 422)
        self.assertEqual(self.overview()["transfers"], [])
        result = post()
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json(), post().json())
        self.assertEqual(post(quantity=1).status_code, 409)
        self.check_stock(2, 2)
        dest = self.client.get("/api/overview?warehouse_id=2").json()
        self.assertEqual(dest["products"][0]["available"], 3)
        self.assertFalse(dest["orders"])
        self.assertEqual(dest["transfers"], self.overview()["transfers"])
        self.assertEqual(len(dest["transfers"]), 1)
        self.assertEqual(dest["transfers"][0]["username"], "owner")
        with app.transaction() as db:
            legs = db.execute(
                "SELECT warehouse_id,delta FROM movements WHERE transfer_id=? ORDER BY warehouse_id",
                (result.json()["id"],),
            )
            self.assertEqual([tuple(r) for r in legs], [(1, -3), (2, 3)])

    def test_local_fulfillment_and_reports(self):
        self.client.post("/api/transfers", json=self.transfer_data())
        order = {
            "reference": str(uuid4()),
            "customer": "Ankara",
            "warehouse_id": 2,
            "lines": [{"product_id": self.pid, "quantity": 3}],
        }
        oid = self.client.post("/api/orders", json=order).json()["id"]
        self.assertEqual(
            self.client.post(
                "/api/orders", json=dict(order, warehouse_id=1)
            ).status_code,
            409,
        )
        self.assertEqual(self.order(3).status_code, 409)
        self.client.put(f"/api/orders/{oid}/shipped")
        self.client.post(
            f"/api/products/{self.pid}/receipts",
            json={"warehouse_id": 2, "quantity": 7, "note": "Mal kabul"},
        )
        self.check_stock(2, 0)
        day = self.overview()["today"]
        url = f"/api/reports?start=2000-01-01&end={day}"
        self.assertEqual(self.client.get(url).json()["groups"][1]["rows"], [])
        result = self.client.get(url + "&warehouse_id=2").json()
        self.assertEqual(result["warehouse"], "Ankara")
        self.assertEqual(result["groups"][1]["rows"][0][-1], 7797)
        self.assertEqual(result["groups"][3]["rows"][0][2], 7)
        self.assertEqual([r[3] for r in result["groups"][2]["rows"]], [7, -3, 3])

    def test_competing_transfer_and_order(self):
        payload = self.transfer_data()
        start = Barrier(2)

        def attempt(move):
            start.wait(timeout=10)
            if move:
                return self.client.post("/api/transfers", json=payload).status_code
            return self.order(4).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(attempt, [True, False])), [200, 409])
        warehouses = self.client.get("/api/warehouses").json()
        self.assertEqual(sum(w["stock"] for w in warehouses), 5)
        self.assertTrue(all(w["available"] >= 0 for w in warehouses))

    def test_site_permissions_and_history(self):
        payload = self.transfer_data()
        self.assertEqual(
            self.client.post("/api/warehouses", json={"name": " ANKARA "}).status_code,
            409,
        )
        self.client.post("/api/warehouses", json={"name": "İzmir"})
        for role in ("viewer", "sales", "warehouse"):
            c, _, _ = self.add_role(role)
            self.assertEqual(
                c.post("/api/warehouses", json={"name": "Ek depo"}).status_code, 403
            )
            self.assertEqual(
                c.put("/api/warehouses/1", json={"name": "Ek depo"}).status_code, 403
            )
            self.assertEqual(
                c.post("/api/transfers", json=payload).status_code,
                200 if role == "warehouse" else 403,
            )
        self.assertEqual(
            self.client.put("/api/warehouses/2", json={"name": "Depo B"}).status_code,
            200,
        )
        self.assertEqual(
            self.client.get("/api/transfers").json()[0]["destination_name"], "Depo B"
        )
        self.assertEqual(self.client.get("/api/transfers?warehouse_id=3").json(), [])
        self.assertEqual(
            self.client.get("/api/overview?warehouse_id=999").status_code, 404
        )

    def test_transfer_rolls_back_both_legs(self):
        import sqlite3

        payload = self.transfer_data()
        with app.transaction(True) as db:
            db.execute("""CREATE TRIGGER block_destination BEFORE INSERT ON movements
            WHEN NEW.warehouse_id=2 BEGIN SELECT RAISE(ABORT,'destination blocked'); END""")
        with self.assertRaisesRegex(sqlite3.IntegrityError, "destination blocked"):
            self.client.post("/api/transfers", json=payload)
        self.check_stock(5, 0)
        self.assertEqual(self.client.get("/api/transfers").json(), [])
        self.assertEqual(len(self.overview()["movements"]), 1)

    def purchase_data(self):
        sid = self.client.post(
            "/api/suppliers", json={"name": "İpek Mobilya", "contact": "Demo"}
        ).json()["id"]
        return {
            "reference": str(uuid4()),
            "supplier_id": sid,
            "warehouse_id": 1,
            "lines": [{"product_id": self.pid, "quantity": 4, "unit_cost": 1800}],
        }

    def profit(self, wid=1):
        return self.client.get(
            f"/api/profit?warehouse_id={wid}&start=2000-01-01&end=2099-01-01"
        ).json()["total"]

    def test_purchase_lifecycle_and_retry(self):
        po = self.purchase_data()
        second = self.client.post(
            "/api/products", json=dict(self.item, sku="LAMP-2", stock=0)
        ).json()["id"]
        po["lines"].append({"product_id": second, "unit_cost": 2100, "quantity": 3})
        oid = self.client.post("/api/purchases", json=po).json()["id"]
        self.assertEqual(self.client.post("/api/purchases", json=po).json()["id"], oid)
        self.assertEqual(
            self.client.post(
                "/api/purchases", json=dict(po, lines=po["lines"][:1])
            ).status_code,
            409,
        )
        self.check_stock(5, 0)
        path = f"/api/purchases/{oid}/"
        for _ in range(2):
            self.assertEqual(self.client.put(path + "received").status_code, 200)
        self.assertEqual(self.client.put(path + "cancelled").status_code, 409)
        self.check_stock(9, 0)
        self.assertEqual(len(self.overview()["movements"]), 3)
        self.assertEqual(self.profit()["stock_cost"], 13500)
        self.assertEqual(self.profit()["unpriced"], 5)
        self.assertEqual(
            self.client.get("/api/procurement?warehouse_id=1").json()["orders"][0][
                "total"
            ],
            13500,
        )

    def test_cancelled_and_invalid_purchases(self):
        po = self.purchase_data()
        invalid = po["lines"] + [dict(po["lines"][0], product_id=999)]
        self.assertEqual(
            self.client.post(
                "/api/purchases", json=dict(po, lines=invalid)
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(
                "/api/purchases", json=dict(po, lines=po["lines"] * 2)
            ).status_code,
            422,
        )
        self.assertFalse(
            self.client.get("/api/procurement?warehouse_id=1").json()["orders"]
        )
        oid = self.client.post("/api/purchases", json=po).json()["id"]
        path = f"/api/purchases/{oid}/"
        self.assertEqual(self.client.put(path + "cancelled").status_code, 200)
        self.assertEqual(self.client.put(path + "received").status_code, 409)
        self.client.put(
            "/api/suppliers/1", json={"name": "İpek Mobilya", "active": False}
        )
        self.assertEqual(
            self.client.post(
                "/api/purchases", json=dict(po, reference=str(uuid4()))
            ).status_code,
            409,
        )
        self.check_stock(5, 0)

    def test_fifo_cross_warehouse_and_missing_cost(self):
        po = self.purchase_data()
        oid = self.client.post("/api/purchases", json=po).json()["id"]
        self.client.put(f"/api/purchases/{oid}/received")
        transfer = dict(self.transfer_data(), quantity=8)
        self.assertEqual(
            self.client.post("/api/transfers", json=transfer).status_code, 200
        )
        order = {
            "reference": str(uuid4()),
            "customer": "A",
            "warehouse_id": 2,
            "lines": [{"product_id": self.pid, "quantity": 6}],
        }
        sale = self.client.post("/api/orders", json=order).json()["id"]
        self.assertEqual(self.profit(2)["revenue"], 0)
        self.client.put(f"/api/orders/{sale}/shipped")
        self.assertIsNone(self.profit(2)["profit"])
        self.assertEqual(self.profit(2)["missing"], 5)
        self.assertEqual(
            self.client.put(
                "/api/receipt-costs/1", json={"unit_cost": 1000}
            ).status_code,
            200,
        )
        self.assertEqual(
            self.client.put(
                "/api/receipt-costs/1", json={"unit_cost": 900}
            ).status_code,
            409,
        )
        t = self.profit(2)
        self.assertEqual(
            (t["revenue"], t["known_cost"], t["profit"], t["stock_cost"]),
            (15594, 6800, 8794, 3600),
        )
        self.assertEqual(self.profit()["stock_cost"], 1800)
        self.assertEqual(self.profit()["revenue"], 0)

    def test_profit_shipment_period_and_loss(self):
        self.client.put("/api/receipt-costs/1", json={"unit_cost": 3000})
        oid = self.order(2).json()["id"]
        self.client.put(f"/api/orders/{oid}/shipped")
        with app.transaction(True) as db:
            db.execute("UPDATE orders SET created='2026-01-01T12:00:00+03:00'")
            db.execute(
                "UPDATE movements SET created='2026-02-01T00:00:00+03:00' WHERE order_id IS NOT NULL"
            )
            db.execute("UPDATE products SET price=4000")
        api = "/api/profit?warehouse_id=1&start="
        self.assertEqual(
            self.client.get(api + "2026-01-01&end=2026-01-31").json()["total"]["sold"],
            0,
        )
        t = self.client.get(api + "2026-02-01&end=2026-02-01").json()["total"]
        self.assertEqual(t["profit"], -802)
        self.assertLess(t["margin"], 0)

    def test_procurement_permissions(self):
        po = self.purchase_data()
        for role in ("viewer", "sales", "warehouse"):
            c, _, _ = self.add_role(role)
            for response in (
                c.post("/api/purchases", json=po),
                c.put("/api/purchases/1/received"),
                c.get("/api/procurement?warehouse_id=1"),
                c.get("/api/profit?warehouse_id=1&start=2026-01-01&end=2026-01-31"),
                c.put("/api/receipt-costs/1", json={"unit_cost": 1}),
                c.post("/api/suppliers", json={"name": "Firma"}),
            ):
                self.assertEqual(response.status_code, 403)

    def test_concurrent_purchase_receipt(self):
        po = self.purchase_data()
        oid = self.client.post("/api/purchases", json=po).json()["id"]
        start = Barrier(4)

        def receive(_):
            start.wait(timeout=10)
            return self.client.put(f"/api/purchases/{oid}/received").status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            self.assertEqual(list(pool.map(receive, range(4))), [200] * 4)
        self.check_stock(9, 0)
        self.assertEqual(len(self.overview()["movements"]), 2)

    def test_scan_and_label_permissions(self):
        url = f"/api/products/{self.pid}"
        for role in ("viewer", "sales", "warehouse"):
            client, _, _ = self.add_role(role)
            self.assertEqual(client.get("/api/scan?code=lamp-1").json()["id"], self.pid)
            self.assertEqual(client.get(url + "/label/qr").status_code, 200)
            self.assertEqual(
                client.put(url + "/barcode", json={"code": "00123456"}).status_code,
                200 if role == "warehouse" else 403,
            )
        for kind, magic in [
            ("pdf", b"%PDF"),
            ("qr", b"\x89PNG"),
            ("barcode", b"\x89PNG"),
        ]:
            r = self.client.get(url + "/label/" + kind)
            self.assertTrue(r.content.startswith(magic))
            self.assertIn("LAMP-1", r.headers["content-disposition"])
        self.client.cookies.clear()
        self.assertEqual(self.client.get(url + "/label/pdf").status_code, 401)
        self.assertEqual(self.client.get("/api/scan?code=LAMP-1").status_code, 401)

    def test_barcode_uniqueness_and_replacement(self):
        second = dict(self.item, sku="TEST-2", barcode="00123456")
        pid = self.client.post("/api/products", json=second).json()["id"]
        self.assertEqual(self.client.get("/api/scan?code=00123456").json()["id"], pid)
        self.assertEqual(self.client.get("/api/scan?code=123456").status_code, 404)
        for item in [
            dict(self.item, sku="00123456"),
            dict(second, sku="TEST-3"),
            dict(second, sku="TEST-4", barcode="lamp-1"),
        ]:
            self.assertEqual(
                self.client.post("/api/products", json=item).status_code, 409
            )
        self.assertEqual(len(self.overview()["products"]), 2)
        url = f"/api/products/{self.pid}/barcode"
        self.assertEqual(self.client.put(url, json={"code": "TEST-2"}).status_code, 409)
        self.assertEqual(
            self.client.put(url, json={"code": "00123456"}).status_code, 409
        )
        self.assertEqual(self.client.put(url, json={"code": "Box-01"}).status_code, 200)
        self.assertEqual(
            self.client.get("/api/scan?code=box-01").json()["id"], self.pid
        )
        self.assertEqual(self.client.put(url, json={"code": ""}).status_code, 200)
        self.assertEqual(self.client.get("/api/scan?code=BOX-01").status_code, 404)
        self.assertEqual(
            self.client.get("/api/scan?code=LAMP-1").json()["id"], self.pid
        )
        self.assertEqual(
            self.client.get("/api/scan?code=https://example.com").status_code, 422
        )

    def test_scanning_uses_active_warehouse_and_never_mutates(self):
        self.client.post("/api/transfers", json=self.transfer_data())
        self.order(1)
        before = self.overview()
        for wid, expected in [(1, 1), (2, 3)]:
            row = self.client.get(f"/api/scan?warehouse_id={wid}&code=LAMP-1").json()
            self.assertEqual(row["available"], expected)
        self.assertEqual(
            self.client.get("/api/scan?warehouse_id=999&code=LAMP-1").status_code, 404
        )
        self.assertEqual(self.overview(), before)

    def customer_card(self, name="Demo"):
        r = self.client.post("/api/customers", json={"name": name, "address": "Ankara"})
        self.assertEqual(r.status_code, 201)
        return r.json()["id"]

    def test_account_statement_and_entry_retries(self):
        cid = self.customer_card()
        path = f"/api/customers/{cid}"
        for kind, amount in [("debit", 3400), ("credit", 400), ("payment", 3200)]:
            payload = {
                "kind": kind,
                "amount": amount,
                "note": "Kayıt",
                "reference": str(uuid4()),
            }
            first = self.client.post(path + "/entries", json=payload)
            self.assertEqual(first.status_code, 200)
            self.assertEqual(
                self.client.post(path + "/entries", json=payload).json(), first.json()
            )
            self.assertEqual(
                self.client.post(
                    path + "/entries", json=dict(payload, amount=500)
                ).status_code,
                409,
            )
        statement = self.client.get(path + "/ledger").json()
        self.assertEqual(
            [r["balance"] for r in statement["entries"]], [-200, 3000, 3400]
        )
        self.assertEqual(self.client.get("/api/customers").json()[0]["balance"], -200)
        for bad in [
            {"amount": 0},
            {"amount": -5},
            {"kind": "invoice"},
            {"amount": 2.1},
        ]:
            self.assertEqual(
                self.client.post(
                    path + "/entries", json={**payload, **bad}
                ).status_code,
                422,
            )
        self.check_stock(5, 0)

    def test_concurrent_legacy_invoice(self):
        cid = self.customer_card()
        oid = self.order(2).json()["id"]
        path = f"/api/orders/{oid}/invoice"
        payload = {"customer_id": cid}
        self.assertEqual(self.client.post(path, json=payload).status_code, 409)
        self.client.put(f"/api/orders/{oid}/shipped")
        before = self.overview()["movements"]
        start = Barrier(5)

        def issue(_):
            start.wait(timeout=10)
            return self.client.post(path, json=payload).json()["id"]

        with ThreadPoolExecutor(max_workers=5) as pool:
            ids = list(pool.map(issue, range(5)))
        self.assertEqual(len(set(ids)), 1)
        statement = self.client.get(f"/api/customers/{cid}/ledger").json()
        self.assertEqual((len(statement["entries"]), statement["balance"]), (1, 5198))
        other = self.customer_card()
        self.assertEqual(
            self.client.post(path, json={"customer_id": other}).status_code, 409
        )
        self.assertEqual(self.overview()["movements"], before)
        self.assertEqual(self.overview()["orders"][0]["invoice_id"], ids[0])

    def test_invoice_snapshot_and_same_name_customers(self):
        import json

        first = self.customer_card()
        other = self.customer_card()
        order = {
            "customer": "Demo",
            "customer_id": first,
            "reference": str(uuid4()),
            "lines": [{"product_id": self.pid, "quantity": 1}],
        }
        oid = self.client.post("/api/orders", json=order).json()["id"]
        self.assertEqual(
            self.client.post(
                "/api/orders", json=dict(order, customer_id=other)
            ).status_code,
            409,
        )
        self.client.put(f"/api/orders/{oid}/shipped")
        url = f"/api/orders/{oid}/invoice"
        self.assertEqual(
            self.client.post(url, json={"customer_id": other}).status_code, 409
        )
        with app.transaction(True) as db:
            db.execute("UPDATE products SET price=9900")
        iid = self.client.post(url, json={"customer_id": first}).json()["id"]
        self.client.put(
            f"/api/customers/{first}", json={"name": "Yeni isim", "active": False}
        )
        with app.transaction(True) as db:
            db.execute("UPDATE products SET name='Sonraki'")
            row = db.execute(
                "SELECT amount,snapshot FROM customer_entries WHERE id=?", (iid,)
            ).fetchone()
        details = json.loads(row["snapshot"])
        self.assertEqual(
            (details["customer"]["name"], details["lines"][0]["name"], row["amount"]),
            ("Demo", "Lamba", 2599),
        )
        self.assertEqual(
            self.client.get(f"/api/customers/{other}/ledger").json()["balance"], 0
        )
        self.assertTrue(
            self.client.get(f"/api/invoices/{iid}/pdf").content.startswith(b"%PDF")
        )
        self.assertEqual(
            self.client.post(
                "/api/orders", json=dict(order, reference=str(uuid4()))
            ).status_code,
            409,
        )

    def test_billing_permissions(self):
        cid = self.customer_card()
        oid = self.order(1).json()["id"]
        self.client.put(f"/api/orders/{oid}/shipped")
        sale, _, _ = self.add_role("sales")
        url = f"/api/orders/{oid}/invoice"
        iid = sale.post(url, json={"customer_id": cid}).json()["id"]
        for role in ("viewer", "warehouse", "sales"):
            client = sale if role == "sales" else self.add_role(role)[0]
            expected = 200 if role == "sales" else 403
            for route in [
                "/api/customers",
                f"/api/customers/{cid}/ledger",
                f"/api/invoices/{iid}/pdf",
            ]:
                self.assertEqual(client.get(route).status_code, expected)
            self.assertEqual(
                client.post(url, json={"customer_id": cid}).status_code, expected
            )
            payload = {
                "kind": "payment",
                "amount": 100,
                "reference": str(uuid4()),
                "note": "Demo",
            }
            self.assertEqual(
                client.post(f"/api/customers/{cid}/entries", json=payload).status_code,
                403,
            )
            if role != "sales":
                self.assertFalse(client.get("/api/overview").json()["customers"])
        self.client.cookies.clear()
        self.assertEqual(self.client.get(f"/api/invoices/{iid}/pdf").status_code, 401)

    def test_cancelled_order_cannot_be_invoiced(self):
        cid = self.customer_card()
        oid = self.order(1).json()["id"]
        self.client.put(f"/api/orders/{oid}/cancelled")
        self.assertEqual(
            self.client.post(
                f"/api/orders/{oid}/invoice", json={"customer_id": cid}
            ).status_code,
            409,
        )
        self.assertEqual(
            self.client.get(f"/api/customers/{cid}/ledger").json()["entries"], []
        )
