import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier
from uuid import uuid4

from fastapi.testclient import TestClient

import app


class StockFlowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        old = app.DATABASE
        self.addCleanup(setattr, app, "DATABASE", old)
        app.DATABASE = Path(tmp.name) / "test.db"
        self.client = self.enterContext(TestClient(app.app))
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
