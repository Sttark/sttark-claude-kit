---
name: sttark-waits
description: Sttark rules for waits on others. Load before you end a turn that waits on someone or something outside the session (a pull request someone else merges, a reply to a mail, a draft or a form, a check at a set time), after you send or draft a message that needs an answer, and when the person asks "let me know when they reply" or "has X replied?".
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Waits on others

- Before you end a turn that waits on someone or something outside the session (a pull request someone else merges, a reply to a mail or a form, a check at a set time), hand the wait to Sttark Claude Kit with `claude-wait`.
- Do the same when the person asks "let me know when they reply", "has X replied?" or the like about something no wait covers yet.
- Set the wait on the channel that the answer comes on.
- Set one wait for each answer that you need. The Kit's own reply watch is a safety net, not a wait, and it stops when the person archives a session with no open wait.
- Before your first wait in a session, run `claude-wait --help` for the forms and how to pick the deadline. `claude-wait` then gives the handoff line to end the turn with.
