#!/bin/zsh
# Tests the update that installs by itself and claude-kit-update (Resources/hooks/kit-update.py), with the real
# Sources/Update.swift in a stand-in app (tools/update-test/main.swift) that has its own ID, settings and folder.
# The installed Kit, its settings and its log are not touched, and nothing is published: each release is a zip and a
# feed file on disk, and GitHub as gh shows it is a script.
# The cases run at the same time, each in its own folder with its own app ID. UPDATE_SWIFT=<file> tests another
# Update.swift, such as an older one.
set -u
cd "$(dirname "$0")/.."
ALL=$(mktemp -d)
swiftc -O -swift-version 5 ${UPDATE_SWIFT:-Sources/Update.swift} tools/update-test/main.swift -o $ALL/bin || exit 1

cat > $ALL/gh <<'G'
#!/bin/zsh
# GitHub as the files in $GHDIR say: latest (a version), runs.json; the commit c<n> has n commits up to it. asked: it was read
: > $GHDIR/asked
case "$*" in
  *releases/latest*) [[ -f $GHDIR/latest ]] || { echo "gh: Not Found (HTTP 404)" >&2; exit 1; }
    echo "{\"tag_name\":\"v$(<$GHDIR/latest)\",\"published_at\":\"$(date -u -r $GHDIR/latest +%Y-%m-%dT%H:%M:%SZ)\"}";;
  "run list"*) cat $GHDIR/runs.json;;
  *commits\?sha=*) a="$*"; a=${a##*sha=c}; n=${a%%&*}
    echo "Link: <https://api.github.com/x?sha=c$n&per_page=1&page=2>; rel=\"next\", <https://api.github.com/x?sha=c$n&per_page=1&page=$n>; rel=\"last\"";;
  *) echo "gh stand-in: $*" >&2; exit 1;;
esac
G
chmod +x $ALL/gh

ok() { if eval "$2"; then echo "PASS  $1"; else echo "FAIL  $1"; fi }
# until <seconds> <condition>: wait until it is true
until_true() { local i; for ((i = 0; i < $1 * 5; i++)); do eval "$2" && return 0; sleep 0.2; done; return 1; }
# the time of the first log line with these words
at() { awk "/$1/{print \$1; exit}" $L; }

# make <folder> <build> <id>: a stand-in SttarkClaudeKit.app with that build number, ad hoc signed with that ID
make() {
  local A=$1/SttarkClaudeKit.app
  mkdir -p $A/Contents/MacOS $A/Contents/Resources/hooks && cp $ALL/bin $A/Contents/MacOS/SttarkClaudeKit
  echo "# hooks of build $2" > $A/Contents/Resources/hooks/a-hook.py
  cat > $A/Contents/Info.plist <<P
<?xml version="1.0" encoding="UTF-8"?><plist version="1.0"><dict>
<key>CFBundleIdentifier</key><string>$3</string><key>CFBundleExecutable</key><string>SttarkClaudeKit</string>
<key>CFBundleVersion</key><string>$2</string><key>CFBundleShortVersionString</key><string>1.$2</string>
<key>LSUIElement</key><true/></dict></plist>
P
  codesign --force --sign - --identifier $3 $A 2>/dev/null
}
# feed <kind>: what GitHub tells the app from now on
#   new: version 1.2. same: 1.1, which runs. foreign: 1.2 not signed like this app. broken: 1.2 with no file to
#   download. limited: no release, because this address read GitHub too often
feed() {
  local url=file://$R/$1.zip v=1.2 id=$ID
  case $1 in
    limited) echo '{"message":"API rate limit exceeded for 203.0.113.7."}' > $R/feed.tmp; mv $R/feed.tmp $R/feed.json; return;;
    same) v=1.1;; foreign) id=com.example.not-sttark;;
  esac
  if [[ $1 == new || $1 == foreign ]]; then
    make $R/$1 2 $id; (cd $R/$1 && ditto -c -k --keepParent SttarkClaudeKit.app $R/$1.zip)
  fi
  echo "{\"tag_name\":\"v$v\",\"assets\":[{\"name\":\"SttarkClaudeKit.zip\",\"browser_download_url\":\"$url\"}]}" > $R/feed.tmp
  mv $R/feed.tmp $R/feed.json
}
# setup <case> <feed> [extra json]: build 1 in its own folder, not started
setup() {
  R=$ALL/$1; L=$R/log; ID=com.sttark.kit-update-test-$$-$1
  mkdir -p $R/gh; touch $L; make $R 1 $ID; feed $2
  echo 1.1 > $R/gh/latest; echo '[]' > $R/gh/runs.json
  echo "{\"feed\":\"file://$R/feed.json\",\"log\":\"$L\"${3:-}}" > $R/test.json
}
start() { $R/SttarkClaudeKit.app/Contents/MacOS/SttarkClaudeKit 2>/dev/null & disown 2>/dev/null; until_true 30 'grep -q "started 1.1" $L'; }
stop() {
  pkill -f "$R/SttarkClaudeKit.app/"; until_true 10 '! pgrep -qf "$R/SttarkClaudeKit.app/"'
  defaults delete $ID >/dev/null 2>&1
}

