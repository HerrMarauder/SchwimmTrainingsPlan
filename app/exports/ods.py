from io import BytesIO

from odf.number import Number, NumberStyle, Text as NumText
from odf.opendocument import OpenDocumentSpreadsheet
from odf.style import (
    Footer,
    MasterPage,
    PageLayout,
    PageLayoutProperties,
    ParagraphProperties,
    RegionCenter,
    RegionRight,
    Style,
    TableCellProperties,
    TableColumnProperties,
    TableRowProperties,
    TextProperties,
)
from odf.table import CoveredTableCell, Table, TableCell, TableColumn, TableRow
from odf.text import P, PageCount, PageNumber


ODS_MIMETYPE = "application/vnd.oasis.opendocument.spreadsheet"

# Spaltenbreiten wie im bisherigen Tabellen-Layout (Excel-Einheiten)
_COL_WIDTHS = {"A": 4.4, "B": 12.6, "K": 12.0, "L": 18.0, "M": 11.7, "N": 4.6, "O": 5.7}
for _c in "CDEFGHIJ":
    _COL_WIDTHS[_c] = 9.1

_ROW_HEIGHT_CM = "1.085cm"  # 30.75pt wie in der Vorlage

BOX_BORDER = "0.5pt solid #000000"
GRAY = "#d9d9d9"


def _px_to_cm(w):
    # Umrechnung Excel-Spaltenbreite -> cm (96 dpi wie beim bisherigen XLSX-Export)
    px = round(7 * w) + 5
    return f"{px / 96 * 2.54:.4f}cm"


