#!/usr/bin/python3
"""Tests that the Sttark working rules reach a session whole (working-rules-hook.py with a part number), on copies:
a temporary Kit folder and log. Claude Code shows a session at most 10,000 characters of one hook's text; past that
it shows only the first 2,000, and every rule after them is lost. build.sh runs this test, so a release whose rules
need more parts than install-hooks.py adds, or a part over SIZE, does not build.
Also tests the Sttark skills (Resources/skills/<name>/SKILL.md): each has its name, a description that says when to
load it, the Kit's mark and no person's name; and install-hooks.py, on a temporary home folder, puts them in
~/.claude/skills, brings back the Kit's text after a change on the Mac, removes one the Kit dropped, never touches a
folder without the mark, and takes them out with the working rules switch off and on --remove.
Run: /usr/bin/python3 tools/working-rules-test.py"""
import importlib.util, json, os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, 'Resources/hooks/working-rules-hook.py')
INSTALL = os.path.join(ROOT, 'Resources/hooks/install-hooks.py')
tmp = tempfile.mkdtemp(prefix='kit-rules-')
os.environ.update(STTARK_KIT_DIR=tmp, STTARK_KIT_LOG=os.path.join(tmp, 'log'))
fails = []
PEOPLE = re.compile(r'\b(Dan|Daniel|Frist|Kevin|Wilson|Mike|Dawson|Griffin|Cole|Nathan|Amanda)\b')


def check(what, ok, got=None):
    print(('ok    ' if ok else 'FAIL  ') + what + ('' if ok or got is None else ': %r' % (got,)))
    if not ok:
        fails.append(what)


