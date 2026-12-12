# Every push is checked for keys and passwords

**Icon:** lock.shield

**Kind:** New

The Kit checks each push from this Mac for keys and passwords: from Claude, agents, scripts and Terminal.

- A stopped push shows the file and the line, and never the whole value.
- If the line holds no secret, put `secret-scan: allow` on that line and push again.
- It does not check files that a GitHub tool writes, or a repo that sets its own hooks folder (husky).

![A push of supplier-quote is sent. A push of press-schedule is stopped, because config/press-schedule.js, line 12, holds a GitHub token. If it is not a secret, put secret-scan: allow on that line.](secret-scan.png)
