#!/bin/zsh
# claude-window: lets Claude use your signed-in Chrome without taking your screen.
#
# Each Claude Code session, and each agent that a session starts (a subagent or a fork), works in a Chrome window
# of its own, named "Claude", in your own profile. So sessions and agents that use the browser at the same time
# never take each other's front tab, and never move, read or close each other's pages. Opening, switching and
# closing tabs, and running JavaScript, leave Chrome behind whatever you're typing in; giving a tab its address by
# script brings Chrome forward, so this never does. A page that got a key or a click in the last 5 seconds can bring its
# window forward too (steady(), below); then it goes back at once. The one other step that brings a window forward is
# making one. So a window is made only when no spare one is there: a session or an agent that has finished gives its window back,
# blank, and the next one that needs a window takes it. A spare window that nobody takes for 30 minutes closes.
# When a window is made, the app you were in goes back in front at once, and the new window goes behind all your Chrome
# windows, so every other window stays where it was (the new window is in front for about a tenth of a second; the log
# says how long). A Claude window that you have in front is never closed and never given out.
#
#   claude-window go <url>      open a page in this session's tab, wait for it to load, print its title and URL
#   claude-window url           print the current title and URL
#   claude-window text [chars]  print the page's visible text (first 20000 characters unless given)
#   claude-window js '<code>'   run JavaScript in the page and print the result
#   claude-window done          close this session's page (when you're finished with the browser)
#
# Run by an agent, each command works in the agent's own window, with nothing to set, and done gives back only that
# window. What nobody gave back is taken back for you: an agent's window when the agent stops, and any window once
# its session's process ends or it goes unused for 30 minutes (Sttark Claude Kit runs `claude-window cleanup` every
# 30 seconds).
#
# Needs Chrome's View > Developer > Allow JavaScript from Apple Events.
#
# It talks to your own Chrome by its process id, so a Chrome that a test tool runs at the same time (Playwright,
# Puppeteer: started with --headless, --remote-debugging-…, --enable-automation or --user-data-dir) never gets
# the commands. Scripts that name "Google Chrome" go to whichever copy macOS picks, often the test one.
#
# For tests: STTARK_KIT_DIR and STTARK_KIT_LOG point it at a test folder and log, STTARK_WINDOW_NAME gives its
# windows another name than Claude (so a test never touches a session's windows), and STTARK_WINDOW_DRY=1 keeps it
# from making a window or starting Chrome (a command that needs a new window then fails). STTARK_WINDOW_CHROME=<process
# id> makes it work in that Chrome, one that the test started, and in no other.
set -uo pipefail
cmd=${1:-}
[[ -n $cmd ]] || { sed -n '2,24p' "$0" | sed 's/^# \{0,1\}//'; exit 2; }

# Who runs this command: a session, or one of its agents. An agent's commands run in the session's own process,
# with the session's environment, so nothing there tells one agent from the next. The Kit's browser guard
# (browser-guard.py, a PreToolUse hook) knows the agent of each command, and puts
# "export CLAUDE_WINDOW_AGENT=<agent id>; " in front of every command an agent runs. So a script that the agent
# runs works in the agent's window too. The key is the session, or "<session>.<agent>".
kit="${STTARK_KIT_DIR:-$HOME/Library/Application Support/SttarkClaudeKit}"
session=${CLAUDE_CODE_SESSION_ID:-${CLAUDE_PID:-terminal}}
agent_ok='^[A-Za-z0-9_-]{1,64}$'
agent=${CLAUDE_WINDOW_AGENT:-}
[[ $agent =~ $agent_ok ]] || agent=""
key="$session${agent:+.$agent}"
owner=session; [[ -n $agent ]] && owner=agent
# Three folders of small records, one file each:
#   claude-window-tabs/<key>         "<tab id> <session process id> <window id>": the tab a session or agent works
#                                    in. The file's time is the tab's last use.
#   claude-window-wins/<key>         "<window id> <session process id> [<id of its blank tab, until a tab record
#                                    takes it>]": the window that is its own.
#   claude-window-spare/<window id>  "<window id> <tab id> <the tab's address>": a window that was given back and
#                                    waits, blank, for the next session or agent. The file's time is since when.
tabs="$kit/claude-window-tabs"
wins="$kit/claude-window-wins"
spare="$kit/claude-window-spare"
mine="$tabs/$key"
mywin="$wins/$key"
unused_limit=1800  # seconds: a page nobody used for this long closes, and its window is given back
# The spare windows. A new window is the one step that puts Chrome in front of the person, so a window that was
# given back stays open for the next session or agent. How long, and how many: from 12 days of this Mac's session
# records (338 times a session or agent took a window; 315 ended with done). With no spare windows that is 28 new
# windows a day; a window for each session with its agents in it, as before, was 12 a day. Spares kept for 10
# minutes give 13 a day, for 30 minutes 8 a day, for 60 minutes 6 a day, with a quarter of one spare window open
# on average at 30 minutes. So: 30 minutes, the same time as for an unused page. More than 3 spares never saved a
# new window in those records (2 saved 3 fewer), so the fourth window given back closes at once.
spare_limit=1800   # seconds
spare_max=3
chrome_id=com.google.Chrome
wname=${STTARK_WINDOW_NAME:-Claude}
logfile="${STTARK_KIT_LOG:-$HOME/Library/Logs/sttark-claude-kit.log}"

log() { print -r -- "$(date '+%F %T') window $*" >> "$logfile" 2>/dev/null }

# The person's own Chrome: the main Google Chrome process that no test tool started. Several can run at once;
# "tell application" picks one of them, so every call here goes to this one by its process id.
# skipped lists the main Chrome processes passed over as a test tool's, with the flag that ruled each out, so the
# log can say why a second copy of Chrome was started.
cpid="" skipped=""
find_chrome() {
  local p args f flag
  cpid="" skipped=""
  if [[ -n ${STTARK_WINDOW_CHROME:-} ]]; then   # a test's own Chrome
    kill -0 "$STTARK_WINDOW_CHROME" 2>/dev/null && cpid=$STTARK_WINDOW_CHROME
    [[ -n $cpid ]]; return
  fi
  ps -axww -o pid=,args= | while read -r p args; do
    [[ $args == */Google\ Chrome.app/Contents/MacOS/Google\ Chrome || $args == */Google\ Chrome.app/Contents/MacOS/Google\ Chrome\ * ]] || continue
    f=""
    for flag in --headless --remote-debugging- --enable-automation --user-data-dir --test-type; do
      [[ $args == *$flag* ]] && { f=$flag; break }
    done
    if [[ -n $f ]]; then
      skipped+="${skipped:+, }$p ($f)"
      continue
    fi
    cpid=$p
    break
  done
  [[ -n $cpid ]]
}

chrome_running() { find_chrome }

