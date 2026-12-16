#!/bin/bash
# Tests claude-window on Linux (claude-window.sh -> claude-window-cdp.py) against a real Chrome, on copies: a temp Kit
# folder and log (STTARK_KIT_DIR, STTARK_KIT_LOG), so the Kit's Chrome it starts has a throwaway profile, and a small
# web server on 127.0.0.1 for the pages. Runs in the Linux Kit workflow; never run it on a Mac. It starts its own
# Xvfb on CW_TEST_DISPLAY (:50 unless given; it refuses a display that runs already, so it never touches the server's
# remote desktop), names it to claude-window with STTARK_KIT_DISPLAY, and runs every command with no DISPLAY, as a
# session has none. With ratpoison installed it runs ratpoison there, as on the remote desktop.
# STTARK_CHROME and STTARK_CHROME_ARGS pass through (a runner may need --no-sandbox).
#
# It checks: two sessions get two windows (page targets) of their own; go, url, text and js work and print what the
# Mac prints; an agent of a session gets its own window; a second session cannot move or read the first one's page;
# done gives the window back blank, and the next session takes it with no new window; agent-done gives back only that
# agent's window; cleanup gives back the window of a session whose process ended; a tab closed under its owner is
# replaced with a note; close-window closes them all. Chrome starts on the configured display. With xdotool: show
# brings the session's window to the front (ratpoison's current window, else the focused window), prints the line
# for the person and sends the notice (dry); show with no page fails. `claude-window chrome`, the start of the
# remote desktop's unit, waits while the Kit's Chrome runs. click gives a trusted click (event.isTrusted true, where a
# js click gives false) on a button it scrolls to, prints what it clicked and never an input's value, fails on no
# match and on a hidden match, and clicks at x y.
# Prints each case; exits 1 if any fails.
set -u
HERE=$(cd "$(dirname "$0")" && pwd)
CW="$HERE/../Resources/hooks/claude-window.sh"
T=$(mktemp -d)
export STTARK_KIT_DIR="$T/kit" STTARK_KIT_LOG="$T/log"
unset CLAUDE_CODE_SESSION_ID CLAUDE_PID CLAUDE_WINDOW_AGENT STTARK_WINDOW_DRY STTARK_KIT_XAUTHORITY STTARK_KIT_CHROME_UNIT
export STTARK_NOTIFY_DRY=1 STTARK_KIT_REMOTE=test-server   # show's notice is never sent
mkdir -p "$T/www" "$STTARK_KIT_DIR"
echo '{"reach": {"ways": ["email"], "email": "name@sttark.com"}}' > "$STTARK_KIT_DIR/state.json"   # show's notice: dry email
failed=0
check() {  # check <name> <ok: 0 or 1> [detail]
  if [ "$2" = 0 ]; then echo "ok    $1"; else echo "FAIL  $1  -- ${3:-}"; failed=$((failed + 1)); fi
}
is() { [ "$1" = "$2" ] && echo 0 || echo 1; }
has() { case $1 in *"$2"*) echo 0 ;; *) echo 1 ;; esac; }

TD=${CW_TEST_DISPLAY:-:50}
[ -e "/tmp/.X${TD#:}-lock" ] && { echo "display $TD runs already: pick a free one with CW_TEST_DISPLAY"; exit 2; }
Xvfb "$TD" -screen 0 1280x800x24 >/dev/null 2>&1 & XVFB=$!
for i in $(seq 50); do [ -S "/tmp/.X11-unix/X${TD#:}" ] && break; sleep 0.1; done
export DISPLAY=$TD STTARK_KIT_DISPLAY=$TD   # DISPLAY for this test's own xdotool and ratpoison only
unset XAUTHORITY
RP=""
if command -v ratpoison >/dev/null; then
  printf 'startup_message off\nset msgwait 0\nset winname title\nescape F35\n' > "$T/rprc"
  ratpoison -f "$T/rprc" >/dev/null 2>&1 & RP=$!
  sleep 0.5
fi
for p in a b c d e f; do
  P=$(echo $p | tr a-z A-Z)
  printf '<!doctype html><title>Page %s</title><body><p>%s body text</p></body>\n' "$P" "$p" > "$T/www/$p.html"
