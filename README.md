# HealthJournal

HealthJournal is a personal health journal with Android and Web/PWA clients backed by one FastAPI service and PostgreSQL database.

## Project structure

- `android/` — Kotlin, Jetpack Compose, Room, Retrofit and WorkManager.
- `web/` — responsive browser client and installable PWA shell.
- `backend/` — FastAPI service and Docker image.
- `database/migrations/` — checksum-verified PostgreSQL migrations.
- `deploy/` — Nginx reverse-proxy template for the web app and API on one hostname.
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

The Compose stack binds PostgreSQL and the API to loopback only. Never expose PostgreSQL publicly.

## Web / PWA

The browser client is a static application in `web/`. It calls the API through the same-origin `/v1/` path; Nginx serves the client and proxies API requests to `127.0.0.1:8000`.

For local static preview:

```bash
python3 -m http.server 4173 --directory web
```

A working API requires a local reverse proxy to a non-production backend. Deployment instructions are in `web/README.md` and `deploy/nginx-healthjournal.conf`.

The PWA service worker caches only the application shell. Offline write-queue support is not yet implemented. The first browser session creates its own anonymous account. Cross-client Android/Web account recovery requires the Telegram identity-linking flow to be configured and exposed in the clients; until then, browser and Android profiles remain separate.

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
gradle -p android :app:assembleDebug -PHEALTHJOURNAL_API_BASE_URL=https://journal.pixispandora.xyz/v1/
```

A release AAB built without a release keystore is unsigned and cannot be submitted to RuStore. To sign locally or in a protected CI environment, provide `HEALTHJOURNAL_KEYSTORE_FILE`, `HEALTHJOURNAL_KEYSTORE_PASSWORD`, `HEALTHJOURNAL_KEY_ALIAS` and `HEALTHJOURNAL_KEY_PASSWORD`. Keep the keystore and passwords outside Git.

## Product boundaries

Telegram account recovery uses a dedicated HealthJournal bot. Set both `HEALTHJOURNAL_TELEGRAM_BOT_TOKEN` and `HEALTHJOURNAL_TELEGRAM_BOT_USERNAME` on the API server after creating/configuring that bot with BotFather and authorizing the `journal.pixispandora.xyz` domain. Do not reuse the token of the independent pressure bot.

The Telegram bot repository `promologistik-art/pressure` is a read-only product reference. Its production bot and database are independent and are not modified by HealthJournal work.


The Web client now includes a Telegram account linking/recovery screen. It remains disabled until the dedicated HealthJournal bot token and username are configured on the API server.

Account recovery registers a fresh device installation on the receiving device; the existing installation proof is not overwritten unless recovery succeeds.

Android now has an in-app Telegram linking entry point. The browser and Android clients use the same verified Telegram identity endpoints; account recovery on Android is still being kept separate until local unsynced data can be safely handled.
