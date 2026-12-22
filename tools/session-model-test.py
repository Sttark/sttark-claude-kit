#!/usr/bin/python3
"""Tests Model for new sessions: session-model.py, its writer of settings.json (install-hooks.py set_model()) and the
list that effort-hook.py --models saves, on copies: a temp HOME with stand-in Claude Codes, a temp Kit folder and log, a
test price page and a stand-in for the models API. Nothing real is read, asked or changed.
Run from anywhere: /usr/bin/python3 tools/session-model-test.py"""
import http.server, json, os, re, stat, subprocess, sys, tempfile, threading, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HOOKS = os.path.join(ROOT, 'Resources', 'hooks')
T = tempfile.mkdtemp()
HOME, KIT, LOG = os.path.join(T, 'home'), os.path.join(T, 'kit'), os.path.join(T, 'log')
SETTINGS = os.path.join(HOME, '.claude', 'settings.json')
STATE = os.path.join(KIT, 'state.json')
PRICES = os.path.join(T, 'prices.md')
RUNS, REFUSE = os.path.join(T, 'runs'), os.path.join(T, 'refuse')
PROJECT = os.path.join(HOME, '.claude', 'projects', '-made-up')
for d in (KIT, PROJECT, os.path.join(HOME, '.local/bin'), os.path.join(HOME, '.local/share/claude/stable')):
    os.makedirs(d)
API = {'data': []}
fails = 0


def check(name, ok, *more):
    global fails
    print(('ok   ' if ok else 'FAIL ') + name)
    if not ok:
        fails += 1
        for m in more:
            print('     ', str(m)[:1500])


class Models(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = json.dumps(API).encode()
        self.send_response(200)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


web = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Models)
threading.Thread(target=web.serve_forever, daemon=True).start()
ENV = {'HOME': HOME, 'PATH': '/usr/bin:/bin', 'STTARK_KIT_DIR': KIT, 'STTARK_KIT_LOG': LOG,
       'STTARK_PRICES_URL': 'file://' + PRICES, 'STTARK_SESSIONS_API': 'http://127.0.0.1:%d' % web.server_port}

# a stand-in Claude Code: it answers with the model it was asked for, unless the file `refuse` has a line
# "<copy or *> <model> <refused|limit|other>"
STUB = '''#!/usr/bin/python3
import json, sys
name, a = %r, sys.argv
mid = a[a.index('--model') + 1]
open(%r, 'a').write(name + ' ' + mid + '\\n')
how = ''
for line in open(%r).read().splitlines():
    who, m, what = line.split()
    if who in ('*', name) and m == mid:
        how = what
if how == 'refused':
    print(json.dumps({'is_error': True, 'api_error_status': 404, 'api_error_type': 'not_found_error', 'modelUsage': {},
                      'result': "There's an issue with the selected model (" + mid + "). It may not exist."}))
    sys.exit(1)
if how == 'limit':
    print(json.dumps({'is_error': True, 'api_error_status': 429, 'modelUsage': {}, 'result': 'You reached your limit'}))
    sys.exit(1)
print(json.dumps({'is_error': False, 'result': 'ok', 'modelUsage': {'made-up-old' if how == 'other' else mid: {}}}))
'''


def stub(name, path, more=''):
    path = os.path.join(HOME, path)
    with open(path, 'w') as f:
        f.write(STUB % (name, RUNS, REFUSE) + more)
    os.chmod(path, 0o755)


def refuse(*lines):
    with open(REFUSE, 'w') as f:
        f.write('\n'.join(lines))


ROWS = {'Opus 9': (5, 6.25, 10, 0.5, 25), 'Opus 9.1': (4, 5, 8, 0.2, 20), 'Opus 9.2': (4, 5, 8, 0.2, 20),
        'Opus 10': (9, 11, 18, 0.9, 45), 'Sonnet 9': (2, 2.5, 4, 0.2, 10)}