done
cat > "$T/www/click.html" <<'HTML'
<!doctype html><title>Click</title><body style="margin:0">
<input id="pw" type="password" name="password" value="s3cret-not-shown" style="position:absolute;left:20px;top:20px;width:200px;height:30px">
<button id="far" style="position:absolute;left:40px;top:2400px;width:120px;height:40px">Sign in</button>
<button id="hid" style="display:none">Hidden</button>
<div style="height:3000px"></div>
<script>
window.got = [];
document.getElementById('far').addEventListener('click', function (e) { got.push('far:' + e.isTrusted) });
document.getElementById('pw').addEventListener('click', function (e) { got.push('pw:' + e.isTrusted) });
</script></body>
HTML
PORT=$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')
python3 -m http.server "$PORT" --bind 127.0.0.1 --directory "$T/www" >/dev/null 2>&1 & WEB=$!
sleep 0.5
U="http://127.0.0.1:$PORT"
finish() {
  CLAUDE_CODE_SESSION_ID=x zsh "$CW" close-window >/dev/null 2>&1
  pkill -f -- "--user-data-dir=$STTARK_KIT_DIR/claude-window-chrome" 2>/dev/null
  kill $WEB 2>/dev/null; [ -n "$RP" ] && kill $RP 2>/dev/null; kill $XVFB 2>/dev/null
  rm -rf "$T"
}
trap finish EXIT

as() {  # as <session> <agent or -> <pid or -> claude-window args...
  local s=$1 a=$2 p=$3 t0 rc; shift 3
  t0=$(date +%s)
  env -u DISPLAY CLAUDE_CODE_SESSION_ID="$s" ${a:+CLAUDE_WINDOW_AGENT=$a} ${p:+CLAUDE_PID=$p} zsh "$CW" "$@"; rc=$?
  [ $(( $(date +%s) - t0 )) -gt 5 ] && echo "slow  claude-window $* took $(( $(date +%s) - t0 )) s" >> "$T/slow"
  return $rc
}
pages() {  # the page targets the Kit's Chrome has open (a test may read DevTools; the guard stops sessions)
  local port; port=$(head -1 "$STTARK_KIT_DIR/claude-window-chrome/DevToolsActivePort")
  curl -s "http://127.0.0.1:$port/json/list" | python3 -c 'import json,sys; print(sum(1 for t in json.load(sys.stdin) if t["type"]=="page"))'
}
rec() { cat "$STTARK_KIT_DIR/claude-window-tabs/$1" 2>/dev/null | cut -d' ' -f1; }
ME=$$

out=$(as sessA "" $ME go "$U/a.html" 2>&1)
check 'session A: go prints the title and the address' "$(is "$out" "Page A
$U/a.html")" "$out"
check "the Kit's Chrome started with its profile in the Kit folder" "$(test -s "$STTARK_KIT_DIR/claude-window-chrome/DevToolsActivePort"; echo $?)"
check 'the first window was the spare one Chrome opened with: one page' "$(is "$(pages)" 1)" "$(pages)"
if command -v xdotool >/dev/null; then
  check "Chrome's window is on the configured display ($TD), though the session has no DISPLAY" "$( [ -n "$(xdotool search --class google-chrome 2>/dev/null; xdotool search --class chromium 2>/dev/null)" ]; echo $?)"
