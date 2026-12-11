-- Next contract for upcoming RFAs and UFAs (Ville, Q1-Q8, 2026-12-11).
--   deserved = what his projected play is worth (aging curve, price per goal, no RFA discount)
--   likely   = what the K nearest signed deals (same position and status) suggest he gets
CREATE TABLE model.next_contract (
    player_id         integer NOT NULL,
    season_id         integer NOT NULL,          -- season valued; the deal starts the next one
    contract_id       bigint  NOT NULL REFERENCES contracts.contract (contract_id) ON DELETE CASCADE,
    position_group    text    NOT NULL CHECK (position_group IN ('F', 'D')),
    fa_status         text    NOT NULL CHECK (fa_status IN ('RFA', 'UFA')),
    age               numeric(5, 2),             -- in the first season of the new deal
    deserved_aav      numeric(14, 0) NOT NULL,   -- at the best term
    deserved_term     integer NOT NULL,
    deserved_by_term  jsonb   NOT NULL,          -- [{term, aav}]
    deserved_years    jsonb   NOT NULL,          -- [{season_id, cap, gar, value}]
    likely_aav        numeric(14, 0),
    likely_term       integer,
    likely_cap_pct    numeric(7, 5),
    comparables       jsonb   NOT NULL DEFAULT '[]',  -- nearest deals shown (Q5)
    n_comparables     integer NOT NULL DEFAULT 0,
    extension         jsonb,                     -- a deal already signed for next season (Q8)
    built_at          timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (player_id, season_id)
);
CREATE INDEX next_contract_idx ON model.next_contract (season_id, fa_status, deserved_aav);

-- Q7: leave-one-out error of the comparables vs the market fit, in share of the cap.
CREATE TABLE model.next_contract_test (
    season_id         integer PRIMARY KEY,
    n_deals           integer NOT NULL,
    mae_comparables   numeric(8, 5) NOT NULL,
    mae_market        numeric(8, 5) NOT NULL,
    passed            boolean NOT NULL,
    by_group          jsonb   NOT NULL,          -- {"F UFA": [n, mae_comparables, mae_market]}
    built_at          timestamptz NOT NULL DEFAULT now()
);

GRANT SELECT ON model.next_contract, model.next_contract_test TO nhl_readonly;
