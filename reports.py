"""Build a single tabular snapshot for the dashboard, Excel and printable reports."""

import json
import re
from datetime import datetime
from decimal import Decimal
from hashlib import sha256
from io import BytesIO
from threading import Lock

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

STATES = {"open": "Hazırlanıyor", "shipped": "Sevk edildi", "cancelled": "İptal edildi"}
MONEY = "Tutar (TL)"
pdfmetrics.registerFont(TTFont("Vera", "Vera.ttf"))
pdfmetrics.registerFont(TTFont("VeraBold", "VeraBd.ttf"))
PDF_LOCK = Lock()


def clean(text):
    return re.sub(r"[\x00-\x1f]", " ", text) if isinstance(text, str) else text


def section(name, heads, rows):
    return {
        "name": name,
        "heads": heads,
        "rows": [[clean(v) for v in row] for row in rows],
    }


def snapshot(db, start, end, wid, warehouse):
    bounds = (wid, start.isoformat(), end.isoformat() + "T23:59:59.999999+03:00")
    orders = []
    totals = {state: [0, 0] for state in STATES}
    for oid, created, buyer, state, qty, total in db.execute(
        """
        SELECT o.id,o.created,o.customer,o.status,sum(l.quantity),sum(l.price*l.quantity)
        FROM orders o JOIN lines l ON l.order_id=o.id
        WHERE o.warehouse_id=? AND o.created BETWEEN ? AND ? GROUP BY o.id ORDER BY o.created DESC,o.id DESC""",
        bounds,
    ):
        totals[state][0] += 1
        totals[state][1] += total
        orders.append(
            [
                f"SF-{oid:04}",
                created[:16].replace("T", " "),
                buyer,
                STATES[state],
                qty,
                total,
            ]
        )
    moves = db.execute(
        """SELECT replace(substr(m.created,1,16),'T',' '),p.sku,p.name,m.delta,m.note
        FROM movements m JOIN products p ON p.id=m.product_id WHERE m.warehouse_id=? AND m.created BETWEEN ? AND ?
        ORDER BY m.created DESC,m.id DESC""",
        bounds,
    )
    stock = db.execute(
        """SELECT sku,name,stock,reserved,available,minimum,
        CASE WHEN available=0 THEN 'Tükendi' WHEN available<=minimum THEN 'Kritik' ELSE 'Yeterli' END
        FROM inventory WHERE warehouse_id=? ORDER BY available<=minimum DESC,available,sku""",
        (wid,),
    )
    groups = [
        section(
            "Sipariş özeti",
            ["Güncel durum", "Sipariş sayısı", MONEY],
            [[STATES[k], *v] for k, v in totals.items()],
        ),
        section(
            "Siparişler",
            ["Sipariş", "Oluşturma", "Müşteri", "Durum", "Adet", MONEY],
            orders,
        ),
        section(
            "Stok hareketleri",
            ["İşlem tarihi", "Kod", "Ürün", "Değişim", "Açıklama"],
            moves,
        ),
        section(
            "Güncel stok",
            ["Kod", "Ürün", "Fiziksel", "Ayrılan", "Satılabilir", "Eşik", "Durum"],
            stock,
        ),
    ]
    period = f"{start:%d.%m.%Y} – {end:%d.%m.%Y}"
    revision = sha256(json.dumps([wid, warehouse, period, groups]).encode()).hexdigest()
    return {
        "warehouse": clean(warehouse),
        "period": period,
        "groups": groups,
        "revision": revision,
    }


def caption(data, index):
    return (
        "Güncel stok  /  Tarih filtresinden bağımsız"
        if index == 3
        else data["period"] + "  /  Türkiye saati"
    )


def excel_value(h, v):
    if h == MONEY:
        return Decimal(v) / 100
    if h in ("Oluşturma", "İşlem tarihi"):
        return datetime.fromisoformat(v)
    return v


