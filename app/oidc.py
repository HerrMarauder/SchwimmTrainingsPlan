import base64
import hashlib
import json
import secrets
import urllib.parse
import urllib.request

from flask import current_app

from .db import get_db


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
    issuer = current_app.config["OIDC_ISSUER"]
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
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()
    ).rstrip(b"=").decode()
    return verifier, challenge


def build_authorize_url(discovery: dict, state: str, nonce: str, code_challenge: str) -> str:
    cfg = current_app.config
    params = {
        "response_type": "code",
        "client_id": cfg["OIDC_CLIENT_ID"],
        "redirect_uri": cfg["OIDC_REDIRECT_URI"],
        "scope": cfg["OIDC_SCOPE"],
        "state": state,
        "nonce": nonce,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return f"{discovery['authorization_endpoint']}?{urllib.parse.urlencode(params)}"


def exchange_code(discovery: dict, code: str, code_verifier: str) -> dict:
    cfg = current_app.config
    return _http_json(
        discovery["token_endpoint"],
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": cfg["OIDC_REDIRECT_URI"],
            "client_id": cfg["OIDC_CLIENT_ID"],
            "client_secret": cfg["OIDC_CLIENT_SECRET"],
            "code_verifier": code_verifier,
        },
    )


def fetch_userinfo(discovery: dict, access_token: str) -> dict:
    return _http_json(
        discovery["userinfo_endpoint"], headers={"Authorization": f"Bearer {access_token}"}
    )
