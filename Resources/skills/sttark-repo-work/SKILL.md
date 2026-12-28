---
name: sttark-repo-work
description: Sttark rules for work in a git repo, and for comments on plans and tasks. Load before you change files in a repo, commit, push, open or merge a pull request, deploy repo work, change UI or a layout, or comment on or suggest a change to a plan or a task.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Repo work

## Before you start

- Pull latest from remote before you work, and read the project docs.
- Read a task, all its comments and the related work before you comment or suggest a change, and post only what is new.

## While you work

- Clean up decaying structure (a fix that older code undoes, the same bug twice, patch on patch) without being asked, with the same behavior, and say so in one line.
- A change that replaces something deletes the old version in the same pull request.
- Project docs (AGENTS.md, DESIGN-DECISIONS.md, README, plans) say only what is true now. The history is in git.
- UI and layout: function over form. Usability is king. See it rendered before you call it done.

## Before a pull request

- Run only the tests for the part you changed, and the page check on the changed pages. CI runs the full set.
- No AGENTS.md tells agents to repeat a CI check.
- PR CI stays under about 3 minutes: jobs side by side (unit tests, browser shards, checks), browser tests in the Playwright image, nothing installed with apt. A Sttark app calls the Kit's `app-tests.yml`.
- **No double tests:** a git tree that passed its tests is not tested again, not after the merge nor in a release or deploy. `app-tests.yml` does this. Other new CI has it from its first version (action `Sttark/sttark-claude-kit/.github/actions/tested`).
- No retry hides an unstable test: make the test wait on its real condition. Fix a slow or unstable CI that you find, or report it.

## Merge and deploy

- A deploy of your repo work after its checks pass is not publishing. Merge, deploy and check it live, plan pull requests too. Do not ask for a go.
- **No hold:** do that at any hour, unless the repo's docs say otherwise. Ask first only for a migration or downtime.
- **Small change first:** with no builder, a small change the person asks for goes before larger work, in its own worktree and pull request from main.
- **Join main** only for a conflict, or when main changed a file that your branch changes too. Else do not join it or run the checks again.
