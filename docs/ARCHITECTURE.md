# HealthJournal architecture

## Components
- Android: Kotlin, Jetpack Compose, Room, Retrofit, WorkManager.
- Backend: Python, FastAPI, asyncpg.
- Database: a dedicated PostgreSQL database.
- API prefix: `/v1`.

## Account ownership
The internal account UUID is the primary identity. Telegram is optional and may be linked later.
The Telegram bot and its production database remain independent and must not be modified.

## Offline-first synchronization
Android persists user changes to Room before attempting network delivery. Every mutation has
a client-generated operation UUID. The server enforces idempotency, revision checks, and an
account-scoped monotonic change sequence. Pull cursors are maintained per device. A stale base
revision creates a conflict; it never silently overwrites another version. Deletions are
propagated as tombstones so an old device cannot resurrect removed data.

## Care module
A care relationship is created only after the patient accepts an invitation. Permissions are
explicit and initially cover pressure, glucose, and history. Medication access is not granted.

## Data rules
Timestamps are stored as timezone-aware instants and rendered in the selected device timezone.
Glucose measurements carry explicit units. Medication dose and dose unit are structured fields;
comments remain free text. Medication intake stores a name snapshot so the history stays
understandable if the catalog item is later archived or renamed.
