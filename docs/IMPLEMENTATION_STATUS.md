# Implementation status

## Completed foundation on `feature/mvp-foundation`
- [x] Isolated implementation branch; main remains unchanged.
- [x] Android Gradle project and Compose shell with five approved sections.
- [x] FastAPI liveness and PostgreSQL readiness endpoints.
- [x] Async PostgreSQL pool and environment configuration.
- [x] PostgreSQL schema draft for accounts, devices, identities, measurements, medication
      catalog/intake, sync mutations/changes/cursors/conflicts, care invitations/permissions,
      notifications, and audit events.
- [x] Deferred database constraints requiring exactly one matching detail row per measurement.
- [x] Checksum-verified migration runner and migration history.
- [x] Anonymous account/device bootstrap endpoint.
- [x] Short-lived signed access tokens and rotating hashed refresh tokens.
- [x] Session revocation and authenticated current-account endpoint.
- [x] Local PostgreSQL Docker Compose service and initial unit tests.

## Remaining MVP work
- [ ] Execute migrations and tests against PostgreSQL in CI.
- [ ] Room entities, DAOs, repositories, and local-first forms.
- [ ] Pressure, glucose, medication catalog and intake CRUD APIs.
- [ ] Push/pull synchronization, idempotency, per-device cursors, and conflict resolution.
- [ ] Android authentication bootstrap and secure token storage.
- [ ] Reports, PDF/Excel export, settings, and RuStore packaging.

No production server or database has been touched. No code has been merged into `main`.
