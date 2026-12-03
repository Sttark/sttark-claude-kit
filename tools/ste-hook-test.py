"""Test the What's new STE hook (Resources/hooks/ste-hook.py), on copies only: a temp Kit folder and log, temp repos,
and stand-ins for Haiku. No model call is made: the checks in the first half use a stub `ask` that counts its calls;
the second half runs the hook as Claude Code does (JSON in, JSON out) with a stub `claude` in a temp HOME. The test
process's own HOME is a temp folder with no Claude Code, so a call that was not stubbed fails and never runs a real one.
Run: /usr/bin/python3 tools/ste-hook-test.py"""
import hashlib, importlib.util, json, os, shutil, stat, subprocess, sys, tempfile, time

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(REPO, 'Resources', 'hooks')
HOOK = os.path.join(HOOKS, 'ste-hook.py')
WHATS_NEW = os.path.join(REPO, 'tools', 'whats-new.py')
passed, failed = [], []


def check(name, ok, detail=''):
    (passed if ok else failed).append(name)
    print(('PASS  ' if ok else 'FAIL  ') + name + ('' if ok or detail == '' else '\n        ' + str(detail)[-600:]))


tmp = os.path.realpath(tempfile.mkdtemp(prefix='ste-hook-test-'))
KIT, LOG = os.path.join(tmp, 'kit'), os.path.join(tmp, 'kit.log')
CACHE = os.path.join(KIT, 'ste-note-cache.json')
os.makedirs(KIT)
USAGE = os.path.join(tmp, 'usage.json')
json.dump({'extra_usage': {'is_enabled': False}, 'limits': []}, open(USAGE, 'w'))
HOME_NONE = os.path.join(tmp, 'home-none')   # no Claude Code in it
HOME_STUB = os.path.join(tmp, 'home-stub')   # a stub `claude` in it
os.makedirs(HOME_NONE)
os.makedirs(os.path.join(HOME_STUB, '.local', 'bin'))
for k in list(os.environ):
    if k.startswith(('CLAUDE_CODE_', 'CLAUDECODE', 'CLAUDE_PID', 'CLAUDE_EFFORT', 'STTARK_')) or k in ('STE_JUDGE', 'EFFORT_JUDGE'):
        del os.environ[k]
KEY, TOKEN = 'sk-ant-test-not-a-real-key', 'test-not-a-real-token'
os.environ.update(HOME=HOME_NONE, STTARK_KIT_DIR=KIT, STTARK_KIT_LOG=LOG, STTARK_LIMIT_TEST=USAGE,
                  ANTHROPIC_API_KEY=KEY, ANTHROPIC_AUTH_TOKEN=TOKEN)


def load():
    spec = importlib.util.spec_from_file_location('ste_hook', HOOK)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


# a Kit repo (it has tools/whats-new.py) and another repo (it has a whats-new folder, and no tool)
KITREPO, OTHER = os.path.join(tmp, 'kitrepo'), os.path.join(tmp, 'other')
for r in (KITREPO, OTHER):
    os.makedirs(os.path.join(r, 'whats-new'))
os.makedirs(os.path.join(KITREPO, 'tools'))
os.makedirs(os.path.join(KITREPO, 'docs'))
shutil.copy(WHATS_NEW, os.path.join(KITREPO, 'tools', 'whats-new.py'))
os.makedirs(os.path.join(KITREPO, 'Resources', 'hooks'))   # `whats-new.py ste` loads the rules hook from its own repo
for f in ('working-rules-hook.py', 'limit-hook.py', 'kit_env.py'):
    shutil.copy(os.path.join(HOOKS, f), os.path.join(KITREPO, 'Resources', 'hooks', f))

TITLE = 'Press jobs show on the schedule'
LEAD = 'Each press job now shows its due day on the schedule.'
P1, P2 = 'Open **Schedule** in the menu to see the due days.', 'A late job shows in red.'


def note_text(title=TITLE, lead=LEAD, points=(P1, P2)):
    return '# %s\n\n**Icon:** calendar\n\n**Kind:** New\n\n%s\n\n%s\n' % (title, lead, '\n'.join('- ' + p for p in points))


