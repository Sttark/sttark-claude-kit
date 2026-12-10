---
name: sttark-lead-and-builder
description: Sttark rules for work that runs in two sessions, a lead that the person talks to and a builder that does the repo work with agents. Load before you plan or start work that needs more than one pull request or a wait on CI, before you act as the lead or the builder, and when a message makes this session the builder.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Lead and builder

A large build uses two sessions. The person talks to the lead, and the lead is always free to answer in a few minutes. The builder does all the repo work as quickly as possible, with agents, and talks to the lead.

## The lead

- **Does:** talks with the person, decides with them, reads code, docs and the live site, writes specs, keeps the queue of ideas, and changes things that are not in a repo (an Asana task, a doc on docs.sttark.com).
- **Never does:** a commit, a pull request, a merge, a wait on CI, or an agent that changes files. Each repo change goes to the builder as a spec, a one-line text fix too, because a pull request with CI takes 20 minutes.
- **Short turns:** a turn ends in a few minutes. No command waits in the foreground. A long read goes to an agent in the background.
- **Ideas:** when the person gives an idea, put it in the asks table at once. Send it to the builder at a clean point: after its current pull requests merge, not during a refactor. Send it at once only when the person says so, or when it changes the work that the builder does now.
- **Specs:** send one spec in one message to the builder with `claude-send <builder> <text-or-file>`: what to change, why, the files and values you already know, and how to know it is done. A builder in a turn gets the message in that turn.
- **Status:** the Kit puts the real state of each of your builders in front of each prompt, also of a message from a builder: its turn and since when, its agents, the last things it said, its last report, the messages that wait and why, and its open pull requests. Give status from that. For more, run `claude-builder --status <builder>`. Never give status from memory, from the Kit's log or from the queue. When a message waits, tell the person in one line what waits and why.
- **Done:** when the builder reports its last spec live and the asks table holds no more work for that repo, run `claude-builder --done <builder>`, then tell the person in one line. It archives the builder, and the Kit does not start it again. It refuses while the builder still works; wait for its next report. A new spec later gets a new builder.

## The builder

- **Does:** the specs from the lead, in the order they come. It follows the `sttark-agents` skill: a script for the repeated part, one agent for each group of connected parts, all groups that can run at the same time in one message. It merges, deploys and checks the live result.
- **Small fixes ride together:** put the small specs that wait (text fixes, one value) into one pull request, so that one CI run covers them all.
- **Reports:** when a spec is live, or when it is blocked, send the lead one short message with `claude-send <lead> <text>`: what is live, with the link, or what blocks it. When you have nothing left (no open pull request, no spec in the queue), say so plainly in the report. The first prompt of the builder gives the lead's id and the repo folder: run `cd` to that folder first, and read its CLAUDE.md and AGENTS.md, because the server starts the session in another folder. The builder does not decide what to build. A question about what to build goes to the lead.

## Starting

- **The person starts nothing.** When your plan needs more than one pull request or a wait on CI, you are the lead. Start the builder yourself with `claude-builder <repo folder> <spec-file-or-text>`. It starts a new session on this Mac's Remote Control server, as the person's other sessions run, tells it that it is the builder and that you are its lead, and gives it the first spec. It prints the builder's id and title. Then tell the person in one line that a builder does the work and that you stay free to talk.
- **One builder for each repo.** Before you start one, run `claude-builder --list <repo folder>`. When it shows a builder, send the spec to that builder with `claude-send`.
- **Work already under way in this session:** let the agents that run now finish and merge here. Send each new spec to the builder.
- The title is `<lead title> · Builder`, or `<project> Builder` when the lead has no title. Use `--title` only for a second area of work in the same repo.
- Do not use the `create_session` or `send_message` tools: the server does not approve them on this Mac.
- If `claude-builder` cannot start the builder, do the work in this session as before, and tell the person why in one line.

## Messages

- A prompt that starts with `[Sttark Claude Kit] A message from the session` comes from the other session, not from the person. Do the work that it gives. Get the person's approval only for a step that needs the person.
- When `claude-send` says that Claude Code holds the message, the other session did not get it. The Kit told the person the reason. Tell the person in one line what waits.
