"""Customer subledger. Positive balances are owed to the store."""

import json
from decimal import Decimal
from io import BytesIO
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen.canvas import Canvas

import accounts
import reports

Id = Annotated[int, Field(gt=0, le=2**31)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Customer(Input):
    name: str = Field(min_length=1, max_length=80)
    contact: str = Field(default="", max_length=100)
    address: str = Field(default="", max_length=180)
    active: bool = Field(default=True, strict=True)


class Entry(Input):
    kind: Literal["debit", "credit", "payment"]
    amount: int = Field(strict=True, gt=0, le=1_000_000_000_000)
    note: str = Field(min_length=1, max_length=120)
    reference: UUID


class Invoice(Input):
    customer_id: Id = Field(strict=True)


def customer(db, cid):
    row = db.execute("SELECT * FROM customers WHERE id=?", (cid,)).fetchone()
    if not row:
        raise HTTPException(404, "Müşteri bulunamadı.")
    return dict(row)


def directory(db):
    return [
        dict(r)
        for r in db.execute("""
        SELECT c.*,coalesce(sum(l.delta),0) AS balance
        FROM customers c LEFT JOIN customer_ledger l ON l.customer_id=c.id
        GROUP BY c.id ORDER BY c.name,c.id""")
    ]


def issue(db, oid, cid, actor, stamp):
    old = db.execute(
        "SELECT id,customer_id FROM customer_entries WHERE order_id=?", (oid,)
    ).fetchone()
    if old:
        if old["customer_id"] != cid:
            raise HTTPException(
                409, "Sipariş zaten başka bir hesaba faturalandırılmış."
            )
        return old["id"]
    order = db.execute(
        """SELECT o.status,w.name AS warehouse,k.customer_id
        FROM orders o JOIN warehouses w ON o.warehouse_id=w.id
        LEFT JOIN order_customers k ON k.order_id=o.id WHERE o.id=?""",
        (oid,),
    ).fetchone()
    if not order:
        raise HTTPException(404, "Sipariş bulunamadı.")
    if order["status"] != "shipped":
        raise HTTPException(
            409, "Yalnızca sevk edilmiş siparişler faturalandırılabilir."
        )
    if order["customer_id"] not in (None, cid):
        raise HTTPException(409, "Sipariş farklı bir müşteri kartına bağlı.")
    buyer = customer(db, cid)
    if not buyer["active"]:
        raise HTTPException(409, "Önce müşteri kartını etkinleştirin.")
    lines = [
        dict(r)
        for r in db.execute(
            """SELECT p.sku,p.name,l.quantity,l.price FROM lines l
        JOIN products p ON p.id=l.product_id WHERE l.order_id=? ORDER BY p.id""",
            (oid,),
        )
    ]
    total = sum(r["quantity"] * r["price"] for r in lines)
    snapshot = json.dumps(
        {"customer": buyer, "warehouse": order["warehouse"], "lines": lines},
        ensure_ascii=False,
    )
    # One immutable row represents both the invoice and the account debit.
    return db.execute(
        """INSERT INTO customer_entries(customer_id,created,actor,kind,amount,note,order_id,snapshot)
        VALUES(?,?,?,'invoice',?,?,?,?)""",
        (cid, stamp, actor, total, f"SF-{oid:04} satış faturası", oid, snapshot),
    ).lastrowid


def post(db, cid, item, actor, stamp):
    key = str(item.reference)
    old = db.execute(
        "SELECT * FROM customer_entries WHERE reference=?", (key,)
    ).fetchone()
    if old:
        if (
            old["customer_id"],
            old["kind"],
            old["amount"],
            old["note"],
            old["actor"],
        ) != (cid, item.kind, item.amount, item.note, actor):
            raise HTTPException(409, "Hareket referansı daha önce kullanılmış.")
        return old["id"]
    buyer = customer(db, cid)
    if not buyer["active"] and item.kind == "debit":
        raise HTTPException(409, "Pasif hesaba yeni borç eklenemez.")
    return db.execute(
        """INSERT INTO customer_entries(customer_id,created,actor,kind,amount,note,reference)
        VALUES(?,?,?,?,?,?,?)""",
        (cid, stamp, actor, item.kind, item.amount, item.note, key),
    ).lastrowid


def tl(amount):
    return f"{Decimal(amount) / 100:,.2f}".translate(str.maketrans(",.", ".,")) + " TL"


def invoice_pdf(row):
    snapshot = json.loads(row["snapshot"])
    buyer = snapshot["customer"]
    out = BytesIO()
    c = Canvas(out, pagesize=A4)
    number = f"FT-{row['id']:06}"
    c.setTitle("StockFlow " + number)

    def text(x, y, value, size=9, bold=False, color="#142c3d", right=False):
        c.setFont("VeraBold" if bold else "Vera", size)
        c.setFillColor(color)
        (c.drawRightString if right else c.drawString)(x, y, reports.clean(value))

    def header():
        text(36, 791, "StockFlow", 21, True, "#007966")
        text(559, 791, "ÖRNEK FATURA", 16, True, right=True)
        text(
            36,
            766,
            f"{number}   /   SF-{row['order_id']:04}   /   M-{row['customer_id']:04}",
            10,
            True,
        )
        text(559, 766, row["created"][:16].replace("T", " "), right=True)
        text(
            36,
            29,
            "DEMO   /   Mali belge değildir. E-Fatura veya e-Arşiv olarak kullanılamaz.",
            8,
        )
        text(559, 29, str(c.getPageNumber()), right=True)
        y = 737
        for value in [
            buyer["name"],
            buyer["contact"],
            buyer["address"],
            "Depo · " + snapshot["warehouse"],
        ]:
            if value:
                for line in reports.wrap(reports.clean(value), 510):
                    text(36, y, line)
                    y -= 14
        y -= 20
        c.setFillColor("#007966")
        c.rect(36, y - 8, 523, 25, fill=1, stroke=0)
        for x, title in [
            (43, "Ürün"),
            (312, "Adet"),
            (421, "Birim fiyat"),
            (552, "Tutar"),
        ]:
            text(x, y, title, 9, True, "#ffffff", x != 43)
        return y - 28

    y = header()
    for item in snapshot["lines"]:
        lines = reports.wrap(reports.clean(item["name"]), 205)
        height = 14 * len(lines) + 24
        if y - height < 100:
            c.showPage()
            y = header()
        for i, line in enumerate(lines):
            text(43, y - i * 14, line)
        text(43, y - len(lines) * 14, item["sku"], 8, False, "#587184")
        text(312, y, str(item["quantity"]), right=True)
        text(421, y, tl(item["price"]), right=True)
        text(552, y, tl(item["price"] * item["quantity"]), right=True)
        y -= height
        c.setStrokeColor("#d1dfdf")
        c.line(36, y + 12, 559, y + 12)
    text(36, y - 15, "Vergi ayrıca hesaplanmadı.", 8)
    text(552, y - 15, "Toplam   " + tl(row["amount"]), 12, True, "#007966", True)
    c.save()
    return out.getvalue()


def install(app, transaction, now):
    def auth(db, request, permission="billing"):
        return accounts.identity(db, request, permission)["id"]

    @app.get("/api/customers")
    def customers(request: Request):
        with transaction() as db:
            auth(db, request)
            return directory(db)

    @app.post("/api/customers", status_code=201)
    def add_customer(request: Request, item: Customer):
        with transaction(True) as db:
            auth(db, request)
            return {
                "id": db.execute(
                    """INSERT INTO customers(name,contact,address,active)
                VALUES(?,?,?,?)""",
                    (item.name, item.contact, item.address, item.active),
                ).lastrowid
            }

    @app.put("/api/customers/{cid}")
    def update(request: Request, cid: Id, item: Customer):
        with transaction(True) as db:
            auth(db, request)
            customer(db, cid)
            db.execute(
                "UPDATE customers SET name=?,contact=?,address=?,active=? WHERE id=?",
                (item.name, item.contact, item.address, item.active, cid),
            )
            return {"id": cid}

    @app.get("/api/customers/{cid}/ledger")
    def ledger(request: Request, cid: Id):
        with transaction() as db:
            auth(db, request)
            info = customer(db, cid)
            entries = [
                dict(r)
                for r in db.execute(
                    """SELECT l.*,u.username,sum(l.delta) OVER(ORDER BY l.id) AS balance
                FROM customer_ledger l JOIN users u ON u.id=l.actor WHERE l.customer_id=? ORDER BY l.id DESC""",
                    (cid,),
                )
            ]
            return {
                "customer": info,
                "entries": entries,
                "balance": entries[0]["balance"] if entries else 0,
            }

    @app.post("/api/customers/{cid}/entries")
    def entry(request: Request, cid: Id, item: Entry):
        with transaction(True) as db:
            return {"id": post(db, cid, item, auth(db, request, "finance"), now())}

    @app.post("/api/orders/{oid}/invoice")
    def invoice(request: Request, oid: Id, item: Invoice):
        with transaction(True) as db:
            return {"id": issue(db, oid, item.customer_id, auth(db, request), now())}

    @app.get("/api/invoices/{iid}/pdf")
    def pdf(request: Request, iid: Id):
        with transaction() as db:
            auth(db, request)
            row = db.execute(
                "SELECT * FROM customer_entries WHERE id=? AND kind='invoice'", (iid,)
            ).fetchone()
            if not row:
                raise HTTPException(404, "Fatura bulunamadı.")
        with reports.PDF_LOCK:
            content = invoice_pdf(row)
        return Response(
            content,
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="FT-{iid:06}.pdf"'},
        )