def checked(title=TITLE, lead=LEAD, points=(P1, P2)):
    """What the check reads: the title, the lead and the points, as `whats-new.py ste` always sent them."""
    return '\n\n'.join([title, lead] + list(points))


def write(repo, rel, text):
    p = os.path.join(repo, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, 'w') as f:
        f.write(text)
    return p


def payload(path, tool='Write', **extra):
    d = {'session_id': 'abcd1234-0000-0000-0000-000000000000', 'transcript_path': '', 'cwd': tmp,
         'hook_event_name': 'PostToolUse', 'tool_name': tool, 'tool_input': {'file_path': path}, 'tool_response': {}}
    d.update(extra)
    return d


def log_lines():
    try:
        return [l for l in open(LOG).read().splitlines() if ' ste-note ' in l]
    except OSError:
        return []


def cache_now():
    """The cache file as a dict, or None when it is missing or is not JSON."""
    try:
        return json.load(open(CACHE))
    except (OSError, ValueError):
        return None


def context(out):
    """The additionalContext of a hook's answer, or None when it says nothing."""
    if out is None:
        return None
    o = out['hookSpecificOutput']
    return o['additionalContext'] if o['hookEventName'] == 'PostToolUse' else None


# --- the first half: the hook's own functions, with a stub for Haiku -----------------------------------------------------------
class Stub:
    """Stands in for working-rules-hook.py: ask() counts its calls and answers as told; at_limit() answers as told."""
    def __init__(self):
        self.calls, self.answer, self.raises, self.held, self.TIMEOUT, self.delay = [], 'OK', None, False, 45, 0

    def ask(self, text, sid=None, transcript=None):
        self.calls.append({'text': text, 'sid': sid, 'timeout': self.TIMEOUT})
        if self.raises:
            raise self.raises
        return self.answer

    def at_limit(self, sid=None, transcript=None):
        time.sleep(self.delay)   # a slow usage read
        return self.held


stub = Stub()
h = load()
h.rules = lambda: stub


def call0(key):
    """One field of the first ask() of the run (None when there was no call)."""
    return stub.calls[0][key] if stub.calls else None


def reset(answer='OK'):
    stub.calls, stub.answer, stub.raises, stub.held, stub.TIMEOUT, stub.delay = [], answer, None, False, 45, 0
    for p in (CACHE, LOG):
        try:
            os.remove(p)
        except OSError:
            pass


def run(path, tool='Write', **extra):
    return h.run(payload(path, tool, **extra))


NOTE = write(KITREPO, 'whats-new/press-schedule.md', note_text())
SLUGLINE = 'STE check on whats-new/press-schedule.md'

# fires on an edit of a note in the Kit repo, for each tool that writes a file
for tool in ('Write', 'Edit', 'MultiEdit'):
    reset()
    out = run(NOTE, tool)
    check('%s of whats-new/<slug>.md in the Kit repo: one ask(), and an answer for the session' % tool,
          len(stub.calls) == 1 and context(out) is not None, (len(stub.calls), out))
reset()
out = run(NOTE)
check('the answer is PostToolUse additionalContext', out == {'hookSpecificOutput': {
    'hookEventName': 'PostToolUse', 'additionalContext': context(out)}} and bool(context(out)), out)
check('ask() gets the title, the lead and the points, as `whats-new.py ste` sends them', call0('text') == checked(),
      call0('text'))
check('ask() gets the session id (so a hold at the usage limit can skip the call)',
      call0('sid') == 'abcd1234-0000-0000-0000-000000000000', call0('sid'))
reset()
rel = os.path.relpath(NOTE, tmp)
out = h.run(payload(rel, cwd=tmp))
check('a relative path is read against the hook\'s cwd', len(stub.calls) == 1 and context(out) is not None, out)

# OK: a short line, so the session knows the check ran
reset('OK')
check('OK: one short line says the check passed', context(run(NOTE)) == SLUGLINE + ': passed.', context(run(NOTE)))
reset('OK.')
check('OK with a full stop: the same line', context(run(NOTE)) == SLUGLINE + ': passed.')

