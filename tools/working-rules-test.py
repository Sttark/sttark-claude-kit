#!/usr/bin/python3
"""Tests that the Sttark working rules reach a session whole (working-rules-hook.py with a part number), on copies:
a temporary Kit folder and log. Claude Code shows a session at most 10,000 characters of one hook's text; past that
it shows only the first 2,000, and every rule after them is lost. build.sh runs this test, so a release whose rules
need more parts than install-hooks.py adds, or a part over SIZE, does not build.
Also tests the "Multiple choice questions" part: the rule it adds after the rules while it is on (none with its off
marker), only in a session a person talks to (not a claude -p run, not a builder), and the q ask that a prompt of
only q gets. Also tests the "Simplified Technical English" switch: with its off marker, the last rule gives the style to the
person's own instructions, and the reply check notes only a go it did not need (with a stand-in for the model).
Also tests the Sttark skills (Resources/skills/<name>/SKILL.md): each has its name, a description that says when to
load it, the Kit's mark and no person's name, and SKILL.md names each of its other files (references/, scripts/);
and install-hooks.py, on a temporary home folder, puts them in ~/.claude/skills with their subfolders, brings back
the Kit's text after a change on the Mac, removes one the Kit dropped, never touches a folder without the mark, and
takes them out with the working rules switch off and on --remove.
Run: /usr/bin/python3 tools/working-rules-test.py"""
import importlib.util, json, os, re, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, 'Resources/hooks/working-rules-hook.py')
INSTALL = os.path.join(ROOT, 'Resources/hooks/install-hooks.py')
tmp = tempfile.mkdtemp(prefix='kit-rules-')
SERVER = ('claude --print --sdk-url https://api.example.com/v1/code/sessions/cse_01Person --session-id cse_01Person '
          '--input-format stream-json --output-format stream-json')
os.environ.update(STTARK_KIT_DIR=tmp, STTARK_KIT_LOG=os.path.join(tmp, 'log'), STTARK_CLAUDE_ARGS=SERVER)
os.environ.pop('CLAUDE_CODE_BRIDGE_SESSION_ID', None)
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
cards = load(os.path.join(os.path.dirname(HOOK), 'cards.py'), 'cards')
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
WAIT = open(os.path.join(ROOT, 'Resources/hooks/wait.py')).read()
check('claude-wait itself says how to pick the deadline (--help) and gives the handoff line (its output)',
      'Put the deadline and its reason in --why' in WAIT and 'End your turn with one handoff line' in WAIT)


def constant(path, name):
    """A string constant of a hook, read without running the hook."""
    import ast
    for n in ast.parse(open(path).read()).body:
        if isinstance(n, ast.Assign) and any(getattr(t, 'id', '') == name for t in n.targets):
            return ast.literal_eval(n.value)
    return ''


# One home for each instruction: a session gets the rules, the Kit's other texts and a skill at once, so a rule is
# in one of them, and a text that restates one at the moment it applies says the same thing.
skill = {n: open(os.path.join(ROOT, 'Resources/skills', n, 'SKILL.md')).read()
         for n in os.listdir(os.path.join(ROOT, 'Resources/skills'))
         if os.path.isfile(os.path.join(ROOT, 'Resources/skills', n, 'SKILL.md'))}
BROWSER = constant(os.path.join(ROOT, 'Resources/hooks/effort-hook.py'), 'BROWSER_RULE')
check('one rule for the end of turn, with the status table in it',
      len([r for r in rules if 'End of turn' in r or 'end of turn' in r]) == 1
      and any(r.startswith('- End of turn:') and 'table' in r and 'one line when nothing is left' in r for r in rules))
check('a question is not an instruction is in the answer-first rule, not a rule of its own',
      len([r for r in rules if 'question is not an instruction' in r]) == 1
      and not any(r.startswith('- A question is not') for r in rules))
check('the attachment and number check is in the rules, not again in the drafts skill',
      'open each attachment to check that it is what its label says' in w.RULES
      and 'open each attachment' not in skill.get('sttark-message-drafts', ''))
check('an automatic step that misses its first chance is in the rules, not again in the purchases skill',
      'first chance' in w.RULES and 'first chance' not in skill.get('sttark-purchases', ''))
check('the sign-in rule is in the browser rule, not again in the purchases skill',
      'find out why and fix it' in BROWSER and 'only for a code you cannot read' in BROWSER
      and 'password manager\'s fill. When it does not fill' not in skill.get('sttark-purchases', ''))
