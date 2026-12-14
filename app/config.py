import os


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "")
    DATA_DIR = os.environ.get("DATA_DIR", "/data")
    DATABASE = os.path.join(DATA_DIR, "schwimmplaner.db")
    SESSION_LIFETIME_HOURS = int(os.environ.get("SESSION_LIFETIME_HOURS", "12"))
    SESSION_IDLE_HOURS = int(os.environ.get("SESSION_IDLE_HOURS", "2"))
    AUTH_COOKIE_NAME = "sp_session"
    # Flask-Flash nutzt eigenen Cookie, damit der Login-Cookie nicht kollidiert
    SESSION_COOKIE_NAME = "sp_flash"

    OIDC_ENABLED = bool(os.environ.get("OIDC_ISSUER"))
    OIDC_ISSUER = os.environ.get("OIDC_ISSUER", "").rstrip("/")
    OIDC_CLIENT_ID = os.environ.get("OIDC_CLIENT_ID", "")
    OIDC_CLIENT_SECRET = os.environ.get("OIDC_CLIENT_SECRET", "")
    OIDC_REDIRECT_URI = os.environ.get("OIDC_REDIRECT_URI", "")
    OIDC_SCOPE = os.environ.get("OIDC_SCOPE", "openid profile email")
    OIDC_DEFAULT_ROLE = os.environ.get("OIDC_DEFAULT_ROLE", "viewer")
    OIDC_ADMIN_SUBJECTS = [
        s.strip()
        for s in os.environ.get("OIDC_ADMIN_SUBJECTS", "").split(",")
        if s.strip()
    ]

    # IPs/CIDRs der vertrauten Reverse Proxy (kommasepariert, leer = einfacher
    # Bestandmodus: XFF nur bei privater/loopback-Direktverbindung)
    TRUSTED_PROXIES = os.environ.get("TRUSTED_PROXIES", "")

    APP_NAME = "Schwimmplaner"
    DEFAULT_ADMIN_USER = os.environ.get("DEFAULT_ADMIN_USER", "admin")
    DEFAULT_ADMIN_PASSWORD = os.environ.get("DEFAULT_ADMIN_PASSWORD", "")

    @staticmethod
    def validate(secret_key: str):
        # Wird mit dem effektiven Wert aus create_app() gerufen, da die
        # Klassenattribute die Umgebung nur beim Import spiegeln
        if not secret_key or len(secret_key) < 32:
            raise RuntimeError(
                "SECRET_KEY muss gesetzt sein und mindestens 32 Zeichen lang sein."
            )