# Apple events to that one process, built by hand in JavaScript for Automation: AppleScript's "tell application"
# and JXA's Application() both choose a copy of Chrome by name, which can be a test tool's copy.
ae_lib=$(<"${0:A:h}/chrome-ae.js")  # the library, shared with profile-sync.py
# What both scripts below use: the windows with the Kit's name, and where they are on the screen.
win_lib=$(cat <<'JXA'
var NAME = 'Claude', STEP = 22
function win(i) { return obj('cwin', null, 'ID  ', D.descriptorWithInt32(Number(i))) }
function alive(i) { try { return /^[0-9]+$/.test(String(i)) && get(prop('GNam', win(i))) === NAME } catch (e) { return false } }
// The ids of the windows with the Kit's name, front to back. Each window's name is read by the window's id, never
// from a second list beside the list of ids: a window that opens, closes or comes to the front between two lists
// puts them in different orders, and then a name stands beside another window's id. (That gave a spare window's
// place to another window once: its record was dropped and it was closed. It could as well have named one of the
// person's own windows.)
function named() { return (get(prop('ID  ', every('cwin'))) || []).map(String).filter(alive) }
// A window's frame as [left, top, right, bottom]. Chrome gives and takes it as a QuickDraw rectangle: top, left,
// bottom, right, each a 16-bit number.
var B64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/'
function getRect(w) {
  try {
    var s = ObjC.unwrap(send('core', 'getd', {'----': prop('pbnd', w)}).data.base64EncodedStringWithOptions(0))
    var raw = [], buf = 0, bits = 0, a = []
    for (var i = 0; i < s.length; i++) { var c = B64.indexOf(s[i]); if (c < 0) continue; buf = (buf << 6) | c; bits += 6; if (bits >= 8) { bits -= 8; raw.push((buf >> bits) & 255) } }
    if (raw.length < 8) return null
    for (var j = 0; j < 4; j++) { var v = raw[2 * j] | (raw[2 * j + 1] << 8); a.push(v > 32767 ? v - 65536 : v) }
    return [a[1], a[0], a[3], a[2]]
  } catch (e) { return null }
}
function setRect(w, r) {
  var bs = [], s = ''
  ;[r[1], r[0], r[3], r[2]].forEach(function (v) { v = v < 0 ? v + 65536 : v; bs.push(v & 255, (v >> 8) & 255) })
  for (var i = 0; i < bs.length; i += 3) {
    var a = bs[i], b = bs[i + 1], c = bs[i + 2]
    s += B64[a >> 2] + B64[((a & 3) << 4) | ((b || 0) >> 4)] + (b === undefined ? '=' : B64[((b & 15) << 2) | ((c || 0) >> 6)]) + (c === undefined ? '=' : B64[c & 63])
  }
  set(prop('pbnd', w), D.descriptorWithDescriptorTypeData(fc('qdrt'), $.NSData.alloc.initWithBase64EncodedStringOptions(s, 0)))
}
// No two of the Kit's windows at one place. A window that other windows cover fully has a hidden page: its
// visibilityState is "hidden", its animation frames stop and its timers slow down, as in a tab that is not in
// front. Chrome gives each new window the frame of the last one used plus a step, so windows made one after the
// other for different sessions often get the same frame, and the newest one covers the rest (measured: of 4
// windows at one frame, 3 had a hidden page; in Chrome's own stack of 4, 1 or 2). So a window whose top right
// corner is less than a step from another's moves down and right, a step (22 points, as Chrome's own) at a time,
// until it is free. Then each window has a corner that no other of these windows covers, in whatever order they
// are (measured: 4 of 4 visible, in each order). The size stays, so the page sees no change. The person's own
// windows can still cover all of a window; nothing here can stop that.
function place(id, others) {
  var r = getRect(win(id))
  if (!r) return
  var rs = others.map(function (o) { return getRect(win(o)) }).filter(function (o) { return o }), moved = false
  for (var k = 0; k < 12; k++) {
    if (!rs.some(function (o) { return Math.abs(o[2] - r[2]) < STEP && Math.abs(o[1] - r[1]) < STEP })) break
    r = r.map(function (v) { return v + STEP })
    moved = true
  }
  if (moved) try { setRect(win(id), r) } catch (e) {}
}
// The windows that show, front to back: id, place (Chrome's index) and whether it has the Kit's name. One event gives all
// of it, so a window that comes to the front meanwhile cannot mix them up. A window that does not show is minimized, or
// Chrome is hidden. A question that Chrome has on the screen (a permission, an alert) is not in this list, but it has a
// place, so the places can have gaps (tested).
function stack() {
  var r = send('core', 'getd', {'----': prop('pALL', every('cwin'))}), l = []
  for (var k = 1; !r.isNil() && k <= r.numberOfItems; k++) {
    var d = r.descriptorAtIndex(k), f = function (c) { return val(d.descriptorForKeyword(fc(c))) }
    if (f('pvis') === true) l.push({id: String(f('ID  ')), at: f('pidx'), kit: f('GNam') === NAME})
  }
  return l.sort(function (a, b) { return a.at - b.at })
}
function spot(l, id) { return l.map(function (o) { return o.id }).indexOf(String(id)) }
function under(l, id) { var k = spot(l, id); return k < 0 ? [] : l.slice(k + 1) }
// Is this window over one of the person's? In front of all, it is also over a Claude window that was in front.
function over(l, id) { return under(l, id).some(function (o) { return !o.kit || spot(l, id) === 0 }) }
// Puts a window that is over one of the person's behind all the others, and raises none. Chrome puts a window that gets
// index n (2 or more) directly above the window that has place n - 1 when this one is not counted (tested), so no index
// gives the last place. Two steps do: the window goes directly above the last one, then the last one goes directly above
// it. They are neighbors at that time, so the last one passes no window of another app. Chrome moves nothing when a window
// has its place already, but windows of other apps can be between the two: then this one goes off the screen first, and
// comes back as the neighbor (tested). Chrome refuses an index higher than its number of windows. With a question on the
// screen the last window can have such a place: then this window goes as low as Chrome lets it.
function behind(id) {
  var l = stack(), k = l.length - 1
  if (!over(l, id)) return
  function go(i, at) { set(prop('pidx', win(i)), D.descriptorWithInt32(at)) }
  function show(v) { set(prop('pvis', win(id)), D.descriptorWithBoolean(v)) }
  for (; k > spot(l, id); k--) {
    try { go(id, l[k].at) } catch (e) { continue }
    if (k === spot(l, id) + 1) { show(false); try { go(id, l[k].at) } catch (e) { show(true); throw e } }
    var now = under(stack(), id)[0]   // the person can have changed the order meanwhile: then nothing else moves
    if (now && now.id === l[k].id && now.at === l[k].at) go(now.id, now.at)
    return
  }
}
// The same, for a window that came in front of `own`, the window that was Chrome's first (or null). When Chrome's list
// cannot be read, index 3 puts the window in the second place. With index 1 a window goes in front of the other apps'
// windows too, so only `own` gets that, and only when Chrome refused each place for the other one (the person is in a
// window in full screen, whose toolbars have places too). True when `own` was raised.
function lower(id, own) {
  try { behind(id) } catch (e) { try { set(prop('pidx', win(id)), D.descriptorWithInt32(3)) } catch (x) {} }
  try { if (own !== null && spot(stack(), id) === 0) { set(prop('pidx', win(own)), D.descriptorWithInt32(1)); return true } } catch (e) {}
  return false
}
function tabOf(w, id) { return obj('CrTb', w, 'ID  ', D.descriptorWithInt32(Number(id))) }
// Did this tab's page get a key or a click in the last 5 seconds? Chrome lets such a page do more, and it brings the page's
// window to the front, over other apps too, when a script gives a blank tab an address or opens a tab (tested: each time;
// never without a key or a click, nor 7 s after one, nor when a page that is not blank goes to another address).
function used(tab) {
  try { return val(send('CrSu', 'ExJa', {'----': tab, JvSc: str('!!(navigator.userActivation && navigator.userActivation.isActive)')})) === true } catch (e) { return false }
}
JXA
)
jxa() { { print -r -- "$ae_lib"; print -r -- "$win_lib"; cat } | osascript -l JavaScript - "$cpid" "$wname" "$@" }  # script on stdin; run(argv) gets the pid and the windows' name first

lock() {  # one at a time for every step that gives, takes back, makes or closes a tab or a window; held until the (sub)shell that took it ends
  mkdir -p "$tabs" "$wins" "$spare" && : >> "$tabs/.lock"
  zmodload zsh/system
  zsystem flock -t ${1:-60} "$tabs/.lock"
}

