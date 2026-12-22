# Contract collection task (NHL, season 2026-27)

How to run this from Ville's machine:
1. `git switch main && git pull`, then `git switch -c contracts-<teams>` (e.g. contracts-tor-uta).
2. Collect one team at a time, following the rules below. Write the JSON by hand or with a small
   script outside the repo; only the JSON file goes into the commit.
3. Run the checker (bottom of this file) until it prints OK.
4. Commit only `data/contracts/<TEAM>_20262027.json`, push the branch, and tell Ville it is ready.
   Ville opens and merges the PR on GitHub. Import and approval happen after the merge, as usual.
5. Never approve anything yourself unless Ville asks ("hyväksy mediumit" = approve mediums only).


For each team assigned to you, produce data/contracts/<TEAM>_20262027.json for every
player in tools/contract-collection/rosters/<TEAM>.txt (format: player_id|name|position).
Follow the exact JSON format of tools/contract-collection/example_MIN.json (read it first).

## The contract to record
The player's contract that covers the 2026-27 season (season_id 20262027), i.e. the one
in force now. If a player signed an extension that starts in 2027-28 or later, record
the CURRENT (2026-27) contract in the team file, and add the extension as its own record in
data/contracts/EXT_<first season>.json (e.g. EXT_20272028.json; same format and rules, all teams
in one file). An extension left only in clause_notes never reaches the site: the player stays on
the free-agent list and next season's cap space reads too high.
For a player acquired by trade, record the original contract with the original
signing_team_abbrev, and put the trade and any retained salary in clause_notes.

## Hard rules
- NEVER open, fetch, search or cite PuckPedia, CapWages, Spotrac, CapFriendly or any
  other salary-cap database site, and never use pages that copy their tables.
  Always pass blocked_domains ["puckpedia.com","capwages.com","spotrac.com","capfriendly.com"]
  to WebSearch. If a search result quotes one of them, ignore that figure.
- Sources: team press releases (nhl.com/<team>/news), NHL.com, ESPN, TSN, Sportsnet,
  The Athletic (headline/snippet), Daily Faceoff, Pro Hockey Rumors, The Hockey News,
  AP/local newspapers, Elite Prospects transfer news, etc. Record only facts (term,
  cap hit/AAV, total, dates, status, clauses). Never store article text.
- confidence "high" ONLY if the term AND the value are confirmed by at least two
  different publishers (a headline stating both counts), and no field is inferred.
  Otherwise "medium" with a short "confidence_reason". Do not guess: if you cannot
  find the contract at all, put the player in "unresolved" with a reason.
- Do not invent signing dates: if only approximate, say so in clause_notes and use
  medium (or keep high only if term+value have 2 publishers and the date is exact).
- signing_status = status when signing (ELC / RFA / UFA). re_signed_with_own_team:
  true if re-signed/extended with the team holding his rights, false if a new team.
- cap_hit in whole US dollars; total_value = cap_hit*length within $length rounding.
- Term limits: signed before 2026-09-16 max 8 years (own team) / 7 (other team);
  signed on/after 2026-09-16 max 7 / 6. Entry-level contracts are at most 3 years.
  Cap hit must be >= league minimum of the start season (775000 for 2025-26,
  850000 for 2026-27) for contracts starting 2025-26 or later.
- Clauses (has_nmc/has_ntc): set true only when a source states it; otherwise false and
  add "Clauses (NMC/NTC) not verified from public sources." to clause_notes.
- Be efficient: one or two searches per player; prefer pages that list several
  signings at once (team "signs X players" releases, free-agency trackers).

## Check your file before finishing
uv run python tools/contract-collection/check.py data/contracts/<TEAM>_20262027.json
Fix every problem it reports.

## Final answer
Per team: counts of high / medium / unresolved, and anything surprising. Keep it short.
