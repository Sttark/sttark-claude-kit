#!/bin/zsh
# claude-window: lets Claude use your signed-in Chrome without taking your screen.
#
# Each Claude Code session, and each agent that a session starts (a subagent or a fork), works in a Chrome window
# of its own, named "Claude", in your own profile. So sessions and agents that use the browser at the same time
# never take each other's front tab, and never move, read or close each other's pages. Opening, switching and
# closing tabs, and running JavaScript, leave Chrome behind whatever you're typing in; giving a tab its address by
# script brings Chrome forward, so this never does. The one step that brings a window forward is making one. So a
# window is made only when no spare one is there: a session or an agent that has finished gives its window back,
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
JXA
)
# What the scripts that put things back use (open_window): the app that was in front, and what the person does meanwhile.
front_lib=$(cat <<'JXA'
ObjC.import('AppKit')
ObjC.import('CoreGraphics')
function activate(pid) {  // one "activate" event to an app. It does not wait for the answer: a Chrome app window took 0.5 s to give one
  try {
    var e = D.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(fc('misc'), fc('actv'),
      D.descriptorWithProcessIdentifier(pid), -1, 0)
    e.sendEventWithOptionsTimeoutError(0x1, 2, Ref())
  } catch (x) {}
}
function app(pid) { return $.NSRunningApplication.runningApplicationWithProcessIdentifier(pid) }   // asked again each time: one that is kept, and NSWorkspace, do not see a change while a script runs (tested)
// What the person does while a script looks. pid is the app they are in, which goes back in front: 0 when it is this Chrome
// or could not be read. They can go to another app, then pid is that one. They can go to Chrome, then Chrome stays in
// front. What tells that from Chrome that comes by itself is what they did just before: Command-Tab, a click on a
// window of Chrome, or a click on the Dock. Call look(), follow() and wait() in each turn of a loop: a click is matched
// with the windows that look() saw. Keys and clicks are read every 10 ms, but not while Chrome is asked something, and its
// answer can take longer than a short press. The number of clicks shows a click after that, but nothing shows a Tab that is
// up again. So a process of its own reads that key meanwhile (watch_keys, below), and input() asks what it saw.
// from: what an earlier script counted (its counted()), so a click or a Command-Tab between the two scripts counts too.
function tabbed() {   // how many times Command-Tab was pressed since watch_keys began
  var f = $.NSProcessInfo.processInfo.environment.objectForKey('STTARK_WINDOW_KEYS')
  var d = f.isNil() ? f : $.NSData.dataWithContentsOfFile(f)
  return d.isNil() ? 0 : Number(d.length)
}
function Person(mode, pid, from) {
  var all = [], on = [], old = null, clicks = 0, keys = 0, switching = false, went = 0, docked = 0, acted = 0, other = 0, since = 0, nearest = 0, mixed = 0, tabs = 0, chose = null, me = this
  var read = Date.now() - (from ? 1000 : 0), before = 0   // when the input was read last, and the last time that it was before the click on the Dock
  function count(type) { return Number($.CGEventSourceCounterForEventType(0, type)) }   // 1: left clicks so far; 10: keys
  function inside(at, x, y, w, h) { return at.x >= x && at.x < x + w && at.y >= y && at.y < y + h }
  // The Dock's own window covers the whole screen while the Dock shows, so its size says nothing (tested). The Dock is in
  // the part of a screen that is not for windows, below or beside it. A Dock that hides itself has no such part, and no
  // window until it comes up: then it is the 100 points at an edge.
  function dock(at) {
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
  // The first window that is not Chrome's: the app they are in, also when Chrome covers it.
  function below() { return (on.filter(function (o) { return o.kCGWindowOwnerPID !== PID })[0] || {}).kCGWindowOwnerPID || 0 }
  this.pid = pid
  this.away = function () { return mode !== 'chrome' || me.pid !== 0 }   // the person is not in this Chrome
  function windows() { try { return ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(17, 0))).filter(function (o) { return o.kCGWindowAlpha > 0 }) } catch (e) { return [] } }
  this.look = function () {
    all = windows()
    on = all.filter(function (o) { return o.kCGWindowLayer === 0 })
    if (old === null) old = on.map(function (o) { return o.kCGWindowNumber })
    return on
  }
  // The app they are in now: it has the first window and is active, and they did something just before, or it has been so
  // for 0.3 s (they can also get to it with a swipe). An app that macOS itself puts in front for a moment is not theirs.
  // chose: the app whose window they clicked in the last 1.5 s. For a moment the app that they left is still in front. When
  // this script hid Chrome or put that app back just before the click, macOS can also leave it in front (2 of 18 clicks in a
  // test), or put it there again. That is no act of theirs, so the app that they clicked comes to the front.
  this.follow = function () {
    try {
      var p = on.length ? on[0].kCGWindowOwnerPID : 0
      if (!p || p === PID || !app(p).active) { other = 0; return }
      if (chose && Date.now() - chose.at > 1500) chose = null
      if (chose && p === chose.left) {
        other = 0
        if (chose.up && Date.now() - Math.max(chose.at, chose.sent) > 300) { chose.sent = Date.now(); activate(chose.pid) }
        return
      }
      if (chose && p === chose.pid) { chose.there = true; nearest = p }
      if (p === me.pid) { other = 0; return }
      chose = null
      if (p !== other) { other = p; since = Date.now() }
      if (Date.now() - acted < 1500 || Date.now() - since > 300) { me.pid = nearest = p; went = docked = 0; other = 0 }
    } catch (e) {}
  }
  this.input = function () {
    try {
      var cmd = (Number($.CGEventSourceFlagsState(0)) & 0x100000) !== 0, n = count(1), k = count(10), last = read
      read = Date.now()
      if (n !== clicks || k !== keys || cmd) acted = Date.now()
      keys = k
      switching = cmd && (switching || $.CGEventSourceKeyState(0, 48))   // Command is down, and Tab was pressed with it
      var t = tabbed(), short = t > tabs   // or it was, since the last read
      tabs = t
      if ((switching || short) && me.away()) went = Date.now()
      if (switching || short) chose = null
      if (n === clicks && !(chose && !chose.up)) return
      var at = $.CGEventGetLocation($.CGEventCreate($()))
      if (n === clicks) {   // the button of that click: up at the same place, or they drag something out of that window
        if (Math.abs(at.x - chose.x) > 5 || Math.abs(at.y - chose.y) > 5) chose = null
        else chose.up = !$.CGEventSourceButtonState(0, 0)
        return
      }
      clicks = n
      docked = 0
      chose = null
      if (dock(at)) { if (me.away()) { went = docked = Date.now(); before = last } return }
      // The first window at that point. The Dock's covers the whole screen, so it says nothing. A menu, a notice or a panel
      // is above the apps' windows (its layer is not 0): a click on one says nothing about the window under it.
      function first(l) { return l.filter(function (o) { var b = o.kCGWindowBounds; return !(o.kCGWindowOwnerName === 'Dock' && o.kCGWindowLayer === 20) && inside(at, b.X, b.Y, b.Width, b.Height) })[0] }
      // look() saw the windows up to 0.15 s ago. A window of Chrome that was there then and is hidden now came up for a moment
      // only: what they clicked is the window that is there now.
      var under = first(all), now = under && under.kCGWindowOwnerPID === PID ? first(windows()) : under
      if (now) under = now
      if (!under || under.kCGWindowLayer !== 0) return
      went = 0
      if (under.kCGWindowOwnerPID !== PID) {   // they go to that app, or stay in it
        if (cmd || mode === 'chrome') return
        var p = under.kCGWindowOwnerPID
        if (p !== me.pid && Number(app(p).activationPolicy) === 0) chose = {pid: p, left: me.pid, at: Date.now(), x: at.x, y: at.y, up: false, sent: 0, there: false}
        me.pid = p
      }
      // someone who is in Chrome goes to the new window only with a click on that one, not with a click in their own page
      else if (me.away() || old.indexOf(under.kCGWindowNumber) < 0) went = Date.now()
    } catch (e) {}
  }
  this.wait = function () { for (var q = 0; q < 5; q++) { delay(0.01); me.input() } }
  // They went to Chrome in the last ms. dock: the time for a click on the Dock, when that is another one. Ask this after
  // Chrome was seen in front: it reads the input once more, so the click that brought Chrome there is known by then.
  this.moved = function (ms, dock) { me.input(); return Date.now() - went < ms || Date.now() - docked < (dock || ms) }
  this.waits = function () { return chose !== null && !chose.there && Date.now() - chose.at < 1500 }   // the app that they clicked is not in front yet
  function did() { return Math.max(went, docked) }
  // What they did was for another app. One with a window has the first window under Chrome's by now. One without is active,
  // or macOS has it on its list with a start after the click. (NSWorkspace's own list does not change while a script runs.)
  function elsewhere() {
    var p = below()
    return p === nearest ? 0 : p
  }
  function windowless() {
    if (!docked) return 0
    try {
      var t = $.NSTask.alloc.init, out = $.NSPipe.pipe
      t.launchPath = '/usr/bin/lsappinfo'
      t.arguments = $(['list'])
      t.standardOutput = out
      t.launch
      var l = ObjC.unwrap($.NSString.alloc.initWithDataEncoding(out.fileHandleForReading.readDataToEndOfFile, 4)).match(/pid"? *= *[0-9]+/g) || []
      var chrome = ObjC.unwrap(app(PID).bundleIdentifier)   // a second Chrome is not another app
      return l.map(function (x) { return Number(x.match(/[0-9]+/)[0]) }).filter(function (p) {
        var a = app(p)
        return !a.isNil() && ObjC.unwrap(a.bundleIdentifier) !== chrome && Number(a.activationPolicy) === 0
          && (me.pid && p !== me.pid && a.active || !a.launchDate.isNil() && a.launchDate.timeIntervalSince1970 * 1000 > before)
      })[0] || 0
    } catch (e) { return 0 }
  }
  // Did they go to Chrome? 'yes', '' (no), or 'wait' (not known yet: then nothing is hidden or put back). Chrome also comes
  // to the front by itself, when it starts and when a window is made, so that alone says nothing. What they did does, and
  // no other app came up 0.3 s after it. here: Chrome shows now. When they did it while put() ran, that can have undone it,
  // so then Chrome does not have to show.
  this.choice = function (here) {
    if (!me.moved(700, 30000)) return ''
    var p = elsewhere()
    if (!p) {
      if (Date.now() - did() < 300) return 'wait'
      if (!here && mixed !== did()) return ''
      p = windowless()
      if (!p) return 'yes'
    }
    me.pid = p
    nearest = below()
    went = docked = 0
    return ''
  }
  this.put = function (f) { var d = did(); f(); me.input(); if (did() !== d) mixed = did() }   // f hides Chrome, or puts their app back
  // Chrome is theirs: it comes to the front until it stays there for 1 s, or until they do something else. The app that went
  // back a moment before can still come up in that time (0.8 s later in a test).
  this.bring = function () {
    for (var t = Date.now(), front = 0, d = did(); did() === d && Date.now() - t < 3000 && !(front && Date.now() - front > 1000); me.wait()) {
      me.look()
      me.follow()
      if (app(PID).active && on.length && on[0].kCGWindowOwnerPID === PID) { front = front || Date.now(); continue }
      front = 0
      if (app(PID).hidden) app(PID).unhide
      activate(PID)
    }
  }
  this.counted = function () { return clicks + ',' + tabs }
  this.look()
  // They can go to another app, or to Chrome, before this script begins. Nothing came to the front by itself yet, so what is
  // in front now is where they are, and what they did before was for that.
  try {
    var ahead = on.length ? on[0].kCGWindowOwnerPID : 0
    if (mode !== 'none' && ahead && ahead !== pid && app(ahead).active) {
      if (ahead !== PID) { me.pid = ahead; from = '' }
      else if (!from) { mode = 'chrome'; me.pid = 0 }
    }
  } catch (e) {}
  try {
    var then = from ? from.split(',').map(Number) : [count(1), tabbed()]
    clicks = then[0]
    tabs = then[1]
    keys = count(10)
  } catch (e) {}
  nearest = below()
}
// Hides this Chrome. A window can come up in a Chrome that is "hidden" and stay on the screen, and macOS does nothing for an
// app that is hidden already: then Chrome is shown first, and hidden when macOS says that it shows (tested).
function hideChrome() {
  if (app(PID).hidden) { app(PID).unhide; for (var k = 0; k < 20 && app(PID).hidden; k++) delay(0.01) }
  app(PID).hide
}
function showing(on) { return on.some(function (o) { return o.kCGWindowOwnerPID === PID }) }   // Chrome has a window on the screen
JXA
)
jxa() { { print -r -- "$ae_lib"; print -r -- "$win_lib"; print -r -- "$front_lib"; cat } | osascript -l JavaScript - "$cpid" "$wname" "$@" }  # script on stdin; run(argv) gets the pid and the windows' name first

