"""ReportLab helpers. DejaVu Sans is used when present so the rupee sign renders."""
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A3, A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from app.core.config import get_settings
from app.utils.decimals import plain
from app.utils.words import amount_in_words

FONT_DIR = Path("/usr/share/fonts/truetype/dejavu")
if (FONT_DIR / "DejaVuSans.ttf").exists():
    pdfmetrics.registerFont(TTFont("Body", FONT_DIR / "DejaVuSans.ttf"))
    pdfmetrics.registerFont(TTFont("Bold", FONT_DIR / "DejaVuSans-Bold.ttf"))
    FONT, BOLD, RUPEE = "Body", "Bold", "₹"
else:
    FONT, BOLD, RUPEE = "Helvetica", "Helvetica-Bold", "Rs. "


def style(size=8, bold=False, align=0):
    return ParagraphStyle("s", fontName=BOLD if bold else FONT, fontSize=size, leading=size * 1.35, alignment=align)


def para(text, size=8, bold=False, align=0):
    return Paragraph(escape(str(text)).replace("\n", "<br/>"), style(size, bold, align))


def inr(value) -> str:
    """Indian digit grouping: 1234567.5 -> 12,34,567.50"""
    sign = "-" if value < 0 else ""
    whole, paise = f"{abs(value):.2f}".split(".")
    head, tail = whole[:-3], whole[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return f"{sign}{','.join([*groups, tail])}.{paise}"


GRID = TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#94a3b8")),
                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e2e8f0")),
                   ("VALIGN", (0, 0), (-1, -1), "TOP")])


def build(story: list, pagesize=A4) -> bytes:
    buffer = BytesIO()
    SimpleDocTemplate(buffer, pagesize=pagesize, leftMargin=10 * mm, rightMargin=10 * mm,
                      topMargin=10 * mm, bottomMargin=10 * mm).build(story)
    return buffer.getvalue()


def invoice_pdf(invoice, order_number: str) -> bytes:
    s = get_settings()
    width = A4[0] - 20 * mm
    seller = (f"{s.factory_name}\n{s.factory_address}\nGSTIN: {s.factory_gstin} (DUMMY - demo only)\n"
              f"State: {s.factory_state} (code {s.factory_state_code})")
    meta = (f"Invoice No: {invoice.invoice_number}\nFinancial year: {invoice.financial_year}\n"
            f"Invoice date: {invoice.invoice_date:%d-%m-%Y}\nDue date: {invoice.due_date:%d-%m-%Y}\n"
            f"Order: {order_number}")
    buyer = (f"Bill to: {invoice.customer_name}\n{invoice.customer_address}\n"
             f"GSTIN: {invoice.customer_gstin + ' (DUMMY - demo only)' if invoice.customer_gstin else 'Unregistered'}\n"
             f"Place of supply: {invoice.place_of_supply} (code {invoice.place_of_supply_code})")
    supply = "Inter-state supply (IGST)" if invoice.is_interstate else "Intra-state supply (CGST + SGST)"
    title = "TAX INVOICE" + (" - CANCELLED" if invoice.status == "CANCELLED" else "")
    head = Table([[para(seller, 9), para(meta, 9)], [para(buyer, 9), para(supply, 9)]],
                 colWidths=[width * 0.62, width * 0.38])
    head.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey), ("VALIGN", (0, 0), (-1, -1), "TOP")]))

    header = ["#", "Description", "HSN", "Qty", f"Rate ({RUPEE.strip()})", "Taxable", "CGST", "SGST", "IGST", "Total"]
    rows = [[para(h, 7, True) for h in header]]
    full = invoice.items[0].gst_rate_pct
    half_rate = 0 * full if invoice.is_interstate else full / 2
    igst_rate = full if invoice.is_interstate else 0 * full
    for n, line in enumerate(invoice.items, 1):
        cells = [n, line.description, line.hsn_code, f"{plain(line.quantity)} {line.uom}", inr(line.rate),
                 inr(line.taxable_amount),
                 f"{inr(line.cgst_amount)}\n@{plain(half_rate)}%",
                 f"{inr(line.sgst_amount)}\n@{plain(half_rate)}%",
                 f"{inr(line.igst_amount)}\n@{plain(igst_rate)}%",
                 inr(line.total_amount)]
        rows.append([para(c, 7, align=0 if i < 3 else 2) for i, c in enumerate(cells)])
    fractions = [0.03, 0.17, 0.07, 0.09, 0.09, 0.12, 0.10, 0.10, 0.10, 0.13]
    lines = Table(rows, colWidths=[width * f for f in fractions], repeatRows=1)
    lines.setStyle(GRID)

    totals = [("Taxable amount", invoice.taxable_amount), ("CGST", invoice.cgst_amount),
              ("SGST", invoice.sgst_amount), ("IGST", invoice.igst_amount), ("Invoice total", invoice.total_amount)]
    total_table = Table([[para(k, 9, True), para(f"{RUPEE}{inr(v)}", 9, k == "Invoice total", 2)] for k, v in totals],
                        colWidths=[width * 0.22, width * 0.2], hAlign="RIGHT")
    total_table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.grey)]))
    story = [para(title, 15, True, 1), Spacer(1, 4 * mm), head, Spacer(1, 4 * mm), lines, Spacer(1, 3 * mm),
             total_table, Spacer(1, 4 * mm), para(f"Amount in words: {amount_in_words(invoice.total_amount)}", 9, True),
             para(f"Payment terms: payment due within {invoice.payment_terms_days} days of the invoice date.", 9),
             para("Reverse charge: No", 9), Spacer(1, 12 * mm), para(f"For {s.factory_name}", 9, align=2),
             Spacer(1, 10 * mm), para("Authorised signatory", 9, align=2), Spacer(1, 6 * mm),
             para("Demonstration document with fictional GSTINs. Not registered with or filed to the GST portal.", 7)]
    return build(story)


def table_pdf(title: str, subtitle: str, headings: list[str], rows: list[list[str]], numeric: list[bool],
              note: str) -> bytes:
    pagesize = landscape(A3 if len(headings) > 10 else A4)
    width = pagesize[0] - 20 * mm
    size = 6.5 if len(headings) > 10 else 7.5
    data = [[para(h, size, True) for h in headings]]
    data += [[para(c, size, align=2 if numeric[i] else 0) for i, c in enumerate(row)] for row in rows]
    # Column widths follow the longest content so numbers do not wrap needlessly.
    weights = [max(6, min(26, max(len(str(r[i])) for r in [headings, *rows]))) for i in range(len(headings))]
    table = Table(data, colWidths=[width * w / sum(weights) for w in weights], repeatRows=1)
    table.setStyle(GRID)
    story = [para(get_settings().factory_name, 12, True), para(title, 11, True), para(subtitle, 8),
             Spacer(1, 3 * mm), table if rows else para("No transactions in this period.", 9)]
    if note:
        story += [Spacer(1, 3 * mm), para(note, 7)]
    return build(story, pagesize)
