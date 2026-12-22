"""Procurement and FIFO cost attribution from the append-only stock ledger."""

import sqlite3
from collections import defaultdict, deque
from datetime import date
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

import accounts

Id = Annotated[int, Field(gt=0, le=2**31)]
Amount = Annotated[int, Field(strict=True, gt=0, le=100_000_000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Supplier(Input):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)
    ]
    contact: str = Field(default="", max_length=120)
    active: bool = Field(default=True, strict=True)


class PurchaseLine(Input):
    product_id: Id = Field(strict=True)
    quantity: int = Field(strict=True, gt=0, le=1_000_000)
    unit_cost: Amount


class Purchase(Input):
    reference: UUID
    supplier_id: Id = Field(strict=True)
    warehouse_id: Id = Field(strict=True)
    lines: list[PurchaseLine] = Field(min_length=1, max_length=50)


class Cost(Input):
    unit_cost: int = Field(strict=True, ge=0, le=100_000_000)


def check_site(db, wid):
    if not db.execute("SELECT 1 FROM warehouses WHERE id=?", (wid,)).fetchone():
        raise HTTPException(404, "Depo bulunamadı.")


def purchases(db, wid):
    orders = {
        r["id"]: dict(r, lines=[], total=0)
        for r in db.execute(
            """
        SELECT p.id,p.supplier_id,p.status,p.created,p.closed,s.name AS supplier,
        u.username AS creator,c.username AS closer
        FROM purchases p JOIN suppliers s ON p.supplier_id=s.id
        JOIN users u ON p.actor=u.id LEFT JOIN users c ON p.closed_by=c.id
        WHERE p.warehouse_id=? ORDER BY p.id DESC""",
            (wid,),
        )
    }
    for r in db.execute(
        """SELECT l.*,i.name,i.sku FROM purchase_lines l
        JOIN products i ON i.id=l.product_id JOIN purchases p ON p.id=l.purchase_id
        WHERE p.warehouse_id=? ORDER BY l.product_id""",
        (wid,),
    ):
        order = orders[r["purchase_id"]]
        order["lines"].append(dict(r))
        order["total"] += r["unit_cost"] * r["quantity"]
    return list(orders.values())


def place(db, item, actor, stamp):
    check_site(db, item.warehouse_id)
    lines = {l.product_id: (l.quantity, l.unit_cost) for l in item.lines}
    if len(lines) != len(item.lines):
        raise HTTPException(422, "Her ürün tek satırda olmalı.")
    ref = str(item.reference)
    old = db.execute("SELECT * FROM purchases WHERE reference=?", (ref,)).fetchone()
    if old:
        previous = {
            pid: (qty, cost)
            for pid, qty, cost in db.execute(
                "SELECT product_id,quantity,unit_cost FROM purchase_lines WHERE purchase_id=?",
                (old["id"],),
            )
        }
        if (old["warehouse_id"], old["supplier_id"], old["actor"], previous) != (
            item.warehouse_id,
            item.supplier_id,
            actor,
            lines,
        ):
            raise HTTPException(
                409, "Satın alma referansı başka bir işlemde kullanıldı."
            )
        return old["id"]
    if not db.execute(
        "SELECT 1 FROM suppliers WHERE id=? AND active=1", (item.supplier_id,)
    ).fetchone():
        raise HTTPException(409, "Aktif bir tedarikçi seçin.")
    oid = db.execute(
        """INSERT INTO purchases(reference,supplier_id,warehouse_id,actor,created,status)
        VALUES(?,?,?,?,?,'open')""",
        (ref, item.supplier_id, item.warehouse_id, actor, stamp),
    ).lastrowid
    for pid, (qty, cost) in lines.items():
        if not db.execute("SELECT 1 FROM products WHERE id=?", (pid,)).fetchone():
            raise HTTPException(404, "Ürün bulunamadı.")
        db.execute("INSERT INTO purchase_lines VALUES(?,?,?,?)", (oid, pid, qty, cost))
    return oid


