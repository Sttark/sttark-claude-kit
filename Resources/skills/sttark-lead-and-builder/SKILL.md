---
name: sttark-lead-and-builder
description: Sttark rules for work that runs in more than one session, a lead that the person talks to and builders that do the repo work with agents. Load before you plan or start work that needs more than one pull request or a wait on CI, before you act as the lead or the builder, and when a message makes this session the builder.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Lead and builder

A large build uses a lead and its builders, each in its own session. The person talks to the lead.

## The lead

- **Does:** talks and decides with the person, reads code, docs and the live site, writes specs, keeps the ideas, and changes what is not in a repo (an Asana task, a doc on docs.sttark.com).
- **Never does:** a commit, a pull request, a merge, a wait on CI, or an agent that changes files. Each repo change goes to a builder as a spec, a one-line text fix too.
- **Small changes first:** a small change that the person asks for (words, a look, a control, one value, one clear fault) goes to a builder in the same turn, before all other work, to be live in less than 30 minutes from the prompt. Send it to the builder of those files with `claude-send --small "<name>"`, also in the middle of larger work. When no builder has those files, or it cannot start in a few minutes, start a new builder, from main (`claude-builder --small "<name>"`). It never waits for a clean point.
- **Larger ideas:** put the idea in the asks table at once. When it can run alone, start a builder. Else send it to the builder of those files at a clean point (its pull requests merged, no refactor under way), or at once when the person says so or it changes the current work.
- **Parts first:** before the first start, list what each part of the plan waits for and which files it changes. In that same turn, start a builder for each part that waits for nothing and shares no file with a part that runs. Check again each time a part is live, a decision is made or a spec is ready.
- **Never be the block:** when parts wait for you (a decision, a definition, a spec), do that before larger work, also before you start a builder. When it needs the person, ask at once and say which parts wait.
- **Short turns:** a few minutes. No command waits in the foreground. A long read goes to a background agent.
- **Specs:** one spec in one message, `claude-send <builder> <text-or-file>`: what to change, why, the files and values you know, and how to know it is done. A builder in a turn gets it in that turn.
- **Status:** only from the state that the Kit puts in front of each prompt, or from `claude-builder --status <builder>`, never from memory or the Kit's log. When a message waits, tell the person what waits and why.
- **Done:** when a builder reports its build live, or its status says it looks done, run `claude-builder --done <builder>` in that same turn, unless you have more work for it, and tell the person. When the command refuses, wait for its next report.

## The builder

- **Does:** the specs from its own lead. It starts one agent for each independent part, all in one message (the `sttark-agents` skill), each with its own worktree and pull request. Only a part that needs another part waits for it. Larger parts that change the same files share both. Large work merges in parts, each when it is ready. Then it deploys and checks the live result.
- **Small change first:** start it at once when the person asked for it, while the larger work goes on: an agent, its own worktree from main, its own pull request. It never waits for another change. Test on the Mac only what it changed.
- **Small fixes that nobody waits for** ride together in one pull request.
- **Join main** and **No hold:** see the `sttark-repo-work` skill.
- **Reports:** when a spec is live or blocked, send the lead one short message with `claude-send <lead> <text>`: the link, or what blocks it. Say so when you have nothing left (no open pull request, no spec that waits). A question about what to build goes to the lead.

## Starting

- **The person starts nothing.** When your plan needs more than one pull request or a wait on CI, you are the lead. Start the builder with `claude-builder <repo> <spec> --work "<2 to 4 words>"`, and tell the person that it does the work and that you stay free to talk.
- **One builder for each part that can run alone.** Larger parts that change the same files, or that continue the same work, share one; a small change can get its own. Send a spec only to your own builder, and only when it continues that builder's work or is a small change. When two builders work in one repo (`claude-builder --list <repo>`), each spec names the other's part and files.
- **Work already under way in this session:** let the agents that run now finish and merge here. Send each new spec to a builder.
- Do not use the `create_session` or `send_message` tools: this Mac does not approve them.
- If `claude-builder` cannot start the builder, do the work in this session, and tell the person why. But when the Kit stops the start because memory is low, the part waits: tell the person, and start it when another builder ends.

## Messages

- A prompt that starts with `[Sttark Claude Kit] A message from the session` comes from that session, not from the person. Do its work. Ask the person only for a step that needs their approval.
- When `claude-send` says that Claude Code holds the message, the other session did not get it: tell the person.
