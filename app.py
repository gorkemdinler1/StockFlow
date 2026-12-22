"""StockFlow: a local order desk with transactionally reserved inventory."""

import os
import sqlite3
from contextlib import asynccontextmanager, contextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

import accounts
import billing
import labels
import procurement
import reports

ROOT = Path(__file__).resolve().parent
DATABASE = Path(os.getenv("STOCKFLOW_DB", ROOT / "data" / "stock.db"))
TR = timezone(timedelta(hours=3))


def now():
    return datetime.now(TR).isoformat(timespec="seconds")


@contextmanager
def transaction(write=False):
    db = sqlite3.connect(DATABASE, timeout=10, isolation_level=None)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        # Acquire the writer slot before reading availability to prevent overselling.
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db
        db.commit()
    finally:
        if db.in_transaction:
            db.rollback()
        db.close()


def initialize():
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DATABASE)
    try:
        db.execute("PRAGMA journal_mode=WAL")
        # Serialize upgrades and keep the legacy rows in the original warehouse.
        tables, views = (
            (ROOT / "schema.sql")
            .read_text(encoding="utf-8")
            .split("-- Warehouse indexes and views")
        )
        db.execute("PRAGMA foreign_keys=OFF")
        db.executescript("BEGIN IMMEDIATE;\n" + tables)
        for table in ("orders", "movements"):
            cols = {r[1] for r in db.execute(f"PRAGMA table_info({table})")}
            if "warehouse_id" not in cols:
                db.execute(
                    f"ALTER TABLE {table} ADD COLUMN warehouse_id INTEGER NOT NULL DEFAULT 1 REFERENCES warehouses(id)"
                )
            if table == "movements" and "transfer_id" not in cols:
                db.execute(
                    "ALTER TABLE movements ADD COLUMN transfer_id INTEGER REFERENCES transfers(id)"
                )
        # executescript would implicitly commit the migration before replacing the view.
        for statement in views.split(";"):
            if statement.strip():
                db.execute(statement)
        if db.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Invalid warehouse references")
        db.commit()
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_):
    initialize()
    yield


app = FastAPI(title="StockFlow", version="2.3.0", lifespan=lifespan)
accounts.install(app, transaction)
procurement.install(app, transaction, now)
labels.install(app, transaction)
billing.install(app, transaction, now)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(ROOT / "static/index.html")


