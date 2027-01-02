# Implementation status

## Implemented on `feature/mvp-foundation`

### Android application
- [x] Kotlin/Jetpack Compose app with five approved sections: Home, Pressure, Glucose, Medications, Reports.
- [x] Room local database and local-first pressure, glucose, medication catalog and intake records.
- [x] Entry date/time pickers; glucose context uses the backend's validated enum values.
- [x] Client-side validation matches database ranges; medication dose units are not preselected as insulin units.
- [x] HTTPS is required for API URLs; cleartext is allowed only to the Android emulator host.
- [x] Local mutation queue; create/delete and queue writes are transactional.
- [x] Android Keystore-protected installation identity and encrypted session tokens.
- [x] Retrofit anonymous bootstrap, refresh-token rotation, Telegram identity linking and Telegram-based account recovery requests.
- [x] WorkManager immediate and periodic network sync; queued work does not cancel an active sync.
- [x] Local conflict persistence and a UI choice to keep the server or device version.
- [x] Period filters (7/30/90 days/all), CSV, native multi-page PDF and XLSX export.
- [x] HealthJournal launcher icon.

### Web / PWA
- [x] Responsive premium dark/light interface with theme persistence.
- [x] Anonymous browser profile and Telegram Login Widget linking/recovery using `@pressureJournal_bot` configuration; bot token remains a server secret.
- [x] Measurement create, edit and delete for pressure and glucose, with revision checks.
- [x] Medication catalog create, edit and archive; medication intake create, edit and delete.
- [x] Account-scoped local cache and offline mutation queue; offline creates, edits and deletes replay when connectivity returns.
- [x] Conflict-safe replay: failed revision checks retain queued changes instead of silently discarding them.
- [x] PWA shell caching and browser smoke coverage for desktop, mobile, CRUD and offline queue replay.

### Backend and database
- [x] FastAPI anonymous account/session lifecycle with installation proof.
- [x] Account-scoped pressure/glucose and medication catalog/intake endpoints.
- [x] Sync push/pull/ack with per-account sequence, tombstones and idempotent operation IDs.
- [x] Conflicts are persisted server-side, survive retried requests and can be resolved explicitly.
- [x] PostgreSQL checksum-verified migrations 001–007.
- [x] JWT signing secret minimum length validation.
- [x] Patient-confirmed mentor invitations, explicit permission grants/revocation, and mentor-only access to permitted pressure/glucose history.
- [x] Measurement-created mentor outbox events; pending notifications are hidden/cancelled when patient permissions are withdrawn.
- [x] Optional Telegram notification dispatcher with row leases, retry/backoff, permission re-checks and generic messages that contain no measurement values. It requires a separate HealthJournal bot token and verified Telegram identities.
- [x] Telegram Login Widget signature verification and account recovery APIs with a five-minute freshness window, unique account binding, replacement-device bootstrap and protection against unlinking the last recovery identity.
- [x] Account-scoped device listing and remote revocation of a lost device and its sessions.
- [x] Docker image, isolated Docker Compose API/PostgreSQL stack and HTTPS reverse-proxy template.

### CI
- [x] PostgreSQL migrations, Python compile checks and backend tests.
- [x] Android debug APK and release AAB build steps.
- [x] CI uploads APK and AAB artifacts; the release AAB is unsigned unless release signing credentials are configured.
- [x] Latest CI run passed: 26 backend tests, PostgreSQL migrations, Docker image build, Compose validation, Android debug APK and release AAB.

## Remaining before a cloud-connected user test

- [ ] Configure a dedicated API hostname, TLS and production secrets; deploy only after explicit approval.
- [ ] Build an Android package with that API URL and test real sync on two devices.
- [ ] Verify conflict resolution on-device for pressure, glucose and medication entries.
- [ ] Configure the dedicated Telegram bot token as a server secret and register `journal.pixispandora.xyz` in BotFather. The Web/PWA linking and recovery UI is implemented; Android recovery UI and physical-device verification remain separate tasks.
- [ ] Mentor UI remains outside the initial MVP.
- [ ] Refine report presentation and verify generated exports on physical Android devices; CSV, PDF and XLSX generation are implemented.
- [ ] Configure release keystore/signing, finalize the RuStore listing and privacy policy placeholders, capture real screenshots; submit only after separate approval.

The Android API URL is supplied at build time using
`-PHEALTHJOURNAL_API_BASE_URL=https://api.example.com/v1/`. An empty URL intentionally keeps
the app in local-only mode.

The Telegram bot repository `promologistik-art/pressure` and its production database remain
unchanged. No merge to `main`, production deployment or RuStore publication has been performed.
