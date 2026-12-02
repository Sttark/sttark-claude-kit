# NEXT

## Now
The `asana-sync` work is merged into `phase9-asana` (db6811f, with the review fixes on top). Next: validation, then the merge into `orchestrator`. Do not push, do not merge to main.

## Next
Nothing for an unattended run.

## Blocked
- Needs Cole: try `asana-sync` on a real `otr-asana-<day>.json` in a Code tab session (pass 1 only).
- Needs Cole: retire the org skill `onshape-asana-update`, by hand, outside this repo.

## State
- Branch: `phase9-asana`. Tests: all `tools/*-test.py` pass except the known `wait-test.py` failure ("no Claude app link"); `python3 tools/whats-new.py check` passes.
- Skill: `Resources/skills/asana-sync/SKILL.md`. Agent: `Resources/agents/asana-update-specialist.md`.
- Command: `claude-daylog synced YYYY-MM-DD [--repo R ...]` (tests in `tools/daylog-test.py`).
- Unknown: whether `asana_create_task` accepts project and section.
- Decisions and rules for the skill are in README.md ("Asana sync"); the open decision for Cole is item I34 in `docs/orchestrator-issues.md`.