# ---- the update that installs by itself: the app looks 1 second after it starts ----

by_itself_new() {
  setup by-itself-new new; touch $R/busy; start; sleep 4; date +%s > $R/free; rm $R/busy
  until_true 30 'grep -q "started 1.2" $L'
  ok "by itself: waits while the menu is open" '[[ $(at downloading) -ge $(<$R/free) ]]'
  ok "by itself: installs, and the new version starts" 'grep -q "update: downloading 1.2 by itself$" $L && grep -q "update: installed 1.2, restarting" $L && grep -q "started 1.2" $L'
  ok "by itself: no notice" '! grep -q notice: $L'
}
by_itself_foreign() {
  setup by-itself-foreign foreign ',"recheck":5'; start; until_true 30 'grep -q "check again" $L'; sleep 2
  ok "by itself, not signed by Sttark: fails, with one notice and no dialog" 'grep -q "update failed: The download isn.t signed by Sttark" $L && [[ $(grep -c "notice: Sttark Claude Kit 1.2 didn.t install" $L) == 1 ]]'
  ok "by itself, not signed by Sttark: no second try" '[[ $(grep -c "downloading" $L) == 1 ]]'
  ok "by itself, not signed by Sttark: still the old version" '[[ $(defaults read $R/SttarkClaudeKit.app/Contents/Info CFBundleVersion) == 1 ]]'
}
by_itself_same() {
  setup by-itself-same same; start; sleep 4
  ok "by itself, the same version: does nothing" '! grep -q downloading $L'
}

# ---- claude-kit-update: the app looks only when it is asked ----

# app <case> <feed> [extra json]
app() { setup $1 $2 ",\"firstCheck\":3600,\"retryBusy\":3600${3:-}"; }
# ask [arguments]: the command, its words in $O and its exit code in $X
ask() {
  O=$(GHDIR=$R/gh STTARK_GH=$ALL/gh STTARK_KIT_DIR=$R/kit STTARK_UPDATE_ANSWER=${ANSWER:-30} STTARK_UPDATE_EVERY=0.5 \
    /usr/bin/python3 Resources/hooks/kit-update.py "$@" 2>&1); X=$?
  echo "      claude-kit-update $* ($X): ${O//$'\n'/ | }"
}
left() { ok "$1: leaves no request" '[[ -z "$(ls $R/kit/update-requests 2>/dev/null)" ]]'; }
run_is() { echo "[{\"status\":\"$2\",\"conclusion\":\"$3\",\"headSha\":\"c$1\",\"url\":\"https://github.com/run/$1\"}]" > $R/gh/runs.json; }

