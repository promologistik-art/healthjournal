# Backend

Python 3.12+, FastAPI, asyncpg, PostgreSQL.

Run locally:

```bash
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Liveness: `GET /v1/health`. Database readiness, migrations, auth, and business endpoints are
implemented in subsequent vertical slices. Never configure this service to use the Telegram
bot's production database.
