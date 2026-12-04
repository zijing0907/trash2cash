"""The certificate as a one-page A4 PDF, in the app's newspaper style (Phase 9b, part 2).

Drawn only from the stored certificate row, never from anything the browser sends, so a re-download months later
prints exactly what was issued. Same typefaces and colours as the web app (web/src/tokens.css): Bricolage Grotesque
for the masthead and headline, Source Serif 4 for the text, ink on warm paper, the Malaysian bin colours only to name
a bin, and square corners throughout.
"""

import io
import unicodedata
from datetime import UTC, date, datetime
from pathlib import Path
from xml.sax.saxutils import escape
from zoneinfo import ZoneInfo

from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph

from .certificates import STATEMENT, TITLES, check_url
from .models import Certificate

FONTS = Path(__file__).parent / "certificate_fonts"
DISPLAY, DISPLAY_SEMI = "BricolageGrotesque-ExtraBold", "BricolageGrotesque-SemiBold"
SERIF, SERIF_SEMI, SERIF_ITALIC = "SourceSerif4-Regular", "SourceSerif4-SemiBold", "SourceSerif4-Italic"
# For Chinese characters in a name (the bundled fonts are Latin only). One of the standard Adobe CJK fonts: PDF
# viewers supply it, so nothing is bundled or embedded
CJK = "STSong-Light"

# tokens.css, converted from OKLCH to sRGB
PAPER, PAPER_2 = HexColor("#f7f5f0"), HexColor("#eeebe4")
INK, INK_2, MUTED = HexColor("#0c0d12"), HexColor("#2a2b31"), HexColor("#615d57")
RULE, RULE_2 = HexColor("#d0cdc7"), HexColor("#8f8c85")
ACCENT, ERROR = HexColor("#007439"), HexColor("#b3261e")
BINS = {
    "blue bin": ("Blue bin", HexColor("#1e5ba1")),
    "brown bin": ("Brown bin", HexColor("#75492a")),
    "orange bin": ("Orange bin", HexColor("#b64e00")),
    "e-waste collection": ("E-waste", HexColor("#972b5f")),
    "textile donation": ("Textiles", HexColor("#00686c")),
    "food waste": ("Food waste", HexColor("#416729")),
    "general waste": ("General waste", HexColor("#49505b")),
}

W, H = A4
M = 48  # page margin
COL = W - 2 * M

_registered = False


def _fonts() -> None:
    global _registered
    if not _registered:
        for name in (DISPLAY, DISPLAY_SEMI, SERIF, SERIF_SEMI, SERIF_ITALIC):
            pdfmetrics.registerFont(TTFont(name, str(FONTS / f"{name}.ttf")))
        pdfmetrics.registerFont(UnicodeCIDFont(CJK))
        # So <b> and <i> in a paragraph use the real semibold and italic, not a faked one
        pdfmetrics.registerFontFamily(SERIF, normal=SERIF, bold=SERIF_SEMI, italic=SERIF_ITALIC, boldItalic=SERIF_SEMI)
        _registered = True


def kg(grams: int) -> str:
    """12.35 kg, 7 kg, 0.4 kg: like the web app's kg()"""
    text = f"{grams / 1000:,.2f}".rstrip("0").rstrip(".")
    return f"{text} kg"


def long_date(d: date | datetime) -> str:
    return f"{d.day} {d:%B %Y}"


def short_date(d: date) -> str:
    return f"{d.day} {d:%b %Y}"


def qr_widget(url: str) -> QrCodeWidget:
    """The check link as a QR code. Medium error correction survives a crease or a smudged print."""
    w = QrCodeWidget(url, barLevel="M", barBorder=0)
    w.barFillColor = INK
    w.barStrokeColor = INK
    return w


def _fit(text: str, font: str, size: float, width: float, smallest: float) -> float:
    """The largest size up to `size` at which the text fits on one line."""
    while size > smallest and pdfmetrics.stringWidth(text, font, size) > width:
        size -= 1
    return size


def _name_runs(name: str) -> list[tuple[str, str]]:
    """The name split into (font, text) runs: the serif where it has the letter, the CJK font for Chinese
    characters, so a name like 陈子静 prints instead of empty boxes. Other scripts (Tamil, for one) have no font here
    yet; the check page shows them as typed."""
    have = pdfmetrics.getFont(SERIF_SEMI).face.charToGlyph
    runs: list[tuple[str, str]] = []
    for ch in name:
        wide = unicodedata.east_asian_width(ch) in ("W", "F")
        font = CJK if ord(ch) not in have and wide else SERIF_SEMI
        if runs and runs[-1][0] == font:
            runs[-1] = (font, runs[-1][1] + ch)
        else:
            runs.append((font, ch))
    return runs


