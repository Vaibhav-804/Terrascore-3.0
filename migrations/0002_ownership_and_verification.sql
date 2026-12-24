-- Ownership: every child row must belong to the same client (and company, and run) as its
-- parent. Composite foreign keys check the client on insert and block a parent's client_id
-- from changing underneath its children.
ALTER TABLE companies ADD CONSTRAINT companies_id_client_key UNIQUE (id, client_id);
ALTER TABLE runs      ADD CONSTRAINT runs_id_client_key      UNIQUE (id, client_id);
ALTER TABLE sources   ADD CONSTRAINT sources_id_client_key   UNIQUE (id, client_id);
ALTER TABLE facts     ADD CONSTRAINT facts_id_client_key     UNIQUE (id, client_id);
ALTER TABLE answers   ADD CONSTRAINT answers_id_client_key   UNIQUE (id, client_id);

ALTER TABLE runs DROP CONSTRAINT runs_company_id_fkey;
ALTER TABLE runs ADD CONSTRAINT runs_company_client_fkey
    FOREIGN KEY (company_id, client_id) REFERENCES companies (id, client_id);

ALTER TABLE sources DROP CONSTRAINT sources_company_id_fkey;
ALTER TABLE sources ADD CONSTRAINT sources_company_client_fkey
    FOREIGN KEY (company_id, client_id) REFERENCES companies (id, client_id);

ALTER TABLE facts DROP CONSTRAINT facts_run_id_fkey;
ALTER TABLE facts DROP CONSTRAINT facts_source_id_fkey;
ALTER TABLE facts ADD CONSTRAINT facts_run_client_fkey
    FOREIGN KEY (run_id, client_id) REFERENCES runs (id, client_id);
ALTER TABLE facts ADD CONSTRAINT facts_source_client_fkey
    FOREIGN KEY (source_id, client_id) REFERENCES sources (id, client_id);

ALTER TABLE answers DROP CONSTRAINT answers_run_id_fkey;
ALTER TABLE answers ADD CONSTRAINT answers_run_client_fkey
    FOREIGN KEY (run_id, client_id) REFERENCES runs (id, client_id);

ALTER TABLE answer_facts DROP CONSTRAINT answer_facts_answer_id_fkey;
ALTER TABLE answer_facts DROP CONSTRAINT answer_facts_fact_id_fkey;
ALTER TABLE answer_facts ADD CONSTRAINT answer_facts_answer_client_fkey
    FOREIGN KEY (answer_id, client_id) REFERENCES answers (id, client_id) ON DELETE CASCADE;
ALTER TABLE answer_facts ADD CONSTRAINT answer_facts_fact_client_fkey
    FOREIGN KEY (fact_id, client_id) REFERENCES facts (id, client_id);

ALTER TABLE flags DROP CONSTRAINT flags_answer_id_fkey;
ALTER TABLE flags ADD CONSTRAINT flags_answer_client_fkey
    FOREIGN KEY (answer_id, client_id) REFERENCES answers (id, client_id) ON DELETE CASCADE;

-- A fact's source must belong to the same company as the fact's run.
CREATE FUNCTION check_fact_ownership() RETURNS trigger AS $$
DECLARE
    run_company BIGINT;
    source_company BIGINT;
BEGIN
    SELECT company_id INTO run_company FROM runs WHERE id = NEW.run_id;
    SELECT company_id INTO source_company FROM sources WHERE id = NEW.source_id;
    IF run_company IS DISTINCT FROM source_company THEN
        RAISE EXCEPTION 'fact source % is not from the company of run %', NEW.source_id, NEW.run_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER facts_ownership
    BEFORE INSERT OR UPDATE OF run_id, source_id ON facts
    FOR EACH ROW EXECUTE FUNCTION check_fact_ownership();

-- A parent must not move to another company or run while children depend on it.
CREATE FUNCTION forbid_move_of_run_company() RETURNS trigger AS $$
BEGIN
    IF NEW.company_id <> OLD.company_id AND EXISTS (SELECT 1 FROM facts WHERE run_id = OLD.id) THEN
        RAISE EXCEPTION 'run % has facts, so its company cannot change', OLD.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER runs_company_fixed
    BEFORE UPDATE OF company_id ON runs
    FOR EACH ROW EXECUTE FUNCTION forbid_move_of_run_company();

