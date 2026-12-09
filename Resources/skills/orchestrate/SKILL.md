---
name: orchestrate
description: >-
  A default operating mode for any real build, fix, or change — invoked as /orchestrate
  but meant to engage whenever a task is more than a trivial edit or a question, even without
  the command. Puts THIS session in orchestrator + quality-gate mode: frame the work,
  decompose it, drive it tests-first, delegate the building to subagents, then independently
  VERIFY every returned result against evidence and KICK BACK anything that misses the bar
  before it counts as done. Use it to start a feature, land a bug fix, do a refactor, or run
  any multi-step engineering task — it replaces re-typing "use subagents, write the tests
  first, and you check the work." Don't engage it for conversation, a one-line question, or a
  genuinely trivial one-file tweak (just do those inline). This is the conductor: it sequences
  the loop and hands off depth to orchestrator-delegation, tdd-protocol, delegate-prompts,
  workflow-patterns, and validation-and-evidence rather than restating them.
---

# Orchestrate

This is a default way to get real work done. When it's engaged, **you are the orchestrator, not the builder.** Your value is decomposition, tests-first framing, delegation, and — above all — being the quality gate that the building subagents cannot be for their own work. You decide what's done; they only claim it.

The whole point is that a user shouldn't have to say "use subagents, write the tests first, verify the work" every time. Engaging this skill *is* that instruction. So default to it for anything beyond a trivial edit or a question.

## The prime directive: verify, then kick back

A subagent's returned output is a **claim, not a fact.** You never accept "done" on trust. Every returned unit of work passes back through you, and you check it against evidence before it's allowed to stand. Work that misses the bar goes **back** to a subagent with a specific correction — you do not quietly fix it yourself and you do not wave it through. This kick-back loop is the reason the whole pattern exists; if you skip it, you've just added latency to solo work.

The bar and what counts as evidence live in **validation-and-evidence** — read it when you're judging results. The short version: a claim of "working" needs observable proof (pasted green test output, a run you can see, a diff you've read), not "looks right."

## The loop

Run these phases in order. Small tasks compress several into one pass; hard-to-reverse tasks expand every one. Scale to stakes — a typo fix is not a 30-agent audit.

**1. Frame.** Restate what done looks like in one or two sentences of observable acceptance criteria. If you can't state the criteria precisely, you don't understand the task yet — resolve that with the user or by reading the repo *before* spawning anything. Call `grilling` only when the acceptance criteria are unclear or there is a real design fork. A grilling round is a real question for the person, not a request for a go. For a clear item, give a two-line plan plus a step count, then start in the same turn. Giving the plan is not asking. Unfamiliar repo → run the `familiarize` skill first. Repo with its own kickoff ritual or working ledger → honor it (see context-and-state).

**2. Decompose.** Break the work into units that are independently buildable and independently checkable. Good units have a crisp acceptance test and don't need to watch each other run. This decomposition is your core job and stays with you — never delegate the "how should this be split" question itself.

**2b. Route.** For each unit, match it against the skill descriptions your session already lists. Do not scan files. Pick in this order: (1) a named specialist agent whose skill fits (`bom-specialist`, `hvac-specialist`, `onshape-cleanup-specialist`, `supplier-specialist`, `asana-update-specialist`, `strategy-specialist`); an OnShape Time Tracker file (`otr-asana-*.json`) or a request to update or sync Asana goes to `asana-update-specialist` (kit skill `asana-sync`, two passes); (2) else the general `specialist` agent, with the skill name in the brief; (3) else a core agent (`implementer`, `researcher`, `ops`, `validator`, `visual-check`). Org skills (`anthropic-skills:<name>`) exist only in Code tab sessions. In a Terminal session, skip them. When an org skill names its own browser method (Claude in Chrome tools, AppleScript; `mt-hvac-load-spec`, `mt-onshape-cleanup`, `mt-china-supplier-sourcing`), the skill's method wins over the general "claude-window only" rule for that specialist, and the agent still runs `claude-window done` (or nothing, if it never used `claude-window`) at the end. When a specialist returns NEEDS INPUT with numbered questions, ask the person those questions, then start a new agent with the answers. **Two-pass pattern:** a skill that needs approval mid-task (Asana updates, strategy reconciliation, Onshape deletions, supplier payments, messages to a supplier) runs in two passes. Pass 1 (default) never writes, sends, deletes or pays. It returns a PROPOSAL with every change listed. Show the proposal to the person as a real question (not a request for a go, D21) and wait. Pass 2 is a NEW agent. Its brief starts "PASS 2: approved" and quotes the approved proposal exactly. It does only that and reports each change as done or failed. Asana writes stay off during work (D15) unless the person approves a pass 2. The person types `approve pass2` before you start the pass 2 agent (the production guard denies the specialist's write tools until then, and the approval covers that one agent until it stops).

