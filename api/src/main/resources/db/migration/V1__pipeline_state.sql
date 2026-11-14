-- Pipeline bookkeeping. Owned by Flyway; written by the pipeline (state only after a successful publish).
CREATE SCHEMA IF NOT EXISTS pipeline;

CREATE TABLE pipeline.filing_state (
    cik                 integer      PRIMARY KEY,
    last_accession      text,
    last_filed          date,
    companyfacts_sha256 char(64),
    updated_at          timestamptz  NOT NULL DEFAULT now()
);

CREATE TABLE pipeline.runs (
    run_id        text         PRIMARY KEY,
    logical_date  date         NOT NULL,
    mode          text         NOT NULL CHECK (mode IN ('daily', 'backfill')),
    warehouse     text         NOT NULL,
    status        text         NOT NULL CHECK (status IN ('running', 'success', 'failed', 'no_new_filings')),
    started_at    timestamptz  NOT NULL DEFAULT now(),
    finished_at   timestamptz,
    task_timings  jsonb        NOT NULL DEFAULT '{}'::jsonb,
    changed_ciks  integer,
    requests      integer,
    retries       integer,
    http_429      integer,
    row_counts    jsonb        NOT NULL DEFAULT '{}'::jsonb,
    dbt_summary   jsonb,
    publish_id    bigint,
    error         text
);

-- GET /pipeline/status reads the latest runs.
CREATE INDEX runs_started_at_idx ON pipeline.runs (started_at DESC);
