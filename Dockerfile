FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MANDARIN_DB=/data/mandarin.sqlite3
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt \
    && useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin mandarin \
    && install -d -o mandarin -g mandarin -m 700 /data
COPY app.py game.py forecast.py reports.py schema.sql ./
COPY web ./web

USER mandarin
VOLUME /data
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --start-interval=1s \
    CMD ["python", "-c", "import urllib.request as r; r.urlopen('http://127.0.0.1:8000/health', timeout=4)"]
# Один процесс: партия хранится в одном файле SQLite.
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000"]
