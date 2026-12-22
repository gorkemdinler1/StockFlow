"""Run a separate, persistent sample shop without touching the regular database."""

import os
from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

import uvicorn

os.environ["STOCKFLOW_DEMO"] = "1"
os.environ["STOCKFLOW_DB"] = str(Path(__file__).resolve().parent / "data" / "demo.db")
import app

ITEMS = [
    ("AYD-101", "Lina masa lambası", "Aydınlatma", 1290, 12, 6),
    ("MOB-208", "Vera çalışma sandalyesi", "Mobilya", 3850, 8, 21),
    ("AKS-103", "Meşe monitör standı", "Aksesuar", 945, 10, 3),
    ("MOB-204", "Atlas çalışma masası", "Mobilya", 5900, 6, 14),
    ("AKS-118", "Keçe masa matı", "Aksesuar", 620, 15, 12),
    ("AYD-102", "Nova lambader", "Aydınlatma", 2390, 8, 0),
    ("DZN-302", "Modüler dosyalık", "Düzenleme", 395, 20, 58),
    ("DZN-309", "Kalemlik seti", "Düzenleme", 280, 16, 48),
    ("MOB-215", "Ada yan sehpa", "Mobilya", 2240, 5, 19),
    ("AKS-120", "Deri evrak sümeni", "Aksesuar", 960, 10, 37),
    ("AYD-110", "Sera duvar apliği", "Aydınlatma", 1700, 8, 23),
    ("DZN-321", "Metal kitap desteği", "Düzenleme", 470, 12, 52),
]
BUYERS = [
    "Pera Mimarlık",
    "Mavi Ajans",
    "Kuzey Tasarım",
    "Ardıç Ofis",
    "Mira Studio",
    "Ada Danışmanlık",
    "Eksen Yazılım",
    "Limon Atölye",
    "Vadi Medya",
    "Duru Mobilya",
]


def seed():
    app.initialize()
    with app.transaction(True) as db:
        if db.execute("SELECT count(*) FROM products").fetchone()[0]:
            return
        today = datetime.now(app.TR)
        plan = []
        for day, count in enumerate([3, 5, 4, 8, 6, 10, 7]):
            for i in range(count):
                n = len(plan)
                date = today - timedelta(days=6 - day, minutes=(count - 1 - i) * 3)
                target = (
                    "open"
                    if n in (29, 31, 36, 38, 41, 42)
                    else "cancelled"
                    if n in (5, 19, 39)
                    else "shipped"
                )
                plan.append(
                    (
                        date.isoformat(timespec="seconds"),
                        target,
                        n % len(ITEMS),
                        1 + n % 4,
                    )
                )
        ids = []
        for i, (sku, name, category, price, minimum, remaining) in enumerate(ITEMS):
            units = remaining + sum(
                q for _, state, idx, q in plan if idx == i and state != "cancelled"
            )
            item = app.Product(
                sku=sku,
                name=name,
                category=category,
                price=price * 100,
                stock=units,
                minimum=minimum,
            )
            ids.append(
                app.add_product(
                    db, item, (today - timedelta(days=9)).isoformat(timespec="seconds")
                )
            )
            # Fictional opening costs only for newly seeded demonstration stock.
            db.execute(
                """INSERT INTO receipt_costs(movement_id,unit_cost,recorded)
                SELECT id,?,created FROM movements WHERE product_id=? AND delta>0""",
                (price * (55 + (i % 5) * 6), ids[-1]),
            )
        for n, (date, target, index, quantity) in enumerate(plan):
            order = app.Order(
                reference=uuid4(),
                customer=BUYERS[n % len(BUYERS)],
                lines=[app.Line(product_id=ids[index], quantity=quantity)],
            )
            oid = app.reserve(db, order, date)
            if target != "open":
                app.transition(db, oid, target, date)


if __name__ == "__main__":
    seed()
    uvicorn.run(app.app, host="127.0.0.1", port=8000)
