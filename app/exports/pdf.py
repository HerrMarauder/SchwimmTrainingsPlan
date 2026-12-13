from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas as pdfcanvas
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from ..helpers import format_le, le_exact, le_rounded


class FooterCanvas(pdfcanvas.Canvas):
    def __init__(self, *args, footer_left: str = "", footer_center: str = "", **kwargs):
        super().__init__(*args, **kwargs)
        self._saved_page_states = []
        self._footer_left = footer_left
        self._footer_center = footer_center

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            self._draw_footer(total)
            super().showPage()
        super().save()

    def _draw_footer(self, total: int):
        self.setFont("Helvetica", 8)
        self.setFillColor(colors.HexColor("#444444"))
        width = self._pagesize[0]
        self.drawString(12 * mm, 7 * mm, self._footer_left)
        if self._footer_center:
            # Kursname mittig in der Fusszeile aller Plan-Exporte
            self.drawCentredString(width / 2, 7 * mm, self._footer_center)
        self.drawRightString(width - 12 * mm, 7 * mm, f"{self._pageNumber}/{total}")


def _theme_label(plan) -> str:
    # Theorie-Einheiten im Export kenntlich machen
    theme = plan["theme"] or plan["title"]
    if plan["unit_type"] == "theorie":
        theme += " (Theorie)"
    return theme


def render_plan_pdf(plan, items, le_label: str = "", footer_center: str = "") -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=16 * mm,
        title=plan["title"],
        author="Schwimmplaner",
    )
    total = sum(i["duration_minutes"] for i in items)
    theme = _theme_label(plan)

    body = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12)
    head = ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=10, leading=13)
    muted = ParagraphStyle(
        "muted", fontName="Helvetica", fontSize=8, leading=10,
        textColor=colors.HexColor("#555555"), spaceBefore=1, spaceAfter=6,
    )

    def p(text, style=body):
        return Paragraph(_esc(text), style)

    def p_markup(text, style=body):
        # Fuer vorformatiertes Markup: Teile sind bereits escaped
        return Paragraph(text, style)

    header_line = Table(
        [[
            p(f"Zeit: {total} min", head),
            p(f"Thema: {theme}", head),
            p(le_label, head),
        ]],
        colWidths=[45 * mm, 130 * mm, 98 * mm],
    )
    header_line.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
            ]
        )
    )

    data = [
        [
            p("Zeit", body),
            p("Inhalte / Übung", body),
            p("Ort", body),
            p("Medien / Hilfsmittel", body),
            p("Bemerkungen", body),
        ]
    ]
    for item in items:
        content_lines = []
        ex_title = item["exercise_title"] or item["title"]
        if ex_title:
            content_lines.append(f"<b>{_esc(ex_title)}</b>")
        if item["content"]:
            content_lines.append(_esc(item["content"]))
        data.append(
            [
                p(f"{item['duration_minutes']} min"),
                p_markup("<br/>".join(content_lines)),
                p(item["location"]),
                p(item["media"]),
                p(item["remarks"]),
            ]
        )

    col_widths = [22 * mm, 118 * mm, 38 * mm, 45 * mm, 50 * mm]
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                ("BOX", (0, 0), (-1, -1), 1.0, colors.black),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )

    sub_parts = []
    if plan["title"] and plan["title"] != theme:
        sub_parts.append(plan["title"])
    if plan["plan_date"]:
        sub_parts.append(plan["plan_date"])
    story = [header_line]
    if sub_parts:
        story.append(Paragraph(_esc(" · ".join(sub_parts)), muted))
    story.append(Spacer(1, 4 * mm))
    story.append(table)
    # Fusszeile: nur Kursname (+ Jahr) mittig und Seitenzahlen rechts;
    # die linke Theme-Wiederholung entfaellt
    doc.build(
        story,
        canvasmaker=lambda *a, **kw: FooterCanvas(*a, footer_center=footer_center, **kw),
    )
    return buf.getvalue()


def _esc(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )


