CREATE EXTENSION IF NOT EXISTS pgcrypto;
CREATE TABLE accounts (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
 status TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active','disabled','deletion_pending')),
 sync_version BIGINT NOT NULL DEFAULT 0 CHECK (sync_version >= 0),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 deleted_at TIMESTAMPTZ
);
CREATE TABLE account_settings (
 account_id UUID PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
 glucose_unit TEXT NOT NULL DEFAULT 'mmol_l' CHECK (glucose_unit IN ('mmol_l','mg_dl')),
 timezone TEXT NOT NULL DEFAULT 'Europe/Samara',
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE devices (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 installation_id UUID NOT NULL, device_name TEXT, public_key TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), last_seen_at TIMESTAMPTZ, revoked_at TIMESTAMPTZ,
 UNIQUE(account_id, installation_id)
);
CREATE TABLE linked_identities (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 provider TEXT NOT NULL CHECK(provider IN ('phone','telegram')), provider_user_id TEXT NOT NULL,
 verified_at TIMESTAMPTZ NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 UNIQUE(provider, provider_user_id), UNIQUE(account_id, provider)
);
CREATE TABLE verification_challenges (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 provider TEXT NOT NULL CHECK(provider IN ('phone','telegram')), destination_hash TEXT NOT NULL, code_hash TEXT,
 attempts SMALLINT NOT NULL DEFAULT 0 CHECK(attempts BETWEEN 0 AND 10),
 expires_at TIMESTAMPTZ NOT NULL, consumed_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE measurements (
 id UUID PRIMARY KEY, account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 kind TEXT NOT NULL CHECK(kind IN ('pressure','glucose')), measured_at TIMESTAMPTZ NOT NULL,
 comment TEXT, revision BIGINT NOT NULL DEFAULT 1 CHECK(revision > 0),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 deleted_at TIMESTAMPTZ, UNIQUE(id,kind), UNIQUE(account_id,id)
);
CREATE INDEX measurements_account_time_idx ON measurements(account_id, measured_at DESC) WHERE deleted_at IS NULL;
CREATE TABLE pressure_details (
 measurement_id UUID PRIMARY KEY, kind TEXT NOT NULL DEFAULT 'pressure' CHECK(kind='pressure'),
 systolic SMALLINT NOT NULL CHECK(systolic BETWEEN 40 AND 300),
 diastolic SMALLINT NOT NULL CHECK(diastolic BETWEEN 20 AND 200),
 pulse SMALLINT CHECK(pulse BETWEEN 20 AND 250),
 FOREIGN KEY(measurement_id,kind) REFERENCES measurements(id,kind) ON DELETE CASCADE,
 CHECK(systolic > diastolic)
);
CREATE TABLE glucose_details (
 measurement_id UUID PRIMARY KEY, kind TEXT NOT NULL DEFAULT 'glucose' CHECK(kind='glucose'),
 value NUMERIC(7,2) NOT NULL CHECK(value > 0 AND value <= 2000),
 unit TEXT NOT NULL CHECK(unit IN ('mmol_l','mg_dl')),
 measurement_context TEXT CHECK(measurement_context IN ('fasting','before_meal','after_meal','two_hours_after_meal','before_sleep','other')),
 FOREIGN KEY(measurement_id,kind) REFERENCES measurements(id,kind) ON DELETE CASCADE
);
CREATE TABLE medications (
 id UUID PRIMARY KEY, account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 name TEXT NOT NULL CHECK(length(trim(name)) > 0), form TEXT, default_dose_unit TEXT, notes TEXT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 deleted_at TIMESTAMPTZ, UNIQUE(account_id,id)
);
CREATE INDEX medications_account_name_idx ON medications(account_id,lower(name)) WHERE deleted_at IS NULL;
CREATE TABLE medication_entries (
 id UUID PRIMARY KEY, account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 medication_id UUID NOT NULL, medication_name_snapshot TEXT NOT NULL,
 dose NUMERIC(12,4) CHECK(dose IS NULL OR dose > 0), dose_unit TEXT,
 taken_at TIMESTAMPTZ NOT NULL, comment TEXT, revision BIGINT NOT NULL DEFAULT 1 CHECK(revision > 0),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), updated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
 deleted_at TIMESTAMPTZ,
 FOREIGN KEY(account_id,medication_id) REFERENCES medications(account_id,id)
);
CREATE INDEX medication_entries_account_time_idx ON medication_entries(account_id,taken_at DESC) WHERE deleted_at IS NULL;
CREATE TABLE sync_mutations (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 operation_id UUID NOT NULL, entity_type TEXT NOT NULL CHECK(entity_type IN ('measurement','medication','medication_entry')),
 entity_id UUID NOT NULL, payload JSONB NOT NULL, result_revision BIGINT,
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE(account_id,operation_id)
);
CREATE TABLE sync_changes (
 account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE, sequence BIGINT NOT NULL,
 entity_type TEXT NOT NULL CHECK(entity_type IN ('measurement','medication','medication_entry')),
 entity_id UUID NOT NULL, revision BIGINT NOT NULL, operation TEXT NOT NULL CHECK(operation IN ('upsert','delete')),
 changed_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(account_id,sequence)
);
CREATE TABLE sync_device_cursors (
 device_id UUID PRIMARY KEY REFERENCES devices(id) ON DELETE CASCADE,
 account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 last_pulled_sequence BIGINT NOT NULL DEFAULT 0, updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE sync_conflicts (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 device_id UUID REFERENCES devices(id) ON DELETE SET NULL, entity_type TEXT NOT NULL, entity_id UUID NOT NULL,
 server_revision BIGINT NOT NULL, client_revision BIGINT NOT NULL,
 client_payload JSONB NOT NULL, server_payload JSONB NOT NULL,
 status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','resolved')),
 resolution TEXT CHECK(resolution IN ('keep_server','keep_client')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), resolved_at TIMESTAMPTZ
);
CREATE INDEX sync_conflicts_pending_idx ON sync_conflicts(account_id,created_at) WHERE status='pending';
CREATE TABLE care_invitations (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), inviter_account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 invitee_account_id UUID REFERENCES accounts(id) ON DELETE CASCADE, invite_token_hash TEXT NOT NULL UNIQUE,
 status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','accepted','declined','revoked','expired')),
 expires_at TIMESTAMPTZ NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT now(), responded_at TIMESTAMPTZ
);
CREATE TABLE care_relationships (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), mentor_account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 patient_account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
 invitation_id UUID NOT NULL UNIQUE REFERENCES care_invitations(id),
 status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','revoked')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), revoked_at TIMESTAMPTZ,
 CHECK(mentor_account_id <> patient_account_id), UNIQUE(mentor_account_id,patient_account_id)
);
CREATE TABLE care_permissions (
 relationship_id UUID NOT NULL REFERENCES care_relationships(id) ON DELETE CASCADE,
 permission TEXT NOT NULL CHECK(permission IN ('view_pressure','view_glucose','view_history')),
 granted_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY(relationship_id,permission)
);
CREATE TABLE care_notifications (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), relationship_id UUID NOT NULL REFERENCES care_relationships(id) ON DELETE CASCADE,
 entity_type TEXT NOT NULL CHECK(entity_type='measurement'), entity_id UUID NOT NULL,
 notification_type TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','sent','failed')),
 created_at TIMESTAMPTZ NOT NULL DEFAULT now(), sent_at TIMESTAMPTZ,
 UNIQUE(relationship_id,entity_type,entity_id,notification_type)
);
CREATE TABLE audit_events (
 id UUID PRIMARY KEY DEFAULT gen_random_uuid(), account_id UUID REFERENCES accounts(id) ON DELETE SET NULL,
 actor_device_id UUID REFERENCES devices(id) ON DELETE SET NULL, event_type TEXT NOT NULL,
 metadata JSONB NOT NULL DEFAULT '{}'::jsonb, created_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS schema_migrations (
 version TEXT PRIMARY KEY, checksum TEXT NOT NULL, applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