def close(db, oid, target, actor, stamp):
    po = db.execute("SELECT * FROM purchases WHERE id=?", (oid,)).fetchone()
    if not po:
        raise HTTPException(404, "Satın alma bulunamadı.")
    if po["status"] == target:
        return
    if po["status"] != "open":
        raise HTTPException(409, "Kapanmış sipariş değiştirilemez.")
    if target == "received":
        for line in db.execute(
            "SELECT * FROM purchase_lines WHERE purchase_id=?", (oid,)
        ):
            mid = db.execute(
                """INSERT INTO movements(warehouse_id,product_id,delta,created,note)
                VALUES(?,?,?,?,?)""",
                (
                    po["warehouse_id"],
                    line["product_id"],
                    line["quantity"],
                    stamp,
                    f"Satın alma · SA-{oid:04}",
                ),
            ).lastrowid
            db.execute(
                "INSERT INTO receipt_costs VALUES(?,?,?,?,?)",
                (mid, line["unit_cost"], oid, actor, stamp),
            )
    db.execute(
        "UPDATE purchases SET status=?,closed=?,closed_by=? WHERE id=?",
        (target, stamp, actor, oid),
    )


def take(lots, quantity):
    while quantity:
        units, cost, origin = lots.popleft()
        used = min(units, quantity)
        if units > used:
            lots.appendleft((units - used, cost, origin))
        yield used, cost, origin
        quantity -= used


def analyze(db, wid, start, end):
    # Replay all warehouses before filtering sales. Transfers carry original costs
    # and join the end of the destination's queue at receipt time.
    stock = defaultdict(deque)
    transit = {}
    sales = defaultdict(
        lambda: {"sold": 0, "revenue": 0, "known_cost": 0, "missing": 0}
    )
    missing = set()
    incoming = {}
    for r in db.execute("""SELECT m.*,c.unit_cost,c.purchase_id,l.price
        FROM movements m LEFT JOIN receipt_costs c ON c.movement_id=m.id
        LEFT JOIN lines l ON l.order_id=m.order_id AND l.product_id=m.product_id ORDER BY m.id"""):
        warehouse, pid, delta, tid = (
            r["warehouse_id"],
            r["product_id"],
            r["delta"],
            r["transfer_id"],
        )
        lots = stock[warehouse, pid]
        if delta > 0:
            if tid:
                lots.extend(transit.pop(tid))
            else:
                lots.append((delta, r["unit_cost"], r["id"]))
                incoming[r["id"]] = r
                if warehouse == wid and r["unit_cost"] is None:
                    missing.add(r["id"])
            continue
        consumed = list(take(lots, -delta))
        if tid:
            transit[tid] = consumed
        elif warehouse == wid and start <= r["created"][:10] <= end:
            line = sales[pid]
            line["sold"] -= delta
            line["revenue"] -= delta * r["price"]
            for units, cost, origin in consumed:
                if cost is None:
                    line["missing"] += units
                    missing.add(origin)
                else:
                    line["known_cost"] += units * cost
    products = {
        p["id"]: dict(p) for p in db.execute("SELECT id,name,sku FROM products")
    }
    items = []
    for pid, product in products.items():
        line = sales[pid]
        line.update(product, stock=0, stock_cost=0, unpriced=0)
        for units, cost, origin in stock[wid, pid]:
            line["stock"] += units
            if cost is None:
                line["unpriced"] += units
                missing.add(origin)
            else:
                line["stock_cost"] += units * cost
        if line["sold"] or line["stock"]:
            items.append(line)
    total = {
        key: sum(row[key] for row in items)
        for key in (
            "sold",
            "revenue",
            "known_cost",
            "missing",
            "stock",
            "stock_cost",
            "unpriced",
        )
    }
    for row in [*items, total]:
        row["profit"] = None if row["missing"] else row["revenue"] - row["known_cost"]
        row["margin"] = (
            None
            if not row["revenue"] or row["missing"]
            else round(100 * row["profit"] / row["revenue"], 2)
        )
    names = dict(db.execute("SELECT id,name FROM warehouses"))
    receipts = [
        dict(
            r,
            warehouse=names[r["warehouse_id"]],
            name=products[r["product_id"]]["name"],
            sku=products[r["product_id"]]["sku"],
        )
        for mid, r in reversed(incoming.items())
        if mid in missing or r["warehouse_id"] == wid
    ]
    return {"items": items, "total": total, "receipts": receipts}


