# A session returns when its pull request changes

**Icon:** arrow.triangle.pull

**Kind:** New

A session that watches a pull request now returns to your list when the pull request changes.

- A new commit, a comment, a review, failed checks, a merge or a close returns the session.
- Its message says who made the change, with a short part of the text and the link.
- To start, tell a session to watch a pull request: it runs `claude-wait pr <owner/repo#n> updated`.

![A pull request that gets a commit, a comment, failed checks or a merge returns the session that watches it to your list.](wait-pr-updated.svg)
