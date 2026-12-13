# Schwimmplaner

Trainings- und Kursplanverwaltung für Schwimmkurse als leichtgewichtige Web-App
(ein Docker-Container, SQLite, PWA für mobilen Zugang mit Offline-Zugriff auf
bereits aufgerufene Pläne).

## Funktionen

- **Ordnersystem** – beliebig verschachtelte Ordner, Kurse werden Ordnern zugeordnet
- **Kurse** mit **Gesamtplan**: Lerneinheiten mit Thema und Zeitumfang
- **Übungskatalog**: Inhalt, Ort, Medien/Hilfsmittel, Bemerkungen, Kategorien, Tags
- **Trainingspläne** pro Kurs, Darstellung wie Vorlage (Zeit / Thema / Inhalte-Übung /
  Ort / Medien-Hilfsmittel / Bemerkungen), Übungen per Klick aus dem Katalog übernehmen
- **Tags** für Übungen und Pläne, Filter im Katalog
- **Export** als **PDF** (A4 quer) und **XLSX**
- **Login**: OIDC (PocketID, Code Flow + PKCE) **und** lokale Benutzer
- **Sichere Sessions**: Serverseitige Sessions in SQLite, HttpOnly-Cookie
  (SameSite=Lax, Secure hinter HTTPS), Idle-Timeout + absolute Lifetime,
  CSRF-Schutz bei allen schreibenden Aktionen, Passwörter als PBKDF2-Hashes
- **Rollen**: Admin / Kursadmin / Trainer / Betrachter
- **Benutzerbezogene Kurse**: Jeder Benutzer kann eigene Kurse und Trainingspläne
  erstellen. Kurse lassen sich für einzelne Benutzer freigeben
  (Betrachter/Export oder Bearbeiter) oder für alle Benutzer auf einmal
  (Buttons "Allen Betrachter/Export geben" / "Allen Bearbeiterstatus geben").
  Admins und Kursadmins haben Zugriff auf alle Kurse; Kursadmins können alle
  Kurse bearbeiten, haben aber keinen Zugriff auf App-Daten (Benutzer,
  Einstellungen, Adminbereich).
- **Farbschemata**: 7 Themes (inkl. dunklem Nachtmodus). Admin setzt im
  **Adminbereich** (`/admin`) unter Darstellung den Standard und kann dort
  **eigene Farbschemata** mit eigenen Farben erstellen, bearbeiten und löschen;
  jeder Nutzer wählt unter `/profil/darstellung` sein eigenes Schema
  (oder "Standard folgen").

## Schnellstart

```bash
cp .env.example .env
# SECRET_KEY setzen: openssl rand -hex 32
docker compose up -d --build
```

Beim ersten Start wird automatisch ein Admin-Account erzeugt. Nutzername und
Passwort stehen im Container-Log:

```bash
docker logs schwimmplaner
```

Die App ist danach unter `http://<Host-IP>:8080` erreichbar – **ohne eingebauten
Reverse Proxy**. Der bereits vorhandene Reverse Proxy zeigt einfach auf Port 8080.

## PocketID einrichten

1. In PocketID einen neuen Client anlegen (Confidential, Code Flow + PKCE).
2. Redirect-URI: `https://<deine-app-url>/auth/oidc/callback` bzw. `http://<ip>:8080/auth/oidc/callback`
3. In `.env` eintragen: `OIDC_ISSUER`, `OIDC_CLIENT_ID`, `OIDC_CLIENT_SECRET`,
   `OIDC_REDIRECT_URI` und optional `OIDC_ADMIN_SUBJECTS` (Komma-Liste von
   PocketID-Benutzernamen, die automatisch Admin sind).
4. `docker compose up -d` neu starten. Auf der Loginseite erscheint der Button
   „Mit PocketID anmelden“. Neue OIDC-Benutzer erhalten die Rolle aus
   `OIDC_DEFAULT_ROLE` (Standard: Betrachter); Rollen können von Admins in der
   Benutzerverwaltung geändert werden. Lokale Benutzer bleiben unabhängig davon
   bestehen.

## Mobile Zugang (Android)

