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

## How Sttark sounds

People at Sttark talk about the same way, and it is not how AI writes by default. Write a draft the way they talk at work, without the fillers. Inside Sttark, all of this holds as it is. Outside Sttark, the next part adds to it.

- **Topic first.** No greeting, no warm-up, no "hope you're well". Write as if the talk is already under way. A big moment is the one exception (above).
- **A plain ask.** A name and a question ("Can you check the nip on Press 4?"), or "Let's". Almost never "please", and never "would you mind" or "when you get a chance". The reason comes after the ask, with "because". Leave the how to the reader ("however you want to do it"). A peer, never a boss: no "make sure", "from now on", "I need you to" or "what I need from you".
- **Reasons are facts:** a cost, a time, something that went wrong before, the operator's job, or how the machine works ("because short ribbons snap back when they break"). Numbers with units, rough when they are rough ("about 20 meters a minute", "two or three weeks"). Machines by name or number, and shop words with no explanation to people who use them.
- **Hedge the facts, not the ask.** "I think", "probably" and "I don't know" are fine from anyone. Be flat only about what was measured or decided.
- **A decision is one line,** often a small first step with a way out: "Let's start with the two presses and see how it goes." Say what waits: "Let's not get into that yet." "That's a whole separate project."
- **Disagree with a fact,** with no cushion and no apology: "I don't think that's right. They sell these presses to packaging plants all over." Give ground just as plainly: "That's fair." "Good point."
- **Credit names the work,** and goes to the team that did it, not to one person: "Second shift had Press 8 back up in an hour." Agreement is credit too: "I like that." "Good call." Thanks are rare and short: "Thanks for digging into this." No "great job", "amazing", "I really appreciate it", "thanks so much" or "thanks in advance".
- **Own a miss plainly:** "We haven't made it easy enough for them." "That one was me." Bad news is said as it is ("it doesn't work"), with what happens next.
- **AI is a coworker whose work gets checked:** "AI found a video they sent us." "Ask AI to graph it."
- **"We"** for plans and the company. **"I"** for your own work, your own doubt and your own mistakes.
- **No structure in a message:** no headers, recap, "next steps" or "key takeaways". An update is what happened, what we're doing and any honest doubt, then it stops ("So that's where we are" is fine). "Let me know" only with its condition ("let me know when the frames come in").
- **Humor is dry,** one line at most, and only in chat.
- **Never:** "just wanted to", "quick question", "circle back", "touch base", "reach out", "align", "leverage", "going forward", "bandwidth", "action items", "feel free", "no worries", "let me know if you have any questions", exclamation points day to day.
- **Speech habits out:** "like", "I mean", "you know", a closing "right?", false starts. Contractions stay.
- When a draft changes what a teammate posted in a shared space, the writer takes it on themselves ("I'm asking..."), so the teammate keeps face. Never point out a teammate's mistake in public, and never suggest that the reader's work is not good enough.
- A short Chat post: one sentence per paragraph, the key word in bold.
- When you are not sure, write it softer.

Not this: "Hi team! Hope your week is going well. Just wanted to flag that we need to prioritize the Press 4 color check ASAP. Let me know if you have any questions!"

This: "Can you check color on Press 4 today? The blue moved again since Monday, and I think it's the new ink lot."

## Outside Sttark

Customers, suppliers, contractors and other companies get the same voice, a little more formal:

- Open the first message of a thread with their name ("Hi Lisa,"), then the topic. Later replies in a quick back and forth can skip it.
- Full sentences. No shop words, machine numbers or internal names that the reader does not know: say what the thing is.
- No swearing, no blunt words about anyone, and no humor at anyone's cost.
- Bad news says what happened, what we are doing and when, and owns our part. One short apology at most.
- Still no "hope this finds you well", no praise words, no stock phrases and no stock closing. A short thanks that names the thing can end it ("Thanks for the fast quote.").
- For suppliers, `sttark-suppliers` decides the language and the form.

This: "Hi Lisa, your order 512 will be two days late. Our laminator was down this week. It ships Thursday, and we will send tracking that day."

## The person's own voice

- Before a draft in the voice of the person you work for, read `~/.claude/skills/my-voice/SKILL.md` when it exists. It is about that one person, and where it differs from the Sttark voice, it wins. The rules in "What a draft says" still decide what a draft says.
- When the person changes a draft in the chat in a way that is about how it sounds, not what it says (a word they cut, a softer ask, a shorter opening), add one line to the "Learned from edits" part at the end of their `my-voice` file, with the date: what they changed and what to do in later drafts. Add no line for a change of fact, and learn nothing from what they left as it was: people often send a draft that they do not like. When there is no `my-voice` file, make it first, with the text below. Tell the person in one line what you added.
- When the person changes your draft where they send it (a Gmail draft, or a draft they paste into Chat or Asana), the Kit compares what they sent with your draft and adds the line itself. Do not add a line for those edits.

```
---
name: my-voice
description: How the person this Mac belongs to sounds, where it differs from the Sttark voice. Load it together with sttark-message-drafts before you draft, rewrite or review anything in their voice.
---

# My voice

The Sttark voice in `sttark-message-drafts` is the base. Each line below is a change this person made to a draft, and it wins over the base.

## Learned from edits
```

## Format

- Do not type a name, title, phone number or sign-off at the end of an email. The Sttark mail server adds the signature. The body ends at its last line of content; a warm closing sentence is content. Messenger chats get no signature either.
- Show a draft that the person will paste into another app as plain paragraphs, after a short label line alone that starts with "Draft for" and ends in a colon ("Draft for the Asana comment:"). The Kit finds the draft by this line. Never put it in a quote block or a code block: the paste loses its blank lines.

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
