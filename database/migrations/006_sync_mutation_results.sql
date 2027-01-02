ALTER TABLE sync_mutations
    ADD COLUMN result_status TEXT NOT NULL DEFAULT 'accepted'
        CHECK (result_status IN ('accepted','conflict','not_found')),
    ADD COLUMN conflict_id UUID REFERENCES sync_conflicts(id) ON DELETE SET NULL;

