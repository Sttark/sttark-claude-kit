#!/bin/sh
# Builds Sttark Claude Kit from this folder, puts it in /Applications and opens it.
# Most people don't need this: download the app from the Releases page instead, and it updates itself.
#
# On Linux it installs the Kit from this git checkout (README, "Linux"): the hooks into the Kit folder, the systemd
# user units (kitd, the claude rc server, the hourly update), and it records the checkout and its branch.
#   sh install.sh            install, or install again
#   sh install.sh --update   the update timer: git pull --ff-only on the recorded branch; installs again when it changed
if [ "$(uname)" = Linux ]; then
  set -e
  ROOT=$(cd "$(dirname "$0")" && pwd)
  PY=$(command -v python3) || { echo "install.sh: python3 is needed"; exit 1; }
  kp() { "$PY" -c 'import importlib.util as u, sys
s = u.spec_from_file_location("kp", sys.argv[1]); m = u.module_from_spec(s); s.loader.exec_module(m)
print(getattr(m, sys.argv[2])())' "$ROOT/Resources/hooks/kitplatform.py" "$1"; }
  KIT=$(kp kit_dir)
  LOG=$(kp kit_log)
  REC="$KIT/kit-linux.json"
  UNITDIR=${STTARK_UNIT_DIR:-${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user}
  say() { echo "$*"; printf '%s update %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*" >> "$LOG" 2>/dev/null || true; }
  field() { "$PY" -c 'import json, sys
try: print(json.load(open(sys.argv[1])).get(sys.argv[2]) or "")
except Exception: print("")' "$REC" "$1"; }

  if [ "${1:-}" = --update ]; then
    CHECKOUT=$(field checkout); BRANCH=$(field branch); DONE=$(field commit)
    [ -n "$CHECKOUT" ] && [ -n "$BRANCH" ] || { say "no checkout recorded in $REC: run install.sh from a checkout"; exit 1; }
    ON=$(git -C "$CHECKOUT" rev-parse --abbrev-ref HEAD)
    if [ "$ON" != "$BRANCH" ]; then say "skipped: the checkout $CHECKOUT is on $ON, not on $BRANCH"; exit 0; fi
    if ! OUT=$(git -C "$CHECKOUT" pull --ff-only --quiet origin "$BRANCH" 2>&1); then
      say "git pull --ff-only of $BRANCH failed: $(echo "$OUT" | tail -n 2 | tr '\n' ' ')"; exit 1
    fi
    NOW=$(git -C "$CHECKOUT" rev-parse HEAD)
    [ "$NOW" = "$DONE" ] && exit 0
    say "$BRANCH moved to $(echo "$NOW" | cut -c1-12): installing it"
    exec sh "$CHECKOUT/install.sh" --reinstall
  fi

  BRANCH=$(git -C "$ROOT" rev-parse --abbrev-ref HEAD 2>/dev/null) || {
    echo "install.sh: on Linux, run it from a git checkout of Sttark/sttark-claude-kit (git clone, then sh install.sh)"; exit 1; }
  if [ "$BRANCH" = HEAD ]; then
    echo "install.sh: the checkout is on no branch (a detached HEAD). The update follows a branch: git -C $ROOT checkout <branch>, then run install.sh again."; exit 1
  fi
  COMMIT=$(git -C "$ROOT" rev-parse HEAD)
  # the hooks into the Kit folder, and into Claude Code's settings (install-hooks.py copies them on Linux)
  echo "hooks: $("$PY" "$ROOT/Resources/hooks/install-hooks.py")"
  rm -rf "$KIT/linux"
  cp -R "$ROOT/Resources/linux" "$KIT/linux"
  # the checkout and its branch: the update follows that branch
  "$PY" -c 'import json, os, sys, time
d = {"checkout": sys.argv[2], "branch": sys.argv[3], "commit": sys.argv[4], "installed_at": int(time.time())}
open(sys.argv[1] + ".tmp", "w").write(json.dumps(d, indent=1)); os.replace(sys.argv[1] + ".tmp", sys.argv[1])' \
    "$REC" "$ROOT" "$BRANCH" "$COMMIT"
  # a server unit the person disabled is the server switch off: it stays off
  SERVER_OFF=
  if [ -f "$UNITDIR/sttark-claude-rc.service" ] && [ "$(systemctl --user is-enabled sttark-claude-rc.service 2>/dev/null)" = disabled ]; then
    SERVER_OFF=1
  fi
  echo "units: $("$PY" "$KIT/hooks/kitd.py" --units "$UNITDIR")"
  # the user's services run with nobody signed in
  if [ "$(loginctl show-user "$USER" -p Linger --value 2>/dev/null)" != yes ]; then
    loginctl enable-linger "$USER" 2>/dev/null || echo "Run this once, so the Kit runs when nobody is signed in: sudo loginctl enable-linger $USER"
  fi
  systemctl --user daemon-reload
  systemctl --user enable sttark-kitd.service sttark-kit-update.timer
  systemctl --user restart sttark-kitd.service
  systemctl --user start sttark-kit-update.timer
  if [ -n "$SERVER_OFF" ]; then
    echo "server: left off (sttark-claude-rc.service is disabled). To turn it on: systemctl --user enable --now sttark-claude-rc.service"
  elif [ -x "$HOME/.local/bin/claude" ]; then
    systemctl --user enable sttark-claude-rc.service
    systemctl --user is-active --quiet sttark-claude-rc.service || systemctl --user start sttark-claude-rc.service
    echo "server: claude rc runs in screen claude-rc (sttark-claude-rc.service)"
  else
    echo "server: not started: no Claude Code at ~/.local/bin/claude. Install it (curl -fsSL https://claude.ai/install.sh | bash), sign in, then run install.sh again."
  fi
  say "installed $BRANCH $(echo "$COMMIT" | cut -c1-12) from $ROOT"
  echo "Installed. The Kit follows the branch $BRANCH of $ROOT. Its log: $LOG"
  exit 0
fi
[ -n "$ZSH_VERSION" ] || exec /bin/zsh "$0" "$@"
set -e
cd "$(dirname "$0")"
./build.sh
pkill -x SttarkClaudeKit 2>/dev/null || true
rm -rf /Applications/SttarkClaudeKit.app ~/Applications/SttarkClaudeKit.app
cp -R build/SttarkClaudeKit.app /Applications/
open /Applications/SttarkClaudeKit.app
echo "Installed. Look for the gauge in the menu bar."
