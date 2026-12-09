"""Test the **Needs:** line of What's new notes (tools/whats-new.py) on a temp copy of the notes: the line is read,
only a known switch passes the check, `build` puts it in index.json, and a note without it has an empty list.
It also checks that the notes about the Orchestrator's parts carry the line and the others do not.
The app side (the notes hide while the switch is off) is tools/whats-new-needs-test.swift.
Run: /usr/bin/python3 tools/whats-new-test.py"""
import importlib.util, json, os, shutil, sys, tempfile

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
spec = importlib.util.spec_from_file_location('wn', os.path.join(REPO, 'tools', 'whats-new.py'))
wn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wn)
passed, failed = [], []


def check(name, ok, detail=''):
    (passed if ok else failed).append(name)
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok or detail == '' else '\n        ' + str(detail)[:600]))


tmp = tempfile.mkdtemp(prefix='whats-new-test-')
notes = os.path.join(tmp, 'whats-new')
os.makedirs(notes)
wn.NOTES = notes
wn.ROOT = tmp
for ext in ('.png',):
    for suffix in ('', '-dark'):
        shutil.copy(os.path.join(REPO, 'whats-new', 'open-items-file%s%s' % (suffix, ext)), os.path.join(notes, 'press-sheet%s%s' % (suffix, ext)))

BASE = """# Press sheet is saved

**Icon:** checklist

**Kind:** New
{needs}
Each press sheet is now saved in one file.

- Open the file to read the sheet.
- To start, turn on **Orchestrator** in **Settings**.

![A press sheet in a file.](press-sheet.png)
"""


def write(needs):
    p = os.path.join(notes, 'press-sheet.md')
    open(p, 'w').write(BASE.format(needs=('\n**Needs:** %s\n' % needs) if needs is not None else ''))
    return p


p = write(None)
check('no Needs line: the list is empty and the note passes', wn.parse(p)['needs'] == [] and wn.problems(p) == [], wn.problems(p))
p = write('orchestrator')
check('Needs: orchestrator is read', wn.parse(p)['needs'] == ['orchestrator'])
check('Needs: orchestrator passes the check', wn.problems(p) == [], wn.problems(p))
p = write('orchestrator, orchestrator')
check('the same value twice still passes', wn.problems(p) == [], wn.problems(p))
p = write('bypass')
check('an unknown switch fails the check, and the message names it',
      any('bypass' in x and 'Needs' in x for x in wn.problems(p)), wn.problems(p))
p = write('orchestrator')
out = os.path.join(tmp, 'out')
wn.build(out)
idx = json.load(open(os.path.join(out, 'index.json')))
check('build puts needs in index.json', idx[0]['id'] == 'press-sheet' and idx[0]['needs'] == ['orchestrator'], idx)
write(None)
wn.build(out)
check('build gives a note with no Needs line an empty list', json.load(open(os.path.join(out, 'index.json')))[0]['needs'] == [])

# The notes in this repo: the ones about the Orchestrator's parts say so, the others have no Needs line.
wn.NOTES = os.path.join(REPO, 'whats-new')
ORCHESTRATOR_ONLY = ('open-items-card-on-phone', 'open-items-file', 'open-items-made-for-you', 'open-items-stale-work', 'open-items-steps',
                     'production-guard-switch', 'stale-agents-stop')
got = {os.path.basename(f)[:-3]: wn.parse(f)['needs'] for f in wn.note_files()}
check('each note about an Orchestrator part has Needs: orchestrator',
      all(got.get(s) == ['orchestrator'] for s in ORCHESTRATOR_ONLY), {s: got.get(s) for s in ORCHESTRATOR_ONLY})
check('no other note has a Needs line', [s for s, v in got.items() if v and s not in ORCHESTRATOR_ONLY] == [],
      [s for s, v in got.items() if v and s not in ORCHESTRATOR_ONLY])
check('every note in the repo passes the check', all(wn.problems(f) == [] for f in wn.note_files()))

shutil.rmtree(tmp, ignore_errors=True)
print(f'\n{len(passed)} passed, {len(failed)} failed')
sys.exit(1 if failed else 0)
