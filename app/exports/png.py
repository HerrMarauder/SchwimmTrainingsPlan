from io import BytesIO

import pymupdf
from PIL import Image


PNG_MIMETYPE = "image/png"

# 2x Renderqualitaet (entspricht ~144 dpi), scharfe Schrift bei vernuenftiger Groesse
ZOOM = 2.0


def pdf_to_png(pdf_bytes: bytes) -> bytes:
    """PDF-Seiten als ein langes PNG-Bild untereinander rendern
    (mehrseitige Exporte wie der Kursplan ergeben ein durchgehendes Bild)."""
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
        height = sum(img.height for img in images)
        combined = Image.new("RGB", (width, height), "white")
        y = 0
        for img in images:
            combined.paste(img, (0, y))
            y += img.height
    buf = BytesIO()
    combined.save(buf, format="PNG", optimize=True)
    return buf.getvalue()
