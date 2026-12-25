"""The distribution report as .xlsx (summary + one sheet per location) and as a PDF
to print: one page per location and level, with a signature line. No prices."""

import io
from decimal import Decimal
from xml.sax.saxutils import escape

from openpyxl import Workbook
from openpyxl.styles import Font
from openpyxl.worksheet.worksheet import Worksheet
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import (
    Flowable,
    KeepTogether,
    PageBreak,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    Table,
    TableStyle,
)

from app.models import DistributionGroup, DistributionReport
from app.services.order_export import (
    BOLD,
    QTY_FMT,
    SECTION_FILL,
    TITLE,
    _header,
    _sheet_name,
    _widths,
)

STATUS = {"complete": "", "short": "Short", "not_received": "Not received"}
BRAND = colors.HexColor("#8B1E24")  # brand crimson (docs/brain/theme.md)
TINT = colors.HexColor("#F2EDE4")
STONE = colors.HexColor("#E6E1D8")
MUTED = colors.HexColor("#575D68")


def title_of(report: DistributionReport) -> str:
    return f"Distribution: {report.semester_name}, week {report.week_no}"


def subtitle_of(report: DistributionReport) -> str:
    parts = []
    if report.purchase_order_number:
        parts.append(f"PO-{report.purchase_order_number} {report.supplier_name or ''}")
    parts.append(", ".join(o.program_name for o in report.orders))
    if report.partial:
        parts.append("PARTIAL DELIVERY: more packs are still expected")
    return " · ".join(p.strip() for p in parts if p.strip())


def courses_of(group: DistributionGroup) -> str:
    people = "portions" if group.is_event else "students"
    return "; ".join(f"{c.name} ({c.count} {people})" for c in group.courses)


def qty_text(qty: Decimal, unit: str) -> str:
    """Same friendly units as the screens: g → kg, ml → l, piece → pcs."""
    big = {"g": "kg", "ml": "l"}
    if unit in big and abs(qty) >= 1000:
        qty, unit = qty / 1000, big[unit]
    text = f"{qty:,.3f}".rstrip("0").rstrip(".")
    return f"{text} {'pcs' if unit == 'piece' else unit}".strip()


def build_distribution_workbook(report: DistributionReport) -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "Summary"
    ws["A1"], ws["A1"].font = title_of(report), TITLE
    ws["A2"] = subtitle_of(report)
    ws["A3"] = "Quantities in base units (g, ml, piece)."
    _header(ws, 5, ["Location", "Level / event", "Courses", "Items", "Items short"])
    row = 6
    for loc in report.locations:
        for g in loc.groups:
            short = sum(r.short > 0 for r in g.rows)
            values: list[str | float] = [
                loc.location_name,
                g.label,
                courses_of(g),
                len(g.rows),
                short,
            ]
            for c, v in enumerate(values, start=1):
                ws.cell(row=row, column=c, value=v)
            row += 1
    _widths(ws, {1: 22, 2: 26, 3: 60})

    used = {"summary"}
    for loc in report.locations:
        sheet = wb.create_sheet(_sheet_name(loc.location_name, used))
        _location_sheet(sheet, report, loc.location_name)
        titles = [
            "Level / event",
            "Code",
            "Item",
            "Unit",
            "Needed",
            "From stock",
            "From delivery",
            "Short",
            "Status",
        ]
        _header(sheet, 4, titles)
        row = 5
        for g in loc.groups:
            _section(sheet, row, f"{g.label}: {courses_of(g)}", len(titles))
            row += 1
            for r in g.rows:
                values = [g.label, r.item_code, r.item_name, r.unit]
                values += [
                    float(q) for q in (r.needed, r.from_stock, r.from_delivery, r.short)
                ]
                values.append(STATUS[r.status])
                for c, v in enumerate(values, start=1):
                    cell = sheet.cell(row=row, column=c, value=v)
                    if isinstance(v, float):
                        cell.number_format = QTY_FMT
                if r.short > 0:
                    sheet.cell(row=row, column=8).font = Font(bold=True, color="8B1E24")
                row += 1
        if loc.leftovers:
            _section(sheet, row, "Return to storage", len(titles))
            row += 1
            for x in loc.leftovers:
                values = ["Storage", x.item_code, x.item_name, x.unit]
                for c, v in enumerate(values, start=1):
                    sheet.cell(row=row, column=c, value=v)
                cell = sheet.cell(row=row, column=7, value=float(x.qty))
                cell.number_format = QTY_FMT
                row += 1
        _widths(sheet, {1: 22, 3: 36, 7: 14, 9: 14})
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _location_sheet(ws: Worksheet, report: DistributionReport, name: str) -> None:
    ws["A1"], ws["A1"].font = f"{name}: week {report.week_no}", TITLE
    ws["A2"] = subtitle_of(report)


