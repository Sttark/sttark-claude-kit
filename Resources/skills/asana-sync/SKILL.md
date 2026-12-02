---
name: asana-sync
description: Turn an OnShape Time Tracker day file (otr-asana-<day>.json, kind otr-asana-payload, v 3) or a kit day log into Asana comments, logged time and new tasks. Proposed first, written only after the person approves. Use when the person gives you an otr-asana-*.json file, or asks to update Asana or sync a day to Asana. Replaces the org skill onshape-asana-update. Run it only through the asana-update-specialist agent; in the main thread it gives the plan only.
---

# Asana sync

**Run this skill only through the `asana-update-specialist` agent.** The production guard covers that agent, not the main thread. If you are in the main thread, do steps 0 to 6 and give the plan only. Write nothing until the person types the exact words `approve pass2`.

The OnShape Time Tracker extension records where CAD time went. It never contacts Asana. Its **Ready to update Asana** button saves one day as `otr-asana-<day>.json` (`kind: "otr-asana-payload"`, `v: 3`).

This skill has two inputs:

- **OnShape file.** The person gives you an `otr-asana-<day>.json` file. Follow steps 0 to 9.
- **Day log.** The person asks to sync a day and gives no OnShape file. Follow "Day log input" at the end. The same two-pass rules apply.

Work is billed to the **document it was done in**:

- If the tab is used in that document's Main, the time goes to the lowest folder or subassembly in Main's instance list.
- Otherwise it goes to the innermost assembly in that document that uses the tab, or to the tab itself.

Documents are grouped under **umbrellas**. A document is its own umbrella unless the person put it under another one, for example a "Nip Rollers" document under 67. An umbrella is what an Asana task is linked to. This skill reads the file, proposes Asana comments, time entries and new tasks, and writes them **only after the person approves**.

Asana is reached only through the Sttark Workrouter tools. OnShape is never contacted from here. Everything about OnShape is already in the payload.

## Two records, kept apart

- **Day log flag.** `asana-synced: yes` in the kit day log means the Claude Code work of that day is in Asana. Only this skill sets it, and only for one day at a time (step 9).
- **OnShape days.** They keep the tracker's own record: `payload.previousRuns` and the `otr-asana-run` file (steps 2 and 8). The day log flag says nothing about OnShape time. Do not use one record to decide the other.

## Safety rules (always)

1. **Read-only until approval.** Steps 0 to 6 use only `asana_whoami`, `asana_search_tasks`, `asana_get_task`, `asana_get_task_stories` and `asana_get_time_entries`.
2. **Writes happen only in step 7 (and the day log flag in step 9)**, and only after the user replies with an explicit approval of the plan shown in step 6, such as "approve", "post it" or "go". Corrections are not approval: show the revised plan and ask again.
3. The only write tools are `asana_add_comment`, `asana_log_time`, and `asana_create_task` for a new subtask or a new top-level task the person approved in the plan (step 5, items 6 and 7). Never update, move, complete, reassign or delete a task, and never delete a comment. The one other write is the day log flag (step 9), after the Asana writes of that day succeed.
4. **Dry runs.** If the user says "dry run", "test" or "don't post", do steps 0 to 6, show what step 7 would do (including any subtasks and top-level tasks it would create), and stop. Do not set the day log flag.
5. **Never log** unattributed, ambiguous or `mainPending` time (`payload.rules.neverLog`). Those appear in the plan for information only. Main's leftover time (looking around, waiting on Onshape) is already included in the buckets' figures; there is nothing to add.
6. **Log `loggedSec`.** Pass `entered_on` = `payload.day`, the day the work happened, never today by default.
7. **Never log the same day twice.** See step 2.
8. **Describe changes, don't claim them.** The Onshape account is shared. Write "Die Station Door: 2 features added", never "I added …".

## 0. Scope: one day, and the other days for information

- **Default scope is only the day in the given file** (`payload.day`). Work on other days only when the person asks.
- Also list the other days whose kit day log still says `asana-synced: no`, for information only. Day logs are `~/Library/Application Support/SttarkClaudeKit/daylog/YYYY-MM-DD.md`. List the folder, use only the files that end in `.md` (the folder also holds `*.md.lock` files), read the second line of each (`asana-synced: yes`, `no`, or a list of the synced repos), and skip `payload.day`. A day with Done work in a repo that is not in the list is not fully synced. Show the days in one line, for example "Claude Code work not yet synced: 2026-11-06, 2026-11-09". Do not propose or write anything for them. If the folder is missing or all days are synced, say nothing.
- This list is about Claude Code work only. See "Two records, kept apart".

