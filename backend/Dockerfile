FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /srv/healthjournal
COPY backend/requirements.txt backend/requirements.txt
RUN pip install --no-cache-dir -r backend/requirements.txt

COPY backend/app backend/app
COPY backend/scripts backend/scripts
COPY database database

RUN useradd --system --uid 10001 --create-home healthjournal \
    && chown -R healthjournal:healthjournal /srv/healthjournal
USER healthjournal

WORKDIR /srv/healthjournal/backend
EXPOSE 8000
CMD ["sh", "-c", "python scripts/migrate.py && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