AGENTS_SKILL = skill.get('sttark-agents', '')
REPO_SKILL = skill.get('sttark-repo-work', '')
WAITS_SKILL = skill.get('sttark-waits', '')
check('the no-fork rule has one home, the agents skill: not in the rules, not in another skill',
      'Do not use fork agents' in AGENTS_SKILL and 'fork' not in w.RULES
      and not any('fork' in t for n, t in skill.items() if n != 'sttark-agents'))
check('several tasks get an agent each only when they are larger than a small change',
      'several larger tasks' in AGENTS_SKILL and 'Do small changes in the chat' in AGENTS_SKILL)
check('the rules keep when to use an agent and point to the skills for agents, repo work and waits',
      'parts that run at the same time, long reads' in w.RULES
      and all('Load ' + n in w.RULES or n + ' before' in w.RULES for n in ('sttark-agents', 'sttark-repo-work', 'sttark-waits')))
GO_RULE = next((r for r in rules if r.startswith('- Do not ask for a go')), '')
check('the go rule says a deploy of your own checked repo work is not publishing, so a session merges and deploys it',
      'A deploy of your own repo work after its checks pass is not publishing: merge, deploy and check it live. Ask first '
      'only for a migration or downtime.' in GO_RULE, GO_RULE)
check('the rules say to pull and read the docs before repo work, and to read a task or plan and its history before a '
      'comment', '- Before repo work, pull and read the project docs. Before you comment on a task or a plan, read it, '
      'all its comments and the related work.' in rules)
check('the pointer line says to load sttark-lead-and-builder before work that needs a pull request',
      any(r.startswith('- Load sttark-agents') and 'sttark-lead-and-builder before work that needs a pull request' in r
          for r in rules))
check('the waits skill says when and points at claude-wait --help for the forms and the deadline, which are not in it '
      'or in the rules',
      all(s in WAITS_SKILL for s in ('claude-wait --help', 'channel that the answer comes on', 'safety net', 'handoff line'))
      and not any(s in w.RULES + WAITS_SKILL for s in ('check-script', 'check-prompt', '--query', '--mailbox', 'email-reply',
                                                       'weekends', 'You can archive this session'))
      and '--why' not in w.RULES)
check('the waits skill: an ask that the person drops until a set time gets a claude-wait at for that time in the same '
      'turn, as a command that runs (--why), and shows as dropped until then; the description names the case',
      'set `claude-wait at <that time> --what "<the ask>" --why "<what to do then>"` in the same turn. Show the ask as '
      'dropped until that time.' in WAITS_SKILL
      and 'when the person drops an ask until a set time' in WAITS_SKILL.split('\n---\n', 1)[0])
HEAVY_SKILL = skill.get('sttark-heavy-jobs', '')
check('the heavy jobs skill: one run alone first, more at once only when the sum fits, memory and swap read before each '
      'start, no nohup loop, files that stay after a restart, the rule in the agent\'s brief, and what to do when the '
      'Kit stops a start',
      all(t in HEAVY_SKILL for t in ('Run one job alone first and read its peak memory',
                                     'only when the sum of their peaks fits in the free memory', 'sysctl vm.swapusage',
                                     'never with `nohup` or `&` in a loop', 'not in `/tmp` or a scratchpad',
                                     'Put these rules in the brief of each agent', 'wait for the running jobs to end')))
check('the UI line (see it rendered) is in the repo work skill, not in the rules',
      'See it rendered before you call it done' in REPO_SKILL and 'rendered' not in w.RULES)
check('the drawings skill says north-up once', skill.get('sttark-drawings-and-cad', '').count('north-up') == 1)
check('both skills with review rounds say the same: a new reviewer each round, not an earlier one resumed',
      all('start a new review agent for each round' in skill.get(n, '') and 'not your conclusions' in skill.get(n, '')
          and 'Do not resume an earlier reviewer' in skill.get(n, '') for n in ('sttark-drawings-and-cad', 'sttark-ui-review')))
check('the UI review skill is for Sttark web apps only, as its content is',
      'UI work on such an app is done' in skill.get('sttark-ui-review', ''))
check('a draft in a person\'s voice is not held to STE: the rules say so and the check skips it',
      'A draft in a person\'s voice keeps their words' in w.RULES and 'Skip a draft in a person\'s voice' in w.CHECK)
check('the go check allows the check-in that the plan rule asks for when the work grows past its step count',
      'If the work grows past that step count, stop and check in' in w.RULES
      and 'grew past the step count of the plan' in w.CHECK)
