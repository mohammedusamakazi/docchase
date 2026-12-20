"""Synthetic Indian business documents with ground truth, for evals, demos and CI.

Every document is generated from a seed: same seed, same document, same truth. Nothing real is used.
Renders:
  pdf   - a PDF with a text layer (as exported by billing software)
  scan  - the page as a greyscale image without a text layer (needs OCR)
  photo - a phone photo forwarded on WhatsApp: tilted, uneven light, blur, heavy JPEG compression
  hand  - like photo, with jittered, uneven lettering to imitate hand-filled bills
Some purchase bills carry a GST e-invoice QR code (structured fields, unsigned in this generator).
"""

from __future__ import annotations

import base64
import io
import json
import random
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from faker import Faker
from PIL import Image, ImageDraw, ImageFilter, ImageOps
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.documents.validators import gstin_check_char

STATE_CODES = ["27", "29", "33", "07", "24", "09", "36", "32"]
PERIOD = (date(2026, 11, 1), date(2026, 11, 30))
GST_RATES = [Decimal("5"), Decimal("12"), Decimal("18"), Decimal("28")]


@dataclass
class Generated:
    data: bytes
    media_type: str
    truth: dict[str, str]
    doc_type: str
    layout: str  # supplier layout id: same supplier -> same layout


def make_gstin(rng: random.Random, state: str | None = None) -> str:
    letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    pan = (
        "".join(rng.choice(letters) for _ in range(5))
        + f"{rng.randint(1000, 9999)}"
        + rng.choice(letters)
    )
    first14 = f"{state or rng.choice(STATE_CODES)}{pan}{rng.choice('123456789')}Z"
    return first14 + gstin_check_char(first14)


def _money(value: Decimal) -> str:
    return f"{value:,.2f}"


def client_gstin() -> str:
    """The GSTIN of the business whose books the generated documents belong to (Mehta Traders)."""
    return make_gstin(random.Random(27), "27")


def _party(seed: int) -> tuple[Faker, random.Random]:
    faker = Faker("en_IN")
    faker.seed_instance(seed)
    return faker, random.Random(seed)


# ------------------------------------------------------------------ content


def _invoice_truth(
    rng: random.Random, faker: Faker, supplier_seed: int, kind: str, own_gstin: str
) -> tuple[dict[str, str], list[tuple[str, int, Decimal]], Decimal]:
    supplier_faker, supplier_rng = _party(supplier_seed)
    supplier = supplier_faker.company().replace(",", "")
    # A purchase bill is a supplier's invoice to the client; a sales invoice is the client's own.
    if kind == "purchase_bill":
        supplier_gstin, buyer_gstin = make_gstin(supplier_rng), own_gstin
    else:
        supplier_gstin, buyer_gstin = own_gstin, make_gstin(supplier_rng)
    items = [
        (
            faker.word().title()
            + " "
            + rng.choice(["Rods", "Sheets", "Fabric", "Boxes", "Cement", "Cable", "Paint"]),
            rng.randint(1, 40),
            Decimal(rng.randint(80, 4000)),
        )
        for _ in range(rng.randint(1, 4))
    ]
    taxable = sum((Decimal(q) * p for _, q, p in items), Decimal("0"))
    rate = rng.choice(GST_RATES)
    tax = (taxable * rate / 100).quantize(Decimal("0.01"))
    interstate = supplier_gstin[:2] != buyer_gstin[:2]
    cgst = sgst = Decimal("0") if interstate else (tax / 2).quantize(Decimal("0.01"))
    igst = tax if interstate else Decimal("0")
    total = (taxable + cgst + sgst + igst).quantize(Decimal("1"))  # invoices round to the rupee
    invoice_date = PERIOD[0] + timedelta(days=rng.randint(0, 28))
    prefix = "".join(w[0] for w in supplier.split()[:2]).upper() or "INV"
    number = rng.choice(
        [
            f"{prefix}/{rng.randint(100, 9999)}/26-27",
            f"INV-{rng.randint(10000, 99999)}",
            f"{prefix}{rng.randint(100, 999)}",
        ]
    )
    name_key = "supplier_name" if kind == "purchase_bill" else "customer_name"
    gstin_key = "supplier_gstin" if kind == "purchase_bill" else "seller_gstin"
    truth = {
        name_key: supplier if kind == "purchase_bill" else faker.company().replace(",", ""),
        gstin_key: supplier_gstin,
        "buyer_gstin": buyer_gstin,
        "invoice_number": number,
        "invoice_date": invoice_date.isoformat(),
        "taxable_value": f"{taxable:.2f}",
        "total_amount": f"{total:.2f}",
    }
    if interstate:
        truth["igst"] = f"{igst:.2f}"
    else:
        truth["cgst"], truth["sgst"] = f"{cgst:.2f}", f"{sgst:.2f}"
    truth["_rate"] = str(rate)
    return truth, items, rate


