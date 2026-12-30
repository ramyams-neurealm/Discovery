-- Phase 3 (observability): AI usage per discovery stage.
-- Holds tokens, estimated cost, AI call time, retries, fallbacks and guardrail flags
-- for the AI steps (COLUMN_CLASSIFICATION, REGULATORY_COMPLIANCE) of each run.
-- Safe to run more than once; existing rows get an empty object.
ALTER TABLE demooc28.discovery_run_stages
    ADD COLUMN IF NOT EXISTS ai_usage JSONB NOT NULL DEFAULT '{}'::jsonb;
