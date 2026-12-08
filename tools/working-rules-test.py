#!/usr/bin/python3
"""Tests that the Sttark working rules reach a session whole (working-rules-hook.py with a part number), on copies:
a temporary Kit folder and log. Claude Code shows a session at most 10,000 characters of one hook's text; past that
it shows only the first 2,000, and every rule after them is lost. build.sh runs this test, so a release whose rules
need more parts than install-hooks.py adds, or a part over SIZE, does not build.
Run: /usr/bin/python3 tools/working-rules-test.py"""
import importlib.util, json, os, re, shutil, subprocess, sys, tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOK = os.path.join(ROOT, 'Resources/hooks/working-rules-hook.py')
INSTALL = os.path.join(ROOT, 'Resources/hooks/install-hooks.py')
tmp = tempfile.mkdtemp(prefix='kit-rules-')
os.environ.update(STTARK_KIT_DIR=tmp, STTARK_KIT_LOG=os.path.join(tmp, 'log'))
fails = []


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
check('the agent rule says to use no fork agents, and to start a new agent with the facts from the chat in its brief',
      'Do not use fork agents' in w.RULES and 'Use a fork agent' not in w.RULES
      and 'put the facts it needs from the chat in its brief' in w.RULES)
check('no em-dash or double hyphen in the rules', '\u2014' not in w.RULES and ' -- ' not in w.RULES)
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


def orchestrator(on):
    json.dump({'orchestrator': on}, open(os.path.join(tmp, 'state.json'), 'w'))


# With Orchestrator on, OPEN.md takes the place of the asks table and of the end of turn rule (README item 44)
SWAPPED = ('- Before building,', '- Work like a manager,', '- When a prompt holds more than one ask,', '- End of turn:')
orchestrator(False)
check('Orchestrator off: the rules are exactly RULES, with the asks table and the end of turn rule in them',
      w.rules() == w.rules(False) == w.RULES and 'give a table with each ask and its status' in w.RULES
      and '- End of turn: where we stand, what is left, what you need from the person.' in w.RULES)
orchestrator(True)
orch = w.rules()
orules = [l for l in orch.split('\n') if l.startswith('- ')]
check('Orchestrator on: w.rules() and w.rules(True) are the same text', orch == w.rules(True))
check('Orchestrator on: the asks table rule is gone (no number the asks, no table of each ask and its status)',
      'number the asks' not in orch and 'give a table with each ask' not in orch and 'Nothing may go missing without' not in orch)
check('Orchestrator on: the old end of turn rule is gone', 'End of turn: where we stand' not in orch)
keep = [r for r in rules if not r.startswith(SWAPPED)]
check('Orchestrator on: every other rule is the same as in RULES (%d rules)' % len(keep), all(r in orules for r in keep))
open_rule = [r for r in orules if r.startswith('- Keep each open question')]
check('Orchestrator on: one rule keeps each question, action for the person and piece of work in OPEN.md with claude-open',
      len(open_rule) == 1 and all(s in open_rule[0] for s in ('OPEN.md', 'claude-open ask', '--why', '--rec', 'claude-open todo', 'claude-open work',
                                                              '--status', 'claude-open edit', 'ID', 'background')), open_rule)
WORK_END = "Close a work item when its work ends; parked work goes in the plan's backlog, not OPEN.md."
check('Orchestrator on: the OPEN.md rule says to close a work item when its work ends, and that parked work goes in the plan\'s backlog',
      len(open_rule) == 1 and WORK_END in open_rule[0], open_rule)
check('Orchestrator on: that sentence is in the orchestrate skill too',
      WORK_END in open(os.path.join(ROOT, 'Resources', 'skills', 'orchestrate', 'SKILL.md')).read())
STOP_AGENT = 'Stop an agent that wrote nothing for 30 minutes with TaskStop, and say why.'
check('Orchestrator on: the OPEN.md rule says to stop an agent that wrote nothing for 30 minutes with TaskStop, and to say why',
      len(open_rule) == 1 and STOP_AGENT in open_rule[0], open_rule)