check('the stranger rule says "stands without this chat", so a reply in a running thread is not held to it',
      'stands without this chat' in w.RULES and 'for a stranger' not in w.RULES)
check('the agents skill says to use no fork agents, to give exact files in a brief and to stop an agent when its spec '
      'changes', 'Do not use fork agents' in AGENTS_SKILL and 'exact files' in AGENTS_SKILL
      and 'Never add scope with SendMessage' in AGENTS_SKILL)
check('no em-dash or double hyphen in the rules', '\u2014' not in w.RULES and ' -- ' not in w.RULES)
check('the repo work skill says a deploy of repo work after its checks is not publishing, and to ask only for a '
      'migration or downtime; the reply check still knows it',
      'A deploy of your repo work after its checks pass is not publishing' in REPO_SKILL
      and 'Ask first only for a migration or downtime' in REPO_SKILL
      and 'A deploy of the session\'s own repo work after its checks pass is not publishing' in w.CHECK)
check('the status table row is the reminder: no question again in prose after the second time',
      'The row is the reminder: after the second time, do not ask its question again in prose' in w.RULES)
check('the memory rule: facts and pointers only, a rule on how Claude works is a Kit change',
      'Memory holds only facts and pointers' in w.RULES and 'propose a Kit change, not a memory' in w.RULES)
check('the agent rules from #195 stand, in the agents skill (no fork agents, no scope with SendMessage)',
      'Do not use fork agents' in AGENTS_SKILL and 'Never add scope with SendMessage' in AGENTS_SKILL)
check('the repo work skill keeps repos small: only the changed part\'s tests before a pull request, no CI check repeated '
      'in an AGENTS.md, the old version deleted with its replacement, docs that say only what is true now',
      all(t.lower() in REPO_SKILL.lower() for t in (
          'Pull latest from remote before you work', 'read a task, all its comments and the related work',
          'run only the tests for the part you changed', 'No AGENTS.md tells agents to repeat a CI check',
          'deletes the old version in the same pull request', 'say only what is true now', 'the history is in git')))
check('the lead and builder skill points to the agents skill, not to a rule that moved',
      '`sttark-agents`' in skill.get('sttark-lead-and-builder', '') and 'Agents rule' not in skill.get('sttark-lead-and-builder', ''))
check('the Kit\'s own AGENTS.md repeats no check that CI runs on a pull request (whats-new.py check)',
      'whats-new.py check' not in open(os.path.join(ROOT, 'AGENTS.md')).read())
check('no person\'s name in the rules', not PEOPLE.search(w.RULES), PEOPLE.search(w.RULES) and PEOPLE.search(w.RULES).group(0))
check('the rules stay short: one part, at most 4,000 characters (%d); a rule for one kind of work goes in a skill'
      % len(w.RULES), len(pieces) == 1 and len(w.RULES) <= 4000)
check('each later part says which part it is', all(p.startswith(w.MORE % (i + 2, len(pieces))) for i, p in enumerate(pieces[1:])))


def run(*args, sid='sid-test', prompt=None, claude=SERVER):
    data = {'session_id': sid}
    if prompt is not None:
        data['prompt'] = prompt
    r = subprocess.run(['/usr/bin/python3', HOOK] + list(args), input=json.dumps(data),
                       capture_output=True, text=True, env=dict(os.environ, STTARK_CLAUDE_ARGS=claude))
    return r.stdout.strip()


def said(*args, **kw):
    o = run(*args, **kw)
    return json.loads(o)['hookSpecificOutput']['additionalContext'] if o else ''


out = [run(str(i)) for i in range(1, w.PARTS + 1)]
texts = [json.loads(o)['hookSpecificOutput']['additionalContext'] for o in out if o]
check('the hook prints each part as its own text, and nothing for a part past the rules; the last part ends with '
      'the multiple choice rule', texts[:-1] == pieces[:-1] and texts[-1] == pieces[-1] + '\n' + w.MC_ON
      and all(not o for o in out[len(pieces):]), texts[-1][-200:])
check('with no part number it prints part 1 (a settings file from before)', said().startswith(pieces[0]))
json.dump({'sid-note': ['Use "begin", not "commence".']}, open(os.path.join(tmp, 'working-notes.json'), 'w'))
last = said(str(len(pieces)), sid='sid-note')
first = said('1', sid='sid-note') if len(pieces) > 1 else ''
check('the note from the last reply\'s check goes once, after the last part and the multiple choice rule',
      last.endswith(w.MC_ON + '\n\nFrom the check of your last reply: Use "begin", not "commence".')
      and 'From the check' not in first)
