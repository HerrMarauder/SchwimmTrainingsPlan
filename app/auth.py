import hashlib
import hmac
import secrets
from datetime import datetime, timedelta, timezone
from functools import wraps

from flask import (
    current_app,
    g,
    redirect,
    request,
    session,
    url_for,
)

from .db import get_db


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 260_000)
    return f"pbkdf2_sha256$260000${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    try:
        algo, iterations, salt_hex, dk_hex = stored.split("$")
        if algo != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac(
            "sha256", password.encode(), bytes.fromhex(salt_hex), int(iterations)
        )
        return hmac.compare_digest(dk.hex(), dk_hex)
    except (ValueError, TypeError):
        return False


def _utcnow_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def create_session(user_id: int) -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    csrf_token = secrets.token_urlsafe(24)
    db = get_db()
    now = datetime.now(timezone.utc)
    idle = timedelta(hours=current_app.config["SESSION_IDLE_HOURS"])
    absolute = timedelta(hours=current_app.config["SESSION_LIFETIME_HOURS"])
    db.execute(
        "INSERT INTO sessions (token_hash, user_id, csrf_token, expires_at,"
        " absolute_expires_at) VALUES (?, ?, ?, ?, ?)",
        (
            _token_hash(token),
            user_id,
            csrf_token,
            (now + idle).strftime("%Y-%m-%d %H:%M:%S"),
            (now + absolute).strftime("%Y-%m-%d %H:%M:%S"),
        ),
    )
    db.commit()
    return token, csrf_token


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def destroy_session(token: str) -> None:
    db = get_db()
    db.execute("DELETE FROM sessions WHERE token_hash = ?", (_token_hash(token),))
    db.commit()


def load_session() -> None:
    g.user = None
    g.session_token = None
    raw = request.cookies.get(current_app.config["SESSION_COOKIE_NAME"])
    if not raw:
        return
    db = get_db()
    now = _utcnow_iso()
    row = db.execute(
        "SELECT s.id AS session_id, s.token_hash, s.csrf_token, s.expires_at,"
        " s.absolute_expires_at, u.* FROM sessions s"
        " JOIN users u ON u.id = s.user_id AND u.active = 1"
        " WHERE s.token_hash = ?",
        (_token_hash(raw),),
    ).fetchone()
    if row is None:
        return
    if row["expires_at"] < now or row["absolute_expires_at"] < now:
        destroy_session(raw)
        return
    db.execute(
        "UPDATE sessions SET expires_at = datetime(?, '+{} hours'),"
        " last_seen_at = ? WHERE token_hash = ?".format(
            current_app.config["SESSION_IDLE_HOURS"]
        ),
        (now, now, row["token_hash"]),
    )
    db.commit()
    g.user = {
        "id": row["id"],
        "username": row["username"],
        "name": row["name"] or row["username"],
        "email": row["email"],
        "role": row["role"],
        "auth_source": row["auth_source"],
        "color_scheme": row["color_scheme"] or "",
    }
    g.session_token = raw
    g.csrf_token = row["csrf_token"]


def set_session_cookie(resp, token: str) -> None:
    secure = request.is_secure or request.headers.get("X-Forwarded-Proto") == "https"
    resp.set_cookie(
        current_app.config["SESSION_COOKIE_NAME"],
        token,
        httponly=True,
        samesite="Lax",
        secure=secure,
        max_age=current_app.config["SESSION_LIFETIME_HOURS"] * 3600,
        path="/",
    )


def clear_session_cookie(resp) -> None:
    resp.delete_cookie(current_app.config["SESSION_COOKIE_NAME"], path="/")


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if g.get("user") is None:
            if request.accept_mimetypes.best == "application/json" or request.path.startswith("/api/"):
                return {"error": "Nicht angemeldet"}, 401
            return redirect(url_for("auth.login", next=request.path))
        return view(*args, **kwargs)

    return wrapped


ROLE_LEVEL = {"viewer": 0, "trainer": 1, "kursadmin": 1, "admin": 2}


def role_required(minimum_role: str):
    def decorator(view):
        @wraps(view)
        @login_required
        def wrapped(*args, **kwargs):
            if ROLE_LEVEL.get(g.user["role"], -1) < ROLE_LEVEL[minimum_role]:
                from flask import render_template

                return (
                    render_template(
                        "error.html",
                        title="Zugriff verweigert",
                        message="Du hast keine Berechtigung für diese Aktion.",
                    ),
                    403,
                )
            return view(*args, **kwargs)

        return wrapped

    return decorator


def check_csrf():
    token = request.form.get("csrf_token", "")
    sent_via_header = request.headers.get("X-CSRF-Token", "")
    expected = g.get("csrf_token", "")
    if not expected:
        return False
    supplied = token or sent_via_header
    if request.method in ("POST", "PUT", "PATCH", "DELETE") and not hmac.compare_digest(
        supplied, expected
    ):
        return False
    return True


def session_cookie_name():
    return current_app.config["SESSION_COOKIE_NAME"]


def session_blueprint_guard():
    """Pop one-time OIDC state from the session cookie store (flash-style)."""
    session.pop("_oidc_return_to", None)
