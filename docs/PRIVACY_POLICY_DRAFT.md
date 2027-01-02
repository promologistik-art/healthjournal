# Privacy policy draft — HealthJournal

> Not a publishable legal document. Replace every bracketed value and review the final hosting, retention, support and deletion procedures before submitting to RuStore.

**Effective date:** [DATE]  
**Service operator:** [LEGAL NAME / INDIVIDUAL ENTREPRENEUR]  
**Contact:** [SUPPORT EMAIL]  
**API hostname:** [API DOMAIN]  
**Jurisdiction / address:** [LEGAL ADDRESS]

## Data processed

HealthJournal creates an anonymous account when the app is first started. The app may process:
- a random account identifier and installation identifier;
- pressure, pulse and glucose measurements, including timestamps and comments;
- medication catalog entries and medication intake records;
- synchronization cursors, operation identifiers and conflict metadata;
- session and device security metadata.

Optional phone or Telegram identity linking is not enabled in the current test build and must not be described as available until the verification flows are released.

## Purposes

Data is used only to provide the journal, synchronize records between the user's devices, maintain account sessions, resolve synchronization conflicts and, when explicitly enabled, share selected pressure/glucose history with a mentor chosen by the patient.

Mentor access requires the patient to accept an invitation and grant explicit permissions. Medication history is not included in mentor permissions.

## Storage and transmission

Journal records are stored locally on the Android device and may be synchronized to the dedicated HealthJournal API and PostgreSQL database when the cloud service is configured. Network access in production must use HTTPS.

Session tokens are stored using Android Keystore-backed encryption. This does not mean that every local journal record is encrypted at rest. The operator must document server-side disk/database encryption and backup protection before public release.

## Sharing

HealthJournal does not sell personal data and does not include advertising in the current build. Data is not shared with a mentor unless the patient accepts an invitation and grants the relevant permission. The optional mentor notification worker sends generic notifications and must use a dedicated HealthJournal Telegram bot; it must not reuse another production bot's token.

## Retention and deletion

The user can delete individual journal records from the app; deletions are synchronized as tombstones so other devices do not restore them. The operator must define and publish the retention period for synchronization metadata, server backups, anonymous accounts and support records.

**Account deletion procedure:** [DESCRIBE THE VERIFIED ACCOUNT DELETION PROCESS AND SUPPORT CONTACT BEFORE RELEASE.]

## Security incidents and user requests

For access, correction, deletion or privacy questions, contact [SUPPORT EMAIL]. The operator must publish an incident-response contact and process before public release.

## Changes

Material changes to data processing will be reflected in an updated policy with a new effective date.
