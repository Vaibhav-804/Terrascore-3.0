CREATE TABLE schema_migrations (
    filename   TEXT PRIMARY KEY,
    sha256     TEXT NOT NULL,
    applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE companies (
    id        BIGSERIAL PRIMARY KEY,
    client_id TEXT NOT NULL,
    name      TEXT NOT NULL,
    ric       TEXT NOT NULL,
    country   TEXT NOT NULL,
    UNIQUE (client_id, ric)
);

CREATE TABLE runs (
    id              BIGSERIAL PRIMARY KEY,
    client_id       TEXT NOT NULL,
    company_id      BIGINT NOT NULL REFERENCES companies (id),
    status          TEXT NOT NULL CHECK (status IN ('queued', 'running', 'succeeded', 'failed')),
    research_date   DATE NOT NULL,
    model_ids       JSONB NOT NULL,
    ruleset_version TEXT NOT NULL
);

CREATE TABLE sources (
    id           BIGSERIAL PRIMARY KEY,
    client_id    TEXT NOT NULL,
    company_id   BIGINT NOT NULL REFERENCES companies (id),
    origin       TEXT NOT NULL,
    sha256       TEXT NOT NULL,
    stored_path  TEXT NOT NULL,
    content_type TEXT NOT NULL,
    fetched_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    UNIQUE (company_id, origin, sha256)
);

-- Rejected facts are kept: "uncertain" answers quote them and branch 05 counts them.
CREATE TABLE facts (
    id            BIGSERIAL PRIMARY KEY,
    client_id     TEXT NOT NULL,
    run_id        BIGINT NOT NULL REFERENCES runs (id),
    source_id     BIGINT NOT NULL REFERENCES sources (id),
    name          TEXT NOT NULL,
    payload       JSONB NOT NULL,
    location      TEXT NOT NULL CHECK (location <> ''),
    excerpt       TEXT NOT NULL CHECK (excerpt <> ''),
    verified      BOOLEAN NOT NULL,
    reject_reason TEXT,
    CHECK (
        (verified AND reject_reason IS NULL)
        OR (NOT verified AND reject_reason IS NOT NULL AND reject_reason <> '')
    )
);

CREATE TABLE answers (
    id         BIGSERIAL PRIMARY KEY,
    client_id  TEXT NOT NULL,
    run_id     BIGINT NOT NULL REFERENCES runs (id),
    column_key TEXT NOT NULL,
    value      TEXT NOT NULL,
    comment    TEXT NOT NULL DEFAULT '',
    rule_trace TEXT NOT NULL CHECK (rule_trace <> ''),
    nd_reason  TEXT CHECK (nd_reason IN ('not_found', 'keyword_hit', 'uncertain', 'source_not_checked')),
    UNIQUE (run_id, column_key),
    -- value is NOT NULL, so this comparison can never be NULL and slip past the check.
    CHECK ((value = 'ND') = (nd_reason IS NOT NULL))
);

CREATE TABLE answer_facts (
    client_id TEXT NOT NULL,
    answer_id BIGINT NOT NULL REFERENCES answers (id) ON DELETE CASCADE,
    fact_id   BIGINT NOT NULL REFERENCES facts (id),
    PRIMARY KEY (answer_id, fact_id)
);

CREATE TABLE flags (
    id        BIGSERIAL PRIMARY KEY,
    client_id TEXT NOT NULL,
    answer_id BIGINT NOT NULL REFERENCES answers (id) ON DELETE CASCADE,
    reason    TEXT NOT NULL,
    UNIQUE (answer_id, reason)
);

-- Only an ND answer may rest on a fact that failed verification.
CREATE FUNCTION check_answer_fact_verified() RETURNS trigger AS $$
DECLARE
    answer_value TEXT;
    fact_verified BOOLEAN;
BEGIN
    SELECT value INTO answer_value FROM answers WHERE id = NEW.answer_id;
    SELECT verified INTO fact_verified FROM facts WHERE id = NEW.fact_id;
    IF answer_value <> 'ND' AND NOT fact_verified THEN
        RAISE EXCEPTION 'non-ND answer % cannot link unverified fact %', NEW.answer_id, NEW.fact_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER answer_facts_verified
    BEFORE INSERT OR UPDATE ON answer_facts
    FOR EACH ROW EXECUTE FUNCTION check_answer_fact_verified();
