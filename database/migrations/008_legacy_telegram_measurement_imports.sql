CREATE TABLE legacy_measurement_imports (
    account_id UUID NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    source_user_id BIGINT NOT NULL,
    source_table TEXT NOT NULL CHECK (source_table IN ('pressure', 'glucose')),
    source_id BIGINT NOT NULL,
    measurement_id UUID NOT NULL, -- Keep the source marker if a user later deletes the imported measurement.
    imported_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (source_user_id, source_table, source_id),
    UNIQUE (measurement_id)
);
