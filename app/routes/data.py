import sqlite3

from flask import Blueprint, Response, flash, g, redirect, render_template, request, url_for
from werkzeug.utils import secure_filename

from ..auth import login_required, role_required
from ..db import get_db
from ..exports.data import catalog_document, course_document, dumps, full_document
from ..importer import DataImportError, import_document, parse_document
from ..permissions import PERM_EXPORT, load_course

bp = Blueprint("data", __name__)


def _download(document, filename):
    return Response(
        dumps(document),
        mimetype="application/json",
        headers={"Content-Disposition": f"attachment; filename={filename}"},
    )


@bp.route("/courses/<int:course_id>/export.json")
@login_required
def export_course(course_id):
    db = get_db()
    course, error = load_course(db, course_id, PERM_EXPORT)
    if error:
        return error
    name = secure_filename(course["title"]) or f"Kurs_{course_id}"
    return _download(course_document(db, course_id), f"Schwimmplaner_Kurs_{name}.json")


@bp.route("/exercises/export.json")
@login_required
def export_catalog():
    return _download(
        catalog_document(get_db()), "Schwimmplaner_Uebungs_Materialkatalog.json"
    )


@bp.route("/data/export.json")
@role_required("admin")
def export_full():
    return _download(full_document(get_db()), "Schwimmplaner_Gesamtdaten.json")


@bp.route("/courses/import", methods=["GET", "POST"])
@role_required("trainer")
def import_course():
    return _import("course")


@bp.route("/exercises/import", methods=["GET", "POST"])
@role_required("trainer")
def import_catalog():
    return _import("catalog")


@bp.route("/data/import", methods=["GET", "POST"])
@role_required("admin")
def import_full():
    return _import("full")


def _import(kind):
    titles = {
        "course": "Kurs importieren",
        "catalog": "Übungs-/Materialkatalog importieren",
        "full": "Gesamtdaten importieren",
    }
    descriptions = {
        "course": "Importiere eine JSON-Datei mit einem Kurs, seinen Trainingsplänen und den referenzierten Katalogdaten.",
        "catalog": "Importiere eine JSON-Datei mit Übungen, Materialien, Kategorien und Tags.",
        "full": "Importiere eine JSON-Datei mit Ordnern, Kursen, Plänen und dem vollständigen Trainings-/Materialkatalog.",
    }
    error = None
    if request.method == "POST":
        upload = request.files.get("file")
        db = get_db()
        try:
            if upload is None or not upload.filename:
                raise DataImportError("Bitte eine JSON-Datei auswählen.")
            document = parse_document(upload.read(), kind)
            result = import_document(db, document, g.user["id"])
            db.commit()
            flash(
                f"Import abgeschlossen: {result['courses']} Kurs/Kurse, "
                f"{result['plans']} Pläne, {result['exercises']} Übungen."
            )
            if kind == "course" and result["course_ids"]:
                return redirect(url_for("courses.detail", course_id=result["course_ids"][0]))
            if kind == "course":
                return redirect(url_for("courses.index"))
            if kind == "catalog":
                return redirect(url_for("exercises.index"))
            return redirect(url_for("admin.dashboard"))
        except DataImportError as exc:
            db.rollback()
            error = str(exc)
        except sqlite3.Error:
            db.rollback()
            error = "Die Daten konnten nicht importiert werden. Bitte Datei und Berechtigungen prüfen."
    return render_template(
        "data_import.html", kind=kind, title=titles[kind], description=descriptions[kind],
        error=error,
    ), (400 if error else 200)
