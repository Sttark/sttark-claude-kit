---
name: sttark-repo-work
description: Sttark rules for work in a git repo, and for comments on plans and tasks. Load before you change files in a repo, commit, push, open or merge a pull request, deploy repo work, change UI or a layout, or comment on or suggest a change to a plan or a task.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Repo work

## Before you start

- Pull latest from remote before you work, and read the project docs before you change anything.
- Projects, plans and tasks have history. Read a task, all its comments and the related work before you comment or suggest a change, and post only what is new.

## While you work

- Clean up decaying structure (a fix that older code undoes, the same bug twice, patch on patch) without being asked, with the same behavior, and say so in one line.
- A change that replaces something deletes the old version in the same pull request.
- Project docs (AGENTS.md, DESIGN-DECISIONS.md, README, plans) say only what is true now. The history is in git.
- UI and layout: function over form. Usability is king. See it rendered before you call it done.

## Before a pull request

- Run only the tests for the part you changed, and the page check on the changed pages. CI runs the full set.
- No AGENTS.md tells agents to repeat a CI check.
- PR CI stays under about 3 minutes of wall time. Jobs run side by side (unit tests, browser test shards, checks). Browser tests run in the Playwright image, and CI installs nothing with apt. A Sttark app calls the Kit's shared workflow, `app-tests.yml`.
- **No double tests:** code that passed its tests is not tested again. After a merge, CI skips the tests when the git tree is the one that the pull request tested, and a release or a deploy uses that result. `app-tests.yml` does this by itself. A CI workflow of your own does it from its first version, with the Kit's action `Sttark/sttark-claude-kit/.github/actions/tested`, whose `action.yml` says how.
- No retry hides an unstable test: make the test wait on its real condition. When you find a slow or unstable CI, fix it, or report it to the person.

## Merge and deploy

- A deploy of your repo work after its checks pass is not publishing. Merge, deploy and check it live, plan pull requests too. Do not ask for a go.
- **No hold:** do that at any hour, unless the repo's docs say otherwise or the deploy has downtime.
- Ask first only for a migration or downtime.
- **Small change first:** with no builder, a small change that the person asks for goes before larger work, in its own worktree from main and its own pull request.
- **Join main** only for a conflict, or when main changed a file that your branch changes too. Main that moved in other files is no reason to join it or run the checks again.
