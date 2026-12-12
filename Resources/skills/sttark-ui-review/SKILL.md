---
name: sttark-ui-review
description: Sttark rules for checking a web app's pages and usability. Load before you run or brief a usability review, a UX review of a live feature, a UI check or a sweep of a Sttark web app's pages, and before you say that UI work on such an app is done.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# UI usability reviews

## First: the jobs, with real data

- When a feature is live with real data, start a new agent with no code and no guide. Give it only the jobs from the feature's design note (the `sttark-design` skill) and the live address.
- It does each job as each kind of person, at desktop and at phone width, and reports: what a first-time user understands, what is confusing, what is missing, how many taps each job takes, and a better structure where one is necessary.
- The lead decides and sends the fixes to the builder. Ask the person only for a choice that changes what the product does for people, not how it looks.

## Then: every rule of the guide

- Read each Apps chapter of the Sttark Brand and App Guidelines yourself. When an agent says a guide page is empty, open it yourself.
- Check every rule of each Apps chapter that applies, on every page, not only the Checks chapter's "Before you ship" list: pass or fail, with the evidence. Name each rule that you cannot test.
- The lead spot-checks pages that the reviewer passed, not only the pages that failed.
- When a review finds a guide rule that a script can test (for example, the width of prose, or a window that scrolls behind a card), add it to the page check, so that later reviews spend their effort on judgment.

## Compare the sections

- Compare each section with the other sections of the app: the top bar, the tabs, buttons and links, lists, empty states. The same job gets the same pattern in each section (for example, tabs between sub-pages, never text links).

## The live site, signed in

- Walk every page and control of the live site in the Claude window, signed in, with real data, at desktop and at phone width.
- Look at real names and real states: a filter against its list, names that only a machine knows, Back, pages with no data, the password manager's icons in fields.
- Judge each page as the person who uses it for the job, not as its builder.
- Checks on made-up data do not show that the app is done. Never report "nothing left" from those alone.

## Before you report

- Look at the live pages yourself and spot-check each agent's findings before you report the review done.
- In review rounds, start a new review agent for each round. Give it the brief, the pages and the checklist, not your conclusions. Do not resume an earlier reviewer.
