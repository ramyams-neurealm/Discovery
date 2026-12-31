-- Phase 5: human review of classifications, remembered for future scans.
-- One row per connection + schema + table + column: the latest human decision.
CREATE TABLE IF NOT EXISTS demooc28.classification_reviews (
    review_id BIGSERIAL PRIMARY KEY,
    connection_id BIGINT NOT NULL
        REFERENCES demooc28.datasource_connections(connection_id) ON DELETE CASCADE,
    schema_name VARCHAR(255) NOT NULL,
    table_name VARCHAR(255) NOT NULL,
    column_name VARCHAR(255) NOT NULL,
    data_type TEXT,
    decision VARCHAR(16) NOT NULL CHECK (decision IN ('CONFIRMED', 'CORRECTED')),
    display_classification VARCHAR(32) NOT NULL,
    sensitive_data_type VARCHAR(128),
    note TEXT,
    ai_display_classification VARCHAR(32),
    ai_sensitive_data_type VARCHAR(128),
    source_run_id UUID,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE UNIQUE INDEX IF NOT EXISTS uq_classification_review_column
    ON demooc28.classification_reviews (
        connection_id, LOWER(schema_name), LOWER(table_name), LOWER(column_name)
    );