# findings
reset('- utilize: use\n* sentence too long: Each press job now shows...\n')
ctx = context(run(NOTE))
check('findings: the session gets them, and the order to fix the note',
      ctx == SLUGLINE + ': utilize: use; sentence too long: Each press job now shows... Fix the note.', ctx)
reset('ASKS FOR A GO\nutilize: use')
check('a line that is only for replies (ASKS FOR A GO) is left out',
      context(run(NOTE)) == SLUGLINE + ': utilize: use. Fix the note.')
reset('ASKS FOR A GO')
check('...and when it is all there is, the note passes', context(run(NOTE)) == SLUGLINE + ': passed.')

# an answer that is not the list the check asks for is not a finding: not shown, not cached, one error line
for what, said in (('one line of prose', 'The note follows STE.'), ('prose with two lines', 'The note follows STE.\nIt is clear.'),
                   ('error text with exit 0', 'Error: Reached max turns (1)'), ('only dashes', '---'),
                   ('dashes and stars', '- \n* \n---\n'), ('a line of ok words', 'Looks good to me')):
    reset(said)
    out = run(NOTE)
    check('an answer that is %s: nothing shown, not cached, one error line' % what,
          out is None and not os.path.exists(CACHE) and len(log_lines()) == 1 and 'error unreadable answer' in log_lines()[0],
          (out, log_lines(), cache_now()))
for what, said, want in (('dashed items', '- utilize: use\n- sentence too long: Each press job now', 'utilize: use; sentence too long: Each press job now'),
                         ('numbered items', '1. utilize: use\n2) ensure: make sure', 'utilize: use; ensure: make sure'),
                         ('a bullet with no colon', '- utilize the schedule', 'utilize the schedule'),
                         ('a dash line between items', '- utilize: use\n---\n- ensure: make sure', 'utilize: use; ensure: make sure'),
                         ('a lead line over a list', 'Breaks:\n- utilize: use', 'utilize: use')):
    reset(said)
    ctx = context(run(NOTE))
    check('an answer with %s: the items are told, and no empty item' % what,
          ctx == SLUGLINE + ': ' + want + '. Fix the note.' and os.path.exists(CACHE), (ctx, log_lines()))

# what it leaves alone
reset()
dark = write(KITREPO, 'whats-new/press-schedule-dark.gif', 'GIF89a')
cases = [
    ('another .md file in the Kit repo', write(KITREPO, 'docs/notes.md', note_text()), 'Write'),
    ('README.md in whats-new', write(KITREPO, 'whats-new/README.md', note_text()), 'Write'),
    ('a -dark picture', dark, 'Write'),
    ('a picture', write(KITREPO, 'whats-new/press-schedule.png', 'x'), 'Write'),
    ('a non-md file', write(KITREPO, 'whats-new/press-schedule.txt', note_text()), 'Write'),
    ('a note in a folder under whats-new', write(KITREPO, 'whats-new/old/press-schedule.md', note_text()), 'Write'),
    ('a whats-new/<slug>.md in another repo (no tools/whats-new.py)', write(OTHER, 'whats-new/press-schedule.md', note_text()), 'Write'),
    ('a note path that does not exist', os.path.join(KITREPO, 'whats-new', 'not-written.md'), 'Write'),
    ('the folder name only', os.path.join(KITREPO, 'whats-new'), 'Write'),
    ('a Read of a note', NOTE, 'Read'),
    ('a Bash command', NOTE, 'Bash'),
    ('a NotebookEdit', NOTE, 'NotebookEdit'),
]
for what, path, tool in cases:
    out = run(path, tool)
    check('ignored: %s' % what, out is None and not stub.calls and not log_lines(), (out, len(stub.calls), log_lines()))
for what, d in (('no tool_input', {'session_id': 'x', 'tool_name': 'Write'}), ('a tool_input that is not an object',
                {'tool_name': 'Write', 'tool_input': 'whats-new/a.md'}), ('a file_path that is not text',
                {'tool_name': 'Write', 'tool_input': {'file_path': 7}}), ('no tool name', {'tool_input': {'file_path': NOTE}}),
                ('not an object', ['whats-new/a.md'])):
    check('ignored: %s' % what, h.run(d) is None and not stub.calls)

