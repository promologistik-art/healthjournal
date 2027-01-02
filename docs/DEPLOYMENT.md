# HealthJournal deployment

## Safety boundaries

- Use a dedicated host or isolated VM for this service.
- Do not install the stack on the production Telegram bot host without a separate capacity and deployment review.
- Keep PostgreSQL bound to loopback/private networking only.
- Put the API behind HTTPS; the Android client rejects plain HTTP except the Android emulator host.
- Keep `.env`, JWT secrets and database passwords out of Git.
- Back up PostgreSQL and test restoration before accepting real user data.

## First start

1. Clone the repository to the dedicated host.
2. Copy `.env.example` to `.env`.
3. Generate a long URL-safe database password and put the same value in `POSTGRES_PASSWORD` and the password part of `DATABASE_URL`.
4. Generate a separate random `JWT_SECRET` of at least 32 bytes.
5. Run `docker compose up -d --build`.
6. Confirm `curl http://127.0.0.1:8000/v1/health/ready` returns `ready`.
7. Configure DNS and TLS for the dedicated API hostname. Adapt `deploy/nginx-healthjournal.conf` and reload Nginx.
8. Build Android with `-PHEALTHJOURNAL_API_BASE_URL=https://api.example.com/v1/`.

The API container applies unapplied SQL migrations at startup. Migration checksums are verified;
an edited historical migration causes startup to fail rather than silently changing the schema.

The optional Telegram notification worker is not started by default. After configuring a
**dedicated HealthJournal Telegram bot token** and enabling verified Telegram identities, start it
with `docker compose --profile notifications up -d notification-worker`. Do not reuse the token
of the existing production Telegram bot. The worker sends generic notices only, without medical
values.

## Operations

- Logs: `docker compose logs -f api` and `docker compose logs -f postgres`.
- Restart: `docker compose restart api`.
- Upgrade: pull the approved commit, then `docker compose up -d --build`.
- Backup: use `pg_dump` against the Postgres container; store encrypted backups off-host.
- Restore: rehearse into a separate database before production recovery.

The Compose file binds API and PostgreSQL ports to `127.0.0.1`; Nginx is the only intended
public ingress. This repository contains templates only. No server has been provisioned or changed.
