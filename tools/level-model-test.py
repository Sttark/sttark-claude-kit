#!/usr/bin/python3
"""Tests the pick under "Model that picks the level" on copies (a test Kit folder, log and home folder, a stand-in models
API): `model` in the state, as effort-hook.py model() gives it to `claude --model`. With no pick it is `sonnet`; a picked
line stays the line when a newer model comes out; an older model picked by its id stays. Then the one-time move of an id
that an earlier version saved (follow_line(), in `effort-hook.py --models`): with the time of the pick in the log, with
no time, a list that can't tell, and that it runs once. No model is called. Prints each case; exits 1 if any fails.
Run: /usr/bin/python3 tools/level-model-test.py"""
import http.server, json, os, shutil, subprocess, sys, tempfile, threading

HERE = os.path.dirname(os.path.abspath(__file__))
HOOK = os.path.normpath(os.path.join(HERE, '../Resources/hooks/effort-hook.py'))
T = tempfile.mkdtemp(prefix='level-model-test-')
HOME, KIT, LOG = (os.path.join(T, x) for x in ('home', 'kit', 'log'))
STATE = os.path.join(KIT, 'state.json')
os.makedirs(os.path.join(HOME, '.claude'))
os.makedirs(KIT)
with open(os.path.join(HOME, '.claude', '.credentials.json'), 'w') as f:
    json.dump({'claudeAiOauth': {'accessToken': 'made-up', 'expiresAt': 4102444800000}}, f)
API = {'data': []}


class Models(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps(API).encode())

    def log_message(self, *a):
        pass


web = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Models)
threading.Thread(target=web.serve_forever, daemon=True).start()
ENV = {'HOME': HOME, 'PATH': '/usr/bin:/bin', 'STTARK_KIT_DIR': KIT, 'STTARK_KIT_LOG': LOG, 'TZ': 'UTC',
       'STTARK_SESSIONS_API': 'http://127.0.0.1:%d' % web.server_port}
SONNETS = [('claude-sonnet-9-2', '2030-05-10'), ('claude-sonnet-9-1', '2030-03-10'), ('claude-sonnet-5-5', '2029-01-10')]
HAIKUS = [('claude-haiku-9-1-20300401', '2030-04-10'), ('claude-haiku-9-20290101', '2029-02-10')]
failed = []


def check(name, ok, *detail):
    print(('ok    ' if ok else 'FAIL  ') + name + ('' if ok else '  -- ' + ' | '.join(map(str, detail))))
    if not ok:
        failed.append(name)


def run(*args):
    r = subprocess.run(['/usr/bin/python3'] + list(args), env=ENV, capture_output=True, text=True, timeout=60)
    if r.returncode:
        print(r.stderr[-800:])
    return r.stdout.strip()


def state():
    with open(STATE) as f:
        return json.load(f)


def log():
    with open(LOG) as f:
        return f.read()


def day(models=None):
    """The daily read of Anthropic's list."""
    API['data'] = [{'id': i, 'created_at': d + 'T00:00:00Z'} for i, d in (SONNETS + HAIKUS if models is None else models)]
    run(HOOK, '--models')


def saved(model, picked=None, says=None):
    """A Mac with this saved pick, and the log line of a pick on that day (of `says`, else of the same model)."""
    with open(STATE, 'w') as f:
        json.dump(dict({'sessions': {}, 'paused': False}, **({'model': model} if model else {})), f)
    with open(LOG, 'w') as f:
        f.write('2029-01-20 08:00:00 app    model set to claude-haiku-9\n2029-01-20 08:00:01 app    started 1.1\n')
        if picked:
            f.write('%s 14:48:24 app    model set to %s\n' % (picked, says or model))


def used():
    """The model that a check is asked with."""
    return run('-c', "import sys; sys.path.insert(0, %r); m = __import__('effort-hook'); print(m.model())" % os.path.dirname(HOOK))


def moved(model, picked=None, says=None, models=None):
    saved(model, picked, says)
    day(models)
    return state().get('model')


try:
    # ---- the rule ----
    saved(None)
    check('never set: the newest Sonnet, by Claude Code\'s name for it', used() == 'sonnet', used())
    day()
    check('and the daily list writes no pick', 'model' not in state() and used() == 'sonnet', state())
    for line in ('sonnet', 'haiku'):
        saved(line, '2030-05-20')
        day()
        day([('claude-%s-10' % line, '2030-06-10')] + SONNETS + HAIKUS)
        check('Newest %s picked, then a newer one comes out: still the line' % line.capitalize(), used() == line, state().get('model'))
    saved(None)
    day()
    with open(LOG, 'a') as f:
        f.write('2030-05-20 09:00:00 app    model set to claude-sonnet-9-1\n')
    s = state()
    s['model'] = 'claude-sonnet-9-1'
    with open(STATE, 'w') as f:
        json.dump(s, f)
    day()
    day([('claude-sonnet-10', '2030-06-10')] + SONNETS + HAIKUS)
    check('an older one picked, then a newer one comes out: it stays', used() == 'claude-sonnet-9-1', state().get('model'))

    # ---- the one-time move, with the time of the pick ----
    check('picked while it was the newest, and still is: the line', moved('claude-sonnet-9-2', '2030-05-20') == 'sonnet', state(), log())
    check('it is logged with why', 'app    model set to sonnet: claude-sonnet-9-2 was the newest Sonnet when it was picked' in log(), log())
    check('every other key stays', state()['paused'] is False and state()['sessions'] == {} and len(state()['models']) == 4, state())
    check('picked while it was the newest, a newer one came later: the line', moved('claude-sonnet-9-1', '2030-04-20') == 'sonnet', log())
    check('the same for Haiku, whose list id has a date', moved('claude-haiku-9', '2030-03-20') == 'haiku', log())
    check('picked with a newer one on the list: it stays', moved('claude-sonnet-9-1', '2030-05-20') == 'claude-sonnet-9-1', log())
    check('and that is logged', 'model stays claude-sonnet-9-1' in log(), log())
    check('a pick of claude-sonnet-5-5 with a newer one on the list stays too', moved('claude-sonnet-5-5', '2030-05-20') == 'claude-sonnet-5-5', log())

    # ---- with no time ----
    check('no time, the newest now: the line', moved('claude-haiku-9-1') == 'haiku', log())
    check('no time, claude-sonnet-5-5: the line', moved('claude-sonnet-5-5') == 'sonnet', log())
    check('no time, another older one: it stays', moved('claude-sonnet-9-1') == 'claude-sonnet-9-1', log())
    check('the last pick in the log is of another model: as no time', moved('claude-sonnet-9-1', '2030-04-20', 'claude-haiku-9') == 'claude-sonnet-9-1', log())
    check('a model that is no Sonnet or Haiku stays', moved('claude-opus-9', '2030-05-20') == 'claude-opus-9', log())

    # ---- once ----
    check('a list with no Sonnet can\'t tell: nothing changes yet', moved('claude-sonnet-9-2', '2030-05-20', models=HAIKUS) == 'claude-sonnet-9-2'
          and 'model_lines' not in state(), state())
    day()
    check('and the next list moves it', state()['model'] == 'sonnet', log())
    s = state()
    s['model'] = 'claude-sonnet-5-5'
    with open(STATE, 'w') as f:
        json.dump(s, f)
    day()
    check('it runs once: a later pick of an older one stays', state()['model'] == 'claude-sonnet-5-5', log())
finally:
    web.shutdown()
    shutil.rmtree(T, ignore_errors=True)
print('\n%s' % ('FAILED: ' + ', '.join(failed) if failed else 'all passed'))
sys.exit(1 if failed else 0)
