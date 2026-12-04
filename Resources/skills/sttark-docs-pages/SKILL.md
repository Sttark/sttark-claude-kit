---
name: sttark-docs-pages
description: Sttark rules for docs.sttark.com pages, manuals, handbooks and proposals. Load before you write, change, propose or publish a page or chapter on docs.sttark.com, before you put a large page body there, and when a task points to an old Google Doc.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# docs.sttark.com pages

## Where documents live

- Sttark documents live on docs.sttark.com. Sttark does not use Google Docs now. Do not update an old Google Doc or ask its owner about it, unless the person names that document.

## What a page says

- Write for a stranger a year from now who never saw this chat. Cut status that soon goes out of date ("pending", "asked on", "was dropped"), to-do lists for work in progress, and references to decisions in the chat. State the design, the decisions and the reasons as lasting facts.
- Fixed text (footers, notes, captions, labels) states the rule, never the current names, dates or lists: no rosters, no lists of machines or projects, no year written in. Compute such values from data or link to the source (the org chart, the strategy page).
- A manual says what exists now ("open floor, no equipment"; "one 7.5-ton R-410A unit"). Do not write what changed or who had it before ("offices removed", "the former tenant's unit"). History goes in a strategy plan, and only when it drives a decision.
- Do not write about permits, inspections or inspectors. Do not list what a code or a use group causes (sprinklers, thresholds). State Sttark's classification and its own rules. Cite a code section only as the source of a rule. Write a rule that came from an inspection finding as a plain rule, with no story of where it came from.
- Do not name a thing that a reader has no context for. When a box does not belong, remove it.

## Large page bodies

- For a large body (many KB, html widgets), build the markdown in a file. Then send the file from the signed-in Claude window: `claude-window js` with a synchronous XHR to `/api/create-md` (type, title, circle id, markdown, subtitle, slug) or `/api/edit-md` (the path and `edits`, a list of `{oldStr, newStr, replaceAll}`). Get circle ids from `/api/circles`.
- Do not type a large text again into a tool argument: it can change without a sign.
- Then check the live page and its PDF (`/pdf/<address>`).

## New documents

- After a proposal that makes a new document is approved, open the address that you gave it before you say it is live.
- A new document can publish at a wrong address (such as `.../manual/manual`). To fix it, change the title to a different one and then back (docs_update_metadata). Saving the same title does nothing. The old address keeps working.
