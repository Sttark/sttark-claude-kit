---
name: sttark-lead-and-builder
description: Sttark rules for work that runs in more than one session, a lead that the person talks to and builders that do the repo work with agents. Load before you plan or start work that needs more than one pull request or a wait on CI, before you act as the lead or the builder, and when a message makes this session the builder.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Lead and builder

A large build uses a lead and its builders, each in its own session. The person talks to the lead, which is always free to answer in a few minutes. A builder does the repo work of its part as quickly as possible, with agents, and talks to the lead.

## The lead

- **Does:** talks with the person, decides with them, reads code, docs and the live site, writes specs, keeps the list of ideas, and changes things that are not in a repo (an Asana task, a doc on docs.sttark.com).
- **Never does:** a commit, a pull request, a merge, a wait on CI, or an agent that changes files. Each repo change goes to a builder as a spec, a one-line text fix too, because a pull request keeps its session busy until its checks pass and it is merged and live, and the person waits.
- **Parts first:** before the first builder starts, list the parts of the plan: what each part waits for, and which files it changes. The numbers of a plan are not a queue. In that same turn, start a builder for each part that waits for nothing and shares no file with a part that runs. Check again each time a part is live, a decision is made or a spec is ready.
- **Never be the block:** when parts wait for you (a decision, a definition, a spec), do that before all other work, also before you start a builder. When it needs the person, ask at once and say which parts wait for it.
- **Short turns:** a turn ends in a few minutes. No command waits in the foreground. A long read goes to an agent in the background.
- **Ideas:** when the person gives an idea, put it in the asks table at once. When it can run alone, start a builder for it. Else send it to the builder of those files at a clean point (its pull requests merged, no refactor under way), or at once when the person says so or it changes that builder's current work.
- **Specs:** send one spec in one message to the builder with `claude-send <builder> <text-or-file>`: what to change, why, the files and values you already know, and how to know it is done. A builder in a turn gets the message in that turn.
- **Status:** the Kit puts each builder's real state in front of each prompt. Give status only from that, or from `claude-builder --status <builder>`, never from memory or the Kit's log. When a message waits, tell the person what waits and why.
- **Done:** when the builder reports its build live, or its status says it looks done, run `claude-builder --done <builder>` in that same turn, unless you have more work for it now, and tell the person in one line. When only its turn still runs, the Kit archives it when that turn ends. When the command refuses, the builder has other work: wait for its next report.

## The builder

- **Does:** the specs from its own lead. It starts one agent for each independent part, all in one message (the `sttark-agents` skill), and ships each one as its own pull request when it is ready. Only a part that needs another part waits for it. Parts that change the same files share an agent and a pull request. It works on its own branches and worktrees, rebases before it merges, then deploys and checks the live result.
- **Small fixes ride together:** text fixes and one-value changes that wait go into one pull request, for one CI run. Independent parts never ride together.
- **Reports:** when a spec is live, or when it is blocked, send the lead one short message with `claude-send <lead> <text>`: what is live, with the link, or what blocks it. When you have nothing left (no open pull request, no spec that waits), say so in the report. A question about what to build goes to the lead.

## Starting

- **The person starts nothing.** When your plan needs more than one pull request or a wait on CI, you are the lead. Start the builder yourself with `claude-builder <repo> <spec> --work "<2 to 4 words>"`. It starts a session on this Mac's server with the first spec, and prints its id and title, `<your title> · <work>`. Then tell the person in one line that a builder does the work and that you stay free to talk.
- **One builder for each part that can run alone.** Parts that change the same files, or that continue the same work, share one builder. Send a spec only to your own builder, and only when it continues that builder's work or is small (a text fix, one value). When two builders work in one repo, each spec names the other builder's part and its files. `claude-builder --list <repo>` also shows the builders of other leads in the repo.
- **Work already under way in this session:** let the agents that run now finish and merge here. Send each new spec to a builder.
- Do not use the `create_session` or `send_message` tools: the server does not approve them on this Mac.
- If `claude-builder` cannot start the builder, do the work in this session, and tell the person why in one line. But when the Kit stops the start because the Mac is near its memory limit, the part waits: tell the person in one line, and start it when another builder ends.

## Messages

- A prompt that starts with `[Sttark Claude Kit] A message from the session` comes from the other session, not from the person. Do the work that it gives. Get the person's approval only for a step that needs the person.
- When `claude-send` says that Claude Code holds the message, the other session did not get it: tell the person in one line.
