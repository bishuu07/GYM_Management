"""Invoice / receipt PDFs: A4 and 80 mm thermal."""
import io

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from gymsettings.models import GymSettings
from payments import devanagari
from gymsettings.nepal import amount_in_words, amount_in_words_nepali, bs_str, npr


def _logo(gym):
    try:
        return ImageReader(gym.logo.path) if gym.logo else None
    except Exception:
        return None


def _lines(payment):
    sub = payment.subscription
    rows = []
    if payment.charge_id and payment.kind == "payment":
        rows.append((payment.charge.description, payment.charge.amount))
    if sub and payment.kind == "payment":
        rows.append((f"{sub.plan.name} ({bs_str(sub.start_date)} to {bs_str(sub.end_date)} BS)", sub.price))
        if sub.admission_fee:
            rows.append(("Admission fee", sub.admission_fee))
        if sub.discount:
            rows.append(("Discount" + (f" ({sub.coupon.name})" if sub.coupon else ""), -sub.discount))
        if sub.vat_amount:
            rows.append(("VAT", sub.vat_amount))
    return rows


def invoice_a4(payment):
    gym = GymSettings.load()
    sym = gym.currency_symbol
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    W, H = A4
    primary = colors.HexColor(gym.primary_color or "#ff3c00")

    c.setFillColor(primary)
    c.rect(0, H - 35 * mm, W, 35 * mm, stroke=0, fill=1)
    x = 15 * mm
    logo = _logo(gym)
    if logo:
        c.drawImage(logo, x, H - 30 * mm, 25 * mm, 25 * mm, preserveAspectRatio=True, mask="auto")
        x += 30 * mm
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 20)
    c.drawString(x, H - 15 * mm, gym.name)
    c.setFont("Helvetica", 9)
    c.drawString(x, H - 21 * mm, gym.address)
    c.drawString(x, H - 26 * mm, " | ".join(v for v in [gym.phone, gym.email] if v))
    if gym.pan_vat_no:
        c.drawString(x, H - 31 * mm, f"PAN/VAT: {gym.pan_vat_no}")
    c.setFont("Helvetica-Bold", 16)
    title = "REFUND RECEIPT" if payment.kind == "refund" else ("TAX INVOICE" if gym.vat_enabled else "RECEIPT")
    c.drawRightString(W - 15 * mm, H - 15 * mm, title)
    c.setFont("Helvetica", 9)
    c.drawRightString(W - 15 * mm, H - 21 * mm, f"No: {payment.invoice_no}")
    c.drawRightString(W - 15 * mm, H - 26 * mm, f"Date: {bs_str(payment.date)} BS ({payment.date})")

    m = payment.member
    y = H - 50 * mm
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(15 * mm, y, "Bill to")
    c.setFont("Helvetica", 10)
    c.drawString(15 * mm, y - 6 * mm, f"{m.full_name}  ({m.member_id})")
    c.drawString(15 * mm, y - 11 * mm, f"Phone: {m.phone}")
    if m.address:
        c.drawString(15 * mm, y - 16 * mm, m.address[:90])

    y -= 30 * mm
    c.setFillColor(colors.HexColor("#f1f1f1"))
    c.rect(15 * mm, y - 2 * mm, W - 30 * mm, 8 * mm, stroke=0, fill=1)
    c.setFillColor(colors.black)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(18 * mm, y, "Description")
    c.drawRightString(W - 18 * mm, y, f"Amount ({sym})")
    c.setFont("Helvetica", 10)
    for desc, amt in _lines(payment):
        y -= 8 * mm
        c.drawString(18 * mm, y, desc[:80])
        c.drawRightString(W - 18 * mm, y, npr(amt, "", True))
    if payment.subscription and payment.kind == "payment":
        y -= 8 * mm
        c.setFont("Helvetica-Bold", 10)
        c.drawString(18 * mm, y, "Total bill")
        c.drawRightString(W - 18 * mm, y, npr(payment.subscription.final_amount, "", True))
        c.setFont("Helvetica", 10)
    y -= 4 * mm
    c.line(15 * mm, y, W - 15 * mm, y)
    y -= 9 * mm
    c.setFont("Helvetica-Bold", 13)
    label = "Amount refunded" if payment.kind == "refund" else "Amount received"
    c.drawString(18 * mm, y, label)
    c.drawRightString(W - 18 * mm, y, npr(payment.amount, sym, True))
    c.setFont("Helvetica", 9)
    y -= 7 * mm
    c.drawString(18 * mm, y, f"In words: {amount_in_words(payment.amount)}")
    y -= 6 * mm
    devanagari.draw(c, 18 * mm, y, "अक्षरमा: " + amount_in_words_nepali(payment.amount), 10)
    y -= 5 * mm
    c.drawString(18 * mm, y, f"Payment method: {payment.get_method_display()}"
                 + (f"   Ref: {payment.reference}" if payment.reference else ""))
    if payment.subscription and payment.kind == "payment":
        y -= 5 * mm
        c.drawString(18 * mm, y, f"Balance due: {npr(payment.subscription.due, sym, True)}")
    if payment.remarks:
        y -= 5 * mm
        c.drawString(18 * mm, y, f"Remarks: {payment.remarks[:90]}")

    c.setFont("Helvetica", 9)
    c.drawString(15 * mm, 30 * mm, f"Received by: {payment.received_by or '-'}")
    c.line(W - 70 * mm, 30 * mm, W - 15 * mm, 30 * mm)
    c.drawCentredString(W - 42.5 * mm, 25 * mm, "Authorised signature")
    c.setFillColor(primary)
    c.rect(0, 0, W, 8 * mm, stroke=0, fill=1)
    c.setFillColor(colors.white)
    c.drawCentredString(W / 2, 3 * mm, f"Thank you for training with {gym.name}! {gym.tagline}")
    c.showPage()
    c.save()
    return buf.getvalue()