def prices(change=None):
    """The price page as Anthropic writes it: links, notes and footnotes in the cells, and another table after it."""
    rows = dict(ROWS, **(change or {}))
    with open(PRICES, 'w') as f:
        f.write('# Pricing\n\n| Term | Meaning |\n| :-- | :-- |\n| Model | A name |\n\n'
                '| Model | Base input tokens | 5m cache writes | 1h cache writes | Cache hits and refreshes | Output tokens |\n'
                '| :---- | :---- | :---- | :---- | :---- | :---- |\n')
        for k, v in rows.items():
            if v:
                name = 'Claude ' + k + (' ([limited](https://x.test/a))' if k == 'Opus 9' else '')
                f.write('| %s | $%g / MTok | $%g / MTok | $%g / MTok | $%g / MTok<sup>2</sup> | $%g / MTok |\n' % ((name,) + v))
        f.write('\n| Model | Input | Output |\n| -- | -- | -- |\n| Claude Opus 9.1 | $1 / MTok | $1 / MTok |\n')


def offer(*ids):
    """What the models API lists, newest first."""
    API['data'] = [{'id': i, 'display_name': 'Claude', 'created_at': '2030-%02d-01T00:00:00Z' % (12 - n)} for n, i in enumerate(ids)]


def py(script, *args):
    r = subprocess.run(['/usr/bin/python3', os.path.join(HOOKS, script)] + list(args), env=ENV, capture_output=True, text=True, timeout=120)
    return r.returncode, r.stdout.strip(), r.stderr


def do(*args):
    code, out, err = py('session-model.py', *args)
    try:
        return json.loads(out.splitlines()[-1])
    except (ValueError, IndexError):
        return {'code': code, 'out': out, 'err': err}


def daily():
    """What the app does once a day: the list, then the run."""
    py('effort-hook.py', '--models')
    return do('--run')


def settings():
    with open(SETTINGS) as f:
        return json.load(f)


def write(text):
    with open(SETTINGS, 'w') as f:
        f.write(text if isinstance(text, str) else json.dumps(text, indent=2))


def state(change=None):
    try:
        s = json.load(open(STATE))
    except OSError:
        s = {}
    if change:
        change(s)
        json.dump(s, open(STATE, 'w'))
    return s


def runs():
    try:
        return open(RUNS).read().split('\n')[:-1]
    except OSError:
        return []


def log():
    try:
        return open(LOG).read()
    except OSError:
        return ''


def fresh(value=None):
    for p in (STATE, LOG, RUNS, os.path.join(KIT, 'kit-settings.json'), os.path.join(KIT, 'session-model.lock')):
        if os.path.exists(p):
            os.remove(p)
    for p in os.listdir(PROJECT):
        os.remove(os.path.join(PROJECT, p))
    write(dict({'theme': 'dark', 'permissions': {'allow': ['Read']}, 'hooks': {}}, **({'model': value} if value else {}), zLast='é'))
    stub('server', '.local/share/claude/stable/claude')
    stub('terminal', '.local/bin/claude')
    refuse()
    prices()
    offer('claude-opus-9-2', 'claude-sonnet-9', 'claude-opus-9-1', 'claude-opus-9', 'claude-haiku-9-20300101')


def session(sid, mid, text=None, ago=0, **more):
    """A session's record whose last answer is Claude Code's own error for model `mid`."""
    line = dict({'type': 'assistant', 'isApiErrorMessage': True, 'apiErrorStatus': 404, 'error': 'model_not_found',
                 'timestamp': time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime(time.time() - ago)),
                 'message': {'model': '<synthetic>', 'content': [{'type': 'text', 'text': text or
                             "There's an issue with the selected model (%s). It may not exist." % mid}]}}, **more)
    with open(os.path.join(PROJECT, sid + '.jsonl'), 'a') as f:
        f.write('{"type":"user"}\n' + json.dumps(line, separators=(',', ':')) + '\n')


# ---- the list ----
fresh()
offer('claude-opus-9-10', 'claude-opus-9-2', 'claude-opus-10-fast', 'claude-haiku-9-20300101', 'claude-opus-9')
py('effort-hook.py', '--models')
got = state()['model_list']
check('the list keeps every model by its plain name, and leaves out a variant',
      [m['label'] for m in got] == ['Opus 9.10', 'Opus 9.2', 'Haiku 9', 'Opus 9'], got)
