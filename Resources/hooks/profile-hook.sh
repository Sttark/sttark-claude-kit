#!/bin/bash
# Claude Code UserPromptSubmit hook, turned on with "Sync Claude profile instructions" in the Sttark Claude Kit
# menu: puts the instructions from the Claude app's Profile settings in front of every prompt.
#
# CLAUDE.md is read once when a session starts, so a session already running never sees an edit. This runs on
# every prompt instead, in new and running sessions alike. It reads the synced block from ~/.claude/CLAUDE.md,
# so it costs nothing per prompt, and starts a sync in the background when the last one is over a minute old,
# so the next prompt carries any change.
set -uo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
# The Kit's folder and logs: macOS paths on a Mac, XDG paths on Linux; STTARK_KIT_DIR and STTARK_KIT_LOG win.
if [ "$(uname)" = Darwin ]; then
  SUPPORT="${STTARK_KIT_DIR:-$HOME/Library/Application Support/SttarkClaudeKit}"  # macOS
  LOGDIR="$HOME/Library/Logs"  # macOS
else
  SUPPORT="${STTARK_KIT_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/sttark-claude-kit}"
  LOGDIR="${XDG_STATE_HOME:-$HOME/.local/state}/sttark-claude-kit"
fi
[ -n "${STTARK_KIT_LOG:-}" ] && LOGDIR="$(dirname "$STTARK_KIT_LOG")"
FILE="$HOME/.claude/CLAUDE.md"
PY="$SUPPORT/venv/bin/python"
TRIED="$SUPPORT/profile-sync.tried"

if [ -x "$PY" ]; then
  if [ "$(uname)" = Darwin ]; then mtime=$(stat -f %m "$TRIED" 2>/dev/null || echo 0)
  else mtime=$(stat -c %Y "$TRIED" 2>/dev/null || echo 0); fi  # GNU stat: -f means the file system
  age=$(( $(date +%s) - mtime ))
  [ "$age" -gt 60 ] && mkdir -p "$LOGDIR" &&
    ( "$PY" "$HERE/profile-sync.py" >>"$LOGDIR/claude-profile-sync.log" 2>&1 & ) >/dev/null 2>&1
fi

[ -f "$FILE" ] || exit 0
block=$(awk '/profile-sync:begin/{f=1;next} /profile-sync:end/{f=0} f' "$FILE" | sed '/^<!--/,/-->/d')
[ -n "${block//[[:space:]]/}" ] || exit 0

PY3=/usr/bin/python3; [ -x "$PY3" ] || PY3=$(command -v python3)
printf '%s' "$block" | "$PY3" -c '
import json,sys
print(json.dumps({"hookSpecificOutput":{"hookEventName":"UserPromptSubmit","additionalContext":"The user'"'"'s standing instructions (synced from their Claude profile, authoritative):\n\n"+sys.stdin.read().strip()}}))
'
