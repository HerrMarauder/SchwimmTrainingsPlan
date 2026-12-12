from flask import Blueprint, g, redirect, render_template, request, url_for

from ..auth import login_required, role_required
from ..db import get_db
from ..themes import DEFAULT_THEME, THEMES

bp = Blueprint("appearance", __name__)


def get_default_scheme() -> str:
    db = get_db()
    row = db.execute(
        "SELECT value FROM settings WHERE key = 'default_scheme'"
    ).fetchone()
    if row is None or row["value"] not in THEMES:
        return DEFAULT_THEME
    return row["value"]


@bp.route("/profil/darstellung", methods=["GET", "POST"])
@login_required
def profile():
    db = get_db()
    saved = False
    if request.method == "POST":
        scheme = request.form.get("scheme", "")
        if scheme not in THEMES:
            scheme = ""
        db.execute(
            "UPDATE users SET color_scheme = ? WHERE id = ?",
            (scheme, g.user["id"]),
        )
        db.commit()
        g.user["color_scheme"] = scheme
        saved = True
    return render_template(
        "appearance.html",
        themes=THEMES,
        selected=g.user["color_scheme"],
        default_scheme=get_default_scheme(),
        is_admin_page=False,
        saved=saved,
    )


@bp.route("/einstellungen/darstellung", methods=["GET", "POST"])
@role_required("admin")
def admin_default():
    db = get_db()
    saved = False
    if request.method == "POST":
        scheme = request.form.get("scheme", DEFAULT_THEME)
        if scheme not in THEMES:
            scheme = DEFAULT_THEME
        db.execute(
            "INSERT INTO settings (key, value) VALUES ('default_scheme', ?)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (scheme,),
        )
        db.commit()
        saved = True
    return render_template(
        "appearance.html",
        themes=THEMES,
        selected=get_default_scheme(),
        default_scheme=get_default_scheme(),
        is_admin_page=True,
        saved=saved,
    )