prices({'Opus 9.10': (4, 5, 8, 0.2, 20)})
check('a version is a number in each part: 9.10 is newer than 9.2', do('--run')['now'] == 'Opus 9.10', log())

# ---- a new Opus ----
fresh()
before = list(settings())
d = daily()
check('first run: the newest Opus on the list goes in settings.json', settings().get('model') == 'claude-opus-9-2', d, log())
check('every other key stays, in its order', list(settings()) == before + ['model'] and settings()['zLast'] == 'é'
      and settings()['permissions'] == {'allow': ['Read']})
check('each Claude Code of the Mac tried it once', runs() == ['server claude-opus-9-2', 'terminal claude-opus-9-2'], runs())
check('the news comes once', d.get('news') == 'Opus 9.2' and do('--run').get('news') is None and do('--check').get('news') is None)
check('no second try and no second write', len(runs()) == 2 and log().count('claude-opus-9-2 for new sessions') == 1, log())
check('the line says which model that is', d['line'].startswith('New sessions start on Opus 9.2.') and d['pick'] == 'newest' and not d['warn'], d)
check('the menu has the newest two of each line, newest first',
      [m['label'] for m in d['models']] == ['Opus 9.2', 'Sonnet 9', 'Opus 9.1', 'Haiku 9'], d['models'])
offer('claude-opus-9-3', 'claude-opus-9-2', 'claude-opus-9-1')
prices({'Opus 9.3': (4, 5, 8, 0.2, 20)})
d = daily()
check('the next Opus needs no new Kit', settings()['model'] == 'claude-opus-9-3' and d['news'] == 'Opus 9.3', d)
check('its key keeps its place in the file', list(settings()) == before + ['model'])

# ---- a higher price ----
fresh()
daily()
offer('claude-opus-10', 'claude-opus-9-2', 'claude-opus-9-1')
d = daily()
check('a higher price changes nothing', settings()['model'] == 'claude-opus-9-2' and d['news'] is None, d)
check('and the window says so, with both prices', d['warn'] and 'Opus 10 costs more ($9 in, $45 out for each million tokens, not $4 in, $20 out)'
      in d['line'] and 'new sessions start on Opus 9.2' in d['line'] and d['pick'] == 'newest', d['line'])
check('a model that costs more is not tried', not any('opus-10' in r for r in runs()))
prices({'Opus 10': (4, 5, 8, 0.3, 20)})
check('one higher price is enough (cache reads)', daily()['warn'] and settings()['model'] == 'claude-opus-9-2')
d = do('--choose', 'claude-opus-10')
check('the person can pick it all the same', settings()['model'] == 'claude-opus-10' and d['pick'] == 'claude-opus-10' and not d['warn'], d)
fresh()
offer('claude-opus-10', 'claude-opus-9-2', 'claude-opus-9-1')
daily()
check('on a new Mac: the newest Opus that costs no more than the one before it', settings()['model'] == 'claude-opus-9-2', log())
fresh()
prices({'Opus 9.2': None})
d = daily()
check('a price that is not on the page: nothing changes', 'model' not in settings() and runs() == [] and 'has not checked it yet' in d['line'], d)
prices()
do('--check')
check('it does not try again at each minute check', 'model' not in settings())
state(lambda s: s['session_model'].update(again_at=time.time() - 1))
d = do('--check')
check('and after an hour it does', settings().get('model') == 'claude-opus-9-2' and d['news'] == 'Opus 9.2', d)

