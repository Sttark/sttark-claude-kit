#!/bin/bash
# Linux checks of the Kit's hooks, on copies only: a temp HOME, a temp Kit folder and log, made-up logins and
# processes of its own. No network, no live Kit, no real session. The Linux Kit workflow
# (.github/workflows/linux-kit.yml) runs it on ubuntu-latest. Run from anywhere: tools/linux-test.sh
#
# It checks:
#  1. install-hooks.py copies the hooks (not stable-claude.sh) to the XDG Kit folder and settings.json names it;
#     STTARK_KIT_DIR and STTARK_KIT_LOG still win.
#  2. the Claude Code login read from a fake ~/.claude/.credentials.json (and CLAUDE_CONFIG_DIR).
#  3. process reads: /proc cmdline, environ and parent, procps ps forms, lsof for open background tasks.
#  4. the mail key file (mode 0600), the notify seal with openssl pkeyutl, the file link address,
#     the shell hooks and claude-window on Linux.
#  5. the hook tests in tools/ that need no Mac and no network.
#  6. no Mac path (Library/) left outside the macOS-only places.
#  7. the Linux service: the units (systemd-analyze verify), install.sh into a temp HOME with systemctl and loginctl
#     stand-ins, the update that follows the recorded branch, and uninstall.sh. kitd-test.py (in 5) tests each loop.
set -uo pipefail
[ "$(uname)" = Linux ] || { echo "linux-test.sh runs on Linux only"; exit 2; }
ROOT=$(cd "$(dirname "$0")/.." && pwd)
HOOKS=$ROOT/Resources/hooks
T=$(mktemp -d)
trap 'kill $(jobs -p) 2>/dev/null; rm -rf "$T"' EXIT
PY=$(command -v python3)
FAILS=0
ok() { echo "ok   $*"; }
bad() { echo "FAIL $*"; FAILS=$((FAILS + 1)); }
check() { local what=$1; shift; if "$@" >/dev/null 2>&1; then ok "$what"; else bad "$what"; fi; }
contains() { case "$1" in *"$2"*) return 0 ;; esac; return 1; }
lacks() { ! contains "$@"; }
# a clean environment for each run: the temp HOME, no Kit variables of the runner's own
clean() { env -u STTARK_KIT_DIR -u STTARK_KIT_LOG -u XDG_DATA_HOME -u XDG_STATE_HOME -u XDG_CONFIG_HOME \
  -u CLAUDE_CONFIG_DIR HOME="$1" "${@:2}"; }