# Keeps the person where they are while Chrome starts or a window is made, from before the first step until after the last
# one. Two processes of its own do it: the reader writes each click and Command-Tab with its time, and the other one reads
# the screen, and it alone puts an app back in front and hides Chrome. They ask Chrome nothing, so a slow Chrome never stops
# them: the scripts that talk to Chrome wait for answers, and they cannot see a press of Command-Tab in that time, or in
# which order things came.
#
# The rule: the last thing that the person did says where they are, however long ago it was.
#   - A click on a window: they are in that app.
#   - Command-Tab, a click on the Dock, or a press that drags: they go somewhere, and nothing says where yet. Nothing is
#     put in front or hidden until an app comes up, and that app is the place. When it is Chrome, Chrome stays.
#   - Nothing: Chrome, or an app that this process itself put in front, came by itself. The app that they are in goes back.
# Another app that comes up with no click or key for it (a swipe, Spotlight) is the place too, after 0.3 s.
#
# Files in the folder $keep: "js", the script of both; "acts", what the reader writes; "state", for the scripts (person(), below); "hold", while the new window has no place yet and
# Chrome must not be hidden; "stop", when the steps are done; "end", the last answer, for the log.
keep_person() {
  local k
  keep=$(mktemp -d "${TMPDIR:-/tmp}/claude-window-keep.XXXXXX") || return 1
  { print -r -- "$ae_lib"; cat <<'JXA' } > "$keep/js"
ObjC.import('AppKit')
ObjC.import('CoreGraphics')
ObjC.bindFunction('getppid', ['int', []])
var CHROME = -1
function app(p) { return $.NSRunningApplication.runningApplicationWithProcessIdentifier(p) }   // asked again each time: one that is kept, and NSWorkspace, do not see a change while a script runs (tested)
function active(p) { try { return p > 0 && app(p).active === true } catch (e) { return false } }
function regular(p) { try { return Number(app(p).activationPolicy) === 0 } catch (e) { return false } }
function named(p) { try { return ObjC.unwrap(app(p).bundleIdentifier) || 'process ' + p } catch (e) { return 'process ' + p } }
function activate(p) {  // one "activate" event. It does not wait for the answer: a Chrome app window took 0.5 s to give one
  try {
    D.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(fc('misc'), fc('actv'),
      D.descriptorWithProcessIdentifier(p), -1, 0).sendEventWithOptionsTimeoutError(0x1, 2, Ref())
  } catch (e) {}
}
function windows() { try { return ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(17, 0))).filter(function (o) { return o.kCGWindowAlpha > 0 }) } catch (e) { return [] } }
function clicked() { return Number($.CGEventSourceCounterForEventType(0, 1)) }   // the number of clicks so far
function command() { return (Number($.CGEventSourceFlagsState(0)) & 0x100000) !== 0 }
function tabKey() { return $.CGEventSourceKeyState(0, 48) }
function button() { return $.CGEventSourceButtonState(0, 0) }
function mouse() { return $.CGEventGetLocation($.CGEventCreate($())) }
function hidden(p) { return app(p).hidden === true }
function hide(p) { app(p).hide }
function unhide(p) { app(p).unhide }
function exists(path) { return $.NSFileManager.defaultManager.fileExistsAtPath(path) }
function load(path) { var s = $.NSString.stringWithContentsOfFileEncodingError(path, 4, $()); return s.isNil() ? '' : ObjC.unwrap(s) }
function save(path, s) { $(s).writeToFileAtomicallyEncodingError(path, true, 4, $()) }
function parent() { return $.getppid() }
function running(id) {   // the process ids of the apps with this bundle ID
  var l = $.NSRunningApplication.runningApplicationsWithBundleIdentifier(id), r = []
  for (var k = 0; k < l.count; k++) r.push(Number(l.objectAtIndex(k).processIdentifier))
  return r
}
function inside(at, x, y, w, h) { return at.x >= x && at.x < x + w && at.y >= y && at.y < y + h }
// The Dock's own window covers the whole screen while the Dock shows, so its size says nothing (tested). The Dock is in the
// part of a screen that is not for windows, below or beside it. A Dock that hides itself has no such part, and no window
// until it comes up: then it is the 100 points at an edge.
function dock(at, all) {
  if (!all.some(function (o) { return o.kCGWindowOwnerName === 'Dock' && o.kCGWindowLayer === 20 })) return false
  var l = $.NSScreen.screens, s = [], high = l.objectAtIndex(0).frame.size.height
  for (var k = 0; k < l.count; k++) {
    var f = l.objectAtIndex(k).frame, v = l.objectAtIndex(k).visibleFrame
    s.push({x: f.origin.x, y: high - f.origin.y - f.size.height, w: f.size.width, h: f.size.height,
      left: v.origin.x - f.origin.x, right: f.origin.x + f.size.width - v.origin.x - v.size.width, low: v.origin.y - f.origin.y})
  }
  var hides = s.every(function (r) { return r.left < 1 && r.right < 1 && r.low < 1 })
  return s.some(function (r) {
    var e = hides ? {left: 100, right: 100, low: 100} : r
    return inside(at, r.x, r.y, r.w, r.h) && at.y >= r.y + 30 && (at.x < r.x + e.left || at.x >= r.x + r.w - e.right || at.y >= r.y + r.h - e.low)
  })
}
// The first window at a point. The Dock's covers the whole screen, so it does not count. macOS can also draw the pointer as a
// window (at times on a slow Mac): that one is on top of each click, and it does not count.
var POINTER = 2147483630   // its layer
function top(at, all) { return all.filter(function (o) { var b = o.kCGWindowBounds; return !(o.kCGWindowOwnerName === 'Dock' && o.kCGWindowLayer === 20) && o.kCGWindowLayer < POINTER && inside(at, b.X, b.Y, b.Width, b.Height) })[0] }
function start(on) {   // the process id of the app in front, 0 when it cannot be read
  if (on.length && active(on[0].kCGWindowOwnerPID)) return on[0].kCGWindowOwnerPID
  var a = $.NSWorkspace.sharedWorkspace.frontmostApplication
  return a.isNil() ? 0 : Number(a.processIdentifier)
}
// The reader, a process of its own: it writes each click and Command-Tab in the file "acts", in the order in which they come, with
// the time of its last look before it (so nothing that the act did is older than that). It does no more than that, so it looks about every 5 ms. The other process lists the windows, and on a busy Mac one
// such turn can take longer than a key is down.
function reader(dir) {
  var said = '', n = clicked(), tab = false, from = null, last = Date.now()
  function say(s) { said += last + ' ' + s + '\n'; save(dir + '/acts', said) }
  say('from ' + n)
  return function () {
    var t = Date.now(), cmd = command(), down = cmd && tabKey(), c = clicked()
    if (t - last > 50) say('slow ' + (t - last))   // for the log: a key that was down for less can be missed
    if (down && !tab) say('tab')
    tab = down
    if (c !== n || from) {
      var p = mouse()
      if (c !== n) { n = c; from = p; say(['click', c, p.x, p.y, cmd ? 1 : 0].join(' ')) }
      if (Math.abs(p.x - from.x) > 5 || Math.abs(p.y - from.y) > 5) { from = null; say('drag') }
      else if (!button()) { from = null; say('up') }
    }
    last = t
  }
}
function run(argv) {
  var dir = argv[0], shell = parent(), t0 = Date.now(), now = t0
  function there(name) { return exists(dir + '/' + name) }
  function needed() { return there('') && parent() === shell && now - t0 < 300000 }   // 5 minutes at most
  if (argv.length === 1) {
    for (var read = reader(dir); needed(); now = Date.now()) { try { read() } catch (e) {} delay(0.001) }   // macOS makes it about 5 ms, and 0.005 up to 25 ms (measured)
    return
  }
  PID = Number(argv[1])
  var id = argv[2], skipped = (argv[3].match(/[0-9]+(?= \()/g) || []).map(Number), last = t0
  while (!there('acts')) { if (Date.now() - t0 > 3000) return; delay(0.005) }
  var all = [], on = [], shots = [], fixed = PID !== 0, steps = []
  function look() {
    all = windows()
    on = all.filter(function (o) { return o.kCGWindowLayer === 0 })
    shots.push({at: now, all: all, up: on.length && active(on[0].kCGWindowOwnerPID) ? on[0].kCGWindowOwnerPID : 0})
    while (shots.length > 1 && last - shots[1].at >= 1000) shots.shift()
    if (fixed) return
    // Chrome starts: a click on it in the Dock now can start one more. One of the two quits at once, the other one has the windows
    var l = running(id).filter(function (p) { return skipped.indexOf(p) < 0 })
    PID = on.map(function (o) { return o.kCGWindowOwnerPID }).concat(PID, l).filter(function (p) { return l.indexOf(p) >= 0 })[0] || 0
  }
  function shot(t) { for (var k = shots.length - 1; k > 0 && shots[k].at > t; k--); return shots[k].all }   // the windows as they were at that time
  look()
  function step(s) { if (steps.length < 60) steps.push(((now - t0) / 1000).toFixed(2) + ' ' + s) }
  function under(all) { return (all.filter(function (o) { return o.kCGWindowLayer === 0 && o.kCGWindowOwnerPID !== PID })[0] || {}).kCGWindowOwnerPID || 0 }   // the first app under Chrome
  function below() { return under(all) }
  // home: the app that they are in, CHROME, or 0 (not known). first: the same, at the start. low: below(), when home was set.
  var opened = !fixed && PID !== 0, home = opened ? CHROME : start(on), hid = !opened && (!fixed || hidden(PID))
  if (PID && home === PID) home = CHROME
  var first = home, low = below(), seen = true   // opened: they opened Chrome themselves a moment ago. seen: home was in front since they went there
  var going = null, press = null, hint = false, at = 0, win = 0   // at: the last time that they did something; win: the Chrome window that they clicked last
  var acts = 0, clicks = 0, other = 0, since = 0   // acts: how many are read; clicks: the number of clicks, as the reader knows it
  var put = {}, puts = 0, putAt = 0, came = 0, hides = 0, hidAt = 0, shown = 0, shows = 0, said = '', stopped = 0, wrong = false
  function late(p) { return put[p] === true }   // it was put in front, and that can still take effect (0.8 s later in a test), so it says nothing about the person
  function settled() { return going ? going.chrome > 0 && (going.covered || now - going.chrome > 300) : home === CHROME }   // they are in Chrome
  function arrive(p, how) {
    if (p !== home) step(how + ' ' + (p === CHROME ? 'Chrome' : named(p)))
    home = p; going = null; hint = false; other = 0; low = below(); seen = false
  }
  // was: Chrome was active when they did it, so that it is active says nothing about where they go
  function go(how, t) {
    var tab = how === 'Command-Tab'
    going = {left: home, chrome: 0, covered: false, was: came > 0 && t - came > (tab ? 0 : 250), held: tab}
    press = null; at = t; low = under(shot(t))
    step(how)
    if (!tab) shots.forEach(function (s) { if (going && s.at > t && s.up && s.up !== PID && s.up !== going.left && !late(s.up)) arrive(s.up, 'then to') })   // it came up before this act was read
  }

  // What they did since the last turn, each act with its time.
  function read() {
    load(dir + '/acts').split('\n').slice(acts, -1).forEach(function (l) {
      acts++
      var a = l.split(' '), t = Number(a[0]), n = a.slice(2).map(Number)
      if (a[1] === 'from') clicks = n[0]
      else if (a[1] === 'slow') step('the keys were not read for ' + (n[0] / 1000).toFixed(2) + ' s')
      else if (a[1] === 'tab') go('Command-Tab', t)
      else if (a[1] === 'click') { clicks = n[0]; press = null; click({x: n[1], y: n[2]}, n[3] === 1, t) }
      else if (press && a[1] === 'drag') go('a drag', t)
      else if (press && a[1] === 'up') {
        if (press.to === CHROME) win = press.win
        arrive(press.to, 'a click on')
        at = t
        press = null
      }
    })
    if (going && going.held && !command()) going.held = false   // macOS goes to the app when Command is up
  }
  // A click is on the window that was there before it, as the click itself changes the order.
  function click(p, cmd, t) {
    var before = shot(t), w = top(p, before) || top(p, all)
    if (dock(p, before)) return go('a click on the Dock', t)
    // Chrome came over their app by itself less than 0.25 s before: nobody can aim at it so soon, so they clicked what was there
    if (w && w.kCGWindowOwnerPID === PID && home !== CHROME && !going) {
      var o = top(p, shots.reduce(function (a, b) { return Math.abs(b.at - t + 250) < Math.abs(a.at - t + 250) ? b : a }).all)   // the nearest look, as it can have stood still at that time
      if (o && o.kCGWindowOwnerPID !== PID) w = o
    }
    // A menu, a notice or a panel is above the apps' windows (its layer is not 0): a click there says nothing about the window
    // under it. When an app comes up after it, that is where they went.
    if (!w || w.kCGWindowLayer !== 0 || !(w.kCGWindowOwnerPID === PID || regular(w.kCGWindowOwnerPID))) { hint = true; at = t; return step('a click on ' + (w ? w.kCGWindowOwnerName + ' (layer ' + w.kCGWindowLayer + ')' : 'no window')) }
    if (cmd) return go('a click with Command', t)   // it can leave the app that they are in, in front
    var to = w.kCGWindowOwnerPID === PID ? CHROME : w.kCGWindowOwnerPID
    if (to === home && !going && home !== CHROME) return
    press = {to: to, win: w.kCGWindowNumber}
    at = t
  }
  // Where they are, from the order of the windows: b came up over the app that they were in, also when Chrome is over both.
  function follow() {
    var b = below(), up = on.length && on[0].kCGWindowOwnerPID === b && active(b)
    if (b && b === home) { low = b; seen = seen || up }
    if (going) {
      var c = active(PID)
      if (going.held) { going.was = c; return }
      if (!c) going.was = false
      else if (!going.was && !going.chrome) going.chrome = now
      if (!c && going.chrome && up && late(b)) going.covered = true   // Chrome came up for them, and an "activate" from before covered it
      if (b && b !== going.left && !late(b) && (up || b !== low && regular(b))) arrive(b, 'then to')
      return
    }
    if (!b || b === home || late(b) || home > 0 && !seen && b === low || !(up || b !== low && regular(b) && !active(home)) || home === CHROME && !up) { other = 0; return }
    if (b !== other) { other = b; since = now }
    if (hint || now - since > 300) arrive(b, 'went to')
  }
  // What came in front by itself goes, and the app that they are in is in front again.
  function keep() {
    if (clicked() !== clicks || command()) return   // a click that the reader did not write yet, or a Command-Tab that can come
    var chrome = settled(), held = press || other || going && !chrome, f = on.length ? on[0].kCGWindowOwnerPID : 0, b = below()
    function send(p, gap) {
      if (now - putAt < gap) return
      if (p === PID && hidden(p)) unhide(p)
      activate(p)
      put[p] = true
      putAt = now
      puts++
      step('put ' + (p === PID ? 'Chrome' : named(p)) + ' in front')
    }
    if (held || !PID) return
    if (chrome) { if (f && f === b && late(b) && active(b)) send(PID, 300); return }
    if (home > 0) {
      var has = on.some(function (o) { return o.kCGWindowOwnerPID === home })
      if (active(PID) || has && f === PID) { send(home, shown === last && came !== now ? 100 : 0); shown = now }   // again at once when Chrome was over it first, and is active now
      else if (has && b !== home && now - at > 300 && (late(b) || !seen)) send(home, 300)
    }
    shows = on.some(function (o) { return o.kCGWindowOwnerPID === PID }) ? shows || now : 0
    // A window can come up in a Chrome that is "hidden" and stay on the screen, and macOS does nothing for an app that is hidden
    // already: then Chrome is shown first, and hidden when macOS says that it shows (tested). A hide takes a moment.
    if (hid && shows && now - hidAt > 200 && !(there('hold') && now - shows < 5000)) {
      if (hidden(PID)) unhide(PID)
      else { hide(PID); hidAt = now; hides++; step('hid Chrome') }
    }
  }
  while (needed()) {
    last = now
    now = Date.now()
    if (now - last > 300) step('stood still for ' + ((now - last) / 1000).toFixed(2) + ' s')
    try {
      look()
      came = active(PID) ? came || now : 0
      read()
      follow()
      keep()
    } catch (e) { if (!wrong) step('error: ' + e.message); wrong = true }
    var busy = !!press || !!going && !settled() && now - at < 1500 || home > 0 && !going && !seen && now - at < 1500
    var s = JSON.stringify({chrome: PID, at: settled() ? CHROME : going ? 0 : home, opened: opened, busy: busy, win: win, hides: hides, hid: hidAt})
    if (s !== said) { save(dir + '/state', s); said = s }
    if (!stopped && there('stop')) stopped = now
    if (stopped && (now - stopped > 5000 || !busy && now - Math.max(putAt, hidAt, shown) > 300 && now - at > 1000)) break
    delay(0.001)
  }
  var end = settled() || going && active(PID) ? CHROME : home
  save(dir + '/end', [first > 0 ? named(first) : first, end > 0 ? named(end) : end, puts, hides, shown, end > 0 && active(PID) ? 1 : 0].join('\t') + '\n' + steps.join(', '))
}
JXA
  # they hold no output of a caller that waits for it
  osascript -l JavaScript - "$keep" < "$keep/js" >/dev/null 2>&1 &
  osascript -l JavaScript - "$keep" "${cpid:-0}" "$chrome_id" "$skipped" < "$keep/js" >/dev/null 2>&1 &
  for k in {1..250}; do [[ -f $keep/state ]] && return 0; kill -0 $! 2>/dev/null || break; sleep 0.02; done
  rm -rf "$keep"
  return 1
}