## 1. Load and check the payload

- Read the attached file, or parse the pasted JSON. Check `kind === "otr-asana-payload"` and `v === 3`. If either is wrong, stop and say so. A `v: 1` or `v: 2` file comes from an older extension. Ask the user to reload it and export again.
- Show `payload.warnings` first, word for word. The most common is time still pending in Main: offer to wait for a fresh export or continue without it.
- `payload.guide[]`: Asana tasks or subtasks the user pointed at for this day, as a guide (`source`: `you` added it, `kept` a recommendation they kept, `recommended` from earlier days' work in the same `documents`, not removed, `main` a high-level task the user marked as main). `main: true` marks a main task. See step 3.
- Totals are in `payload.totals`. Each umbrella in `payload.umbrellas[]` has:
  - `did`, `name`, and `machineCode` (null when the umbrella's name has none)
  - `tasks[]`: the Asana task(s) the user linked to this umbrella; may be a main task or a subtask
  - `documents[]`: the documents worked in under it. Each has `did`, `documentName`, `isUmbrella`, and these fields:
    - `buckets[]`, each with:
      - `id`, `name`, `path`, and `kind`: `folder` or `subassembly` in Main's structure (`inMainStructure: true`), `assembly` or `tab` from the document's own tabs, or `category`: **Assembly cleanup** (`k:cleanup`: mates, drags, patterns, swapped or deleted instances, restructures, folder renames on parts that didn't change that day) or **Materials & properties** (`k:props`: materials, appearances, finishes, part numbers, names, the BOM, on parts that didn't change that day)
      - `loggedSec`, `loggedMin`: the time to log. It already includes the bucket's share of Main's leftover time.
      - `onShapeBusy`: the part of that time spent waiting on Onshape (`loggedSec`, `loggedMin`), included in it and logged with it
      - `inferred` and `inMain`
      - `pin`: the subtask chosen for this folder, or null
      - `elements[]`: the tabs worked in
      - `changes[]`: Onshape's history lines for the user's own edits in those tabs (feature names only). A mate edit in Main also has `mates[]`: `{action: added|changed|removed, type: "fastened"|"revolute"|…, part, onto}`, where `part` is what was moved and `onto` the part it was mated to (the parent; the folder billed). Each side is `{part: readable name or null, in: its folder or subassembly}`. In a `category` bucket, each change also has `folder`: where the part it touched sits in Main.
      - `featureChanges[]`: per part studio, what its features actually look like after the day's visits vs before: `added` (with key `settings`, e.g. a hole's size and number of locations), `edited` (`changed`: setting → [from, to]), `removed`, `suppressed`, `unsuppressed`. Prefer this over `changes` when writing comments.
      - `possiblyMixed[]` and `possiblyMixedCount`
    - `learnedPins[]`, `unattributed[]` (including any Main time in a document where nothing else was billed), `ambiguous[]`, `mainPending`, `changesOutsideYourTime[]`, `otherSessionEdits[]` (edits another session on the same Onshape account made while the user worked; not the user's)

## 2. Reconcile earlier passes (plan Component G), then guard against double logging

- `asana_whoami` → the user's gid and name.
- **If `payload.previousRuns` has a run for `payload.day`:** this day was already posted. For each task in that run's `posted[]`, call `asana_get_time_entries` and list the user's entries dated `payload.day`. Show them, and say that logging again would double count. Continue only if the user explicitly asks for additional entries, and then propose only the difference.
- **For the most recent earlier run**, if any, check what was approved actually landed:
  - each `posted[].commentId` appears in `asana_get_task_stories(taskGid, limit 20)`
  - each `posted[]` time entry exists in `asana_get_time_entries` with the same minutes and date

  Don't report anything here unless something didn't land; then put it in *Needs you* in one line. Don't fix anything here.

## 3. Find each umbrella's tasks

Only the **main task** ever needs to be assigned to the user. Subtasks are found under it whoever they are assigned to, usually nobody.

- **If `umbrella.tasks` is non-empty:** use those. They are what the user linked. A linked task may itself be a subtask.
- **Otherwise, if `umbrella.machineCode` is set:**
  1. Search `asana_search_tasks(assignee_gid = me, completed = false, max_results = 100)`. Don't pass `modified_since`, because it hides parents whose subtasks were worked. Don't text-search for the machine code: it lives only in a custom field.
  2. Keep tasks whose `custom_fields.Machines` starts with the full machine code followed by a space or the end of the string, e.g. `^67-GV1-N-LBL-SRC(\s|$)`. The anchoring stops `6-…` matching `67-…`.
- **Otherwise (no machine code, e.g. "Nip Rollers"):** search `asana_search_tasks(assignee_gid = me, completed = false, query = <umbrella name>, max_results = 50)`. Keep tasks whose name contains the umbrella name, or the umbrella name contains theirs, case-insensitive.
- **Main tasks (`guide` entries with `main: true`):** high-level tasks such as a machine's CAD punchlist. For an umbrella with no linked `tasks`, a main task that matches it (its `Machines` field starts with the umbrella's machine code, or its name contains the umbrella's name) is that umbrella's main task: walk it like a linked task.
- **The day's guide (`payload.guide`)**, in addition to the above: these tasks are relevant to the day's work in some way, but aren't tied to a folder. Walk each one and its subtasks too (step 4), and treat the whole set as candidates for every document worked that day. Prefer `you` and `kept` over `recommended`. If a `you` or `kept` guide task got no time, say so in *Needs you*, in a few words.
- In either case: one hit, use it and say so in the plan. Several, list them and ask which. None, say the umbrella produced time but matched no task, and ask for the link. Suggest pasting it into the extension's *Documents* table so next time it's automatic. Never guess.

## 4. Walk every subtask

- For each umbrella's task from step 3, call `asana_get_task`. Recurse into every subtask row that has `num_subtasks`, at **every** depth. On Atlas, `Atlas CAD Punchlist → Design Work → Add controls components → Components` is four levels.
- Build a flat list of `{gid, name, path, completed}`, where `path` is the names from the root, joined with " › ".
- Keep completed subtasks: they can still match. Mark them, and prefer open ones.

## 5. Choose a target task for each bucket, in this order

Work through every document under the umbrella. Its buckets are matched against the umbrella's subtask tree.

1. **`bucket.pin`.** The user set it (`source: "you"`) or confirmed it in an earlier pass (`"confirmed"`). Use it even if it isn't under the umbrella's task. If it isn't in the walked tree, check it with `asana_get_task`.
2. **A `document.learnedPins` entry** with the same `bucket` id. These are keyed by document and bucket id, so a renamed folder keeps its pin.
3. **Category buckets** (`kind: "category"`) match by meaning, not by folder: Assembly cleanup → a subtask about cleanup, mates, assembly or organizing Main ("Fix mates", "Assembly cleanup", "Clean up Main"); Materials & properties → one about materials, appearances, finishes, part numbers or the BOM. One clear candidate: take it. Several: list them as a choice. None: skip step 4 and continue with step 5.
4. **Name match.** Compare against subtask names in the umbrella's tree and the guide's trees, case-insensitive, as a substring in either direction:
   - the bucket's `name`
   - each segment of its `path`
   - for a document that isn't the umbrella, also the document's name, e.g. a "Nip Rollers" document ↔ a "Nip Rollers" subtask under 67

   Examples: `Controls` ↔ `Add controls components`; `Die Station Door` ↔ `Fix Die Station Door`.
   - If exactly one candidate is open, take it, and note the completed ones it beat.
   - If no candidate is open and exactly one is completed, take it, marked completed.
   - If two or more remain at the same level (several open, or several completed and no open), don't pick: list them as a choice in the plan. On Atlas, `Die Station Door` matches both `Fix Die Station Door` and `die station door stop`, both completed.
5. **A linked leaf task.** If the user linked the umbrella to a task with no subtasks, that task is the default target for buckets that matched nothing above. Mark these "default". Likewise, if exactly one `you`/`kept` guide task has no subtasks, it is the default for what's still unmatched; mark these "guide".
6. **Propose a new subtask.** If the bucket still has no target, but its time is properly allocated, and a main task exists, propose creating a subtask for it somewhere inside the umbrella's main task:
   - **Properly allocated** means both: the bucket is a folder, subassembly or assembly (`kind` is not `tab`), and it has at least 1 logged minute (`loggedSec` ≥ 60). Inferred time doesn't block it; if most of it is inferred, say "(mostly inferred)" next to the proposal.
   - **Main task:** the umbrella's linked task from `umbrella.tasks`, else the `main` guide task that matches it (step 3). If several qualify, ask which. If none does, ask the person which task it should go under. Offer a new top-level task (item 7) as a second option in the same pass 1 question. Propose one only when the person says no main task fits. A subtask always has a parent.
   - **Parent: anywhere in that main task's tree** (step 4), never outside it. Pick the open task where it fits best, by how the tree is already organised:
     - If an open subtask groups similar work (its children are other folders, machine sections or the same kind of job, or its name is a category the bucket falls in, e.g. "Design Work" or "Machine Covers"), put it there, at the depth its siblings sit.
     - Look at the bucket's `path` and the document's name: if a subtask matches a parent folder (bucket `Doors/Left Door` → subtask "Doors"), go under that one.
     - Use the main task itself only when no subtask is a better home.
     - Never put it under a completed task.
     - If two places fit about equally, show the best one and name the other in *Needs you*.
     - Show the full path in the plan, e.g. `NEW Atlas CAD Punchlist › Design Work › Doors`.
   - **Name:** the bucket's `name`, e.g. "Doors" or "Assembly cleanup". For a document under another umbrella, prefix the document's name: "Nip Rollers – Drive Side".
   - **Description:** `Created from Onshape time: <documentName> › <path>`.
   - **Assignee:** none. Don't set a due date or projects.
   - If several buckets would get the same new name under the same parent, propose one subtask for all of them.
   - The user may move it anywhere in the plan; a parent outside the main task needs their explicit say-so.
7. **Propose a new top-level task.** Only when no main task fits. That means: the person said no main task fits. Do not propose it before you asked (item 6). Rules:
   - Pass 1 names the **project** and the **section** the task goes in. Ask the person if you cannot tell. Never guess a project.
   - **Name:** the bucket's `name`, with the document's name in front when it is not the umbrella (`"Nip Rollers – Drive Side"`). **Description:** `Created from Onshape time: <documentName> › <path>`. For day log work: `Created from Claude Code work: <repo> · <day>`.
   - **Assignee:** the person (the gid from `asana_whoami`). No due date.
   - It needs approval in pass 1 like every other write. Show it as `NEW TOP-LEVEL <project> › <section> › <name>`.
   - Several buckets with the same new name go to one task.
   - Check the `asana_create_task` tool schema at run time. If it lacks the project parameter or the section parameter (either one), only propose the task with the project and section named, and do not create it. Tell the person that Claude cannot place it. They create it or place it by hand. Then ask where the comment and time go.
8. **Otherwise the bucket is unmatched.** Show its minutes and ask where it goes.

If more than half of an entry's minutes are `inferred`, add "(mostly inferred)" after its minutes so the user can move them.

## 6. Propose: show the plan, briefly, and write nothing

**Keep the whole reply short**, one screen at most. No preamble, no restating the file, no explaining the rules. Show `payload.warnings` only if they change what the user would approve, in one line each.

Use exactly this shape:

```
**Asana plan · <Fri Oct 16>** · nothing posted yet

1. **<Task path>** · <N>m
   > <the comment, exactly as it will be posted>
2. **NEW <Main task> › … › <Parent> › <proposed name>** · <N>m (mostly inferred)
   > <comment>
3. **NEW TOP-LEVEL <Project> › <Section> › <proposed name>** · <N>m, assigned to you
   > <comment>

Not logged: <9m unattributed · 3m ambiguous · …>
Needs you: <only if anything: unmatched folders with their best candidates, ambiguous tabs, a choice between tasks, a reconciliation mismatch>

Reply with corrections, or **approve**.
```

- **Task path:** shortest path that identifies it (`Atlas › Light Curtain`), linked as `https://app.asana.com/0/0/<gid>`. Add "(completed)" for completed tasks.
- **Minutes:** the sum of the buckets' `loggedSec` going there, divided by 60 and rounded once. Under 1 minute: don't list it; add it to "Not logged" as "under a minute".
- **Several buckets to one task:** one entry, one comment.
- **Not logged** is a single line. Omit any part that is 0; omit the line entirely if all are 0.
- **Needs you:** omit entirely if nothing needs the user.

**The comment** is two lines:

```
Onshape · <Mon Oct 16> · <folder names> · <N>m, including <W>m waiting on Onshape
<one or two plain sentences saying what was done>
```

Write it the way an engineer would tell a colleague what they did. Rules:

- **High level, not dimensions.** Say what kind of change it was, never sizes, thread specs, depths or counts of settings. Infer the intent from `featureChanges` and `changes`:
  - holes added, moved or resized → "added mounting holes", "moved the mounting holes", "resized the mounting holes"
  - sketches, extrudes, revolves, fillets, chamfers, shells edited → "changed the part's geometry" (or "reshaped the bracket", "lengthened the plate" when it's clear)
  - new part studio features building a new body → "modelled a new bracket"
  - patterns or mirrors → "patterned the mounting holes" or "mirrored the bracket"
  - features removed or suppressed → "removed the old cutout"
- **No part numbers or default names.** Never write ids like `P11456`, `Part 3`, `Part Studio 73`, `Assembly 2`, vendor numbers, feature names (`Extrude 12`, `Fastened 203`) or file names. The task already says what the work is for. Use a plain description ("the bracket", "two parts", "the light bar") or the folder name.
- **Mates** from `changes[].mates`: "Fastened <part> to <onto>". Use `part`/`onto` names when given, else the folder (`in`), else "a part": "Fastened two parts in Doors to the light bar", "Re-mated the hinge to the door frame". Several alike: "Fastened four parts to the light bar".
- **Main work** in plain words: "Placed four brackets in Main and fastened them to the frame." BOM edits: "Set part numbers, materials and finishes for the machine-cover panels."
- **Category buckets:** say what kind of tidying it was and where, from `changes[].folder` and `mates`: "Re-mated and cleaned up mates across Doors, Controls and Frame; reorganized Main's folders." or "Assigned materials and finishes, and set part numbers, for the Doors and Leg parts."
- **Shared account:** describe changes, never claim them ("Added…", not "I added…"). Never use `otherSessionEdits`, `possiblyMixed` or `changesOutsideYourTime` in comments, and never mention that others edited the document.
- **No changes recorded:** "Reviewed and laid out <folder>; no model changes recorded."
- **Waiting on Onshape:** always say how much of the time it was, on the first line: "2h 05m, including 18m waiting on Onshape" (from `onShapeBusy.loggedSec` summed over the entry's buckets; under a minute: "including under a minute waiting on Onshape"). The minutes logged are still the full logged total.
- Keep each comment under about 200 characters.

## 7. Write, only after explicit approval

For each approved target, in order:

0. **New subtask:** call `asana_create_task(name, parent = <chosen parent gid>, notes = <description>)`, with no assignee, due date or projects. Use the returned gid for the steps below. Create each approved new subtask once, even if several buckets go to it.
   **New top-level task:** call `asana_create_task` with the name, the notes, the approved project and section (only if the tool schema has those parameters) and the person's gid as assignee. No parent. If the schema lacks the project parameter or the section parameter (either one), do not create it. Tell the person, and write nothing for that task.
1. Call `asana_get_time_entries(gid)`. If the user already has an entry on `payload.day` with the same minutes, skip logging it and say so. This guards against a double post after an interruption.
2. Call `asana_add_comment(task_gid, text)` with exactly the approved text.
3. If minutes ≥ 1, call `asana_log_time(task_gid, minutes, entered_on = payload.day)`. Pass `project_gid` only if the tool asks for it.
4. If any call fails, stop. Report what landed and what did not. Do not retry without asking. Do not set the day log flag.

Finish with one line, e.g. "Posted 4 comments and logged 1h 12m." List anything that failed.

## 8. Hand the record back to the extension

Put this JSON in your report, as one code block, named `otr-asana-run-<day>.json`. You have no Write tool (the asana-update-specialist has none): the orchestrator writes the file. With one line: "Paste this into *Import an Asana pass record* in the report." That stores the confirmed folder → subtask pairings, so next time they match automatically, and it lets the next pass check that today's entries landed.

```json
{
  "kind": "otr-asana-run", "v": 1, "runId": "<day>-<ISO time>", "day": "<payload.day>", "postedAt": "<ISO time>",
  "pairings": [
    { "did": "<document.did>", "documentName": "67-GV1-N-LBL-SRC (Atlas)", "bucket": "f:<folderId>", "bucketName": "Die Station Door",
      "taskUrl": "https://app.asana.com/0/0/<gid>", "taskName": "Fix Die Station Door", "confirmedBy": "<user name>", "confirmedAt": "<ISO time>" }
  ],
  "tasks": { "<umbrella.did>": ["https://app.asana.com/0/0/<main task gid>"] },
  "posted": [ { "taskGid": "<gid>", "taskName": "…", "commentId": "<id>", "minutes": 42, "enteredOn": "<payload.day>" } ]
}
```

- `pairings`: every bucket whose target was approved, including name matches the user accepted, new subtasks you created and new top-level tasks you created (with the new task's URL and name), so next time they match directly. Use the document `did` and bucket `id` exactly as given in the payload.
- `tasks`: the main task(s) used per umbrella, keyed by the umbrella's `did`, so the extension learns them if they weren't linked. A new top-level task is its own main task: add it under its umbrella's `did` too.
- If you can write files (main thread), write `otr-asana-run-<day>.json` yourself instead of putting it inline.
- In a dry run, emit the record with `"posted": []` and say it is for testing the import only.

## 9. Day log flag

Only for a Claude Code day log sync (see below), never for an OnShape file. After every approved write for that day succeeded, set the flag for that day and those repos only:

`claude-daylog synced YYYY-MM-DD --repo <repo>` (one `--repo` for each repo you synced; leave out `--repo` only if every repo with Done work was synced)

If you have no Bash tool (the asana-update-specialist has none), do not set it. Put the exact command in your report, so the caller runs it. If any write failed, was skipped or was a dry run, do not set the flag. An OnShape file sync never sets it. New Done work in a repo later takes only that repo out of the flag, so that repo shows again as not synced and the other repos stay synced.

## Day log input

Use this when the person asks to sync a day and gives no OnShape file.

1. **Scope.** The day the person names. The default is the day of the request. Other days only when asked. List the other unsynced days for information, as in step 0.
2. **Read** `~/Library/Application Support/SttarkClaudeKit/daylog/YYYY-MM-DD.md`. If it is missing, say so and stop. The line `asana-synced:` says `yes` (every repo synced), `no`, or the repos already synced, such as `alpha, beta`. If it says `yes`, say the day is already synced and stop, unless the person asks for more. Otherwise sync only the repos with Done lines that are not in the list.
3. **Map the work.** Each `## <repo>` section is one repo. Its **Done** lines are the work to report (`HH:MM | item | kind | PASS | evidence | pr: <url> | asana: <task or none>`). Use **Decisions** only for context. Do not report Kicked back, Dropped or Open lines as done work.
4. **Find the task.** Use the `asana:` field when it has a task URL or gid. Today nothing fills it, so usually it says `none`. Then search with `asana_search_tasks` (same rules as step 3: assignee is the person, not completed) using the repo name and the item words. One clear task: use it. Several or none: list them and ask. **The day log holds no time and usually no task link, so it often cannot map work to a task.** When that is so, say it plainly, write the comment anyway, and ask the person to point at the task. Never guess. If the person says no task fits, propose a top-level task by step 5, item 7.
5. **Propose, per repo, one comment per task.** Use the plan shape of step 6. A repo with several Done lines gets one comment that sums them up. Comment first line: `Claude Code · <Mon Nov 9> · <repo>`. Second line: one or two plain sentences on what was done, in the style of the step 6 rules (high level, no ids, describe changes, do not claim them). Add the PR link when there is one. **Log no time.** The day log holds none. Ask the person for minutes if they want time logged.
6. **Pass 2** after explicit approval, with the step 7 rules for comments (and new tasks): `asana_get_task_stories` first, to skip a comment that is already there. Then set the flag by step 9.
7. There is no `otr-asana-run` record for a day log sync (step 8 is for OnShape files only).