echo "== 1. install-hooks.py into a temp HOME"
H=$T/home; mkdir -p "$H"
KIT=$H/.local/share/sttark-claude-kit
out=$(clean "$H" "$PY" "$HOOKS/install-hooks.py" 2>&1); echo "   install: $out"
check "hooks copied to the XDG Kit folder" test -f "$KIT/hooks/effort-hook.py"
check "kitplatform.py ships with the hooks" test -f "$KIT/hooks/kitplatform.py"
check "stable-claude.sh is not copied on Linux" test ! -e "$KIT/hooks/stable-claude.sh"
check "the copies are executable" test -x "$KIT/hooks/limit-hook.py"
check "skills copied beside the hooks" test -d "$KIT/skills"
"$PY" - "$H/.claude/settings.json" "$KIT/hooks/" <<'EOF' && ok "settings.json names only the Linux Kit folder" || bad "settings.json names only the Linux Kit folder"
import json, sys
s = json.load(open(sys.argv[1]))
cmds = [h['command'] for groups in s['hooks'].values() for g in groups for h in g['hooks']]
assert cmds, 'no hooks'
bad = [c for c in cmds if not c.startswith('"' + sys.argv[2])]
assert not bad, bad
assert any('effort-hook.py' in c for c in cmds) and any('limit-hook.py' in c for c in cmds)
EOF
check "claude-wait links to the Kit's copy" test "$(readlink "$H/.local/bin/claude-wait")" = "$KIT/hooks/wait.py"
check "claude-send links to the Kit's copy" test "$(readlink "$H/.local/bin/claude-send")" = "$KIT/hooks/builder.py"
check "claude-builder links to the Kit's copy" test "$(readlink "$H/.local/bin/claude-builder")" = "$KIT/hooks/builder.py"
check "the new skills are copied (sttark-lead-and-builder)" test -f "$KIT/skills/sttark-lead-and-builder/SKILL.md"
check "the skills are in ~/.claude/skills" test -f "$H/.claude/skills/sttark-repo-work/SKILL.md"
out=$(clean "$H" "$PY" "$HOOKS/install-hooks.py" 2>&1)
check "a second install changes nothing ($out)" test "$out" = unchanged
st=$(clean "$H" "$PY" "$HOOKS/install-hooks.py" --status 2>&1)
check "--status sees the hooks" contains "$st" '"effort": true'
H2=$T/home2; mkdir -p "$H2"
clean "$H2" env STTARK_KIT_DIR="$T/kit2" STTARK_KIT_LOG="$T/kit2.log" "$PY" "$HOOKS/install-hooks.py" >/dev/null 2>&1
check "STTARK_KIT_DIR wins for the copy" test -f "$T/kit2/hooks/effort-hook.py"
check "STTARK_KIT_DIR wins for settings.json" grep -q "$T/kit2/hooks/effort-hook.py" "$H2/.claude/settings.json"
check "nothing went to the XDG folder then" test ! -e "$H2/.local/share/sttark-claude-kit"
check "remote control marker in STTARK_KIT_DIR" test -f "$T/kit2/remote-control-at-startup.kit"
clean "$H" "$PY" - "$HOOKS" "$H" <<'EOF' && ok "kitplatform folders: XDG defaults, XDG variables, overrides" || bad "kitplatform folders"
import importlib.util, os, sys
spec = importlib.util.spec_from_file_location('kp', os.path.join(sys.argv[1], 'kitplatform.py'))
kp = importlib.util.module_from_spec(spec); spec.loader.exec_module(kp)
h = sys.argv[2]
assert not kp.MAC
assert kp.kit_dir() == h + '/.local/share/sttark-claude-kit', kp.kit_dir()
assert kp.kit_log() == h + '/.local/state/sttark-claude-kit/kit.log', kp.kit_log()
assert os.path.isdir(h + '/.local/state/sttark-claude-kit'), 'log folder not made'
assert kp.claude_app_dir() == h + '/.config/Claude'
os.environ.update(XDG_DATA_HOME='/x/data', XDG_STATE_HOME=h + '/st', XDG_CONFIG_HOME='/x/cfg')
assert kp.kit_dir() == '/x/data/sttark-claude-kit' and kp.kit_log() == h + '/st/sttark-claude-kit/kit.log'
assert kp.claude_app_log() == '/x/cfg/Claude/logs/main.log'
os.environ.update(STTARK_KIT_DIR='/k', STTARK_KIT_LOG='/l/x.log')
assert kp.kit_dir() == '/k' and kp.kit_log() == '/l/x.log' and kp.log_dir() == '/l'
EOF