def excel(data):
    book = Workbook()
    book.remove(book.active)
    for i, g in enumerate(data["groups"]):
        ws = book.create_sheet(g["name"])
        n = len(g["heads"])
        for r, title in enumerate(
            [
                "StockFlow   /   " + g["name"],
                data["warehouse"] + "   /   " + caption(data, i),
            ],
            1,
        ):
            ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=n)
            c = ws.cell(r, 1, title)
            c.font = Font(
                name="Calibri", size=15 if r == 1 else 11, bold=r == 1, color="FFFFFF"
            )
            c.fill = PatternFill("solid", fgColor="112636")
            c.alignment = Alignment(vertical="center", indent=1)
            ws.row_dimensions[r].height = 30 if r == 1 else 23
        ws.append(g["heads"])
        ws.freeze_panes = "A4"
        ws.sheet_view.showGridLines = False
        for row in g["rows"]:
            ws.append([excel_value(h, v) for h, v in zip(g["heads"], row)])
        for col, h in enumerate(g["heads"], 1):
            width = max(
                [len(h) + 6, 31 if i == 0 else 20]
                + [len(str(r[col - 1])) + 4 for r in g["rows"]]
            )
            ws.column_dimensions[get_column_letter(col)].width = min(85, width)
            for r in range(3, len(g["rows"]) + 4):
                c = ws.cell(r, col)
                if isinstance(c.value, str):
                    c.data_type = (
                        "s"  # treat formula-like customer input as literal text
                    )
                if r == 3:
                    c.font = Font(bold=True, color="FFFFFF")
                    c.fill = PatternFill("solid", fgColor="007C69")
                elif r % 2 == 0:
                    c.fill = PatternFill("solid", fgColor="EFF7F6")
                if isinstance(c.value, datetime):
                    c.number_format = "dd.mm.yyyy hh:mm"
                if r > 3 and h == MONEY:
                    c.number_format = '#,##0.00 "TL"'
        ws.auto_filter.ref = f"A3:{get_column_letter(n)}{ws.max_row}"
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def wrap(text, width):
    # Split long identifiers as well as ordinary word boundaries.
    lines = []
    for line in simpleSplit(text, "Vera", 9, width) or [""]:
        while pdfmetrics.stringWidth(line, "Vera", 9) > width:
            cut = len(line) - 1
            while pdfmetrics.stringWidth(line[:cut], "Vera", 9) > width:
                cut -= 1
            lines.append(line[:cut])
            line = line[cut:]
        lines.append(line)
    return lines


def pdf(data):
    with PDF_LOCK:
        return draw_pdf(data)


def draw_pdf(data):
    out = BytesIO()
    w, h = landscape(A4)
    c = Canvas(out, pagesize=(w, h))
    c.setTitle("StockFlow | " + data["period"])

    def band(y, height, color):
        c.setFillColor(color)
        c.rect(32, y, w - 64, height, fill=1, stroke=0)

    def text(x, y, value, size=9, bold=False, color="#112636", right=False):
        c.setFillColor(color)
        c.setFont("VeraBold" if bold else "Vera", size)
        (c.drawRightString if right else c.drawString)(x, y, value)

    def header():
        text(32, h - 42, "StockFlow", 19, True, "#007C69")
        text(170, h - 40, data["warehouse"], 11, True)
        text(w - 32, h - 40, data["period"], 11, True, right=True)
        text(
            32,
            22,
            "Türkiye saati   /   Siparişler oluşturma tarihine ve güncel duruma göre gösterilir.",
            8,
        )
        text(w - 32, 22, str(c.getPageNumber()), 9, True, right=True)
        return h - 63

    y = header()
    widths = [
        [45, 25, 30],
        [13, 19, 28, 16, 7, 17],
        [18, 14, 25, 11, 32],
        [17, 31, 10, 10, 11, 8, 13],
    ]
    for i, g in enumerate(data["groups"]):
        sizes = [x * (w - 64) / 100 for x in widths[i]]

        def heading(y, g=g, i=i, sizes=sizes):
            title = g["name"] if i != 3 else caption(data, i)
            text(32, y - 14, title, 12, True)
            band(y - 49, 24, "#007C69")
            x = 32
            for name, width in zip(g["heads"], sizes):
                text(x + 7, y - 41, name, 9, True, "#FFFFFF")
                x += width
            return y - 49

        if y < 165 or i >= 2:
            c.showPage()
            y = header()
        y = heading(y)
        if not g["rows"]:
            text(40, y - 19, "Kayıt bulunamadı.")
            y -= 28
        for j, row in enumerate(g["rows"]):
            cells = []
            for value, name, width in zip(row, g["heads"], sizes):
                s = (
                    f"{Decimal(value) / 100:,.2f}".translate(str.maketrans(",.", ".,"))
                    if name == MONEY
                    else str(value)
                )
                cells.append(wrap(s, width - 15))
            height = 12 * max(map(len, cells)) + 11
            if y - height < 42:
                c.showPage()
                y = heading(header())
            if j % 2 == 0:
                band(y - height, height, "#EFF7F6")
            x = 32
            for cell, width, v in zip(cells, sizes, row):
                numeric = isinstance(v, int)
                for k, line in enumerate(cell):
                    text(
                        x + width - 8 if numeric else x + 7,
                        y - 15 - 12 * k,
                        line,
                        right=numeric,
                    )
                x += width
            y -= height
        y -= 19
    c.save()
    return out.getvalue()