ask_new() {
  app ask-new new; start; ask
  ok "a new version: installs, restarts and says that it runs" '[[ $X == 0 && $O == "1.2 runs on this Mac (before: 1.1)." ]] && grep -q "started 1.2" $L'
  ok "a new version: no notice" '! grep -q notice: $L'
  left "a new version"
}
ask_none() {
  app ask-none same; start; ask
  ok "nothing new: says so" '[[ $X == 0 && $O == "Nothing new: 1.1 is the newest version, and it runs on this Mac." ]] && ! grep -q downloading $L'
  ask v1.1
  ok "a version that runs already: says so" '[[ $X == 0 && $O == "1.1 runs on this Mac already." ]]'
  ask latest
  ok "a word that is no version: refused" '[[ $X == 2 && $O == *"a version is 1.<number>"* ]]'
  left "nothing new"
}
ask_later() {
  app ask-later same; run_is 2 in_progress ""; start
  # the release comes after the app found nothing and the command looked on GitHub; GitHub gives the app its older answer for 3 seconds more
  (until_true 60 '[[ -f $R/gh/asked ]]'; echo 1.2 > $R/gh/latest; sleep 3; feed new) &
  ask 1.2
  ok "a version that comes later: waits for it, then installs it" '[[ $X == 0 && $O == "1.2 runs on this Mac, "*" seconds after its release (before: 1.1)." ]]'
  left "a version that comes later"
}
ask_never() {
  app ask-never same; run_is 1 completed success; start; ask 1.2 --limit 0.05
  ok "a version that never comes: says so at the time limit" '[[ $X == 1 && $O == "Release 1.2 did not come in 0.05 minutes. GitHub'"'"'s latest release is 1.1. No release workflow ran for it."* ]]'
  run_is 2 in_progress ""; ask 1.2 --limit 0.05
  ok "a version that never comes: says that its workflow runs" '[[ $X == 1 && $O == *"still runs: https://github.com/run/2" ]]'
  run_is 2 completed failure; ask 1.2
  ok "its workflow failed: says so at once, with the link" '[[ $X == 1 && $O == "Release 1.2 did not come: its workflow failed. https://github.com/run/2" ]]'
  rm $R/gh/latest; ask 1.2 --limit 0.05
  ok "GitHub does not answer gh: says so" '[[ $X == 1 && $O == *"GitHub did not answer: gh: Not Found"* ]]'
  left "a version that never comes"
}
ask_busy() {
  app ask-busy new; touch $R/busy; start
  (until_true 20 'grep -rqs "\"busy\"" $R/kit/update-requests'; sleep 3; date +%s > $R/free; rm $R/busy) &
  ask
  ok "the person uses the app: says so, waits, then installs" '[[ $X == 0 && $O == "The person uses the Kit'"'"'s menu or window. The app installs 1.2 when they are done."*"1.2 runs on this Mac (before: 1.1)." ]]'
  ok "the person uses the app: nothing starts before they are done" '[[ -s $R/free && $(at downloading) -ge $(<$R/free) ]]'
  left "the person uses the app"
}
ask_busy_long() {
  app ask-busy-long new; touch $R/busy; start; ask --limit 0.05
  ok "the person uses it past the time limit: says so" '[[ $X == 1 && $O == *"still uses"*"1.2 is not installed yet"* ]] && ! grep -q downloading $L'
  left "the person uses it past the time limit"
}
ask_failed() {
  app ask-failed foreign; start; ask
  ok "not signed by Sttark: fails and says why" '[[ $X == 1 && $O == "1.2 did not install: The download isn'"'"'t signed by Sttark, so it wasn'"'"'t installed." ]]'
  ok "not signed by Sttark: the old version still runs" 'pgrep -qf $R/SttarkClaudeKit.app/ && [[ $(defaults read $R/SttarkClaudeKit.app/Contents/Info CFBundleVersion) == 1 ]]'
  feed broken; ask
  ok "a failed install: says why, and the 6 hours do not stop a request" '[[ $X == 1 && $O == "1.2 did not install: The download failed"* ]]'
  feed new; ask
  ok "a version that failed before: installs when asked" '[[ $X == 0 && $O == "1.2 runs on this Mac (before: 1.1)." ]]'
  left "a failed install"
}
ask_limited() {
  app ask-limited limited; start; ask
  ok "GitHub gives the app no release: an error, not \"nothing new\"" '[[ $X == 1 && $O == "GitHub gave no release: API rate limit exceeded"* ]]'
  left "GitHub gives the app no release"
}
ask_off() {
  app ask-off new; ANSWER=3 ask
  ok "the app does not run: says so" '[[ $X == 1 && $O == "The Kit app did not answer in 3 seconds, so it does not run on this Mac"* ]]'
  left "the app does not run"
  (until_true 20 '[[ -n "$(ls $R/kit/update-requests 2>/dev/null)" ]]'; start) &
  ask
  ok "the app starts after the request: the request is not lost" '[[ $X == 0 && $O == "1.2 runs on this Mac (before: 1.1)." ]]'
}
ask_two() {
  app ask-two new
  (until_true 20 '[[ $(ls $R/kit/update-requests 2>/dev/null | grep -c "json$") == 2 ]]'; start) &
  (ask; echo "$X $O" > $R/first) & ask; until_true 20 '[[ -s $R/first ]]'
  ok "two requests at once: one install, and each gets its answer" '[[ $X == 0 && $O == "1.2 runs"* && $(<$R/first) == "0 1.2 runs"* && $(grep -c downloading $L) == 1 ]]'
  left "two requests at once"
}
ask_old_hooks() {
  app ask-old-hooks new ',"keepHooks":true'; mkdir -p $R/kit/hooks; echo "# old" > $R/kit/hooks/a-hook.py; start; ask
  ok "the hooks folder is not the new one: an error" '[[ $X == 1 && $O == "1.2 runs, but these files in "*" are not its own: a-hook.py" ]]'
  left "the hooks folder is not the new one"
}

CASES=(by_itself_new by_itself_foreign by_itself_same ask_new ask_none ask_later ask_never ask_busy ask_busy_long
       ask_failed ask_limited ask_off ask_two ask_old_hooks)
for c in $CASES; do ($c; stop) > $ALL/$c.out 2>&1 & done; wait
for c in $CASES; do cat $ALL/$c.out; grep -q FAIL $ALL/$c.out && sed 's/^/      log: /' $ALL/${c//_/-}/log; done
pass=$(cat $ALL/*.out | grep -c "^PASS"); fail=$(cat $ALL/*.out | grep -c "^FAIL")
for a in $ALL/*/SttarkClaudeKit.app $ALL/*/*/SttarkClaudeKit.app; do /System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister -u $a 2>/dev/null; done
rm -rf $ALL $(getconf DARWIN_USER_TEMP_DIR)com.sttark.kit-update-test-$$-*(N)   # and where the app unpacked each download
rm -f $(eval echo ~$(id -un))/Library/Preferences/com.sttark.kit-update-test-$$-*.plist(N)   # `defaults delete` leaves an empty file
echo "$pass passed, $fail failed"
[[ $fail == 0 && $pass -ge ${#CASES} ]]
