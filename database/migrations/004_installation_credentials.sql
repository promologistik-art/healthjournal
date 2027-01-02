ALTER TABLE devices
    ADD COLUMN installation_secret_hash TEXT;

CREATE INDEX devices_installation_id_idx
    ON devices(installation_id)
    WHERE revoked_at IS NULL;