# ---- a refused model ----
fresh()
offer('claude-opus-9-1', 'claude-opus-9')
daily()
offer('claude-opus-9-2', 'claude-opus-9-1', 'claude-opus-9')
refuse('server claude-opus-9-2 refused')
d = daily()
check('a model that one Claude Code refuses is left out', settings()['model'] == 'claude-opus-9-1', log())
check("the window says that this Mac can't run it yet", d['warn'] and "can't run Opus 9.2 yet, so new sessions start on Opus 9.1" in d['line'], d)
n = len(runs())
daily()
do('--check')
check('it is not asked again the same day', len(runs()) == n)
refuse()
stub('server', '.local/share/claude/stable/claude', '# a newer Claude Code\n')
d = do('--check')
check('a new Claude Code gets the try again at once', settings()['model'] == 'claude-opus-9-2' and d['news'] == 'Opus 9.2', d, log())
fresh()
refuse('* claude-opus-9-2 other')
daily()
check('an answer from another model is a refusal', settings().get('model') == 'claude-opus-9-1', log())
fresh()
refuse('* claude-opus-9-2 limit')
d = daily()
check('a usage limit is not a refusal: nothing changes now', 'model' not in settings() and state()['session_model']['again_at'] > time.time()
      and state()['session_model'].get('tried') is None, d)

# ---- a session that the model stopped ----
fresh()
offer('claude-opus-9-1', 'claude-opus-9')
daily()
offer('claude-opus-9-2', 'claude-opus-9-1', 'claude-opus-9')
daily()
do('--check')
state(lambda s: s['session_model'].update(set_at=time.time() - 60))
session('aaaa0001', 'claude-opus-9-2', ago=3600)
session('aaaa0002', 'claude-opus-8')
session('aaaa0003', 'claude-opus-9-2', text='You reached your limit for claude-opus-9-2', apiErrorStatus=429, error='rate_limit')
session('aaaa0004', 'claude-opus-9-2', type='user')
do('--check')
check('an older refusal, another model, a limit and a quoted error change nothing', settings()['model'] == 'claude-opus-9-2', log())
session('aaaa0005', 'claude-opus-9-2')
d = do('--check')
check('a refused session brings the last good model back at once', settings()['model'] == 'claude-opus-9-1', log())
check('with a line in the log that names the session', re.search(r'model  claude-opus-9-2 stopped session aaaa0005 .* back on claude-opus-9-1', log()), log())
check('and the window says so', d['warn'] and 'could not start on Opus 9.2, so new sessions start on Opus 9.1' in d['line'], d)
daily()
check('the daily run does not set it again the same day', settings()['model'] == 'claude-opus-9-1')
state(lambda s: s['session_model']['failed']['claude-opus-9-2'].update(at=time.time() - 90000))
d = daily()
check('a day later it gets one more try, with no second news', settings()['model'] == 'claude-opus-9-2' and d['news'] is None, d)
fresh()
offer('claude-opus-9-2')
daily()
state(lambda s: s['session_model'].update(set_at=time.time() - 60))
do('--check')
session('aaaa0006', 'claude-opus-9-2')
do('--check')
check("with no model before it, the key goes out: Claude Code's own default", 'model' not in settings(), log())

# ---- the person's own choice ----
fresh('sonnet')
text = open(SETTINGS).read()
d = daily()
do('--check')
check("a model that the Kit did not write stays, to the byte", open(SETTINGS).read() == text and runs() == [], log())
check('the setting shows it as theirs', d['pick'] == 'own' and d['own'] == 'sonnet' and 'the model in your Claude Code settings' in d['line'], d)
check('the log says it once', log().count("is the person's own") == 1, log())
d = do('--choose', 'newest')
check('Newest Opus in the window takes it over', settings()['model'] == 'claude-opus-9-2' and d['pick'] == 'newest', d)
check('a pick in the window is no news', d['news'] is None and daily()['news'] is None)
write(dict(settings(), model='claude-haiku-9'))
d = do('--check')
check('a later choice in Claude Code (/model) wins again', settings()['model'] == 'claude-haiku-9' and d['pick'] == 'own' and d['own'] == 'Haiku 9', d)
fresh('claude-opus-9-2')
d = daily()
check('also when it is the newest Opus: the Kit did not write it', d['pick'] == 'own' and d['own'] == 'Opus 9.2')
check('and Newest Opus makes it the Kit\'s', do('--choose', 'newest')['pick'] == 'newest' and daily()['pick'] == 'newest')
offer('claude-opus-9-3', 'claude-opus-9-2')
prices({'Opus 9.3': (4, 5, 8, 0.2, 20)})
check('so the next one comes by itself', daily()['news'] == 'Opus 9.3' and settings()['model'] == 'claude-opus-9-3')
s = settings()
s.pop('model')
write(s)
d = do('--check')
check("a model of the Kit's that they took out stays out", 'model' not in settings() and d['pick'] == 'leave', d)
daily()
check('also after the daily run', 'model' not in settings() and do('--status')['pick'] == 'leave')

