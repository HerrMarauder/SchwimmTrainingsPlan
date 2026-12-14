# Schwimmplaner

Trainings- und Kursplanverwaltung für Schwimmkurse als leichtgewichtige Web-App
(ein Docker-Container, SQLite, PWA für mobilen Zugang mit Offline-Zugriff auf
bereits aufgerufene Pläne).

## Funktionen

- **Ordnersystem** – beliebig verschachtelte Ordner, Kurse werden Ordnern zugeordnet
- **Kurse** mit **Gesamtplan**: Lerneinheiten mit Thema und Zeitumfang; neben
  Praxis-Einheiten auch **Theorie-Einheiten** (ohne Bahnen/Strecke, im Kurs
  gemischt sortierbar, mit Badge gekennzeichnet)
- **Übungskatalog**: Inhalt, Ort, Medien/Hilfsmittel, Bemerkungen, Kategorien, Tags;
  Übungen und Materialien tragen einen **Einsatzbereich** (Praxis / Theorie /
  Theorie & Praxis) und sind danach filterbar – Plan-Editoren bieten nur passende
  Übungen an
- **Trainingspläne** pro Kurs, Darstellung wie Vorlage (Zeit / Thema / Inhalte-Übung /
  Ort / Medien-Hilfsmittel / Bemerkungen), Übungen über **„Aus Katalog wählen"** in einem
  Dialog mit Details und Mehrfachauswahl einfügen
- **Tags** für Übungen und Pläne, Filter im Katalog
- **IP-Zugriffsregeln** (Adminbereich): Anmeldungskontrolle nach IP-Adresse.
  **Standard-Regeln** gelten automatisch für alle Konten; **konto-eigene Regeln**
  (eigene Seite je Konto) ersetzen sie für dieses Konto. Regeln bestehen aus
  IP/CIDR (z. B. `192.168.0.0/24`) und Wirkung (Erlauben/Ablehnen), sind frei
  sortierbar und werden von oben nach unten geprüft – die erste passende Regel
  gewinnt; passt keine, ist die Anmeldung erlaubt. Damit lässt sich z. B. der
  Default-Admin auf das lokale Netz beschränken. Hinter einem Reverse Proxy wird
  die `X-Forwarded-For`-Adresse verwendet, aber nur wenn die direkte Verbindung
  aus einem privaten/lokalen Netz kommt (kein Spoofing von außen).
- **Reverse-Proxy-Erkennung (`TRUSTED_PROXIES`)**: Sind IPs/CIDRs der Proxy
  gesetzt (kommasepariert, z. B. `TRUSTED_PROXIES=10.0.0.5,172.18.0.0/16`), gilt
  der strenge Modus: Nur Verbindungen aus diesen Netzen dürfen
  `X-Forwarded-For` beisteuern; die echte Klient-IP ist dann das rechte
  Kettenglied, das kein vertrauter Proxy ist (mehrere Proxy-Hops und von
  Klienten eingeschleuste Header werden korrekt aussortiert).
  Ohne die Variable gilt der einfache Bestandmodus wie oben.
