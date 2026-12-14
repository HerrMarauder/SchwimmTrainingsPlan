import secrets

from flask import (
    Blueprint,
    current_app,
    g,
    redirect,
    render_template,
    request,
    url_for,
)

from .. import oidc
from ..auth import (
    clear_session_cookie,
    create_session,
    destroy_session,
    set_session_cookie,
    verify_password,
)
from ..iprules import login_allowed
from ..db import get_db

bp = Blueprint("auth", __name__, url_prefix="/auth")


@bp.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        db = get_db()
        user = db.execute(
            "SELECT * FROM users WHERE username = ? AND auth_source = 'local' AND active = 1",
            (username,),
        ).fetchone()
        if user is not None and verify_password(password, user["password_hash"]):
            # IP-Zugriffsregeln (falls fuer den Account aktiviert) pruefen
            if login_allowed(db, user):
                token, _csrf = create_session(user["id"])
                dest = _safe_next()
                resp = redirect(dest)
                set_session_cookie(resp, token)
                return resp
            error = "Anmeldung von dieser IP-Adresse nicht erlaubt."
        else:
            error = "Benutzername oder Passwort falsch."
    return render_template(
        "login.html", error=error, oidc_enabled=oidc.get_config()["enabled"]
    )


@bp.route("/logout", methods=["POST"])
def logout():
    token = g.get("session_token")
    if token:
        destroy_session(token)
    resp = redirect(url_for("auth.login"))
    clear_session_cookie(resp)
    return resp


def _safe_next() -> str:
    nxt = request.args.get("next") or request.form.get("next") or "/"
    if not nxt.startswith("/") or nxt.startswith("//"):
        return "/"
    return nxt


@bp.route("/oidc/login")
def oidc_login():
    if not oidc.get_config()["enabled"]:
        return redirect(url_for("auth.login"))
    state = secrets.token_urlsafe(24)
    nonce = secrets.token_urlsafe(24)
    verifier, challenge = oidc.make_pkce()
    db = get_db()
    # Abgelaufene Login-Versuche aufraeumen (State gilt 15 Minuten)
    db.execute("DELETE FROM oidc_state WHERE created_at < datetime('now', '-15 minutes')")
    db.execute(
        "INSERT INTO oidc_state (state, code_verifier, nonce, return_to) VALUES (?, ?, ?, ?)",
        (state, verifier, nonce, _safe_next()),
    )
    db.commit()
    try:
        discovery = oidc.get_discovery()
        auth_url = oidc.build_authorize_url(discovery, state, nonce, challenge)
    except Exception:
        current_app.logger.exception("OIDC-Discovery fehlgeschlagen")
        db.execute("DELETE FROM oidc_state WHERE state = ?", (state,))
        db.commit()
        return render_template(
            "login.html",
            error="OIDC-Provider nicht erreichbar. Lokal anmelden oder später erneut versuchen.",
            oidc_enabled=True,
        )
    return redirect(auth_url)


@bp.route("/oidc/callback")
def oidc_callback():
    if not oidc.get_config()["enabled"]:
        return redirect(url_for("auth.login"))
    code = request.args.get("code", "")
    state = request.args.get("state", "")
    db = get_db()
    row = db.execute(
        "SELECT * FROM oidc_state WHERE state = ?", (state,)
    ).fetchone()
    if row is None or not code:
        return redirect(url_for("auth.login"))
    db.execute("DELETE FROM oidc_state WHERE state = ?", (state,))
    db.commit()

    try:
        discovery = oidc.get_discovery()
        tokens = oidc.exchange_code(discovery, code, row["code_verifier"])
        userinfo = oidc.fetch_userinfo(discovery, tokens["access_token"])
    except Exception:
        current_app.logger.exception("OIDC-Login fehlgeschlagen")
        return render_template("login.html", error="OIDC-Login fehlgeschlagen.", oidc_enabled=True)

    sub = str(userinfo.get("sub", ""))
    if not sub:
        return render_template("login.html", error="OIDC: sub fehlt.", oidc_enabled=True)

    cfg = oidc.get_config()
    user = db.execute("SELECT * FROM users WHERE oidc_sub = ?", (sub,)).fetchone()
    username = (
        userinfo.get("preferred_username")
        or userinfo.get("email")
        or f"oidc-{sub[:12]}"
    )
    role = cfg["default_role"]
    if sub in current_app.config["OIDC_ADMIN_SUBJECTS"]:
        role = "admin"

    if user is None:
        # Erster Login per OIDC: Benutzer automatisch anlegen (sofern im
        # Admin-Panel nicht deaktiviert) oder Anmeldung ablehnen
        if not cfg["autocreate"]:
            return render_template(
                "login.html",
                error="Für diesen OIDC-Account existiert kein Benutzerkonto. Bitte wende dich an einen Administrator.",
                oidc_enabled=True,
            )
        # Namenskollision vermeiden: gewuenschten Namen oder -2/-3/... nutzen
        base = username
        suffix = 1
        while db.execute(
            "SELECT 1 FROM users WHERE username = ? COLLATE NOCASE", (username,)
        ).fetchone():
            suffix += 1
            username = f"{base}-{suffix}"
        cur = db.execute(
            "INSERT INTO users (username, name, email, role, auth_source, oidc_sub)"
            " VALUES (?, ?, ?, ?, 'oidc', ?)",
            (
                username,
                userinfo.get("name") or username,
                userinfo.get("email") or "",
                role,
                sub,
            ),
        )
        db.commit()
        user = db.execute("SELECT * FROM users WHERE id = ?", (cur.lastrowid,)).fetchone()
    elif not user["active"]:
        return render_template("login.html", error="Konto deaktiviert.", oidc_enabled=True)

    # IP-Zugriffsregeln (falls fuer den Account aktiviert) pruefen
    if not login_allowed(db, user):
        return render_template(
            "login.html",
            error="Anmeldung von dieser IP-Adresse nicht erlaubt.",
            oidc_enabled=True,
        )
    token, _csrf = create_session(user["id"])
    resp = redirect(row["return_to"] or "/")
    set_session_cookie(resp, token)
    return resp