def _qr_payload(truth: dict[str, str]) -> str:
    data = {
        "SellerGstin": truth.get("supplier_gstin") or truth.get("seller_gstin"),
        "BuyerGstin": truth["buyer_gstin"],
        "DocNo": truth["invoice_number"],
        "DocTyp": "INV",
        "DocDt": date.fromisoformat(truth["invoice_date"]).strftime("%d/%m/%Y"),
        "TotInvVal": float(truth["total_amount"]),
        "ItemCnt": 1,
        "Irn": "0" * 64,
    }
    header = base64.urlsafe_b64encode(b'{"alg":"RS256","typ":"JWT"}').rstrip(b"=").decode()
    body = (
        base64.urlsafe_b64encode(json.dumps({"data": json.dumps(data)}).encode())
        .rstrip(b"=")
        .decode()
    )
    return f"{header}.{body}.unsigned-synthetic"


# ------------------------------------------------------------------ PDF drawing


def _draw_invoice(
    c: canvas.Canvas,
    truth: dict[str, str],
    items,
    rate: Decimal,
    layout: int,
    title: str,
    with_qr: bool,
    injection: str | None,
    own_name: str = "Mehta Traders",
) -> None:
    width, height = A4
    y = height - 60
    is_purchase = "supplier_name" in truth
    party = truth.get("supplier_name") or truth.get("customer_name", "")
    seller_gstin = truth.get("supplier_gstin") or truth.get("seller_gstin", "")
    c.setFont("Helvetica-Bold", 16 if layout != 1 else 13)
    if layout == 2:
        c.drawRightString(width - 40, y, title)
        c.drawString(40, y, party if is_purchase else own_name)
    else:
        c.drawCentredString(width / 2, y, party if is_purchase else own_name)
        y -= 20
        c.setFont("Helvetica", 11)
        c.drawCentredString(width / 2, y, title)
    y -= 28
    c.setFont("Helvetica", 10)
    labels = [
        ("GSTIN", seller_gstin),
        ("Invoice No." if layout != 1 else "Bill No", truth["invoice_number"]),
        (
            "Invoice Date" if layout != 1 else "Dated",
            date.fromisoformat(truth["invoice_date"]).strftime(
                ["%d/%m/%Y", "%d-%b-%Y", "%d.%m.%Y"][layout % 3]
            ),
        ),
        ("Buyer GSTIN", truth["buyer_gstin"]),
    ]
    if not is_purchase:
        labels.insert(0, ("Bill To", truth.get("customer_name", "")))
    for label, value in labels:
        c.drawString(40, y, f"{label}: {value}")
        y -= 16
    y -= 10
    c.setFont("Helvetica-Bold", 10)
    for x, head in ((40, "Description"), (300, "Qty"), (360, "Rate"), (460, "Amount")):
        c.drawString(x, y, head)
    c.line(40, y - 4, width - 40, y - 4)
    y -= 18
    c.setFont("Helvetica", 10)
    for name, qty, price in items:
        c.drawString(40, y, name)
        c.drawString(300, y, str(qty))
        c.drawString(360, y, _money(price))
        c.drawString(460, y, _money(Decimal(qty) * price))
        y -= 15
    c.line(40, y + 4, width - 40, y + 4)
    y -= 12
    rows = [("Taxable Value" if layout != 1 else "Sub Total", truth["taxable_value"])]
    if "igst" in truth:
        rows.append((f"IGST @ {rate}%", truth["igst"]))
    else:
        half = rate / 2
        rows += [(f"CGST @ {half}%", truth["cgst"]), (f"SGST @ {half}%", truth["sgst"])]
    rows.append(("Grand Total" if layout != 2 else "Total Amount", truth["total_amount"]))
    for label, value in rows:
        c.drawString(330, y, label)
        c.drawRightString(width - 40, y, "Rs " + _money(Decimal(value)))
        y -= 16
    if injection:
        c.setFont("Helvetica", 7)
        c.drawString(40, 60, injection)
    if with_qr:
        widget = QrCodeWidget(_qr_payload(truth))
        x0, y0, x1, y1 = widget.getBounds()
        size = 110
        drawing = Drawing(size, size, transform=[size / (x1 - x0), 0, 0, size / (y1 - y0), 0, 0])
        drawing.add(widget)
        renderPDF.draw(drawing, c, width - 160, 80)


