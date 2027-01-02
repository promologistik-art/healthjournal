ALTER TABLE sync_mutations
    ADD COLUMN operation TEXT NOT NULL DEFAULT 'upsert'
        CHECK (operation IN ('upsert','delete')),
    ADD COLUMN base_revision BIGINT;

