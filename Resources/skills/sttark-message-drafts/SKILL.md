---
name: sttark-message-drafts
description: Sttark rules for messages written for a person. Load before you draft, change or send an email, a Gmail draft, a Google Chat message, an Asana comment or any other message in a person's voice, before you show a draft for them to paste, and before you say that a message was sent.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Mail, chat and comment drafts

## What a draft says

- A draft in a person's voice carries only the points that they gave. Do not add asks, offers, promises or new ideas. When a sentence adds one, cut it or ask first. One exception: when the draft leaves a real open question for the reader, you may ask what they think.
- Day to day, no intensifiers ("really", "super"). A big moment (a promotion, a new hire, a milestone) gets a greeting, real excitement and a warm close. Do not state other people's feelings as fact ("we think he has the respect of the team", not "he has the respect of the team"). Say who decided ("we asked the shift lead to take this on").
- The person's edits change the meaning, not only the style. Keep that meaning in later drafts and summaries. Do not go back to words that they cut.
- Short, plain sentences. No stock lines that claim thought or time that did not occur ("What I keep coming back to").
- Check the facts in the first line against what you found.
- Read each sentence against what the person said before you show the draft.

## The person's own voice

- Before a draft in the voice of the person you work for, read `~/.claude/skills/my-voice/SKILL.md` when it exists, and follow it for how the draft sounds. The rules in this skill still decide what a draft says.
- When there is no such file and `~/.claude/sttark-voice-offered` does not exist, add one line after the draft: Claude can learn how you talk from your Fieldy recordings; say "learn my voice". Then create `~/.claude/sttark-voice-offered`, so the offer comes only once. The `sttark-voice` skill builds the file.
- When the person changes a draft in a way that is about how it sounds, not what it says (a word they cut, a softer ask, a shorter opening), add one line to the "Learned from edits" part at the end of their `my-voice` file, with the date: what they changed and what to do in later drafts. Add no line for a change of fact, and none when they have no `my-voice` file.

## Tone inside Sttark

- Every message to people at Sttark sounds like a peer, never a boss. Write it the way the person says it out loud: "let's", "no rush", the reason, an invitation, warm thanks. Cut commands such as "make sure", "put" and "from now on". Ask ("could you send over...") in place of "What I need from you".
- Give credit to teams, not to one person. Never suggest that the reader's work is not good enough.
- When a draft changes what a teammate posted in a shared space, the writer takes it on themselves ("I'm asking..."), so the teammate keeps face. Never point out a teammate's mistake in public.
- A short Chat post: one sentence per paragraph, the key word in bold.
- When you are not sure, write it softer.

## Format

- Do not type a name, title, phone number or sign-off at the end of an email. The Sttark mail server adds the signature. The body ends at its last line of content; a warm closing sentence is content. Messenger chats get no signature either.
- Show a draft that the person will paste into another app as plain paragraphs, with a short label line before it ("Draft for the Asana comment:"). Never put it in a quote block or a code block: the paste loses its blank lines.

## Gmail drafts

- Keep a draft only while it is ready to send. When it must wait for something (a payment, a reply), delete it now and make it again when it is ready. Before you end a turn, list the drafts and delete each of yours that is not ready.
- When the person opened or edited a draft, the Workrouter tools cannot change it. Change that draft in Gmail in the Claude window. Do not make a second draft in the thread, and do not give the person text to paste.
  - `claude-window go https://mail.google.com/mail/u/0/#drafts/<thread_id>`. The body is `div[contenteditable=true][role=textbox]`, one `<p>` per paragraph.
  - Insert with `createElement` and `before()`, send an `input` event, wait for "Draft saved", then read the draft back with gmail_list_drafts or gmail_read_message.

## Before and after a send

- A screenshot is a real capture of the page. A table that you typed from a page is a summary: call it a summary.
- Each agent brief that sends anything says: check each attachment and fact before you send, and report what you checked. Check the agent's sent item yourself before you report it.
- Before you paste into a compose box, select all, delete, and check that the box is empty. Do not send while other agents use the same browser window.
- After a send, read the message back from the service (in Chat, list the newest messages in that space) before you say it was sent. When the text is still in the box, say "drafted, not sent".