# the cache
reset('OK')
run(NOTE)
n = len(stub.calls)
out = run(NOTE)
check('cache: the same text again makes no call, and says the same', n == 1 and len(stub.calls) == 1 and context(out) == SLUGLINE + ': passed.',
      (n, len(stub.calls), out))
cache = cache_now()
key = hashlib.sha256(checked().encode('utf-8')).hexdigest()
check('cache: a file in the Kit folder (STTARK_KIT_DIR), keyed on the sha256 of the checked text, that keeps the answer',
      isinstance(cache, dict) and key in cache and 'OK' in json.dumps(cache[key]), cache)
write(KITREPO, 'whats-new/press-schedule.md', note_text(points=(P1, 'A late job shows in red and bold.')))
run(NOTE)
check('cache: changed text makes one call', len(stub.calls) == 2, len(stub.calls))
write(KITREPO, 'whats-new/press-schedule.md', note_text())
run(NOTE)
check('cache: the first text again (an undo) makes no call', len(stub.calls) == 2, len(stub.calls))
write(KITREPO, 'whats-new/press-schedule.md', note_text(title='  ' + TITLE, lead=LEAD + '  '))
run(NOTE)
check('cache: a change in space only is the same text (the check reads the parsed words)', len(stub.calls) == 2, len(stub.calls))
write(KITREPO, 'whats-new/press-schedule.md', note_text(lead=LEAD + ' It is red.'))
run(NOTE)
check('cache: a changed lead makes one call', len(stub.calls) == 3, len(stub.calls))
write(KITREPO, 'whats-new/press-schedule.md', note_text())
other = write(KITREPO, 'whats-new/press-copy.md', note_text())
ctx = context(run(other))
check('cache: another note with the same words makes no call, and the line names that note',
      len(stub.calls) == 3 and ctx == 'STE check on whats-new/press-copy.md: passed.', (len(stub.calls), ctx))
h2 = load()   # another process
h2.rules = lambda: stub
h2.run(payload(NOTE))
check('cache: it lasts between processes (a new load of the hook makes no call)', len(stub.calls) == 3, len(stub.calls))

# findings are kept and told again
reset('utilize: use')
write(KITREPO, 'whats-new/press-schedule.md', note_text(lead='Each press job now utilizes the schedule.'))
first = context(run(NOTE))
second = context(run(NOTE))
check('cache: findings are told again on a repeat edit of the same text, with no call',
      len(stub.calls) == 1 and first == second == SLUGLINE + ': utilize: use. Fix the note.', (len(stub.calls), first, second))
write(KITREPO, 'whats-new/press-schedule.md', note_text())

# the cache holds at most CACHE_MAX answers, the oldest go first
reset('OK')
h.CACHE_MAX = 3
for i in range(5):
    write(KITREPO, 'whats-new/press-schedule.md', note_text(lead='Job %d shows its due day.' % i))
    run(NOTE)
cache = cache_now() or {}
check('cache: at most CACHE_MAX answers, the newest kept', len(cache) == 3 and hashlib.sha256(
    checked(lead='Job 4 shows its due day.').encode()).hexdigest() in cache and hashlib.sha256(
    checked(lead='Job 0 shows its due day.').encode()).hexdigest() not in cache, len(cache))
h.CACHE_MAX = 200
write(KITREPO, 'whats-new/press-schedule.md', note_text())

# fail open: nothing is shown, one line is logged, nothing is cached, the next edit tries again
def fails_open(what, setup, said):
    reset()
    setup()
    try:
        out = run(NOTE)
    except Exception as e:
        return check('%s: the edit is allowed' % what, False, 'raised %r' % e)
    lines = log_lines()
    check('%s: the edit is allowed and the session sees nothing' % what, out is None, out)
    check('%s: one log line, with the reason' % what, len(lines) == 1 and said in lines[0], lines)
    stub.raises, stub.answer, stub.calls = None, 'OK', []
    ctx = context(run(NOTE))
    check('%s: not cached, so the next edit asks again' % what, len(stub.calls) == 1 and ctx == SLUGLINE + ': passed.', (len(stub.calls), ctx))