Die Web-App ist für Smartphones optimiert (Mobile Web View): kompakte Navigation,
 horizontal scrollbare Tabellen, große Touch-Flächen. Als PWA installierbar
 („Zum Startbildschirm hinzufügen"), Pläne sind offline über den
 Service-Worker verfügbar.

Die App ist eine installierbare PWA: In Chrome/Android → Menü →
„Zum Startbildschirm hinzufügen“.

**Offline nutzen:** Bereits einmal aufgerufene Trainingspläne werden lokal
gespeichert und sind offline lesbar. Über den Button **„🔄 Sync"** auf der
Kurse-Seite werden – als installierte App (PWA) – alle für dich sichtbaren
Kurse und Pläne mit einem Klick auf dem Gerät gespeichert. Gespeichert werden
dabei nur Kurse und Pläne, die dir gehören oder die für dich freigegeben
wurden (Admins und Kursadmins erfassen automatisch alle). Der Plan-Editor
lässt sich auch offline bearbeiten: Änderungen werden lokal vorgehalten
(gelbes Banner) und automatisch synchronisiert, sobald wieder eine Verbindung
besteht (auch beim nächsten Öffnen der App).

**Sync im Browser vs. in der installierten App:** Im normalen Browser
(kein Standalone-Modus) speichert der Sync-Button nichts offline – er lädt
die Daten einmalig neu vom Server. Offline-Speichern und Offline-Bearbeitung
sind der installierten PWA vorbehalten.

**Merging bei Konflikten:** Offline werden nur die tatsächlich geänderten
Felder übertragen. Beim Synchronisieren werden deine Änderungen mit dem
gleichzeitig von anderen geänderten Stand **zusammengeführt**: Felder, die
nur andere geändert haben, bleiben erhalten; Felder, die du offline geändert
hast, gewinnen. Das Banner zeigt an, wie viele Änderungen übernommen und
Konflikte zusammengeführt wurden.

**Grenzen der Offline-Funktion:**
- Offline verfügbar sind nur Pläne/Seiten, die man zuvor online geöffnet hat
  (oder per „Sync" in der installierten App heruntergeladen wurden)
- Offline-Speichern funktioniert nur in der installierten PWA, nicht im
  normalen Browser (dort lädt Sync die Daten nur einmalig neu)
- Die Synchronisierung benötigt eine noch gültige Anmeldung (bis zu 12 h)
- Wurde dasselbe Feld gleichzeitig offline und online geändert, gewinnt die
  offline Änderung
- Übungen aus dem Katalog lassen sich offline nur aus dem bereits geladenen
  Formular übernehmen, nicht neu nachschlagen

## Konfiguration (`.env`)

| Variable | Bedeutung |
|---|---|
| `SECRET_KEY` | Pflicht, ≥ 32 Zeichen, sichert Sessions |
| `DEFAULT_ADMIN_USER` / `DEFAULT_ADMIN_PASSWORD` | erster Admin (Passwort leer = Zufall im Log) |
| `OIDC_*` | PocketID-Anbindung (siehe oben) |
| `SESSION_LIFETIME_HOURS` | absolute Session-Laufzeit (Standard 12 h) |
| `SESSION_IDLE_HOURS` | Idle-Timeout (Standard 2 h) |
| `URL_SCHEME` | `https` setzen, wenn HTTPS-Proxy vorgeschaltet ist (Secure-Cookie) |
| `PORT` | Container-Port (Standard 8080) |

Daten liegen in `/data` (SQLite + Schlüsseldatei) – Volume `schwimmplaner-data`.
Backup genügt: `docker run --rm -v schwimmplaner-data:/data -v $PWD:/backup alpine tar czf /backup/data.tgz /data`.

## Ohne Docker (Entwicklung)

```bash
pip install -r requirements.txt
export SECRET_KEY=$(python -c "import secrets; print(secrets.token_urlsafe(48))")
export DATA_DIR=./data
python wsgi.py  # http://localhost:8080
```

## Projektstruktur

```
app/
  schema.sql          Datenbankschema (SQLite)
  auth.py             Sessions, Passwörter, Rollen, CSRF
  oidc.py             OIDC (Discovery, PKCE, Token-Exchange, Userinfo)
  helpers.py          Tags, Ordnerbaum
  routes/             main, auth, folders, courses, plans, exercises, users
  exports/            PDF (reportlab), XLSX (openpyxl)
  templates/          Jinja2-Templates (deutsch)
  static/             CSS, JS, Service Worker (Offline), Manifest
wsgi.py               Waitress-Start
```

## Troubleshooting

**`sqlite3.OperationalError: unable to open database file`**
Das gemountete `/data`-Verzeichnis gehörte nicht dem Container-Benutzer. Seit dem
Entrypoint-Fix werden die Rechte beim Start automatisch korrigiert – einfach
`docker compose up -d --build` (Image neu bauen) und erneut starten. Bei
Bind-Mounts (`./data:/data`) gilt dasselbe: der Entrypoint setzt den Besitzer
auf UID 1000.
