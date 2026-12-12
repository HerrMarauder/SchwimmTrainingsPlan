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


def get_scheme(key: str | None) -> dict:
    return THEMES.get(key or "", THEMES[DEFAULT_THEME])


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
