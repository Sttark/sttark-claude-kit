# NEXT

## Now
Nothing in progress. Phase 9 part 1 (`asana-sync`) is in `main`, with the rest of the Orchestrator. Work goes to `main` by pull request.

## Next
Nothing for an unattended run.

## Later
- Nightly run (phase 9 part 2), parked by Cole on 2026-12-02, moved to the backlog by Cole on 2026-12-07. Branch `phase9-nightly`, last commit 9a1cd2b (unfinished round 6, not validated). Nothing of it is in `main`.
  - To resume: finish round 6, then a validator check, then the live proof with the real Claude (only with Cole's yes), then open a pull request to `main`.
  - Round 6 scope: keep only plain files from a kept clone (no `.git` at any depth) and delete the clone; tighter size limit and env check; spy test for the claude timeout path; real-git shallow test.
  - Cole's decisions: items run only when marked `(nightly)` in NEXT.md (opt-in); login is the company Max plan, so `ANTHROPIC_API_KEY` and `ANTHROPIC_AUTH_TOKEN` never reach the run.
  - Validator reports are in the orchestrator findings folder (latest: FAIL on 77fc40c, nested `.git` and a child that survives the run).

## Blocked
- Needs Cole: try `asana-sync` on a real `otr-asana-<day>.json` in a Code tab session (pass 1 only).
- Needs Cole: retire the org skill `onshape-asana-update`, by hand, outside this repo.

## State
- Branch: `orchestrator`. Tests: all `tools/*-test.py` pass except the known `wait-test.py` failure ("no Claude app link"); `python3 tools/whats-new.py check` passes.
- Skill: `Resources/skills/asana-sync/SKILL.md`. Agent: `Resources/agents/asana-update-specialist.md`.
- Command: `claude-daylog synced YYYY-MM-DD [--repo R ...]` (tests in `tools/daylog-test.py`).
- Unknown: whether `asana_create_task` accepts project and section.
- Decisions and rules for the skill are in README.md ("Asana sync"); the open decision for Cole is item I34 in `docs/orchestrator-issues.md`.
