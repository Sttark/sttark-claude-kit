import sys
p = sys.argv[1]
s = open(p).read()
OLD, TRACE = False, '/tmp/traces/'
def put(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a)
    s = s.replace(a, b)
put("  this.pid = pid\n", "  this.pid = pid\n  this.dbg = function () { return (went ? 'went ' : '') + (docked ? 'docked ' : '') + (mixed && mixed === did() ? 'mixed ' : '') }\n")
put("  if (!opened) open.launch\n", """  if (!opened) open.launch
  var rows = ['t0 ' + t0], prev = '', turn = t0
  function trace(on, more) {
    if (Date.now() - turn > 150) rows.push('      ... blind for ' + (Date.now() - turn) + ' ms')
    turn = Date.now()
    var a = PID ? app(PID) : null, f = on.length ? on[0].kCGWindowOwnerName : '-'
    var x = (PID ? 'pid ' : '') + (a && a.active ? 'ACTIVE ' : '') + (a && a.hidden ? 'hidden ' : '') + (a && a.finishedLaunching ? 'launched ' : '') + (showing(on) ? 'SHOWS ' : '') + 'front=' + on.map(function (o) { return o.kCGWindowOwnerName }).filter(function (v, i, l) { return l.indexOf(v) === i }).join('>') + ' n=' + n + (theirs ? ' THEIRS ' : ' ') + person.dbg() + (ready ? 'ready' : '') + (more || '')
    if (x !== prev) { rows.push((Date.now() - t0) + ' ' + x); prev = x }
  }
""")
if OLD:
    put("    person.follow()\n    if (showing(on) && !theirs) {", "    person.follow()\n    trace(on)\n    if (showing(on) && !theirs) {")
else:
    put("    if (v === 'yes') { theirs = true; person.bring() }\n", "    trace(on, ' ' + v)\n    if (v === 'yes') { theirs = true; var qb = Date.now(); person.bring(); rows.push('      bring took ' + (Date.now() - qb) + ' ms') }\n")
    put("  function trace(on, more) {", """  function timed(o, f, name) { var g = o[f]; o[f] = function () { var q = Date.now(), v = g.apply(o, arguments); if (Date.now() - q > 80) rows.push('      ' + name + ' took ' + (Date.now() - q) + ' ms'); return v } }
  ;['look', 'follow', 'input', 'choice'].forEach(function (f) { timed(person, f, f) })
  var d0 = delay; delay = function (x) { var q = Date.now(); d0(x); if (Date.now() - q > 80) rows.push('      delay took ' + (Date.now() - q) + ' ms') }
  var ans = answers; answers = function () { var q = Date.now(), v = ans(); if (Date.now() - q > 80) rows.push('      answers() took ' + (Date.now() - q) + ' ms'); return v }
  var h0 = hide; hide = function () { var q = Date.now(); h0(); rows.push('      hide took ' + (Date.now() - q) + ' ms') }
  function trace(on, more) {""")
put("  return [theirs || opened ? 'person' : 'hid', n, person.pid, person.clicked()].join(' ')", "  trace(person.look(), ' END')\n  $(rows.join('\\n')).writeToFileAtomicallyEncodingError('%s' + t0, true, 4, $())\n  return [theirs || opened ? 'person' : 'hid', n, person.pid, person.clicked()].join(' ')" % TRACE)
put("  this.dbg = function () { return ", '''  this.raw = function () {
    var at = $.CGEventGetLocation($.CGEventCreate($())), d = all.filter(function (o) { return o.kCGWindowOwnerName === 'Dock' }).map(function (o) { return o.kCGWindowLayer }).join('/')
    var v = $.NSScreen.screens.objectAtIndex(0).visibleFrame
    return ' [clicks ' + clicks + '/' + count(1) + ' at ' + Math.round(at.x) + ',' + Math.round(at.y) + ' dock ' + dock(at) + ' layers ' + d + ' low ' + v.origin.y + ' away ' + me.away() + ']'
  }
  this.dbg = function () { return me.raw() + ' ' + ''')
put("' n=' + n + ", "' n=' + n + ' PID ' + PID + ' chromes ' + on.filter(function (o) { return /Chrome/.test(o.kCGWindowOwnerName) }).map(function (o) { var q = o.kCGWindowOwnerPID, b = app(q); return q + (b.isNil() ? ' nil' : ' ' + ObjC.unwrap(b.bundleIdentifier) + ' policy ' + b.activationPolicy) }).join(';') + ' opened ' + opened + ' skipped ' + skipped + ' pids ' + pids() + ")
open(p, 'w').write(s)
if len(sys.argv) > 2:   # the person opens Chrome between the check and the script
    s = open(p).read()
    k = '    out=$(jxa "${bpid:-0}" "$chrome_id"'
    assert s.count(k) == 1
    open(p, 'w').write(s.replace(k, '    /usr/bin/open -b com.google.Chrome; sleep 0.1\n' + k))