def load(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


w = load(HOOK, 'rules')
pieces = w.parts()
check('the rules fit in the parts install-hooks.py adds (%d of %d)' % (len(pieces), w.PARTS), len(pieces) <= w.PARTS)
check('each part is at most %d characters (%s)' % (w.SIZE, ', '.join(str(len(p)) for p in pieces)),
      all(len(p) <= w.SIZE for p in pieces))
check('install-hooks.py adds one hook entry per part', load(INSTALL, 'install').WORKING_PARTS == w.PARTS)
rules = [l for l in w.RULES.strip('\n').split('\n') if l.startswith('- ')]
lines = [l for p in pieces for l in p.split('\n') if l.startswith('- ')]
check('every rule is in exactly one part, in order (%d rules)' % len(rules), lines == rules)
check('part 1 starts with the lead line', pieces[0].startswith(w.LEAD))
check('a rule for a Kit prompt is in that prompt, not here (wait ended, new messages, own reply, check-in)',
      not any(s in w.RULES for s in ('A wait you handed', 'New messages came in', 'replied themselves', 'Check-in:',
                                     'claude-notify', 'CronCreate')))
waits = [r for r in rules if r.startswith('- Waits on others:')]
check('the waits rule says when and points at claude-wait --help for the forms, which are not here',
      len(waits) == 1 and 'claude-wait --help' in waits[0] and 'channel that the answer comes on' in waits[0]
      and 'safety net' in waits[0] and '--why' in waits[0] and 'handoff line' in waits[0]
      and not any(s in w.RULES for s in ('check-script', 'check-prompt', '--query', '--mailbox', 'email-reply')))
check('the agent rule says to use no fork agents, to give exact files in a brief and to stop an agent when its spec changes',
      'Do not use fork agents' in w.RULES and 'exact files' in w.RULES and 'Never add scope with SendMessage' in w.RULES
      )
check('no em-dash or double hyphen in the rules', '\u2014' not in w.RULES and ' -- ' not in w.RULES)
check('the ask-first rule says a deploy of repo work after its checks is not publishing, and to ask only for a migration '
      'or downtime', 'A deploy of your repo work after its checks pass is not publishing' in w.RULES
      and 'Ask first only for a migration or downtime' in w.RULES
      and 'A deploy of the session\'s own repo work after its checks pass is not publishing' in w.CHECK)
check('the status table row is the reminder: no question again in prose after the second time',
      'The row is the reminder: after the second time, do not ask its question again in prose' in w.RULES)
check('the memory rule: facts and pointers only, a rule on how Claude works is a Kit change',
      'Memory holds only facts and pointers' in w.RULES and 'propose a Kit change, not a memory' in w.RULES)
check('the agent rules from #195 stand (no fork agents, no scope with SendMessage)',
      'Do not use fork agents' in w.RULES and 'Never add scope with SendMessage' in w.RULES)
check('no person\'s name in the rules', not PEOPLE.search(w.RULES), PEOPLE.search(w.RULES) and PEOPLE.search(w.RULES).group(0))
check('the rules stay short: one part, at most 7,000 characters (%d)' % len(w.RULES), len(pieces) == 1 and len(w.RULES) <= 7000)
check('each later part says which part it is', all(p.startswith(w.MORE % (i + 2, len(pieces))) for i, p in enumerate(pieces[1:])))


def run(*args, sid='sid-test'):
    r = subprocess.run(['/usr/bin/python3', HOOK] + list(args), input=json.dumps({'session_id': sid}),
                       capture_output=True, text=True, env=os.environ)
    return r.stdout.strip()


out = [run(str(i)) for i in range(1, w.PARTS + 1)]
texts = [json.loads(o)['hookSpecificOutput']['additionalContext'] for o in out if o]
check('the hook prints each part as its own text, and nothing for a part past the rules', texts == pieces
      and all(not o for o in out[len(pieces):]))
check('with no part number it prints part 1 (a settings file from before)', json.loads(run())['hookSpecificOutput']['additionalContext'] == pieces[0])
json.dump({'sid-note': ['Use "begin", not "commence".']}, open(os.path.join(tmp, 'working-notes.json'), 'w'))
last = json.loads(run(str(len(pieces)), sid='sid-note'))['hookSpecificOutput']['additionalContext']
first = json.loads(run('1', sid='sid-note'))['hookSpecificOutput']['additionalContext'] if len(pieces) > 1 else ''
check('the note from the last reply\'s check goes once, after the last part',
      last.endswith('From the check of your last reply: Use "begin", not "commence".') and 'From the check' not in first)
check('and stays under 10,000 characters there', len(last) < 10000, len(last))

# The Sttark skills: rules for one kind of work, in Resources/skills/<name>/SKILL.md, which install-hooks.py puts in
# ~/.claude/skills under the same switch. Here on a temporary home folder: never the person's own ~/.claude.
SKILLS = os.path.join(ROOT, 'Resources/skills')
inst = load(INSTALL, 'install2')
names = sorted(n for n in os.listdir(SKILLS) if os.path.isfile(os.path.join(SKILLS, n, 'SKILL.md')))
check('there are Sttark skills (%s)' % ', '.join(names), len(names) >= 5)
for n in names:
    text = open(os.path.join(SKILLS, n, 'SKILL.md')).read()
    head = text.split('\n---\n', 1)[0] if text.startswith('---\n') else ''
    meta = dict(l.split(': ', 1) for l in head.splitlines()[1:] if ': ' in l)
    check('%s: front matter with its own name and a description that says when to load it' % n,
          meta.get('name') == n and n.startswith('sttark-') and 'Load before' in meta.get('description', '')
          and len(meta.get('description', '')) <= 1024)
    check('%s: the Kit\'s mark, so the Kit knows its own' % n, inst.SKILL_MARK in text)
    check('%s: no em-dash, no person\'s name, no card digits' % n, '—' not in text and ' -- ' not in text
          and not PEOPLE.search(text) and not re.search(r'\b\d{4}\b(?! *-ton)', re.sub(r'R-410A|7\.5', '', text)),
          (PEOPLE.search(text) or re.search(r'\b\d{4}\b', text) or [''])[0])

home = os.path.join(tmp, 'home')
own = os.path.join(home, '.claude/skills')
os.makedirs(os.path.join(own, 'youtube-picks'))
open(os.path.join(own, 'youtube-picks/SKILL.md'), 'w').write('---\nname: youtube-picks\ndescription: mine\n---\nMine.\n')
os.makedirs(os.path.join(own, 'synced/abc'))
open(os.path.join(own, 'synced/abc/SKILL.md'), 'w').write('synced from claude.ai\n')
os.makedirs(os.path.join(own, 'sttark-old'))  # a skill a later Kit dropped
open(os.path.join(own, 'sttark-old/SKILL.md'), 'w').write('---\nname: sttark-old\n---\n%s -->\nOld.\n' % inst.SKILL_MARK)


def install(*args):
    env = dict(os.environ, HOME=home)
    r = subprocess.run(['/usr/bin/python3', INSTALL] + list(args), capture_output=True, text=True, env=env)
    return (r.stdout + r.stderr).strip()


def snapshot():
    out = {}
    for root, _, files in os.walk(own):
        for f in files:
            out[os.path.relpath(os.path.join(root, f), own)] = open(os.path.join(root, f), 'rb').read()
    return out


def kit(n):
    return open(os.path.join(SKILLS, n, 'SKILL.md'), 'rb').read()


out = install()
got = snapshot()
check('install puts each Kit skill in ~/.claude/skills, the same as in the Kit (%s)' % out,
      all(got.get(n + '/SKILL.md') == kit(n) for n in names) and 'skills ' in out)
check('the person\'s own skills stay as they are', got.get('youtube-picks/SKILL.md', b'').endswith(b'Mine.\n')
      and got.get('synced/abc/SKILL.md') == b'synced from claude.ai\n')
check('a Kit skill that the Kit no longer has is removed', 'sttark-old/SKILL.md' not in got and '-sttark-old' in out)
check('no temporary folder is left', not any(k.startswith('.') for k in got))
check('--status says the skills are in', json.loads(install('--status')).get('skills') is True)
check('a second install changes nothing', install() == 'unchanged')
open(os.path.join(own, names[0], 'SKILL.md'), 'a').write('An edit.\n')
out = install()
check('a Kit skill changed on the Mac gets the Kit\'s text again at the next start (%s)' % out,
      snapshot()[names[0] + '/SKILL.md'] == kit(names[0]) and out == 'skills ' + names[0])
open(os.path.join(own, names[1], 'SKILL.md'), 'w').write('My own, without the mark.\n')
install()
check('a skill without the Kit\'s mark is the person\'s: left as it is, also with a Kit skill\'s name',
      snapshot()[names[1] + '/SKILL.md'] == b'My own, without the mark.\n'
      and json.loads(install('--status')).get('skills') is False)
os.remove(os.path.join(own, names[1], 'SKILL.md'))
install()
check('an empty folder with a Kit skill\'s name gets the Kit skill', snapshot().get(names[1] + '/SKILL.md') == kit(names[1]))
out = install('--working', 'off')
got = snapshot()
check('the working rules switch off takes out the Kit skills only (%s)' % out,
      not any(k.split('/')[0] in names for k in got) and 'youtube-picks/SKILL.md' in got and 'synced/abc/SKILL.md' in got)
check('a start while the switch is off adds no skills', install() == 'unchanged' and snapshot() == got)
out = install('--working', 'on')
check('the switch on puts them back (%s)' % out, all(snapshot().get(n + '/SKILL.md') == kit(n) for n in names))
install('--remove')
check('--remove (uninstall) takes out the Kit skills and leaves the person\'s',
      sorted({k.split('/')[0] for k in snapshot()}) == ['synced', 'youtube-picks'])

print('ok' if not fails else '%d failed' % len(fails))
sys.exit(1 if fails else 0)