check('Orchestrator on: that sentence is in the orchestrate skill too',
      STOP_AGENT in open(os.path.join(ROOT, 'Resources', 'skills', 'orchestrate', 'SKILL.md')).read())
check('Orchestrator on: that rule says never to print a table of asks, and to end each message with the line claude-open link prints',
      len(open_rule) == 1 and 'Never print a table of asks' in open_rule[0] and 'End each message with the line that claude-open link prints' in open_rule[0])
check('Orchestrator on: the todo rule names --why (why it is needed, one short sentence) and --steps (the exact command or steps), and how to write them',
      len(open_rule) == 1 and 'claude-open todo "<text>" --why "<why it is needed, one short sentence>" --steps "<the exact command or steps>"' in open_rule[0]
      and 'one --steps for each step' in open_rule[0], open_rule)
check('Orchestrator on: the rule writes a command in single quotes, --steps \'$ <command>\' (double quotes let the shell expand $VAR, $(...) and backticks)',
      len(open_rule) == 1 and "--steps '$ <command>'" in open_rule[0] and 'in single quotes' in open_rule[0]
      and '"$ <command>"' not in open_rule[0] and '--steps "$' not in open_rule[0], open_rule)
check('Orchestrator on: the rule says the link of claude-open link is the full path of OPEN.md and is not changed',
      len(open_rule) == 1 and 'full path of OPEN.md' in open_rule[0] and 'Do not change the line' in open_rule[0], open_rule)
open_flat = ' '.join(open_rule[0].split()) if open_rule else ''
FILE_CARD = 'Never send OPEN.md as a file card: the link line is the only way to show it.'
check('Orchestrator on: the rule says never a file card of OPEN.md, the link line is the only way, and names no Remote Control file card or SendUserFile',
      len(open_rule) == 1 and FILE_CARD in open_flat and 'Remote Control' not in open_flat and 'SendUserFile' not in open_flat, open_flat)
check('Orchestrator on: the rule has no web link and no "only in a turn that changes OPEN.md"',
      'web link' not in open_flat and 'only in a turn' not in open_flat and 'In other turns' not in open_flat, open_flat)
check('Orchestrator off: the rules do not mention the OPEN.md file card (OPEN.md is an Orchestrator file)',
      'OPEN.md' not in w.rules(False) and 'claude-open' not in w.rules(False))
manager_rule = [r for r in orules if r.startswith('- Work like a manager')]
CD_RULE = ('In the main session, never use cd in Bash. Use git -C <path> or a subshell ( cd <path> && ... ), so the session folder '
           'never moves. Agents can use cd in their own worktrees.')
check('Orchestrator on: the manager rule says the main session never uses cd in Bash (git -C or a subshell instead), and agents can in their worktrees',
      len(manager_rule) == 1 and CD_RULE in ' '.join(manager_rule[0].split()), manager_rule)
check('Orchestrator off: the rules have no cd rule (it is for the Orchestrator main session)', 'never use cd in Bash' not in w.rules(False))
end_rule = [r for r in orules if r.startswith('- End of turn:')]
check('Orchestrator on: the end of turn rule says the answer, then the OPEN.md link, and that what is left and needed goes in OPEN.md',
      len(end_rule) == 1 and 'the answer' in end_rule[0] and 'claude-open link' in end_rule[0] and 'OPEN.md' in end_rule[0]
      and 'what you need from the person' in end_rule[0].lower() and 'where we stand' not in end_rule[0], end_rule)
check('no em-dash or double hyphen in the orchestrator rules', '\u2014' not in orch and ' -- ' not in orch)
opieces = w.parts()
check('Orchestrator on: the rules still fit in the parts (%d of %d), each at most %d characters (%s)' % (len(opieces), w.PARTS, w.SIZE, ', '.join(str(len(p)) for p in opieces)),
      len(opieces) <= w.PARTS and all(len(p) <= w.SIZE for p in opieces))
