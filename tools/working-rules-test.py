#!/usr/bin/python3
"""Tests that the Sttark working rules reach a session whole (working-rules-hook.py with a part number), on copies:
a temporary Kit folder and log. Claude Code shows a session at most 10,000 characters of one hook's text; past that
it shows only the first 2,000, and every rule after them is lost. build.sh runs this test, so a release whose rules
need more parts than install-hooks.py adds, or a part over SIZE, does not build.
Also tests the Sttark skills (Resources/skills/<name>/SKILL.md): each has its name, a description that says when to
load it, the Kit's mark and no person's name, and SKILL.md names each of its other files (references/, scripts/);
and install-hooks.py, on a temporary home folder, puts them in ~/.claude/skills with their subfolders, brings back
the Kit's text after a change on the Mac, removes one the Kit dropped, never touches a folder without the mark, and
takes them out with the working rules switch off and on --remove.
Run: /usr/bin/python3 tools/working-rules-test.py"""
import importlib.util, json, os, re, shutil, subprocess, sys, tempfile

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
WAIT = open(os.path.join(ROOT, 'Resources/hooks/wait.py')).read()
check('the waits rule says when and points at claude-wait --help for the forms and the deadline, which are not here',
      len(waits) == 1 and 'claude-wait --help' in waits[0] and 'channel that the answer comes on' in waits[0]
      and 'safety net' in waits[0] and 'handoff line' in waits[0]
      and not any(s in w.RULES for s in ('check-script', 'check-prompt', '--query', '--mailbox', 'email-reply',
                                         '--why', 'weekends', 'You can archive this session')))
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
# The Sttark skills only: Resources/skills also holds the orchestrator's skills, which have no mark and go in with the
# Orchestrator switch (install-hooks.py sync_orchestrator).
skill = {n: open(os.path.join(ROOT, 'Resources/skills', n, 'SKILL.md')).read()
         for n in os.listdir(os.path.join(ROOT, 'Resources/skills'))
         if os.path.isfile(os.path.join(ROOT, 'Resources/skills', n, 'SKILL.md'))
         and '<!-- sttark-claude-kit-skill' in open(os.path.join(ROOT, 'Resources/skills', n, 'SKILL.md')).read()}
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
check('no skill repeats the no-fork rule (the rules say it, and the Kit stops a fork)',
      not any('fork' in t for t in skill.values()))
check('several tasks get an agent each only when they are larger than a small change',
      'several larger tasks' in w.RULES and 'Do small changes in the chat' in w.RULES)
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
repo = [r for r in rules if r.startswith('- Repo work:')]
check('the repo work rule keeps repos small: only the changed part\'s tests before a pull request, no CI check repeated '
      'in an AGENTS.md, the old version deleted with its replacement, docs that say only what is true now',
      len(repo) == 1 and all(t in repo[0] for t in (
          'run only the tests for the part you changed', 'No AGENTS.md tells agents to repeat a CI check',
          'deletes the old version in the same pull request', 'say only what is true now', 'the history is in git')))
check('the Kit\'s own AGENTS.md repeats no check that CI runs on a pull request (whats-new.py check)',
      'whats-new.py check' not in open(os.path.join(ROOT, 'AGENTS.md')).read())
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


def orchestrator(on):
    json.dump({'orchestrator': on}, open(os.path.join(tmp, 'state.json'), 'w'))


# With Orchestrator on, OPEN.md takes the place of the asks table in the end of turn rule (README item 44), and the
# manager rule takes the place of the agents rule; the plan rule and the ask-first rule say the orchestrator's version
SWAPPED = ('- Before building,', '- Agents:', '- Do not ask for a go', '- End of turn:')
orchestrator(False)
check('Orchestrator off: the rules are exactly RULES, with the asks table and the end of turn rule in them',
      w.rules() == w.rules(False) == w.RULES and 'give this as a table with each ask and its status' in w.RULES
      and '- End of turn: where we stand, what is left, what you need from the person;' in w.RULES)
orchestrator(True)
orch = w.rules()
orules = [l for l in orch.split('\n') if l.startswith('- ')]
check('Orchestrator on: w.rules() and w.rules(True) are the same text', orch == w.rules(True))
check('Orchestrator on: the asks table rule is gone (no number the asks, no table of each ask and its status)',
      'number the asks' not in orch and 'give this as a table with each ask' not in orch and 'Nothing may go missing without' not in orch)
