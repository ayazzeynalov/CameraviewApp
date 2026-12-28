FROM python:3.15-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

COPY requirements.txt ./requirements.txt
# Only ready-made packages whose checksums are known: no setup scripts run here.
RUN pip install --no-cache-dir --only-binary :all: --require-hashes -r requirements.txt

COPY alembic.ini ./alembic.ini
COPY migrations ./migrations
COPY app ./app

# Run as an unprivileged user. The UID is numeric so that Kubernetes can verify
# runAsNonRoot; only the snapshot directory is writable for it.
RUN useradd --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin app \
    && mkdir -p /app/storage/snapshots \
    && chown -R 10001:10001 /app/storage
USER 10001

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", "--no-server-header"]
