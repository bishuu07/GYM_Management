import io

import qrcode
from reportlab.lib import colors
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from gymsettings.models import GymSettings
from gymsettings.nepal import bs_str

CARD_W, CARD_H = 85.6 * mm, 54 * mm


def _image(field):
    try:
        if field and field.path:
            return ImageReader(field.path)
    except Exception:
        return None
    return None


def id_card_pdf(member):
    gym = GymSettings.load()
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=(CARD_W, CARD_H))
    primary = colors.HexColor(gym.primary_color or "#ff3c00")

    # background + header band
    c.setFillColor(colors.HexColor("#15161a"))
    c.rect(0, 0, CARD_W, CARD_H, stroke=0, fill=1)
    c.setFillColor(primary)
    c.rect(0, CARD_H - 12 * mm, CARD_W, 12 * mm, stroke=0, fill=1)

    logo = _image(gym.logo)
    x = 4 * mm
    if logo:
        c.drawImage(logo, x, CARD_H - 10.5 * mm, 9 * mm, 9 * mm, preserveAspectRatio=True, mask="auto")
        x += 11 * mm
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(x, CARD_H - 6.5 * mm, gym.name[:28].upper())
    c.setFont("Helvetica", 6)
    c.drawString(x, CARD_H - 9.8 * mm, (gym.phone or gym.address)[:50])

    # photo
    photo = _image(member.photo)
    px, py, pw, ph = 4 * mm, 6 * mm, 20 * mm, 24 * mm
    if photo:
        c.drawImage(photo, px, py, pw, ph, preserveAspectRatio=True, mask="auto")
    else:
        c.setFillColor(colors.HexColor("#2a2b31"))
        c.rect(px, py, pw, ph, stroke=0, fill=1)
        c.setFillColor(colors.white)
        c.setFont("Helvetica-Bold", 20)
        c.drawCentredString(px + pw / 2, py + ph / 2 - 3 * mm, member.full_name[:1].upper())

    # details
    tx = 27 * mm
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(tx, 33 * mm, member.full_name[:24])
    c.setFont("Helvetica", 7)
    lines = [
        f"ID: {member.member_id}",
        f"Phone: {member.phone}",
        f"Blood: {member.blood_group or '-'}",
        f"Valid till: {bs_str(member.expiry_date) + ' BS' if member.expiry_date else '-'}",
    ]
    for i, line in enumerate(lines):
        c.drawString(tx, (28 - i * 4.5) * mm, line)

    # QR
    qr = qrcode.make(str(member.qr_token), box_size=6, border=1)
    qbuf = io.BytesIO()
    qr.save(qbuf, format="PNG")
    qbuf.seek(0)
    c.drawImage(ImageReader(qbuf), CARD_W - 24 * mm, 6 * mm, 20 * mm, 20 * mm)

    c.setFillColor(primary)
    c.rect(0, 0, CARD_W, 2.5 * mm, stroke=0, fill=1)
    c.showPage()
    c.save()
    return buf.getvalue()