check('Orchestrator on: the old end of turn rule is gone', 'End of turn: where we stand' not in orch)
keep = [r for r in rules if not r.startswith(SWAPPED)]
check('Orchestrator on: every other rule is the same as in RULES (%d rules)' % len(keep), all(r in orules for r in keep))
open_rule = [r for r in orules if r.startswith('- End of turn:')]
check('Orchestrator on: one rule, the end of turn rule, keeps each question, action for the person and piece of work in OPEN.md with claude-open',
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
check('Orchestrator on: that rule says never to print a table of asks, and, with no SendUserFile in the session, to end each message with the line claude-open link prints',
      len(open_rule) == 1 and 'Never print a table of asks' in open_rule[0] and 'end each message with the line that claude-open link prints' in open_rule[0])
check('Orchestrator on: the todo rule names --why (why it is needed, one short sentence) and --steps (the exact command or steps), and how to write them',
      len(open_rule) == 1 and 'claude-open todo "<text>" --why "<why it is needed, one short sentence>" --steps "<the exact command or steps>"' in open_rule[0]
      and 'one --steps for each step' in open_rule[0], open_rule)
check('Orchestrator on: the rule writes a command in single quotes, --steps \'$ <command>\' (double quotes let the shell expand $VAR, $(...) and backticks)',
      len(open_rule) == 1 and "--steps '$ <command>'" in open_rule[0] and 'in single quotes' in open_rule[0]
      and '"$ <command>"' not in open_rule[0] and '--steps "$' not in open_rule[0], open_rule)
check('Orchestrator on: the rule says the link of claude-open link is the full path of OPEN.md and is not changed',
      len(open_rule) == 1 and 'full path of OPEN.md' in open_rule[0] and 'Do not change the line' in open_rule[0], open_rule)
open_flat = ' '.join(open_rule[0].split()) if open_rule else ''
CARD_SENTENCE = ('If your session has the SendUserFile tool, send OPEN.md with it at the end of every turn. Print no link line then: '
                 'the card is the pointer to OPEN.md.')
LINK_SENTENCE = ('If your session has no SendUserFile tool, end each message with the line that claude-open link prints. '
                 'Never send OPEN.md as a file card then.')
ONE_WAY = 'Give OPEN.md in one way, never both.'
check('Orchestrator on: the rule gives one choice: a session with SendUserFile sends OPEN.md as a file card at the end of the turn and prints no link line',
      len(open_rule) == 1 and ONE_WAY in open_flat and CARD_SENTENCE in open_flat, open_flat)
check('Orchestrator on: a session without SendUserFile ends with the link line and never sends a card',
      len(open_rule) == 1 and LINK_SENTENCE in open_flat, open_flat)
# ASD-STE100: at most 20 words a sentence, in the sentences of this choice (the rule, the skill, the Stop reasons and the hint are tested the same way)
def too_long(text):
    return [x for x in re.split(r'(?<=[.])\s+', text) if len(x.split()) > 20]
CHOICE = open_flat[open_flat.index(ONE_WAY):open_flat.index('Do not change the line')] if ONE_WAY in open_flat else ''
check('Orchestrator on: each sentence of the one choice is at most 20 words, and none is passive ("is connected")',
      CHOICE and not too_long(CHOICE) and 'is connected' not in CHOICE and 'is in your session' not in CHOICE, too_long(CHOICE))
check('Orchestrator on: the rule has no web link and no "only in a turn that changes OPEN.md", and no card AND link sentence',
      'web link' not in open_flat and 'only in a turn' not in open_flat and 'In other turns' not in open_flat
      and 'still end the message with the link line' not in open_flat and 'Never send OPEN.md as a file card:' not in open_flat, open_flat)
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
# One home, with Orchestrator on (main's rules from #207 apply here too): the agents rule keeps what main's agents rule says,
# the ask-first rule leaves the merge and the deploy to the Production guard rule, and the end of turn rule keeps the
# reminder and the picture for a decision
mflat = ' '.join(manager_rule[0].split()) if manager_rule else ''
check('Orchestrator on: the manager rule keeps main\'s agent rules (name, no merge by an agent, first edit in 10 minutes, new agent when the spec changes, no scope with SendMessage, no fork)',
      all(s in mflat for s in ('a name that matches its part', 'does not merge: you merge, one at a time', 'first edit within 10 minutes',
                               'stop it and start a new one with the final spec', 'Never add scope with SendMessage', 'Never use a fork agent')), mflat)
go_rule = [r for r in orules if r.startswith('- Do not ask for a go')]
gflat = ' '.join(go_rule[0].split()) if go_rule else ''
check('Orchestrator on: the ask-first rule does not say to merge and deploy; it points at the Production guard rule',
      len(go_rule) == 1 and 'merge, deploy and check it live' not in gflat and 'Production guard rule' in gflat
      and 'Never end a turn with an offer' in gflat and 'Production guard' in orch, gflat)
check('Orchestrator off: the ask-first rule is main\'s, with the deploy sentence', 'merge, deploy and check it live' in w.rules(False))
check('Orchestrator on: the end of turn rule keeps the reminder and the picture for a decision (main\'s end of turn rule)',
      len(open_rule) == 1 and 'do not ask its question again in prose' in open_rule[0] and 'a link to a picture' in open_rule[0], open_rule)
check('the go check allows asking for the approve line that the production guard needs', 'until the person types an `approve` line' in w.CHECK)
check('no em-dash or double hyphen in the orchestrator rules', '\u2014' not in orch and ' -- ' not in orch)
opieces = w.parts()
check('Orchestrator on: the rules still fit in the parts (%d of %d), each at most %d characters (%s)' % (len(opieces), w.PARTS, w.SIZE, ', '.join(str(len(p)) for p in opieces)),
      len(opieces) <= w.PARTS and all(len(p) <= w.SIZE for p in opieces))
olines = [l for p in opieces for l in p.split('\n') if l.startswith('- ')]
check('Orchestrator on: every rule is in exactly one part, in order', olines == orules)
out = [run(str(i)) for i in range(1, w.PARTS + 1)]
check('Orchestrator on: the hook prints the new rules', any('claude-open link' in json.loads(o)['hookSpecificOutput']['additionalContext'] for o in out if o))
orchestrator(False)
check('Orchestrator off again: the hook prints the rules with the asks table', any('give this as a table with each ask' in json.loads(o)['hookSpecificOutput']['additionalContext']
                                                                                   for o in [run(str(i)) for i in range(1, w.PARTS + 1)] if o))

# The skills and notes that name the asks table also name OPEN.md: the asks table is the rule with Orchestrator off, and
# OPEN.md the rule with it on, so a skill says both
for rel in ('Resources/skills/validation-and-evidence/SKILL.md', 'Resources/skills/familiarize/SKILL.md',
            'Resources/skills/UPSTREAM.md', 'Resources/hooks/subagent-rules-hook.py'):
    lines = open(os.path.join(ROOT, rel), encoding='utf-8').read().splitlines()
    bare = [l.strip()[:100] for i, l in enumerate(lines) if 'asks table' in l.lower() and 'OPEN.md' not in ' '.join(lines[i:i + 2])]
    check('%s: each mention of the asks table also names OPEN.md (the rule with Orchestrator on)' % rel, not bare, bare)

# The orchestrate skill says the same as the rules
orch_skill = open(os.path.join(ROOT, 'Resources/skills/orchestrate/SKILL.md'), encoding='utf-8').read()
flat = ' '.join(orch_skill.replace('`', '').split())   # the skill puts commands in backticks
check('orchestrate skill: the todo command with --why and --steps',
      'claude-open todo "<text>" --why "<why it is needed, one short sentence>" --steps "<the exact command or steps>"' in flat)
check('orchestrate skill: the main session never uses cd in Bash', CD_RULE in flat)
check('orchestrate skill: a command is written in single quotes, --steps \'$ <command>\'',
      "--steps '$ <command>'" in flat and 'in single quotes' in flat and '"$ <command>"' not in flat and '--steps "$' not in flat)
check('orchestrate skill: the link line is the full path of OPEN.md and is not changed', 'full path of OPEN.md' in flat and 'Do not change the line' in flat)
SKILL_CHOICE = flat[flat.index(ONE_WAY):flat.index('Do not change the line')] if ONE_WAY in flat else ''
check('orchestrate skill: each sentence of the one choice is at most 20 words, and none is passive', SKILL_CHOICE and not too_long(SKILL_CHOICE)
      and 'is connected' not in SKILL_CHOICE, too_long(SKILL_CHOICE))
check('orchestrate skill: the same one choice (a card with SendUserFile and no link line, else the link line and no card); no web link',
      ONE_WAY in flat and CARD_SENTENCE in flat and LINK_SENTENCE in flat and 'web link' not in flat and 'only in a turn that changes' not in flat
      and 'still end the message with the link line' not in flat)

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



# The Sttark skills: rules for one kind of work, in Resources/skills/<name>/SKILL.md, which install-hooks.py puts in
# ~/.claude/skills under the same switch. Here on a temporary home folder: never the person's own ~/.claude.
SKILLS = os.path.join(ROOT, 'Resources/skills')
inst = load(INSTALL, 'install2')
names = sorted(skill)   # the Sttark skills: the folders with the Kit's mark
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
