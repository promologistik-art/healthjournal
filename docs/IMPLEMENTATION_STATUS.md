# Implementation status

## Implemented on `feature/mvp-foundation`

- [x] Android Kotlin/Compose project with the five approved journal sections.
- [x] Room local database, pressure/glucose/medication entities, history screens and local-first writes.
- [x] Local mutation queue; create and delete operations are persisted atomically with journal changes.
- [x] Android Keystore-backed installation identity and encrypted session-token storage.
- [x] Anonymous account bootstrap is repeatable only with the installation secret; the server stores only its SHA-256 hash.
- [x] Retrofit authentication client, configurable API base URL, refresh-token rotation.
- [x] WorkManager network-constrained immediate and periodic sync worker.
- [x] Backend anonymous authentication, session validation, refresh and logout.
- [x] Backend pressure/glucose CRUD with account scoping, revision checks and transactionally recorded change sequence.
- [x] Backend medication catalog and intake CRUD, revision-checked intake editing and sync events.
- [x] Backend sync push/pull/ack endpoints, operation idempotency key, per-account sequence and tombstones.
- [x] PostgreSQL schema and checksum-verified migrations, including installation credentials.
- [x] CI runs PostgreSQL migrations, Python compile checks/tests and Android debug assembly.

## Remaining before a user-testable cloud-connected MVP

- [ ] Configure and deploy a dedicated HealthJournal API/PostgreSQL environment; no server hostname or deployment approval has been supplied, so no production server has been touched.
- [ ] Build and verify the Android APK against that configured API endpoint.
- [ ] Persist and present synchronization conflicts, with explicit keep-server/keep-local resolution.
- [ ] Apply remote medication catalog and intake changes safely when the local device has pending edits.
- [ ] Add date/time selection and period filters to journal screens.
- [ ] Complete reports and CSV/XLSX/PDF export.
- [ ] Add phone recovery and Telegram identity linking adapters and verification flows.
- [ ] Complete care invitations, patient confirmation, permissions and notification outbox worker. The data model is present; mentor UI remains outside the initial MVP.
- [ ] Prepare RuStore listing assets and release bundle; production signing requires the release keystore and credentials.

The API base URL is supplied at Android build time through
`-PHEALTHJOURNAL_API_BASE_URL=https://your-api-host/v1/`. When it is empty, the app intentionally stays in local-only mode.

The Telegram bot repository `promologistik-art/pressure` and its production database remain unchanged.
No merge to `main`, production deployment or RuStore publication has been performed.
