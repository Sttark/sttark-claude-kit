#!/bin/bash
# Tests the Kit's claude rc server unit under a real systemd user manager, on a copy: its own unit name, label,
# screen name, log and Kit folder, and a stand-in claude that asks the trust question and then shows the lines of a
# connected server. It checks that the unit starts claude rc in screen as Server.swift does (the arguments, --spawn
# same-dir from the help, the marker and the screen's STY in its environment, the screen as the unit's main
# process), and that `kitd.py --once health` answers the question in that screen and then sees the server connected.
# Linux only, with a user manager (the Linux Kit workflow turns on linger first). Never touches sttark-claude-rc.service.
set -uo pipefail
[ "$(uname)" = Linux ] || { echo "kitd-systemd-test.sh runs on Linux only"; exit 2; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
T=$(mktemp -d)
UNIT=sttark-claude-rc-test.service
UD=${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user
FAILS=0
ok() { echo "ok   $*"; }
bad() { echo "FAIL $*"; FAILS=$((FAILS + 1)); }
cleanup() {
  systemctl --user disable --now "$UNIT" >/dev/null 2>&1
  rm -f "$UD/$UNIT"; systemctl --user daemon-reload
  screen -S claude-rc-test -X quit >/dev/null 2>&1
  rm -rf "$T"
}
trap cleanup EXIT
export STTARK_KIT_DIR=$T/kit STTARK_KIT_LOG=$T/kit.log STTARK_UNIT_DIR=$UD STTARK_SERVER_UNIT=$UNIT \
  STTARK_SERVER_LABEL=com.sttark.claude-rc-test STTARK_SERVER_SCREEN=claude-rc-test STTARK_SERVER_LOG=$T/rc.log \
  STTARK_SERVER_CLAUDE=$T/claude
mkdir -p "$T/kit" "$T/work" "$UD"
cat > "$T/claude" <<EOF
#!/bin/bash
if [ "\${1:-}" = remote-control ] && [ "\${2:-}" = --help ]; then echo "  --spawn <mode>   Spawn mode: same-dir, worktree"; exit 0; fi
echo "\$*" >> "$T/args.log"
env | grep -E '^(STTARK_KIT_SERVER|STY)=' >> "$T/env.log"
echo "Trust \$PWD? [y/N]"
read -r a
echo "\$a" >> "$T/answers.log"
echo "· ✔ Connected · \$(basename "\$PWD")"
echo "    Capacity: 0/32 · New sessions will be created in the current directory"
echo "space to show QR code"
sleep 600
EOF
chmod +x "$T/claude"
python3 "$ROOT/Resources/hooks/kitd.py" --server-unit "$T/work" > "$UD/$UNIT"
systemctl --user daemon-reload
systemctl --user enable --now "$UNIT" || bad "the unit did not start"
for i in $(seq 1 40); do [ -s "$T/args.log" ] && break; sleep 0.25; done
sleep 1
args=$(cat "$T/args.log" 2>/dev/null)
[ "$args" = "rc --permission-mode bypassPermissions --spawn same-dir" ] && ok "claude rc with bypass and --spawn same-dir" || bad "claude's arguments: '$args'"
grep -qx 'STTARK_KIT_SERVER=com.sttark.claude-rc-test' "$T/env.log" && ok "the marker in its environment" || bad "no marker: $(cat "$T/env.log" 2>/dev/null)"
grep -qE '^STY=[0-9]+\.claude-rc-test$' "$T/env.log" && ok "it runs in the screen claude-rc-test" || bad "no STY"
pid=$(systemctl --user show -p MainPID --value "$UNIT")
screen -ls | grep -q "$pid.claude-rc-test" && ok "the unit's main process is the screen ($pid)" || bad "main process $pid is not the screen: $(screen -ls)"
python3 "$ROOT/Resources/hooks/kitd.py" --once health
for i in $(seq 1 20); do [ -s "$T/answers.log" ] && break; sleep 0.25; done
[ "$(cat "$T/answers.log" 2>/dev/null)" = y ] && ok "kitd answered the trust question with y" || bad "answer: '$(cat "$T/answers.log" 2>/dev/null)'"
grep -q "answered yes: trust" "$T/kit.log" && ok "and logged it" || bad "no log line: $(cat "$T/kit.log")"
sleep 1
python3 "$ROOT/Resources/hooks/kitd.py" --once health
grep -q "connected: in the Claude app, Remote Control > work" "$T/kit.log" && ok "kitd sees it connected" || bad "not connected: $(cat "$T/kit.log")"
grep -q '"state": "connected"' "$T/kit/health.json" && ok "health.json says connected" || bad "health.json: $(cat "$T/kit/health.json")"
for i in $(seq 1 40); do grep -q "Connected" "$T/rc.log" 2>/dev/null && break; sleep 0.25; done  # logfile flush 5
grep -q "Connected" "$T/rc.log" && ok "the screen's log (server.screenrc) has what it showed" || bad "no screen log: $(wc -c < "$T/rc.log" 2>/dev/null) bytes"
echo
if [ "$FAILS" -eq 0 ]; then echo "kitd-systemd-test: all passed"; else echo "kitd-systemd-test: $FAILS FAILED"; exit 1; fi
