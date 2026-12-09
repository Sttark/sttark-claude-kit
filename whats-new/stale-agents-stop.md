# Stale agents are stopped

**Icon:** stop.circle

**Kind:** Better

**Needs:** orchestrator

A session now stops an agent that wrote nothing for 30 minutes, with no help from you.

- When a turn ends, the Kit names each dead agent, and the session stops it with TaskStop.
- The session writes one line on what the agent did, then restarts the work or closes its W item.
- To start, turn on **Orchestrator** in **Settings** under **Sessions**.

![Two agents that wrote nothing for 30 minutes, and the TaskStop command that the session runs for each one.](stale-agents-stop.png)
