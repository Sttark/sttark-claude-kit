#!/bin/sh
# Puts the Kit's Chrome on the server's remote desktop (Claude's screen; the person opens it only when a session asks
# them to), so every session's claude-window works there and the sign-ins the person makes there are the ones Claude
# uses (README, "Linux", "The browser on a remote desktop").
#
#   sh kit-chrome-display.sh --display :2 --unit kiosk-app.service [--xauthority <file>] [--remote <address>]
#   sh kit-chrome-display.sh --undo --unit kiosk-app.service
#
# It writes claude-window-display.json in the Kit folder, and a drop-in for the unit (<unit>.d/sttark-kit-chrome.conf)
# that runs `claude-window-cdp.py chrome` in place of the unit's own program: the Kit's profile (claude-window-chrome)
# and DevTools on 127.0.0.1 only. The unit file itself stays as it is, so --undo (the drop-in and the setting
# removed) gives the unit's own program back. Then it restarts the unit.
set -eu
KIT="${STTARK_KIT_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/sttark-claude-kit}"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
DISPLAY_=""; XAUTH=""; UNIT=""; REMOTE=""; UNDO=""
while [ $# -gt 0 ]; do
  case $1 in
    --display) DISPLAY_=$2; shift 2 ;;
    --xauthority) XAUTH=$2; shift 2 ;;
    --unit) UNIT=$2; shift 2 ;;
    --remote) REMOTE=$2; shift 2 ;;
    --undo) UNDO=1; shift ;;
    *) sed -n '6,7p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
  esac
done
[ -n "$UNIT" ] || { echo "--unit is needed" >&2; exit 2; }
DROPIN="$UNITS/$UNIT.d/sttark-kit-chrome.conf"

if [ -n "$UNDO" ]; then
  rm -f "$DROPIN" "$KIT/claude-window-display.json"
  systemctl --user daemon-reload
  systemctl --user restart "$UNIT"
  echo "$UNIT runs its own program again; the Kit's Chrome starts on \$DISPLAY when a session needs it."
  exit 0
fi
[ -n "$DISPLAY_" ] || { echo "--display is needed" >&2; exit 2; }
[ -f "$KIT/hooks/claude-window-cdp.py" ] || { echo "no Kit at $KIT: run install.sh first" >&2; exit 1; }

python3 - "$KIT/claude-window-display.json" "$DISPLAY_" "$XAUTH" "$UNIT" "$REMOTE" <<'EOF'
import json, sys
path, display, xauth, unit, remote = sys.argv[1:]
with open(path, 'w') as f:
    json.dump({'display': display, 'xauthority': xauth, 'unit': unit, 'remote': remote}, f, indent=1)
EOF

mkdir -p "$(dirname "$DROPIN")"
cat > "$DROPIN" <<EOF
# Sttark Claude Kit (Resources/linux/kit-chrome-display.sh): this unit runs the Kit's Chrome. Remove this file (or
# run kit-chrome-display.sh --undo) for the unit's own program again.
[Service]
ExecStart=
ExecStart=/usr/bin/python3 $KIT/hooks/claude-window-cdp.py chrome --start-maximized --disable-session-crashed-bubble
EOF

systemctl --user daemon-reload
pkill -f -- "--user-data-dir=$KIT/claude-window-chrome" 2>/dev/null || true   # a Kit Chrome started outside the unit
systemctl --user restart "$UNIT"
echo "$UNIT now runs the Kit's Chrome on $DISPLAY_; claude-window works there for every session."
