# Orchestrator adjustments (plan, 2026-12-02)

Goal: remove the parts that Claude Code or main already does, and change four parts of the orchestrator.
Branch: `orchestrator`. Each work item goes to an implementer, tests first, then a validator check.
Status: draft. The open questions are at the end. Nothing is built yet.

## 1. Production guard: its own switch, a change summary and a secret scan

What it is now:
- `prod-guard.py` (README item 40) is on whenever the Orchestrator switch is on. It has no switch of its own.
- It denies a push to main or master, a merge, a deploy and a production migration until the person types `approve <action>`.

Change:
- **New switch:** "Production guard" in Kit Settings, under Orchestrator. It works only while Orchestrator is on. Default: on.
- **Guard on:** the same deny as now. When it denies, it also does two more things:
  - **Secret scan, with no model:** the hook scans the lines that the push or merge adds. It looks for key and token patterns (GitHub, AWS, Slack, Google, Anthropic, private key blocks), high-entropy strings, and files such as `.env`, `*.pem` and `id_rsa`. It uses `gitleaks` if it is installed, and its own patterns if not. Each hit shows file:line, with the value masked.
  - **Change summary, from an agent:** the deny message tells the orchestrator to start a new read-only agent, `change-summary`. That agent gets only the commit range that the hook wrote, not the orchestrator's own description of the change, so its summary is independent. It returns at most 6 bullets in plain English: what changes for people, the risky parts, and anything that looks unrelated.
  - **The person sees** the bullets and the scan result together, then approves (`approve push`, `approve merge`) or says no.
  - **The hook checks that a summary exists** for that exact commit range before it accepts the approval, so the orchestrator cannot skip the summary.
  - **An approval holds for one commit range only.** A new commit after the approval needs a new approval.
- **Guard off:** the prod-guard hooks are removed. The orchestrator may pull, push and merge with no approval. The orchestrator working rules say so.
  - Claude Code's own limits still apply: auto mode blocks force pushes, production deploys and merges of unapproved PRs, and deny rules still apply.
- Files: `prod-guard.py`, a new `Resources/agents/change-summary.md`, `install-hooks.py` (`--prod on|off`), `Sources/Switches.swift`, `Window.swift`, `Menu.swift`, the orchestrate skill, README item 40, and tests in `tools/prod-guard-test.py`.

## 2. Parallel reminder hook (new)

- **Purpose:** remind the orchestrator to start more agents when it runs fewer than 3 and other work can run at the same time.
- **Count:** the Kit already sees each agent start and stop (`SubagentStart` and `SubagentStop`, README item 34). The new hook keeps a count of the running agents for each session.
- **When it fires:** at the end of a main-agent turn (`Stop`), while 1 or 2 agents run and the hook is not snoozed. With 0 agents it stays silent, so that a plain conversation gets no reminder (see question 4).
- **What it says:** "You run N agents. If independent items wait in your plan, start an agent for each now. If not, say in one line why not." This is a `Stop` block, so the orchestrator gets one more step to decide.
- **Snooze:** after the hook fires once, it stays silent until the running count drops to 0 and then at least 2 new agents start. It never fires when `stop_hook_active` is set, so it cannot loop.
- **Skill:** the orchestrate skill gets a short "Parallel check" section. Keep a list of the independent items. When the reminder comes, start an agent for each item that does not wait on another, or give the reason in one line.
- Files: a new `parallel-hook.py`, `install-hooks.py`, the orchestrate skill, a new README item, and `tools/parallel-test.py`.

## 3. Rotation hook: leave auto-compact alone, optional limit only

What it is now: a reminder at 60% of the compaction point and each 10% after that, plus "Rotation now" at 80%.

Change:
- **Remove** the percentage reminders. Auto-compact works as Claude Code sets it, and the Kit does not change it.
- **Optional limit:** `STTARK_ROTATE_AT` (tokens, for example `600k`). Set it in the `env` block of `~/.claude/settings.json`, or in a Kit Settings field (see question 6). With no value, the hook does nothing.
- **When context passes the limit:** one reminder to save state and ask for `/clear`, then one more for each further 100k.
- **Before compaction:** automatic capture (README item 41) already restores open questions and findings after a compaction. Add a `PreCompact` save only if a test shows that something is lost.
- **Note:** a limit at or above the compaction point almost never fires, because compaction runs first and makes the context much smaller. The hook writes one log line when the limit is above the compaction point.
- Files: `rotation-hook.py`, `tools/rotation-test.py`, README item 39. Remove `STTARK_CONTEXT_WINDOW` from the docs and from `~/.claude/settings.json` (by Cole).

## 4. Day log: keep, reduce or remove (decision needed)

What it does now:
1. **Day log:** one file for each day, sorted by repo, with Done, Kicked back, Decided and Dropped lines. Hooks write a line for each validator verdict, and the orchestrator writes the rest with `claude-daylog`. The "Open today's log" button opens it.
2. **Asana sync reads it:** `asana-sync` turns a day log into Asana task updates and time entries. `claude-daylog synced` marks a day as done.
3. **Automatic capture** (the same `daylog.py --hook` code): it saves open questions and findings, and gives them back after `/clear` or a compaction. This is the fix for the bug where questions and findings were lost.

Options (see question 7):
- **A. Keep all of it.**
- **B. Keep capture, drop the day log and asana-sync.** Git history and pull requests already record the work that is done.
- **C. Keep capture and the day log, with hooks only.** No working rule that asks the orchestrator to write log lines, so it uses fewer turns.

## 5. Not changed

- **Inline guard:** main's "Work like a manager" rule only advises, and this guard blocks.
- **Subagent rules:** Claude Code gives the hook point, and the Kit's rules are the content.
- **Page-check guard:** nothing in main or Claude Code does it.
- **Agents and skills:** nothing in main or Claude Code does it.
- **Nightly run:** parked. See NEXT.md, Later.

## Order of work

1. Production guard (item 1) and the parallel hook (item 2), with two implementers at the same time, each in its own worktree.
2. Rotation (item 3).
3. Day log (item 4), after Cole decides.
4. One validator pass on each item, then a merge into `orchestrator`.

## Open questions for Cole

1. **Guard scope:** do the summary and the scan run only for guarded actions (push to main, merge, deploy, production migration), or for every push? Recommended: the scan on every push, also with the guard off, because it uses no model; the summary only on guarded actions.
2. **Approval:** a typed phrase (`approve push`), as now, or buttons? Recommended: the typed phrase, because the hook can prove that you typed it. Buttons need a test first, to prove that the model cannot fill in the answer itself.
3. **Summary model:** Haiku (fast) or Sonnet (better on large changes)? Recommended: Sonnet.
4. **Parallel hook with 0 agents:** stay silent, as planned, or also fire? Recommended: silent.
5. **Default of the guard switch:** on or off for new installs? Recommended: on.
6. **Rotation limit:** an env setting in `~/.claude/settings.json`, or a field in Kit Settings? Recommended: a Kit Settings field, because it is easier to find.
7. **Day log:** option A, B or C? Recommended: A if you will use Asana sync, B if you will not.
