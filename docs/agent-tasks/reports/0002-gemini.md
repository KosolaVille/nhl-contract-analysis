# 0002 — Gemini Frontend QA & Single Fix Report

- **Model:** Google Gemini 4 Neon via Antigravity CLI (`agy`)
- **Branch:** `gemini/0002-frontend-fix`
- **Base SHA:** main commit merging PR 84 (code under audit unchanged from `6d8e5b3`; exact base SHA recorded by local Claude)
- **Head SHA:** set by local Claude
- **Commands run:** None (shell commands denied in this headless run). Local Claude runs `npm ci`, `npm test`, and `npm run build` in `services/frontend`, then captures the `after-standings-*` screenshots.
- **Tests passed / skipped:** Pending local Claude run (no `.ts` logic was modified; pure responsive markup + CSS fix).
- **Screenshots audited:** All 28 Part A captures in `projektit/agents-local/gemini-0002/` (`before-<page>-<viewport>.png` and `before-<page>-<viewport>-full.png` for `home`, `player`, `team`, `teams`, `standings`, `cards`, `404` at `1440x900` and `390x844`).

---

## Part A — Screenshot QA (up to 10 issues, most severe first)

### 1. Standings (`/standings`) — `390x844` — Division cards overflow viewport horizontally and cut off `OTL`, `PTS`, and `DIFF` *(FIXED in Part B)*
- **What is wrong:** All four division cards (`Atlantic`, `Metropolitan`, `Central`, `Pacific`) expand past the right edge of the `390px` viewport (their right borders are completely off-screen), causing page-level horizontal overflow. Three core columns — `OTL`, `PTS` (the primary standings metric), and `DIFF` — are cut off off-screen on every division table.
- **Label:** `reproduced` (`before-standings-390x844.png`, `before-standings-390x844-full.png`); root cause `traced` in CSS/JSX.
- **Responsible files:** `services/frontend/src/polish.css` (line 135: `@media (max-width: 1180px) { .standings-grid { grid-template-columns: 1fr; } }` uses `1fr` = `minmax(auto, 1fr)` instead of `minmax(0, 1fr)`, allowing the wide table to blow out its grid item past the viewport instead of containing `.scroll`; note `services/frontend/src/styles.css` line 338 has the same `1fr` pattern on `.grid-2, .grid-4`) and `services/frontend/src/pages/StandingsPage.tsx` (lines 71–75: full team names plus the `min-width: 5.5rem` `.pts-col` bar exceed the `334px` inner card width at `390px`).
- **What would overturn it:** `document.documentElement.scrollWidth <= 390` at `390x844` with all four card right borders and `#`, `Team`, `GP`, `W`, `L`, `OTL`, `PTS`, and `DIFF` visible without horizontal clipping.