# The app in front: its process id in front_pid and its bundle ID in front_id. front_why says why when no process id
# can be read. macOS 26 prints "pid"=478; macOS 27 prints pid = 478 among other fields. When lsappinfo gives no
# process id, NSWorkspace is asked: that takes about 40 ms more.
front_pid="" front_id="" front_why=""
read_front() {
  local asn raw out
  front_pid="" front_id="" front_why=""
  asn=$(lsappinfo front 2>&1)
  raw=$(lsappinfo info -only pid "$asn" 2>&1)
  front_pid=$(print -r -- "$raw" | sed -nE 's/^[[:space:]]*"?pid"?[[:space:]]*=[[:space:]]*([0-9]+).*/\1/p' | head -1)
  front_id=$(lsappinfo info -only bundleid "$asn" 2>/dev/null | sed -n 's/.*="\(.*\)"/\1/p' | head -1)
  [[ -n $front_pid ]] && return 0
  out=$(osascript -l JavaScript -e 'ObjC.import("AppKit"); var a = $.NSWorkspace.sharedWorkspace.frontmostApplication; a.isNil() ? "none" : a.processIdentifier + " " + (ObjC.unwrap(a.bundleIdentifier) || "")' 2>&1)
  if [[ $out =~ '^([0-9]+) ([^ ]*)$' ]]; then
    front_pid=$match[1] front_id=$match[2]
    return 0
  fi
  front_id=""
  front_why="lsappinfo front: ${asn:-nothing}; its pid: ${raw:-nothing}; NSWorkspace: ${out:-nothing}"
  front_why=${(j: :)${=front_why}}   # on one line
  return 1
}

