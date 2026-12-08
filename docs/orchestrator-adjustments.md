# Orchestrator adjustments (plan, 2026-12-02)

Goal: remove the parts that Claude Code or main already does, and change four parts of the orchestrator.
Branch: `orchestrator`. Each work item goes to an implementer, tests first, then a validator check.
Status (2026-12-07): all items are built and merged into `orchestrator`: the production guard with its switch, change summary and secret scan (item 1, `adj-prod-guard`), the parallel hook (item 2, `adj-parallel`), no /clear with the restore at every start and the day log clean-up (items 3 and 4, `adj-no-clear`) and the open items file (item 6, `adj-open`). Later `adj-*` branches fixed gaps found in use; the list is in the plan file. Only the GitHub secret scanning check (item 1) is still unknown: see Decision 8. The text below is the plan as it was decided; the README says how each part works now.

## 1. Production guard: its own switch, a change summary and a secret scan

What it is now:
- `prod-guard.py` (README item 40) is on whenever the Orchestrator switch is on. It has no switch of its own.
- It denies a push to main or master, a merge, a deploy and a production migration until the person types `approve <action>`.

Decided:
- **New switch:** "Production guard" in Kit Settings, under Orchestrator. Default: on.
- **Secret scan on every push, always:** a hook with no model, on with the guard on or off. It scans the lines that the push adds for key and token patterns (GitHub, AWS, Slack, Google, Anthropic, private key blocks), high-entropy strings, and files such as `.env`, `*.pem` and `id_rsa`. It uses `gitleaks` if it is installed, and its own patterns if not. A hit stops the push and shows file:line with the value masked. For a false alarm, the person lets the push through with the typed approval phrase.
- **Guard on:** the same deny as now, plus a change summary:
  - The deny message tells the orchestrator to start a new read-only agent, `change-summary`, on Sonnet. That agent gets only the commit range that the hook wrote, not the orchestrator's own description, so its summary is independent. It returns at most 6 bullets in plain English: what changes for people, the risky parts, and anything that looks unrelated.
  - The person sees the bullets and the scan result together, then types `approve <action>` (as now) or says no.
  - The hook accepts the approval only when a summary exists for that exact commit range. An approval holds for that range only.
- **Guard off:** the deny hooks are removed. The orchestrator may pull, push and merge with no approval, and the working rules say so. The secret scan still runs. Claude Code's own limits still apply (auto mode, deny rules).
- **Open:** GitHub has its own secret scanning and push protection. A researcher checks if Sttark uses it. The local hook stays in all cases, because it stops a secret before it leaves the Mac.
- Files: `prod-guard.py`, a new `secret-scan.py`, a new `Resources/agents/change-summary.md`, `install-hooks.py` (`--prod on|off`), `Sources/Switches.swift`, `Window.swift`, `Menu.swift`, the orchestrate skill, README item 40 and a new README item, and tests.

## 2. Parallel reminder hook (new)

Decided:
- **Purpose:** remind the orchestrator to start more agents when it runs fewer than 3 and other work can run at the same time.
- **Count:** the Kit already sees each agent start and stop (`SubagentStart` and `SubagentStop`, README item 34). The new hook keeps a count of the running agents for each session.
- **When it fires:** at the end of a main-agent turn (`Stop`), while 1 or 2 agents run and the hook is not snoozed. With 0 agents it is silent.
- **What it says:** "You run N agents. If independent items wait in your plan, start an agent for each now. If not, say in one line why not." This is a `Stop` block, so the orchestrator gets one more step to decide.
- **Snooze:** after the hook fires once, it stays silent until the running count drops to 0 and then at least 2 new agents start. It never fires when `stop_hook_active` is set, so it cannot loop.
- **Skill:** the orchestrate skill gets a short "Parallel check" section. Keep a list of the independent items. When the reminder comes, start an agent for each item that does not wait on another, or give the reason in one line.
- Files: a new `parallel-hook.py`, `install-hooks.py`, the orchestrate skill, a new README item, and `tools/parallel-test.py`.

## 3. No more /clear: remove the rotation hook

Decided:
- **Remove the rotation hook** (`rotation-hook.py`, README item 39) and its tests. Auto-compact does the job, as Claude Code sets it. The Kit does not change auto-compact and sets no context limit.
- **Remove every Kit part that exists only for /clear:** the "ask for /clear" text in the orchestrate skill and the working rules, the rotation steps in the `context-and-state` skill, and `STTARK_CONTEXT_WINDOW` in the docs. Cole removes `STTARK_CONTEXT_WINDOW` from `~/.claude/settings.json`.
- /clear stays a Claude Code command. If a person types it, the restore in item 4 still runs, because it uses the same hook.
- Files: `rotation-hook.py` (removed), `tools/rotation-test.py` (removed), `install-hooks.py` (also removes the old hook entry from settings), the orchestrate and context-and-state skills, README item 39 (marked removed).

## 4. Saved state for a new chat, and day log clean-up

