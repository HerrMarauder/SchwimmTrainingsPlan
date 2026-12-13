import base64
import hashlib
import json
import os
import secrets
import urllib.parse
import urllib.request

from flask import current_app, request

from .db import get_db

OIDC_SETTING_KEYS = (
    "oidc_issuer",
    "oidc_client_id",
    "oidc_client_secret",
    "oidc_redirect_uri",
    "oidc_scope",
    "oidc_default_role",
    "oidc_autocreate",
)


def get_config() -> dict:
    """Aufgeloeste OIDC-Konfiguration: Eintrag aus dem Admin-Panel gewinnt,
    leere Felder fallen auf die Umgebungsvariablen zurueck.
    enabled erst bei Issuer + Client-ID; Redirect-URI wird sonst aus der
    Anfrage-Adresse abgeleitet."""
    cfg = current_app.config
    db = get_db()
    placeholders = ",".join("?" for _ in OIDC_SETTING_KEYS)
    saved = {
        row["key"]: row["value"]
        for row in db.execute(
            f"SELECT key, value FROM settings WHERE key IN ({placeholders})",
            OIDC_SETTING_KEYS,
        ).fetchall()
    }

    def resolve(key: str, env_value: str) -> str:
        return (saved.get(key) or env_value or "").strip()

    issuer = resolve("oidc_issuer", cfg["OIDC_ISSUER"]).rstrip("/")
    client_id = resolve("oidc_client_id", cfg["OIDC_CLIENT_ID"])
    redirect_uri = resolve("oidc_redirect_uri", cfg["OIDC_REDIRECT_URI"])
    if not redirect_uri:
        redirect_uri = urllib.parse.urljoin(request.url_root, "auth/oidc/callback")
    autocreate_raw = saved.get("oidc_autocreate")
    if autocreate_raw is None:
        autocreate = os.environ.get("OIDC_AUTOCREATE", "1") != "0"
    else:
        autocreate = autocreate_raw == "1"
    return {
        "issuer": issuer,
        "client_id": client_id,
        "client_secret": resolve("oidc_client_secret", cfg["OIDC_CLIENT_SECRET"]),
        "redirect_uri": redirect_uri,
        "scope": resolve("oidc_scope", cfg["OIDC_SCOPE"]),
        "default_role": resolve("oidc_default_role", cfg["OIDC_DEFAULT_ROLE"]),
        "autocreate": autocreate,
        "enabled": bool(issuer and client_id),
        "panel": {key: saved.get(key, "") for key in OIDC_SETTING_KEYS},
    }


def _http_json(url: str, data: dict | None = None, headers: dict | None = None) -> dict:
    body = None
    hdrs = {"Accept": "application/json"}
    if headers:
        hdrs.update(headers)
    if data is not None:
        body = urllib.parse.urlencode(data).encode()
        hdrs["Content-Type"] = "application/x-www-form-urlencoded"
    req = urllib.request.Request(url, data=body, headers=hdrs)
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode())


def get_discovery() -> dict:
    # Discovery-Dokument wird im Cache (settings-Tabelle) gehalten und nur
    # bei Issuer-Wechsel neu geladen (Admin-Panel loescht den Eintrag).
    issuer = get_config()["issuer"]
    db = get_db()
    row = db.execute(
        "SELECT value FROM settings WHERE key = 'oidc_discovery'"
    ).fetchone()
    if row is not None:
        cached = json.loads(row["value"])
        if cached.get("issuer") == issuer:
            return cached
    doc = _http_json(f"{issuer}/.well-known/openid-configuration")
    db.execute(
        "INSERT INTO settings (key, value) VALUES ('oidc_discovery', ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (json.dumps(doc),),
    )
    db.commit()
    return doc


def make_pkce() -> tuple[str, str]:
    # PKCE S256: Verifier zufaellig, Challenge = SHA256(Verifier), Base64-URL
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b"=").decode()
    return verifier, challenge


def build_authorize_url(discovery: dict, state: str, nonce: str, code_challenge: str) -> str:
    cfg = get_config()
    params = {
        "response_type": "code",
        "client_id": cfg["client_id"],
        "redirect_uri": cfg["redirect_uri"],
        "scope": cfg["scope"],
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{discovery['authorization_endpoint']}?{urllib.parse.urlencode(params)}"


def exchange_code(discovery: dict, code: str, code_verifier: str) -> dict:
    cfg = get_config()
    return _http_json(
        discovery["token_endpoint"],
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": cfg["redirect_uri"],
            "client_id": cfg["client_id"],
            "client_secret": cfg["client_secret"],
            "code_verifier": code_verifier,
        },
    )


def fetch_userinfo(discovery: dict, access_token: str) -> dict:
    return _http_json(
        discovery["userinfo_endpoint"], headers={"Authorization": f"Bearer {access_token}"}
    )
