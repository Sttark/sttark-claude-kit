# Move a session to the server and back

**Icon:** server.rack

**Kind:** New

A session can move to the Kit's Linux server in one step, so it keeps working when the Mac sleeps.

- In Terminal or a session, type `claude-move <name> server` to move it, and `claude-move <name> mac` to bring it back.
- The conversation and the folder move, with its commits, uncommitted changes and new files.
- The Claude app and your phone show the session once, on the machine where it runs.

![A session named Press 4 job board moves from This Mac to the Linux server with claude-move server, and back with claude-move mac.](move-to-server.svg)