What the Kit has now:
- **Shipped Kit (main):** it saves no task state for a new chat. "src" is only the folder that sessions start in (`~/src`). Claude Code's `--resume` is the only way back to an old chat.
- **Orchestrator:** capture of questions and findings (README item 41) is given back at a new chat, compaction, resume and /clear. The state file for each repo and the day log's open items are given back only after /clear.

Decided:
- **Keep** the capture, the state file for each repo, the day log and Asana sync.
- **Give back at every start:** the `SessionStart` restore gives the state file and the day log's open items at a new chat, compaction and resume (matcher `startup|clear|compact|resume`), not only after /clear. A new chat in a repo then picks up where the last one stopped.
- **Day log clean-up:** the Kit deletes day log files and `findings/*.md` reports older than N days (setting `daylog_keep_days`, default 30). It runs at most once a day, from the day log hook. It never deletes the current day, and never a day that is not yet marked as synced to Asana when Asana sync is in use. It moves the files to the Trash, not a hard delete. The `pending.md` file keeps only the open items and the last 50 answered ones.
- Files: `daylog.py`, `install-hooks.py`, `tools/daylog-test.py`, `tools/capture-test.py`, README items 38 and 41.

## 5. Not changed

- **Inline guard:** main's "Work like a manager" rule only advises, and this guard blocks.
- **Subagent rules:** Claude Code gives the hook point, and the Kit's rules are the content.
- **Page-check guard:** nothing in main or Claude Code does it.
- **Agents and skills:** nothing in main or Claude Code does it.
- **Nightly run:** parked. See NEXT.md, Later.

## 6. Open items file (OPEN.md)

Decided (Cole, 2026-12-02):
- **End of turn:** with Orchestrator on, the Kit rule that gives a table of asks at every end of turn goes away. Each orchestrator message gives its answer, then ends with only a link to OPEN.md. The link text shows counts, for example "Open items: 2 questions, 1 for you".
- **Where:** the file is `OPEN.md` at the root of the session's repo. If the session folder is not a repo, it is in the session folder. The side panel of the Claude app opens only files in the session's folder.
- **Git:** a line in `.git/info/exclude` keeps it out of git. The Kit adds the line automatically. There is nothing to commit, and nobody else sees the file.
- **One file for each repo:** all sessions in the repo write to it. Each item names the session that added it.
- **Sections:** Questions for you (IDs Q1, Q2 ...), For you to do (A1 ...), Work in progress (W1 ...), and Closed (the last 10).
- **A question has:** its ID, the question, 1 or 2 sentences of background, and a recommendation ("Rec:").
- **IDs:** they count up for each repo and never repeat.
- **The command:** `claude-open` adds and edits items and prints the new ID. Its data is a JSON file in the Kit's orchestrator state folder. It writes OPEN.md again from that data at each change.
- **Answers:** Cole answers in the chat with the ID, for example "Q14: 30 days". A `UserPromptSubmit` hook finds the IDs in his message. It moves each item to Closed with his words. It uses no model.
- **Stop hook:** a `Stop` hook stops the agent when its reply asks a question that has no Q ID in OPEN.md. It tells the agent to add the question.
- **Capture:** OPEN.md replaces the capture into `<repo>.pending.md`. The session start restore gives the open items from OPEN.md.
- **Phone:** `claude-link` gives a link with the Mac's Bonjour name (README item 16). Check if that link opens on the phone, and use it for the OPEN.md link only if it does.
- **Build order:** the build starts after the no-clear branch merges. Both change the session start restore and the capture hook.

## Order of work

1. At the same time, each in its own worktree: the production guard and secret scan (item 1), the parallel hook (item 2), and the /clear removal with the state restore and clean-up (items 3 and 4 together, because they touch the same files).
2. One validator pass on each, then a merge into `orchestrator`.
3. Cole: run the install, then remove `STTARK_CONTEXT_WINDOW` from `~/.claude/settings.json`.
4. After the no-clear work (items 3 and 4) merges: the open items file (item 6).

## Decisions (Cole, 2026-12-02)

1. Secret scan: on every push, always, as a hook. Decided.
2. Approval: the typed phrase, as now. Decided.
3. Summary model: Sonnet. Decided.
4. Parallel hook with 0 agents: silent. Decided.
5. Guard switch: on for new installs. Decided.
6. Rotation: removed; rely on auto-compact. Decided.
7. Day log: keep, give back at every start, delete after 30 days. Decided.
8. Open: is GitHub secret scanning on for Sttark repos? UNKNOWN (checked 2026-12-07). `gh api repos/Sttark/sttark-claude-kit` shows the repo is public, but its `security_and_analysis` field is empty because that field is shown only to a repo admin, and this Mac's token has push access, not admin. `gh api repos/Sttark/sttark-claude-kit/secret-scanning/alerts` answers 404 (off, or hidden from this token: it does not say which). GitHub turns secret scanning on by default for public repos, but that is not a check of this repo. An admin checks with `gh api repos/Sttark/sttark-claude-kit --jq .security_and_analysis` (look for `secret_scanning` and `secret_scanning_push_protection`, each `enabled`), or in Settings > Code security. The local hook stays either way.