olines = [l for p in opieces for l in p.split('\n') if l.startswith('- ')]
check('Orchestrator on: every rule is in exactly one part, in order', olines == orules)
out = [run(str(i)) for i in range(1, w.PARTS + 1)]
check('Orchestrator on: the hook prints the new rules', any('claude-open link' in json.loads(o)['hookSpecificOutput']['additionalContext'] for o in out if o))
orchestrator(False)
check('Orchestrator off again: the hook prints the rules with the asks table', any('give a table with each ask' in json.loads(o)['hookSpecificOutput']['additionalContext']
                                                                                   for o in [run(str(i)) for i in range(1, w.PARTS + 1)] if o))

# The skills and notes that name the asks table also name OPEN.md: the asks table is the rule with Orchestrator off, and
# OPEN.md the rule with it on, so a skill says both
for rel in ('Resources/skills/validation-and-evidence/SKILL.md', 'Resources/skills/familiarize/SKILL.md',
            'Resources/skills/UPSTREAM.md', 'Resources/hooks/subagent-rules-hook.py'):
    lines = open(os.path.join(ROOT, rel), encoding='utf-8').read().splitlines()
    bare = [l.strip()[:100] for i, l in enumerate(lines) if 'asks table' in l.lower() and 'OPEN.md' not in ' '.join(lines[i:i + 2])]
    check('%s: each mention of the asks table also names OPEN.md (the rule with Orchestrator on)' % rel, not bare, bare)

# The orchestrate skill says the same as the rules
skill = open(os.path.join(ROOT, 'Resources/skills/orchestrate/SKILL.md'), encoding='utf-8').read()
flat = ' '.join(skill.replace('`', '').split())   # the skill puts commands in backticks
check('orchestrate skill: the todo command with --why and --steps',
      'claude-open todo "<text>" --why "<why it is needed, one short sentence>" --steps "<the exact command or steps>"' in flat)
check('orchestrate skill: the main session never uses cd in Bash', CD_RULE in flat)
check('orchestrate skill: a command is written in single quotes, --steps \'$ <command>\'',
      "--steps '$ <command>'" in flat and 'in single quotes' in flat and '"$ <command>"' not in flat and '--steps "$' not in flat)
check('orchestrate skill: the link line is the full path of OPEN.md and is not changed', 'full path of OPEN.md' in flat and 'Do not change the line' in flat)
check('orchestrate skill: never a file card of OPEN.md, the link line is the only way; no Remote Control file card, no SendUserFile, no web link',
      FILE_CARD in flat and 'Remote Control' not in flat and 'SendUserFile' not in flat and 'web link' not in flat and 'only in a turn that changes' not in flat)

# No text that tells a session how to write a command step uses double quotes: the shell would expand $VAR, $(...) and
# backticks in it before claude-open sees it
for rel in ('README.md', 'Resources/hooks/open-items.py', 'Resources/hooks/working-rules-hook.py', 'Resources/skills/orchestrate/SKILL.md'):
    body = open(os.path.join(ROOT, rel), encoding='utf-8').read()
    bad = [l.strip()[:120] for l in body.splitlines() if re.search(r'--steps\s+"\$', l) or '"$ <command>"' in l]
    check('%s: no command step is written in double quotes (single quotes: --steps \'$ <command>\')' % rel, not bad, bad)

# The call to Haiku never gets an API key or an auth token: the Kit uses the Claude Code sign-in, and nothing may use a key.
# ask() takes ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN out of the environment of the call, for every caller: the reply check
# (check(), the Stop hook) and `whats-new.py ste` (by hand). The What's new STE hook gets the same through ask(): tools/ste-hook-test.py
# tests that. A stub `claude` writes down what it sees.
# The other ANTHROPIC_* variables (here the base URL) still go through. No model call: only the stub runs.
SEEN = os.path.join(tmp, 'stub-sees.log')
STUB = os.path.join(tmp, 'stub-claude')
with open(STUB, 'w') as f:
    f.write('#!/bin/sh\necho "key=${ANTHROPIC_API_KEY:-none} token=${ANTHROPIC_AUTH_TOKEN:-none} base=${ANTHROPIC_BASE_URL:-none}"'
            ' >> "$STUB_SEEN"\necho OK\n')
