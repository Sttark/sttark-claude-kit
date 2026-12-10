# One builder for each build

**Icon:** square.stack.3d.up

**Kind:** Better

**Replaces:** builder-named-for-lead, builder-on-server

A lead now starts a builder for each build, and the name of each builder says what it builds.

- A builder from "Press 2 job board" shows as "Press 2 job board · Roll count" in your list.
- Builds that are not connected run at the same time, so one build does not wait for another.
- To start, do nothing: the lead starts each builder with `claude-builder --work` and archives it when its build is done.

![The lead Press 2 job board has three builders: Press 2 job board · Roll count and Press 2 job board · Label sizes build at the same time, and Press 2 job board · Die lines is done and archived.](builder-for-each-build.svg)
