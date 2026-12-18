from io import BytesIO

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph, Spacer, Table, TableStyle

from .pdf import _esc


def _styles():
    body = ParagraphStyle(
        "thermal-body", fontName="Helvetica", fontSize=8, leading=10,
        textColor=colors.black,
    )
    title = ParagraphStyle(
        "thermal-title", parent=body, fontName="Helvetica-Bold", fontSize=12,
        leading=14,
    )
    header = ParagraphStyle(
        "thermal-header", parent=body, fontName="Helvetica-Bold", fontSize=9,
        leading=11,
    )
    muted = ParagraphStyle(
        "thermal-muted", parent=body, fontSize=7, leading=9,
        textColor=colors.HexColor("#444444"),
    )
    return body, title, header, muted


def _item_markup(item, short):
    title = item.get("exercise_title") or item.get("title") or ""
    content = item.get("content") or ""
    if short:
        description = []
        if title:
            description.append(f"<b>{_esc(title)}</b>")
        if content:
            description.append(_esc(content))
        description_text = "<br/>".join(description) or "—"
        material = _esc(item.get("media")) or "—"
        remarks = _esc(item.get("remarks")) or "—"
        return (
            f"<b>Beschreibung:</b><br/>{description_text}<br/>"
            f"<b>Material:</b><br/>{material}<br/>"
            f"<b>Bemerkungen:</b><br/>{remarks}"
        )

    lines = []
    if title:
        lines.append(f"<b>{_esc(title)}</b>")
    if content:
        lines.append(_esc(content))
    lines.append(f"<b>Zeit:</b> {item.get('duration_minutes') or 0} min")
    if item.get("location"):
        lines.append(f"<b>Ort:</b> {_esc(item['location'])}")
    if item.get("laps") is not None:
        lines.append(f"<b>Bahnen:</b> {_esc(str(item['laps']))}")
    if item.get("distance_m") is not None:
        distance = f"{item['distance_m']:g}".replace(".", ",")
        lines.append(f"<b>Strecke:</b> {distance} m")
    lines.append(f"<b>Material:</b> {_esc(item.get('media')) or '—'}")
    lines.append(f"<b>Bemerkungen:</b> {_esc(item.get('remarks')) or '—'}")
    return "<br/>".join(lines)


def _item_block(item, available_width, body, short):
    table = Table(
        [[Paragraph(_item_markup(item, short), body)]],
        colWidths=[available_width],
    )
    table.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 2 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5 * mm),
        ("LINEBELOW", (0, 0), (-1, -1), 0.35, colors.HexColor("#777777")),
    ]))
    return table


def render_thermal_pdf(course, plans_with_items, width_mm=55, short=False, single_plan=False):
    if width_mm not in (55, 80, "a4"):
        raise ValueError("Ungültige Exportbreite.")
    body, title_style, header_style, muted_style = _styles()
    page_width = A4[0] if width_mm == "a4" else width_mm * mm
    margin = 3 * mm
    available_width = page_width - 2 * margin
    flowables = []

    def add_paragraph(text, style=body, after=1.5 * mm):
        flowables.append(Paragraph(_esc(text), style))
        flowables.append(Spacer(1, after))

    if single_plan:
        if not plans_with_items:
            return b""
        plan, items, le_full, _le_short = plans_with_items[0]
        add_paragraph(plan["title"] or plan["theme"] or "Trainingsplan", title_style, 2 * mm)
        if plan["theme"] and plan["theme"] != plan["title"]:
            add_paragraph(plan["theme"], header_style)
        if not short:
            total = sum(item["duration_minutes"] for item in items)
            meta = f"Zeit: {total} min"
            if le_full:
                meta += f" · {le_full}"
            add_paragraph(meta, muted_style)
    else:
        course_title = course["title"]
        if course["course_year"]:
            course_title += f" · {course['course_year']}"
        add_paragraph(course_title, title_style, 3 * mm)
        if not plans_with_items:
            add_paragraph("Keine Trainingspläne vorhanden.", muted_style)
        for index, (plan, items, le_full, _le_short) in enumerate(plans_with_items):
            if index:
                flowables.append(Spacer(1, 4 * mm))
            add_paragraph(plan["theme"] or plan["title"] or "Trainingsplan", header_style, 1 * mm)
            if plan["title"] and plan["title"] != plan["theme"]:
                add_paragraph(plan["title"], muted_style)
            if not short:
                total = sum(item["duration_minutes"] for item in items)
                meta = f"Zeit: {total} min"
                if le_full:
                    meta += f" · {le_full}"
                add_paragraph(meta, muted_style)
            for item in items:
                flowables.append(_item_block(item, available_width, body, short))
                flowables.append(Spacer(1, 1.5 * mm))
            if not items:
                add_paragraph("Keine Einträge.", muted_style)
        return _build_pdf(flowables, page_width, margin, available_width, course_title)

    for item in items:
        flowables.append(_item_block(item, available_width, body, short))
        flowables.append(Spacer(1, 1.5 * mm))
    if not items:
        add_paragraph("Keine Einträge.", muted_style)
    course_label = " ".join(
        part for part in (course["title"], course["course_year"]) if part
    )
    if course_label:
        add_paragraph(course_label, muted_style)
    return _build_pdf(flowables, page_width, margin, available_width, plan["title"])


def _build_pdf(flowables, page_width, margin, available_width, title):
    heights = []
    content_height = 0
    for flowable in flowables:
        _width, height = flowable.wrap(available_width, 10000 * mm)
        heights.append(height)
        content_height += height
    page_height = max(120 * mm, content_height + 2 * margin)
    buffer = BytesIO()
    pdf = canvas.Canvas(buffer, pagesize=(page_width, page_height))
    pdf.setTitle(title or "Schwimmplaner Thermo-Export")
    pdf.setAuthor("Schwimmplaner")
    y = page_height - margin
    for flowable, height in zip(flowables, heights):
        y -= height
        flowable.drawOn(pdf, margin, y)
    pdf.showPage()
    pdf.save()
    return buffer.getvalue()
