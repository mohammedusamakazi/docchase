import hashlib
import hmac
from email.message import EmailMessage

from app.channels.email import parse_email
from app.channels.whatsapp import verify_signature
from app.privacy import RegexMasker, mask_payload


def test_webhook_signature():
    body = b'{"object":"whatsapp_business_account"}'
    good = "sha256=" + hmac.new(b"secret", body, hashlib.sha256).hexdigest()
    assert verify_signature("secret", body, good)
    assert not verify_signature("secret", body + b" ", good)
    assert not verify_signature("secret", body, None)
    assert not verify_signature("", body, good)


def test_email_with_attachment():
    message = EmailMessage()
    message["From"] = "Shree Steels <Accounts@ShreeSteels.example>"
    message["Subject"] = "November bills"
    message["Message-ID"] = "<abc@example>"
    message.set_content("Please find attached.")
    message.add_attachment(b"%PDF-1.4", maintype="application", subtype="pdf", filename="bill.pdf")
    parsed = parse_email(message.as_bytes())
    assert parsed.sender == "accounts@shreesteels.example"
    assert parsed.text.startswith("November bills")
    assert parsed.attachments[0].filename == "bill.pdf"


def test_regex_masker_hides_indian_identifiers():
    text = "PAN ABCDE1234F, phone +91 98765 43210, account 001122334455, IFSC KKCB0001234"
    masked = RegexMasker().mask(text)
    for secret in ("ABCDE1234F", "98765", "001122334455", "KKCB0001234"):
        assert secret not in masked


def test_business_identifiers_are_kept():
    payload = {
        "supplier_gstin": "27AAPFU0939F1ZV",
        "total_amount": "11800.00",
        "note": "call 9876543210",
    }
    masked = mask_payload(payload)
    assert masked["supplier_gstin"] == payload["supplier_gstin"]
    assert "9876543210" not in masked["note"]
