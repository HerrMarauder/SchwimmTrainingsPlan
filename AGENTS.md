# Schwimmplaner – Arbeitskonventionen

Diese Regeln gelten für alle zukünftigen Änderungen am Code (manuell und durch
KI-Agenten).

## Kommentare

- Kurze, deutsche Kommentare im Code einfügen, wo Verhalten nicht offensichtlich ist
  (Warum, nicht Was): Berechtigungslogik, Migrationen, Offline-/Sync-Merging,
  Rundungsregeln, Format-Besonderheiten.
- Kommentare knapp halten (1–3 Zeilen). Keine Kommentare für trivial lesbaren Code.
- Abschnittsüberschriften in `app/static/app.js` (Stil: `// ---------- Thema ----------`)
  beibehalten und für neue Abschnitte weiterführen.

## Entscheidungen

- Bei mehrdeutigen Anforderungen oder designrelevanten Entscheidungen zuerst kurz
  beim Nutzer nachfragen (mit 2–4 konkreten Optionen), bevor größere Umsetzungen
  erfolgen. Kleinere, offensichtliche Details können selbständig entschieden werden.

## Architektur (Kurzreferenz)

- Flask App-Factory `create_app()` (`app/__init__.py`), Blueprints in `app/routes/`.
- SQLite über plain `sqlite3` (`app/db.py`), keine ORM. Schema in `app/schema.sql`;
  Änderungen am Schema immer zusätzlich als `_ensure_column`/Migration in
  `init_db()` umsetzen, damit bestehende Datenbanken ohne Import weiterlaufen.
- Berechtigungen zentral in `app/permissions.py` (`PERM_*`, `load_course`,
  `load_plan`, `visible_courses_filter`). Sichtbarkeitslogik nie doppelt
  implementieren — Kurse-Seite und Offline-Manifest nutzen dieselbe Funktion.
- Fehlerantworten aus `load_course`/`load_plan` sind fertige Seiten
  (`error.html`) und werden mit `return error` durchgereicht.
- OIDC: Konfiguration aus Admin-Panel (`settings`-Tabelle) mit Env-Fallback,
  aufgelöst via `oidc.get_config()`. Leere Panel-Felder löschen statt `""` zu
  speichern, damit der Env-Fallback greift.
- Offline-Sync: op-basiertes Merging (`/api/plans/<id>/sync`), jede Aenderung mit
  `{base, value}`; Zahlenfelder numerisch vergleichen (keine Scheinkonflikte).
  Neue Planzeilen-Felder müssen in drei Stellen nachgezogen werden:
  `_plan_row.html`, `ROW_FIELDS` in `app.js`, `ITEM_FIELD_COLS` in `api.py`.
- Service-Worker: bei Änderungen an statischen Assets `CACHE` in
  `app/static/sw.js` um +1 erhöhen.

## Tests

- Smoke-Tests liegen außerhalb des Repos (`/tmp/smoke*.py`, DATA_DIR je
  `/tmp/sp-testN`, vor jedem Lauf löschen). Nach jeder Änderung die passende
  Suite plus Regression laufen lassen: `node --check app/static/app.js` und
  smoke3–8.
