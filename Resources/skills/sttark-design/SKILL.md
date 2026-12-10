---
name: sttark-design
description: Sttark rules for designing a feature before you build it. Load before you plan or spec a feature, that is anything that adds a job people do in an app (a new app, a section, a page, or a control that does something new), and before the first pull request for it. A fix to how something already works is not a feature.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Design before build

## The design note

- For each feature, before the first pull request, the lead writes a design note in the repo's docs. The lead decides it alone: no approval and no mockup review from the person.
- The note says:
  - who uses it, the jobs they come to do, how often, and where (for example, on a phone in the yard);
  - the pages, and what each page shows first; what is left out, and why;
  - how one or two well-known products do the same job, and what to take from them;
  - what a first-time user must understand in 5 seconds.
- Make the note as large as the feature: a paragraph for a control, a page for a new section.
- Start from the jobs, not from the controller, the data or the rules under the feature.

## Questions for the person

- Ask the person only for a choice that changes what the product does for people, not how it looks.

## After it is live

- When the feature is live with real data, run the UX review of the `sttark-ui-review` skill with the jobs from this note.
