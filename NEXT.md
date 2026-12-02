# NEXT

## Now
Branch `asana-sync-skill`: the kit skill `asana-sync` is written and wired in. Next command: open a pull request into `orchestrator` after Cole reviews it.

## Next
- Try `asana-sync` on a real `otr-asana-<day>.json` file in a Code tab session (pass 1 only).
- Check at run time whether `asana_create_task` (Sttark Workrouter MCP) takes project and section parameters.

## Blocked
- Open item: Retire org skill `onshape-asana-update` (Cole, manual, outside this repo).

## State
- Skill: `Resources/skills/asana-sync/SKILL.md`. Agent: `Resources/agents/asana-update-specialist.md`.
- New command: `claude-daylog synced YYYY-MM-DD` (tests in `tools/daylog-test.py`).
- Unknown: whether `asana_create_task` accepts project and section. The skill checks the tool schema at run time.

## Open questions
The original Q3, Q5 and Q6 text was lost to /clear on 2026-11-10. These decisions replace it. All are answered.

- D1 (answered). New kit skill. The old org skill is retired later by Cole, by hand. The new skill keeps every rule of the old one.
- D2 (answered). The skill can propose new subtasks and top-level tasks. A top-level task only when no main task fits. Pass 1 names its project and section. The assignee is the person. Each one needs approval in pass 1.
- D3 (answered). Default scope is only the day in the given file. Other days only when the person asks.
- D4 (answered). The skill also lists the other days whose day log says `asana-synced: no`, for information only.
- D5 (answered). After the approved pass 2 writes for a day succeed, the skill sets `asana-synced: yes` for that day only, with `claude-daylog synced YYYY-MM-DD`.
- D6 (answered). Two records stay apart. The day log flag means Claude Code work for that day is synced. OnShape days keep the tracker's `previousRuns` and the `otr-asana-run` record.

## Decisions made by the orchestrator (for Cole to review)
- `claude-daylog add --kind done` on a day that says `asana-synced: yes` sets it back to `no`. Reason: work done after a sync would never be listed (D4). Other add kinds keep the flag.
- If a new subtask has no parent, the skill asks which task it goes under. It offers a top-level task only as a second option in that question.