keep_ends() {  # the steps are done: keep_person ends when the person has been in one place for a moment
  local t
  : > "$keep/stop"
  for t in {1..400}; do [[ -f $keep/end ]] && break; sleep 0.02; done
}

# For the scripts that talk to Chrome: where the person is, as keep_person says it. at: a process id, -1 (in Chrome) or 0
# (not known yet).
person_lib=$(cat <<'JXA'
function person() {
  try { return JSON.parse(ObjC.unwrap($.NSString.stringWithContentsOfFileEncodingError(KEEP + '/state', 4, $()))) } catch (e) { return {chrome: 0, at: 0, busy: false, win: 0, hides: 0, hid: 0} }
}
JXA
)

make_window() {  # under the lock: a window for this session or agent, made while keep_person keeps the person where they are
  local keep='' r
  [[ -z ${STTARK_WINDOW_DRY:-} ]] || return 1  # a test that must not bring Chrome forward
  chrome_running
  # a Chrome passed over here is not the person's (a test tool's flag); starting another copy can show it
  [[ -z $cpid && -n $skipped ]] && log "Claude window: Chrome $skipped skipped as not the person's; starting another copy"
  keep_person || { log "Claude window: couldn't look at the screen, so none was made"; return 1; }
  open_window; r=$?
  rm -rf "$keep"
  return $r
}

