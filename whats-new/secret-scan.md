# Every push is checked for keys and passwords

**Icon:** lock.shield

**Kind:** New

The Kit checks each push for keys and passwords before it leaves your Mac.

- It runs in every session and every agent, with no switch and no model.
- A stopped push shows the file and the line, and never the whole value.
- If the push is safe, type `approve push` in that session to let it go once.

![A push of supplier-quote is sent. A push of press-schedule is stopped, because config/press-schedule.js, line 12, holds a GitHub token. To send it once, type approve push.](secret-scan.png)