### 2. Home (`/`) — `390x844` — Best Value leaderboard clips the `Surplus` column (`SURP`, `+$9`, `+$`)
- **What is wrong:** In the main rankings table (`ValueTable`), the right edge of the card slices off the `Surplus` column: the header reads `SURP`, rows 1–25 read `+$9`, `+$8`, `+$7`, `+$6`, `+$5` (missing decimals and `M`), and row 17 (`Josh Morrissey`, whose right-aligned short surplus `+$6M` is narrower) shows only `• +$` with no digits visible at all. No scroll bar or fade hints that ~40px of horizontal scroll exists inside `.scroll`.
- **Label:** `reproduced` (`before-home-390x844-full.png`); root cause `traced` in CSS/JSX.
- **Responsible files:** `services/frontend/src/values.css` (lines 80–105) and `services/frontend/src/components/ValueTable.tsx` (lines 26–61: showing 4 columns with the `24px` avatar + full player name + Team + Cap hit + Surplus exceeds the `334px` mobile inner width, unlike `TeamPage`'s 3-column `ContractTable` which fits cleanly).
- **What would overturn it:** The full `Surplus` header and complete values (e.g., `+$9.7M`, `+$6M`) rendering inside the card at `390x844` without clipping.

### 3. Home (`/`) — `390x844` — `Contract so far` value-view button is hidden off-screen and `Pacific` division chip is clipped
- **What is wrong:** In the value-view segmented control (`Whole contract | Projection | This season | Contract so far`), `This season` aligns flush with the right edge of `.segmented` while `scrollbar-width: none` suppresses any scrollbar, making the 4th view (`Contract so far`) completely invisible with no visual affordance that the control scrolls. Above the map, the `Pacific` chip is cut off at the right viewport edge showing only the left rounded edge and vertical stem of `P`.
- **Label:** `reproduced` (`before-home-390x844.png`, `before-home-390x844-full.png`); root cause `traced` in CSS.
- **Responsible files:** `services/frontend/src/theme.css` (lines 195–196: `.segmented { max-width: 100%; overflow-x: auto; scrollbar-width: none; }`) and `services/frontend/src/styles.css` (lines 318–319: `.division-filter { overflow-x: auto; flex-wrap: nowrap; }`).
- **What would overturn it:** All 4 value views and all 5 division chips being visible without hidden truncation (or showing a clear edge fade/scroll cue) at `390x844`.

### 4. Home (`/`) — `390x844` — Mobile map markers are `20×20px` tap targets overlapping into an untappable Northeast cluster
- **What is wrong:** At `390px`, `.map-plane` scales down to `100%` (`360px`) while all 32 team markers remain `20×20px` — less than half the standard `44×44px` touch-target minimum. Northeast teams (BOS, NYR, NYI, NJD, PHI, PIT, WSH, CBJ, DET, BUF, TOR, OTT, MTL) and pairs (VAN/SEA, EDM/CGY, LAK/ANA, TBL/FLA) pile directly over one another, obscuring logos and making individual teams nearly impossible to tap accurately.
- **Label:** `reproduced` (`before-home-390x844.png`); root cause `traced` in CSS.
- **Responsible files:** `services/frontend/src/theme.css` (lines 152–157, overriding `styles.css:329-330`'s scrollable `720px` mobile map with `width: 100%` and `20px` markers) and `services/frontend/src/components/NhlMap.tsx`.
- **What would overturn it:** Mobile map markers having clear separation and reliable touch targets (or a touch-friendly zoom/list alternative) at `390x844`.

### 5. Home (`/`) — `1440x900` & `390x844` — Outdated copy claims `"goalies not yet"` directly above valued goalies in the ranking
- **What is wrong:** The hero subtitle reads `"a value estimate for every skater contract"` and the list summary reads `"Model updated Dec 12 · 661 skater contracts valued · goalies not yet"`, directly contradicting rows #21 (`Casey DeSmith`, `G`, `+$5.576M`, `Bargain`) and #22 (`Logan Thompson`, `G`, `+$5.548M`, `Bargain`) in the table immediately below (as well as valued goalies `Sergei Bobrovsky` and `Anthony Stolarz` on `/teams/TOR`).
- **Label:** `reproduced` (`before-home-1440x900-full.png`, `before-home-390x844-full.png`; corroborated by `before-team-1440x900-full.png`); root cause `traced` in JSX.
- **Responsible files:** `services/frontend/src/pages/Home.tsx` (lines 101 and 228; note `services/frontend/src/pages/TeamPage.tsx` line 56 also still mentions `"goalies or too little NHL data"` when `n_unvalued > 0`, though `n_unvalued === 0` for TOR).
- **What would overturn it:** Goalies being excluded from `/api/v1/values` and `n_valued`, or the copy being updated to match the valued goalie support.

### 6. Player (`/players/8479318`) — `1440x900` & `390x844` — Contradictory 2026-27 realized GAR on the same page (`17.1 GAR` vs `19.6`) *(outside allowed paths — hand to Claude)*
- **What is wrong:** On Auston Matthews's player page, `Contract value 2026-27` reports `THIS SEASON SO FAR 17.1 GAR in 31 GP (82-game pace 45.1)` (and `This season only` reports `46.0 GAR pace`), while the `Season by season` chart (`GOALS ABOVE REPLACEMENT (GAR)`) directly underneath reports `19.6` for `2026-27 so far`. Showing two different season-to-date GAR numbers without explanation undermines trust in the model output.
- **Label:** `reproduced` (`before-player-1440x900-full.png`, `before-player-390x844-full.png`); data sources `traced` (`ValueCard.tsx:114` displays `v.realized_gar` from `/players/{id}/value`; `SeasonChart.tsx:39` displays `s.gar` from `/players/{id}/seasons`).
- **Responsible files:** Backend API / model logic serving `/api/v1/players/{id}/value` and `/api/v1/players/{id}/seasons` (`services/api` / `services/model`, outside `services/frontend/src/**`).
- **What would overturn it:** Confirming both endpoints return the same 2026-27 GAR figure (or confirming they intentionally measure different quantities, in which case the UI labels should distinguish them).

### 7. Home (`/`) & Standings (`/standings`) — `1440x900` & `390x844` — Dark team logos (`TBL`, `TOR`, `WSH`) disappear against the dark navy table background
- **What is wrong:** Transparent team logos rendered directly on `--panel` (`#102138`) make dark-blue logos nearly invisible: Tampa Bay Lightning (`TBL`) looks like an empty blank gap in `before-home-1440x900-full.png` (rows 1, 8, 16) and `before-standings-1440x900.png` / `before-standings-390x844.png` (Atlantic #3); Toronto (`TOR`) and Washington (`WSH`) also have poor contrast. Every other view (`/teams`, `/teams/:abbrev`, map pins) places logos on a light plate (`#eef4fb` or white radial gradient).
- **Label:** `reproduced` (`before-home-1440x900-full.png`, `before-standings-1440x900.png`, `before-standings-390x844.png`); root cause `traced` in CSS.
- **Responsible files:** `services/frontend/src/theme.css` (line 118: `.row-team-logo`) and `services/frontend/src/polish.css` (line 117: `.row-logo`).
- **What would overturn it:** Switching to dark-background-safe NHL logo assets from the API or adding a light badge/backdrop so dark emblems remain legible against `#102138`.

### 8. Team (`/teams/TOR`) — `390x844` — `Contract grade` badge (`B`) is squished horizontally into a skinny rectangle
- **What is wrong:** Inside `.team-grade .tg-main` (`display: flex`), the large square `B` badge (`.grade-lg`, `3.2rem × 3.2rem`) shrinks horizontally when the adjacent summary text wraps onto three lines, distorting it into a tall narrow rectangle instead of a square.
- **Label:** `reproduced` (`before-team-390x844.png`); root cause `traced` in CSS.
- **Responsible files:** `services/frontend/src/styles.css` (lines 385–394: `.grade` / `.grade-lg` is missing `flex: none` / `flex-shrink: 0`).
- **What would overturn it:** Computed `width` and `height` of `.team-grade .grade-lg` both equalling `48px` (`3.2rem`) at `390x844`.

### 9. Home (`/`) — `1440x900` & `390x844` — Lower rows of Best Value table show blank dark avatar circles
- **What is wrong:** Rows 20–25 in `before-home-1440x900-full.png` (`Mark Scheifele`, `Casey DeSmith`, `Logan Thompson`, `Jackson LaCombe`, `Anders Lee`, `Jake Sanderson`) and rows 21–25 in `before-home-390x844-full.png` display blank dark circles instead of headshots or initials. Row 20 (`Mark Scheifele`) loaded on mobile but not desktop, proving `loading="lazy"` left below-the-fold images unloaded; additionally, unlike `TeamLogo`, `Avatar` has no `onError` handler to fall back to `.row-avatar-empty` initials if a headshot URL fails.
- **Label:** `reproduced` visually (`before-home-1440x900-full.png`, `before-home-390x844-full.png`); `loading="lazy"` and missing `onError` `traced` in `RowCells.tsx:6-9`; whether rows 21–25 also 404 on the NHL CDN is `hypothesis`.
- **Responsible files:** `services/frontend/src/components/RowCells.tsx` (lines 6–9).
- **What would overturn it:** Scrolling to the bottom of `/` in a live browser and seeing all 25 headshots load (overturning any 404 hypothesis, while the missing `onError` fallback remains traced in code).

### 10. Player (`/players/8479318`) — `390x844` — Hero action buttons (`View card`, `Compare`) are left-aligned in a centered mobile hero
- **What is wrong:** At `<= 560px`, `.player-hero` centers the headshot, eyebrow, player name, bio line, and stat cards, but `.player-actions` (`View card`, `Compare`) stays flush left because it is a flex row with default `justify-content: flex-start`.
- **Label:** `reproduced` (`before-player-390x844.png`); root cause `traced` in CSS.
- **Responsible files:** `services/frontend/src/cards.css` (line 304: `.player-actions`) and `services/frontend/src/polish.css` (lines 97–101).
- **What would overturn it:** `.player-actions` aligning horizontally centered beneath the bio line at `390x844`.

*Other audited pages:* `Teams` (`/teams`) and `404` (`/this-page-does-not-exist`) rendered cleanly at both `1440x900` and `390x844` with no layout, overflow, contrast, or clipping issues. `Cards` (`/cards`) rendered cleanly at both viewports (minor observation: the `← → to browse · click the card to flip` hint still references keyboard arrows and clicking on mobile touch viewports). Horizontal-scroll tables on `Player` (`What it takes to earn this contract`, `Regular-season rates`) and `Team` (`Cap outlook`) remained properly bounded inside their cards at `390x844` without overflowing the page.

---

## Part B — Single Fix

### Issue fixed & why it was the most severe
**Fixed Issue #1: Standings (`/standings`) mobile horizontal card/page overflow hiding `OTL`, `PTS`, and `DIFF` at `390x844`.**

This was the single most severe reproduced frontend issue because:
1. It broke the page's outer viewport width — all four division cards blew past the right edge of the `390px` viewport with their right borders off-screen, causing page-level horizontal overflow instead of keeping the table contained.
2. It hid three essential standings columns — including **`PTS`**, the primary metric the entire page is ranked by — across all four divisions on mobile.
3. By contrast, every other layout issue on mobile (such as the Home leaderboard's ~40px `Surplus` clip) stays contained within its card border and `.scroll` box without breaking the viewport layout.

### Changes made (2 files, +19 / -3 lines)
1. `services/frontend/src/polish.css` (lines 135–150):
   - Changed `@media (max-width: 1180px)` `.standings-grid` from `grid-template-columns: 1fr` to `grid-template-columns: minmax(0, 1fr)` and added `.standings-card { min-width: 0; }` so single-column division cards never expand past the viewport width.
   - Added `@media (max-width: 560px)` rules matching the existing mobile table scale in `values.css` (`0.8rem` card horizontal padding, `0.84rem` table font size, `0.3rem` horizontal cell padding, compact `22px` logo and `1.55rem` square non-shrinking grade badge, right-aligned compact `PTS` column with `.pts-fill` bar hidden on narrow phones).
   - Desktop (`> 1180px`, including `1440x900`) CSS is completely untouched.
2. `services/frontend/src/pages/StandingsPage.tsx` (lines 71–76):
   - Rendered the full team name inside `.label-full` and the 3-letter team abbreviation (`r.team_abbrev`) inside `.label-short` (reusing the existing `.label-full` / `.label-short` breakpoint at `<= 560px` in `theme.css`), with `title={r.name}` on the team link, so all 8 columns (`#`, `Team`, `GP`, `W`, `L`, `OTL`, `PTS`, `DIFF`) fit cleanly inside `390px` (`~292px` minimum table width in a `334px` inner container) with zero clipping and zero horizontal scroll.
   - Desktop (`1440x900`) renders only `.label-full` (`display: none` on `.label-short` removes it from flex layout), keeping desktop pixel-identical.

### Before / after screenshots (`projektit/agents-local/gemini-0002/`)
- **Before:**
  - `before-standings-1440x900.png` / `before-standings-1440x900-full.png`
  - `before-standings-390x844.png` / `before-standings-390x844-full.png`
- **After (to be captured by local Claude after build):**
  - `after-standings-1440x900.png` / `after-standings-1440x900-full.png`
  - `after-standings-390x844.png` / `after-standings-390x844-full.png`

---

## Handoff

- **Head SHA:** set by local Claude
- **Check output:** Pending local Claude (`npm ci`, `npm test`, `npm run build` in `services/frontend`, plus `after-standings-*` screenshots at `1440x900` and `390x844`)
- **Issue fixed (one line):** Fixed mobile horizontal overflow on `/standings` (`minmax(0, 1fr)` grid track + compact `<=560px` layout with team abbreviations) so all four division cards stay inside `390px` and display all 8 columns including `OTL`, `PTS`, and `DIFF`, leaving `1440x900` unchanged.
- **Remaining issues (from Part A):**
  - #2 Home `390x844`: `ValueTable` clips `Surplus` column (`SURP`, `+$9`, `+$`) — frontend (`values.css`, `ValueTable.tsx`)
  - #3 Home `390x844`: `Contract so far` segmented option hidden off-screen & `Pacific` division chip clipped — frontend (`theme.css`, `styles.css`)
  - #4 Home `390x844`: `20×20px` overlapping mobile map tap targets in Northeast — frontend (`theme.css`, `NhlMap.tsx`)
  - #5 Home `1440x900` & `390x844`: outdated `"skater contracts valued · goalies not yet"` copy above valued goalies — frontend (`Home.tsx`, also check `TeamPage.tsx:56`)
  - #6 Player `1440x900` & `390x844`: contradictory 2026-27 realized GAR (`17.1 GAR` vs `19.6`) — **hand to Claude** (backend API/model)
  - #7 Home & Standings `1440x900` & `390x844`: dark team logos (`TBL`, `TOR`, `WSH`) invisible/low-contrast on dark table background — frontend (`theme.css`, `polish.css`) or API logo variant
  - #8 Team `390x844`: `Contract grade` badge (`B`) squished horizontally in flex header — frontend (`styles.css`)
  - #9 Home `1440x900` & `390x844`: blank avatar circles on lower rows (`loading="lazy"` + missing `onError` fallback; verify whether rows 21–25 CDN URLs 404) — frontend (`RowCells.tsx`; backend/ingest if headshot URLs are broken)
  - #10 Player `390x844`: `.player-actions` (`View card`, `Compare`) left-aligned in centered mobile hero — frontend (`cards.css`, `polish.css`)
- **Hand to Claude (outside allowed paths):**
  - **Issue #6** (Player page 2026-27 GAR mismatch: `/api/v1/players/{id}/value` returns `realized_gar = 17.1` while `/api/v1/players/{id}/seasons` returns `gar = 19.6` for `2026-27 so far`, rooted in `services/api` / `services/model`).
  - Optionally check **Issue #7** if dark-theme NHL logo URLs should be served from `services/api` / ingest, and **Issue #9** if any of rows 21–25 have stale/404 `headshot_url` values in the database.
- **What the next owner must check:**
  - Verify `npm ci`, `npm test`, and `npm run build` pass in `services/frontend`.
  - Verify `after-standings-390x844.png` and `after-standings-390x844-full.png` show all 4 division cards cleanly bounded inside `390px` (right borders visible, no page horizontal scroll) and all 8 columns (`#`, `TEAM` with logo + 3-letter code + grade, `GP`, `W`, `L`, `OTL`, `PTS`, `DIFF`) readable without clipping.
  - Verify `after-standings-1440x900.png` matches `before-standings-1440x900.png` with nothing moved.
  - Note: `styles.css:338` also has `.grid-2, .grid-4 { grid-template-columns: 1fr; }` (left untouched to keep the diff scoped to Standings); worth changing to `minmax(0, 1fr)` in a future sweep if any other `.grid-2` card ever gets a wide table.