def _name_size(runs: list[tuple[str, str]], size: float, width: float, smallest: float) -> float:
    """Like _fit, for a name in several fonts"""
    while size > smallest and sum(pdfmetrics.stringWidth(t, f, size) for f, t in runs) > width:
        size -= 1
    return size


def _para(c: Canvas, html: str, style: ParagraphStyle, x: float, top: float, width: float) -> float:
    """Draws a wrapped paragraph from `top` down and returns the y just below it."""
    p = Paragraph(html, style)
    _, h = p.wrap(width, H)
    p.drawOn(c, x, top - h)
    return top - h


def _label(c: Canvas, text: str, x: float, y: float, color=MUTED, size: float = 7.5, right: bool = False) -> None:
    c.setFillColor(color)
    c.setFont(DISPLAY_SEMI, size)
    spaced = text.upper()
    if right:
        c.drawRightString(x, y, spaced, charSpace=0.9)
    else:
        c.drawString(x, y, spaced, charSpace=0.9)


def _rule(c: Canvas, y: float, weight: float = 0.6, color=INK, x0: float = M, x1: float = W - M) -> None:
    c.setStrokeColor(color)
    c.setLineWidth(weight)
    c.line(x0, y, x1, y)


def certificate_pdf(cert: Certificate, public_url: str, tz: ZoneInfo | None = None) -> bytes:
    """`tz` is the app's time zone: the issue date is printed as a local day, like the period."""
    _fonts()
    issued_at = cert.issued_at if cert.issued_at.tzinfo else cert.issued_at.replace(tzinfo=UTC)
    issued = issued_at.astimezone(tz or ZoneInfo("Asia/Kuala_Lumpur")).date()
    url = check_url(public_url, cert.token)
    title = TITLES[cert.level]
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=A4)
    c.setTitle(f"Trash2Cash certificate {cert.code}")
    c.setAuthor("Trash2Cash")
    c.setSubject(f"{title}: {kg(cert.weight_g)} of weighed recycling, {cert.period_label}")
    c.setCreator("Trash2Cash")
    c.setKeywords([cert.code, "verified recycling record"])

    c.setFillColor(PAPER)
    c.rect(0, 0, W, H, stroke=0, fill=1)

    # Masthead: heavy rule, the edition line, the wordmark, a dateline between two rules
    y = H - M
    _rule(c, y, 3.5)
    y -= 14
    _label(c, "Verified recycling record", M, y)
    _label(c, f"No. {cert.code}", W - M, y, right=True)
    y -= 50
    c.setFillColor(INK)
    c.setFont(DISPLAY, 52)
    c.drawCentredString(W / 2, y, "Trash2Cash")
    y -= 16
    _rule(c, y, 0.6)
    y -= 12
    dateline = f"Issued {long_date(issued)}   ·   {cert.period_label}   ·   Weighed by staff, not estimated"
    c.setFont(SERIF_ITALIC, 9)
    c.setFillColor(INK_2)
    c.drawCentredString(W / 2, y, dateline)
    y -= 8
    _rule(c, y, 0.6)
    _rule(c, y - 2.5, 0.6)

    # The headline: the level, the name, and a standfirst saying exactly what was counted
    y -= 44
    _label(c, "Certificate of", M, y, color=ACCENT, size=9)
    y -= 46
    size = _fit(title, DISPLAY, 46, COL, 26)
    c.setFillColor(INK)
    c.setFont(DISPLAY, size)
    c.drawString(M, y, title)
    y -= 32
    _label(c, "Awarded to", M, y)
    # The name on one line, smaller if need be; a name too long even then wraps rather than running off the page
    runs = _name_runs(cert.name)
    name_size = _name_size(runs, 30, COL, 16)
    html = "".join(escape(t) if f == SERIF_SEMI else f'<font name="{f}">{escape(t)}</font>' for f, t in runs)
    name_style = ParagraphStyle("name", fontName=SERIF_SEMI, fontSize=name_size, leading=name_size * 1.2,
                                textColor=INK, wordWrap=None if " " in cert.name.strip() else "CJK")  # fmt: skip
    y = _para(c, html, name_style, M, y - 34 + name_size, COL) - 14 + name_size * 0.2
    drops = f"{cert.deposits} {'drop-off' if cert.deposits == 1 else 'drop-offs'}"
    span = (
        f"on {long_date(cert.period_from)}"
        if cert.period_from == cert.period_to
        else f"between {long_date(cert.period_from)} and {long_date(cert.period_to)}"
    )
    standfirst = (
        f"For handing in <b>{kg(cert.weight_g)}</b> of sorted recycling over {drops} {span}, "
        "every one of them weighed and confirmed by Trash2Cash staff at the scale."
    )
    lead = ParagraphStyle("lead", fontName=SERIF, fontSize=13.5, leading=19, textColor=INK_2)
    y = _para(c, standfirst, lead, M, y, COL * 0.86)

    # The figures, three columns between rules, like a results table in the paper
    y -= 26
    _rule(c, y, 1.2)
    top = y
    y -= 44
    third = COL / 3
    figures = [(kg(cert.weight_g), "Weighed recycling"), (str(cert.deposits), "Drop-offs"),
               (str(len(cert.streams)), "Bins sorted into")]  # fmt: skip
    for i, (num, what) in enumerate(figures):
        x = M + i * third + (14 if i else 0)
        c.setFillColor(INK)
        c.setFont(DISPLAY, _fit(num, DISPLAY, 34, third - 24, 18))
        c.drawString(x, y, num)
        _label(c, what, x, y - 18)
    y -= 32
    c.setStrokeColor(RULE_2)
    c.setLineWidth(0.6)
    for i in (1, 2):
        c.line(M + i * third, top - 10, M + i * third, y + 8)
    _rule(c, y, 0.6)

    # By bin: a swatch only to name the bin, its name, and the weight
    y -= 26
    _label(c, "By bin", M, y)
    y -= 8
    # The check panel below is pinned to the foot of the page: with every bin listed, the rows close up to fit
    qr = 104
    base = M + 14
    panel_top = base + qr + 30
    shown = cert.streams[:7]
    row = min(20.0, (y - panel_top - 20) / max(len(shown), 1))
    for s in shown:
        title_txt, colour = BINS.get(s["stream_key"], (s["stream_key"].capitalize(), RULE_2))
        y -= row
        c.setFillColor(colour)
        c.rect(M, y - 1, 9, 9, stroke=0, fill=1)
        c.setFillColor(INK)
        c.setFont(DISPLAY_SEMI, 10.5)
        c.drawString(M + 18, y, title_txt)
        c.setFont(SERIF, 10)
        c.setFillColor(MUTED)
        c.drawString(M + 120, y, s.get("stream_name", ""))
        c.setFont(SERIF_SEMI, 10.5)
        c.setFillColor(INK)
        c.drawRightString(W - M, y, kg(int(s["weight_g"])))
        _rule(c, y - min(7, row * 0.35), 0.4, RULE)

    # The check panel: QR, link, ID, and the plain statement of what this is
    _rule(c, panel_top, 3.5)
    _label(c, "Check this certificate", M, panel_top - 16, color=INK)
    widget = qr_widget(url)
    x0, y0, x1, y1 = widget.getBounds()
    d = Drawing(qr, qr, transform=[qr / (x1 - x0), 0, 0, qr / (y1 - y0), 0, 0])
    d.add(widget)
    renderPDF.draw(d, c, M, base)
    c.linkURL(url, (M, base, M + qr, base + qr), relative=0, thickness=0)

    tx = M + qr + 22
    tw = W - M - tx
    small = ParagraphStyle("small", fontName=SERIF, fontSize=8.5, leading=11.5, textColor=INK_2)
    fine = ParagraphStyle("fine", fontName=SERIF, fontSize=7.8, leading=10.4, textColor=MUTED)
    ty = base + qr
    ty = _para(c, "Scan the code, or open this address, to see this certificate's status on Trash2Cash:", small,
               tx, ty, tw)  # fmt: skip
    link = ParagraphStyle("link", fontName=SERIF_SEMI, fontSize=8.5, leading=11.5, textColor=INK, wordWrap="CJK")
    ty = _para(c, escape(url), link, tx, ty - 3, tw)
    c.linkURL(url, (tx, ty, tx + tw, ty + 24), relative=0, thickness=0)
    ty -= 12
    c.setFont(DISPLAY_SEMI, 8)
    c.setFillColor(INK)
    c.drawString(tx, ty, f"CERTIFICATE ID  {cert.code}", charSpace=0.6)
    c.drawRightString(W - M, ty, f"ISSUED  {short_date(issued).upper()}", charSpace=0.6)
    _para(c, escape(STATEMENT), fine, tx, ty - 6, tw)

    c.setFont(SERIF_ITALIC, 7.5)
    c.setFillColor(MUTED)
    c.drawCentredString(W / 2, M - 16, "Issued by the Trash2Cash recycling platform. Malaysian bin colours as used "
                        "by local councils.")  # fmt: skip

    if cert.revoked_at is not None:  # a revoked certificate can still be downloaded, but says so across the page
        c.saveState()
        c.translate(W / 2, H / 2)
        c.rotate(28)
        c.setStrokeColor(ERROR)
        c.setFillColor(ERROR)
        c.setLineWidth(3)
        c.rect(-170, -34, 340, 68, stroke=1, fill=0)
        c.setFont(DISPLAY, 44)
        c.drawCentredString(0, -15, "REVOKED")
        c.restoreState()

    c.showPage()
    c.save()
    return buf.getvalue()
