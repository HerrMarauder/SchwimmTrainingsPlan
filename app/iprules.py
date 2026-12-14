import ipaddress

from flask import request

# Moegliche Wirkungen einer Regel: allow = Anmeldung erlaubt, deny = abgelehnt
RULE_ACTIONS = ("allow", "deny")


def client_ip() -> str:
    # Klient-IP ermitteln: Nur wenn die Direktverbindung aus einem privaten/
    # lokalen Netz kommt (typischer Reverse Proxy), wird X-Forwarded-For
    # vertraut; sonst zaehlt nur die tatsaechliche Remote-Adresse
    remote = request.remote_addr or ""
    forwarded = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    try:
        remote_is_local = ipaddress.ip_address(remote).is_private or ipaddress.ip_address(remote).is_loopback
    except ValueError:
        remote_is_local = False
    if forwarded and remote_is_local:
        return forwarded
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
