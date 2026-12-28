#!/usr/bin/python3
"""Tests the rule that keeps the person where they are while claude-window starts Chrome or makes a window (keep_person in
claude-window.sh), on a made-up screen. It runs the real script of keep_person, both its processes, with its reads and
writes replaced: the windows, the keys, the clicks, the clock, "activate" and "hide" are those of a small model of macOS. So
it takes no screen, and it can try each order and delay of events, which a real screen gives only now and then.

The model: a click on a window brings its app to the front after a delay, and Command-Tab does so after Command is up.
"activate" and "hide" work after a delay too, so one that was sent before the person did something can still come after it.
Chrome comes in front by itself when a window is made, and again later. The process that puts apps in front can stand still
for up to 1.4 s, at any time, also while a key goes down and up. The reader looks every 6 ms, or 45 ms (a busy Mac).
In each third run macOS draws the pointer as a window, on top of all others. In each second run, an "activate" that takes
effect between a click on a window and its app coming up keeps that app down, as on a real screen (2 of 18 clicks).

Each case goes through many times of the act and many delays. At the end the app in front must be the one that the person
went to last.
It does each fifth run, or all of them with --all.
Prints each case with its number of runs; exits 1 if any fails.
Run: python3 tools/claude-window-keep-test.py [--all]"""
import json, os, re, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(HERE, '../Resources/hooks/claude-window.sh')) as f:
    KEEP = re.search(r"\nkeep_person\(\) \{.*?<<'JXA'[^\n]*\n(.*?)\nJXA\n", f.read(), re.S).group(1)

