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
        db.executescript((ROOT / "schema.sql").read_text(encoding="utf-8"))
    finally:
        db.close()


@asynccontextmanager
async def lifespan(_):
    initialize()
    yield


app = FastAPI(title="StockFlow", version="1.1.0", lifespan=lifespan)
accounts.install(app, transaction)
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


class Product(Input):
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


class Receipt(Input):
    quantity: Quantity
    note: Text


class Line(Input):
    product_id: int = Field(gt=0, le=2**31, strict=True)
    quantity: Quantity


class Order(Input):
    reference: UUID
    customer: Text
    lines: list[Line] = Field(min_length=1, max_length=50)


def rows(db, sql, args=()):
    return [dict(row) for row in db.execute(sql, args)]


def require(db, product_id):
    if not 0 < product_id <= 2**63 - 1:
        raise HTTPException(404, "Ürün bulunamadı.")
    product = db.execute("SELECT * FROM inventory WHERE id=?", (product_id,)).fetchone()
    if not product:
        raise HTTPException(404, "Ürün bulunamadı.")
    return product


def movement(db, product_id, delta, note, date, order_id=None):
    db.execute(
        "INSERT INTO movements(product_id,delta,note,created,order_id) VALUES(?,?,?,?,?)",
        (product_id, delta, note, date, order_id),
    )


def add_product(db, item, date):
    try:
        pid = db.execute(
            "INSERT INTO products(sku,name,category,price,minimum) VALUES(?,?,?,?,?)",
            (item.sku, item.name, item.category, item.price, item.minimum),
        ).lastrowid
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Bu ürün kodu zaten kayıtlı.") from exc
    if item.stock:
        movement(db, pid, item.stock, "Açılış stoğu", date)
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
        require(db, product_id)
        movement(db, product_id, item.quantity, item.note, now())
        return dict(require(db, product_id))


def reserve(db, order, date):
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
        if old["customer"] != order.customer or request != previous:
            raise HTTPException(409, "Sipariş referansı başka bir işlemde kullanıldı.")
        return old["id"]
    oid = db.execute(
        "INSERT INTO orders(reference,customer,created,status) VALUES(?,?,?,'open')",
        (reference, order.customer, date),
    ).lastrowid
    for pid, qty in request.items():
        product = require(db, pid)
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
    order = db.execute("SELECT status FROM orders WHERE id=?", (oid,)).fetchone()
    if not order:
        raise HTTPException(404, "Sipariş bulunamadı.")
    if order["status"] == target:
        return
    if order["status"] != "open":
        raise HTTPException(409, "Kapanan siparişin durumu değiştirilemez.")
    if target == "shipped":
        for line in db.execute("SELECT * FROM lines WHERE order_id=?", (oid,)):
            movement(db, line["product_id"], -line["quantity"], "Sevkiyat", date, oid)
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
):
    with transaction() as db:
        accounts.identity(db, request, None)
        orders = rows(
            db,
            "SELECT id,customer,created,status FROM orders ORDER BY created DESC,id DESC",
        )
        by_id = {o["id"]: o for o in orders}
        for order in orders:
            order.update(lines=[], total=0)
        for line in rows(
            db,
            "SELECT l.*,p.name,p.sku FROM lines l JOIN products p ON p.id=l.product_id",
        ):
            order = by_id[line["order_id"]]
            order["lines"].append(line)
            order["total"] += line["quantity"] * line["price"]
        return {
            "today": now()[:10],
            "products": rows(db, "SELECT * FROM inventory ORDER BY id"),
            "orders": orders,
            "movements": rows(
                db,
                """SELECT m.*,p.name,p.sku FROM movements m
                    JOIN products p ON p.id=m.product_id ORDER BY m.created DESC,m.id DESC""",
            ),
        }


@app.get("/api/reports")
def report(
    request: Request,
    start: date,
    end: date,
    format: Literal["json", "xlsx", "pdf"] = "json",
    revision: str | None = None,
):
    with transaction() as db:
        accounts.identity(db, request, None if format == "json" else "export")
        if start > end:
            raise HTTPException(422, "Başlangıç tarihi bitişten sonra olamaz.")
        data = reports.snapshot(db, start, end)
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
            "Content-Disposition": f'attachment; filename="StockFlow_{start}_{end}.{format}"'
        },
    )
