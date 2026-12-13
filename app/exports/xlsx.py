from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import column_index_from_string, get_column_letter, range_boundaries


THIN = Side(style="thin", color="000000")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)
BOTTOM = Border(bottom=THIN)
GRAY = PatternFill("solid", fgColor="D9D9D9")
NO_BORDER = Border()
CENTER = Alignment(wrap_text=True, vertical="center", horizontal="center")
CONTENT_ALIGN = Alignment(wrap_text=True, vertical="center", horizontal="center")
BOLD = Font(bold=True)
BOLD12 = Font(bold=True, size=12)
NORM12 = Font(size=12)
NORM11 = Font(size=11)


def _box_range(ws, ref):
    for row in ws[ref]:
        for cell in row:
            cell.border = BOX


def _merge(ws, ref, value, font, align, fill=None, border=BOX):
    ws.merge_cells(ref)
    first = ref.split(":")[0]
    ws[first] = value
    ws[first].font = font
    ws[first].alignment = align
    if fill:
        ws[first].fill = fill
    for row in ws[ref]:
        for cell in row:
            cell.border = border


def _page_setup(ws):
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = 9
    ws.page_margins.left = 0.24
    ws.page_margins.right = 0
    ws.page_margins.top = 0.2
    ws.page_margins.bottom = 0.39
    ws.page_margins.header = 0
    ws.page_margins.footer = 0


def _fit_one_page(ws, last_row: int, first_col: str = "B", last_col: str = "O"):
    # Druckbereit auf einer A4-Querseite: Skalierung explizit berechnen
    # (fitToPage wird von LibreOffice beim Drucken ignoriert). Freiflaeche
    # auf der Seite ist bewusst erlaubt, rueber Skalieren entfaellt (max 100 %).
    m = ws.page_margins
    printable_w = 11.69 - m.left - m.right - 0.05
    printable_h = 8.27 - m.top - m.bottom - 0.05
    width_px = 0
    for i in range(column_index_from_string(first_col), column_index_from_string(last_col) + 1):
        col = get_column_letter(i)
        dim = ws.column_dimensions.get(col)
        width_px += round(7 * (dim.width if dim is not None and dim.width else 8.43)) + 5
    natural_w = width_px / 96
    height_pt = 0.0
    for r in range(1, last_row + 1):
        dim = ws.row_dimensions.get(r)
        height_pt += dim.height if dim is not None and dim.height else 15.0
    natural_h = height_pt / 72
    scale = min(100, int(printable_w / natural_w * 100), int(printable_h / natural_h * 100))
    ws.page_setup.scale = max(10, scale)


def _apply_column_layout(ws):
    widths = {"A": 4.4, "B": 12.6, "L": 18.0, "M": 11.7, "N": 4.6, "O": 5.7}
    for col in "CDEFGHIJ":
        widths[col] = 9.1
    widths["K"] = 12.0
    for col, w in widths.items():
        ws.column_dimensions[col].width = w


def _item_content(item) -> str:
    ex_title = item["exercise_title"] or item["title"]
    parts = []
    if ex_title and (not item["content"] or not item["content"].startswith(ex_title)):
        parts.append(ex_title)
    if item["content"]:
        parts.append(item["content"])
    return "\n".join(parts)