Text = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)
]
Quantity = Annotated[int, Field(strict=True, ge=1, le=1_000_000)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


SiteId = Annotated[int, Field(gt=0, le=2**31)]


class LocalInput(Input):
    warehouse_id: SiteId = Field(default=1, strict=True)


class Product(LocalInput):
    barcode: str = Field(default="", max_length=48)
    sku: Annotated[
        str,
        StringConstraints(
            strip_whitespace=True, to_upper=True, pattern=r"^[A-Za-z0-9_-]{2,24}$"
        ),
    ]
    name: Text
    category: Text
    price: int = Field(
        gt=0, le=100_000_000, strict=True, description="Unit price in kuruş"
    )
    minimum: int = Field(ge=0, le=1_000_000, strict=True)
    stock: int = Field(ge=0, le=1_000_000, strict=True)


class Receipt(LocalInput):
    quantity: Quantity
    note: Text


class Line(Input):
    product_id: int = Field(gt=0, le=2**31, strict=True)
    quantity: Quantity


class Order(LocalInput):
    reference: UUID
    customer_id: SiteId | None = None
    customer: Text
    lines: list[Line] = Field(min_length=1, max_length=50)


def rows(db, sql, args=()):
    return [dict(row) for row in db.execute(sql, args)]


def site(db, wid):
    row = db.execute("SELECT name FROM warehouses WHERE id=?", (wid,)).fetchone()
    if not row:
        raise HTTPException(404, "Depo bulunamadı.")
    return row[0]


def require(db, product_id, wid):
    if not 0 < product_id <= 2**63 - 1:
        raise HTTPException(404, "Ürün bulunamadı.")
    product = db.execute(
        "SELECT * FROM inventory WHERE id=? AND warehouse_id=?", (product_id, wid)
    ).fetchone()
    if not product:
        raise HTTPException(404, "Ürün bulunamadı.")
    return product


def movement(db, product_id, delta, note, date, wid, order_id=None, transfer_id=None):
    db.execute(
        "INSERT INTO movements(product_id,delta,note,created,warehouse_id,order_id,transfer_id) VALUES(?,?,?,?,?,?,?)",
        (product_id, delta, note, date, wid, order_id, transfer_id),
    )


def add_product(db, item, date):
    site(db, item.warehouse_id)
    if db.execute(
        "SELECT 1 FROM product_barcodes WHERE code=?", (item.sku,)
    ).fetchone():
        raise HTTPException(409, "Ürün kodu bir ambalaj barkoduna ait.")
    try:
        pid = db.execute(
            "INSERT INTO products(sku,name,category,price,minimum) VALUES(?,?,?,?,?)",
            (item.sku, item.name, item.category, item.price, item.minimum),
        ).lastrowid
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Bu ürün kodu zaten kayıtlı.") from exc
    if item.barcode:
        labels.assign(db, pid, item.barcode)
    if item.stock:
        movement(db, pid, item.stock, "Açılış stoğu", date, item.warehouse_id)
    return pid


@app.post("/api/products", status_code=201)
def create_product(request: Request, item: Product):
    with transaction(True) as db:
        accounts.identity(db, request, "product")
        return {"id": add_product(db, item, now())}


@app.post("/api/products/{product_id}/receipts", status_code=201)
def receive(request: Request, product_id: int, item: Receipt):
    with transaction(True) as db:
        accounts.identity(db, request, "receive")
        require(db, product_id, item.warehouse_id)
        movement(db, product_id, item.quantity, item.note, now(), item.warehouse_id)
        return dict(require(db, product_id, item.warehouse_id))


def reserve(db, order, date):
    site(db, order.warehouse_id)
    request = {line.product_id: line.quantity for line in order.lines}
    if len(request) != len(order.lines):
        raise HTTPException(422, "Aynı ürünü iki satırda seçemezsiniz.")
    reference = str(order.reference)
    old = db.execute("SELECT * FROM orders WHERE reference=?", (reference,)).fetchone()
    if old:
        previous = dict(
            db.execute(
                "SELECT product_id,quantity FROM lines WHERE order_id=?", (old["id"],)
            )
        )
        link = db.execute(
            "SELECT customer_id FROM order_customers WHERE order_id=?", (old["id"],)
        ).fetchone()
        if (
            (link[0] if link else None) != order.customer_id
            or old["warehouse_id"] != order.warehouse_id
            or old["customer"] != order.customer
            or request != previous
        ):
            raise HTTPException(409, "Sipariş referansı başka bir işlemde kullanıldı.")
        return old["id"]
    oid = db.execute(
        "INSERT INTO orders(reference,customer,created,status,warehouse_id) VALUES(?,?,?,'open',?)",
        (reference, order.customer, date, order.warehouse_id),
    ).lastrowid
    if order.customer_id is not None:
        buyer = billing.customer(db, order.customer_id)
        if not buyer["active"] or buyer["name"] != order.customer:
            raise HTTPException(
                409, "Müşteri kartı değişmiş veya pasif. Lütfen yenileyin."
            )
        db.execute("INSERT INTO order_customers VALUES(?,?)", (oid, order.customer_id))
    for pid, qty in request.items():
        product = require(db, pid, order.warehouse_id)
        if product["available"] < qty:
            raise HTTPException(
                409,
                f"{product['name']} için kullanılabilir stok {product['available']} adet.",
            )
        db.execute(
            "INSERT INTO lines VALUES(?,?,?,?)", (oid, pid, qty, product["price"])
        )
    return oid


@app.post("/api/orders")
def create_order(request: Request, order: Order):
    with transaction(True) as db:
        accounts.identity(db, request, "order")
        return {"id": reserve(db, order, now())}


def transition(db, oid, target, date):
    order = db.execute(
        "SELECT status,warehouse_id FROM orders WHERE id=?", (oid,)
    ).fetchone()
    if not order:
        raise HTTPException(404, "Sipariş bulunamadı.")
    if order["status"] == target:
        return
    if order["status"] != "open":
        raise HTTPException(409, "Kapanan siparişin durumu değiştirilemez.")
    if target == "shipped":
        for line in db.execute("SELECT * FROM lines WHERE order_id=?", (oid,)):
            movement(
                db,
                line["product_id"],
                -line["quantity"],
                "Sevkiyat",
                date,
                order["warehouse_id"],
                oid,
            )
    db.execute("UPDATE orders SET status=? WHERE id=?", (target, oid))


@app.put("/api/orders/{order_id}/{target}")
def close_order(
    request: Request, order_id: int, target: Literal["shipped", "cancelled"]
):
    if not 0 < order_id <= 2**63 - 1:
        raise HTTPException(404, "Sipariş bulunamadı.")
    with transaction(True) as db:
        accounts.identity(db, request, target)
        transition(db, order_id, target, now())
        return {"id": order_id, "status": target}


@app.get("/api/overview")
def overview(
    request: Request,
    warehouse_id: SiteId = 1,
):
    with transaction() as db:
        actor = accounts.identity(db, request, None)
        site(db, warehouse_id)
        orders = rows(
            db,
            "SELECT id,customer,created,status,warehouse_id FROM orders WHERE warehouse_id=? ORDER BY created DESC,id DESC",
            (warehouse_id,),
        )
        buyers = []
        if "billing" in actor["permissions"]:
            buyers = rows(db, "SELECT id,name,active FROM customers ORDER BY name,id")
            links = {
                r["id"]: r
                for r in db.execute(
                    """SELECT o.id,coalesce(k.customer_id,e.customer_id) AS customer_id,e.id AS invoice_id
                FROM orders o LEFT JOIN order_customers k ON k.order_id=o.id
                LEFT JOIN customer_entries e ON e.order_id=o.id WHERE o.warehouse_id=?""",
                    (warehouse_id,),
                )
            }
            for o in orders:
                o.update(dict(links[o["id"]]))
        by_id = {o["id"]: o for o in orders}
        for order in orders:
            order.update(lines=[], total=0)
        for line in rows(
            db,
            "SELECT l.*,p.name,p.sku FROM lines l JOIN products p ON p.id=l.product_id JOIN orders o ON o.id=l.order_id WHERE o.warehouse_id=?",
            (warehouse_id,),
        ):
            order = by_id[line["order_id"]]
            order["lines"].append(line)
            order["total"] += line["quantity"] * line["price"]
        return {
            "today": now()[:10],
            "customers": buyers,
            "warehouse_id": warehouse_id,
            "warehouses": locations(db),
            "transfers": history(db, warehouse_id),
            "products": rows(
                db,
                "SELECT i.*,b.code AS barcode FROM inventory i LEFT JOIN product_barcodes b ON b.product_id=i.id WHERE i.warehouse_id=? ORDER BY i.id",
                (warehouse_id,),
            ),
            "orders": orders,
            "movements": rows(
                db,
                """SELECT m.*,p.name,p.sku FROM movements m
                    JOIN products p ON p.id=m.product_id WHERE m.warehouse_id=? ORDER BY m.created DESC,m.id DESC""",
                (warehouse_id,),
            ),
        }


@app.get("/api/reports")
def report(
    request: Request,
    start: date,
    end: date,
    warehouse_id: SiteId = 1,
    format: Literal["json", "xlsx", "pdf"] = "json",
    revision: str | None = None,
):
    with transaction() as db:
        accounts.identity(db, request, None if format == "json" else "export")
        if start > end:
            raise HTTPException(422, "Başlangıç tarihi bitişten sonra olamaz.")
        data = reports.snapshot(db, start, end, warehouse_id, site(db, warehouse_id))
    if format == "json":
        return data
    if revision is not None and revision != data["revision"]:
        raise HTTPException(409, "Veriler değişti. Raporu yenileyin.")
    content, mime = (
        (
            reports.excel(data),
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        if format == "xlsx"
        else (reports.pdf(data), "application/pdf")
    )
    return Response(
        content,
        media_type=mime,
        headers={
            "Content-Disposition": f'attachment; filename="StockFlow_{warehouse_id}_{start}_{end}.{format}"'
        },
    )


class Warehouse(Input):
    name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=2, max_length=36)
    ]


