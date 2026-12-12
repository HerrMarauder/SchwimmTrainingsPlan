THEMES = {
    "ozean": {
        "name": "Ozeanblau (Standard)",
        "primary": "#2c5f8a",
        "primary_dark": "#214a6b",
        "bg": "#f4f6f9",
    },
    "petrol": {
        "name": "Petrol",
        "primary": "#1f6f6b",
        "primary_dark": "#164f4c",
        "bg": "#f2f7f6",
    },
    "wald": {
        "name": "Waldgrün",
        "primary": "#2f7d4f",
        "primary_dark": "#215c39",
        "bg": "#f3f8f4",
    },
    "lavendel": {
        "name": "Lavendel",
        "primary": "#6b5b95",
        "primary_dark": "#4f4372",
        "bg": "#f6f4fa",
    },
    "koralle": {
        "name": "Koralle",
        "primary": "#b34a4a",
        "primary_dark": "#8a3535",
        "bg": "#faf4f4",
    },
    "amber": {
        "name": "Amber",
        "primary": "#b07d2b",
        "primary_dark": "#855d1e",
        "bg": "#faf6ee",
    },
    "nacht": {
        "name": "Nachtmodus (dunkel)",
        "dark": True,
        "primary": "#3b7bbf",
        "primary_dark": "#295a8c",
        "bg": "#1b2430",
        "text": "#e8edf2",
        "muted": "#9fb0c0",
        "card": "#24303e",
        "border": "#3a4a5c",
    },
}

DEFAULT_THEME = "ozean"

DEFAULT_DARK_TEXT = "#e8edf2"
DEFAULT_DARK_MUTED = "#9fb0c0"
DEFAULT_DARK_CARD = "#24303e"
DEFAULT_DARK_BORDER = "#3a4a5c"


def get_scheme(key: str | None, db=None) -> dict:
    scheme = THEMES.get(key or "")
    if scheme is not None:
        return scheme
    if db is not None and key:
        row = db.execute(
            "SELECT * FROM custom_schemes WHERE key = ?", (key,)
        ).fetchone()
        if row is not None:
            return scheme_from_row(row)
    return THEMES[DEFAULT_THEME]


def scheme_from_row(row) -> dict:
    scheme = {
        "name": row["name"],
        "primary": row["color_primary"],
        "primary_dark": row["color_primary_dark"],
        "bg": row["color_bg"],
        "custom": True,
    }
    if row["is_dark"]:
        scheme["dark"] = True
        scheme["text"] = row["color_text"] or DEFAULT_DARK_TEXT
        scheme["muted"] = row["color_muted"] or DEFAULT_DARK_MUTED
        scheme["card"] = row["color_card"] or DEFAULT_DARK_CARD
        scheme["border"] = row["color_border"] or DEFAULT_DARK_BORDER
    return scheme


def load_custom_schemes(db) -> dict:
    schemes = {}
    for row in db.execute(
        "SELECT * FROM custom_schemes ORDER BY name COLLATE NOCASE"
    ).fetchall():
        schemes[row["key"]] = scheme_from_row(row)
    return schemes


def available_schemes(db) -> dict:
    schemes = dict(THEMES)
    schemes.update(load_custom_schemes(db))
    return schemes


def get_default_scheme_key(db) -> str:
    row = db.execute(
        "SELECT value FROM settings WHERE key = 'default_scheme'"
    ).fetchone()
    if row is None or row["value"] not in available_schemes(db):
        return DEFAULT_THEME
    return row["value"]


def slugify_key(name: str) -> str:
    slug = "".join(
        ch if ch.isalnum() else "-" for ch in name.lower().strip()
    )
    slug = "-".join(part for part in slug.split("-") if part)
    return f"custom-{slug or 'schema'}"


def unique_key(db, base: str) -> str:
    key = base
    n = 2
    while db.execute(
        "SELECT 1 FROM custom_schemes WHERE key = ?", (key,)
    ).fetchone() is not None:
        key = f"{base}-{n}"
        n += 1
    return key


def build_css(scheme: dict) -> str:
    lines = [
        ":root {",
        f"  --primary: {scheme['primary']};",
        f"  --primary-dark: {scheme['primary_dark']};",
        f"  --bg: {scheme['bg']};",
    ]
    if scheme.get("dark"):
        lines.extend(
            [
                f"  --text: {scheme['text']};",
                f"  --muted: {scheme['muted']};",
                f"  --card: {scheme['card']};",
                f"  --border: {scheme['border']};",
            ]
        )
    lines.append("}")
    return "\n".join(lines)