CREATE FUNCTION forbid_move_of_source_company() RETURNS trigger AS $$
BEGIN
    IF NEW.company_id <> OLD.company_id AND EXISTS (SELECT 1 FROM facts WHERE source_id = OLD.id) THEN
        RAISE EXCEPTION 'source % has facts, so its company cannot change', OLD.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER sources_company_fixed
    BEFORE UPDATE OF company_id ON sources
    FOR EACH ROW EXECUTE FUNCTION forbid_move_of_source_company();

CREATE FUNCTION forbid_move_of_linked_answer() RETURNS trigger AS $$
BEGIN
    IF NEW.run_id <> OLD.run_id AND EXISTS (SELECT 1 FROM answer_facts WHERE answer_id = OLD.id) THEN
        RAISE EXCEPTION 'answer % has fact links, so its run cannot change', OLD.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER answers_run_fixed
    BEFORE UPDATE OF run_id ON answers
    FOR EACH ROW EXECUTE FUNCTION forbid_move_of_linked_answer();

CREATE FUNCTION forbid_move_of_linked_fact() RETURNS trigger AS $$
BEGIN
    IF NEW.run_id <> OLD.run_id AND EXISTS (SELECT 1 FROM answer_facts WHERE fact_id = OLD.id) THEN
        RAISE EXCEPTION 'fact % has answer links, so its run cannot change', OLD.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER facts_run_fixed
    BEFORE UPDATE OF run_id ON facts
    FOR EACH ROW EXECUTE FUNCTION forbid_move_of_linked_fact();

-- A link joins an answer and a fact of the same run, and only an ND answer may link a fact
-- that failed verification.
CREATE OR REPLACE FUNCTION check_answer_fact_verified() RETURNS trigger AS $$
DECLARE
    answer_value TEXT;
    answer_run BIGINT;
    fact_verified BOOLEAN;
    fact_run BIGINT;
BEGIN
    SELECT value, run_id INTO answer_value, answer_run FROM answers WHERE id = NEW.answer_id;
    SELECT verified, run_id INTO fact_verified, fact_run FROM facts WHERE id = NEW.fact_id;
    IF answer_run IS DISTINCT FROM fact_run THEN
        RAISE EXCEPTION 'answer % and fact % are from different runs', NEW.answer_id, NEW.fact_id;
    END IF;
    IF answer_value <> 'ND' AND NOT fact_verified THEN
        RAISE EXCEPTION 'non-ND answer % cannot link unverified fact %', NEW.answer_id, NEW.fact_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

-- The same rule from the other two sides: an answer turning into a real value, and a fact
-- turning unverified, while linked.
CREATE FUNCTION check_answer_value_links() RETURNS trigger AS $$
BEGIN
    IF NEW.value <> 'ND' AND EXISTS (
        SELECT 1 FROM answer_facts af JOIN facts f ON f.id = af.fact_id
        WHERE af.answer_id = NEW.id AND NOT f.verified
    ) THEN
        RAISE EXCEPTION 'answer % links an unverified fact, so its value must stay ND', NEW.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER answers_value_links
    BEFORE UPDATE OF value ON answers
    FOR EACH ROW EXECUTE FUNCTION check_answer_value_links();

CREATE FUNCTION check_fact_verified_links() RETURNS trigger AS $$
BEGIN
    IF NOT NEW.verified AND EXISTS (
        SELECT 1 FROM answer_facts af JOIN answers a ON a.id = af.answer_id
        WHERE af.fact_id = NEW.id AND a.value <> 'ND'
    ) THEN
        RAISE EXCEPTION 'fact % is linked by a non-ND answer, so it cannot be unverified', NEW.id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER facts_verified_links
    BEFORE UPDATE OF verified ON facts
    FOR EACH ROW EXECUTE FUNCTION check_fact_verified_links();
