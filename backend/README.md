# Backend

Python 3.12+, FastAPI, asyncpg, PostgreSQL.

Start PostgreSQL from the repository root:

```bash
docker compose up -d postgres
```

Create `backend/.env` from the root `.env.example` (or export the variables), then run:

```bash
cd backend
python3 -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt
python scripts/migrate.py
uvicorn app.main:app --reload
```

Endpoints:
- `GET /v1/health` — liveness.
- `GET /v1/health/ready` — database readiness.
- `POST /v1/accounts/anonymous` — create an anonymous account and device session.
- `POST /v1/auth/refresh` — rotate refresh token.
- `POST /v1/auth/logout` — revoke refresh session.
- `GET /v1/account/me` — validate access token and return current account/device.

Never configure this service to use the Telegram bot's production database.