lock() {  # one at a time for every step that gives, takes back, makes or closes a tab or a window; held until the (sub)shell that took it ends
  mkdir -p "$tabs" "$wins" "$spare" && : >> "$tabs/.lock"
  zmodload zsh/system
  zsystem flock -t ${1:-60} "$tabs/.lock"
}

# Reads Command-Tab every 5 ms in a process of its own, while a window is made: the scripts of open_window wait for Chrome's
# answers, and see no key in that time (0.3 s on a slow Mac, and Tab is down for less than 0.1 s). It adds one character to
# the file for each press; tabbed() counts them. It ends when the folder is gone, or after 2 minutes.
watch_keys() {
  local k
  keys=$(mktemp -d "${TMPDIR:-/tmp}/claude-window-keys.XXXXXX") || return 0   # then only the scripts themselves read the keys
  export STTARK_WINDOW_KEYS="$keys/tabs"
  osascript -l JavaScript - "$STTARK_WINDOW_KEYS" >/dev/null 2>&1 <<'JXA' &   # it holds no output of a caller that waits for it
ObjC.import('CoreGraphics')
function run(argv) {
  var said = '', down = false, t0 = Date.now()
  function write() { return $(said).writeToFileAtomicallyEncodingError(argv[0], true, 4, $()) }
  write()
  while (Date.now() - t0 < 120000 && $.NSFileManager.defaultManager.fileExistsAtPath(argv[0])) {
    var cmd = (Number($.CGEventSourceFlagsState(0)) & 0x100000) !== 0, now = cmd && $.CGEventSourceKeyState(0, 48)
    if (now && !down) { said += 't'; write() }
    down = now
    delay(0.005)
  }
}
JXA
  for k in {1..100}; do [[ -f $STTARK_WINDOW_KEYS ]] || ! kill -0 $! 2>/dev/null && break; sleep 0.02; done
}

