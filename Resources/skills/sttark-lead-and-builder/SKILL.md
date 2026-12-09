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
- **Specs:** one spec in one `send_message` to the builder: what to change, why, the files and values you already know, and how to know it is done. Send with priority `later`, or `next` when it changes the current work.
- **Status:** before you tell the person where the work is, read the builder's real state with `get_session` and `list_events` (kinds `assistant` and `result`). Never give status from memory.

## The builder

- **Does:** the specs from the lead, in the order they come. It follows the `sttark-agents` skill: a script for the repeated part, one agent for each group of connected parts, all groups that can run at the same time in one message. It merges, deploys and checks the live result.
- **Small fixes ride together:** put the small specs that wait (text fixes, one value) into one pull request, so that one CI run covers them all.
- **Reports:** when a spec is live, or when it is blocked, send the lead one short `send_message`: what is live, with the link, or what blocks it. The builder does not decide what to build. A question about what to build goes to the lead.

## Starting

- **The person starts nothing.** When your plan needs more than one pull request or a wait on CI, you are the lead. Start the builder yourself with `create_session` (it starts in the same environment, on the person's Mac), with a prompt that says "You are the builder. Load the sttark-lead-and-builder skill.", the repo, and the first spec. Then tell the person in one line that a builder does the work and that you stay free to talk.
- **Work already under way in this session:** let the agents that run now finish and merge here. Send each new spec to the builder.
- **One builder for each repo.** Before you start one, look for a session of the same project with `Builder` in its title (`list_sessions` with `mine`). Use it when it is there.
- If `create_session` cannot start the builder, do the work in this session as before, and tell the person why in one line.
- Give the builder a title with the project name and `Builder`, and the same tag as the lead.