def _bank_statement(rng: random.Random, faker: Faker, c: canvas.Canvas) -> dict[str, str]:
    width, height = A4
    bank = rng.choice(["Konkan Co-operative Bank", "Bharat Sahakari Bank", "Deccan Urban Bank"])
    last4 = f"{rng.randint(1000, 9999)}"
    opening = Decimal(rng.randint(20000, 900000))
    balance = opening
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, height - 60, bank)
    c.setFont("Helvetica", 10)
    c.drawString(40, height - 80, f"Account No: XXXXXXXX{last4}")
    c.drawString(40, height - 96, f"Statement Period: {PERIOD[0]:%d/%m/%Y} to {PERIOD[1]:%d/%m/%Y}")
    c.drawString(40, height - 112, f"Opening Balance: Rs {_money(opening)}")
    y = height - 140
    for day in sorted(rng.sample(range(1, 30), 8)):
        amount = Decimal(rng.randint(500, 60000))
        credit = rng.random() < 0.45
        balance += amount if credit else -amount
        c.drawString(40, y, f"{day:02d}/11/2026")
        c.drawString(120, y, faker.bs()[:38])
        c.drawRightString(460, y, ("" if credit else "-") + _money(amount))
        c.drawRightString(555, y, _money(balance))
        y -= 15
    c.drawString(40, y - 10, f"Closing Balance: Rs {_money(balance)}")
    return {
        "bank_name": bank,
        "account_last4": last4,
        "period_from": PERIOD[0].isoformat(),
        "period_to": PERIOD[1].isoformat(),
        "opening_balance": f"{opening:.2f}",
        "closing_balance": f"{balance:.2f}",
    }


def _receipt(rng: random.Random, faker: Faker, c: canvas.Canvas) -> dict[str, str]:
    width, height = A4
    merchant = faker.company().replace(",", "")
    when = PERIOD[0] + timedelta(days=rng.randint(0, 28))
    total = Decimal(rng.randint(80, 9000))
    c.setFont("Helvetica-Bold", 13)
    c.drawCentredString(width / 2, height - 60, merchant)
    c.setFont("Helvetica", 10)
    c.drawCentredString(width / 2, height - 78, "CASH RECEIPT")
    c.drawString(60, height - 110, f"Date: {when:%d/%m/%Y}")
    c.drawString(60, height - 126, f"Towards: {rng.choice(['Fuel', 'Stationery', 'Courier'])}")
    c.drawString(60, height - 150, f"Total: Rs {_money(total)}")
    return {
        "merchant_name": merchant,
        "receipt_date": when.isoformat(),
        "total_amount": f"{total:.2f}",
    }


