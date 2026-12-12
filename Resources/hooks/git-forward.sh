#!/bin/sh
# Git hook: git's global core.hooksPath points at the Kit's git-hooks folder (for the secret scan, git-pre-push.py), so
# git no longer runs a repo's own hooks. install-hooks.py links this file there under each other hook's name: it runs
# the repo's own hook of the same name, when it can run, with the same arguments and input.
d=$(git rev-parse --git-common-dir 2>/dev/null) || exit 0
h="$d/hooks/${0##*/}"
[ -f "$h" ] && [ -x "$h" ] && exec "$h" "$@"
exit 0
