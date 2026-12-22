"""Machine-readable product labels. The permanent payload is always the SKU."""

import re
from io import BytesIO
from typing import Literal

import qrcode
from barcode import Code128
from fastapi import HTTPException, Request, Response
from PIL import Image, ImageDraw
from pydantic import BaseModel, ConfigDict, Field
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas

import accounts
import reports


class Alias(BaseModel):
    model_config = ConfigDict(extra="forbid")
    code: str = Field(max_length=48)


def normalize(code):
    code = code.strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]{2,48}", code):
        raise HTTPException(
            422, "Kod 2–48 harf, rakam, tire veya alt çizgiden oluşmalı."
        )
    return code.upper()


def assign(db, pid, code):
    if not code.strip():
        db.execute("DELETE FROM product_barcodes WHERE product_id=?", (pid,))
        return
    value = normalize(code)
    if db.execute(
        """SELECT 1 FROM products WHERE sku=? COLLATE NOCASE
        UNION ALL SELECT 1 FROM product_barcodes WHERE code=? AND product_id<>?""",
        (value, value, pid),
    ).fetchone():
        raise HTTPException(
            409, "Kod zaten kullanılıyor. Ürün kodu için ayrıca barkod gerekmez."
        )
    db.execute(
        """INSERT INTO product_barcodes(product_id,code) VALUES(?,?)
        ON CONFLICT(product_id) DO UPDATE SET code=excluded.code""",
        (pid, value),
    )


def barcode_image(sku):
    # Preserve integer module widths and a quiet zone on both sides.
    modules = Code128(sku).build()[0]
    image = Image.new("L", ((len(modules) + 24) * 4, 240), 255)
    draw = ImageDraw.Draw(image)
    for i, bit in enumerate(modules, 12):
        if bit == "1":
            draw.rectangle((i * 4, 12, i * 4 + 3, 227), fill=0)
    return image


def qr_image(sku):
    qr = qrcode.QRCode(
        box_size=12, border=4, error_correction=qrcode.constants.ERROR_CORRECT_M
    )
    qr.add_data(sku)
    return qr.make_image().convert("L")


def label_pdf(row):
    out = BytesIO()
    sku = row["sku"]
    with reports.PDF_LOCK:
        c = Canvas(out, pagesize=(110 * mm, 60 * mm))
        c.setTitle("StockFlow " + sku)
        c.setFillColor("#007C69")
        c.setFont("VeraBold", 10)
        c.drawString(5 * mm, 53 * mm, "StockFlow")
        c.setFillColor("#112636")
        c.setFont("Vera", 8)
        for i, line in enumerate(reports.wrap(reports.clean(row["name"]), 292)):
            c.drawString(5 * mm, (47 - i * 3.3) * mm, line)
        c.drawImage(ImageReader(qr_image(sku)), 72 * mm, 2 * mm, 34 * mm, 34 * mm)
        c.drawImage(ImageReader(barcode_image(sku)), 4 * mm, 11 * mm, 67 * mm, 21 * mm)
        c.setFont("VeraBold", 10)
        c.drawCentredString(37.5 * mm, 6 * mm, sku)
        c.showPage()
        c.save()
    return out.getvalue()


def install(app, transaction):
    @app.get("/api/scan")
    def scan(request: Request, code: str, warehouse_id: int = 1):
        with transaction() as db:
            accounts.identity(db, request)
            value = normalize(code)
            if (
                not 0 < warehouse_id <= 2**31
                or not db.execute(
                    "SELECT 1 FROM warehouses WHERE id=?", (warehouse_id,)
                ).fetchone()
            ):
                raise HTTPException(404, "Depo bulunamadı.")
            product = db.execute(
                """SELECT i.*,b.code AS barcode FROM inventory i
                LEFT JOIN product_barcodes b ON b.product_id=i.id
                WHERE i.warehouse_id=? AND (i.sku=? COLLATE NOCASE OR b.code=?)""",
                (warehouse_id, value, value),
            ).fetchone()
            if not product:
                raise HTTPException(404, "Bu kodla eşleşen ürün yok.")
            return dict(product)

    @app.put("/api/products/{pid}/barcode")
    def change(request: Request, pid: int, item: Alias):
        with transaction(True) as db:
            accounts.identity(db, request, "product")
            if (
                not 0 < pid <= 2**31
                or not db.execute(
                    "SELECT 1 FROM products WHERE id=?", (pid,)
                ).fetchone()
            ):
                raise HTTPException(404, "Ürün bulunamadı.")
            assign(db, pid, item.code)
            return {"id": pid}

    @app.get("/api/products/{pid}/label/{kind}")
    def label(request: Request, pid: int, kind: Literal["barcode", "qr", "pdf"]):
        with transaction() as db:
            accounts.identity(db, request)
            product = (
                db.execute(
                    "SELECT name,sku FROM products WHERE id=?", (pid,)
                ).fetchone()
                if 0 < pid <= 2**31
                else None
            )
            if not product:
                raise HTTPException(404, "Ürün bulunamadı.")
        if kind == "pdf":
            content = label_pdf(product)
            mime, ext = "application/pdf", "pdf"
        else:
            out = BytesIO()
            image = (qr_image if kind == "qr" else barcode_image)(product["sku"])
            image.save(out, format="PNG")
            content = out.getvalue()
            mime, ext = "image/png", "png"
        return Response(
            content,
            media_type=mime,
            headers={
                "Content-Disposition": f'inline; filename="{product["sku"]}-{kind}.{ext}"'
            },
        )