# ---- the setting ----
fresh()
daily()
d = do('--choose', 'Sonnet 9')
check('a model from the list', settings()['model'] == 'claude-sonnet-9' and d['pick'] == 'claude-sonnet-9' and 'start on Sonnet 9.' in d['line'], d)
offer('claude-opus-9-3', 'claude-opus-9-2', 'claude-sonnet-9')
daily()
check('a new Opus does not change a model they picked', settings()['model'] == 'claude-sonnet-9')
offer('claude-opus-9-2', 'claude-opus-9-1')
d = daily()
check('one that left the list gives the newest Opus, and says so', settings()['model'] == 'claude-opus-9-2' and "not on Anthropic's list" in d['line'], d)
d = do('--choose', 'leave')
check('Leave it to Claude Code takes the key out', 'model' not in settings() and d['pick'] == 'leave' and "Claude Code's own default" in d['line'], d)
daily()
do('--check')
check('and it stays out', 'model' not in settings())
check('a name that is not on the list is refused', py('session-model.py', '--choose', 'opus 99')[0] == 1 and do('--status')['pick'] == 'leave')
do('--choose', 'newest')
code, out, err = py('install-hooks.py', '--remove')
check('removing the Kit takes its model out', 'model' not in settings() and settings()['theme'] == 'dark', out, err)
fresh('opus')
py('install-hooks.py', '--remove')
check("and leaves the person's own", settings()['model'] == 'opus')

# ---- settings.json ----
fresh()
for bad in ('{"theme": "dark", "model"', '', '["a list"]'):
    write(bad)
    d = daily()
    do('--check')
    check('a damaged file is not touched: %r' % bad, open(SETTINGS).read() == bad and d['warn'] and 'not valid' in d['line'], d)
check('the log says it once', log().count('not valid JSON') == 1, log())
write({'theme': 'light'})
do('--check')
check('when it is whole again, the model goes in', settings() == {'theme': 'light', 'model': 'claude-opus-9-2'}, log())
os.remove(SETTINGS)
fresh()
os.remove(SETTINGS)
daily()
check('no file: a new one with only the model', settings() == {'model': 'claude-opus-9-2'})
fresh()
real = os.path.join(T, 'dotfiles.json')
os.rename(SETTINGS, real)
os.symlink(real, SETTINGS)
os.chmod(real, 0o600)
daily()
check('a link stays a link, and the file keeps its permissions', os.path.islink(SETTINGS) and settings()['model'] == 'claude-opus-9-2'
      and stat.S_IMODE(os.stat(real).st_mode) == 0o600)
os.remove(SETTINGS)
fresh()
sys.path.insert(0, HOOKS)
os.environ.update(ENV)
import importlib.util
spec = importlib.util.spec_from_file_location('ih', os.path.join(HOOKS, 'install-hooks.py'))
ih = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ih)
reads, real_read = [], ih.raw_settings


def raced():
    """Claude Code writes the file between the Kit's read and its write, once."""
    reads.append(1)
    if len(reads) == 2:
        write(dict(settings(), theme='light'))
    return real_read()


ih.raw_settings = raced
got = ih.set_model('claude-opus-9-2')
check("a write by Claude Code at the same time is kept", got == 'set' and settings()['theme'] == 'light'
      and settings()['model'] == 'claude-opus-9-2', got, settings())
web.shutdown()
print('all passed' if not fails else '%d failed' % fails)
sys.exit(1 if fails else 0)
