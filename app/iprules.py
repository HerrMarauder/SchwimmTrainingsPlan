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
    """IP-Regeln fuer einen Account auswerten. Nur wirksam, wenn im
    Account aktiviert. Regeln laufen nach position (aufsteigend), die erste
    passende Regel gewinnt; ohne Treffer gilt: erlaubt."""
    if not user["ip_rules_enabled"]:
        return True
    try:
        ip = ipaddress.ip_address(client_ip())
    except ValueError:
        # Regeln aktiv, aber keine auswertbare Adresse -> sicherheitshalber ablehnen
        return False
    for rule in db.execute("SELECT cidr, action FROM ip_rules ORDER BY position, id"):
        net = parse_network(rule["cidr"])
        if net is not None and ip.version == net.version and ip in net:
            return rule["action"] == "allow"
    return True
