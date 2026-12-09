-- Contract data service.
-- Nothing enters contracts.contract without a human approval in contracts.review_item.
-- Every change to a contract is written to contracts.audit_log.

CREATE EXTENSION IF NOT EXISTS btree_gist;
CREATE SCHEMA IF NOT EXISTS contracts;

-- Where a piece of contract information came from.
CREATE TABLE contracts.source (
    source_id       bigserial PRIMARY KEY,
    kind            text NOT NULL CHECK (kind IN ('manual', 'news_article', 'press_release', 'dataset', 'api')),
    url             text,
    title           text,
    publisher       text,
    retrieved_at    timestamptz NOT NULL DEFAULT now(),
    content_sha256  text,
    raw_text        text,
    license_note    text
);

CREATE TABLE contracts.contract (
    contract_id          bigserial PRIMARY KEY,
    player_id            integer NOT NULL REFERENCES core.player (player_id),
    signing_team_abbrev  char(3) REFERENCES core.team (team_abbrev),
    signing_date         date,
    start_season         integer NOT NULL,
    length_years         smallint NOT NULL CHECK (length_years BETWEEN 1 AND 8),
    cap_hit              numeric(12, 0) NOT NULL CHECK (cap_hit > 0),
    total_value          numeric(12, 0),
    signing_status       text NOT NULL CHECK (signing_status IN ('ELC', 'RFA', 'UFA')),
    expiry_status        text CHECK (expiry_status IN ('RFA', 'UFA')),
    has_nmc              boolean NOT NULL DEFAULT false,
    has_ntc              boolean NOT NULL DEFAULT false,
    clause_notes         text,
    status               text NOT NULL DEFAULT 'active'
                         CHECK (status IN ('active', 'expired', 'bought_out', 'terminated', 'voided')),
    source_id            bigint REFERENCES contracts.source (source_id),
    approved_by          text NOT NULL,
    approved_at          timestamptz NOT NULL DEFAULT now(),
    created_at           timestamptz NOT NULL DEFAULT now(),
    -- [first season start year, start year + length)
    years                int4range GENERATED ALWAYS AS
                         (int4range(start_season / 10000, start_season / 10000 + length_years)) STORED,
    -- A player cannot have two overlapping valid contracts.
    CONSTRAINT contract_no_overlap EXCLUDE USING gist (player_id WITH =, years WITH &&)
        WHERE (status <> 'voided')
);
CREATE INDEX contract_player_idx ON contracts.contract (player_id);

-- Optional per-season breakdown (salary structure varies year to year; cap hit does not).
CREATE TABLE contracts.contract_season (
    contract_id     bigint  NOT NULL REFERENCES contracts.contract (contract_id) ON DELETE CASCADE,
    season_id       integer NOT NULL,
    base_salary     numeric(12, 0),
    signing_bonus   numeric(12, 0),
    performance_bonus numeric(12, 0),
    PRIMARY KEY (contract_id, season_id)
);

-- Something the service noticed that may need a contract record.
CREATE TABLE contracts.work_item (
    work_item_id  bigserial PRIMARY KEY,
    kind          text NOT NULL CHECK (kind IN ('player_without_contract', 'player_traded', 'contract_expiring')),
    player_id     integer NOT NULL REFERENCES core.player (player_id),
    team_abbrev   char(3),
    details       jsonb NOT NULL DEFAULT '{}'::jsonb,
    change_event_id bigint REFERENCES ops.change_event (event_id),
    status        text NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'in_progress', 'resolved', 'dismissed')),
    created_at    timestamptz NOT NULL DEFAULT now(),
    resolved_at   timestamptz
);
CREATE UNIQUE INDEX work_item_one_open_idx ON contracts.work_item (kind, player_id)
    WHERE status IN ('open', 'in_progress');

-- An LLM extraction of a contract record from a source text, with per-field confidence
-- and cost/latency bookkeeping.
CREATE TABLE contracts.extraction (
    extraction_id     bigserial PRIMARY KEY,
    source_id         bigint NOT NULL REFERENCES contracts.source (source_id),
    model             text NOT NULL,
    prompt_version    text NOT NULL,
    fields            jsonb NOT NULL,          -- {"player_name": ..., "cap_hit": ..., ...}
    field_confidence  jsonb NOT NULL,          -- {"cap_hit": 0.97, "length_years": 0.6, ...}
    input_tokens      integer,
    output_tokens     integer,
    cost_usd          numeric(10, 6),
    latency_ms        integer,
    extracted_at      timestamptz NOT NULL DEFAULT now()
);

-- Approval queue: an extraction (or a manual entry) becomes a contract only via approval.
CREATE TABLE contracts.review_item (
    review_item_id     bigserial PRIMARY KEY,
    work_item_id       bigint REFERENCES contracts.work_item (work_item_id),
    extraction_id      bigint REFERENCES contracts.extraction (extraction_id),
    proposed           jsonb NOT NULL,
    validation_errors  jsonb NOT NULL DEFAULT '[]'::jsonb,
    status             text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
    reviewer           text,
    reviewed_at        timestamptz,
    decision_note      text,
    contract_id        bigint REFERENCES contracts.contract (contract_id),
    created_at         timestamptz NOT NULL DEFAULT now(),
    CHECK (status = 'pending' OR (reviewer IS NOT NULL AND reviewed_at IS NOT NULL))
);

CREATE TABLE contracts.audit_log (
    audit_id    bigserial PRIMARY KEY,
    table_name  text NOT NULL,
    record_id   bigint NOT NULL,
    action      text NOT NULL,
    changed_by  text,
    changed_at  timestamptz NOT NULL DEFAULT now(),
    old_row     jsonb,
    new_row     jsonb
);

CREATE FUNCTION contracts.log_contract_change() RETURNS trigger
LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO contracts.audit_log (table_name, record_id, action, changed_by, old_row, new_row)
    VALUES (
        TG_TABLE_NAME,
        COALESCE(NEW.contract_id, OLD.contract_id),
        TG_OP,
        COALESCE(current_setting('app.user', true), current_user),
        CASE WHEN TG_OP IN ('UPDATE', 'DELETE') THEN to_jsonb(OLD) END,
        CASE WHEN TG_OP IN ('INSERT', 'UPDATE') THEN to_jsonb(NEW) END
    );
    RETURN COALESCE(NEW, OLD);
END;
$$;

CREATE TRIGGER contract_audit
AFTER INSERT OR UPDATE OR DELETE ON contracts.contract
FOR EACH ROW EXECUTE FUNCTION contracts.log_contract_change();

-- Cap hit normalized by the upper limit of the first contract season.
CREATE VIEW contracts.v_contract_cap_pct AS
SELECT
    c.*,
    s.salary_cap_upper,
    round(c.cap_hit / s.salary_cap_upper * 100, 3) AS cap_hit_pct
FROM contracts.contract c
LEFT JOIN core.season s ON s.season_id = c.start_season;