longest = pieces[-1] + '\n' + w.MC_ON + '\n\n' + w.Q_ASK + '\n\nFrom the check of your last reply: ' + ' '.join([w.MC_NOTE % 9 + ' ' + w.MC_NOTE_Q % 9] * 3)
check('the last part stays under 10,000 characters with the multiple choice rule and three notes (%d)' % len(longest),
      len(longest) < 10000)

# "Simplified Technical English": on, the last rule and the check of each reply; off, the person's own instructions set
# the style, and the reply check notes only a reply that asks for a go. The other rules never change.
STE_OFF = os.path.join(tmp, 'simplified-english.off')
check('style on (no off marker): the last rule is Simplified Technical English', pieces[-1].endswith(w.STE_RULE)
      and rules[-1] == w.STE_RULE.replace('\n', ' '), rules[-1])
check('no em-dash or person\'s name in the own style rule', '\u2014' not in w.OWN_RULE and not PEOPLE.search(w.OWN_RULE))
transcript = os.path.join(tmp, 'reply.jsonl')
with open(transcript, 'w') as f:
    for kind, words in (('user', 'How is the roll job?'),
                        ('assistant', 'The roll job was finished this morning, and nobody is waiting for it now.')):
        f.write(json.dumps({'type': kind, 'message': {'content': [{'type': 'text', 'text': words}]}}) + '\n')


def checked(answer, before=()):
    """What the next prompt gets after one reply check whose model answers `answer`: the notes."""
    real, w.ask = w.ask, lambda text, sid=None, transcript=None: answer
    w.notes(lambda a: a.__setitem__('sid-ste', list(before)))
    try:
        w.check({'session_id': 'sid-ste', 'transcript_path': transcript})
    finally:
        w.ask = real
    return w.pending({'session_id': 'sid-ste'})


MISS = 'waiting: wait'
check('style on: the check notes the words and the go',
      checked(MISS + '\nASKS FOR A GO') == [w.STE_NOTE % MISS + ' ' + w.GO])
open(STE_OFF, 'w').close()
off = [json.loads(o)['hookSpecificOutput']['additionalContext'] for o in (run(str(i)) for i in range(1, w.PARTS + 1)) if o]
off_rules = [l for p in off for l in p.split('\n') if l.startswith('- ')]
check('style off: only the last rule changes, to the person\'s own style, from the next prompt',
      off_rules == rules[:-1] + [w.OWN_RULE, w.MC_ON] and 'Simplified Technical English' not in ' '.join(off), off_rules[-2:])
check('style off: the check never notes words', checked(MISS) == [] and checked('OK') == [])
check('style off: a reply that asks for a go still gets that note, without the words',
      checked('ASKS FOR A GO') == [w.GO] and checked(MISS + '\nASKS FOR A GO') == [w.GO])
check('style off: a note on words saved before is dropped, and the other notes stay',
      checked('OK', [w.STE_NOTE % MISS, w.STE_NOTE % MISS + ' ' + w.GO, w.MC_NOTE_Q % 1]) == [w.GO, w.MC_NOTE_Q % 1])
os.remove(STE_OFF)
check('style on again: the rule is back', said(str(len(pieces))).startswith(pieces[-1]))

# "Multiple choice questions": the rule after the rules while the switch is on, only in a session a person talks to.
check('the 🔴 row fits both settings: its options, or "on the card" when a card asks it, and the picture link',
      '🔴 Needs you (say what; for a decision, its options or "on the card", and a link to a picture)' in w.RULES)
check('on: the reply and the table first, then all the questions at once with AskUserQuestion as the last step',
      'write the reply and the end table first. Then, as the last step of the turn, ask them all at once with '
      'AskUserQuestion' in w.MC_ON)
check('on: each question stands alone, 2 or 3 options with the pick first and "(Recommended)", then "Not now"; up to 4 '
      'in one call and a dependent question in a later call', all(t in w.MC_ON for t in (
          'Each question stands alone', 'as they often see only the card', '2 or 3 real options',
          'your pick first with "(Recommended)"',
          'last "Not now", always with the description "Keep it open and ask later" and no other meaning',
          'up to 4 in one call', 'depend on an earlier answer goes in a later call')))
