---
name: sttark-waits
description: Sttark rules for waits on others. Load before you end a turn that waits on someone or something outside the session (a pull request someone else merges, a reply to a mail, a draft or a form, a check at a set time), after you send or draft a message that needs an answer, when the person asks "let me know when they reply" or "has X replied?", and when the person drops an ask until a set time ("until Saturday", "after the build").
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Waits on others

- Before you end a turn that waits on someone or something outside the session (a pull request someone else merges, a reply to a mail or a form, a check at a set time), hand the wait to Sttark Claude Kit with `claude-wait`.
- Do the same when the person asks "let me know when they reply", "has X replied?" or the like about something no wait covers yet.
- Set the wait on the channel that the answer comes on.
- Set one wait for each answer that you need. The Kit's own reply watch is a safety net, not a wait, and it stops when the person archives a session with no open wait.
- When the person drops an ask for now and says when to return to it ("until Saturday", "after the build"), set `claude-wait at <that time> --what "<the ask>" --why "<what to do then>"` in the same turn. Show the ask as dropped until that time.
- Before your first wait in a session, run `claude-wait --help` for the forms and how to pick the deadline. `claude-wait` then gives the handoff line to end the turn with.
