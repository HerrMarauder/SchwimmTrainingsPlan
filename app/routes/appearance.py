from flask import Blueprint, g, redirect, render_template, request, url_for

from ..auth import login_required, role_required
from ..db import get_db
from ..themes import available_schemes, get_default_scheme_key

bp = Blueprint("appearance", __name__)


@bp.route("/profil/darstellung", methods=["GET", "POST"])
@login_required
def profile():
    db = get_db()
    schemes = available_schemes(db)
    saved = False
    if request.method == "POST":
        scheme = request.form.get("scheme", "")
        if scheme not in schemes:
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
        themes=schemes,
        selected=g.user["color_scheme"],
        default_scheme=get_default_scheme_key(db),
        is_admin_page=False,
        saved=saved,
        manage_url=url_for("admin.themes") if g.user["role"] == "admin" else None,
    )


@bp.route("/einstellungen/darstellung", methods=["GET", "POST"])
@role_required("admin")
def admin_default():
    return redirect(url_for("admin.appearance"))
