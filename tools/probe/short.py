import sys
p = 'tools/claude-window-front-test.py'
s = open(p).read()
a = s.index("        # --- the person goes to Chrome while claude-window still looks"); b = s.index("        # --- Chrome does not run: claude-window starts it hidden")
s = s[:a] + s[b:]
a = s.index("        shutil.rmtree(KIT)\n        os.makedirs(KIT)\n        before, s, out, said, fronts = starts()"); b = s.index("        # Clicks on the Dock at a set time")
s = s[:a] + s[b:]
k = "for ms, name, when in ("
i = s.index(k); j = s.index("):\n", i)
s = s[:i] + "for ms, name, when in " + sys.argv[1] + s[j + 1:]
open(p, 'w').write(s)
