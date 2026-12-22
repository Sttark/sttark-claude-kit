#!/usr/bin/env python3
"""PROBE (temporary): the Dock's window, and the front app read in a loop."""
import os, subprocess, sys, time
if not os.environ.get('GITHUB_ACTIONS'):
    sys.exit(0)
def sh(*a, **k):
    p = subprocess.run(a, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, timeout=60, **k)
    return p.stdout.strip()
LIST = '''ObjC.import('CoreGraphics'); ObjC.import('AppKit')
var l = ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(17, 0)))
var s = $.NSScreen.mainScreen
function r(x) { return [x.origin.x, x.origin.y, x.size.width, x.size.height].join(',') }
l.map(function (w) { var b = w.kCGWindowBounds; return [w.kCGWindowOwnerName, w.kCGWindowLayer, w.kCGWindowAlpha, b.X, b.Y, b.Width, b.Height].join(' ') }).join('\\n') + '\\nframe ' + r(s.frame) + ' visible ' + r(s.visibleFrame)'''
def show(what):
    print('--- ' + what + '\n' + sh('osascript', '-l', 'JavaScript', '-e', LIST), flush=True)
sh('open', '-a', 'TextEdit'); time.sleep(3)
show('dock shown')
print(sh('osascript', '-e', 'tell application "System Events" to get {name, position, size} of every UI element of list 1 of process "Dock"'), flush=True)
LOOP = '''ObjC.import('AppKit'); ObjC.import('CoreGraphics')
var t0 = Date.now(), last = '', out = []
while (Date.now() - t0 < 5000) {
  var f = $.NSWorkspace.sharedWorkspace.frontmostApplication, t = ObjC.deepUnwrap(ObjC.castRefToObject($.CGWindowListCopyWindowInfo(17, 0))).filter(function (w) { return w.kCGWindowLayer === 0 })[0] || {}
  var s = ObjC.unwrap(f.localizedName) + '/' + t.kCGWindowOwnerName + '/' + $.NSRunningApplication.runningApplicationWithProcessIdentifier(t.kCGWindowOwnerPID || 1).active
  if (s !== last) { out.push((Date.now() - t0) + ':' + s); last = s }
  delay(0.01)
}
out.join('\\n')'''
p = subprocess.Popen(['osascript', '-l', 'JavaScript', '-e', LOOP], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
time.sleep(1.5); a = time.time(); sh('open', '-a', 'Finder'); print('Finder asked, open took %.2f' % (time.time() - a))
time.sleep(1.2); sh('open', '-a', 'TextEdit')
print('--- front app / top window / its app active, in one script\n' + p.communicate()[0], flush=True)
sh('defaults', 'write', 'com.apple.dock', 'autohide', '-bool', 'true'); sh('killall', 'Dock'); time.sleep(4)
show('dock hidden')
sh('osascript', '-l', 'JavaScript', '-e', '''ObjC.import('CoreGraphics'); ObjC.import('AppKit')
var f = $.NSScreen.mainScreen.frame, x = f.size.width / 2, h = f.size.height
for (var k = 0; k < 40; k++) { $.CGEventPost(0, $.CGEventCreateMouseEvent($(), 5, $.CGPointMake(x + k % 3, Math.min(h - 1, h - 40 + k)), 0)); delay(0.03) }
delay(1)''')
show('dock hidden, the pointer at the bottom edge')
sys.exit(1)
