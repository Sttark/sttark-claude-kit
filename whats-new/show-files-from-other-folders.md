# Claude shows you a file from another folder

**Icon:** doc.badge.arrow.up

**Kind:** Better

A session can now show you a file that is outside its folders, such as a file an agent wrote.

- Claude copies the file to a `.claude-show` folder in the session's folder.
- The message has a link to the copy, and the Claude app opens it.
- The copy is a snapshot, so Claude runs `claude-show <path>` again after the file changes.

![A file in an agent's worktree, the command claude-show with its path, and a message with a link to quote-summary.md.](show-files-from-other-folders.png)
