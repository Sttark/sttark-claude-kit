---
name: sttark-agents
description: Sttark rules for agents (subagents started with the Agent tool). Load before you start an agent, write an agent's brief, split a task into parts for agents, merge an agent's work, change the spec of a running agent, or report that an agent completed.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Agents

## When to use an agent

- Use agents for parts that can run at the same time, and for long reads where you need only the conclusion.
- Do small changes in the chat: one or two values, or a few lines in a place you know. When larger work keeps the chat busy, an agent does it.
- For several larger tasks, start one agent each in one message.

## The brief

- A brief gives the exact files, lines and values you already know, says to read only what the change needs, and expects a first edit within 10 minutes.
- A brief lists as fixed only what the person fixed. Small moves (a door, a fixture) are allowed unless the person fixed them.

## Splitting one task

- A script does repeats.
- Connected parts share an agent.
- Independent groups start together, in one message.

## Worktrees and merges

- Give each agent that changes files its own worktree and a name that matches its part.
- The agent commits in its worktree and does not merge. You merge each part when it is ready, one at a time, and do not wait for the other agents.

## A change of spec

- When the spec of a running agent changes, stop it and start a new one with the final spec.
- Never add scope with SendMessage.
- Do not use fork agents.

## When an agent completes

- Tell the person in a line or two what it did.