fails_open('an error from the call', lambda: setattr(stub, 'raises', RuntimeError('exit 1 something broke')), 'RuntimeError')
fails_open('Claude Code missing', lambda: setattr(stub, 'raises', FileNotFoundError(2, 'No such file or directory', '/x/claude')), 'FileNotFoundError')
fails_open('a slow answer', lambda: setattr(stub, 'raises', subprocess.TimeoutExpired(['claude', '-p', 'SECRET PROMPT TEXT'], 30)),
           'timed out after 30')
fails_open('an empty answer', lambda: setattr(stub, 'answer', ''), 'empty answer')
fails_open('an answer that is not a list', lambda: setattr(stub, 'answer', 'word: x\n' * 400), 'unreadable answer')
reset()
stub.raises = subprocess.TimeoutExpired(['claude', '-p', 'SECRET PROMPT TEXT'], 30)
run(NOTE)
check('a slow answer: the log line has no prompt text', 'SECRET PROMPT TEXT' not in ''.join(log_lines()), log_lines())
reset()
stub.raises = subprocess.TimeoutExpired(['claude', '-p', 'x'], 24.123456789)   # the call got the time left in the budget: not a round number
run(NOTE)
check('a slow answer: the log line shows the time limit to one decimal (24.1s, not every digit)',
      len(log_lines()) == 1 and log_lines()[0].endswith(' error timed out after 24.1s'), log_lines())

reset()
bad = write(KITREPO, 'whats-new/half-written.md', 'No title yet, only a line.\n')
out = run(bad)
check('a note that does not parse yet (half written): no call, nothing shown, one log line',
      out is None and not stub.calls and len(log_lines()) == 1 and 'half-written' in log_lines()[0], (out, log_lines()))
empty = write(KITREPO, 'whats-new/empty-one.md', '# Only a title\n')
out = run(empty)
check('a note with a title and no more: still one ask() (the title is words)', len(stub.calls) == 1 and context(out) is not None, out)

reset()
stub.held = True
out = run(NOTE)
check('at the usage limit: no call, nothing shown, one log line, and nothing cached (it was not checked)',
      out is None and not stub.calls and len(log_lines()) == 1 and 'usage limit' in log_lines()[0] and not os.path.exists(CACHE),
      (out, log_lines()))
stub.held = False
check('...and when the limit has passed the note is checked', context(run(NOTE)) == SLUGLINE + ': passed.' and len(stub.calls) == 1)

reset()
os.makedirs(os.path.join(KIT, 'ste-note-cache.json'))   # a folder where the cache file should be: it cannot be read or written
out = run(NOTE)
check('a cache that cannot be read or written: the answer still comes, and the failure is logged',
      context(out) == SLUGLINE + ': passed.' and len(stub.calls) == 1 and any(' error cache not saved ' in l for l in log_lines()), (out, log_lines()))
shutil.rmtree(CACHE)
reset()
with open(CACHE, 'w') as f:
    f.write('{not json')
out = run(NOTE)
check('a cache file that is not JSON: it is made again, and the answer comes',
      context(out) == SLUGLINE + ': passed.' and len(stub.calls) == 1 and bool(cache_now()), (out, log_lines()))
reset()
with open(CACHE, 'w') as f:
    json.dump(['not', 'a', 'dict'], f)
out = run(NOTE)
check('a cache that is a list: it is made again, and the answer comes', context(out) == SLUGLINE + ': passed.' and len(stub.calls) == 1, out)
for what, saved in (('a long answer', {'answer': 'word: x\n' * 400}), ('an empty answer', {'answer': ''}), ('no answer', {}),
                    ('an entry that is not an object', 'OK')):
    reset()
    with open(CACHE, 'w') as f:
        json.dump({hashlib.sha256(checked().encode('utf-8')).hexdigest(): saved}, f)
    out = run(NOTE)
    check('a saved entry with %s is not used: one call, and the answer comes' % what,
          len(stub.calls) == 1 and context(out) == SLUGLINE + ': passed.', (len(stub.calls), out))

