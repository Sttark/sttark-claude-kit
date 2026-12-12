# Builders have the name of their lead

**Icon:** person.2

**Kind:** Better

Each builder has the name of its lead session, and the lead archives it when its work is done.

- A builder from "Press 2 job board" shows as "Press 2 job board · Builder" in your list.
- When no work for the repo is left, the lead runs `claude-builder --done`, and the builder stays archived.
- To start, do nothing: the lead starts its builder and archives it.

![Two sessions in the list: Press 2 job board, and Press 2 job board · Builder. When its work is done, the builder is archived by the lead.](builder-named-for-lead.svg)