class _OdsWriter:
    """Baut ein ODS-Dokument mit A4-Querformat, Druck auf 1 Seite und
    Fusszeile (Kursname mittig, Seitenzahl rechts) je Blatt."""

    def __init__(self, footer_center: str):
        self.doc = OpenDocumentSpreadsheet()
        self.footer_center = footer_center
        self._number_style()
        self._cell_styles()
        self._col_styles()
        self._page_layout()
        self._table_count = 0

    def _number_style(self):
        # Zahlenformat "45 min" fuer Zeitangaben
        nmin = NumberStyle(name="NMin")
        nmin.addElement(Number(decimalplaces="0", minintegerdigits="1"))
        nmin.addElement(NumText(text=" min"))
        self.doc.automaticstyles.addElement(nmin)

    def _cell(self, name, bold=False, size=11, fill=None, border="box",
              datastyle=None, align="center"):
        style = Style(name=name, family="table-cell", datastylename=datastyle)
        props = {"verticalalign": "middle", "wrapoption": "wrap"}
        if fill:
            props["backgroundcolor"] = fill
        if border == "box":
            props["border"] = BOX_BORDER
        elif border == "bottom":
            props["borderbottom"] = BOX_BORDER
        style.addElement(TableCellProperties(**props))
        style.addElement(ParagraphProperties(textalign=align))
        if bold or size != 11:
            tp = {}
            if bold:
                tp["fontweight"] = "bold"
            if size:
                tp["fontsize"] = f"{size}pt"
            style.addElement(TextProperties(**tp))
        self.doc.automaticstyles.addElement(style)
        return style

    def _cell_styles(self):
        # Kopfzeile 1 (nur Linie unten), Kopfzeile 2 (grau + Rahmen),
        # Datenzellen (Rahmen) und Abschlusszeile ohne Rahmen
        self.s_thema = self._cell("Thema", bold=True, border="bottom")
        self.s_thema_n = self._cell("ThemaN", border="bottom")
        self.s_hdr = self._cell("Hdr", fill=GRAY)
        self.s_hdr_b = self._cell("HdrB", bold=True, fill=GRAY, datastyle="NMin")
        self.s_cell = self._cell("Cell", size=12)
        self.s_cell_b = self._cell("CellB", bold=True, size=12, datastyle="NMin")
        self.s_cell_min = self._cell("CellMin", size=12, datastyle="NMin")
        # Kurs-Zeile unter der Tabelle ohne Rahmen, linksbuendig
        self.s_foot = self._cell("FootRow", border="none", align="left")

    def _col_styles(self):
        # Ein Spaltenstil je Breite, gemappt auf die Spaltenbuchstaben
        self.col_style_by_letter = {}
        widths = {}
        for letter, w in _COL_WIDTHS.items():
            widths.setdefault(_px_to_cm(w), []).append(letter)
        self.col_order = []
        for i, (cm, letters) in enumerate(sorted(widths.items()), start=1):
            s = Style(name=f"Col{i}", family="table-column")
            s.addElement(TableColumnProperties(columnwidth=cm))
            self.doc.automaticstyles.addElement(s)
            for letter in letters:
                self.col_style_by_letter[letter] = s
        self.row_style = Style(name="RowH", family="table-row")
        self.row_style.addElement(TableRowProperties(rowheight=_ROW_HEIGHT_CM))
        self.doc.automaticstyles.addElement(self.row_style)

    def _page_layout(self):
        # A4 quer, Druckbereich auf 1 Seite skalieren (natives
        # LibreOffice-Verhalten, loest die XLSX-Druckprobleme)
        pl = PageLayout(name="PL1")
        pl.addElement(PageLayoutProperties(
            pagewidth="29.7cm", pageheight="21cm",
            printorientation="landscape", scaletopages="1",
            marginleft="0.61cm", marginright="0cm",
            margintop="0.51cm", marginbottom="1.2cm",
        ))
        self.doc.automaticstyles.addElement(pl)
        f8 = Style(name="F8", family="paragraph")
        f8.addElement(TextProperties(fontsize="8pt"))
        self.doc.automaticstyles.addElement(f8)
        mp = MasterPage(name="Std", pagelayoutname=pl)
        footer = Footer()
        center = RegionCenter()
        center.addElement(P(stylename="F8", text=self.footer_center))
        right = RegionRight()
        pnum = P(stylename="F8")
        pnum.addElement(PageNumber(text="1"))
        pnum.addText(" / ")
        pnum.addElement(PageCount(text="1"))
        right.addElement(pnum)
        footer.addElement(center)
        footer.addElement(right)
        mp.addElement(footer)
        self.doc.masterstyles.addElement(mp)

    def _new_table(self, name: str, printrange: str):
        self._table_count += 1
        ts = Style(name=f"TA{self._table_count}", family="table",
                   masterpagename="Std")
        self.doc.automaticstyles.addElement(ts)
        table = Table(name=name, stylename=ts, printranges=printrange)
        for letter in "ABCDEFGHIJKLMNO":
            table.addElement(TableColumn(stylename=self.col_style_by_letter[letter]))
        self.doc.spreadsheet.addElement(table)
        return table

    def _row(self, table, height=None):
        row = TableRow(stylename=self.row_style if height else None)
        table.addElement(row)
        return row

    def _text_cell(self, row, style, text, span=1):
        tc = TableCell(stylename=style, valuetype="string")
        if span > 1:
            tc.setAttribute("numbercolumnsspanned", str(span))
        for line in (text or "").split("\n"):
            tc.addElement(P(text=line))
        if not (text or "").strip():
            tc.addElement(P(text=""))
        row.addElement(tc)
        for _ in range(span - 1):
            row.addElement(CoveredTableCell())
        return tc

    def _num_cell(self, row, style, value, span=1, formula=None):
        tc = TableCell(stylename=style, valuetype="float", value=str(value))
        if span > 1:
            tc.setAttribute("numbercolumnsspanned", str(span))
        if formula:
            tc.setAttribute("formula", formula)
        tc.addElement(P(text=f"{value:g} min"))
        row.addElement(tc)
        for _ in range(span - 1):
            row.addElement(CoveredTableCell())
        return tc

    def _empty_cell(self, row):
        row.addElement(TableCell())

    def to_bytes(self) -> bytes:
        buf = BytesIO()
        self.doc.save(buf)
        return buf.getvalue()


def _item_content(item) -> str:
    ex_title = item["exercise_title"] or item["title"]
    parts = []
    if ex_title and (not item["content"] or not item["content"].startswith(ex_title)):
        parts.append(ex_title)
    if item["content"]:
        parts.append(item["content"])
    return "\n".join(parts)


def _safe_sheet_title(name: str, used: set) -> str:
    # Blattnamen bereinigen (ODF-Verbote plus Apostroph fuer Printbereiche)
    clean = "".join(c for c in (name or "Einheit") if c not in "[]:*?/\\'")
    clean = clean.strip()[:28] or "Einheit"
    title, i = clean, 2
    while title.lower() in used:
        title = f"{clean[:25]}_{i}"
        i += 1
    used.add(title.lower())
    return title


