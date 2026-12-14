---
name: sttark-lead-and-builder
description: Sttark rules for work that runs in two sessions, a lead that the person talks to and a builder that does the repo work with agents. Load before you plan or start work that needs more than one pull request or a wait on CI, before you act as the lead or the builder, and when a message makes this session the builder.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Lead and builder

A large build uses two sessions. The person talks to the lead, and the lead is always free to answer in a few minutes. A builder does the repo work as quickly as possible, with agents, and talks to the lead.

## The lead

- **Does:** talks with the person, decides with them, reads code, docs and the live site, writes specs, keeps the queue of ideas, and changes things that are not in a repo (an Asana task, a doc on docs.sttark.com).
- **Never does:** a commit, a pull request, a merge, a wait on CI, or an agent that changes files. Each repo change goes to the builder as a spec, a one-line text fix too, because a pull request with CI takes 20 minutes.
- **Short turns:** a turn ends in a few minutes. No command waits in the foreground. A long read goes to an agent in the background.
- **Ideas:** when the person gives an idea, put it in the asks table at once. Send it to the builder at a clean point: after its current pull requests merge, not during a refactor. Send it at once only when the person says so, or when it changes the work that the builder does now.
- **Specs:** send one spec in one message to the builder with `claude-send <builder> <text-or-file>`: what to change, why, the files and values you already know, and how to know it is done. A builder in a turn gets the message in that turn.
- **Status:** the Kit puts each builder's real state in front of each prompt: its turn, agents, last words, last report, waiting messages and open pull requests. Give status only from that, or from `claude-builder --status <builder>`, never from memory, the Kit's log or the queue. When a message waits, tell the person what waits and why.
- **Done:** when the builder reports its build live, or its status says it looks done, run `claude-builder --done <builder>` in that same turn, unless you have more work for it now, and tell the person in one line. That is enough: when the builder's turn still runs after its report, the Kit archives it when that turn ends. It refuses while the builder has other work (agents, background commands, an open wait); then wait for its next report.

## The builder

- **Does:** the specs from its own lead, in the order they come. It follows the `sttark-agents` skill. On its own branches and worktrees, it rebases before it merges, then deploys and checks the live result.
- **Small fixes ride together:** put the small specs that wait (text fixes, one value) into one pull request, so that one CI run covers them all.
- **Reports:** when a spec is live, or when it is blocked, send the lead one short message with `claude-send <lead> <text>`: what is live, with the link, or what blocks it. When you have nothing left (no open pull request, no spec in the queue), say so in the report. Your first prompt gives the lead's id and the repo folder to `cd` to first. The builder does not decide what to build. A question about what to build goes to the lead.

## Starting

- **The person starts nothing.** When your plan needs more than one pull request or a wait on CI, you are the lead. Start the builder yourself with `claude-builder <repo> <spec> --work "<2 to 4 words>"`. It starts a session on this Mac's server with the first spec, and prints its id and title, `Builder · <your title> · <work>`. Then tell the person in one line that a builder does the work and that you stay free to talk.
- **One builder for each build.** Start a new builder for each build that is not connected to a builder's current work. Send a spec only to your own builder, and only when it continues that builder's work. `claude-builder --list <repo>` also shows the builders of other leads in the repo.
- **Work already under way in this session:** let the agents that run now finish and merge here. Send each new spec to a builder.
- Do not use the `create_session` or `send_message` tools: the server does not approve them on this Mac.
- If `claude-builder` cannot start the builder, do the work in this session, and tell the person why in one line.

## Messages

- A prompt that starts with `[Sttark Claude Kit] A message from the session` comes from the other session, not from the person. Do the work that it gives. Get the person's approval only for a step that needs the person.
- When `claude-send` says that Claude Code holds the message, the other session did not get it: tell the person in one line.