fi
DTP=$(head -1 "$STTARK_KIT_DIR/claude-window-chrome/DevToolsActivePort")
BOUND=$(ss -ltnH "sport = :$DTP" | awk '{print $4}' | sort -u | tr '\n' ' ')
check "DevTools listens on 127.0.0.1 only ($BOUND)" "$( [ -n "$BOUND" ] && [ -z "$(echo "$BOUND" | tr ' ' '\n' | grep -v '^$' | grep -v '^127\.0\.0\.1:')" ]; echo $?)" "$BOUND"
out=$(as sessB "" $ME go "$U/b.html" 2>&1)
check 'session B: go' "$(is "$out" "Page B
$U/b.html")" "$out"
check 'two sessions, two windows' "$(is "$(pages)" 2)" "$(pages)"
check 'two records, two targets' "$( [ -n "$(rec sessA)" ] && [ -n "$(rec sessB)" ] && [ "$(rec sessA)" != "$(rec sessB)" ]; echo $?)"
check 'session A: url is still its own page' "$(is "$(as sessA "" $ME url)" "Page A
$U/a.html")"
check 'session A: text' "$(has "$(as sessA "" $ME text)" 'a body text')"
check 'session A: text 3' "$(is "$(as sessA "" $ME text 3)" 'a b')"
check 'js: a number' "$(is "$(as sessA "" $ME js '1+1')" 2)"
check 'js: a list, as the Mac prints it' "$(is "$(as sessA "" $ME js '[1,"x",true]')" '1, x, true')"
check 'js: nothing is missing value' "$(is "$(as sessA "" $ME js 'undefined')" 'missing value')"
check 'js: a promise is awaited' "$(is "$(as sessA "" $ME js 'Promise.resolve(document.title)')" 'Page A')"
out=$(as sessA "" $ME js 'throw new Error("boom")' 2>&1); rc=$?
check 'js: an error fails with its message' "$( [ $rc = 1 ] && [ "$(has "$out" boom)" = 0 ]; echo $?)" "$rc $out"
as sessA "" $ME js >/dev/null 2>&1; rc=$?
check 'js with no code: usage, exit 2' "$(is $rc 2)"

out=$(as sessA ag1 $ME go "$U/c.html" 2>&1)
check "an agent of session A: its own window" "$( [ "$out" = "Page C
$U/c.html" ] && [ "$(pages)" = 3 ] && [ -n "$(rec sessA.ag1)" ]; echo $?)" "$out $(pages)"
check 'session A still has its page' "$(is "$(as sessA "" $ME url)" "Page A
$U/a.html")"

as sessB "" $ME go "$U/d.html" >/dev/null 2>&1
check 'session B moves only its own page' "$( [ "$(as sessB "" $ME url)" = "Page D
$U/d.html" ] && [ "$(as sessA "" $ME url)" = "Page A
$U/a.html" ]; echo $?)"
check "session B's js never runs in A's page" "$(is "$(as sessB "" $ME js 'document.title')" 'Page D')"

A=$(rec sessA)
out=$(as sessA "" $ME done)
check 'done: says so' "$(is "$out" "Closed this session's tab.")" "$out"
SP=$(ls "$STTARK_KIT_DIR/claude-window-spare")
check 'done: its record is gone, its window is a spare one' "$( [ ! -e "$STTARK_KIT_DIR/claude-window-tabs/sessA" ] && [ -n "$SP" ] && [ "$(echo "$SP" | wc -l)" = 1 ]; echo $?)" "$SP"
check 'done: the window stays open, blank' "$(is "$(pages)" 3)"
check 'done: the agent keeps its window' "$(is "$(as sessA ag1 $ME url)" "Page C
$U/c.html")"
out=$(as sessC "" $ME go "$U/b.html" 2>&1)
check 'the next session takes the spare window: no new window' "$( [ "$(rec sessC)" = "$SP" ] && [ "$(pages)" = 3 ]; echo $?)" "$(rec sessC) $SP $(pages)"
check 'and gets no page of the last one' "$(is "$(as sessC "" $ME js 'history.length')" 2)" "$(as sessC "" $ME js 'history.length')"
check 'the log says it was taken' "$(has "$(cat "$STTARK_KIT_LOG")" 'taken by a session from the spare ones')"

as x "" "" agent-done ag1
as sessC ag2 $ME go "$U/c.html" >/dev/null 2>&1
check 'an agent of session C has a window' "$( [ -n "$(rec sessC.ag2)" ]; echo $?)"
echo '{"hook_event_name": "SubagentStop", "session_id": "sessC", "agent_id": "ag2"}' | python3 "$HERE/../Resources/hooks/browser-guard.py"
check "the agent stopped (the guard's SubagentStop step, for real): its window goes back" "$( [ -z "$(rec sessC.ag2)" ] && [ -n "$(rec sessC)" ]; echo $?)"
check 'agent-done: the agent window goes back' "$( [ ! -e "$STTARK_KIT_DIR/claude-window-tabs/sessA.ag1" ] && [ -n "$(rec sessB)" ] && [ -n "$(rec sessC)" ]; echo $?)"

