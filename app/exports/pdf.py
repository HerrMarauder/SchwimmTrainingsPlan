from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Table, TableStyle


def render_plan_pdf(plan, items) -> bytes:
    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=12 * mm,
        bottomMargin=12 * mm,
        title=plan["title"],
        author="Schwimmplaner",
    )
    total = sum(i["duration_minutes"] for i in items)
    theme = plan["theme"] or ""

    body = ParagraphStyle("body", fontName="Helvetica", fontSize=9, leading=12)
    body_bold = ParagraphStyle("bodyb", parent=body, fontName="Helvetica-Bold")
    header = ParagraphStyle("hdr", parent=body, fontName="Helvetica-Bold", fontSize=10)
    title_style = ParagraphStyle(
        "title", fontName="Helvetica-Bold", fontSize=14, leading=18, spaceAfter=2
    )
    sub_style = ParagraphStyle(
        "sub", fontName="Helvetica", fontSize=10, leading=13, spaceAfter=8, textColor=colors.HexColor("#444444")
    )

    def p(text, style=body):
        return Paragraph(_esc(text), style)

    data = [
        [
            p(f"Zeit<br/>{total} Min.", header),
            p(f"Thema<br/>{theme}", header),
            p("Inhalte / Übung", header),
            p("Ort", header),
            p("Medien / Hilfsmittel", header),
            p("Bemerkungen", header),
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
                p(f"{item['duration_minutes']} Min."),
                p(item["title"] if item["title"] != ex_title else ""),
                p("<br/>".join(content_lines)),
                p(item["location"]),
                p(item["media"]),
                p(item["remarks"]),
            ]
        )

    col_widths = [28 * mm, 38 * mm, 88 * mm, 32 * mm, 34 * mm, 45 * mm]
    table = Table(data, colWidths=col_widths, repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2c5f8a")),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("GRID", (0, 0), (-1, -1), 0.6, colors.HexColor("#9aa5b1")),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#eef2f6")]),
            ]
        )
    )

    sub_text = plan["course_title"]
    if plan["plan_date"]:
        sub_text += f"  |  {plan['plan_date']}"
    story = [
        Paragraph(_esc(plan["title"]), title_style),
        Paragraph(_esc(sub_text), sub_style),
        table,
    ]
    doc.build(story)
    return buf.getvalue()


def _esc(text: str) -> str:
    return (
        (text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )
