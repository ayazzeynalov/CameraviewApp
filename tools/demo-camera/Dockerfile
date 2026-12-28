# A virtual IP camera for demos and tests: a drawn scene, served over RTSP with a password.
# It can be turned and zoomed over ONVIF, with the same user and password.
FROM bluenviron/mediamtx:1.23.0 AS mediamtx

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

COPY --from=mediamtx /mediamtx /usr/local/bin/mediamtx
COPY mediamtx.yml scene.py onvif_server.py camera.py ./

RUN useradd --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin app
USER 10001

EXPOSE 8554 8000

CMD ["python", "camera.py"]