def install(app, transaction, now):
    def authorize(db, request):
        return accounts.identity(db, request, "finance")["id"]

    @app.get("/api/procurement")
    def overview(request: Request, warehouse_id: Id):
        with transaction() as db:
            authorize(db, request)
            check_site(db, warehouse_id)
            return {
                "suppliers": [
                    dict(r)
                    for r in db.execute(
                        "SELECT id,name,contact,active FROM suppliers ORDER BY name"
                    )
                ],
                "orders": purchases(db, warehouse_id),
            }

    def save(request, item, sid=None):
        with transaction(True) as db:
            authorize(db, request)
            name = " ".join(item.name.split())
            values = (
                name,
                name.replace("İ", "i").casefold(),
                item.contact.strip(),
                item.active,
            )
            try:
                if sid is None:
                    sid = db.execute(
                        "INSERT INTO suppliers(name,name_key,contact,active) VALUES(?,?,?,?)",
                        values,
                    ).lastrowid
                elif not db.execute(
                    "UPDATE suppliers SET name=?,name_key=?,contact=?,active=? WHERE id=?",
                    (*values, sid),
                ).rowcount:
                    raise HTTPException(404, "Tedarikçi bulunamadı.")
            except sqlite3.IntegrityError as exc:
                raise HTTPException(409, "Tedarikçi adı zaten kayıtlı.") from exc
            return {"id": sid}

    @app.post("/api/suppliers", status_code=201)
    def create_supplier(request: Request, item: Supplier):
        return save(request, item)

    @app.put("/api/suppliers/{sid}")
    def update_supplier(request: Request, sid: Id, item: Supplier):
        return save(request, item, sid)

    @app.post("/api/purchases")
    def order(request: Request, item: Purchase):
        with transaction(True) as db:
            return {"id": place(db, item, authorize(db, request), now())}

    @app.put("/api/purchases/{oid}/{target}")
    def finish(request: Request, oid: Id, target: Literal["received", "cancelled"]):
        with transaction(True) as db:
            close(db, oid, target, authorize(db, request), now())
            return {"id": oid, "status": target}

    @app.put("/api/receipt-costs/{mid}")
    def assign_cost(request: Request, mid: Id, item: Cost):
        with transaction(True) as db:
            actor = authorize(db, request)
            if not db.execute(
                "SELECT 1 FROM movements WHERE id=? AND delta>0 AND transfer_id IS NULL",
                (mid,),
            ).fetchone():
                raise HTTPException(404, "Doğrudan stok girişi bulunamadı.")
            old = db.execute(
                "SELECT unit_cost FROM receipt_costs WHERE movement_id=?", (mid,)
            ).fetchone()
            if old and old[0] != item.unit_cost:
                raise HTTPException(409, "Bu girişin maliyeti zaten kayıtlı.")
            if not old:
                db.execute(
                    "INSERT INTO receipt_costs VALUES(?,?,NULL,?,?)",
                    (mid, item.unit_cost, actor, now()),
                )
            return {"id": mid}

    @app.get("/api/profit")
    def profit(request: Request, warehouse_id: Id, start: date, end: date):
        with transaction() as db:
            authorize(db, request)
            check_site(db, warehouse_id)
            if start > end:
                raise HTTPException(422, "Tarih aralığını kontrol edin.")
            return analyze(db, warehouse_id, start.isoformat(), end.isoformat())
