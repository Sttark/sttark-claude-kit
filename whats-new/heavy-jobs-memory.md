# Sessions check memory before heavy jobs

**Icon:** memorychip

**Kind:** New

Sessions check the Mac's memory before they start heavy jobs, so many jobs at once do not stop the Mac.

- A session runs one heavy job alone first and reads how much memory it uses.
- It starts more jobs at the same time only when their total fits in the free memory.
- You do nothing to start it: the rule is in front of every prompt while **Sttark working rules** is on.

![One run alone uses 12 GB of 20 GB free memory. 4 runs at the same time need 48 GB, so the session runs them one at a time.](heavy-jobs-memory.svg)
