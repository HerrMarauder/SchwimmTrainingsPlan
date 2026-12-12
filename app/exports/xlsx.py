from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter


def render_plan_xlsx(plan, items) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Trainingsplan"

    total = sum(i["duration_minutes"] for i in items)
    header_fill = PatternFill("solid", fgColor="2C5F8A")
    header_font = Font(bold=True, color="FFFFFF")
    alt_fill = PatternFill("solid", fgColor="EEF2F6")
    thin = Side(style="thin", color="9AA5B1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    wrap_top = Alignment(wrap_text=True, vertical="top")

    ws["A1"] = plan["title"]
    ws["A1"].font = Font(bold=True, size=14)
    sub = plan["course_title"] or ""
    if plan["plan_date"]:
        sub += f"  |  {plan['plan_date']}"
    ws["A2"] = sub

    headers = ["Zeit", "Thema", "Inhalte / Übung", "Ort", "Medien / Hilfsmittel", "Bemerkungen"]
    row = 4
    for col, h in enumerate(headers, start=1):
        cell = ws.cell(row=row, column=col, value=h if col > 1 else f"Zeit\n{total} Min.")
        cell.fill = header_fill
        cell.font = header_font
        cell.border = border
        cell.alignment = wrap_top
    if plan["theme"]:
        ws.cell(row=row, column=2, value=f"Thema\n{plan['theme']}")

    widths = [10, 24, 60, 22, 26, 32]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w

    r = row + 1
    for idx, item in enumerate(items):
        ex_title = item["exercise_title"] or item["title"]
        content = "\n".join(part for part in [ex_title, item["content"]] if part)
        values = [
            f"{item['duration_minutes']} Min.",
            item["title"] if item["title"] != ex_title else "",
            content,
            item["location"],
            item["media"],
            item["remarks"],
        ]
        for col, value in enumerate(values, start=1):
            cell = ws.cell(row=r, column=col, value=value)
            cell.border = border
            cell.alignment = wrap_top
            if idx % 2 == 1:
                cell.fill = alt_fill
        r += 1

    ws.freeze_panes = "A5"
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