DEAD=$(sh -c 'echo $$')   # a process that has ended
as sessD "" $DEAD go "$U/a.html" >/dev/null 2>&1
check 'session D got a window' "$( [ -n "$(rec sessD)" ]; echo $?)"
as x "" "" cleanup
check "cleanup: the window of a session whose process ended goes back" "$( [ -z "$(rec sessD)" ] && [ -n "$(rec sessB)" ]; echo $?)"

B=$(rec sessB)
port=$(head -1 "$STTARK_KIT_DIR/claude-window-chrome/DevToolsActivePort")
curl -s "http://127.0.0.1:$port/json/close/$B" >/dev/null
out=$(as sessB "" $ME url 2>&1)
check 'a window closed under its owner: a new one, with a note' "$( [ "$(has "$out" 'had been closed')" = 0 ] && [ "$(rec sessB)" != "$B" ]; echo $?)" "$out"

CPID=$(ss -ltnpH "sport = :$DTP" | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2)   # the browser process: it listens
check "the Kit's Chrome main process found" "$( [ -n "$CPID" ]; echo $?)"
C=$(rec sessC)
kill -STOP "$CPID"
out=$(as sessC "" $ME url 2>&1); rc=$?
check 'Chrome that does not answer: the command fails with a note' "$( [ $rc = 1 ] && [ "$(has "$out" 'does not answer')" = 0 ]; echo $?)" "$rc $out"
check 'Chrome that does not answer: records and the port file kept' "$( [ "$(rec sessC)" = "$C" ] && [ -s "$STTARK_KIT_DIR/claude-window-chrome/DevToolsActivePort" ]; echo $?)"
kill -CONT "$CPID"
check 'Chrome answers again: the same page' "$(is "$(as sessC "" $ME url)" "Page B
$U/b.html")"
check 'and no second Chrome was started' "$(is "$(ps -eww -o args= | grep -F -- "--user-data-dir=$STTARK_KIT_DIR/claude-window-chrome" | grep -v -e '--type=' -e crashpad -e '^grep ' | wc -l | tr -d ' ')" 1)" "$(ps -eww -o pid=,args= | grep -F -- claude-window-chrome | grep -v -- --type= | cut -c1-160)"

if command -v xdotool >/dev/null; then
  if [ -n "$RP" ]; then front() { ratpoison -c 'windows %s %i' | awk '$1 == "*" {print $2}'; }
  else front() { xdotool getwindowfocus; }; fi
  fname() { xdotool getwindowname "$(front)" 2>/dev/null; }
  as sessS "" $ME go "$U/e.html" >/dev/null 2>&1
  as sessT "" $ME go "$U/f.html" >/dev/null 2>&1
  out=$(as sessS "" $ME show "Sign in to the test site" 2>&1)
  check "show: session S's window is in front${RP:+ (ratpoison)}" "$(has "$(fname)" 'Page E')" "$(fname) / $out"
  check 'show: prints the line for the person, with the address' "$( [ "$(has "$out" 'Sign in to the test site')" = 0 ] && [ "$(has "$out" 'Look in the Xpra window of test-server')" = 0 ]; echo $?)" "$out"
  check 'show: the notice went (dry)' "$(has "$out" 'Notice to the person: Email')" "$out"
  check 'show: the page title is back' "$(is "$(as sessS "" $ME url)" "Page E
$U/e.html")"
  as sessT "" $ME show >/dev/null 2>&1
  check "show: then session T's window is in front" "$(has "$(fname)" 'Page F')" "$(fname)"
  out=$(as sessQ "" $ME show 2>&1); rc=$?
  check 'show with no page: fails with a note' "$( [ $rc = 1 ] && [ "$(has "$out" 'no page to show')" = 0 ]; echo $?)" "$rc $out"
  as sessS "" $ME done >/dev/null 2>&1; as sessT "" $ME done >/dev/null 2>&1