def _section(ws: Worksheet, row: int, text: str, cols: int) -> None:
    ws.cell(row=row, column=1, value=text).font = BOLD
    for c in range(1, cols + 1):
        ws.cell(row=row, column=c).fill = SECTION_FILL


# --- PDF -------------------------------------------------------------------------
H1 = ParagraphStyle("h1", fontName="Helvetica-Bold", fontSize=16, leading=20)
H2 = ParagraphStyle(
    "h2", fontName="Helvetica-Bold", fontSize=13, leading=17, textColor=BRAND
)
BODY = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12)
SMALL = ParagraphStyle("small", parent=BODY, textColor=MUTED)
HEAD = ParagraphStyle("head", parent=BODY, fontName="Helvetica-Bold")
RIGHT = ParagraphStyle("right", parent=BODY, alignment=2)
RIGHT_HEAD = ParagraphStyle("righthead", parent=HEAD, alignment=2)
ALERT = ParagraphStyle(
    "alert", parent=RIGHT, fontName="Helvetica-Bold", textColor=BRAND
)


def _p(text: str, style: ParagraphStyle = BODY) -> Paragraph:
    # Names come from users: escape them, and keep to what the built-in font can draw.
    safe = text.encode("cp1252", "replace").decode("cp1252")
    return Paragraph(escape(safe), style)


def _table(rows: list[list[Paragraph]], widths: list[float]) -> Table:
    table = Table(rows, colWidths=[w * inch for w in widths], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), TINT),
                ("LINEBELOW", (0, 0), (-1, -1), 0.5, STONE),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return table


def _signature() -> KeepTogether:
    line = "_" * 34
    return KeepTogether(
        [Spacer(1, 0.4 * inch), _p(f"Received by {line}    Date {'_' * 16}")]
    )


def build_distribution_pdf(report: DistributionReport) -> bytes:
    pages: list[list[Flowable]] = []
    for loc in report.locations:
        top: list[Flowable] = [
            _p(loc.location_name, H1),
            _p(title_of(report), SMALL),
            _p(subtitle_of(report), SMALL),
            Spacer(1, 0.15 * inch),
        ]
        for g in loc.groups:
            rows = [
                [_p("Item", HEAD)]
                + [
                    _p(t, RIGHT_HEAD)
                    for t in ("Needed", "From stock", "From delivery", "Short")
                ]
            ]
            for r in g.rows:
                short = "–"
                if r.short > 0:
                    short = qty_text(r.short, r.unit)
                    if r.status == "not_received":
                        short += " (not received)"
                rows.append(
                    [
                        _p(f"{r.item_name} ({r.item_code})"),
                        _p(qty_text(r.needed, r.unit), RIGHT),
                        _p(qty_text(r.from_stock, r.unit), RIGHT),
                        _p(qty_text(r.from_delivery, r.unit), RIGHT),
                        _p(short, ALERT if r.short > 0 else RIGHT),
                    ]
                )
            pages.append(
                [
                    *top,
                    _p(g.label, H2),
                    _p(courses_of(g)),
                    Spacer(1, 0.1 * inch),
                    _table(rows, [2.9, 1.05, 1.05, 1.15, 1.15]),
                    _signature(),
                ]
            )
        if loc.leftovers:
            rows = [[_p("Item", HEAD), _p("Quantity", RIGHT_HEAD)]]
            rows += [
                [
                    _p(f"{x.item_name} ({x.item_code})"),
                    _p(qty_text(x.qty, x.unit), RIGHT),
                ]
                for x in loc.leftovers
            ]
            pages.append(
                [
                    *top,
                    _p("Return to storage", H2),
                    _p("Delivered beyond what the week needs."),
                    Spacer(1, 0.1 * inch),
                    _table(rows, [5.3, 2.0]),
                    _signature(),
                ]
            )
    story: list[Flowable] = []
    for i, page in enumerate(pages):
        if i:
            story.append(PageBreak())
        story.extend(page)
    if not story:
        story = [_p(title_of(report), H1), _p("Nothing to distribute.")]

    def footer(canvas: Canvas, doc: SimpleDocTemplate) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(MUTED)
        canvas.drawRightString(letter[0] - 0.6 * inch, 0.4 * inch, f"Page {doc.page}")
        canvas.restoreState()

    buf = io.BytesIO()
    SimpleDocTemplate(
        buf,
        pagesize=letter,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.6 * inch,
        bottomMargin=0.7 * inch,
        title=title_of(report),
    ).build(story, onFirstPage=footer, onLaterPages=footer)
    return buf.getvalue()
