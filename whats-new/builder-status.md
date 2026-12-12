# The lead knows the real state of its builder

**Icon:** list.bullet.rectangle

**Kind:** New

A lead now gets the real state of its builders with each prompt, so it gives you correct status.

- It shows the turn, agents, last replies, last report, messages that wait and open pull requests.
- A message to or from a builder that waits more than 5 minutes shows first, with the reason.
- To start, do nothing: a session can also run `claude-builder --status` for more.

![The lead session gets the real state of its builder with each prompt: a message that waits, the turn, the agents, the last reply, the last report and the open pull requests.](builder-status.svg)
