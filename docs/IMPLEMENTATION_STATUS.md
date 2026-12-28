# Implementation status

## Foundation on `feature/mvp-foundation`
- [x] Initialize repository and isolated implementation branch.
- [x] Android Gradle project and Compose shell with the five approved sections.
- [x] FastAPI liveness and PostgreSQL readiness endpoints.
- [x] Async PostgreSQL connection pool and environment configuration.
- [x] Initial PostgreSQL schema draft: accounts, devices, linked identities, measurements,
      medication catalog and intake, sync mutations/changes/cursors/conflicts, care invitations,
      relationships, permissions, notifications, and audit events.
- [x] Checksum-verified SQL migration runner.
- [x] Local PostgreSQL Docker Compose service.
- [x] Basic API liveness test.
- [ ] Anonymous account and device registration, sessions and identity linking.
- [ ] Room entities, DAOs and offline repositories.
- [ ] Measurement and medication endpoints.
- [ ] Sync push/pull and conflict resolution.
- [ ] Reports, exports, and full integration tests.

This is the initial technical foundation, not a finished MVP. CI/build execution has not yet
been run in this environment. No production service or database has been touched. Nothing has
been merged into `main`.
