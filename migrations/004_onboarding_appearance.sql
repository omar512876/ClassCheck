-- First-login appearance onboarding for newly verified teacher accounts.
-- Run once in the Supabase SQL editor (or psql) before deploying this release.
-- Existing teachers are treated as already onboarded; new rows start false.

ALTER TABLE teachers
    ADD COLUMN IF NOT EXISTS appearance_onboarded BOOLEAN NOT NULL DEFAULT TRUE;

ALTER TABLE teachers
    ALTER COLUMN appearance_onboarded SET DEFAULT FALSE;
