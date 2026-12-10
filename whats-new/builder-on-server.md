# Builders run on the server

**Icon:** server.rack

**Kind:** Better

**Replaces:** builder-on-this-mac

A builder now runs on this Mac's server as your other sessions do, and gets each message at once.

- A message to a builder in a turn goes into that turn, also while its agents work.
- When Claude Code holds a message, the sender and you get a message with the reason.
- To start, do nothing: the lead uses `claude-builder` and `claude-send` as before.

![The lead sends a message with claude-send to its builder on this Mac's server. The message goes into the builder's turn while its agents run.](builder-on-server.svg)
