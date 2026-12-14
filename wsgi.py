import logging
import os

from app import create_app
from waitress import serve

# Logging erst hier aktivieren: waitress und Flask loggen ueber das
# logging-Modul; ohne basicConfig waere docker logs praktisch leer
logging.basicConfig(
    level=os.environ.get("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

app = create_app()


class AccessLogMiddleware:
    # Zeile je Anfrage mit Direktverbindung und Methode/Pfad/Status,
    # damit Zugriffe und IP-Themen in docker logs nachvollziehbar sind
    def __init__(self, wsgi):
        self.wsgi = wsgi
        self.logger = logging.getLogger("sp.access")

    def __call__(self, environ, start_response):
        remote = environ.get("REMOTE_ADDR", "-")
        method = environ.get("REQUEST_METHOD", "-")
        path = environ.get("PATH_INFO", "-")

        def log_start(status, headers, exc_info=None):
            code = status.split(" ", 1)[0] if status else "-"
            self.logger.info('%s "%s %s" %s', remote, method, path, code)
            return start_response(status, headers, exc_info)

        return self.wsgi(environ, log_start)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    inner = app
    # Access-Log per ACCESS_LOG=0 abschaltbar, Standard an
    if os.environ.get("ACCESS_LOG", "1") != "0":
        inner = AccessLogMiddleware(app)
    serve(inner, host="0.0.0.0", port=port, threads=8, url_scheme=os.environ.get("URL_SCHEME"))
