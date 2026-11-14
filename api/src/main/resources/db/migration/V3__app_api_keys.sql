-- Self-serve API keys (SPEC 7.1, 9). Only the SHA-256 of a key is stored; the key is shown once at creation.
CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE app.api_keys (
    id               bigserial    PRIMARY KEY,
    key_prefix       text         NOT NULL,
    key_sha256       char(64)     NOT NULL,
    label            text         NOT NULL,
    created_at       timestamptz  NOT NULL DEFAULT now(),
    created_ip_hash  char(64)     NOT NULL,
    last_used_at     timestamptz,
    revoked          boolean      NOT NULL DEFAULT false
);
-- authentication: lookup by hash
CREATE UNIQUE INDEX api_keys_sha256_idx ON app.api_keys (key_sha256);
-- POST /keys limit: keys created by one IP in the last day
CREATE INDEX api_keys_ip_created_idx ON app.api_keys (created_ip_hash, created_at);
