from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


def render_plan_xlsx(plan, items, plan_number: int = 1) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Trainingsplan"

    total = sum(i["duration_minutes"] for i in items)
    theme = plan["theme"] or plan["title"]

    header_fill = PatternFill("solid", fgColor="E8E8E8")
    bold = Font(bold=True)
    thin = Side(style="thin", color="000000")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap_top = Alignment(wrap_text=True, vertical="top")

    ws["A1"] = f"Zeit: {total} Min"
    ws["B1"] = f"Thema: {theme}"
    ws["C1"] = f"Übungseinheit: Nr. {plan_number}"
    for cell in ("A1", "B1", "C1"):
        ws[cell].font = bold

    sub_parts = []
    if plan["title"] and plan["title"] != theme:
        sub_parts.append(plan["title"])
    if plan["plan_date"]:
        sub_parts.append(plan["plan_date"])
    if sub_parts:
        ws["A2"] = " · ".join(sub_parts)

    header_row = 4
    headers = ["Zeit", "Inhalte / Übung", "Ort", "Medien / Hilfsmittel", "Bemerkungen"]
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=header_row, column=col, value=h)
        cell.font = bold
        cell.fill = header_fill
        cell.border = border
        cell.alignment = wrap_top

    widths = [8, 70, 26, 32, 40]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    r = header_row + 1
    for item in items:
        ex_title = item["exercise_title"] or item["title"]
        content = "\n".join(part for part in [ex_title, item["content"]] if part)
        values = [
            item["duration_minutes"],
            content,
            item["location"],
            item["media"],
            item["remarks"],
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=r, column=col, value=value)
            cell.border = border
            cell.alignment = wrap_top
        r += 1

    footer_row = r + 1
    ws.cell(row=footer_row, column=1, value=theme).font = Font(bold=True)
    ws.cell(row=footer_row, column=5, value=f"{plan_number}/{plan_number}").alignment = Alignment(horizontal="right")

    ws.freeze_panes = f"A{header_row + 1}"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
