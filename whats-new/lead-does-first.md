# A lead first does what its builders wait for

**Icon:** arrow.triangle.branch

**Kind:** Better

**Replaces:** builder-for-each-build

When parts of a build wait for the lead, the lead now does that work before all other work.

- Parts that wait for the same answer each get their own builder, so they run at the same time.
- When only one builder works for 45 minutes, the Kit asks the lead if another part can start.
- To start, do nothing: the lead starts each builder with `claude-builder` and tells you when it needs your answer.

![The lead Press 2 job board first writes the roll states. Then two builders start at the same time: Press 2 job board · Stock filter and Press 2 job board · Reorder mail. Below, the Kit asks the lead if another part can start when only one builder works for 45 minutes.](lead-does-first.svg)