class Transfer(Input):
    reference: UUID
    source: SiteId = Field(strict=True)
    destination: SiteId = Field(strict=True)
    product_id: SiteId = Field(strict=True)
    quantity: Quantity
    note: Text = "Depolar arası transfer"


def locations(db):
    return rows(
        db,
        """SELECT w.id,w.name,coalesce(sum(i.stock),0) AS stock,
        coalesce(sum(i.reserved),0) AS reserved,coalesce(sum(i.available),0) AS available
        FROM warehouses w LEFT JOIN inventory i ON i.warehouse_id=w.id
        GROUP BY w.id ORDER BY w.id""",
    )


def history(db, wid):
    return rows(
        db,
        """SELECT t.id,t.created,t.source,t.destination,t.quantity,t.note,
        a.name AS source_name,b.name AS destination_name,p.name,p.sku,u.username
        FROM transfers t JOIN warehouses a ON t.source=a.id JOIN warehouses b ON t.destination=b.id
        JOIN users u ON t.actor=u.id JOIN products p ON t.product_id=p.id
        WHERE ? IS NULL OR t.source=? OR t.destination=? ORDER BY t.id DESC""",
        (wid, wid, wid),
    )


@app.get("/api/warehouses")
def warehouses(request: Request):
    with transaction() as db:
        accounts.identity(db, request)
        return locations(db)


