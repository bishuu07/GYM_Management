"""Correctly shaped Nepali (Devanagari) text in ReportLab PDFs.

ReportLab can't output conjuncts like त्र / श्रे properly, so we shape the text with HarfBuzz and draw
each glyph's vector outline directly on the canvas (sharp at any zoom, works offline).
"""
from functools import lru_cache
from pathlib import Path

from django.conf import settings

FONT = Path(settings.BASE_DIR) / "static" / "fonts" / "NotoSansDevanagari-Regular.ttf"


@lru_cache(maxsize=1)
def _font():
    import uharfbuzz as hb
    from fontTools.ttLib import TTFont

    data = FONT.read_bytes()
    tt = TTFont(str(FONT))
    face = hb.Face(data)
    return hb.Font(face), tt, tt.getGlyphSet(), tt["head"].unitsPerEm


def available():
    try:
        import fontTools  # noqa: F401
        import uharfbuzz  # noqa: F401
    except ImportError:
        return False
    return FONT.exists()


def _pen(canvas_path, scale, ox, oy):
    from fontTools.pens.basePen import BasePen

    class PathPen(BasePen):
        def _moveTo(self, p):
            canvas_path.moveTo(ox + p[0] * scale, oy + p[1] * scale)

        def _lineTo(self, p):
            canvas_path.lineTo(ox + p[0] * scale, oy + p[1] * scale)

        def _curveToOne(self, p1, p2, p3):
            canvas_path.curveTo(ox + p1[0] * scale, oy + p1[1] * scale, ox + p2[0] * scale, oy + p2[1] * scale,
                                ox + p3[0] * scale, oy + p3[1] * scale)

        def _closePath(self):
            canvas_path.close()

    return PathPen(None)


def text_width(text, size):
    import uharfbuzz as hb

    font, _, _, upem = _font()
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {})
    return sum(p.x_advance for p in buf.glyph_positions) * size / upem


def draw(c, x, y, text, size=10, align="left"):
    """Draw shaped Devanagari text at (x, y) baseline. Falls back to plain drawString if libs are missing."""
    if not available():
        c.drawString(x, y, text)
        return
    import uharfbuzz as hb

    font, tt, glyphset, upem = _font()
    buf = hb.Buffer()
    buf.add_str(text)
    buf.guess_segment_properties()
    hb.shape(font, buf, {})
    scale = size / upem
    if align != "left":
        w = sum(p.x_advance for p in buf.glyph_positions) * scale
        x -= w if align == "right" else w / 2
    order = tt.getGlyphOrder()
    path = c.beginPath()
    pen_x = 0
    for info, pos in zip(buf.glyph_infos, buf.glyph_positions):
        name = order[info.codepoint]
        glyph = glyphset[name]
        glyph.draw(_pen(path, scale, x + (pen_x + pos.x_offset) * scale, y + pos.y_offset * scale))
        pen_x += pos.x_advance
    c.drawPath(path, stroke=0, fill=1)