# keys: ask() in working-rules-hook.py takes them out of every call (tools/working-rules-test.py tests that); the second half of
# this test checks it through this hook, with a stub `claude`. This hook leaves the environment as it is.
reset()
run(NOTE)
check('the hook leaves ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN as they are in its own process',
      os.environ.get('ANTHROPIC_API_KEY') == KEY and os.environ.get('ANTHROPIC_AUTH_TOKEN') == TOKEN)

# the time the call may take (the session waits for this hook): 30 seconds, STTARK_STE_TIMEOUT for tests
reset()
run(NOTE)
check('the call may take 30 seconds', call0('timeout') == 30, call0('timeout'))
os.environ['STTARK_STE_TIMEOUT'] = '7'
reset()
run(NOTE)
check('STTARK_STE_TIMEOUT sets it', call0('timeout') == 7, call0('timeout'))
os.environ['STTARK_STE_TIMEOUT'] = 'soon'
reset()
run(NOTE)
check('a value that is not a number: the default', call0('timeout') == 30, call0('timeout'))
del os.environ['STTARK_STE_TIMEOUT']

# the whole hook stays inside its time (the entry allows 40 seconds): the usage read comes before the call, so the call gets the time left
check('the hook plans for 35 seconds in all (the entry allows 40)', h.BUDGET == 35, h.BUDGET)
reset()
stub.delay = 2
h.BUDGET = 6
run(NOTE)
check('a slow usage read (2 s of a 6 s budget): the call may take only the time left',
      len(stub.calls) == 1 and 3.5 < call0('timeout') <= 4.0, call0('timeout'))
reset()
stub.delay = 1
h.BUDGET = 100
run(NOTE)
check('a slow usage read in a long budget: the call keeps its own 30 seconds', call0('timeout') == 30, call0('timeout'))
h.BUDGET = 35
os.environ['STTARK_STE_TIMEOUT'] = '100'
reset()
stub.delay = 1
run(NOTE)
check('the budget is the cap when STTARK_STE_TIMEOUT is longer (1 s used of 35 s)', 33.5 < call0('timeout') <= 34.0, call0('timeout'))
del os.environ['STTARK_STE_TIMEOUT']
reset()
stub.delay = 2
h.BUDGET = 3     # 1 s left: too little for a call
out = run(NOTE)
check('almost no time left after the usage read: no call, nothing shown, nothing cached, one log line',
      out is None and not stub.calls and not os.path.exists(CACHE) and len(log_lines()) == 1 and 'no time left' in log_lines()[0],
      (out, len(stub.calls), log_lines()))
h.BUDGET = 35
reset()
out = run(NOTE)
check('a fast usage read: the full 30 seconds', call0('timeout') == 30, call0('timeout'))

# whats-new.py: ste() and the hook read the same words, and `ste` still works by hand
spec = importlib.util.spec_from_file_location('wn', os.path.join(KITREPO, 'tools', 'whats-new.py'))
wn = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wn)
check('whats-new.py ste_text() is the one place that builds the words the check reads',
      hasattr(wn, 'ste_text') and wn.ste_text(NOTE) == checked(), getattr(wn, 'ste_text', None))

# --- the second half: the hook as Claude Code runs it, with a stub `claude` ---------------------------------------------------
STUB = os.path.join(HOME_STUB, '.local', 'bin', 'claude')
CALLS = os.path.join(tmp, 'stub-calls.log')
ANSWER = os.path.join(tmp, 'stub-answer.txt')
with open(STUB, 'w') as f:
    f.write('#!/bin/sh\n'
            'echo "args: $*" >> "$STUB_CALLS"\n'
            'echo "env: key=${ANTHROPIC_API_KEY:-none} token=${ANTHROPIC_AUTH_TOKEN:-none} judge=${STE_JUDGE:-none}" >> "$STUB_CALLS"\n'
            '[ -n "$STUB_SLEEP" ] && exec sleep "$STUB_SLEEP"\n'
            'cat "$STUB_ANSWER"\n'
            'exit "${STUB_EXIT:-0}"\n')