- **Export** als **PDF** (A4 quer) und **PNG** (Bild, parallel zur PDF
  gerendert) – überall über einen gemeinsamen
  **Export-Button mit Formatauswahl** (PDF oder PNG). Jeder Plan-Export trägt
  den **Kursnamen mit Jahr(e)** in der Fußzeile; die linke Fußzeile mit
  Themen-Wiederholung entfällt. Statt der Übungseinheitsnummer zeigt der Export
  die **abgedeckten Lerneinheiten** (z. B. "Lerneinheit 1 bis 2" bzw. "LE 1–2").
  Im Kurs lassen sich über **„Alle exportieren …"** alle oder **nur ausgewählte
  Trainingspläne** (Teilauswahl per Checkbox, mit **„Alle auswählen"** und
  **„Alle zukünftigen (ab heute)"** als Auswahl-Helfer) exportieren – als PDF
  (eine Seite je Plan) oder als **ein langes PNG-Bild** (alle Seiten
  untereinander, getrennt durch eine gestrichelte Trennlinie).
  **Dateinamen**: `Kursplan_NAME_JAHR` für Kurs-Exporte,
  `Trainingsplan_KURS_JAHR_NAME` für Einzelpläne.
- **Duplizieren**: Kurse (inkl. aller Trainingspläne, neuer Besitzer ist der
  aktuelle Nutzer, ohne Freigaben), einzelne Trainingspläne (im selben Kurs,
  ans Ende sortiert) und Katalogübungen (inkl. Tags und Materialanforderungen)
  per Button duplizieren; Kopien erhalten den Zusatz " (Kopie)".
- **Trainingsmodus**: Vollbild-Ansicht zum Abarbeiten eines konkreten Plans
  (Start im Plan-Detail oder per ▶-Button in der Kursansicht). Führt Schritt
  für Schritt durch die Einheiten, zeigt je Übung Dauer/Bahnen/Strecke,
  Inhalte, Ort, Medien inkl. Materialkurzfassung und eine Vorschau der
  nächsten Einheit. **Optionaler Timer** pro Einheit mit automatischem
  Weiterwechsel, Fortschrittsbalken, Gesamtzeit, Signal (Farbwechsel +
  Vibration) und Bildschirm-Wachhalten (Wake Lock) – Standard ist manuelles
  Weiterklicken. Bedienbar per Touch oder Tastatur (←/→, Leertaste).
- **Login**: OIDC (PocketID, Code Flow + PKCE) **und** lokale Benutzer
- **Sichere Sessions**: Serverseitige Sessions in SQLite, HttpOnly-Cookie
  (SameSite=Lax, Secure hinter HTTPS), Idle-Timeout + absolute Lifetime,
  CSRF-Schutz bei allen schreibenden Aktionen, Passwörter als PBKDF2-Hashes
- **Rollen**: Admin / Kursadmin / Trainer / Betrachter
- **Benutzerbezogene Kurse**: Jeder Benutzer kann eigene Kurse und Trainingspläne
  erstellen. Kurse lassen sich freigeben
  - für einzelne Benutzer: **Ansehen** (nur Webansicht) / **Export**
    (Ansehen + PDF/PNG-Download) / **Bearbeiter**
  - für **Berechtigungsgruppen** (verwaltet von Admins/Kursadmins unter
    „Gruppen" im Menü)
  - für alle Benutzer auf einmal (Buttons "Allen Ansehen/Export/Bearbeiter
    geben") oder per **Popup mit Mehrfachauswahl** für mehrere Benutzer
    gleichzeitig (Button "Mehrere Benutzer …")
  Zählt ein Benutzer in mehreren Quellen (direkt, Gruppe, global), gilt die
  höchste Stufe. Admins und Kursadmins haben Zugriff auf alle Kurse;
  Kursadmins können alle Kurse bearbeiten, haben aber keinen Zugriff auf
  App-Daten (Benutzer, Einstellungen, Adminbereich).
  Bestehende Datenbanken werden beim Start automatisch auf die neuen Stufen
  migriert (alte "Betrachter/Export"-Freigaben bleiben "Ansehen").
- **Farbschemata**: 7 Themes (inkl. dunklem Nachtmodus). Admin setzt im
  **Adminbereich** (`/admin`) unter Darstellung den Standard und kann dort
  **eigene Farbschemata** mit eigenen Farben erstellen, bearbeiten und löschen;
  jeder Nutzer wählt unter `/profil/darstellung` sein eigenes Schema
  (oder "Standard folgen").
- **Gegebenheiten pro Kurs**: Dauer der Standard-Lerneinheit (Minuten),
  Bahnenlänge (m, 2 Nachkommastellen), Anzahl Bahnen, Teilnehmer- und
  Trainerzahl. Wochentag (Auswahl) und Uhrzeit sowie **Jahr(e)** des Kurses
  (fließen in Export-Fußzeile und Dateinamen ein) werden ebenfalls erfasst. Daraus berechnen Trainingspläne automatisch
  **Strecke = Bahnen × Bahnenlänge** (bzw. umgekehrt) und den
  **Materialbedarf** aus den Materialanforderungen der Übungen
  (Menge pro Teilnehmer und/oder pro Bahn). Da Übungen nacheinander laufen,
  zählt bei Geräten nur der **maximal gleichzeitige Bedarf** – nicht die Summe
  über alle Planzeilen. **Verbrauchsmaterial** (im Materialkatalog
  kennzeichnbar) wird dagegen über alle Einheiten **summiert**. In der
  **Webansicht** (Plan und
  Übungskatalog) und in den **Exporten** (PDF und PNG) wird die
  Materialanforderung je Übung in Kurzfassung in der Spalte
  **Medien/Hilfsmittel** mitgeführt, z. B. "Pullbuoy; Brett: 1 je TN, 2 je Bahn".
- **Lerneinheiten (LE)**: Jede Trainingseinheit und der Gesamtkurs werden
  aus dem Minutenansatz in LE umgerechnet – exakt und gerundet. Der Kurs
  legt fest, ob gerundet, exakt oder beides angezeigt wird; gerundet wird
  innerhalb eines einstellbaren Toleranzbands (Standard ±15 %) auf die
  nächste ganze LE.
- **Übungskatalog mit Bahnen/Strecke und Materialanforderungen**: Übungen
  speichern Standard-Bahnen und -Strecke als Hinweiswerte, die beim
  Übernehmen in einen Plan vorausgefüllt und dort angepasst werden können.
  Materialanforderungen (Name, Menge pro Teilnehmer/Bahn) fließen in den
  Materialbedarf des Plans ein. Beim Erstellen einer Übung kann Material frei
  eingetippt werden – neue Namen landen automatisch im **Materialkatalog**
  (`/materials`), der die zentrale Verwaltung (Benennen, Beschreiben, Als
  **Verbrauchsmaterial** kennzeichnen, Löschen nur wenn unbenutzt)
  übernimmt. Beim Einfügen aus dem Katalog-Dialog werden die Materialien mit
  angezeigt. Plan-Übungen ohne Katalogverknüpfung erscheinen im Reiter
  **"Nicht katalogisiert"** und lassen sich dort in einem Dialog mit Vorschau
  geordnet in den Katalog übernehmen (zugehörige Planzeilen werden optional
  mitverknüpft).
- **Drag & Drop**: Trainingspläne in der Kursansicht und Übungszeilen im
  Plan-Editor lassen sich am **⠿-Griff** per Maus **oder Touch** verschieben
  (Pointer-basiert, HTML5-Drag-und-Drop-frei – funktioniert daher auch auf
  Android).
- **Einheiten-Navigation**: Im Plan-Editor speichern Icon-Buttons die
  Änderungen und wechseln direkt zur ersten, vorherigen, nächsten oder
  letzten Einheit des Kurses (an den Grenzen ausgegraut). In der
  Plan-Detailansicht bleiben die Pfeile in der Ansicht und wechseln zwischen
  den Einheiten.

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
3. Eintragen – entweder in `.env` (`OIDC_ISSUER`, `OIDC_CLIENT_ID`,
   `OIDC_CLIENT_SECRET`, `OIDC_REDIRECT_URI`) oder direkt im **Adminbereich →
   OIDC-Anmeldung**. Das Panel zeigt die Umgebungswerte als Fallback an und
   füllt nur Lücken; der Client-Secret bleibt erhalten, wenn das Feld leer
   bleibt. Im Panel lassen sich zusätzlich die Standardrolle neuer
   OIDC-Benutzer und die **automatische Benutzeranlage** ein-/ausschalten.
4. Optional `OIDC_ADMIN_SUBJECTS` in `.env` (Komma-Liste von
   PocketID-Benutzernamen, die automatisch Admin sind).
5. `docker compose up -d` neu starten. Auf der Loginseite erscheint der Button
   „Mit PocketID anmelden“. Neue OIDC-Benutzer werden (sofern aktiviert)
   beim ersten Login automatisch mit der Standardrolle angelegt; Rollen
   können von Admins in der Benutzerverwaltung geändert werden. Lokale
   Benutzer bleiben unabhängig davon bestehen.

## Mobile Zugang (Android)

Die Web-App ist für Smartphones optimiert (Mobile Web View): kompakte Navigation,
 horizontal scrollbare Tabellen, große Touch-Flächen. Als PWA installierbar
 („Zum Startbildschirm hinzufügen"), Pläne sind offline über den
 Service-Worker verfügbar.

Die App ist eine installierbare PWA: In Chrome/Android → Menü →
„Zum Startbildschirm hinzufügen“.

**Offline nutzen (nur installierte PWA):** In der als App installierten
Version werden bereits einmal aufgerufene Trainingspläne lokal gespeichert und
sind offline lesbar. Über den Button **„🔄 Sync"** auf der
Kurse-Seite werden – als installierte App (PWA) – alle für dich sichtbaren
Kurse und Pläne mit einem Klick auf dem Gerät gespeichert. Gespeichert werden
dabei nur Kurse und Pläne, die dir gehören oder die für dich freigegeben
wurden (Admins und Kursadmins erfassen automatisch alle). Der Plan-Editor
lässt sich auch offline bearbeiten: Änderungen werden lokal vorgehalten
(gelbes Banner) und automatisch synchronisiert, sobald wieder eine Verbindung
besteht (auch beim nächsten Öffnen der App).

**Sync im Browser vs. in der installierten App:** Im normalen Browser
(kein Standalone-Modus) gibt es **keinen Offline-Cache** – gelesen und
bearbeitet wird ausschließlich online. Der Sync-Button lädt die Daten
einmalig neu vom Server. Offline-Speichern, Offline-Bearbeitung und
das Offline-Lesen sind der installierten PWA vorbehalten.

**Merging bei Konflikten:** Offline werden nur die tatsächlich geänderten
Felder übertragen. Beim Synchronisieren werden deine Änderungen mit dem
gleichzeitig von anderen geänderten Stand **zusammengeführt**: Felder, die
nur andere geändert haben, bleiben erhalten; Felder, die du offline geändert
hast, gewinnen. Das Banner zeigt an, wie viele Änderungen übernommen und
Konflikte zusammengeführt wurden.

**Grenzen der Offline-Funktion:**
- Offline verfügbar sind nur Pläne/Seiten, die man zuvor online geöffnet hat
  (oder per „Sync" in der installierten App heruntergeladen wurden)
- Offline-Funktionen (Speichern, Bearbeiten, Lesen) funktionieren nur in der
  installierten PWA; im normalen Browser ist die App rein online (dort lädt
  Sync die Daten nur einmalig neu)
- Die Synchronisierung benötigt eine noch gültige Anmeldung (bis zu 12 h)
- Wurde dasselbe Feld gleichzeitig offline und online geändert, gewinnt die
  offline Änderung
- Übungen aus dem Katalog lassen sich offline nur aus dem bereits geladenen
  Formular übernehmen, nicht neu nachschlagen

## Konfiguration (`.env`)

| Variable | Bedeutung |
|---|---|
| `SECRET_KEY` | Pflicht, ≥ 32 Zeichen, sichert Sessions (Start bricht ab, wenn kürzer; ohne Variable wird ein dauerhafter Schlüssel in `DATA_DIR/secret_key` erzeugt) |
| `DEFAULT_ADMIN_USER` / `DEFAULT_ADMIN_PASSWORD` | erster Admin (Passwort leer = Zufall im Log) |
| `OIDC_*` | PocketID-Anbindung (siehe oben; im Adminbereich überschreibbar, Panel füllt Lücken) |
| `OIDC_AUTOCREATE` | `0` = OIDC-Benutzer nicht automatisch anlegen (Standard: anlegen; auch im Adminbereich schaltbar) |
| `SESSION_LIFETIME_HOURS` | absolute Session-Laufzeit (Standard 12 h) |
| `SESSION_IDLE_HOURS` | Idle-Timeout (Standard 2 h) |
| `URL_SCHEME` | `https` setzen, wenn HTTPS-Proxy vorgeschaltet ist (Secure-Cookie) |
| `LOG_LEVEL` | Log-Level (Standard `INFO`); `docker logs` zeigt Start, Fehler und je Anfrage eine Access-Log-Zeile mit Direktverbindung |
| `ACCESS_LOG` | `0` = Access-Log-Zeilen abschalten (Standard: an) |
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
  exports/            PDF (reportlab), PNG (pymupdf + pillow)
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
