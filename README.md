# HealthJournal

Offline-first Android health journal with optional cloud synchronization.

## Project structure

- `android/` — Kotlin, Jetpack Compose, Room, Retrofit and WorkManager.
- `backend/` — FastAPI service and Docker image.
- `database/migrations/` — checksum-verified PostgreSQL migrations.
- `deploy/` — reverse-proxy template.
- `docs/` — architecture, implementation status and deployment notes.

## Local API stack

1. Copy `.env.example` to `.env`.
2. Set a long URL-safe `POSTGRES_PASSWORD` and use the same value in `DATABASE_URL`.
3. Set a different random `JWT_SECRET` (at least 32 bytes).
4. Start the isolated API and database:

   ```bash
   docker compose up -d --build
   ```

5. Check readiness:

   ```bash
   curl http://127.0.0.1:8000/v1/health/ready
   ```

The Compose stack binds PostgreSQL and the API to loopback only. For remote mobile access,
configure a dedicated hostname and TLS reverse proxy using
`deploy/nginx-healthjournal.conf`. Do not expose PostgreSQL publicly.

## Android builds

Debug APK:

```bash
gradle -p android :app:assembleDebug
```

Release bundle:

```bash
gradle -p android :app:bundleRelease
```

Configure the API URL at build time:

```bash
gradle -p android :app:assembleDebug -PHEALTHJOURNAL_API_BASE_URL=https://api.example.com/v1/
```

A release AAB built without a release keystore is unsigned and cannot be submitted to RuStore.
Release signing credentials are intentionally not stored in this repository.

## Product boundaries

The Telegram bot repository `promologistik-art/pressure` is a read-only product reference.
Its production bot and database are independent and are not modified by HealthJournal work.
