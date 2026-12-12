# Agent task cards

One card per task for Codex or Gemini. The cloud Claude writes the card; the local Claude on
Ville's machine runs the model and pushes the branch; the cloud Claude reviews and merges.
Rules for everyone: `AGENTS.md`.

| Card | Model | Branch | Status |
|---|---|---|---|
| [0001](0001-codex-reliability-leak.md) | Codex (GPT-6.2-Sol) | `codex/0001-reliability-leak` | open |
| [0002](0002-gemini-frontend-fix.md) | Gemini 4 Neon (Antigravity) | `gemini/0002-frontend-fix` | open |

## How the local Claude runs a card

1. `cd ~\projektit\nhl-contract-analysis; git fetch origin`
2. `git worktree add ..\worktrees\<card> -b <branch> origin/main` (main must contain the card; that commit is the base SHA) (folder `projektit/worktrees/`).
3. Start the model in that worktree with this prompt and nothing else from the repo's secrets:
   "Read AGENTS.md and docs/agent-tasks/<card file>. Do the task exactly as written. Write only
   the allowed paths. Do not commit or push. End with the handoff from the card."
   - Codex: `codex exec` with workspace write limited to the worktree, reasoning effort high.
   - Gemini: `agy` in the worktree.
   Never pass `.env` or any secret into the prompt or the worktree.
4. Check, without editing the model's files:
   - `git status --porcelain` and `git diff --name-only <base SHA>` list only allowed paths.
     Anything else: do not push; report the paths to the cloud Claude.
   - Run the checks the card lists and keep the output.
5. Commit the model's files as they are, message `<card>: <summary>` with the trailer
   `Generated-By: <model name and CLI>`, then `git push -u origin <branch>`.
6. Report to the cloud Claude: branch, head SHA, check output, the model's handoff text.
   The cloud Claude opens the PR, reviews it and merges or sends it back.
7. When the PR is merged or closed: `git worktree remove ..\worktrees\<card>`.

A model may be re-run at most twice on the same card. After that the cloud Claude takes over.
