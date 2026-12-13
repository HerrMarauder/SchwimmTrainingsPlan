from io import BytesIO

import pymupdf
from PIL import Image, ImageDraw


PNG_MIMETYPE = "image/png"

# 2x Renderqualitaet (entspricht ~144 dpi), scharfe Schrift bei vernuenftiger Groesse
ZOOM = 2.0

# Abstand + Strichmuster der Trennlinie zwischen den Seiten im langen Bild
PAGE_GAP = 24
DASH_PATTERN = (14, 10)
DASH_COLOR = (120, 120, 120)


def _draw_dashed_line(draw, y, width):
    x = 0
    on, off = DASH_PATTERN
    while x < width:
        draw.line([(x, y), (min(x + on, width), y)], fill=DASH_COLOR, width=2)
        x += on + off


def pdf_to_png(pdf_bytes: bytes) -> bytes:
    """PDF-Seiten als ein langes PNG-Bild untereinander rendern
    (mehrseitige Exporte wie der Kursplan ergeben ein durchgehendes Bild,
    Seiten getrennt durch eine gestrichelte Linie)."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    images = []
    for page in doc:
        pix = page.get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM), alpha=False)
        images.append(Image.frombytes("RGB", (pix.width, pix.height), pix.samples))
    doc.close()
    if not images:
        raise ValueError("PDF ohne Seiten")
    if len(images) == 1:
        combined = images[0]
    else:
        width = max(img.width for img in images)
        height = sum(img.height for img in images) + PAGE_GAP * (len(images) - 1)
        combined = Image.new("RGB", (width, height), "white")
        draw = ImageDraw.Draw(combined)
        y = 0
        for i, img in enumerate(images):
            combined.paste(img, (0, y))
            y += img.height
            if i < len(images) - 1:
                # Gestrichelte Trennlinie mittig im Zwischenraum
                _draw_dashed_line(draw, y + PAGE_GAP // 2, width)
                y += PAGE_GAP
    buf = BytesIO()
    combined.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
