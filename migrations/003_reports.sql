-- Reports feature. Additive only: existing submissions/results are left untouched.
-- Run once in the Supabase SQL editor (or psql) after 001 and 002.

ALTER TABLE assignments ADD COLUMN IF NOT EXISTS due_date DATE;
ALTER TABLE submissions ADD COLUMN IF NOT EXISTS submitted_at TIMESTAMPTZ;

-- Immutable, versioned record of one analysis of one submission.
CREATE TABLE IF NOT EXISTS analysis_runs (
    id            BIGSERIAL PRIMARY KEY,
    submission_id BIGINT NOT NULL REFERENCES submissions(id) ON DELETE CASCADE,
    version       INTEGER NOT NULL CHECK (version >= 1),
    overall_score NUMERIC(5,1) CHECK (overall_score IS NULL OR (overall_score >= 0 AND overall_score <= 100)),
    band          TEXT CHECK (band IN ('low', 'mixed', 'high')),
    confidence    TEXT CHECK (confidence IN ('low', 'moderate')),
    spread        NUMERIC(5,1),
    agree         BOOLEAN,
    words         INTEGER,
    truncated     BOOLEAN NOT NULL DEFAULT FALSE,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (submission_id, version)
);
CREATE INDEX IF NOT EXISTS analysis_runs_submission_idx ON analysis_runs (submission_id, version DESC);

-- Runs are append-only: the app never updates an existing run. Block accidental UPDATEs.
CREATE OR REPLACE FUNCTION forbid_analysis_run_update()
RETURNS TRIGGER
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'analysis_runs are immutable; record a new version instead';
END;
$$;

DROP TRIGGER IF EXISTS analysis_runs_no_update ON analysis_runs;
CREATE TRIGGER analysis_runs_no_update
    BEFORE UPDATE ON analysis_runs
    FOR EACH ROW EXECUTE FUNCTION forbid_analysis_run_update();

CREATE TABLE IF NOT EXISTS analysis_run_detectors (
    run_id           BIGINT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    detector         TEXT   NOT NULL,
    detector_version TEXT,
    description      TEXT,
    score            NUMERIC(5,1),
    error            TEXT,
    source           TEXT   NOT NULL DEFAULT 'Built-in',
    PRIMARY KEY (run_id, detector, source)
);

CREATE TABLE IF NOT EXISTS analysis_run_segments (
    run_id         BIGINT NOT NULL REFERENCES analysis_runs(id) ON DELETE CASCADE,
    segment_no     INTEGER NOT NULL CHECK (segment_no >= 1),
    excerpt        TEXT NOT NULL,
    score          NUMERIC(5,1),
    detector_count INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, segment_no)
);

-- Rebuildable cache of derived reports. Never the source of truth.
CREATE TABLE IF NOT EXISTS report_rollups (
    scope      TEXT NOT NULL CHECK (scope IN ('class', 'assignment', 'student')),
    scope_id   BIGINT NOT NULL,
    payload    JSONB NOT NULL,
    rebuilt_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (scope, scope_id)
);

-- Frozen copy of a report at export or share time.
CREATE TABLE IF NOT EXISTS report_snapshots (
    id          BIGSERIAL PRIMARY KEY,
    teacher_id  BIGINT NOT NULL REFERENCES teachers(id) ON DELETE CASCADE,
    scope       TEXT NOT NULL CHECK (scope IN ('class', 'assignment', 'student', 'submission')),
    scope_id    BIGINT NOT NULL,
    title       TEXT NOT NULL,
    payload     JSONB NOT NULL,
    share_token TEXT NOT NULL UNIQUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS report_snapshots_teacher_idx ON report_snapshots (teacher_id, created_at DESC);

-- Defence in depth, like the other tables: block the public Supabase REST API.
ALTER TABLE analysis_runs         ENABLE ROW LEVEL SECURITY;
ALTER TABLE analysis_run_detectors ENABLE ROW LEVEL SECURITY;
ALTER TABLE analysis_run_segments  ENABLE ROW LEVEL SECURITY;
ALTER TABLE report_rollups         ENABLE ROW LEVEL SECURITY;
ALTER TABLE report_snapshots       ENABLE ROW LEVEL SECURITY;
