FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

RUN apt-get update \
    && apt-get install -y --no-install-recommends gosu \
    && rm -rf /var/lib/apt/lists/* \
    && useradd --system --create-home --uid 1000 schwimmplaner

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app ./app
COPY wsgi.py entrypoint.sh ./
RUN chmod +x entrypoint.sh \
    && mkdir -p /data && chown schwimmplaner:schwimmplaner /data

ENV DATA_DIR=/data \
    PORT=8080

EXPOSE 8080

VOLUME ["/data"]

HEALTHCHECK --interval=60s --timeout=5s --start-period=10s \
    CMD python -c "import urllib.request,os; urllib.request.urlopen('http://127.0.0.1:'+os.environ.get('PORT','8080')+'/auth/login', timeout=4)"

ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["python", "wsgi.py"]