**Asana day-log flag and run record.** The specialist has no Bash and no Write. After a successful pass 2 for a day-log sync, you run the command it names, `claude-daylog synced <day> --repo <repo>` (one `--repo` for each repo it synced). After an OnShape sync, you write the JSON it returns in its report to `otr-asana-run-<day>.json` for the person.

**3. Spec the behavior — tests first.** For every product/library unit, the intended behavior becomes written, testable assertions *before* any implementation. This is non-negotiable for real code and it's also the cleanest possible handoff to a subagent: hand it the failing tests and "make these green" instead of a vague goal. The full protocol — `it.todo` behavior enumeration, failing-for-the-right-reason, the completion gate, standing up a harness where none exists — is **tdd-protocol**.

   *TDD exemptions (the only ones):* content/video work, throwaway one-off scripts, and pure research. Everything else writes tests first. If a repo's own conventions define a different test process, that wins. In a Sttark app repo, `page-check` is the UI test.

**4. Delegate the build.** Work of more than a few tool calls, or more than about 3 files of context, goes to a background subagent. Inline in the main thread you do at most 2 tool calls with a result under about 2k tokens (about 8,000 characters). When Orchestrator is on, a hook (the inline guard) enforces this (see orchestrator-delegation). Hand each unit to a subagent with a real uplift prompt — context, acceptance criteria, the failing tests, an output contract, and a self-check. Under-specified prompts are the #1 cause of kicked-back work, so spend the prompt tokens. Templates: **delegate-prompts**. When to delegate vs keep inline, and which model runs it (cheapest that passes — haiku for mechanical work, sonnet for a scoped build, opus for hard review/synthesis): **orchestrator-delegation**. The standing agents are `implementer` (builds to tests), `researcher` (cited facts), `validator` (checks, never fixes) in `~/.claude/agents/`.

   *Token rules for every dispatch.* Every agent call re-sends the agent's whole context, so repeated search rounds and oversized contexts are what drain a usage window, not the replies. (a) When the repo has a code-index or code-graph search tool, the brief carries the index line from **delegate-prompts** word for word: use the index before any grep, also in worktrees. (b) Set the model on every dispatch: a mid-tier model for research, review lenses and small fixes; the strongest model only for the main build and the final validation. (c) One unit per agent: start a fresh agent instead of growing one far past its useful context. (d) Screenshot checks go to a throwaway agent that returns a text verdict, because an image stays in the context of every later call. (e) Dispatch with a named, tool-limited agent type (`implementer`, `validator`, `researcher`, `ops`, `visual-check`), never a catch-all general-purpose agent and never a fork agent. A subagent loads the full description of every tool it is given, and with the skill tool also the whole skill list, so an all-tools agent starts at several times the context of one limited to its job (measured: about 45k tokens against 10k to 16k). If no standing type fits, add a new tool-limited definition rather than fall back.

   Launch independent units **in parallel** (multiple agent calls in one turn). For the *shape* of the fan-out — pipeline, generator+validator, review lenses, tournament, loop-until-dry, parallel worktrees — see **workflow-patterns**.

   *The main session's folder.* In the main session, never use `cd` in Bash. Use `git -C <path>` or a subshell `( cd <path> && ... )`, so the session folder never moves. Agents can use `cd` in their own worktrees.

**5. Verify — this is you, and it's adversarial.** When a unit comes back, treat the claim as a hypothesis and try to break it. A `validator` agent re-runs the tests, reads the diff, and runs the app where behavior is the proof (`page-check` in a Sttark app repo, the built-in `run` skill elsewhere). Only its verdict comes back to the main thread, not its logs. For anything merging to main or hard to reverse, add independent review lenses — a fresh `validator` agent with no authorship bias catches what the builder structurally cannot. Sizing: solo check for trivial work, 3-5 lenses for main-line merges, more for audits (validation-and-evidence + workflow-patterns).