check('on: a question put off stays as its row marked "not now", and comes back on a card only when the person asks '
      'or the work is blocked, and then says so', all(t in w.MC_ON for t in (
          'answered "Not now" or skipped stays as its 🔴 row, marked "not now"', 'Do not put it on a card again unless',
          'says "interview me" or asks for the open questions', 'the work cannot go on without it',
          'say in the question that it blocks the work')) and w.NOT_NOW == 'not now')
check('on: not for a go on clear work, a fact you can find or open design; exactly one open question goes in the '
      'table only', all(t in w.MC_ON for t in ('Not for a go on clear work that can be undone', 'a fact you can find',
                                              'ask that in prose', 'Exactly one open question: in the table only, no card')))
check('on: questions that someone else asks the person (a reply drafted for them) go on cards before the draft',
      'Questions that someone else asks the person, such as in a reply you draft for them, are the person\'s decisions '
      'too: ask them on cards before you write the draft, not after.' in w.MC_ON)
check('on: while "not now" questions are open and no card shows, the turn ends with the q line after the table',
      'While such questions are open and no card shows in this turn, end the turn with one line after the table: '
      '"Type `q` to answer the N open questions."' in w.MC_ON and w.Q_LINE.search('Type `q` to answer the 2 open questions.'))
check('the q ask: each "not now" question again on a card, one at a time, still with "Not now"; none open says so',
      all(t in w.Q_ASK for t in ('each open question marked "not now" again on a card with AskUserQuestion, one at a time',
                                 'still "Not now" last', 'When none is open, say so in one line')))
check('on: news that closes a card is done first, then what is still open goes on one new card, also a single question; '
      'the check knows the words that cards.py puts in the session', 'When news closes a card, do the news, then ask what is '
      'still open on one new card, also a single question.' in w.MC_ON and w.CLOSED_BY_NEWS[0] in cards.NOTE
      and w.CLOSED_BY_NEWS[0] in cards.BEFORE and w.CLOSED_BY_NEWS[1] in cards.NOTE_TYPED and w.CLOSED_BY_NEWS[1] in cards.BEHIND)
check('the multiple choice text is short, as every prompt carries it (%d, q %d)' % (len(w.MC_ON), len(w.Q_ASK)),
      len(w.MC_ON) <= 1400 and len(w.Q_ASK) <= 300)
check('no em-dash or person\'s name in the multiple choice text',
      not any('\u2014' in t or PEOPLE.search(t) for t in (w.MC_ON, w.MC_NOTE, w.MC_NOTE_Q, w.Q_ASK)))
lastn = str(len(pieces))
check('on (no off marker) for a person\'s session: the rule', said(lastn).endswith(w.MC_ON))
open(os.path.join(tmp, 'multiple-choice.off'), 'w').close()
check('the switch off (its marker in the Kit\'s folder): no rule, from the next prompt; the rows stay as the rules say',
      said(lastn) == pieces[-1])
os.remove(os.path.join(tmp, 'multiple-choice.off'))
check('a claude -p run gets no multiple choice rule', said(lastn, claude='claude -p "count the rolls"') == pieces[-1])
check('a print-mode copy that an app feeds (stream-json input) is a person\'s session',
      said(lastn, claude='claude --print --input-format stream-json --output-format stream-json').endswith(w.MC_ON))
check('a Kit copy with Remote Control is a person\'s session',
      said(lastn, claude='claude --resume 1234 --remote-control').endswith(w.MC_ON))
json.dump({'builders': {'cse_01Builder': {'cse': 'cse_01Builder', 'lead': 'cse_01Person', 'at': 1}}},
          open(os.path.join(tmp, 'state.json'), 'w'))
check('a builder gets no multiple choice rule (its questions go to its lead)',
      said(lastn, claude=SERVER.replace('cse_01Person', 'cse_01Builder')) == pieces[-1])
check('its lead does', said(lastn).endswith(w.MC_ON))
for p_ in ('q', ' Q ', 'Q'):
    check('a prompt that is only %r: the q ask after the rule' % p_,
          said(lastn, prompt=p_) == pieces[-1] + '\n' + w.MC_ON + '\n\n' + w.Q_ASK)
for p_ in ('q please', 'quit', 'interview me', 'what is q?'):
    check('a prompt with more than q (%r) gets no q ask' % p_, said(lastn, prompt=p_) == pieces[-1] + '\n' + w.MC_ON)
check('a builder gets no q ask', said(lastn, prompt='q', claude=SERVER.replace('cse_01Person', 'cse_01Builder'))
      == pieces[-1])