def render_course_pdf(course, plans_with_items) -> bytes:
    """plans_with_items: Liste von (plan, items, plan_number). Eine Seite je Übungseinheit."""
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=16 * mm,
        title=f"{course['title']} – Gesamtplan",
        author="Schwimmplaner",
    )
    body = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12)
    body_bold = ParagraphStyle("bodyb", parent=body, fontName="Helvetica-Bold")
    title_style = ParagraphStyle(
        "title", fontName="Helvetica-Bold", fontSize=14, leading=18, spaceAfter=2
    )
    muted = ParagraphStyle(
        "muted", fontName="Helvetica", fontSize=8, leading=10,
        textColor=colors.HexColor("#555555"), spaceBefore=1, spaceAfter=6,
    )

    def p(text, style=body):
        return Paragraph(_esc(text), style)

    def p_markup(text, style=body):
        # Fuer vorformatiertes Markup: Teile sind bereits escaped
        return Paragraph(text, style)

    story = [Paragraph(_esc(course["title"]), title_style), Spacer(1, 3 * mm)]

    # LE-Angaben wie in der App: exakt/gerundet je Kurseinstellung,
    # Summenzeile und Theorie-Anteil separat
    pref = course["le_preference"]
    le_minutes = course["le_minutes"] or 45

    def _le_cells(minutes, style):
        cells = []
        if pref in ("both", "exact"):
            cells.append(p(f"{format_le(le_exact(minutes, le_minutes))} LE", style))
        if pref in ("both", "rounded"):
            rounded = le_rounded(minutes, le_minutes, course["le_tolerance"])
            cells.append(p(f"{rounded} LE" if rounded is not None else "außerhalb Toleranz", style))
        return cells

    header = [p("LE", body_bold), p("Thema", body_bold), p("Zeitansatz", body_bold)]
    if pref in ("both", "exact"):
        header.append(p("LE exakt", body_bold))
    if pref in ("both", "rounded"):
        header.append(p("LE gerundet", body_bold))
    gesamt = [header]
    total_minutes = 0
    theory_minutes = 0
    for plan, items, le_full, le_short in plans_with_items:
        minutes = sum(i["duration_minutes"] for i in items)
        total_minutes += minutes
        if plan["unit_type"] == "theorie":
            theory_minutes += minutes
        theme = _theme_label(plan)
        gesamt.append(
            [p(le_short), p(theme), p(f"{minutes} min"), *_le_cells(minutes, body)]
        )
    gesamt.append(
        [
            p("Summe", body_bold),
            p(""),
            p(f"{total_minutes} min", body_bold),
            *_le_cells(total_minutes, body_bold),
        ]
    )
    col_widths = [25 * mm, 190 * mm, 30 * mm]
    if pref in ("both", "exact"):
        col_widths[1] -= 30 * mm
        col_widths.append(30 * mm)
    if pref in ("both", "rounded"):
        col_widths[1] -= 30 * mm
        col_widths.append(30 * mm)
    gesamt_table = Table(gesamt, colWidths=col_widths, repeatRows=1)
    gesamt_table.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                ("BOX", (0, 0), (-1, -1), 1.0, colors.black),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    story.append(Paragraph("Gesamtplan", ParagraphStyle(
        "h2", parent=body_bold, fontSize=12, spaceBefore=4, spaceAfter=4)))
    story.append(gesamt_table)
    if theory_minutes:
        theory_note = (
            f"davon Theorie: {theory_minutes} Minuten"
            f" ({format_le(le_exact(theory_minutes, le_minutes))} LE exakt"
        )
        if pref in ("both", "rounded"):
            rounded = le_rounded(theory_minutes, le_minutes, course["le_tolerance"])
            theory_note += f", {rounded} LE gerundet" if rounded is not None else ", außerhalb Toleranz"
        theory_note += ")"
        story.append(Paragraph(_esc(theory_note), muted))

    for plan, items, le_full, le_short in plans_with_items:
        total = sum(i["duration_minutes"] for i in items)
        theme = _theme_label(plan)
        story.append(PageBreak())
        header_line = Table(
            [[
                p(f"Zeit: {total} min", body_bold),
                p(f"Thema: {theme}", body_bold),
                p(le_full, body_bold),
            ]],
            colWidths=[45 * mm, 130 * mm, 98 * mm],
        )
        header_line.setStyle(
            TableStyle(
                [
                    ("LEFTPADDING", (0, 0), (-1, -1), 0),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 4),
                    ("TOPPADDING", (0, 0), (-1, -1), 0),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
                    ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                ]
            )
        )
        data = [
            [
                p("Zeit", body),
                p("Inhalte / Übung", body),
                p("Ort", body),
                p("Medien / Hilfsmittel", body),
                p("Bemerkungen", body),
            ]
        ]
        for item in items:
            content_lines = []
            ex_title = item["exercise_title"] or item["title"]
            if ex_title:
                content_lines.append(f"<b>{_esc(ex_title)}</b>")
            if item["content"]:
                content_lines.append(_esc(item["content"]))
            data.append(
                [
                    p(f"{item['duration_minutes']} min"),
                    p_markup("<br/>".join(content_lines)),
                    p(item["location"]),
                    p(item["media"]),
                    p(item["remarks"]),
                ]
            )
        table = Table(
            data, colWidths=[22 * mm, 118 * mm, 38 * mm, 45 * mm, 50 * mm], repeatRows=1
        )
        table.setStyle(
            TableStyle(
                [
                    ("GRID", (0, 0), (-1, -1), 0.5, colors.black),
                    ("BOX", (0, 0), (-1, -1), 1.0, colors.black),
                    ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e8e8e8")),
                    ("VALIGN", (0, 0), (-1, -1), "TOP"),
                    ("LEFTPADDING", (0, 0), (-1, -1), 5),
                    ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                    ("TOPPADDING", (0, 0), (-1, -1), 5),
                    ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ]
            )
        )
        story.append(header_line)
        sub_parts = []
        if plan["title"] and plan["title"] != theme:
            sub_parts.append(plan["title"])
        if plan["plan_date"]:
            sub_parts.append(plan["plan_date"])
        if sub_parts:
            story.append(Paragraph(_esc(" · ".join(sub_parts)), muted))
        story.append(Spacer(1, 4 * mm))
        story.append(table)

    # Fusszeile: Kursname (+ Jahr) mittig, Seitenzahlen rechts, links nichts
    footer_center = " ".join(
        part for part in (course["title"], course["course_year"] if "course_year" in course.keys() else "") if part
    )
    doc.build(
        story,
        canvasmaker=lambda *a, **kw: FooterCanvas(*a, footer_center=footer_center, **kw),
    )
    return buf.getvalue()