MODEL = r'''
var CH = 100, TE = 1, FI = 2, NAMES = {100: 'Chrome', 1: 'TextEdit', 2: 'Finder', 3: 'Dock', 4: 'Menu', 5: 'Window Server'}, W
function world(o) {
  W = {t: 1000000, order: [], front: TE, hid: false, cmd: false, tab: false, down: false, clicks: 5, at: {x: 0, y: 0}, runs: true, due: [], files: {'/k/': 1}, stalls: o.stalls || [], turn: 0, theirs: -1, since: -1e9, coming: false, skip: '', ago: 0}
  for (var k in o) W[k] = o[k]
  W.t0 = W.t
}
var BOX = {1: [80, 50, 700, 400], 2: [50, 90, 700, 600], 100: [0, 30, 1000, 600]}
function later(ms, f) { W.due.push({at: W.t + ms, f: f}); W.due.sort(function (a, b) { return a.at - b.at }) }
function at(ms, f) { W.due.push({at: W.t0 + ms, f: f}); W.due.sort(function (a, b) { return a.at - b.at }) }
function look(ms) { W.ago = ms; W.reader(); W.ago = 0 }
function input(f) { look(W.pace / 2); f(); later(W.pace / 2, function () { look(0) }) }   // a key, a click or the mouse comes between two looks of the reader
function pass(ms) {   // the clock goes on, and what is due happens at its time
  var end = W.t + ms
  while (W.due.length && W.due[0].at <= end) { var d = W.due.shift(); W.t = Math.max(W.t, d.at); d.f() }
  W.t = end
}
function raise(p) {   // the app p comes to the front with its windows
  if (p === CH && W.hid) W.hid = false
  W.order = W.order.filter(function (x) { return x[0] === p }).concat(W.order.filter(function (x) { return x[0] !== p }))
  if (W.front !== p) W.since = W.t
  W.front = p
}
function comes(p) { raise(p); W.theirs = W.turn }   // the app that the person went to
function shown() { return W.order.filter(function (x) { return !(x[0] === CH && W.hid) }) }
Date.now = function () { return W.t - W.ago }
function delay() {   // a turn takes 6 ms, and up to 30 ms when nothing happens in that time, so that the test is quick
  var next = Math.min(W.due.length ? W.due[0].at - W.t : 30, W.stalls.length ? W.stalls[0][0] - W.t + W.t0 : 30)
  var ms = Math.max(6, Math.min(30, next + W.turn % 6))
  if (W.stalls.length && W.t - W.t0 >= W.stalls[0][0]) ms = W.stalls.shift()[1]
  W.turn++
  var from = shown()
  W.aim = null
  pass(ms)
  if (ms > 250 && W.aim && sees(W.aim.x, W.aim.y, from) !== sees(W.aim.x, W.aim.y)) W.skip = 'unseen'
}
function win(p, num, box, layer) { return {kCGWindowOwnerPID: p, kCGWindowNumber: num, kCGWindowOwnerName: NAMES[p], kCGWindowLayer: layer || 0, kCGWindowBounds: {X: box[0], Y: box[1], Width: box[2], Height: box[3]}} }
function windows() { return (W.pointer ? [win(5, 902, [W.at.x - 32, W.at.y - 32, 64, 64], 2147483630)] : []).concat(W.menu ? [win(4, 900, [0, 0, 1024, 24], 24)] : []).concat([win(3, 901, [0, 0, 1024, 768], 20)], shown().map(function (x) { return win(x[0], x[1], BOX[x[0]]) })) }
function active(p) { return W.front === p }
function regular(p) { return p === TE || p === FI || p === CH }
function named(p) { return NAMES[p] }
function clicked() { return W.clicks }
function command() { return W.cmd }
function tabKey() { return W.tab }
function button() { return W.down }
function mouse() { return W.at }
function dock(p) { return p.y > 700 }
function hidden(p) { return p === CH && W.hid }
function unhide() { W.hid = false }
function hide() { later(W.slowHide || 20, function () { if (W.hid) return; W.hid = true; if (W.front === CH) W.front = (shown()[0] || [0])[0] }) }
function activate(p) { later(W.slowPut || 20, function () { if (W.theirs === W.turn && W.front !== p) W.skip = 'unseen'; if (W.cancels) W.coming = false; raise(p) }) }
function exists(path) { return !!W.files[path] }
function save(path, s) { W.files[path] = s }
function load(path) { return (W.files[path] || '').replace(/.* slow .*\n/g, '') }   // here the reader looks only when there is something new
function parent() { return 1 }
function running() { return W.runs ? [CH] : [] }
function start() { return W.front }

// ---------- what the person does ----------
// Two kinds of runs say nothing, and are only counted: an act that nobody does (they aim at a window that does not show there,
// or go to Chrome while it is in front), and one that nobody can see (while the process stands still, the app that they went to
// comes up and an "activate" from before covers it again, or Chrome comes over a window at which they aim just then).
var NOBODY = 'nobody does it'
function press(x, y, then) {   // a click: down, and up 50 ms later. The app under it comes up after its delay
  input(function () { W.at = {x: x, y: y}; W.clicks++; W.down = true })
  then()
  later(50, function () { input(function () { W.down = false }) })
}
function sees(x, y, l) { return (l || shown()).filter(function (w) { var b = BOX[w[0]]; return x >= b[0] && x < b[0] + b[2] && y >= b[1] && y < b[1] + b[3] })[0][0] }
function clickOn(t, p, slow) {   // on a part of the window that Chrome never covers (free), or on one that it can cover. They aim 0.25 s before
  var x = p === TE ? 400 : p === CH && W.free ? 900 : 60, y = p === TE ? 200 : p === CH ? 300 : W.free ? 680 : 560
  at(t - 250, function () { W.at = W.aim = {x: x, y: y}; if (sees(x, y) !== p) W.skip = NOBODY })
  at(t, function () { press(x, y, function () { W.coming = true; later(slow, function () { if (W.coming) raise(p); W.coming = false }) }) })
}
function clickDock(p, slow) { if (p === CH && W.front === CH && W.t - W.since >= 250) W.skip = NOBODY; press(50, 730, function () { later(slow, function () { comes(p) }) }) }
function tabTo(p, slow) {
  if (p === CH && W.front === CH) W.skip = NOBODY   // then macOS goes to the app before it
  input(function () { W.cmd = true })
  later(60, function () { input(function () { W.tab = true }) })
  later(120, function () { input(function () { W.tab = false }) })
  later(180, function () { input(function () { W.cmd = false }); later(slow, function () { comes(p) }) })
}

function cases(part, parts, step) {
  var out = [], S = [20, 150, 600, 1400]
  // act: what happens; want: the app that must be in front at the end; hid: must Chrome be hidden at the end
  function test(name, go) {
    var n = 0, bad = [], k = 0, skipped = 0
    go(function (o, act, want, hid) {
      if (k++ % step || (k - 1) / step % parts !== part) return
      o.pointer = k % 3 === 0   // macOS draws the pointer as a window of its own at times
      o.cancels = k % 2 === 0
      o.pace = k % 4 < 2 ? 6 : 45   // a Tab is down for 60 ms
      world(o)
      W.reader = reader('/k')
      act()
      var stop = o.end || 6500
      at(stop, function () { W.files['/k/stop'] = 1 })
      PID = 0
      KEEPRUN(['/k', o.fixed === false ? '0' : String(CH), 'com.google.Chrome', ''])
      pass(3000)   // what was sent late still comes
      if (W.skip) { skipped++; return }
      n++
      var end = (W.files['/k/end'] || '').split('\n'), shows = shown().some(function (x) { return x[0] === CH }), top = (shown()[0] || [0])[0]
      if (W.front !== want || top !== want || hid !== undefined && hid === shows || / error/.test(end[1]) || !end[0]) bad.push({how: o.how, front: NAMES[W.front], top: NAMES[top], want: NAMES[want], shows: shows, steps: end[1]})
    })
    out.push({name: name, runs: n, skipped: skipped, bad: bad.length, first: bad.slice(0, 4)})
  }
  function each(l, f) { l.forEach(f) }
  // a window is made at 300 ms: Chrome comes in front by itself, after `self` ms more a second time
  var RUNS = {order: function () { return [[TE, 11], [FI, 12], [CH, 13]] }}
  function making(more) {
    at(300, function () { W.order.push([CH, 14]); raise(CH) })
    if (more) at(300 + more, function () { raise(CH) })
  }
  var TIMES = []
  for (var t = 320; t < 2000; t += 110) TIMES.push(t)
  function stalls(t) {
    var l = [[]]
    each([400, 1400], function (ms) {
      if (t - ms - 60 > 0) l.push([[t - ms - 60, ms]])
      l.push([[t - 30, ms]], [[t + 200, ms]])
    })
    return l
  }
  function sweep(f) { each(TIMES, function (t) { each(S, function (slow) { each([20, 500, 900], function (put) { each(stalls(t), function (st) {
    var how = 'at ' + t + ', app after ' + slow + ', put after ' + put + ', stall ' + JSON.stringify(st)
    f(t, slow, {order: RUNS.order(), slowPut: put, stalls: st, how: how})
  }) }) }) }) }

  test('nobody does anything: the app stays in front', function (one) {
    each([0, 200, 400, 700, 1000, 1300], function (more) { each([20, 200, 500, 700, 900], function (put) { one({order: RUNS.order(), slowPut: put, how: 'again after ' + more + ', put after ' + put}, function () { making(more) }, TE) }) })
  })
  test('Command-Tab to Chrome: Chrome stays', function (one) { sweep(function (t, slow, o) { one(o, function () { making(); at(t, function () { tabTo(CH, slow) }) }, CH) }) })
  test('a click on Chrome in the Dock: Chrome stays', function (one) { sweep(function (t, slow, o) { one(o, function () { making(); at(t, function () { clickDock(CH, slow) }) }, CH) }) })
  test('a click on a window of Chrome: Chrome stays', function (one) {
    sweep(function (t, slow, o) { each([true, false], function (free) { one({order: RUNS.order(), slowPut: o.slowPut, free: free, stalls: o.stalls.map(function (x) { return x.slice() }), how: o.how + (free ? '' : ', over Finder')},
      function () { making(); clickOn(t, CH, slow) }, CH) }) })
  })
  test('Command-Tab to another app: it stays', function (one) { sweep(function (t, slow, o) { one(o, function () { making(); at(t, function () { tabTo(FI, slow) }) }, FI) }) })
  test('a click on another app in the Dock: it stays', function (one) { sweep(function (t, slow, o) { one(o, function () { making(); at(t, function () { clickDock(FI, slow) }) }, FI) }) })
  test('a click on a window of another app: it stays, also when Chrome comes in front after it', function (one) {
    sweep(function (t, slow, o) { each([0, 100, 700], function (more) { one({order: RUNS.order(), slowPut: o.slowPut, free: t % 220 !== 100, stalls: o.stalls.map(function (x) { return x.slice() }), how: o.how + ', Chrome again ' + more},
      function () { making(); clickOn(t, FI, slow); if (more) at(t + more, function () { raise(CH) }) }, FI) }) })
  })
  test("a click in the person's own window, then Chrome comes in front by itself: the app goes back", function (one) {
    sweep(function (t, slow, o) { one(o, function () { making(); clickOn(t, TE, 20); at(t + slow, function () { raise(CH) }) }, TE) })
  })
  test('a click on the menu bar, then Chrome comes in front by itself: the app goes back', function (one) {
    sweep(function (t, slow, o) { o.menu = true; one(o, function () { making(); at(t, function () { press(600, 12, function () {}) }); at(t + slow, function () { raise(CH) }) }, TE) })
  })
  // they are in Chrome
  function inChrome(o) { o.order = [[CH, 13], [TE, 11], [FI, 12]]; o.front = CH; return o }
  test('they are in Chrome, and nobody does anything: Chrome stays', function (one) { each([0, 100, 200, 300, 500, 700, 900, 1200, 1500, 1800], function (more) { one(inChrome({how: 'again after ' + more}), function () { making(more) }, CH) }) })
  test('they are in Chrome, and go to another app with Command-Tab: it stays, also when Chrome comes in front after it', function (one) {
    sweep(function (t, slow, o) { one(inChrome(o), function () { making(); at(t, function () { tabTo(FI, slow) }); at(t + slow + 700, function () { raise(CH) }) }, FI) })
  })
  // Chrome does not run: it starts, comes to the front with no window, shows its windows, and a window is made at 4 s
  function starting() {
    at(700, function () { W.runs = true; if (W.early) W.front = CH })
    at(1300, function () { W.order.push([CH, 13]); W.hid = false; raise(CH) })
    at(4000, function () { W.files['/k/hold'] = 1; W.order.push([CH, 14]); raise(CH) })
    at(4300, function () { delete W.files['/k/hold'] })
  }
  function starts(f) { each([true, false], function (early) { for (var t = 100; t < 5000; t += 170) each(S, function (slow) { each([20, 700], function (put) { each([[], [[Math.max(0, t - 500), 460]], [[Math.max(0, t - 30), 460]], [[t + 200, 900]]], function (st) {
    f(t, slow, {order: [[TE, 11], [FI, 12]], runs: false, fixed: false, early: early, free: t % 340 === 100, slowPut: put, slowHide: 40, end: 8500, stalls: st, how: 'at ' + t + ', app after ' + slow + ', put after ' + put + ', Chrome ' + (early ? 'in front before its window' : 'with its window') + ', stall ' + JSON.stringify(st)})
  }) }) }) }) }
  test('Chrome starts, and nobody does anything: it is hidden and the app stays', function (one) { starts(function (t, slow, o) { if (slow === 20 && t < 1000) one(o, starting, TE, true) }) })
  test('Chrome starts, a click on a window of another app: it stays and Chrome is hidden', function (one) { starts(function (t, slow, o) { one(o, function () { starting(); clickOn(t, FI, slow) }, FI, true) }) })
  test('Chrome starts, Command-Tab to another app: it stays and Chrome is hidden', function (one) { starts(function (t, slow, o) { one(o, function () { starting(); at(t, function () { tabTo(FI, slow) }) }, FI, true) }) })
  test('Chrome starts, a click on another app in the Dock: it stays and Chrome is hidden', function (one) { starts(function (t, slow, o) { one(o, function () { starting(); at(t, function () { clickDock(FI, slow) }) }, FI, true) }) })
  test('Chrome starts, a click on Chrome in the Dock: it shows and stays', function (one) { starts(function (t, slow, o) { if (t > 700) one(o, function () { starting(); at(t, function () { clickDock(CH, slow) }) }, CH, false) }) })
  return JSON.stringify(out)
}
'''
script = 'function KEEPRUN(argv) {%s' % KEEP.split('function run(argv) {', 1)[1]
script = KEEP.split('function run(argv) {', 1)[0] + script + MODEL
script = 'var ALL = (function () { var PID = 0\n' + script + '\nreturn cases })()\nfunction run(a) { return ALL(Number(a[0]), Number(a[1]), Number(a[2])) }'
STEP = 1 if '--all' in sys.argv else 5   # 5: no other pattern of the runs repeats with it
PARTS = min(4, os.cpu_count() or 1)   # at the same time, each with its share of the runs
os.nice(10)   # it takes all the cores: the tests of the real screen, which run at the same time, go first
jobs = [subprocess.Popen(['/usr/bin/osascript', '-l', 'JavaScript', '-', str(k), str(PARTS), str(STEP)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for k in range(PARTS)]
for j in jobs:
    j.stdin.write(script)
    j.stdin.close()
cases = []
for j in jobs:
    out, err = j.stdout.read(), j.stderr.read()
    if j.wait():
        sys.exit('FAIL  the model did not run: ' + err.strip())
    for k, c in enumerate(json.loads(out)):
        if k == len(cases):
            cases.append(c)
        else:
            cases[k] = {'name': c['name'], 'runs': cases[k]['runs'] + c['runs'], 'skipped': cases[k]['skipped'] + c['skipped'], 'bad': cases[k]['bad'] + c['bad'], 'first': cases[k]['first'] + c['first']}
failed = 0
for c in cases:
    ok = c['runs'] and not c['bad']
    failed += not ok
    print('%s  %s (%d runs%s%s)' % ('ok   ' if ok else 'FAIL ', c['name'], c['runs'], ', %d more say nothing' % c['skipped'] if c['skipped'] else '', '' if ok else ', %d wrong' % c['bad']))
    for b in c['first'][:4]:
        print('        %s: %s in front, first window %s, must be %s; Chrome %s; steps: %s' % (b['how'], b['front'], b['top'], b['want'], 'shows' if b['shows'] else 'is hidden', b['steps']))
print('\n%d failed' % failed if failed else '\nall passed')
sys.exit(1 if failed else 0)
