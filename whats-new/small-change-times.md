# The Kit times each small change

**Icon:** timer

**Kind:** New

The Kit times each small change from your prompt to live, and tells the lead when one is late.

- One is late with no pull request after 20 minutes, or not live after 30 minutes.
- The lead then gets the reason and repairs it, or starts a new builder for it.
- To see the times, run `claude-builder --times`, or ask a session for them.

![Three small changes on one time line from the prompt to 30 minutes: Button text is live after 14 minutes, Label color has a pull request, and Roll width is late, so the lead gets a message with the reason.](small-change-times.svg)
