# Choose when pushes to main and merges need approval

**Icon:** switch.2

**Kind:** New

**Needs:** orchestrator

You can now choose if the orchestrator needs your approval to push to main or to merge.

- Turn on **Orchestrator** in Settings, and the switch **Production guard** shows under it, set to on.
- When it is on, you type `approve push-main` or `approve merge` after a summary of the change.
- When it is off, the orchestrator pushes and merges with no summary and no approval.

![The Production guard switch, on and off. On, a push to main needs a summary of the change, then approve push-main. Off, the push goes at once.](production-guard-switch.png)