echo "== 2. the Claude Code login"
mkdir -p "$H/.claude" "$T/cfg"
echo '{"claudeAiOauth":{"accessToken":"sk-test-token","refreshToken":"r","expiresAt":1999999999000}}' > "$H/.claude/.credentials.json"
echo '{"claudeAiOauth":{"accessToken":"sk-config-dir","expiresAt":1}}' > "$T/cfg/.credentials.json"
clean "$H" "$PY" - "$HOOKS" "$T/cfg" <<'EOF' && ok "token from .credentials.json, CLAUDE_CONFIG_DIR, and in limit-hook and set-session-effort" || bad "token reader"
import importlib.util, os, sys, tempfile
def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(sys.argv[1], name + '.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
t = tempfile.mkdtemp()
os.environ.update(STTARK_KIT_DIR=t, STTARK_KIT_LOG=t + '/log')
kp = load('kitplatform')
assert kp.access_token() == 'sk-test-token'
assert kp.credentials()['claudeAiOauth']['expiresAt'] == 1999999999000
assert load('limit-hook').token() == 'sk-test-token'
assert load('set-session-effort').token() == 'sk-test-token'
os.environ['CLAUDE_CONFIG_DIR'] = sys.argv[2]
assert kp.access_token() == 'sk-config-dir'
os.environ['CLAUDE_CONFIG_DIR'] = t + '/none'
try:
    kp.access_token(); raise SystemExit('no file must raise')
except OSError:
    pass
EOF

echo "== 3. processes"
FOO_KIT=bar "$PY" -c 'import time; time.sleep(120)' linux-test-marker --session-id cse_linuxtest &
MPID=$!
uid=$(id -u); TASK=$T/claude-$uid/-proj/0123abcd-0000-4000-8000-000000000001/tasks
mkdir -p "$TASK"; "$PY" -c 'import sys, time; f = open(sys.argv[1], "w"); time.sleep(120)' "$TASK/b1x2.output" &
sleep 1
clean "$H" env MPID=$MPID CLAUDE_PID=$MPID "$PY" - "$HOOKS" <<'EOF' && ok "/proc args, environ, parent; ps forms; lsof tasks; session id from the process" || bad "process reads"
import importlib.util, os, sys, tempfile, time
def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(sys.argv[1], name + '.py'))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m); return m
t = tempfile.mkdtemp()
os.environ.update(STTARK_KIT_DIR=t, STTARK_KIT_LOG=t + '/log')
kp, effort = load('kitplatform'), load('effort-hook')
pid = int(os.environ['MPID'])
a = kp.args(pid)
assert 'linux-test-marker --session-id cse_linuxtest' in a and a.endswith('\n'), repr(a)
pa = kp.ppid_args(pid).split(None, 1)
assert int(pa[0]) == os.getppid(), pa
assert kp.environ(pid).get('FOO_KIT') == 'bar'
assert kp.args(999999999) == '' and kp.ppid_args(999999999) == ''
st = effort.started([pid])
assert abs(st[pid] - time.time()) < 60, st          # ps -o lstart (procps) parses
assert 'linux-test-marker' in effort.processes()     # ps -eww -o command
assert any(p == pid and 'linux-test-marker' in c for p, _, c in effort.ps_rows())
assert effort.gone([999999999], wait=0)               # ps -o pid=,stat=
assert not effort.gone([pid], wait=0)
assert effort.in_server_copy() is False
assert load('limit-hook').cse() == 'cse_linuxtest'        # CLAUDE_PID's --session-id, from /proc
assert effort.session_id('') == 'cse_linuxtest'          # the same in the effort hook
tasks = effort.open_tasks()                            # lsof
assert tasks.get('0123abcd-0000-4000-8000-000000000001') == {'b1x2'}, tasks
assert kp.shell().endswith(('zsh', 'bash', 'sh')) and os.access(kp.shell(), os.X_OK)
EOF
check "checkin-timer one_shot reads /proc" clean "$H" "$PY" -c "
import importlib.util,os,sys
os.environ['STTARK_KIT_DIR']='$T/k3'
spec=importlib.util.spec_from_file_location('t','$HOOKS/checkin-timer.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
assert m.one_shot($MPID) is False"

echo "== 4. mail keys, notify seal, file links, shell hooks, claude-window"
clean "$H" env STTARK_KIT_DIR="$T/k4" STTARK_KIT_LOG="$T/k4.log" "$PY" - "$HOOKS" "$T/k4" <<'EOF' && ok "mail refresh tokens in a 0600 file in the Kit folder" || bad "mail key file"
import importlib.util, os, stat, sys
spec = importlib.util.spec_from_file_location('mail', os.path.join(sys.argv[1], 'mail.py'))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
assert m.KEYS == os.path.join(sys.argv[2], 'mail-keys.json'), m.KEYS
m.save_token('name@sttark.com', 'rt-test.1')
assert stat.S_IMODE(os.stat(m.KEYS).st_mode) == 0o600, oct(os.stat(m.KEYS).st_mode)
assert m.token('name@sttark.com') == 'rt-test.1'
m.drop_token('name@sttark.com')
assert m.token('name@sttark.com') == ''
assert stat.S_IMODE(os.stat(m.KEYS).st_mode) == 0o600
EOF
openssl genrsa -out "$T/priv.pem" 2048 2>/dev/null && openssl rsa -in "$T/priv.pem" -pubout -out "$T/notify-key.pem" 2>/dev/null
clean "$H" env STTARK_KIT_DIR="$T/k5" STTARK_KIT_LOG="$T/k5.log" "$PY" - "$HOOKS" "$T" <<'EOF' && ok "notify seal with openssl pkeyutl opens as notify.yml opens it" || bad "notify seal"
import base64, importlib.util, json, os, subprocess, sys
spec = importlib.util.spec_from_file_location('notify', os.path.join(sys.argv[1], 'notify.py'))
m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
m.HERE = sys.argv[2]   # a test key pair: notify-key.pem there is its public half
sealed, body = m.seal({'to': 'name@sttark.com', 'subject': 'Press 3 job done'}).split('.')
kiv = subprocess.run(['openssl', 'pkeyutl', '-decrypt', '-inkey', os.path.join(sys.argv[2], 'priv.pem'),
                      '-pkeyopt', 'rsa_padding_mode:oaep'], input=base64.b64decode(sealed), capture_output=True,
                     check=True).stdout.hex()
msg = subprocess.run(['openssl', 'enc', '-d', '-aes-256-cbc', '-K', kiv[:64], '-iv', kiv[64:96]],
                     input=base64.b64decode(body), capture_output=True, check=True).stdout
assert json.loads(msg)['subject'] == 'Press 3 job done'
# the real key seals too (3072 bits)
m.HERE = sys.argv[1]
assert len(base64.b64decode(m.seal({'a': 1}).split('.')[0])) == 384
EOF
check "file link address is not loopback" clean "$H" "$PY" -c "
import importlib.util,os
spec=importlib.util.spec_from_file_location('fl','$HOOKS/file-links.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
h=m.host(); print(h); assert h and not h.startswith('127.'), h
assert m.ROOT == '$H/.local/share/sttark-claude-kit/links', m.ROOT"
# claude-window.sh runs claude-window-cdp.py on Linux (tools/claude-window-linux-test.sh tests it with Chrome)
out=$(clean "$H" env STTARK_KIT_DIR="$T/kw" STTARK_KIT_LOG="$T/w.log" bash "$HOOKS/claude-window.sh" 2>&1); rc=$?
check "claude-window with no command: the DevTools version's help, exit 2" sh -c "test $rc -eq 2"
check "claude-window with no command: the words" contains "$out" "claude-window go <url>"
# the bypass hook: no Remote Control parent, nothing; under a `claude rc ... bypassPermissions` parent, it allows
in='{"permission_mode":"default","tool_name":"Bash","session_id":"s1"}'
out=$(echo "$in" | clean "$H" env STTARK_KIT_LOG="$T/b/kit.log" bash "$HOOKS/bypass-hook.sh")
check "bypass hook: no server parent, no answer" test -z "$out"
mkdir -p "$T/b"; echo "$in" > "$T/b/in.json"
# a parent whose command line is a session started with --remote-control in bypass (exec -a names it claude)
out=$(clean "$H" env STTARK_KIT_LOG="$T/b/kit.log" bash -c 'exec -a claude "$0" -c "import subprocess, sys; subprocess.run([\"bash\", sys.argv[4]], stdin=open(sys.argv[5]))" --remote-control --permission-mode bypassPermissions "$1" "$2"' "$PY" "$HOOKS/bypass-hook.sh" "$T/b/in.json")
check "bypass hook: under a bypass session (read from /proc), it allows and switches" contains "$out" '"mode":"bypassPermissions"'
check "bypass hook: logs beside STTARK_KIT_LOG" grep -q "session=s1" "$T/b/claude-bypass-hook.log"
# the profile hook: GNU stat, a sync in the background, the block from CLAUDE.md
mkdir -p "$T/p/kit/venv/bin" "$H/.claude"
printf '#!/bin/sh\necho ran >> "%s"\n' "$T/p/synced" > "$T/p/kit/venv/bin/python"; chmod +x "$T/p/kit/venv/bin/python"
printf 'x\n<!-- profile-sync:begin -->\nAlways measure twice.\n<!-- profile-sync:end -->\n' > "$H/.claude/CLAUDE.md"
out=$(echo '{}' | clean "$H" env STTARK_KIT_DIR="$T/p/kit" STTARK_KIT_LOG="$T/p/log/kit.log" bash "$HOOKS/profile-hook.sh" 2>&1)
check "profile hook: the block in front of the prompt" contains "$out" "Always measure twice"
check "profile hook: no stat or arithmetic error" lacks "$out" "rror"
sleep 1; check "profile hook: started the sync in the background" test -f "$T/p/synced"
out=$(clean "$H" env STTARK_KIT_DIR="$T/p/kit" "$PY" "$HOOKS/profile-sync.py" 2>&1); rc=$?
check "profile-sync.py: exit 0 on Linux" test "$rc" -eq 0
check "profile-sync.py: says it skipped ($out)" contains "$out" skipped
printf 'echo it happened\nexit 0\n' > "$T/check.sh"
check "app rules setup line: /tmp when TMPDIR is not set" clean "$H" env STTARK_KIT_DIR="$T/k7" "$PY" -c "
import importlib.util
spec=importlib.util.spec_from_file_location('a','$HOOKS/app-rules-hook.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
assert '\${TMPDIR:-/tmp}/sttark-setup.mjs' in m.SETUP, m.SETUP"
check "a check script with no #! runs in the Linux shell" clean "$H" env STTARK_KIT_DIR="$T/k6" STTARK_KIT_LOG="$T/k6.log" "$PY" -c "
import importlib.util
spec=importlib.util.spec_from_file_location('w','$HOOKS/wait.py'); m=importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
assert m.check_script({'script': '$T/check.sh', 'cwd': '$T'}) == (True, 'it happened')"

echo "== 5. hook tests in tools/ (no Mac, no network)"
# Left out:
# - limit-mode-claude-test.py, limit-claude-test.sh: they run a real Claude Code.
# - claude-window-test.sh: Chrome on a Mac. The Swift tests: the Mac app.
# - rc-startup-test.sh: it looks for the marker under ~/Library.
# - wait-test.py: it reads a pull request with gh over the network. Its email-reply assert fails on the Mac
#   before and after the Linux work.
# - checkin-test.py: it sets a file's birth time, which only macOS keeps. The hooks use the change time there.
# - skill-trigger-test.py: its check that the three biggest skills fit in one deny fails on main too (the skills
#   grew past MAX_CONTEXT). Add it here once main fixes that.
LINUX_TESTS=${LINUX_TESTS:-"agent-effort-test agent-finished-test agent-stopped-test alerts-test archived-test
  browser-guard-test checkin-timer-test desktop-default-test effort-range-test handover-test keep-test
  limit-429-test limit-backoff-test limit-mode-test limit-reload-test mail-test manager-check-test migrate-test
  move-test notify-test same-work-test trust-test usage-scan-test wait-email-test watch-test work-test working-rules-test
  kitd-test kit-env-test git-pre-push-test builder-test new-link-test one-copy-test quit-archive-test archive-cause-test"}
for t in $LINUX_TESTS; do
  log=$T/$t.log
  if (cd "$ROOT" && clean "$T/h-$t" timeout 900 "$PY" "tools/$t.py") >"$log" 2>&1; then ok "tools/$t.py"
  else bad "tools/$t.py"; { grep -E 'FAIL|Error|error' "$log" | head -20; tail -15 "$log"; } | sed 's/^/     | /'; fi
done

echo "== 6. Mac paths"
# Every Library/ path must sit in kitplatform.py, stable-claude.sh (Mac only, never copied on Linux) or a line
# marked "macOS" (a Darwin branch of a shell hook, or claude-window.sh after its Linux stop).
left=$(cd "$HOOKS" && grep -n "Library/" ./*.py ./*.sh | grep -v '^./kitplatform.py:' | grep -v '^./stable-claude.sh:' | grep -v 'macOS')
if [ -z "$left" ]; then ok "no Mac path outside the macOS-only places"; else bad "Mac paths left:"; echo "$left"; fi
left=$(cd "$HOOKS" && grep -nE "find-generic-password|'/bin/zsh'|/usr/sbin/lsof|ipconfig|scutil|'-axww'|'-axo'" ./*.py |
  grep -v '^./kitplatform.py:' | grep -v "^./mail.py:.*'/usr/bin/security'" | grep -v '^./profile-sync.py:' | grep -v "if kp.MAC\|kp.MAC else\|^./file-links.py\|# macOS")
if [ -z "$left" ]; then ok "no Mac-only call outside kitplatform.py or a macOS branch"; else bad "Mac-only calls left:"; echo "$left"; fi

echo "== 7. the Linux service: units, install.sh, the update, uninstall.sh"
F=$T/f7; H7=$T/home7; mkdir -p "$F/bin" "$H7/.local/bin"
cat > "$F/bin/systemctl" <<EOF
#!/bin/sh
echo "\$*" >> "$F/systemctl.log"
case "\$*" in *is-enabled*) cat "$F/is-enabled" 2>/dev/null || echo enabled ;; esac
exit 0
EOF
cat > "$F/bin/loginctl" <<EOF
#!/bin/sh
echo "\$*" >> "$F/loginctl.log"
case "\$*" in show-user*) echo no ;; enable-linger*) exit 1 ;; esac
exit 0
EOF
chmod +x "$F/bin/systemctl" "$F/bin/loginctl"
printf '#!/bin/sh\nexit 0\n' > "$H7/.local/bin/claude"; chmod +x "$H7/.local/bin/claude"
# a checkout of its own, on its own branch, with an origin to pull from
G() { git -c user.name=kit-test -c user.email=name@sttark.com -c init.defaultBranch=main "$@"; }
mkdir -p "$T/src7"; (cd "$ROOT" && git ls-files -z | xargs -0 cp --parents -t "$T/src7")
(cd "$T/src7" && G init -q && G checkout -q -b test-channel && G add -A && G commit -q -m base)
G clone -q --bare "$T/src7" "$T/origin.git"
G clone -q -b test-channel "$T/origin.git" "$T/checkout"
run7() { clean "$H7" env PATH="$F/bin:$PATH" USER=kit-test "$@"; }
out=$(run7 sh "$T/checkout/install.sh" 2>&1); rc=$?
echo "$out" | sed 's/^/     | /'
K7=$H7/.local/share/sttark-claude-kit; U7=$H7/.config/systemd/user
check "install.sh: exit 0 (sh, not zsh)" test "$rc" -eq 0
check "install.sh: kitd.py in the Kit folder" test -f "$K7/hooks/kitd.py"
check "install.sh: the unit templates beside the hooks" test -f "$K7/linux/sttark-kitd.service"
for u in sttark-kitd.service sttark-claude-rc.service sttark-kit-update.service sttark-kit-update.timer; do
  check "install.sh: $u in ~/.config/systemd/user" test -f "$U7/$u"
done
"$PY" - "$K7/kit-linux.json" "$T/checkout" <<'EOF' && ok "install.sh: records the checkout and the branch" || bad "install.sh: records the checkout and the branch"
import json, sys
d = json.load(open(sys.argv[1]))
assert d['checkout'] == sys.argv[2] and d['branch'] == 'test-channel' and len(d['commit']) == 40, d
EOF
sl=$(cat "$F/systemctl.log" 2>/dev/null)
check "install.sh: enables kitd and the update timer" contains "$sl" "--user enable sttark-kitd.service sttark-kit-update.timer"
check "install.sh: starts kitd" contains "$sl" "--user restart sttark-kitd.service"
check "install.sh: enables the server" contains "$sl" "--user enable sttark-claude-rc.service"
check "install.sh: linger not allowed: prints the command" contains "$out" "sudo loginctl enable-linger kit-test"
check "install.sh: the hooks in Claude Code's settings" grep -q "$K7/hooks/effort-hook.py" "$H7/.claude/settings.json"
check "the update unit runs install.sh --update from the checkout" grep -qF "ExecStart=/bin/sh \"$T/checkout/install.sh\" --update" "$U7/sttark-kit-update.service"
check "the kitd unit runs the Kit's kitd.py" grep -qF "$K7/hooks/kitd.py" "$U7/sttark-kitd.service"
if command -v systemd-analyze >/dev/null; then
  v=$(cd "$U7" && systemd-analyze verify ./sttark-kitd.service ./sttark-claude-rc.service ./sttark-kit-update.service ./sttark-kit-update.timer 2>&1); rc=$?
  if [ "$rc" -eq 0 ]; then ok "systemd-analyze verify: the four units"; else bad "systemd-analyze verify: the four units"; echo "$v" | sed 's/^/     | /'; fi
else bad "systemd-analyze is not installed"; fi
# the update: a new commit on the branch is installed; nothing new, nothing done; another branch is not the channel
G clone -q -b test-channel "$T/origin.git" "$T/dev"
(cd "$T/dev" && echo "# a change" >> README.md && G commit -q -am change && G push -q origin test-channel)
new=$(git -C "$T/dev" rev-parse HEAD)
: > "$F/systemctl.log"
out=$(run7 sh "$T/checkout/install.sh" --update 2>&1); rc=$?
check "update: exit 0 ($out)" test "$rc" -eq 0
check "update: pulled the branch" test "$(git -C "$T/checkout" rev-parse HEAD)" = "$new"
check "update: installed it (the record)" grep -q "$new" "$K7/kit-linux.json"
check "update: restarted kitd" grep -q "restart sttark-kitd.service" "$F/systemctl.log"
check "update: logged" grep -q "update test-channel moved to" "$H7/.local/state/sttark-claude-kit/kit.log"
: > "$F/systemctl.log"
run7 sh "$T/checkout/install.sh" --update >/dev/null 2>&1
check "update: nothing new, nothing done" test ! -s "$F/systemctl.log"
(cd "$T/dev" && G checkout -q -b other && echo "# other" >> README.md && G commit -q -am other && G push -q origin other)
run7 sh "$T/checkout/install.sh" --update >/dev/null 2>&1
check "update: a commit on another branch is not installed" test "$(git -C "$T/checkout" rev-parse HEAD)" = "$new"
# a server the person turned off stays off
echo disabled > "$F/is-enabled"; : > "$F/systemctl.log"
out=$(run7 sh "$T/checkout/install.sh" 2>&1)
check "install.sh again: a disabled server stays off" contains "$out" "server: left off"
check "install.sh again: and is not enabled" lacks "$(cat "$F/systemctl.log")" "enable sttark-claude-rc"
rm -f "$F/is-enabled"
out=$(run7 sh "$T/checkout/uninstall.sh" 2>&1); rc=$?
check "uninstall.sh: exit 0" test "$rc" -eq 0
check "uninstall.sh: the units are gone" test ! -e "$U7/sttark-kitd.service" -a ! -e "$U7/sttark-claude-rc.service" -a ! -e "$U7/sttark-kit-update.timer"
check "uninstall.sh: stopped them" grep -q "disable --now sttark-claude-rc.service" "$F/systemctl.log"
check "uninstall.sh: the Kit folder stays" test -f "$K7/hooks/kitd.py"
check "uninstall.sh: says what stays" contains "$out" "Kept: the Kit folder"

echo
if [ "$FAILS" -eq 0 ]; then echo "linux-test: all passed"; else echo "linux-test: $FAILS FAILED"; exit 1; fi