open_window() {
  local out note p s steps hidden='' first last puts hides shown stuck t
  if [[ -z $cpid ]]; then
    rm -f "$tabs"/*(N) "$wins"/*(N) "$spare"/*(N)  # Chrome quit, so every tab and window is gone
    # In the background and hidden. "Hidden" holds only until Chrome shows a window that it restores: then that window
    # came in front for 1.9 s in a test, and stayed over the windows of other apps. So keep_person hides Chrome again each
    # time, and this waits until 1.5 s after Chrome's first answer and after the last hide.
    # -n: a test tool's Chrome may be running, and without -n macOS would only hand the request to that one
    out=$({ print -r -- "$person_lib"; cat <<'JXA' } | jxa "$keep" "$chrome_id" 2>&1
function run(argv) {
  KEEP = argv[2]
  var s = person(), t0 = Date.now(), calm = t0, ready = false, open = $.NSTask.alloc.init
  open.launchPath = '/usr/bin/open'
  open.arguments = $(['-n', '-g', '-j', '-b', argv[3]])
  open.standardError = $.NSFileHandle.fileHandleWithNullDevice
  if (!s.opened) open.launch
  function answers() {   // Chrome gives its number of windows, asked for with a short wait, as a Chrome that starts does not answer
    try {
      var e = D.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(fc('core'), fc('cnte'), D.descriptorWithProcessIdentifier(PID), -1, 0)
      e.setParamDescriptorForKeyword(D.nullDescriptor, fc('----'))
      e.setParamDescriptorForKeyword(D.descriptorWithTypeCode(fc('cwin')), fc('kocl'))
      var r = e.sendEventWithOptionsTimeoutError(0x3, 0.1, Ref())
      return !r.isNil() && r.paramDescriptorForKeyword(fc('errn')).isNil()
    } catch (x) { return false }
  }
  PID = 0
  while (Date.now() - t0 < 30000) {
    s = person()
    if (s.chrome !== PID) { PID = s.chrome; ready = false }
    if (!PID && !s.opened && !open.running && open.terminationStatus) return 'failed'
    if (PID && !ready && answers()) { ready = true; calm = Date.now() }
    if (ready && !s.busy && (s.at === -1 && !s.opened || Date.now() - Math.max(calm, s.hid) > (s.opened ? 5000 : 1500))) break
    delay(0.02)
  }
  return [s.at === -1 ? 'person' : 'hid', s.hides].join(' ')
}
JXA
    )
    case $out in
      person\ *) log "Chrome wasn't running; started it hidden; the person went to it, so it shows" ;;
      hid\ *) hidden=1; log "Chrome wasn't running; started it hidden; hid it again ${out#* } time(s) as it started" ;;
      failed) log "Claude window: couldn't start Chrome"; return 1 ;;
      *) log "Chrome wasn't running; started it, but could not wait for it: $out" ;;
    esac
    chrome_running || { log "Claude window: Chrome didn't start"; return 1; }
  fi
  # Making a window brings it to the front (tested: a plain window, a minimized one and Chrome's --new-window all
  # do): in front of every Chrome window always, and Chrome in front of the app they were in, at once or a moment
  # later. keep_person puts that app back. Here the new window goes down, behind all the others (behind(), above). Behind
  # only the one that was in front is not enough: when that one is small, the new window is over the person's other windows.
  # No other window is raised, so none can come in front that was not: a raise also moves a window over the windows of
  # other apps that covered it, and a guess at "the person's own window" once raised a window that another program had made
  # behind it. Going down also gives the keyboard back to the window that was in front when Chrome is the app in front
  # (read through Accessibility in a test). One look is not enough, because the window can come up again, so the script looks
  # every 50 ms until 1.5 s after it asked for the window, and at least 0.8 s after Chrome gave it (a slow Mac), and puts
  # it down again each time it is over one of the person's. Making two windows in one go was measured too: each one more
  # adds about 0.1 s in front (71 ms for one, 169 for two, 326 for four), so one window is made at a time.
  : > "$keep/hold"
  out=$({ print -r -- "$person_lib"; cat <<'JXA' } | jxa "$keep" "$hidden" 2>&1
ObjC.import('AppKit')
ObjC.import('CoreGraphics')
function run(argv) {
  PID = Number(argv[0])
  NAME = argv[1]
  KEEP = argv[2]
  var started = argv[3] === '1', moved = 0
  function windows() { return ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(17, 0))).filter(function (o) { return o.kCGWindowLayer === 0 }) }
  function inFront() { var l = windows(); return $.NSRunningApplication.runningApplicationWithProcessIdentifier(PID).active === true || l.length > 0 && l[0].kCGWindowOwnerPID === PID }
  // The Chrome window in front: the first in Chrome's order, which is the order on the screen (tested). When it cannot be
  // read, no window is raised.
  var own = null, ours = [], was = 'none', why = '', old = windows().map(function (o) { return o.kCGWindowNumber })
  try {
    ours = named()
    var l0 = started ? [] : stack()
    if (l0.length) { own = l0[0].id; was = l0[0].kit ? 'kit' : 'own' }
  } catch (e) { was = 'unread'; why = String(e.message).replace(/\s+/g, ' ') }
  var t0 = Date.now(), nwin = 0, nup = 0, last = 0, seen = [], state = '', tried = '', left = 0
  function again(f) {  // an answer that does not come at once is asked for 5 times
    for (var k = 1; ; k++) try { return f() } catch (e) { if (k === 5) throw e; delay(0.05) }
  }
  function placed() { $.NSFileManager.defaultManager.removeItemAtPathError(KEEP + '/hold', $()) }   // from now on keep_person hides Chrome again, when it was hidden
  var w = make('cwin'), wid = null, tab = '', calm = false
  function down() { nwin++; if (lower(wid, own)) nup++ }
  try {
    wid = String(again(function () { return get(prop('ID  ', w)) }))
    // First the app that they are in goes back (keep_person). While Chrome is in front, a window that goes down makes Chrome
    // raise its next one, over the windows of other apps (seen in a test).
    for (var k = 0; k < 40 && person().at !== -1 && inFront(); k++) delay(0.01)
    // Chrome restores its windows in an order of its own, so an old Claude window can be over the person's
    if (started) ours.forEach(function (i) { try { behind(i) } catch (e) {} })
    // A hidden Chrome is hidden again only after the new window went down: its windows keep that order for when they show
    // again, and a window that gets a place while Chrome is hidden brings them all back on the screen (tested).
    down()
    for (var j = 0; started && j < 10; j++) { delay(0.05); try { if (!over(stack(), wid)) break; down() } catch (e) {} }   // while Chrome is hidden, its order cannot be read
    placed()
    last = Date.now() - t0
    again(function () { set(prop('GNam', win(wid)), str(NAME)) })
    tab = again(function () { return String((get(prop('ID  ', every('CrTb', win(wid)))) || [''])[0]) })
  } catch (e) {   // a window with no name is one that cleanup does not find: it closes here
    try { send('core', 'clos', {'----': wid === null ? w : win(wid)}) } catch (x) {}
    placed()
    while (Date.now() - t0 < 1500) delay(0.05)   // Chrome can still come in front
    throw e
  }
  place(wid, ours)
  var until = Math.max(t0 + 1500, Date.now() + 800)
  do {   // one look at least, also when Chrome took longer than that to answer
    var l = []
    try { l = stack() } catch (e) {}
    var order = over(l, wid) ? l.map(function (o) { return o.id + ' ' + o.at }).join() : ''
    var n = order !== '' && order !== tried   // the same order right after it went down: Chrome lets it go no lower
    if (!order) tried = ''
    if (n !== state) { seen.push(((Date.now() - t0) / 1000).toFixed(2) + ':' + (n ? 'W' : '-')); state = n }
    if (n && calm && spot(l, wid) === 0) {   // it was in its place, and now it is Chrome's first window: when they clicked it, it is theirs
      var s = person()
      if (s.at === -1 && s.win && old.indexOf(s.win) < 0) { moved = 1; break }
    }
    if (n) { down(); tried = order; last = Date.now() - t0 }
    else calm = true
    delay(0.05)
  } while (Date.now() < until)
  try { left = moved ? 0 : under(stack(), wid).filter(function (o) { return !o.kit }).length } catch (e) {}   // its real place
  var typed = !moved && used(tabOf(win(wid), tab)) ? 1 : 0
  return ['opened', wid, tab, last, nwin, seen.join(','), was, nup, moved, t0, ((until - t0) / 1000).toFixed(1), left, typed].join(' ') + (why ? ' ' + why : '')
}
JXA
  )
  keep_ends
  case $out in
    opened\ *) ;;
    *) log "Claude window: couldn't open: $out"; return 1 ;;
  esac
  p=(${=out})
  # The person typed while the new window had the keyboard, and the page got a key: the first address would bring the window
  # in front (used(), above). A new blank tab has had no key.
  if (( p[13] )); then
    s=$(chrome fresh "$p[2]" loaded 2>/dev/null)
    [[ -n $s ]] && p[3]=${s%% *}
  fi
  print -r -- "$p[2] ${CLAUDE_PID:-} $p[3]" > "$mywin"
  { IFS=$'\t' read -r first last puts hides shown stuck; read -r steps } < "$keep/end" 2>/dev/null
  t=$(( ${shown:-0} - p[10] ))   # when Chrome was in front of them last, in ms since the window was asked for
  (( t > p[4] )) || t=$p[4]
  note="Chrome or the new window was in front for at most $(printf %.2f $(( t / 1000.0 ))) s"
  case ${first:-0} in
    -1) note+="; the person was in Chrome" ;;
    0)  note+="; the app in front could not be read" ;;
    *)  note+="; put ${last/#-1/$first} back in front $puts time(s)" ;;
  esac
  case $p[7] in
    own)    note+="; put the new window behind all Chrome windows $p[5] time(s)" ;;
    kit)    note+="; put the new window behind all Chrome windows $p[5] time(s), a Claude window was in front" ;;
    none)   note+="; no Chrome window showed before" ;;
    unread) note+="; the front Chrome window could not be read, so none was raised (${p[14,-1]})" ;;
  esac
  (( p[12] )) && note+="; it is still over $p[12] of the person's windows (Chrome has a question on the screen, or they are in another Space)"
  (( p[8] )) && note+="; raised the Chrome window that was in front $p[8] time(s), as the new one did not go down"
  (( p[13] )) && note+="; its page got a key or a click meanwhile, so it got a new blank tab"
  (( ${hides:-0} )) && note+="; Chrome was hidden before, so it was hidden again $hides time(s)"
  note+="; looked until $p[11] s:"
  for s in ${(s:,:)p[6]}; do
    case ${s#*:} in
      W) note+=" at ${s%%:*} s the new window was over another Chrome window," ;;
      *) note+=" at ${s%%:*} s it was in its place," ;;
    esac
  done
  note=${note%,}
  if (( p[9] )) || [[ $last == -1 && $first != -1 ]]; then note+="; then the person went to Chrome, so it stays in front"
  elif [[ $first != 0 && $last != "$first" ]]; then note+="; the person went to another app meanwhile ($last), so that one stays in front"
  fi
  if (( ${stuck:-0} )) && [[ $last != process\ * && $last != "$chrome_id" ]]; then   # the events did not do it: the old way
    osascript -e "tell application id \"$last\" to activate" >/dev/null 2>&1
    note+="; Chrome was still in front after that, so $last was activated again"
  fi
  log "Claude window: opened for ${${owner/agent/an agent}/session/a session}; $note${steps:+; steps: $steps}"
}

if ! chrome_running; then
  [[ $cmd == cleanup ]] && { rm -rf "$tabs" "$wins" "$spare"; exit 0; }  # Chrome quit, so every tab and window is gone
  [[ $cmd == done ]] && { rm -f "$mine" "$mywin"; echo "Closed this $owner's tab."; exit 0; }
  [[ $cmd == agent-done && ${2:-} =~ $agent_ok ]] && { rm -f "$tabs"/*."$2"(N) "$wins"/*."$2"(N); exit 0; }
  [[ $cmd == exists ]] && { echo false; exit 0; }
  [[ $cmd == close-window ]] && { rm -rf "$wins" "$spare"; exit 0; }
  rm -f "$mine" "$mywin"   # the tab and window of this session or agent are gone too: it gets new ones
fi

chrome() {  # chrome <op> [window id] [tab id] [javascript]; never activates Chrome
  [[ -n $cpid ]] || chrome_running || { echo "NO_CHROME" >&2; return 1; }
  { print -r -- "$person_lib"; cat <<'JXA' } | jxa "$@"
function run(argv) {
  PID = Number(argv[0])
  NAME = argv.splice(1, 1)[0]
  var op = argv[1]
  if (op === 'exists') return named().length > 0
  if (op === 'wins') return named().join(' ')
  if (op === 'tidy') {  // the same list, after each window that is at another's place has moved away from it
    var all = named()
    all.forEach(function (i, k) { if (k) place(i, all.slice(0, k)) })
    return all.join(' ')
  }
  if (op === 'close-window') { named().forEach(closeWin); return '' }
  // Closing the window in front of the person shows the next Chrome window, whoever made that. So a window that the
  // person has in front is not closed or given out: these steps print "front", and cleanup tries again later.
  if (op === 'close-win') { if (!alive(argv[2])) return ''; if (inFront(argv[2])) return 'front'; closeWin(argv[2]); return '' }
  if (op === 'front') return String(get(prop('ID  ', nth('cwin', null, 1))))   // Chrome's front window, whoever's it is
  if (op === 'rect') {  // a window's frame: left top right bottom; with four numbers more, the frame it gets first
    if (!alive(argv[2])) return ''
    if (argv.length > 6) setRect(win(argv[2]), argv.slice(3, 7).map(Number))
    return (getRect(win(argv[2])) || []).join(' ')
  }
  // argv[2]: the window ids in records; argv[3]: the tab ids in records. Closes the blank windows, and takes the name off
  // those with a page, so they are the person's. Nothing tells for certain that nobody used a page: Chrome forgets
  // its clicks and keys at each new address, and when it restores the window. Prints how many of each.
  if (op === 'close-unowned') {
    var owned = (argv[2] || '').split(' '), kept = (argv[3] || '').split(' '), n = 0, left = 0
    named().forEach(function (i) {
      if (owned.indexOf(i) >= 0) return
      var t = []; try { t = tabIds(win(i)) } catch (e) { return }
      if (t.some(function (x) { return kept.indexOf(x) >= 0 })) return
      var at = t.map(function (x) { return address(win(i), x) })
      if (at.indexOf('') >= 0) return   // it could not be read: a later run asks again
      if (!at.every(blank)) {
        try { set(prop('GNam', win(i)), str('')); left++ } catch (e) {}
        return
      }
      if (inFront(i)) return
      closeWin(i); n++
    })
    return n + ' ' + left
  }
  // every tab id, or an error: cleanup forgets a record whose tab is not in this list, so a window that could not
  // be read must not look like a window with no tabs
  if (op === 'ids') return named().map(function (i) { return tabIds(win(i)).join(' ') }).join(' ')
  var wid = argv[2]
  if (op === 'new') {
    if (!alive(wid)) throw new Error('NO_CLAUDE_WINDOW')
    // a plain new tab: giving it an address here (or setting a tab's URL) brings Chrome to the front
    return String(get(prop('ID  ', make('CrTb', win(wid)))))
  }
  // A window that is given back: as new. One new tab, and every tab it had closes, so the next session or agent
  // gets no page, no history and no stored state of the last one. Prints "<tab id> <its address>"; nothing when
  // the window is gone. argv[3]: wait until the new tab has loaded Chrome's new-tab page, as that load can drop an address
  // that is sent to it.
  if (op === 'fresh') {
    if (!alive(wid)) return ''
    var fw = win(wid), old = tabIds(fw)
    quietAll(wid)
    var nt = String(get(prop('ID  ', make('CrTb', fw))))
    old.forEach(function (x) { try { send('core', 'clos', {'----': tabOf(fw, x)}) } catch (e) {} })
    for (var k = 0; argv[3] && k < 40; k++) {
      try { if (/^chrome:.* complete$/.test(val(send('CrSu', 'ExJa', {'----': tabOf(fw, nt), JvSc: str("location.href + ' ' + document.readyState")})))) break } catch (e) {}
      delay(0.05)
    }
    return nt + ' ' + address(fw, nt)
  }
  // A spare window, before it is given out (take) or closed as unused (drop): argv[3] is its tab, argv[4] the
  // tab's address when it was given back. Still as it was left: "ok" (and for take it moves off another window's
  // place), or it closes and this prints "closed". With another tab, more tabs, or a page in it, somebody used it:
  // the person opened something there. Then it is theirs: its name is taken off, it stays open with its pages,
  // and this prints "used". "gone" when it was closed by hand, "front" when the person has it in front. One that is
  // given out starts behind all the person's windows, as a new one does.
  if (op === 'take' || op === 'drop') {
    if (!alive(wid)) return 'gone'
    var sw = win(wid), st = tabIds(sw), now = st.length === 1 ? address(sw, st[0]) : ''
    if (st.length !== 1 || st[0] !== argv[3] || !(now === argv[4] || blank(now))) {
      try { set(prop('GNam', sw), str('')) } catch (e) {}
      return 'used'
    }
    if (inFront(wid)) return 'front'
    if (op === 'drop') { closeWin(wid); return 'closed' }
    place(wid, named().filter(function (i) { return i !== String(wid) }))
    try { behind(wid) } catch (e) {}
    return 'ok'
  }
  // The tab by its id, never by its place in the window: tabs open and close at the same moment, so the place a
  // tab had in one Apple event can be another tab's place in the next. A record from before each session had its
  // own window has no window id: then the tab is looked for in every window with the Kit's name, and it stays
  // there with its page until its owner closes it.
  var id = argv[3], w = null, ids = [], at = ''
  var where = wid ? (alive(wid) ? [wid] : []) : named()
  if (/^[0-9]+$/.test(id)) where.forEach(function (i) {
    if (w) return
    var t = []; try { t = tabIds(win(i)) } catch (e) {}
    if (t.indexOf(id) >= 0) { w = win(i); ids = t; at = i }
  })
  var tab = w ? tabOf(w, id) : null
  if (op === 'close') {
    if (!w) return ''
    quiet(tab)
    // the window keeps one tab, a new blank one, so it stays open until its owner gives it back
    if (ids.length < 2) make('CrTb', w)
    send('core', 'clos', {'----': tab})
    return ''
  }
  if (!w) throw new Error(wid && !where.length ? 'NO_CLAUDE_WINDOW' : 'NO_TAB')
  try {
    if (op === 'quiet') { quiet(tab); return '' }
    front(w, id)
    var code = function () { return show(val(send('CrSu', 'ExJa', {'----': tab, JvSc: str(argv[4])}))) }
    if (argv[5] === 'ask' && used(tab) && !inFront(at)) throw new Error('PAGE_IN_USE')
    if (!argv[5] || argv[5] === 'ask') return code()
    KEEP = argv[5]
    return steady(at, code)
  } catch (e) {
    var gone = false  // -1728: no such object. The tab was closed after the list was read.
    if (/\(-1728\)/.test(e.message)) try { gone = tabIds(w).indexOf(id) < 0 } catch (x) { gone = true }
    throw gone ? new Error('NO_TAB') : e
  }
}
// A script in a page that got a key or a click a moment ago (used(), above), while keep_person looks at what the person does.
// When it brings the window over one that was in front of it, of Chrome or of another app, the window goes down again. When
// the person clicked it, it stays. The raise comes about 0.02 s after the script (seen in macOS's log), so this looks until
// 0.5 s after it, and after each time that the window went down. Writes in the file "raised": how often it went down, for how
// many ms at most it was in front, and 1 when the person has it now.
function steady(id, code) {
  ObjC.import('AppKit')
  ObjC.import('CoreGraphics')
  function screen() { return ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(17, 0))).filter(function (o) { return o.kCGWindowLayer === 0 }) }
  function number(o) { return o.kCGWindowNumber }
  function clicked() { return Number($.CGEventSourceCounterForEventType(0, 1)) }
  function active() { return $.NSRunningApplication.runningApplicationWithProcessIdentifier(PID).active === true }
  var own = null, was = screen().map(number), clicks = clicked(), click = 0, times = 0, ms = 0, theirs = 0
  try { own = (stack()[0] || {id: null}).id } catch (e) {}
  if (own === id) own = null
  var from = Date.now(), out = code(), until = Date.now() + 500, s = person()
  function raised() {
    var l = screen(), k = l.findIndex(function (o) { return o.kCGWindowOwnerPID === PID })
    if (k < 0) return false
    var n = number(l[k]), place = was.indexOf(n)
    if (!l.slice(k + 1).some(function (o) { var p = was.indexOf(number(o)); return p >= 0 && (place < 0 || p < place) }) || spot(stack(), id) !== 0) return false
    if (Date.now() - click < 300 || s.busy) return false   // they did something just now: keep_person says in a moment what it was
    theirs = s.at === -1 && s.win === n ? 1 : 0
    return !theirs
  }
  do {
    s = person()
    if (clicked() !== clicks) { clicks = clicked(); click = Date.now() }
    var up = false
    try { up = raised() } catch (e) {}
    if (up) {
      // first the app that they are in goes back (keep_person), as in open_window
      for (var k = 0; k < 40 && person().at !== -1 && active(); k++) delay(0.01)
      lower(id, own)
      if (!times++) ms = Date.now() - from
      until = Date.now() + 500
    }
    delay(0.01)
  } while (!theirs && times < 20 && (Date.now() < Math.max(until, click + 400) || s.busy && Date.now() < until + 3000))
  $([times, ms, theirs].join(' ')).writeToFileAtomicallyEncodingError(KEEP + '/raised', true, 4, $())
  return out
}
// Chrome is the app in front, and this is its front window. When Chrome does not say it, the answer is 'unknown', which
// counts as in front: a later run can ask again.
function inFront(i) {
  try { return get(prop('pisf', null)) === true && String(get(prop('ID  ', nth('cwin', null, 1)))) === String(i) } catch (e) { return 'unknown' }
}
function address(w, id) { try { return String(get(prop('URL ', tabOf(w, id))) || '') } catch (e) { return '' } }
function blank(u) { return u === 'about:blank' || /^chrome:\/\/(newtab|new-tab-page)/.test(u) }
// A page can ask "Leave site? Changes you made may not be saved" when its tab closes or goes to another address
// (a beforeunload handler), once somebody really clicked or typed in it. That dialog shows on the person's screen
// and waits for them. A script from an Apple event runs in a world of its own: it shares the page's document, not
// the page's script objects, so it cannot clear the page's own handlers or change what they do (tested: a page's
// own handlers still ran, and still asked to stay, after such a script cleared onbeforeunload and replaced
// preventDefault). document.open() can: it takes every event listener and handler off the window and the
// document, of each world, and empties the document without leaving it, so no beforeunload runs for it; a frame
// in the page goes with the document. So a page that is closed is emptied this way first.
var QUIET = "try{document.open();document.close()}catch(e){}'quiet'"
function quiet(tab) { try { send('CrSu', 'ExJa', {'----': tab, JvSc: str(QUIET)}) } catch (e) {} }
function quietAll(i) { try { tabIds(win(i)).forEach(function (t) { quiet(tabOf(win(i), t)) }) } catch (e) {} }
function closeWin(i) { quietAll(i); try { send('core', 'clos', {'----': win(i)}) } catch (e) {} }
function tabIds(w) { return (get(prop('ID  ', every('CrTb', w))) || []).map(String) }
// Make the tab the window's front tab (a page can open more tabs in its window). Chrome takes only the tab's place
// in the window for this, and the place can change between two events (the place can even be past the last tab by
// then, which is an error), so this checks which tab is in front and tries again. The page's script then runs in
// the tab by its id either way.
function front(w, id) {
  for (var k = 0; k < 4; k++) {
    if (String(get(prop('ID  ', prop('acTa', w)))) === id) return
    var n = tabIds(w).indexOf(id) + 1
    if (n === 0) throw new Error('NO_TAB')
    try { set(prop('acTI', w), D.descriptorWithInt32(n)) } catch (e) {}
  }
}
// print a page's answer the way AppleScript did: lists joined with ", ", nothing as "missing value"
function show(v) {
  if (v === null || v === undefined) return 'missing value'
  if (Array.isArray(v)) return v.map(show).join(', ')
  if (typeof v === 'object') return Object.keys(v).map(function (k) { return k + ':' + show(v[k]) }).join(', ')
  return String(v)
}
JXA
}

explain() {  # turn a failure from chrome() into a plain message
  case $1 in
    *NO_CLAUDE_WINDOW*|*NO_CHROME*) echo "This $owner has no Chrome window named $wname and making one failed; the Sttark Claude Kit log says why." >&2 ;;
    *"(-600)"*|*"(-609)"*) echo "Chrome quit or restarted while the command ran; run it again." >&2 ;;
    *"Executing JavaScript through AppleScript is turned off"*|*"Allow JavaScript from Apple Events"*) echo "Chrome blocks scripts: turn on View > Developer > Allow JavaScript from Apple Events." >&2 ;;
    *) echo "$1" >&2 ;;
  esac
}

take_spare() {  # under the lock: this session or agent gets a spare window, the one given back last, if one is there
  local f wid tab url out
  for f in "$spare"/*(Nom); do
    read -r wid tab url < "$f"
    out=$(chrome take "$wid" "$tab" "$url" 2>/dev/null)
    [[ -z $out || $out == front ]] && continue   # no answer, or the person has it in front: it stays spare
    rm -f "$f"
    case $out in
      ok) print -r -- "$wid ${CLAUDE_PID:-} $tab" > "$mywin"
          log "Claude window: taken by ${${owner/agent/an agent}/session/a session} from the spare ones; no new window"
          return 0 ;;
      used) log "Claude window: left to the person, a spare one with a page in it; its name is taken off" ;;
    esac
  done
  return 1
}

give_window() {  # under the lock: give_window <window id>. The window goes to the spare ones, blank; with $spare_max there already, it closes (one that the person has in front waits as a spare one, for cleanup)
  local wid=$1 out n
  n=("$spare"/*(N))
  if (( ${#n} >= spare_max )) && [[ $(chrome close-win "$wid" 2>/dev/null) != front ]]; then
    log "Claude window: closed when given back; $spare_max spare ones are there already"
    return 0
  fi
  out=$(chrome fresh "$wid" 2>/dev/null)
  [[ -n $out ]] || return 0   # closed by hand
  print -r -- "$wid $out" > "$spare/$wid"
  log "Claude window: given back; $(( ${#n} + 1 )) spare now"
}

get_tab() {  # give this session or agent a tab, in a window of its own; $1 is the closed tab it replaces, if any
  local id wid first try
  lock || return 1  # two steps of one session at once still get one tab, and a spare window goes to one of two that ask
  [[ ! -f $mine || $(cut -d' ' -f1 < "$mine") == ${1:-} ]] || return 0
  for try in 1 2 3; do
    [[ -f $mywin ]] || take_spare || make_window || { explain NO_CLAUDE_WINDOW; return 1; }
    read -r wid _ first < "$mywin"
    if [[ -n $first ]]; then   # the blank tab the window has
      id=$first
      print -r -- "$wid ${CLAUDE_PID:-}" > "$mywin"
    elif ! id=$(chrome new "$wid" 2>&1); then
      [[ $id == *NO_CLAUDE_WINDOW* && $try -lt 3 ]] && { rm -f "$mywin"; continue; }   # its window was closed: another one
      explain "$id"; return 1
    fi
    print -r -- "$id ${CLAUDE_PID:-} $wid" > "$mine"
    touch "$mywin"
    return 0
  done
}

give_back() {  # give_back <key>: that session or agent has finished with the browser, or stopped
  local f="$tabs/$1" w="$wins/$1" id="" wid="" own="" o other shared=""
  lock || return 1
  [[ -f $f ]] && read -r id _ wid < "$f"
  [[ -f $w ]] && read -r own _ < "$w"
  if [[ -n $own ]]; then
    # Its own window goes to the spare ones. But a tab of another one in it (an agent's tab from before each agent
    # had its own window) keeps the window: then only this tab closes.
    for o in "$tabs"/*(N); do
      [[ $o == $f ]] && continue
      read -r _ _ other < "$o"
      [[ $other == $own ]] && shared=1
    done
    if [[ -n $shared ]]; then
      [[ -n $id ]] && chrome close "$wid" "$id" >/dev/null 2>&1
    else
      [[ -n $id && -n $wid && $wid != $own ]] && chrome close "$wid" "$id" >/dev/null 2>&1
      give_window "$own"
      rm -f "$w"
    fi
  elif [[ -n $id ]]; then
    chrome close "$wid" "$id" >/dev/null 2>&1   # a tab in a window that is not its own (from before)
  fi
  rm -f "$f"
}

in_page() {  # in_page <window id> <tab id> <code> [ask]: run it. With "ask", the window stays where it is when the code brings it in front
  local keep='' out rc last puts times ms theirs note
  out=$(chrome js "$@" 2>&1); rc=$?
  if (( rc )) && [[ $out == *PAGE_IN_USE* ]]; then
    keep_person || { keep=''; log "Claude window: couldn't look at the screen, so a page that got a key or a click ran a script with nothing to put its window back"; }
    out=$(chrome js "$1" "$2" "$3" $keep 2>&1); rc=$?
    [[ -f $keep/raised ]] && read -r times ms theirs < "$keep/raised"
    if (( ${times:-0} )); then
      keep_ends
      [[ -f $keep/end ]] && IFS=$'\t' read -r _ last puts _ < "$keep/end"
      note="it was in front for at most $(printf %.2f $(( ms / 1000.0 ))) s; put it behind again $times time(s)"
      (( ${puts:-0} )) && note+="; put ${last/#-1/Chrome} back in front $puts time(s)"
      (( theirs )) && note+="; then the person went to it, so it stays in front"
      log "Claude window: a script in its page brought it in front, as the page had just got a key or a click; $note"
    fi
    [[ -n $keep ]] && rm -rf "$keep"
  fi
  print -r -- "$out"
  return $rc
}

js() {  # js <code> [ask]: run JavaScript in this session's or agent's tab, getting it a tab first if it has none
  local out rc tab wid
  if [[ ! -f $mine ]]; then
    ( get_tab ) || return 1
    # A page it had before is gone with the old tab (done, the agent stopped earlier, or 30 minutes unused).
    [[ $cmd == go ]] || echo "This $owner had no tab, so it has a new, blank one. Open a page with: claude-window go <url>" >&2
  fi
  read -r tab _ wid < "$mine"
  out=$(in_page "${wid:-}" "$tab" "$@"); rc=$?
  if [[ $out == *NO_TAB* || $out == *NO_CLAUDE_WINDOW* ]]; then
    echo "This $owner's tab had been closed, so it has a new, blank one." >&2
    ( get_tab "$tab" ) || return 1
    read -r tab _ wid < "$mine"
    out=$(in_page "${wid:-}" "$tab" "$@"); rc=$?
  fi
  (( rc == 0 )) || { explain "$out"; return 1; }
  touch "$mine"; [[ -f $mywin ]] && touch "$mywin"
  print -r -- "$out"
}

wait_loaded() {
  for i in {1..60}; do
    [[ $(js 'document.readyState' 2>/dev/null) == complete ]] && return 0
    sleep 0.5
  done
}

cleanup() {  # take back what a session or agent that ended, or did not use it for too long, still has; close spare windows nobody took; forget what was closed by hand
  [[ -d $tabs || -d $wins || -d $spare ]] || return 0
  local open live now f id pid wid first tab url k used=" " stale=" " n=0 owned="" kept="" out
  # Under the lock from the first look at Chrome on, so a tab or window that a session gets while this runs is
  # never taken for one that is gone. With the lock busy for 5 seconds, the next run does it.
  lock 5 || return 0
  open=$(chrome ids 2>/dev/null) || return 0    # Chrome did not answer: nothing is forgotten or closed on a guess
  live=$(chrome tidy 2>/dev/null) || return 0
  open=" $open " live=" $live "
  now=$(date +%s)
  for f in "$tabs"/*(N); do   # tabs in use: their windows stay
    read -r id pid wid < "$f"
    if [[ $open != *" $id "* ]]; then
      rm -f "$f"
    elif [[ -n $pid ]] && ! kill -0 "$pid" 2>/dev/null || (( now - $(stat -f %m "$f") > unused_limit )); then
      stale+="${f:t} "
    else
      used+="$wid "
    fi
  done
  for k in ${=stale}; do      # tabs of a session that ended, or not used for 30 minutes
    f="$tabs/$k"
    read -r id pid wid < "$f"
    if [[ $used == *" $wid "* ]] || [[ ! -f $wins/$k ]] || [[ $(cut -d' ' -f1 < "$wins/$k") != "$wid" ]]; then
      chrome close "$wid" "$id" >/dev/null 2>&1   # in a window that another one still uses, or that is not its own
    fi
    rm -f "$f"
    [[ -f $wins/$k ]] && touch -t 200001010000 "$wins/$k"   # its own window goes back in the step below
  done
  for f in "$wins"/*(N); do   # windows: back to the spare ones when the session's process ended, or with no tab in use for 30 minutes
    read -r wid pid first < "$f"
    if [[ $live != *" $wid "* ]]; then
      rm -f "$f"
    elif [[ $used != *" $wid "* ]] && { [[ -n $pid ]] && ! kill -0 "$pid" 2>/dev/null || (( now - $(stat -f %m "$f") > unused_limit )); }; then
      give_window "$wid"
      rm -f "$f"
    fi
  done
  for f in "$spare"/*(Nom); do   # spare windows, the one given back last first: closed when nobody took one for 30 minutes
    read -r wid tab url < "$f"
    if [[ $live != *" $wid "* ]]; then
      rm -f "$f"
    elif (( ++n > spare_max || now - $(stat -f %m "$f") > spare_limit )); then
      out=$(chrome drop "$wid" "$tab" "$url" 2>/dev/null)
      [[ -z $out || $out == front ]] && continue   # no answer, or the person has it in front: a later run closes it
      rm -f "$f"
      case $out in
        closed) log "Claude window: closed, a spare one that nobody took for $(( spare_limit / 60 )) minutes" ;;
        used)   log "Claude window: left to the person, a spare one with a page in it; its name is taken off" ;;
      esac
    fi
  done
  # A window with the Kit's name that has no record and holds no tab of a record (the one window all sessions
  # shared before, once its sessions moved out; a window from before Chrome started again): a blank one is closed,
  # and one with a page is the person's from then on.
  [[ -n ${STTARK_WINDOW_DRY:-} && $wname == Claude ]] && return 0  # a test with the sessions' own name knows only its own records
  for f in "$wins"/*(N) "$spare"/*(N); do read -r wid _ < "$f"; owned+="$wid "; done
  for f in "$tabs"/*(N); do read -r id _ < "$f"; kept+="$id "; done
  out=$(chrome close-unowned "${owned% }" "${kept% }" 2>/dev/null)
  read -r n k <<< "${out:-0 0}"
  (( n )) && log "Claude window: closed $n with no session"
  (( ${k:-0} )) && log "Claude window: left $k with no session to the person, with the page in it; its name is taken off"
  return 0
}

agent_done() {  # an agent stopped: its window goes back (every key with its id, whatever key its session has)
  local f k seen=" "
  for f in "$tabs"/*."$1"(N) "$wins"/*."$1"(N); do
    k=${f:t}
    [[ $seen == *" $k "* ]] && continue
    seen+="$k "
    ( give_back "$k" )
  done
}

case $cmd in
  go)
    [[ -n ${2:-} ]] || { echo "usage: claude-window go <url>" >&2; exit 2; }
    url=$(/usr/bin/python3 -c 'import json,sys; print(json.dumps(sys.argv[1]))' "$2")
    old=$(js 'location.href') || exit 1
    # wait for the new page to replace the old one, then for it to finish loading. A new tab goes from about:blank
    # to Chrome's new-tab page by itself, and that load can drop the navigation sent to it. So a move only counts
    # when it reaches a page that is not blank, a blank tab is sent again (3 tries), and a tab that stays blank is
    # an error, never a blank page read as the asked one.
    blank='^(about:blank|chrome://(newtab|new-tab-page))'
    moved="" ask=""
    [[ $old =~ $blank ]] && ask=ask   # only an address for a blank tab can bring its window in front
    for try in 1 2 3; do
      # No "Leave site?" dialog for the page it leaves: a page in which somebody really clicked or typed (only such
      # a page can ask) is emptied first, as before a close. Not when only the part after # changes: that leaves no
      # page.
      js "(function (u) { try { var t = new URL(u, location.href); if (navigator.userActivation && navigator.userActivation.hasBeenActive && !(t.hash && t.href.split('#')[0] === location.href.split('#')[0])) { document.open(); document.close() } } catch (e) {} location.href = u })($url); 'ok'" $ask >/dev/null || exit 1
      [[ $2 =~ $blank ]] && { moved=1; sleep 0.5; break; }   # asked for a blank page: no move to look for
      for i in {1..40}; do now=$(js 'location.href' 2>/dev/null); [[ -n $now && $now != "$old" && ! $now =~ $blank ]] && { moved=1; break; }; sleep 0.25; done
      [[ -n $moved || ! $old =~ $blank ]] && break
    done
    [[ -n $moved || ! $old =~ $blank ]] || { echo "claude-window: the tab did not open $2" >&2; exit 1; }
    wait_loaded
    js 'document.title + "\n" + location.href' ;;
  url)  js 'document.title + "\n" + location.href' ;;
  text) js "document.body ? document.body.innerText.slice(0, ${2:-20000}) : ''" ;;
  js)   [[ -n ${2:-} ]] || { echo "usage: claude-window js '<code>'" >&2; exit 2; }; js "$2" ask ;;
  done)
    [[ -f $mine || -f $mywin ]] && ( give_back "$key" )
    echo "Closed this $owner's tab." ;;
  cleanup) ( cleanup ) ;;
  agent-done)                           # for the browser guard hook: the agent with this id stopped
    [[ ${2:-} =~ $agent_ok ]] || { echo "usage: claude-window agent-done <agent id>" >&2; exit 2; }
    agent_done "$2" ;;
  open) ;;                              # for the app's Open Claude window: each session makes its window when it needs it
  exists) chrome exists ;;              # for the app: is a Claude window open?
  close-window) chrome close-window; rm -rf "$wins" "$spare" ;;  # for the app: the switch was turned off
  quiet) read -r tab _ wid < "$mine" && chrome quiet "${wid:-}" "$tab" ;;  # for tests: the step before a close
  ids) chrome ids ;;                    # for tests: the ids of the tabs in the Kit's windows
  wins) chrome wins ;;                  # for tests: the ids of the Kit's windows, front to back
  spare) ( lock && give_window "${2:-}" ) ;;  # for tests: this window, which has no record, becomes a spare one
  raw) shift; chrome "$@" ;;            # for tests: one step of the Chrome script as it is (new, rect, front, close-win)
  *)    echo "unknown command: $cmd (use go, url, text, js or done)" >&2; exit 2 ;;
esac