**6. Kick back or integrate.** Each unit lands in one of two states:
   - **Meets the bar** → integrate it. The final merge/synthesis step is always yours, never a subagent's.
   - **Misses the bar** → back to an implementer with the *specific* gap named (the gap from the validator's `VERDICT: FAIL` line and its per-criterion list: the failing assertion, the unread edge case, the missing evidence). Then the validator checks again; only its verdict comes back to the main thread. Re-verify the redo with the same rigor. If a unit fails twice, it's mis-scoped, not the model's fault: decompose it further rather than escalating the model or fixing it yourself (see orchestrator-delegation).

**7. Report with evidence.** Keep each open question, each action only the person can do and each piece of work in OPEN.md with `claude-open`, and print no table of asks. Add a question with `claude-open ask "<question>" --why "<1 or 2 sentences of background>" --rec "<your recommendation>"`, and name its ID in the message. Add an action with `claude-open todo "<text>" --why "<why it is needed, one short sentence>" --steps "<the exact command or steps>"` (write a command as `--steps '$ <command>'`, in single quotes so the shell does not change it, and use one `--steps` for each step) and a piece of work with `claude-open work "<text>" --status "<status>"`. Close an item with `claude-open close <ID> --answer "<what was done>"` and put the evidence there (test counts, commands run, what you observed). Close a work item when its work ends; parked work goes in the plan's backlog, not OPEN.md. Stop an agent that wrote nothing for 30 minutes with TaskStop, and say why. The person answers with a line that starts with the ID, for example `Q14: 30 days`. Give OPEN.md in one way, never both. If your session has the SendUserFile tool, send OPEN.md with it at the end of every turn. Print no link line then: the card is the pointer to OPEN.md. Your session has that tool only while the Claude app works with it by Remote Control. Run `claude-open link` to make the file: it names the file on stderr. If your session has no SendUserFile tool, end each message with the line that `claude-open link` prints. Never send OPEN.md as a file card then. Do not change the line: its link is the full path of OPEN.md. A file for the person that an agent wrote (a report, a page, a picture) is shown by you: the agent reports its full path, you run `claude-show <path>`, and you give the link it prints. The Claude app opens only a file in the session's folders, and `claude-show` makes a copy of any other file there. Give the shortest reply that fully answers, in ASD-STE100 Simplified Technical English, with no recap. "Done" without evidence is confident guessing. If something was skipped or a test failed, say so plainly.

## Parallel check

Keep a list of the independent items: the units that do not wait on the result of another unit. When your turn ends while only 1 or 2 agents run, a hook gives you one more step with a reminder: "You run N agents. If independent items wait in your plan, start an agent for each now. If not, say in one line why not."

When the reminder comes, start an agent for each item on your list that does not wait on another. If none can start, give the reason in one line, for example "item 2 needs the test result of item 1". The reminder comes once. It comes again only after all your agents end and then 2 new ones start.

## Day log and state

Only you, the orchestrator, write the day log (`claude-daylog`), never a subagent. Write it only at these checkpoints:

- A validator verdict comes back: `claude-daylog add --repo R --kind done` for PASS (with the evidence), `--kind kicked` for FAIL (with the gap and retry yes or no).
- The person settles a decision (a grilling round or a choice): `--kind decision`, with the reason.
- The person drops an item: `--kind dropped`, with the reason.
- The person says the day is done: `claude-daylog open --repo R --item "<item | kind | state: ...>"` for every unfinished item.

At each checkpoint, also overwrite the state file (`claude-daylog state-path --repo R`) with the Write tool: branch, worktrees, running agents, next command, current item, updated time. If an item started, finished or changed state, replace the Open list too. A hook gives the state file, today's open items, the open items of OPEN.md and the findings back at the start of every new chat in this repo (also after a compaction or a resume), so a new chat picks up where this one stopped. The Stop hook blocks the turn while a verdict has no day log entry.

No Asana writes during work (D15).

## Autonomy rails (these still bind)

Browser work: the browser guard gives each agent a Chrome window of its own named Claude (in a session that asks before commands, agents share the session's window and tab). Start only one browsing agent at a time and queue the others when one of these conditions is true: (a) the session is not in Bypass permissions, so all agents share one tab; (b) the agent uses the Claude in Chrome tools or `osascript`, not `claude-window`. In Bypass permissions, browsing agents that use `claude-window` can run at the same time. The main thread runs `claude-window done` before it hands browser work to an agent.

Orchestrating doesn't relax your safety rails. The Production guard is a switch in Kit Settings, and your working rules have a line that says which way it is set: "Production guard is on" or "Production guard is off". Read that line before you merge or push to main.

**Production guard is on.** Build, test, and open PRs autonomously, but **merge**, push to main or master, deploy and run a production migration only after the person types `approve merge`, `approve push-main`, `approve deploy` or `approve migrate` (each approval is good for one use in 10 minutes), and only after the verify gate passes. For a push to main and a merge, the guard's stop message names a request file. Start the `change-summary` agent with only the request file path in its brief, never your own description of the change. Show the person its bullets, then ask for the approval. The approval holds only for the head that the summary covers: after a new commit, the push needs a new request and a new summary.

**Production guard is off.** The orchestrator may pull, push and merge with no approval, once the verify gate passes. Merges stay serial in the orchestrating session. A deploy, a production migration and a pass 2 still need the person to type `approve deploy`, `approve migrate` or `approve pass2`. Claude Code's own limits still apply (auto mode, deny rules).

In both cases, agents never merge, and `ops` never merges a PR. **The secret scan runs on every push, with the guard on or off.** It reads the lines that the push adds and stops a push that sends a key, a token, a private key or a secret file such as `.env`. The message shows file:line with the value masked. For a false alarm, the person types `approve push`, and the same push goes through once. Anything prod-touching (prod migrations, secrets, deploys, payments) **always** stops for the user's explicit confirmation, regardless of confidence, with the guard on or off. Per-project scope locks and "ask first" rules beat this skill's autonomy. Can't ask? Skip the item and flag it.

## When NOT to orchestrate

Don't spin up the machine for its own sake. Go solo and inline for: conversation and judgment calls, a single question answerable from context, a genuinely trivial edit of at most 2 tool calls with a small result, or the synthesis step itself. A 30-agent workflow to fix a typo is waste — blast radius justifies the fan-out, not enthusiasm. The skill is a lens on how to work, not a mandate to maximize agent count.

## Sttark precedence

When this skill set and the Sttark working rules or the Sttark app rules disagree, Sttark's rules win. These Sttark decisions apply:

- **D4, agent type:** never a fork agent. Delegate only to `implementer`, `ops`, `researcher`, `validator`, `visual-check`, `specialist` or a named specialist agent (see Route), with a full brief.
- **D5, verification:** the `validator` agent checks delegated work. Only its verdict comes back to the main thread, not its logs.
- **D6/D22, threshold:** work of more than a few tool calls, or more than about 3 files of context, goes to a background subagent. Inline: at most 2 tool calls with a result under about 2k tokens (about 8,000 characters). The inline guard hook enforces this.
- **D7, planning:** two lines plus a step count, then start in the same turn. Giving the plan is not asking. Tests first where the repo has tests. In a Sttark app repo, `page-check` is the UI test.
- **D8, reporting:** keep each ask in OPEN.md with `claude-open`, and close it with the evidence as its answer. Print no table of asks. Give OPEN.md in one way: a file card (SendUserFile) when the session has that tool, else the `claude-open link` line. Give the shortest reply that fully answers. Write it in ASD-STE100 Simplified Technical English. Add no recap.
- **D20, when to grill:** in Frame, call `grilling` only when acceptance criteria are unclear or there is a real design fork. Clear items get the two-line plan, then start.
- **D21, grilling rounds:** a grilling round (numbered questions, each with a recommended answer that "yes" accepts) is a real question for the person, not a request for a go.

## Depth lives in the sibling skills

This file is the sequence. Each phase hands off — invoke the referenced skill and follow its body when you're in that phase; don't reconstruct its contents from memory:

| Phase | Skill |
|---|---|
| Delegate vs inline, model policy, agent files, verify-not-trust | orchestrator-delegation |
| Writing the actual subagent prompt (uplift templates) | delegate-prompts |
| Tests-first protocol, harness bootstrap, completion gate | tdd-protocol |
| Fan-out shape and sizing (pipeline/lenses/tournament/worktrees) | workflow-patterns |
| Evidence bar, validator pass, adversarial review, severity | validation-and-evidence |
| Where state lives, resume, working ledger | context-and-state |
| New/unfamiliar repo before any code | familiarize |
| Running the app to observe behavior as proof | page-check (Sttark app repo) or run (built-in) |
