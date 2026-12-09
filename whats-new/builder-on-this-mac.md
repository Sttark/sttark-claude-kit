# The builder starts on this Mac

**Icon:** person.2.wave.2

**Kind:** Better

A lead session now starts its builder on this Mac, and the two sessions send prompts to each other.

- The lead runs `claude-builder` with the repo folder and the spec, and gets the builder's link.
- Each session sends the other a prompt with `claude-send`, which waits until a turn ends.
- To start, do nothing: the `sttark-lead-and-builder` skill tells the lead which commands to use.

![The lead session starts the builder with claude-builder, and the two sessions send messages with claude-send.](builder-on-this-mac.svg)