def invoice_thermal(payment):
    """80 mm roll receipt."""
    gym = GymSettings.load()
    sym = gym.currency_symbol
    width = 80 * mm
    lines = _lines(payment)
    height = (101 + 6 * len(lines)) * mm
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(width, height))
    y = height - 8 * mm
    c.setFont("Helvetica-Bold", 12)
    c.drawCentredString(width / 2, y, gym.name[:30])
    c.setFont("Helvetica", 7)
    for t in [gym.address, gym.phone, f"PAN: {gym.pan_vat_no}" if gym.pan_vat_no else ""]:
        if t:
            y -= 4 * mm
            c.drawCentredString(width / 2, y, t[:48])
    y -= 6 * mm
    c.setDash(2, 2)
    c.line(4 * mm, y, width - 4 * mm, y)
    m = payment.member
    for t in [f"Receipt: {payment.invoice_no}", f"Date: {bs_str(payment.date)} BS", f"Member: {m.full_name[:28]}",
              f"ID: {m.member_id}"]:
        y -= 4.5 * mm
        c.drawString(5 * mm, y, t)
    y -= 3 * mm
    c.line(4 * mm, y, width - 4 * mm, y)
    for desc, amt in lines:
        y -= 5 * mm
        c.drawString(5 * mm, y, desc[:34])
        c.drawRightString(width - 5 * mm, y, npr(amt, "", True))
    y -= 3 * mm
    c.line(4 * mm, y, width - 4 * mm, y)
    y -= 6 * mm
    c.setFont("Helvetica-Bold", 10)
    c.drawString(5 * mm, y, "REFUND" if payment.kind == "refund" else "PAID")
    c.drawRightString(width - 5 * mm, y, npr(payment.amount, sym, True))
    c.setFont("Helvetica", 7)
    y -= 5 * mm
    c.drawString(5 * mm, y, f"Method: {payment.get_method_display()}")
    if payment.subscription and payment.kind == "payment":
        y -= 4 * mm
        c.drawString(5 * mm, y, f"Due: {npr(payment.subscription.due, sym, True)}")
    y -= 4 * mm
    c.drawString(5 * mm, y, amount_in_words(payment.amount)[:55])
    y -= 5 * mm
    devanagari.draw(c, 5 * mm, y, amount_in_words_nepali(payment.amount), 8)
    y -= 8 * mm
    c.drawCentredString(width / 2, y, "Thank you! Stay strong.")
    c.showPage()
    c.save()
    return buf.getvalue()


__all__ = ["invoice_a4", "invoice_thermal", "amount_in_words_nepali"]
