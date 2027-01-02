ALTER TABLE linked_identities
    ADD COLUMN provider_username TEXT;

ALTER TABLE linked_identities
    ADD CONSTRAINT linked_identities_provider_username_length
    CHECK (provider_username IS NULL OR length(provider_username) <= 64);
