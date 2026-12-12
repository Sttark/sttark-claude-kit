# Repos stay small and changes stay fast

**Icon:** scissors

**Kind:** New

Sessions now remove old code and old text when they change a repo, so each later change is faster.

- Before a pull request, a session runs only the tests for its change and lets CI run the full set.
- A change that replaces something deletes the old version in the same pull request.
- To start, do nothing: the **Sttark working rules** switch in **Settings** turns these rules on and off.

![A pull request: only the changed part's tests, the old page deleted, and design decisions that are true now.](lean-repos.svg)