os.chmod(STUB, os.stat(STUB).st_mode | stat.S_IEXEC)
open(ANSWER, 'w').write('OK\n')


def calls_text():
    try:
        return open(CALLS).read()
    except OSError:
        return ''


def calls():
    return calls_text().count('args: ')


def fresh():
    for p in (CALLS, CACHE, LOG):
        try:
            os.remove(p)
        except OSError:
            pass
    open(ANSWER, 'w').write('OK\n')


def hook(data, home=HOME_STUB, stdin=None, **env):
    e = dict(os.environ, HOME=home, STUB_CALLS=CALLS, STUB_ANSWER=ANSWER)
    e.update(env)
    r = subprocess.run(['/usr/bin/python3', HOOK], input=stdin if stdin is not None else json.dumps(data), capture_output=True,
                       text=True, env=e, timeout=60)
    return r


NOTE2 = write(KITREPO, 'whats-new/press-schedule.md', note_text())
fresh()
t0 = time.time()
r = hook(payload(NOTE2))
check('as Claude Code runs it: exit 0 and one JSON answer on stdout', r.returncode == 0 and r.stdout.strip().startswith('{')
      and json.loads(r.stdout)['hookSpecificOutput']['additionalContext'] == SLUGLINE + ': passed.', (r.returncode, r.stdout, r.stderr))
check('...with one call to Claude Code, in the shape the Kit\'s other checks use (Haiku, hooks off)',
      calls() == 1 and '--model haiku' in calls_text() and '"disableAllHooks":true' in calls_text(), calls_text())
check('...and the API key and the auth token (set in the hook\'s environment) did not reach it, through the real ask()',
      'env: key=none token=none judge=1' in calls_text(), calls_text())
r2 = hook(payload(NOTE2))
check('the same edit again: the same answer, and no second call', calls() == 1 and r2.stdout == r.stdout, (calls(), r2.stdout))
check('...the cache is in the Kit folder', os.path.exists(CACHE))

open(ANSWER, 'w').write('utilize: use\nsentence too long: Each press job now...\n')
write(KITREPO, 'whats-new/press-schedule.md', note_text(lead='Each press job now utilizes the schedule.'))
r = hook(payload(NOTE2, 'Edit'))
check('findings reach the session as additionalContext', calls() == 2 and json.loads(r.stdout)['hookSpecificOutput'][
    'additionalContext'] == SLUGLINE + ': utilize: use; sentence too long: Each press job now... Fix the note.', (r.stdout, r.stderr))

fresh()
write(KITREPO, 'whats-new/press-schedule.md', note_text())
r = hook(payload(write(KITREPO, 'docs/notes.md', note_text())))
check('another file: no output, no call, nothing logged', r.returncode == 0 and r.stdout == '' and calls() == 0 and not log_lines(),
      (r.stdout, r.stderr))
r = hook(payload(write(OTHER, 'whats-new/press-schedule.md', note_text())))
check('another repo: no output, no call', r.returncode == 0 and r.stdout == '' and calls() == 0)
r = hook(None, stdin='not json')
check('input that is not JSON: exit 0, no output', r.returncode == 0 and r.stdout == '' and r.stderr == '', (r.returncode, r.stdout, r.stderr))
r = hook(None, stdin='')
check('no input: exit 0, no output', r.returncode == 0 and r.stdout == '' and r.stderr == '')
r = hook(payload(NOTE2), STE_JUDGE='1')
check('a call made by a check (STE_JUDGE): nothing, so a check never starts a check', r.returncode == 0 and r.stdout == '' and calls() == 0)

fresh()
t0 = time.time()
r = hook(payload(NOTE2), STUB_SLEEP='20', STTARK_STE_TIMEOUT='1')
check('a slow Claude Code: exit 0 after the limit, no output, no error shown, one log line',
      r.returncode == 0 and r.stdout == '' and r.stderr == '' and time.time() - t0 < 15 and len(log_lines()) == 1
      and 'timed out' in log_lines()[0], (r.returncode, r.stdout, r.stderr, log_lines(), time.time() - t0))
