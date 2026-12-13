#!/bin/sh
# Makes the remote desktop's Chrome the Kit's Chrome, so the person and Claude use one Chrome with the same sign-ins,
# and every session's claude-window works on that display (README, "Linux", "The browser on a remote desktop").
#
#   sh kit-chrome-display.sh --display :2 --unit kiosk-app.service [--xauthority <file>] [--remote <address>]
#                            [--ratpoisonrc <file>] [--copy-profile <Chrome user data folder>]
#   sh kit-chrome-display.sh --undo --unit kiosk-app.service
#
# It writes claude-window-display.json in the Kit folder, and a drop-in for the unit (<unit>.d/sttark-kit-chrome.conf)
# that runs `claude-window-cdp.py chrome` in place of the unit's own Chrome: the Kit's profile (claude-window-chrome)
# and DevTools on 127.0.0.1 only. The unit file itself and the old Chrome profile stay as they are, so --undo (the
# drop-in and the setting removed) gives the old Chrome back. With --ratpoisonrc it adds "set rudeness 13" to the
# end of that file once (new windows show, raise requests from windows are refused) and sets it now. With
# --copy-profile, and only when the Kit's profile has no Default folder yet, it copies that Chrome folder into the
# Kit's profile while the unit is stopped, so the sites the person signed in to stay signed in where Chrome allows it.
# Then it restarts the unit: the person's Chrome closes and opens again as the Kit's Chrome.
set -eu
KIT="${STTARK_KIT_DIR:-${XDG_DATA_HOME:-$HOME/.local/share}/sttark-claude-kit}"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
DISPLAY_=""; XAUTH=""; UNIT=""; REMOTE=""; RPRC=""; COPY=""; UNDO=""
while [ $# -gt 0 ]; do
  case $1 in
    --display) DISPLAY_=$2; shift 2 ;;
    --xauthority) XAUTH=$2; shift 2 ;;
    --unit) UNIT=$2; shift 2 ;;
    --remote) REMOTE=$2; shift 2 ;;
    --ratpoisonrc) RPRC=$2; shift 2 ;;
    --copy-profile) COPY=$2; shift 2 ;;
    --undo) UNDO=1; shift ;;
    *) sed -n '5,7p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
  esac
done
[ -n "$UNIT" ] || { echo "--unit is needed" >&2; exit 2; }
DROPIN="$UNITS/$UNIT.d/sttark-kit-chrome.conf"

if [ -n "$UNDO" ]; then
  rm -f "$DROPIN" "$KIT/claude-window-display.json"
  systemctl --user daemon-reload
  systemctl --user restart "$UNIT"
  echo "$UNIT runs its own Chrome again; the Kit's Chrome starts on \$DISPLAY when a session needs it."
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
# Sttark Claude Kit (Resources/linux/kit-chrome-display.sh): this unit runs the Kit's Chrome, so the person and
# Claude use one Chrome. Remove this file (or run kit-chrome-display.sh --undo) for the unit's own Chrome again.
[Service]
ExecStart=
ExecStart=/usr/bin/python3 $KIT/hooks/claude-window-cdp.py chrome --start-maximized --disable-session-crashed-bubble
EOF

if [ -n "$RPRC" ] && [ -f "$RPRC" ]; then
  grep -q '^set rudeness' "$RPRC" || printf '%s\n' '# Sttark Claude Kit: new windows show; windows cannot pull themselves to the front.' 'set rudeness 13' >> "$RPRC"
  DISPLAY=$DISPLAY_ XAUTHORITY=$XAUTH ratpoison -c 'set rudeness 13' || true
fi

systemctl --user daemon-reload
if [ -n "$COPY" ] && [ ! -d "$KIT/claude-window-chrome/Default" ]; then
  systemctl --user stop "$UNIT"
  pkill -f -- "--user-data-dir=$KIT/claude-window-chrome" 2>/dev/null || true
  mkdir -p "$KIT/claude-window-chrome"
  # the profile, without the locks of the Chrome that used it
  (cd "$COPY" && tar --exclude='./Singleton*' --exclude='./*/Cache' --exclude='./*/Code Cache' -cf - .) \
    | (cd "$KIT/claude-window-chrome" && tar -xf -)
  echo "copied the Chrome profile in $COPY to $KIT/claude-window-chrome"
fi
pkill -f -- "--user-data-dir=$KIT/claude-window-chrome" 2>/dev/null || true   # a Kit Chrome started outside the unit
systemctl --user restart "$UNIT"
echo "$UNIT now runs the Kit's Chrome on $DISPLAY_; claude-window works there for every session."