make_window() {  # under the lock: open_window, with the keys read all the time
  local keys='' r
  [[ -z ${STTARK_WINDOW_DRY:-} ]] || return 1  # a test that must not bring Chrome forward
  watch_keys
  open_window; r=$?
  unset STTARK_WINDOW_KEYS
  [[ -n $keys ]] && rm -rf "$keys"
  return $r
}

open_window() {  # make a window for this session or agent, then put back what was in front at once
  local before bpid why mode out wid note p s hidden='' counted=''
  read_front
  before=$front_id bpid=$front_pid why=$front_why
  if ! chrome_running; then
    # a Chrome passed over here is not the person's (a test tool's flag); starting another copy can show it
    [[ -n $skipped ]] && log "Claude window: Chrome $skipped skipped as not the person's; starting another copy"
    rm -f "$tabs"/*(N) "$wins"/*(N) "$spare"/*(N)  # Chrome quit, so every tab and window is gone
    # In the background and hidden. "Hidden" holds only until Chrome shows a window that it restores: then that window
    # came in front for 1.9 s in a test, and stayed over the windows of other apps. So the script that starts Chrome
    # looks from before the start until 1.5 s after Chrome's first answer and after the last window that came: each one
    # hides Chrome again, and the app that the person is in goes back.
    # -n: a test tool's Chrome may be running, and without -n macOS would only hand the request to that one
    out=$(jxa "${bpid:-0}" "$chrome_id" "$skipped" <<'JXA' 2>&1
function run(argv) {
  PID = 0
  var id = argv[3], person = new Person('other', Number(argv[2]) || 0), t0 = Date.now(), calm = t0, n = 0, ready = false, theirs = false
  function pids() {
    var l = $.NSRunningApplication.runningApplicationsWithBundleIdentifier(id), r = []
    for (var k = 0; k < l.count; k++) r.push(Number(l.objectAtIndex(k).processIdentifier))
    return r
  }
  var skipped = (argv[4].match(/[0-9]+(?= \()/g) || []).map(Number), open = $.NSTask.alloc.init
  function mine(pid) { return skipped.indexOf(pid) < 0 && !app(pid).isNil() && ObjC.unwrap(app(pid).bundleIdentifier) === id }
  open.launchPath = '/usr/bin/open'
  open.arguments = $(['-n', '-g', '-j', '-b', id])
  open.standardError = $.NSFileHandle.fileHandleWithNullDevice
  var opened = pids().some(mine)   // they opened Chrome themselves a moment ago, so it is not hidden
  if (!opened) open.launch
  function answers() {   // Chrome's number of windows, asked for with a short wait, as a Chrome that starts does not answer
    try {
      var e = D.appleEventWithEventClassEventIDTargetDescriptorReturnIDTransactionID(fc('core'), fc('cnte'), D.descriptorWithProcessIdentifier(PID), -1, 0)
      e.setParamDescriptorForKeyword(D.nullDescriptor, fc('----'))
      e.setParamDescriptorForKeyword(D.descriptorWithTypeCode(fc('cwin')), fc('kocl'))
      var r = e.sendEventWithOptionsTimeoutError(0x3, 0.1, Ref())
      return !r.isNil() && r.paramDescriptorForKeyword(fc('errn')).isNil()
    } catch (x) { return false }
  }
  function hide() {
    person.put(function () {
      if (person.pid) activate(person.pid)
      hideChrome()
      for (var k = 0; k < 4 && showing(person.look()); k++) person.wait()   // a hide takes a moment
    })
    n++
    calm = Date.now()
  }
  while (Date.now() - t0 < 30000) {
    var on = person.look()
    if (!PID || !showing(on)) {   // a click on Chrome in the Dock now can start one more Chrome: one of the two quits at once, the other one has the windows
      var p = on.map(function (o) { return o.kCGWindowOwnerPID }).filter(mine)[0] || [PID].concat(pids()).filter(mine)[0] || 0
      if (p !== PID) { PID = p; ready = false }
    }
    if (!PID && !opened && !open.running && open.terminationStatus) return 'failed'
    person.follow()
    var shows = showing(on), v = theirs || !PID ? '' : !opened ? person.choice(shows) : shows ? 'yes' : ''
    if (v === 'yes') { theirs = true; person.bring() }
    else if (shows && !theirs && !v) hide()
    if (PID && !ready && answers()) { ready = true; calm = Date.now() }
    if (ready && (theirs || !v && Date.now() - calm > (opened ? 5000 : 1500) && !person.moved(700) && !person.waits())) break
    delay(0.01)
    person.input()
  }
  return [theirs || opened ? 'person' : 'hid', n, person.pid, person.counted()].join(' ')
}
JXA
    )
    case $out in
      person\ *) log "Chrome wasn't running; started it hidden; the person went to it, so it shows" ;;
      hid\ *) hidden=1 counted=${${=out}[4]}; log "Chrome wasn't running; started it hidden; hid it again ${${=out}[2]} time(s) as it started" ;;
      failed) log "Claude window: couldn't start Chrome"; return 1 ;;
      *) log "Chrome wasn't running; started it, but could not keep it hidden: $out" ;;
    esac
    chrome_running
    read_front   # the start took some seconds: the person can be in another app now
    if [[ -z $hidden || ( -n $front_pid && $front_pid != "$cpid" ) ]]; then
      [[ $front_pid == "${${=out}[3]}" ]] || counted=''   # they went to another app after the script: what they did was for that one
      bpid=$front_pid before=$front_id why=$front_why
    elif [[ ${${=out}[3]} != "${bpid:-0}" ]]; then bpid=${${=out}[3]} before=""; fi   # the app that the script saw
  fi
  # Making a window brings it to the front (tested: a plain window, a minimized one and Chrome's --new-window all
  # do): in front of every Chrome window always, and Chrome in front of the app they were in, at once or a moment
  # later. So, in the same Apple event script and right after the window is made, two things go back: the app that was
  # in front (when it was not this Chrome; a Chrome app window is another app), and the new window goes down, behind all
  # the others (behind(), above). Behind only the one that was in front is not enough: when that one is small, the new
  # window is over the person's other windows. No other window is raised, so none can come in front that was not: a
  # raise also moves a window over the windows of other apps that covered it, and a guess at "the person's own window"
  # once raised a window that another program had made behind it. Going down also gives the keyboard back to the window
  # that was in front when Chrome is the app in front (read through Accessibility in a test). One look is not enough,
  # because Chrome can come forward after the first look, so the script then looks every 50 ms until 1.5 s after it asked
  # for the window, and at least 0.8 s after Chrome gave it (a slow Mac: the looks were over before Chrome came in front),
  # and puts back again each time Chrome is in front or the new window is over one of the person's. The log says until
  # when, how often each went back, and what each look saw. Making two windows in one go was measured too: each one more
  # adds about 0.1 s in front (71 ms for one, 169 for two, 326 for four), so one window is made at a time.
  chrome_running || { log "Claude window: Chrome didn't start"; return 1; }
  mode=other
  [[ -n $bpid && $bpid == "$cpid" ]] && mode=chrome   # the person was in this Chrome itself
  [[ -n $bpid ]] || mode=none
  out=$(jxa "$mode" "${bpid:-0}" "$hidden" "$counted" <<'JXA' 2>&1
function run(argv) {
  PID = Number(argv[0])
  NAME = argv[1]
  var mode = argv[2], started = argv[4] === '1', moved = 0
  var person = new Person(mode, mode === 'other' ? Number(argv[3]) : 0, argv[5])   // when they go to Chrome during the looks, it stays in front
  // The Chrome window in front: the first in Chrome's order, which is the order on the screen (tested). When it cannot be
  // read, no window is raised.
  var own = null, ours = [], was = 'none', why = ''
  try {
    ours = named()
    var l0 = started ? [] : stack()
    if (l0.length) { own = l0[0].id; was = l0[0].kit ? 'kit' : 'own' }
  } catch (e) { was = 'unread'; why = String(e.message).replace(/\s+/g, ' ') }
  // A hidden Chrome shows all its windows when one is made: it is hidden again. The person hid it, or it was started
  // hidden above, and then the windows that it restores must not come up either.
  var hid = started || was === 'none' && !app(PID).isNil() && app(PID).hidden
  var t0 = Date.now(), napp = 0, nwin = 0, nup = 0, nhid = 0, last = 0, seen = [], state = '', tried = '', left = 0
  function again(f) {  // an answer that does not come at once is asked for 5 times
    for (var k = 1; ; k++) try { return f() } catch (e) { if (k === 5) throw e; delay(0.05) }
  }
  var w = make('cwin'), wid = null, tab = '', calm = false
  // When Chrome's list cannot be read, index 3 puts the new window in the second place. With index 1 a window goes in front
  // of the other apps' windows too, so only the one window that was in front gets that, and only when Chrome refused each
  // place for the new one (the person is in a window in full screen, whose toolbars have places too).
  function down() {
    nwin++
    try { behind(wid) } catch (e) { try { set(prop('pidx', win(wid)), D.descriptorWithInt32(3)) } catch (x) {} }
    if (own === null) return
    try { if (spot(stack(), wid) === 0) { set(prop('pidx', win(own)), D.descriptorWithInt32(1)); nup++ } } catch (e) {}
  }
  function hide() { person.put(hideChrome); nhid++ }
  function back() { if (person.pid) { person.put(function () { activate(person.pid) }); napp++ } }
  function active() { try { return get(prop('pisf', null)) === true } catch (e) { return false } }
  // First the steps that need nothing more from Chrome: when Chrome is slow or gives an error, the person has their app. That
  // is the app that they went to while Chrome made the window, if they did.
  person.look()
  if (!person.away() || !person.choice(true)) back()
  // A hidden Chrome is hidden again after the new window went down: its windows keep that order for when they show again,
  // and a window that gets a place while Chrome is hidden brings them all back on the screen (tested).
  function hideAgain() {
    if (!hid) return
    for (var h = 0; h < 10 && !showing(person.look()); h++) delay(0.01)   // a hide before the new window is up does not hold
    hide()
  }
  try {
    wid = String(again(function () { return get(prop('ID  ', w)) }))
    // Chrome restores its windows in an order of its own, so an old Claude window can be over the person's
    if (started) ours.forEach(function (i) { try { behind(i) } catch (e) {} })
    down()
    hideAgain()
    last = Date.now() - t0
    again(function () { set(prop('GNam', win(wid)), str(NAME)) })
    tab = again(function () { return String((get(prop('ID  ', every('CrTb', win(wid)))) || [''])[0]) })
  } catch (e) {   // a window with no name is one that cleanup does not find: it closes here
    try { send('core', 'clos', {'----': wid === null ? w : win(wid)}) } catch (x) {}
    hideAgain()
    while (Date.now() - t0 < 1500) {
      person.look()
      person.follow()
      if (active() && person.away()) { if (person.moved(700)) break; back() }
      person.wait()
    }
    throw e
  }
  place(wid, ours)
  var until = Math.max(t0 + 1500, Date.now() + 800)
  do {   // one look at least, also when Chrome took longer than that to answer
    var up = hid && showing(person.look()), l = []
    if (!hid) person.look()
    person.follow()
    try { l = stack() } catch (e) {}
    var c = person.away() && active(), order = over(l, wid) ? l.map(function (o) { return o.id + ' ' + o.at }).join() : ''
    var n = order !== '' && order !== tried   // the same order right after it went down: Chrome lets it go no lower
    if (!order) tried = ''
    var s = (c ? 'C' : '-') + (n ? 'W' : '-')
    if (s !== state) { seen.push(((Date.now() - t0) / 1000).toFixed(2) + ':' + s); state = s }
    var v = person.away() ? person.choice(c || up) : n && calm && spot(l, wid) === 0 && person.moved(700) ? 'yes' : ''
    if (v === 'yes') {
      moved = 1
      if (person.away()) { if (n) down(); person.bring() }
      break
    }
    if (v) { person.wait(); continue }
    if (c) back()
    if (n) { down(); tried = order }
    if (up) hide()
    if (c || n) last = Date.now() - t0
    if (!c && !n && !up) calm = true
    person.wait()
  } while (Date.now() < until || v || person.waits())
  var stuck = !moved && person.away() && active()   // Chrome came in front after the last look
  if (stuck && person.moved(700)) { moved = 1; stuck = false }
  if (stuck) back()
  try { left = moved ? 0 : under(stack(), wid).filter(function (o) { return !o.kit }).length } catch (e) {}   // its real place
  return ['opened', wid, tab, (last / 1000).toFixed(2), napp, nwin, seen.join(','), was, nup, nhid, moved, stuck ? 1 : 0, person.pid, ((until - t0) / 1000).toFixed(1), left].join(' ') + (why ? ' ' + why : '')
}
JXA
  )
  case $out in
    opened\ *) ;;
    *) log "Claude window: couldn't open: $out"; return 1 ;;
  esac
  p=(${=out})
  wid=$p[2]
  print -r -- "$wid ${CLAUDE_PID:-} $p[3]" > "$mywin"
  note="Chrome or the new window was in front for at most $p[4] s"
  case $mode in
    other)  note+="; put ${before:-process $bpid} back in front $p[5] time(s)" ;;
    chrome) note+="; the person was in Chrome" ;;
    none)   note+="; the app in front could not be read, so none was put back ($why)" ;;
  esac
  case $p[8] in
    own)    note+="; put the new window behind all Chrome windows $p[6] time(s)" ;;
    kit)    note+="; put the new window behind all Chrome windows $p[6] time(s), a Claude window was in front" ;;
    none)   note+="; no Chrome window showed before" ;;
    unread) note+="; the front Chrome window could not be read, so none was raised (${p[16,-1]})" ;;
  esac
  (( p[15] )) && note+="; it is still over $p[15] of the person's windows (Chrome has a question on the screen, or they are in another Space)"
  (( p[9] )) && note+="; raised the Chrome window that was in front $p[9] time(s), as the new one did not go down"
  (( p[10] )) && note+="; Chrome was hidden before, so it was hidden again $p[10] time(s)"
  note+="; looked until $p[14] s:"
  for s in ${(s:,:)p[7]}; do
    case ${s#*:} in
      CW) note+=" at ${s%%:*} s Chrome was in front and the new window was over another one," ;;
      C-) note+=" at ${s%%:*} s Chrome was in front," ;;
      -W) note+=" at ${s%%:*} s the new window was over another Chrome window," ;;
      *)  note+=" at ${s%%:*} s all was in its place," ;;
    esac
  done
  note=${note%,}
  if (( p[11] )); then note+="; then the person went to Chrome, so it stays in front"
  elif (( p[12] )) && [[ $mode == other && $p[13] == "$bpid" && -n $before && $before != "$chrome_id" ]] && read_front && [[ $front_pid == "$cpid" ]]; then   # the events did not do it: the old way
    osascript -e "tell application id \"$before\" to activate" >/dev/null 2>&1
    note+="; Chrome was still in front after that, so $before was activated again"
  fi
  [[ $p[13] == 0 || $p[13] == "$bpid" ]] || note+="; the person went to another app meanwhile (process $p[13]), so that one was put back from then on"
  log "Claude window: opened for ${${owner/agent/an agent}/session/a session}; $note"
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
  jxa "$@" <<'JXA'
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
  // the window is gone.
  if (op === 'fresh') {
    if (!alive(wid)) return ''
    var fw = win(wid), old = tabIds(fw)
    quietAll(wid)
    var nt = String(get(prop('ID  ', make('CrTb', fw))))
    old.forEach(function (x) { try { send('core', 'clos', {'----': tabOf(fw, x)}) } catch (e) {} })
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
  var id = argv[3], w = null, ids = []
  var where = wid ? (alive(wid) ? [wid] : []) : named()
  if (/^[0-9]+$/.test(id)) where.forEach(function (i) {
    if (w) return
    var t = []; try { t = tabIds(win(i)) } catch (e) {}
    if (t.indexOf(id) >= 0) { w = win(i); ids = t }
  })
  var tab = w ? tabOf(w, id) : null
  if (op === 'close') {
    if (!w) return ''
    quiet(tab)
    // the window's last tab stays, blank, so the window stays open until its owner gives it back
    if (ids.length > 1) send('core', 'clos', {'----': tab})
    else send('CrSu', 'ExJa', {'----': tab, JvSc: str("location.href = 'about:blank'")})
    return ''
  }
  if (!w) throw new Error(wid && !where.length ? 'NO_CLAUDE_WINDOW' : 'NO_TAB')
  try {
    if (op === 'quiet') { quiet(tab); return '' }
    front(w, id)
    return show(val(send('CrSu', 'ExJa', {'----': tab, JvSc: str(argv[4])})))
  } catch (e) {
    var gone = false  // -1728: no such object. The tab was closed after the list was read.
    if (/\(-1728\)/.test(e.message)) try { gone = tabIds(w).indexOf(id) < 0 } catch (x) { gone = true }
    throw gone ? new Error('NO_TAB') : e
  }
}
// Chrome is the app in front, and this is its front window. When Chrome does not say it, the answer is 'unknown', which
// counts as in front: a later run can ask again.
function inFront(i) {
  try { return get(prop('pisf', null)) === true && String(get(prop('ID  ', nth('cwin', null, 1)))) === String(i) } catch (e) { return 'unknown' }
}
function tabOf(w, id) { return obj('CrTb', w, 'ID  ', D.descriptorWithInt32(Number(id))) }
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

js() {  # run JavaScript in this session's or agent's tab, getting it a tab first if it has none
  local out rc tab wid
  if [[ ! -f $mine ]]; then
    ( get_tab ) || return 1
    # A page it had before is gone with the old tab (done, the agent stopped earlier, or 30 minutes unused).
    [[ $cmd == go ]] || echo "This $owner had no tab, so it has a new, blank one. Open a page with: claude-window go <url>" >&2
  fi
  read -r tab _ wid < "$mine"
  out=$(chrome js "${wid:-}" "$tab" "$1" 2>&1); rc=$?
  if [[ $out == *NO_TAB* || $out == *NO_CLAUDE_WINDOW* ]]; then
    echo "This $owner's tab had been closed, so it has a new, blank one." >&2
    ( get_tab "$tab" ) || return 1
    read -r tab _ wid < "$mine"
    out=$(chrome js "${wid:-}" "$tab" "$1" 2>&1); rc=$?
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
    moved=""
    for try in 1 2 3; do
      # No "Leave site?" dialog for the page it leaves: a page in which somebody really clicked or typed (only such
      # a page can ask) is emptied first, as before a close. Not when only the part after # changes: that leaves no
      # page.
      js "(function (u) { try { var t = new URL(u, location.href); if (navigator.userActivation && navigator.userActivation.hasBeenActive && !(t.hash && t.href.split('#')[0] === location.href.split('#')[0])) { document.open(); document.close() } } catch (e) {} location.href = u })($url); 'ok'" >/dev/null || exit 1
      [[ $2 =~ $blank ]] && { moved=1; sleep 0.5; break; }   # asked for a blank page: no move to look for
      for i in {1..40}; do now=$(js 'location.href' 2>/dev/null); [[ -n $now && $now != "$old" && ! $now =~ $blank ]] && { moved=1; break; }; sleep 0.25; done
      [[ -n $moved || ! $old =~ $blank ]] && break
    done
    [[ -n $moved || ! $old =~ $blank ]] || { echo "claude-window: the tab did not open $2" >&2; exit 1; }
    wait_loaded
    js 'document.title + "\n" + location.href' ;;
  url)  js 'document.title + "\n" + location.href' ;;
  text) js "document.body ? document.body.innerText.slice(0, ${2:-20000}) : ''" ;;
  js)   [[ -n ${2:-} ]] || { echo "usage: claude-window js '<code>'" >&2; exit 2; }; js "$2" ;;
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
