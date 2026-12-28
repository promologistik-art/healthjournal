# Implementation status

## Implemented on `feature/mvp-foundation`
- [x] Android Gradle project and five-section navigation.
- [x] Room database, entities, DAO, local-first repository, and pending-operation queue.
- [x] Local Android screens for pressure, glucose, medication intake, home, and basic counts.
- [x] Pressure/glucose API create, list, revision-checked edit, and delete.
- [x] Medication catalog create/list/archive and medication intake create/list/delete.
- [x] Account/session authentication dependency shared by journal endpoints.
- [x] PostgreSQL schema, checksum migrations, and local development Compose service.
- [x] CI workflow for PostgreSQL-backed backend checks and Android debug assembly.

## Not yet implemented
- [ ] Execute CI and resolve any build/test failures.
- [ ] Android account bootstrap and encrypted credential persistence.
- [ ] API client and WorkManager sync worker to drain the Room pending-operation queue.
- [ ] Server-side idempotent mutation processing and full pull/push conflict protocol.
- [ ] Medication edit, full history filtering, date/time pickers, and polished validation.
- [ ] Reports by date range and PDF/Excel export.
- [ ] Phone/Telegram identity linking, care invitation UI, and RuStore release signing.

Deletes are hidden immediately from local journal lists and propagated as delete operations;
the server retains synchronization tombstones to prevent an offline device from restoring them.
No restore/trash interface is provided.

No production server or Telegram bot database has been touched. No merge to `main` or deployment
has been performed.
