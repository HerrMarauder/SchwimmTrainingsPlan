import ipaddress

from flask import current_app, request

# Moegliche Wirkungen einer Regel: allow = Anmeldung erlaubt, deny = abgelehnt
RULE_ACTIONS = ("allow", "deny")

# Cache fuer die geparsten TRUSTED_PROXIES-Netze (Schluessel = Roh-String)
_trusted_cache: dict = {}


def _trusted_networks():
    # TRUSTED_PROXIES (IP oder CIDR, kommasepariert) einmalig parsen; nur
    # Verbindungen aus diesen Netzen duerfen X-Forwarded-For beisteuern
    raw = current_app.config.get("TRUSTED_PROXIES", "")
    if raw in _trusted_cache:
        return _trusted_cache[raw]
    nets = []
    for part in (raw or "").split(","):
        part = part.strip()
        if not part:
            continue
        try:
            nets.append(ipaddress.ip_network(part, strict=False))
        except ValueError:
            continue
    _trusted_cache[raw] = nets
    return nets


def _matches(ip_str: str, nets) -> bool:
    try:
        ip = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    return any(ip.version == n.version and ip in n for n in nets)


def client_ip() -> str:
    # Echte Klient-IP ermitteln. Zwei Modi:
    # - TRUSTED_PROXIES gesetzt: strikt. Nur eine Direktverbindung aus einem
    #   vertrauten Netz darf X-Forwarded-For beisteuern; dann gewinnt das
    #   rechte Kettenglied, das selbst kein vertrauter Proxy ist. So kann ein
    #   Klient die Kette nicht per eingeschleusten Headern faelschen.
    # - Ohne TRUSTED_PROXIES: einfacher Bestandmodus. XFF wird nur vertraut,
    #   wenn die Direktverbindung aus einem privaten/lokalen Netz kommt
    #   (typischer Reverse Proxy); dann gilt der erste Eintrag.
    remote = request.remote_addr or ""
    forwarded = (request.headers.get("X-Forwarded-For") or "").strip()
    nets = _trusted_networks()
    if nets:
        if not _matches(remote, nets):
            return remote
        if not forwarded:
            return remote
        hops = [h.strip() for h in forwarded.split(",") if h.strip()]
        for hop in reversed(hops):
            if not _matches(hop, nets):
                return hop
        # Kette enthaelt nur vertraute Proxys (z. B. Healthcheck) -> Direkt-IP
        return remote
    try:
        remote_ip = ipaddress.ip_address(remote)
        remote_is_local = remote_ip.is_private or remote_ip.is_loopback
    except ValueError:
        remote_is_local = False
    if forwarded and remote_is_local:
        return forwarded.split(",")[0].strip()
    return remote


def parse_network(cidr: str):
    # Einzelne IP oder CIDR (z. B. 192.168.1.5 oder 192.168.0.0/24)
    try:
        return ipaddress.ip_network((cidr or "").strip(), strict=False)
    except ValueError:
        return None


def login_allowed(db, user) -> bool:
    """IP-Regeln fuer einen Account auswerten. Eigene Konto-Regeln gewinnen;
    ohne eigene greifen die Standard-Regeln (user_id IS NULL). Regeln laufen
    nach position (aufsteigend), die erste passende Regel gewinnt; ohne
    Treffer gilt: erlaubt. Ganz ohne Regeln ist die Anmeldung unbeschraenkt."""
    own = db.execute(
        "SELECT COUNT(*) AS c FROM ip_rules WHERE user_id = ?", (user["id"],)
    ).fetchone()["c"]
    if own:
        rules = db.execute(
            "SELECT cidr, action FROM ip_rules WHERE user_id = ? ORDER BY position, id",
            (user["id"],),
        ).fetchall()
    else:
        rules = db.execute(
            "SELECT cidr, action FROM ip_rules WHERE user_id IS NULL ORDER BY position, id"
        ).fetchall()
    if not rules:
        return True
    try:
        ip = ipaddress.ip_address(client_ip())
    except ValueError:
        # Regeln vorhanden, aber keine auswertbare Adresse -> sicherheitshalber ablehnen
        return False
    for rule in rules:
        net = parse_network(rule["cidr"])
        if net is not None and ip.version == net.version and ip in net:
            return rule["action"] == "allow"
    return True
