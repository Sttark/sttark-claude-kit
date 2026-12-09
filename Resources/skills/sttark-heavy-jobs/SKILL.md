---
name: sttark-heavy-jobs
description: Sttark rules for jobs that use much memory, such as solver runs, simulations, model training or model runs, and large builds. Load before you start such a job, before you start more than one at the same time, and before you brief an agent that runs them.
---
<!-- sttark-claude-kit-skill: Sttark Claude Kit installs this file and replaces it at each update. Change it in Sttark/sttark-claude-kit, Resources/skills. -->

# Heavy jobs

When the jobs that run at the same time need more than the free memory, the swap fills. Then macOS restarts the Mac, and every session on it stops. A look at free memory after a start does not catch this: the number can look safe a few seconds before the swap is full.

- Run one job alone first and read its peak memory.
- Start more at the same time only when the sum of their peaks fits in the free memory. If not, run them one at a time.
- Read memory and swap before each start: `memory_pressure -Q` and `sysctl vm.swapusage` on a Mac, `/proc/meminfo` on Linux.
- Start the jobs as background commands of the session, never with `nohup` or `&` in a loop. Such jobs are out of the session's control.
- Save their files in the project, not in `/tmp` or a scratchpad. A restart empties both.
- Put these rules in the brief of each agent that runs such jobs.
- When Sttark Claude Kit stops a start because memory is low, wait for the running jobs to end, or run fewer at the same time. Do not try the same start again at once.