def _write_plan_sheet(ws, plan, items, le_short: str = "", course_name: str = ""):
    total = sum(i["duration_minutes"] for i in items)
    theme = plan["theme"] or plan["title"]
    last_data_row = 2 + max(len(items), 1)

    _merge(ws, "B1:C1", "Thema", BOLD, CENTER, border=BOTTOM)
    _merge(ws, "D1:F1", theme, BOLD, CENTER, border=BOTTOM)
    _merge(ws, "K1:N1", "Übungseinheit", BOLD, CENTER, border=BOTTOM)
    # Abgedeckte Lerneinheiten statt Uebungseinheitsnummer (z. B. "LE 1–2")
    num_cell = ws["O1"]
    num_cell.value = f"LE {le_short}" if le_short else ""
    num_cell.font = Font(bold=False)
    num_cell.alignment = Alignment(wrap_text=True, horizontal="center")
    num_cell.border = BOTTOM

    ws.row_dimensions[1].height = 30.75
    ws.row_dimensions[2].height = 30.75

    ws["B2"] = f"=SUM(B3:B{last_data_row})"
    ws["B2"].font = BOLD
    ws["B2"].alignment = CENTER
    ws["B2"].fill = GRAY
    ws["B2"].number_format = '0 "min"'
    _merge(ws, "C2:J2", "Inhalte / Übung", NORM11, CENTER, fill=GRAY)
    for cell in ("K2", "L2", "M2"):
        ws[cell] = {"K2": "Ort", "L2": "Medien / Hilfsmittel", "M2": "Bemerkungen"}[cell]
        ws[cell].alignment = CENTER
        ws[cell].fill = GRAY
    _merge(ws, "M2:O2", "Bemerkungen", NORM11, CENTER, fill=GRAY)
    _box_range(ws, "B2:O2")

    row = 3
    for item in items:
        _merge(ws, f"C{row}:J{row}", _item_content(item), NORM11, CONTENT_ALIGN)
        ws[f"B{row}"] = item["duration_minutes"]
        ws[f"B{row}"].font = BOLD12
        ws[f"B{row}"].alignment = CENTER
        ws[f"B{row}"].number_format = '0 "min"' 
        ws[f"K{row}"] = item["location"]
        ws[f"K{row}"].font = NORM12
        ws[f"K{row}"].alignment = CENTER
        ws[f"L{row}"] = item["media"]
        ws[f"L{row}"].font = NORM12
        ws[f"L{row}"].alignment = CENTER
        _merge(ws, f"M{row}:O{row}", item["remarks"], NORM12, CONTENT_ALIGN)
        _box_range(ws, f"B{row}:O{row}")
        ws.row_dimensions[row].height = 30.75
        row += 1

    if course_name:
        # Kursname unter der Tabelle und in der Druck-Fusszeile des Plan-Blattes
        _merge(ws, f"B{row}:O{row}", f"Kurs: {course_name}", NORM11,
               Alignment(vertical="center", horizontal="left"), border=NO_BORDER)
        ws.oddFooter.center.text = course_name
        ws.oddFooter.center.size = 8
        row += 1
    _apply_column_layout(ws)
    _page_setup(ws)
    ws.print_area = f"B1:O{max(row - 1, 3)}"
    _fit_one_page(ws, max(row - 1, 3))
    return total


def _safe_sheet_title(name: str, used: set) -> str:
    clean = "".join(c for c in (name or "Einheit") if c not in '[]:*?/\\')
    clean = clean.strip()[:28] or "Einheit"
    title, i = clean, 2
    while title.lower() in used:
        title = f"{clean[:25]}_{i}"
        i += 1
    used.add(title.lower())
    return title


def render_plan_xlsx(plan, items, le_short: str = "", course_name: str = "") -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Trainingsplan"
    # Kursname unten im Einzell-Export (Feld kommt via load_plan mit)
    _write_plan_sheet(ws, plan, items, le_short, course_name)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def render_course_xlsx(course, plans_with_items) -> bytes:
    """plans_with_items: Liste von (plan, items, plan_number)."""
    wb = Workbook()
    used = set()

    ws = wb.active
    ws.title = "Gesamtplan"
    used.add("gesamtplan")

    ws.row_dimensions[2].height = 30.75
    ws["B2"] = "LE"
    ws["B2"].alignment = CENTER
    ws["B2"].fill = GRAY
    ws["C2"] = "Thema"
    ws["C2"].font = BOLD
    ws["C2"].alignment = CENTER
    ws["C2"].fill = GRAY
    ws["K2"] = "Zeitansatz"
    ws["K2"].alignment = CENTER
    ws["K2"].fill = GRAY
    _box_range(ws, "B2:K2")

    row = 3
    for plan, items, le_full, le_short in plans_with_items:
        theme = plan["theme"] or plan["title"]
        _merge(ws, f"C{row}:J{row}", theme, NORM12, CONTENT_ALIGN)
        ws[f"B{row}"] = le_short
        ws[f"B{row}"].font = BOLD12
        ws[f"B{row}"].alignment = CENTER
        ws[f"K{row}"] = sum(i["duration_minutes"] for i in items)
        ws[f"K{row}"].font = NORM12
        ws[f"K{row}"].alignment = CENTER
        ws[f"K{row}"].number_format = '0 "min"' 
        _box_range(ws, f"B{row}:K{row}")
        ws.row_dimensions[row].height = 30.75
        row += 1

    # Auch das Gesamtplan-Blatt zeigt den Kursnamen in der Druck-Fusszeile
    ws.oddFooter.center.text = course["title"]
    ws.oddFooter.center.size = 8
    _apply_column_layout(ws)
    _page_setup(ws)
    ws.print_area = f"B1:O{max(row - 1, 3)}"
    _fit_one_page(ws, max(row - 1, 3))

    for plan, items, _le_full, le_short in plans_with_items:
        ws_unit = wb.create_sheet(_safe_sheet_title(plan["theme"] or plan["title"], used))
        _write_plan_sheet(ws_unit, plan, items, le_short, course["title"])

    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()
