import os
import secrets

from flask import Flask, g, request, send_from_directory

from .auth import hash_password, load_session
from .config import Config
from .db import close_db, get_db, init_db


def create_app() -> Flask:
    app = Flask(__name__)
    app.config.from_object(Config)

    if not app.config["SECRET_KEY"]:
        # Kein SECRET_KEY in der Umgebung: dauerhaften Schluessel in DATA_DIR
        # ablegen, damit Sessions Container-Neustarts ueberleben
        os.makedirs(app.config["DATA_DIR"], exist_ok=True)
        key_file = os.path.join(app.config["DATA_DIR"], "secret_key")
        if os.path.exists(key_file):
            with open(key_file) as fh:
                app.config["SECRET_KEY"] = fh.read().strip()
        else:
            key = secrets.token_urlsafe(48)
            with open(key_file, "w") as fh:
                fh.write(key)
            os.chmod(key_file, 0o600)
            app.config["SECRET_KEY"] = key
    # Validierung nach dem Fallback: schwache/geerbte SECRET_KEYs ablehnen
    Config.validate(app.config["SECRET_KEY"])
    app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024

    init_db(app)
    _bootstrap_admin(app)

    from .routes.admin import bp as admin_bp
    from .routes.api import bp as api_bp
    from .routes.appearance import bp as appearance_bp
    from .routes.auth import bp as auth_bp
    from .routes.courses import bp as courses_bp
    from .routes.data import bp as data_bp
    from .routes.exercises import bp as exercises_bp
    from .routes.folders import bp as folders_bp
    from .routes.groups import bp as groups_bp
    from .routes.plans import bp as plans_bp
    from .routes.users import bp as users_bp
    from .routes.main import bp as main_bp
    from .routes.materials import bp as materials_bp

    app.register_blueprint(main_bp)
    app.register_blueprint(auth_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(api_bp)
    app.register_blueprint(appearance_bp)
    app.register_blueprint(folders_bp)
    app.register_blueprint(groups_bp)
    app.register_blueprint(courses_bp)
    app.register_blueprint(data_bp)
    app.register_blueprint(plans_bp)
    app.register_blueprint(exercises_bp)
    app.register_blueprint(materials_bp)
    app.register_blueprint(users_bp)

    register_pwa_routes(app)

    app.teardown_appcontext(close_db)
    app.before_request(_before_request)
    app.after_request(_after_request)

    @app.context_processor
    def inject_theme():
        from .themes import build_css, get_default_scheme_key, get_scheme

        if request.endpoint in ("static", "pwa_manifest", "service_worker", "offline"):
            return {}
        db = get_db()
        default_key = get_default_scheme_key(db)
        own = (g.get("user") or {}).get("color_scheme", "")
        scheme = get_scheme(own or default_key, db)
        return {
            "theme_css": build_css(scheme),
            "theme_primary": scheme["primary"],
        }

    return app


def _bootstrap_admin(app):
    with app.app_context():
        db = get_db()
        count = db.execute("SELECT COUNT(*) AS c FROM users").fetchone()["c"]
        if count == 0:
            username = app.config["DEFAULT_ADMIN_USER"]
            password = app.config["DEFAULT_ADMIN_PASSWORD"] or secrets.token_urlsafe(14)
            db.execute(
                "INSERT INTO users (username, name, role, auth_source, password_hash)"
                " VALUES (?, ?, 'admin', 'local', ?)",
                (username, "Administrator", hash_password(password)),
            )
            db.commit()
            print("=" * 60)
            print("Erster Admin-Account angelegt:")
            print(f"  Benutzername: {username}")
            print(f"  Passwort:     {password}")
            print("Bitte nach dem ersten Login ändern!")
            print("=" * 60)


def _before_request():
    load_session()

    # Statische/PWA-Endpunkte ohne Session (auch ohne Login erreichbar)
    if request.endpoint in ("static", "pwa_manifest", "service_worker", "offline"):
        return None

    if request.method in ("POST", "PUT", "PATCH", "DELETE"):
        from .auth import check_csrf

        if g.get("user") is not None:
            if not check_csrf():
                from flask import render_template

                return (
                    render_template(
                        "error.html",
                        title="Zugriff verweigert",
                        message="Ungültiges oder fehlendes CSRF-Token.",
                    ),
                    403,
                )
    return None


def _after_request(resp):
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("X-Frame-Options", "DENY")
    resp.headers.setdefault("Referrer-Policy", "same-origin")
    return resp


def register_pwa_routes(app):
    @app.route("/manifest.webmanifest")
    def pwa_manifest():
        return send_from_directory(app.static_folder, "manifest.webmanifest")

    @app.route("/sw.js")
    def service_worker():
        resp = send_from_directory(app.static_folder, "sw.js")
        resp.headers["Cache-Control"] = "no-cache"
        resp.headers["Service-Worker-Allowed"] = "/"
        return resp

    @app.route("/offline")
    def offline():
        return send_from_directory(app.static_folder, "offline.html")
