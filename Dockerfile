FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    STATE_DB_PATH=/data/state.db

WORKDIR /opt/telescope-notifier

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY app/ ./app/

RUN useradd --system --create-home --home-dir /home/notifier notifier \
    && mkdir -p /data \
    && chown -R notifier:notifier /data /opt/telescope-notifier

USER notifier
VOLUME ["/data"]

CMD ["python", "-m", "app.main"]