else
  echo "skip  show: no xdotool"
fi

as sessK "" $ME go "$U/click.html" >/dev/null 2>&1
as sessK "" $ME js 'document.getElementById("far").click(); 1' >/dev/null
check 'a js click is not trusted (the reason for click)' "$(is "$(as sessK "" $ME js 'got.join()')" 'far:false')" "$(as sessK "" $ME js 'got.join()')"
out=$(as sessK "" $ME click '#far' 2>&1); rc=$?
check 'click: a trusted click on a button below the fold' "$( [ $rc = 0 ] && [ "$(as sessK "" $ME js 'got.join()')" = 'far:false,far:true' ]; echo $?)" "$rc $out / $(as sessK "" $ME js 'got.join()')"
check 'click: says what it clicked' "$(has "$out" 'Clicked button "Sign in" at')" "$out"
out=$(as sessK "" $ME click 'input[type=password]' 2>&1)
check 'click: a password field, by its type and name, never its value' "$( [ "$(has "$out" 'Clicked input type=password "password"')" = 0 ] && [ "$(has "$out$(cat "$STTARK_KIT_LOG")" 's3cret')" = 1 ]; echo $?)" "$out"
check 'click: the password field got a trusted click' "$(has "$(as sessK "" $ME js 'got.join()')" 'pw:true')"
out=$(as sessK "" $ME click '#nothing' 2>&1); rc=$?
check 'click: no match fails with a note' "$( [ $rc = 1 ] && [ "$(has "$out" 'Nothing on the page matches #nothing')" = 0 ]; echo $?)" "$rc $out"
out=$(as sessK "" $ME click '#hid' 2>&1); rc=$?
check 'click: a hidden match fails with a note' "$( [ $rc = 1 ] && [ "$(has "$out" 'has no size')" = 0 ]; echo $?)" "$rc $out"
as sessK "" $ME js 'scrollTo(0, 0); got = []; 1' >/dev/null
out=$(as sessK "" $ME click 100 35 2>&1); rc=$?
check 'click x y: a trusted click at that point' "$( [ $rc = 0 ] && [ "$(as sessK "" $ME js 'got.join()')" = 'pw:true' ] && [ "$(has "$out" 'Clicked input type=password')" = 0 ]; echo $?)" "$rc $out"
as sessK "" $ME click 10 >/dev/null 2>&1; rc=$?
check 'click with one number or no argument: usage, exit 2' "$( [ $rc = 2 ] && { as sessK "" $ME click >/dev/null 2>&1; [ $? = 2 ]; }; echo $?)"
as sessK "" $ME done >/dev/null 2>&1

env -u DISPLAY python3 "$HERE/../Resources/hooks/claude-window-cdp.py" chrome >/dev/null 2>&1 & CP=$!
sleep 3   # it must still be this program, waiting: not a second Chrome (exec) and not ended
check "claude-window chrome (a unit's start) waits while the Kit's Chrome runs, and starts no second one" "$(has "$(tr '\0' ' ' < /proc/$CP/cmdline 2>/dev/null)" 'claude-window-cdp.py chrome')" "$(tr '\0' ' ' < /proc/$CP/cmdline 2>/dev/null)"
kill $CP 2>/dev/null

out=$(as sessE "" $ME url 2>&1)
check 'no tab yet: a blank one, with a note' "$(has "$out" 'had no tab')" "$out"
check 'exists: true' "$(is "$(as x "" "" exists)" true)"
as x "" "" close-window
check 'close-window: no records left' "$( [ -z "$(find "$STTARK_KIT_DIR/claude-window-tabs" "$STTARK_KIT_DIR/claude-window-spare" -type f ! -name '.*')" ]; echo $?)"
check 'unknown command: exit 2' "$(as x "" "" nope >/dev/null 2>&1; is $? 2)"

cat "$T/slow" 2>/dev/null
[ $failed = 0 ] || { echo "--- the test log"; cat "$STTARK_KIT_LOG"; }
echo
[ $failed = 0 ] && echo "all passed (0 failed)" || echo "FAILED ($failed failed)"
[ $failed = 0 ]
