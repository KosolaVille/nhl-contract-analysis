# 0002 — Gemini: screenshot QA, then one frontend fix

- **Model:** Google Gemini 4 Neon via Antigravity CLI (`agy`)
- **Base:** the main commit that merged PR 84 (which adds this card). The local Claude records
  the exact SHA in its report. Code under audit is unchanged from `6d8e5b3`.
- **Branch:** `gemini/0002-frontend-fix`
- **Allowed paths (write):**
  - `services/frontend/src/**` (not `api.ts`: its types follow the API and belong to Claude)
  - `docs/agent-tasks/reports/0002-gemini.md`
- **Not allowed:** `package.json`, `package-lock.json`, `vite.config.ts`, any other file outside
  `services/frontend/src` except the report, new dependencies. Do not commit or push; the
  local Claude does.
- **Checks:** in `services/frontend`: `npm ci`, `npm test`, `npm run build`

## Part A — screenshot QA (report only)

The local Claude starts the site from the worktree (`docker compose up` or `npm run dev`
against the running API) and gives you the URL. Look at these pages at **1440x900** and
**390x844**: home (map + lists), a player page, a team page, the teams list, standings, the
cards page, and a 404. Screenshots go to `projektit/agents-local/gemini-0002/` on Ville's
machine, not into the repo.

In `docs/agent-tasks/reports/0002-gemini.md` list up to 10 issues, most severe first. For each:
page, viewport, what is wrong, label (reproduced, with the screenshot file name, or hypothesis), and the file you think is responsible. Layout, overflow, contrast, tap targets,
broken or clipped text, and loading/error states count. Taste changes to the design do not.

## Part B — one fix

Fix the **single** most severe reproduced issue from Part A.

- At most ~150 changed lines, in as few files as possible. No refactoring of nearby code, no
  renames, no moving files, no new components unless the fix needs one.
- Keep the existing look (theme colours, fonts, spacing scale in `theme.css`).
- If the issue's cause is in the API data or in `api.ts`, do not fix it: report it and pick the
  next issue.
- Add or update a vitest test if the fix changes logic in a `.ts` file. Pure CSS fixes need none.
- Before/after screenshots of the fixed page at both viewports go next to the Part A ones; name
  them in the report.

## Acceptance criteria

- Only allowed paths changed; `npm test` and `npm run build` pass.
- The report names the issue fixed and why it was the most severe.
- After screenshots show the issue gone at both viewports, and nothing else on that page moved.

## Handoff

Head SHA, check output, the issue fixed in one line, the remaining issues list, and which of
them you would hand to Claude because they are outside your allowed paths.