open(os.path.join(tmp, 'multiple-choice.off'), 'w').close()
check('the switch off: no q ask (no "not now" question without cards)', said(lastn, prompt='q') == pieces[-1])
os.remove(os.path.join(tmp, 'multiple-choice.off'))
os.remove(os.path.join(tmp, 'state.json'))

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
    # A skill's other files (references/, scripts/): SKILL.md names each one, so a session finds it, and each name
    # it gives is there; and none has an em-dash or a person's name.
    extra = sorted(os.path.relpath(os.path.join(r, f), os.path.join(SKILLS, n))
                   for r, _, fs in os.walk(os.path.join(SKILLS, n)) for f in fs
                   if (f != 'SKILL.md' or r != os.path.join(SKILLS, n)) and not f.startswith('.'))
    named = set(re.findall(r'`((?:references|scripts)/[^`\s]+)`', text))
    check('%s: SKILL.md names each of its other files, and each file it names is there (%s)' % (n, ', '.join(extra) or 'none'),
          set(extra) == named, sorted(set(extra) ^ named))
    for rel in extra:
        body = open(os.path.join(SKILLS, n, rel), encoding='utf-8').read()
        check('%s/%s: no em-dash, no person\'s name' % (n, rel), '—' not in body and ' -- ' not in body
              and not PEOPLE.search(body), (PEOPLE.search(body) or [''])[0])
check('the drafts skill carries the Sttark voice, inside and outside Sttark, and reads the person\'s my-voice file',
      all(s in skill.get('sttark-message-drafts', '') for s in ('## How Sttark sounds', '## Outside Sttark',
          '~/.claude/skills/my-voice/SKILL.md', 'Learned from edits', 'name: my-voice'))
      and 'sttark-claude-kit-skill' not in skill.get('sttark-message-drafts', '').split('name: my-voice')[1])
check('the suppliers skill points to the purchases and drafts skills, not their rules again (card fill, signature)',
      all(s in skill.get('sttark-suppliers', '') for s in ('`sttark-purchases`', '`sttark-message-drafts`'))
      and not any(s in skill.get('sttark-suppliers', '').lower() for s in ('clipboard', 'signature', 'password manager')))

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


def kit_files(n):
    """{'<name>/<relative path>': bytes} of every file in a Kit skill's folder, subfolders too."""
    out = {}
    for root, _, files in os.walk(os.path.join(SKILLS, n)):
        for f in files:
            out[os.path.relpath(os.path.join(root, f), SKILLS)] = open(os.path.join(root, f), 'rb').read()
    return out


out = install()
got = snapshot()
check('install puts each Kit skill in ~/.claude/skills, the same as in the Kit (%s)' % out,
      all(got.get(n + '/SKILL.md') == kit(n) for n in names) and 'skills ' in out)
deep = {k: v for n in names for k, v in kit_files(n).items() if k.count('/') > 1}
check('install puts in each skill\'s whole folder, its subfolders too (%d files in references/ and scripts/)' % len(deep),
      deep and all(got.get(k) == v for k, v in deep.items()))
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
def lead_hook():
    try:
        s = json.load(open(os.path.join(home, '.claude', 'settings.json')))
    except (OSError, ValueError):
        return False
    return any('--prompt-hook' in h.get('command', '') for g in s.get('hooks', {}).get('UserPromptSubmit', [])
               for h in g.get('hooks', []))
check('the lead\'s builder status hook is in while the working rules are on', lead_hook())
out = install('--working', 'off')
got = snapshot()
check('the working rules switch off takes out the lead\'s builder status hook too, as it is part of the lead and '
      'builder feature', not lead_hook())
check('the working rules switch off takes out the Kit skills only (%s)' % out,
      not any(k.split('/')[0] in names for k in got) and 'youtube-picks/SKILL.md' in got and 'synced/abc/SKILL.md' in got)
check('a start while the switch is off adds no skills', install() == 'unchanged' and snapshot() == got)
out = install('--working', 'on')
check('the switch on puts them back (%s)' % out, all(snapshot().get(n + '/SKILL.md') == kit(n) for n in names))
check('the switch on puts the lead\'s builder status hook back', lead_hook())
install('--remove')
check('--remove (uninstall) takes out the Kit skills and leaves the person\'s',
      sorted({k.split('/')[0] for k in snapshot()}) == ['synced', 'youtube-picks'])

print('ok' if not fails else '%d failed' % len(fails))
sys.exit(1 if fails else 0)