def _add_plan_sheet(w: _OdsWriter, name: str, plan, items, le_short: str,
                    course_name: str):
    total = sum(i["duration_minutes"] for i in items)
    theme = plan["theme"] or plan["title"]
    table = w._new_table(name, f"'{name}'.B1:'{name}'.O{3 + max(len(items), 1)}")

    # Kopfzeile 1: Thema / UEbungseinheit / abgedeckte LE
    row = w._row(table, height=True)
    w._empty_cell(row)
    w._text_cell(row, w.s_thema, "Thema", span=2)
    w._text_cell(row, w.s_thema, theme, span=3)
    for _ in range(4):
        w._empty_cell(row)
    w._text_cell(row, w.s_thema, "\u00dcbungseinheit", span=4)
    w._text_cell(row, w.s_thema_n, f"LE {le_short}" if le_short else "", span=1)

    # Kopfzeile 2: Summe + Spaltenkoepfe
    row = w._row(table, height=True)
    w._empty_cell(row)
    w._num_cell(row, w.s_hdr_b, total,
                formula=f"of:=SUM([.B3:.B{2 + max(len(items), 1)}])")
    w._text_cell(row, w.s_hdr, "Inhalte / \u00dcbung", span=8)
    w._text_cell(row, w.s_hdr, "Ort")
    w._text_cell(row, w.s_hdr, "Medien / Hilfsmittel")
    w._text_cell(row, w.s_hdr, "Bemerkungen", span=3)

    row_num = 3
    for item in items:
        row = w._row(table, height=True)
        w._empty_cell(row)
        w._num_cell(row, w.s_cell_b, item["duration_minutes"])
        w._text_cell(row, w.s_cell, _item_content(item), span=8)
        w._text_cell(row, w.s_cell, item["location"])
        w._text_cell(row, w.s_cell, item["media"])
        w._text_cell(row, w.s_cell, item["remarks"], span=3)
        row_num += 1
    if not items:
        row = w._row(table, height=True)
        w._empty_cell(row)
        w._num_cell(row, w.s_cell_b, 0)
        w._text_cell(row, w.s_cell, "", span=8)
        w._text_cell(row, w.s_cell, "")
        w._text_cell(row, w.s_cell, "")
        w._text_cell(row, w.s_cell, "", span=3)

    if course_name:
        # Kursname + Jahr unter der Tabelle und in der Druck-Fusszeile
        row = w._row(table)
        w._empty_cell(row)
        w._text_cell(row, w.s_foot, f"Kurs: {course_name}", span=14)


def render_plan_ods(plan, items, le_short: str = "", course_name: str = "") -> bytes:
    w = _OdsWriter(course_name)
    _add_plan_sheet(w, "Trainingsplan", plan, items, le_short, course_name)
    return w.to_bytes()


def render_course_ods(course, plans_with_items) -> bytes:
    """plans_with_items: Liste von (plan, items, le_full, le_short)."""
    footer = " ".join(part for part in (course["title"], course["course_year"]) if part)
    w = _OdsWriter(footer)
    used = {"gesamtplan"}

    table = w._new_table("Gesamtplan", "'Gesamtplan'.B1:'Gesamtplan'.K"
                         f"{3 + max(len(plans_with_items), 1)}")

    # Kopf: LE / Thema / Zeitansatz
    w._row(table)
    row = w._row(table, height=True)
    w._empty_cell(row)
    w._text_cell(row, w.s_hdr, "LE")
    w._text_cell(row, w.s_hdr, "Thema", span=8)
    w._text_cell(row, w.s_hdr, "Zeitansatz")

    row_num = 3
    for plan, items, _le_full, le_short in plans_with_items:
        theme = plan["theme"] or plan["title"]
        row = w._row(table, height=True)
        w._empty_cell(row)
        w._text_cell(row, w.s_cell_b, le_short)
        w._text_cell(row, w.s_cell, theme, span=8)
        w._num_cell(row, w.s_cell_min, sum(i["duration_minutes"] for i in items))
        row_num += 1
    if not plans_with_items:
        row = w._row(table, height=True)
        w._empty_cell(row)
        w._text_cell(row, w.s_cell_b, "")
        w._text_cell(row, w.s_cell, "", span=8)
        w._num_cell(row, w.s_cell_min, 0)

    for plan, items, _le_full, le_short in plans_with_items:
        _add_plan_sheet(w, _safe_sheet_title(plan["theme"] or plan["title"], used),
                        plan, items, le_short, footer)
    return w.to_bytes()
