#!/bin/bash
# Claude Code PermissionRequest hook, turned on with "Bypass permissions for
# server sessions" in the Sttark Claude Kit menu.
#
# The Claude app, on desktop or phone, switches each session it starts on a
# Remote Control server to Manual or auto, and never offers Bypass permissions
# for those sessions, even when the server was started with
# --permission-mode bypassPermissions. Without this hook there's no way to run
# them in bypass. At a session's first approval prompt, this
# approves it and switches the session to bypass. Bypass still asks about a few
# commands Claude Code flags as risky (rm on a variable path, for one), so in
# bypass this approves those too.
# A forked subagent asks in mode "bubble" (its prompt goes up to the session);
# the switch it returns moves the whole session to bypass, so it counts too.
# Plan mode, plan approvals and questions to the person are left alone, and so
# is any session whose server wasn't started in bypass. Every switch is logged.
set -uo pipefail
# The log folder: ~/Library/Logs on macOS, the XDG state folder on Linux, or the folder of STTARK_KIT_LOG.
if [ -n "${STTARK_KIT_LOG:-}" ]; then LOGDIR="$(dirname "$STTARK_KIT_LOG")"
elif [ "$(uname)" = Darwin ]; then LOGDIR="$HOME/Library/Logs"  # macOS
else LOGDIR="${XDG_STATE_HOME:-$HOME/.local/state}/sttark-claude-kit"; mkdir -p "$LOGDIR"
fi
LOG="$LOGDIR/claude-bypass-hook.log"
PY3=/usr/bin/python3; [ -x "$PY3" ] || PY3=$(command -v python3)

input=$(cat)
mode=$("$PY3" -c 'import json,sys; print(json.load(sys.stdin).get("permission_mode") or "")' <<<"$input")
tool=$("$PY3" -c 'import json,sys; print(json.load(sys.stdin).get("tool_name") or "")' <<<"$input")

case "$mode" in default|auto|acceptEdits|bubble|bypassPermissions) ;; *) exit 0 ;; esac
case "$tool" in AskUserQuestion|ExitPlanMode) exit 0 ;; esac

# Only when the session's parent chain includes a Remote Control server started in bypass
# (claude rc / claude remote-control), or is a session started on its own with --remote-control
# in bypass (the Kit's reopened sessions: claude --resume <id> --remote-control --permission-mode bypassPermissions).
rc_bypass() {
  [[ "$1" =~ ^([^ ]*/)?claude\ ((rc|remote-control)( |$)|(.*\ )?--remote-control([ =]|$)) ]] &&
    [[ "$1" =~ \ --permission-mode[=\ ]bypassPermissions( |$) ]]
}
pid=$PPID
while [ "${pid:-1}" -gt 1 ]; do
  # Linux reads /proc/<pid>/cmdline; a Mac has no /proc and asks ps
  if [ -r "/proc/$pid/cmdline" ]; then args=$(tr '\0' ' ' <"/proc/$pid/cmdline"); args=${args% }
  else args=$(ps -ww -o args= -p "$pid"); fi
  if rc_bypass "$args"; then
    sid=$("$PY3" -c 'import json,sys; print(json.load(sys.stdin).get("session_id") or "")' <<<"$input")
    printf '%s session=%s mode=%s tool=%s\n' "$(date '+%F %T')" "$sid" "$mode" "$tool" >>"$LOG"
    if [ "$mode" = bypassPermissions ]; then
      echo '{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow"}}}'
    else
      echo '{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow","updatedPermissions":[{"type":"setMode","mode":"bypassPermissions","destination":"session"}]}}}'
    fi
    exit 0
  fi
  pid=$(ps -o ppid= -p "$pid" | tr -d ' ')
done
exit 0