def save_site(request, item, wid=None):
    with transaction(True) as db:
        accounts.identity(db, request, "manage_sites")
        name = " ".join(item.name.split())
        key = name.replace("İ", "i").casefold()
        try:
            if wid is None:
                wid = db.execute(
                    "INSERT INTO warehouses(name,name_key) VALUES(?,?)", (name, key)
                ).lastrowid
            else:
                site(db, wid)
                db.execute(
                    "UPDATE warehouses SET name=?,name_key=? WHERE id=?",
                    (name, key, wid),
                )
        except sqlite3.IntegrityError as exc:
            raise HTTPException(409, "Bu depo adı zaten kayıtlı.") from exc
        return {"id": wid, "name": name}


@app.post("/api/warehouses", status_code=201)
def create_site(request: Request, item: Warehouse):
    return save_site(request, item)


@app.put("/api/warehouses/{wid}")
def rename_site(request: Request, wid: SiteId, item: Warehouse):
    return save_site(request, item, wid)


@app.get("/api/transfers")
def transfers(request: Request, warehouse_id: SiteId | None = None):
    with transaction() as db:
        accounts.identity(db, request)
        if warehouse_id is not None:
            site(db, warehouse_id)
        return history(db, warehouse_id)


@app.post("/api/transfers")
def transfer(request: Request, item: Transfer):
    with transaction(True) as db:
        actor = accounts.identity(db, request, "transfer")["id"]
        ref = str(item.reference)
        old = db.execute("SELECT * FROM transfers WHERE reference=?", (ref,)).fetchone()
        if old:
            if old["actor"] != actor or any(
                old[k] != v for k, v in item.model_dump(exclude={"reference"}).items()
            ):
                raise HTTPException(
                    409, "Transfer referansı başka bir işlemde kullanıldı."
                )
            return {"id": old["id"]}
        if item.source == item.destination:
            raise HTTPException(422, "Farklı bir hedef depo seçin.")
        source = site(db, item.source)
        destination = site(db, item.destination)
        product = require(db, item.product_id, item.source)
        if product["available"] < item.quantity:
            raise HTTPException(
                409, f"Transfer edilebilir stok {product['available']} adet."
            )
        created = now()
        tid = db.execute(
            """INSERT INTO transfers(reference,source,destination,product_id,quantity,actor,created,note)
            VALUES(?,?,?,?,?,?,?,?)""",
            (
                ref,
                item.source,
                item.destination,
                item.product_id,
                item.quantity,
                actor,
                created,
                item.note,
            ),
        ).lastrowid
        note = f"TR-{tid:04} · {source} > {destination}"
        movement(
            db,
            item.product_id,
            -item.quantity,
            note,
            created,
            item.source,
            transfer_id=tid,
        )
        movement(
            db,
            item.product_id,
            item.quantity,
            note,
            created,
            item.destination,
            transfer_id=tid,
        )
        return {"id": tid}
