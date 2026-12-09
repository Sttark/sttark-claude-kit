---
name: sttark-voice
description: Sttark rules for learning how a person talks from their own Fieldy recordings, so that drafts in their voice sound like them. Load before you build or update a person's my-voice file, when they say "learn my voice", "build my voice" or "update my voice", or ask Claude to write more like them.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Learn a person's voice

The result is one file on the person's own Mac, `~/.claude/skills/my-voice/SKILL.md`. It tells Claude how this person talks, and `sttark-message-drafts` loads it before each draft in their voice. The file has no Kit mark, so the Kit never changes or removes it. It stays on this Mac: do not commit it, publish it or send it anywhere.

Build it only when the person asks. Their own edits to drafts then keep it current (see `sttark-message-drafts`).

## Before you start

- Use only the person's own recordings, through their own Fieldy connector. Never read another person's recordings.
- Load the Fieldy tools with ToolSearch ("fieldy"). When they are not there, tell the person to connect Fieldy in claude.ai, Settings, Connectors, then start a new session, and stop.
- Find out who the person is and who they work with: their name, and their circle and role from Workrouter's `org_structure`. The agents need this to tell the person's lines from other people's.
- When `my-voice` already exists, this is an update. Read it first. Keep its "Learned from edits" part as it is: the person's edits win over anything a recording shows.
- Give the plan line before you start. Say that the read takes about 10 minutes and a large share of the usage limit.

## Who spoke

Fieldy labels a line `user` only when the person has a Voice ID: in the Fieldy app, Settings, Speaker Profiles, where they read one sentence aloud. Without it, every line says "Unknown", and the agents can only guess from context. Those guesses are good for long asks and decisions, and poor when two people in the room talk about the same work.

- Before you pick, read a few lines of a recent recording with `fieldy_list_transcripts`.
- When no line says `user`, tell the person to set up Voice ID, since only they can read the sentence. Then let them choose: build now from context, marked as a guess in the file, or wait for a day of labeled recordings.
- When lines say `user`, build from those lines only, and tell the agents so.

## Pick the recordings

1. With `fieldy_browse_conversations`, list the most recent work day that has recordings, or the day the person names.
2. Leave out clips under 2 minutes. Also leave out text that was read aloud or dictated in full, clean sentences: that is writing, not speech.
3. Keep the 3 to 6 longest conversations where the person talks with other people: meetings, one-on-ones, reviews, walks through the plant. Aim for 2 to 4 hours in total. When the day has less, add the work day before it.
4. Put them in 2 to 4 groups of about one hour each.

## Read them with agents

Start one agent per group, all in the same message. Give each one this brief, with the brackets filled in. Do not give the agents your own idea of how the person sounds: an agent that gets a theory sends it back confirmed.

> Goal: collect evidence of how [name] talks, so we can write instructions that make Claude's drafts sound like them. Read-only: do not share, edit or send anything.
>
> Who [name] is: [role, circle]. People around them: [names and roles from org_structure].
>
> Load the tool with ToolSearch "select:mcp__claude_ai_Fieldy__fieldy_get_conversation" and read the full transcript (every line, not the summary) of: [ids, with titles and lengths]. If a result is saved to a file, read the whole file in parts.
>
> Fieldy labels the account holder's lines `user` when it knows their voice. When lines say "Unknown", work out which are [name]'s from context: first person about their own work, being called by name, the one who decides or asks, the voice nearest the recorder. Mark each line H (high) or M (medium) confidence and leave out lines you cannot place. Speech-to-text errors are common; "Stark" is Sttark.
>
> Report: (1) per conversation, the setting, who else was there and [name]'s role in it; (2) 40 to 70 of [name]'s lines word for word, each with its conversation and confidence, covering openers, asks, pushback, decisions, reasons, praise and thanks, feedback, humor, frustration and wrap-ups, with at least 4 runs of 3 to 8 lines in a row; (3) observations, each backed by quotes from (2): recurring words and fillers, sentence length, how they ask, disagree, decide and explain why, how they give credit, certainty against hedging, humor, swearing, numbers and technical words, how they talk to different people, and what they avoid, with speech habits that should not carry into writing kept apart from habits that should; (4) how the other people in the room talk differently. Report what the transcripts show, including anything surprising; do not fit them to a theory.

When an agent is done, tell the person in one or two lines what it found.

## Write the file

Use the form in `references/voice-template.md`. Then:

- Put in only the person's own words. Never quote what someone else said in the room.
- Back each rule with something they said. Cut a rule that no line supports.
- Clean each quote: take out fillers and false starts, and keep their words.
- When the way they talk breaks a rule for writing (their profile instructions, or `sttark-message-drafts`, such as a blunt order said out loud), the written rule wins. Give the written form in the file.
- Say what the file has no evidence for, such as how they write to customers, suppliers or family.
- Keep it under about 1,500 words. Write it in plain English, not STE: it describes how the person talks.
- On an update, write it fresh from the new read, keep the "Learned from edits" part, and keep any rule from the old file that the new read does not go against.

## Show it

Give the file with `claude-link`, then in a few lines: what the file says about how they ask, decide and give credit, what it has no evidence for, and how many of their lines were marked "Unknown". When most were, tell them that voice ID in the Fieldy app would label their lines and make the next read better.