check('...and it is not cached', not os.path.exists(CACHE) or not cache_now())
fresh()
r = hook(payload(NOTE2), STUB_SLEEP='20', STTARK_STE_TIMEOUT='1.23456789')
check('...a time limit with many digits is logged to one decimal (the real call)',
      len(log_lines()) == 1 and log_lines()[0].endswith(' error timed out after 1.2s'), log_lines())
fresh()
r = hook(payload(NOTE2), STUB_EXIT='1')
check('Claude Code fails (exit 1): exit 0, no output, one log line', r.returncode == 0 and r.stdout == '' and r.stderr == ''
      and len(log_lines()) == 1 and 'error' in log_lines()[0], (r.returncode, r.stdout, log_lines()))
fresh()
r = hook(payload(NOTE2), home=HOME_NONE)
check('no Claude Code: exit 0, no output, no error shown, one log line',
      r.returncode == 0 and r.stdout == '' and r.stderr == '' and len(log_lines()) == 1 and 'FileNotFoundError' in log_lines()[0],
      (r.returncode, r.stdout, r.stderr, log_lines()))

# a call that is not a note costs little: the heavy modules load only after the path check
LAZY = ('importlib.util', 'subprocess', 'contextlib')
probe = ('import io, sys\nsys.stdin = io.StringIO(%r)\nexec(compile(open(%r).read(), "hook", "exec"), {"__name__": "__main__", "__file__": %r})\n'
         'print(",".join(m for m in %r if m in sys.modules))')
for what, path in (('a file that is not a note', os.path.join(KITREPO, 'docs', 'notes.md')), ('a Python file', os.path.join(tmp, 'x.py'))):
    r = subprocess.run(['/usr/bin/python3', '-c', probe % (json.dumps(payload(path)), HOOK, HOOK, LAZY)], capture_output=True, text=True,
                       env=dict(os.environ, HOME=HOME_STUB), timeout=60)
    check('%s: importlib.util, subprocess and contextlib are not loaded' % what, r.returncode == 0 and r.stdout.strip() == '',
          (r.returncode, r.stdout, r.stderr))
r = subprocess.run(['/usr/bin/python3', '-c', probe % (json.dumps(payload(NOTE2)), HOOK, HOOK, LAZY)], capture_output=True, text=True,
                   env=dict(os.environ, HOME=HOME_STUB, STUB_CALLS=CALLS, STUB_ANSWER=ANSWER), timeout=60)
check('a note: they load, for the check', r.returncode == 0 and 'subprocess' in r.stdout and 'importlib.util' in r.stdout,
      (r.returncode, r.stdout, r.stderr))

# whats-new.py ste, by hand, still works (now through ste_text)
fresh()
r = subprocess.run(['/usr/bin/python3', os.path.join(KITREPO, 'tools', 'whats-new.py'), 'ste', NOTE2], capture_output=True,
                   text=True, env=dict(os.environ, HOME=HOME_STUB, STUB_CALLS=CALLS, STUB_ANSWER=ANSWER), stdin=subprocess.DEVNULL, timeout=60)
check('whats-new.py ste by hand: prints OK and exits 0 on OK', r.returncode == 0 and r.stdout.strip() == 'OK' and calls() == 1,
      (r.returncode, r.stdout, r.stderr))
open(ANSWER, 'w').write('utilize: use\n')
r = subprocess.run(['/usr/bin/python3', os.path.join(KITREPO, 'tools', 'whats-new.py'), 'ste', NOTE2], capture_output=True,
                   text=True, env=dict(os.environ, HOME=HOME_STUB, STUB_CALLS=CALLS, STUB_ANSWER=ANSWER), stdin=subprocess.DEVNULL, timeout=60)
check('whats-new.py ste by hand: prints the findings and exits 1', r.returncode == 1 and r.stdout.strip() == 'utilize: use',
      (r.returncode, r.stdout, r.stderr))

shutil.rmtree(tmp, ignore_errors=True)
print('\n%d passed, %d failed' % (len(passed), len(failed)))
sys.exit(1 if failed else 0)
