"""Turn a file into text, page images and QR payloads, without any model.

- PDFs with a text layer give exact text (PyMuPDF).
- Scans and photos go through OCR (Tesseract by default, PaddleOCR optional) with a quality score.
- GST e-invoice QR codes are decoded: they carry signed, structured fields (no AI needed).
"""

from __future__ import annotations

import base64
import io
import json
from dataclasses import dataclass, field
from typing import Any

from PIL import Image as PILImage
from PIL import ImageOps

from app.ai.providers import Image

MIN_TEXT_CHARS = 80


@dataclass
class ReadInput:
    text: str
    images: list[Image] = field(default_factory=list)
    qr_fields: dict[str, str] = field(default_factory=dict)
    text_source: str = "none"  # pdf_text | ocr | none
    ocr_quality: float = 0.0  # 0..1 mean word confidence; 1.0 for a PDF text layer

    @property
    def text_usable(self) -> bool:
        return len(self.text.strip()) >= MIN_TEXT_CHARS and self.ocr_quality >= 0.6


def _png(image: PILImage.Image) -> Image:
    buffer = io.BytesIO()
    image.save(buffer, format="PNG")
    return Image(buffer.getvalue(), "image/png")


def _decode_einvoice_qr(text: str) -> dict[str, str]:
    """GST e-invoice QR: a JWT whose payload has a JSON 'data' string with the invoice fields.

    The signature (NIC's key) is not verified here; the fields are cross-checked like any other.
    """
    parts = text.split(".")
    if len(parts) != 3:
        return {}
    try:
        padded = parts[1] + "=" * (-len(parts[1]) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded))
        data: dict[str, Any] = (
            json.loads(payload["data"])
            if isinstance(payload.get("data"), str)
            else payload.get("data", {})
        )
    except (ValueError, KeyError, TypeError):
        return {}
    mapping = {
        "SellerGstin": "supplier_gstin",
        "BuyerGstin": "buyer_gstin",
        "DocNo": "invoice_number",
        "DocDt": "invoice_date",
        "TotInvVal": "total_amount",
    }
    return {target: str(data[source]) for source, target in mapping.items() if source in data}


def _read_qr(image: PILImage.Image) -> dict[str, str]:
    try:
        import zxingcpp
    except ImportError:
        return {}
    for barcode in zxingcpp.read_barcodes(image):
        fields = _decode_einvoice_qr(barcode.text)
        if fields:
            return fields
    return {}


def _ocr(image: PILImage.Image, engine: str) -> tuple[str, float]:
    if engine == "paddle":
        try:
            return _ocr_paddle(image)
        except ImportError:
            pass  # fall back to Tesseract
    import pytesseract

    data = pytesseract.image_to_data(
        image, lang="eng", config="--psm 6", output_type=pytesseract.Output.DICT
    )
    words: list[str] = []
    confidences: list[float] = []
    lines: dict[tuple[int, int, int], list[str]] = {}
    for i, word in enumerate(data["text"]):
        if not word.strip():
            continue
        confidence = float(data["conf"][i])
        if confidence >= 0:
            confidences.append(confidence)
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        lines.setdefault(key, []).append(word)
        words.append(word)
    text = "\n".join(" ".join(line) for line in lines.values())
    quality = (sum(confidences) / len(confidences) / 100) if confidences else 0.0
    return text, quality


def _ocr_paddle(image: PILImage.Image) -> tuple[str, float]:
    import numpy as np
    from paddleocr import PaddleOCR  # optional, not installed by default

    result = PaddleOCR(lang="en").ocr(np.array(image.convert("RGB")))
    lines, scores = [], []
    for page in result or []:
        for _, (text, score) in page or []:
            lines.append(text)
            scores.append(float(score))
    return "\n".join(lines), (sum(scores) / len(scores)) if scores else 0.0


def read_file(
    data: bytes, media_type: str, ocr_engine: str = "tesseract", max_pages: int = 3
) -> ReadInput:
    if media_type == "application/pdf":
        return _read_pdf(data, ocr_engine, max_pages)
    if media_type.startswith("image/"):
        image = ImageOps.exif_transpose(PILImage.open(io.BytesIO(data))).convert("RGB")
        text, quality = _ocr(image, ocr_engine)
        return ReadInput(
            text=text,
            images=[_png(image)],
            qr_fields=_read_qr(image),
            text_source="ocr",
            ocr_quality=quality,
        )
    if media_type.startswith("text/"):
        return ReadInput(
            text=data.decode("utf-8", "replace"), text_source="pdf_text", ocr_quality=1.0
        )
    return ReadInput(text="")


def _read_pdf(data: bytes, ocr_engine: str, max_pages: int) -> ReadInput:
    import pymupdf

    with pymupdf.open(stream=data, filetype="pdf") as pdf:
        text = "\n".join(page.get_text() for page in pdf)
        pages: list[PILImage.Image] = []
        for page in list(pdf)[:max_pages]:
            pixmap = page.get_pixmap(dpi=150)
            pages.append(PILImage.open(io.BytesIO(pixmap.tobytes("png"))).convert("RGB"))
    qr: dict[str, str] = {}
    for page_image in pages:
        qr = _read_qr(page_image)
        if qr:
            break
    images = [_png(p) for p in pages]
    if len(text.strip()) >= MIN_TEXT_CHARS:
        return ReadInput(
            text=text, images=images, qr_fields=qr, text_source="pdf_text", ocr_quality=1.0
        )
    # A scanned PDF: no text layer, so OCR the rendered pages.
    ocr_parts, qualities = [], []
    for page_image in pages:
        page_text, quality = _ocr(page_image, ocr_engine)
        ocr_parts.append(page_text)
        qualities.append(quality)
    return ReadInput(
        text="\n".join(ocr_parts),
        images=images,
        qr_fields=qr,
        text_source="ocr",
        ocr_quality=min(qualities) if qualities else 0.0,
    )