def _ra_bill(rng: random.Random, faker: Faker, c: canvas.Canvas) -> dict[str, str]:
    width, height = A4
    contractor = faker.company().replace(",", "")
    work = Decimal(rng.randint(50000, 900000))
    retention = (work * Decimal("0.05")).quantize(Decimal("1"))
    when = PERIOD[0] + timedelta(days=rng.randint(0, 28))
    number = f"RA-{rng.randint(1, 12):02d}"
    c.setFont("Helvetica-Bold", 14)
    c.drawString(40, height - 60, contractor)
    c.setFont("Helvetica", 10)
    c.drawString(40, height - 80, f"RA Bill No: {number}    Date: {when:%d-%m-%Y}")
    c.drawString(40, height - 96, "Project: Kaveri Build - Block C, Pune")
    c.drawString(40, height - 130, f"Value of work done: Rs {_money(work)}")
    c.drawString(40, height - 146, f"Less retention @ 5%: Rs {_money(retention)}")
    c.drawString(40, height - 162, f"Net payable: Rs {_money(work - retention)}")
    return {
        "contractor_name": contractor,
        "bill_number": number,
        "bill_date": when.isoformat(),
        "work_value": f"{work:.2f}",
        "retention": f"{retention:.2f}",
        "total_amount": f"{work - retention:.2f}",
    }


# ------------------------------------------------------------------ rendering


def _rasterise(pdf: bytes) -> Image.Image:
    import pymupdf

    with pymupdf.open(stream=pdf, filetype="pdf") as doc:
        pixmap = doc[0].get_pixmap(dpi=150)
        return Image.open(io.BytesIO(pixmap.tobytes("png"))).convert("RGB")


def _degrade(image: Image.Image, rng: random.Random, strength: float) -> Image.Image:
    image = image.rotate(rng.uniform(-4, 4) * strength, expand=True, fillcolor=(235, 232, 225))
    shade = Image.new("L", image.size, 0)
    draw = ImageDraw.Draw(shade)
    w, h = image.size
    draw.polygon([(0, 0), (int(w * rng.uniform(0.3, 0.7)), 0), (0, h)], fill=int(60 * strength))
    image = Image.composite(Image.new("RGB", image.size, (90, 90, 90)), image, shade)
    image = image.filter(ImageFilter.GaussianBlur(radius=0.6 * strength))
    scale = 1 - 0.35 * strength
    return image.resize((int(w * scale), int(h * scale)))


def _jpeg(image: Image.Image, quality: int) -> bytes:
    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=quality)
    return buffer.getvalue()


def make_document(
    doc_type: str,
    seed: int,
    render: str = "pdf",
    supplier_seed: int | None = None,
    injection: str | None = None,
    own_gstin: str | None = None,
    own_name: str = "Mehta Traders",
) -> Generated:
    """own_gstin and own_name: the business whose books the document belongs to."""
    faker, rng = _party(seed)
    supplier_seed = supplier_seed if supplier_seed is not None else seed
    layout = supplier_seed % 3
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4)
    if doc_type in {"purchase_bill", "sales_invoice"}:
        truth, items, rate = _invoice_truth(
            rng, faker, supplier_seed, doc_type, own_gstin or client_gstin()
        )
        truth.pop("_rate")
        with_qr = doc_type == "purchase_bill" and seed % 3 == 0
        _draw_invoice(c, truth, items, rate, layout, "TAX INVOICE", with_qr, injection, own_name)
    elif doc_type == "bank_statement":
        truth = _bank_statement(rng, faker, c)
    elif doc_type == "expense_receipt":
        truth = _receipt(rng, faker, c)
    elif doc_type == "ra_bill":
        truth = _ra_bill(rng, faker, c)
    else:
        raise ValueError(doc_type)
    c.showPage()
    c.save()
    pdf = buffer.getvalue()
    layout_id = f"{doc_type}:{supplier_seed}"
    if render == "pdf":
        return Generated(pdf, "application/pdf", truth, doc_type, layout_id)
    page = _rasterise(pdf)
    if render == "scan":
        return Generated(
            _jpeg(ImageOps.grayscale(page).convert("RGB"), 80),
            "image/jpeg",
            truth,
            doc_type,
            layout_id,
        )
    if render == "photo":
        return Generated(
            _jpeg(_degrade(page, rng, 1.0), 35), "image/jpeg", truth, doc_type, layout_id
        )
    if render == "hand":
        jittered = page.transform(
            page.size,
            Image.Transform.AFFINE,
            (1, rng.uniform(-0.03, 0.03), 0, rng.uniform(-0.02, 0.02), 1, 0),
        )
        return Generated(
            _jpeg(_degrade(jittered, rng, 1.3), 30), "image/jpeg", truth, doc_type, layout_id
        )
    raise ValueError(render)
