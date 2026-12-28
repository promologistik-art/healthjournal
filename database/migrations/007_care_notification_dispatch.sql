ALTER TABLE care_notifications
    DROP CONSTRAINT care_notifications_status_check;

ALTER TABLE care_notifications
    ADD CONSTRAINT care_notifications_status_check
        CHECK (status IN ('pending','processing','sent','failed')),
    ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    ADD COLUMN last_error TEXT,
    ADD COLUMN next_attempt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    ADD COLUMN locked_until TIMESTAMPTZ;

CREATE INDEX care_notifications_dispatch_idx
    ON care_notifications(status,next_attempt_at,created_at);

