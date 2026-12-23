#!/usr/bin/env python3
"""PROBE (temporary): what claude-window sees when the person clicks the Dock at a set time while it starts Chrome.
probe.py <part> <parts> <repeats>"""
import os, sys
ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '../..'))
__file__ = os.path.join(ROOT, 'tools/claude-window-front-test.py')
src = open(__file__).read()
exec(compile(src[:src.index('\ntry:\n')], 'head', 'exec'))
part, parts, repeats, OLD = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]), sys.argv[4] == "old"
TRACE = T + '/trace'

# the hook's copy, with a record of each change it sees; its own logic stays as it is
p = HOOK + '/claude-window.sh'
s = subprocess.run(['git', 'show', 'ccb9c30:Resources/hooks/claude-window.sh'], cwd=ROOT, capture_output=True, text=True).stdout if OLD else open(p).read()
def put(a, b):
    global s
    assert s.count(a) == 1, (s.count(a), a)
    s = s.replace(a, b)
put("  this.pid = pid\n", "  this.pid = pid\n  this.dbg = function () { return (went ? 'went ' : '') + (docked ? 'docked ' : '') + (acted ? 'acted ' : '') }\n")
put("  var old = pids(), open = $.NSTask.alloc.init\n", """  var old = pids(), open = $.NSTask.alloc.init, rows = ['t0 ' + t0], prev = '', turn = t0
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
    put("    var shows = showing(on), now = Date.now(), active = PID && app(PID).active\n", "    var shows = showing(on), now = Date.now(), active = PID && app(PID).active\n    trace(on, mixed ? ' mixed' : '')\n")
    put("if (person.starting()) mixed = false; else theirs = now }", "var q = Date.now(), st = person.starting(); rows.push('      starting() ' + st + ' in ' + (Date.now() - q) + ' ms; order: ' + order()); if (st) mixed = false; else theirs = now }")
    put("  function trace(on, more) {", """  function order() { var t = $.NSTask.alloc.init, out = $.NSPipe.pipe; t.launchPath = '/usr/bin/lsappinfo'; t.arguments = $(['visibleProcessList']); t.standardOutput = out; t.launch; return ObjC.unwrap($.NSString.alloc.initWithDataEncoding(out.fileHandleForReading.readDataToEndOfFile, 4)).replace(/ASN:[^"]*"/g, '').replace(/\\s+/g, ' ') }
  function timed(o, f, name) { var g = o[f]; o[f] = function () { var q = Date.now(), v = g.apply(o, arguments); if (Date.now() - q > 80) rows.push('      ' + name + ' took ' + (Date.now() - q) + ' ms'); return v } }
  ;['look', 'follow', 'input', 'elsewhere'].forEach(function (f) { timed(person, f, f) })
  var d0 = delay; delay = function (x) { var q = Date.now(); d0(x); if (Date.now() - q > 80) rows.push('      delay took ' + (Date.now() - q) + ' ms') }
  var ans = answers; answers = function () { var q = Date.now(), v = ans(); if (Date.now() - q > 80) rows.push('      answers() took ' + (Date.now() - q) + ' ms'); return v }
  var h0 = hide; hide = function () { var q = Date.now(); h0(); rows.push('      hide took ' + (Date.now() - q) + ' ms') }
  function trace(on, more) {""")
put("  return [theirs ? 'person' : 'hid', n, person.pid, person.clicked()].join(' ')", "  trace(person.look(), ' END')\n  $(rows.join('\\n')).writeToFileAtomicallyEncodingError('%s', true, 4, $())\n  return [theirs ? 'person' : 'hid', n, person.pid, person.clicked()].join(' ')" % TRACE)
open(p, 'w').write(s)

CLICK = '''ObjC.import('AppKit'); ObjC.import('CoreGraphics')
function run(a) {
  var ms = Number(a[0]), x = Number(a[1]), y = Number(a[2]), end = Date.now() + 25000
  function up() { return $.NSRunningApplication.runningApplicationsWithBundleIdentifier('com.google.Chrome').count > 0 }
  $.NSFileManager.defaultManager.createFileAtPathContentsAttributes(a[3], $(), $())
  while (!up() && Date.now() < end) delay(0.005)
  var t = Date.now()
  delay(ms / 1000)
  var c = Date.now()
  ;[5, 1, 2].forEach(function (k) { $.CGEventPost(0, $.CGEventCreateMouseEvent($(), k, $.CGPointMake(x, y), 0)); delay(0.05) })
  return t + ' ' + c
}'''

def icon(name):
    out = sh('/usr/bin/osascript', '-e', 'tell application "System Events" to get {position, size} of UI element "%s" of list 1 of process "Dock"' % name)
    try:
        x, y, w, h = [int(v) for v in out.split(',')]
        return x + w // 2, y + h // 2
    except ValueError:
        return None

CASES = [('finder', 'Finder', ms) for ms in (0, 0, 100, 100, 200)] + [('chrome', 'Google Chrome', ms) for ms in (0, 100, 200, 2200, 2500, 2700, 2900, 3200, 3600)] + [('none', '', 0)]
try:
    db = HOME + '/Library/Application Support/com.apple.TCC/TCC.db'
    cols = 'service,client,client_type,auth_value,auth_reason,auth_version,csreq,policy_id,indirect_object_identifier_type,%s,%s,flags'
    sh('sudo', '-n', '/usr/bin/sqlite3', db, "insert or replace into access (%s) select %s from access where service = 'kTCCServiceAppleEvents' and "
       "indirect_object_identifier = 'com.apple.finder'" % (cols % ('indirect_object_identifier', 'indirect_object_code_identity'), cols % ("'com.google.Chrome'", 'NULL')))
    for app_ in ('/Applications/Google Chrome.app', '/System/Applications/Calculator.app'):
        sh('defaults', 'write', 'com.apple.dock', 'persistent-apps', '-array-add', '<dict><key>tile-data</key><dict><key>file-data</key><dict><key>_CFURLString</key><string>%s</string><key>_CFURLStringType</key><integer>0</integer></dict></dict></dict>' % app_, env=dict(os.environ, HOME=HOME))
    sh('defaults', 'write', 'com.apple.dock', 'show-recents', '-bool', 'false', env=dict(os.environ, HOME=HOME))
    sh('killall', 'Dock')
    with open(T + '/notes.txt', 'w') as f:
        f.write('The notes of a press job.\n')
    sh('open', T + '/A folder')
    sh('open', '-a', 'TextEdit', T + '/notes.txt')
    a = src.index("        sh('sudo', '-n', 'xattr'")
    b = src.index("        chrome.kill()")
    c = src.index("        base = HOME + ")
    d = src.index("        def starts(do=None):")
    import textwrap
    exec(textwrap.dedent(src[a:b] + src[c:d]))
    for page in ('about:blank', PAGE):
        sh('open', '-b', 'com.google.Chrome', page, env={'PATH': '/usr/bin:/bin', 'HOME': HOME})
        until(main_chrome, 60)
        until(chromes, 60)
        if page != PAGE:
            quits()
    print('chromes', until(lambda: [c for c in chromes() if c[1] == 'order'], 60), flush=True)
    quits()
    until(lambda: icon('Google Chrome') and icon('Calculator'), 20)
    where = {n: icon(n) for n in ('Finder', 'Google Chrome', 'Calculator')}
    print('dock', where, flush=True)
    jobs = [c for k in range(repeats) for i, c in enumerate(CASES) if i % parts == part]
    for name, target, ms in jobs:
        shutil.rmtree(KIT, ignore_errors=True)
        os.makedirs(KIT)
        for f in (TRACE, T + '/ready'):
            if os.path.exists(f):
                os.remove(f)
        between()
        still()
        c = None
        if target:
            c = subprocess.Popen(['/usr/bin/osascript', '-l', 'JavaScript', '-e', CLICK, str(ms), str(where[target][0]), str(where[target][1]), T + '/ready'], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
            until(lambda: os.path.exists(T + '/ready'))
        n = len(log())
        out = cw('js', '1 + 1', own=True)
        said = c.communicate(timeout=40)[0].strip() if c else ''
        time.sleep(1)
        PID = main_chrome()
        s = still()
        rows = open(TRACE).read().split('\n') if os.path.exists(TRACE) else ['t0 0']
        t0 = int(rows[0].split()[1])
        try:
            when = 'pid seen at %d, click at %d' % tuple(int(v) - t0 for v in said.split())
        except (ValueError, TypeError):
            when = said
        went = s.get('app')
        good = {'none': 'TextEdit', 'chrome': 'Google Chrome', 'finder': 'Finder', 'new app': 'Calculator'}[name]
        print('\n#### %s %s ms: %s  (app %s, windows %s)  %s\n%s\n  log: %s' % (name, ms, 'GOOD' if went == good else 'LOST' if name == 'chrome' else 'WRONG', went, s.get('windows'), when,
              '\n'.join('   ' + r for r in rows[1:]), log()[n:].strip().replace('\n', '\n       ')), flush=True)
        sh('killall', 'Calculator')
        for i in kits():
            close(i)
        quits()
finally:
    sh('killall', 'Google Chrome')
    sh('killall', 'TextEdit')
    shutil.rmtree(T, ignore_errors=True)