os.chmod(STUB, 0o755)
USAGE = os.path.join(tmp, 'usage.json')
json.dump({'extra_usage': {'is_enabled': False}, 'limits': []}, open(USAGE, 'w'))   # stands in for the usage read
FAKE = {'ANTHROPIC_API_KEY': 'sk-ant-test-not-a-real-key', 'ANTHROPIC_AUTH_TOKEN': 'test-not-a-real-token',
        'ANTHROPIC_BASE_URL': 'http://localhost:9', 'STUB_SEEN': SEEN, 'STTARK_LIMIT_TEST': USAGE}
CLEAN = 'key=none token=none base=http://localhost:9'


def seen():
    try:
        return open(SEEN).read().splitlines()
    except OSError:
        return []


def fresh():
    try:
        os.remove(SEEN)
    except OSError:
        pass


held = {k: os.environ.get(k) for k in FAKE}
os.environ.update(FAKE)
w.CLAUDE = STUB   # a call that was not stubbed would run the real Claude Code
try:
    fresh()
    answer = w.ask('The press job is on the schedule. The due day is shown in red.')
    check('ask(): the call gets no API key and no auth token, and the base URL still goes through',
          answer == 'OK' and seen() == [CLEAN], (answer, seen()))
    check('ask(): they are back in this process after the call',
          os.environ['ANTHROPIC_API_KEY'] == FAKE['ANTHROPIC_API_KEY'] and os.environ['ANTHROPIC_AUTH_TOKEN'] == FAKE['ANTHROPIC_AUTH_TOKEN'])

    fresh()
    transcript = os.path.join(tmp, 'reply.jsonl')
    with open(transcript, 'w') as f:
        f.write(json.dumps({'type': 'user', 'message': {'role': 'user', 'content': 'go'}}) + '\n')
        f.write(json.dumps({'type': 'assistant', 'message': {'role': 'assistant', 'content': [
            {'type': 'text', 'text': 'The press job is on the schedule. The due day is shown in red. Open the schedule to see it.'}]}}) + '\n')
    w.check({'session_id': 'abcd1234-0000-0000-0000-000000000000', 'transcript_path': transcript})
    check('the reply check (check(), the Stop hook): the call gets no API key and no auth token', seen() == [CLEAN], seen())

    fresh()
    home = os.path.join(tmp, 'home-with-stub')
    os.makedirs(os.path.join(home, '.local', 'bin'))
    shutil.copy(STUB, os.path.join(home, '.local', 'bin', 'claude'))   # the Kit looks for Claude Code under HOME
    note = os.path.join(tmp, 'press-schedule.md')
    with open(note, 'w') as f:
        f.write('# Press jobs show on the schedule\n\n**Icon:** calendar\n\n**Kind:** New\n\n'
                'Each press job now shows its due day.\n\n- Open **Schedule** in the menu.\n- A late job shows in red.\n')
    r = subprocess.run(['/usr/bin/python3', os.path.join(ROOT, 'tools', 'whats-new.py'), 'ste', note], capture_output=True, text=True,
                       env=dict(os.environ, HOME=home), stdin=subprocess.DEVNULL)
    check('whats-new.py ste (by hand): the call gets no API key and no auth token',
          r.returncode == 0 and r.stdout.strip() == 'OK' and seen() == [CLEAN], (r.returncode, r.stdout, r.stderr[-300:], seen()))
finally:
    for k, v in held.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v


print('ok' if not fails else '%d failed' % len(fails))
sys.exit(1 if fails else 0)
