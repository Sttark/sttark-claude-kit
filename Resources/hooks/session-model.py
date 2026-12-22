#!/usr/bin/python3
"""Model for new sessions: which model a new Claude Code session on this Mac starts on, when nobody picked one for it.
Installed and kept up to date by the Sttark Claude Kit app.

A new session with no model of its own (a session on this Mac's server, a builder, `claude` in a terminal) takes
"model" from ~/.claude/settings.json, else Claude Code's own default, which can stay on an older Opus after a new one is
out. The Kit keeps that key at the newest Opus (NEWEST, unless the person picked another one in the window), and
install-hooks.py set_model() is the only code that writes it. A session that runs keeps its model when the key changes,
and so does one that Claude Code resumes, so nothing here touches a session.

run() puts the key in line with the choice. The models are Anthropic's own list, which effort-hook.py --models reads
once a day (`model_list` in the state file); no model name is in this file. For the newest Opus, a new model must pass
three checks: it is on the list; no price of it on Anthropic's price page (PRICES_URL) is higher than that of the one
before (the model the Kit has now, else the next older Opus); and each Claude Code of this Mac (the fixed copy that the
server runs, and ~/.local/bin/claude) answers one short prompt with it (try_model()). A model that costs more, or that a
Claude Code refuses, is left out, and the next older Opus that is newer than the one before gets the same checks. When a
check could not be made (no network, the usage limit), nothing changes and it tries again after AGAIN. A model that the
person picked gets the last check only: the price is their choice.

check(), each minute from the app, looks for a session that the Kit's model stopped: Claude Code writes the refusal in
the session's record (refused_in()). Then the model before it comes back at once (fail()), and the refused one is tried
again only when Claude Code changed or after a day, then 2 days, 4 days and so on.

The person's own choice wins: a "model" that the Kit did not write stays, and shows as theirs; a value of the Kit's that
they took out stays out (LEAVE).

  session-model.py --run             the day's list is read: put settings.json in line with the choice
  session-model.py --check           each minute: a refused model, and what waits for another try
  session-model.py --choose <pick>   newest, leave, or a model's id: the person's pick in the window
  session-model.py --status          what the window shows

Each prints one line of JSON: {pick, line, warn, now, models, own, news}. `news` is there once for each new model: the
app shows it as a notice. In the state file: `session_model` {choice, before, set_at, hold, failed, tried, told,
seen, again_at, list_at}. Log lines start with "model". STTARK_KIT_DIR and STTARK_KIT_LOG point it at copies, STTARK_CLAUDE_DIR at test
sessions, STTARK_PRICES_URL at a test price page; it finds Claude Code and settings.json under HOME.
tools/session-model-test.py uses them.
"""
import contextlib, fcntl, glob, importlib.util, json, os, re, subprocess, sys, time, urllib.request
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import kit_env  # no API key or auth token reaches a claude call (kit_env.py)

HERE = os.path.dirname(os.path.realpath(__file__))
PRICES_URL = os.environ.get('STTARK_PRICES_URL') or 'https://platform.claude.com/docs/en/about-claude/pricing.md'
NEWEST, LEAVE, OWN = 'newest', 'leave', 'own'
THEIRS = ('damaged', 'person', 'gone')  # model_now(): settings.json is not the Kit's to change
LINE = 'opus'
DAY = 86400
AGAIN = 3600  # seconds before a check that could not be made is made again
TRY_TIME = 90  # seconds one try of a model may take
TRIES = 3  # models tried in one run at most
TAIL = 256 * 1024  # bytes read from the end of a session's record that changed
COPIES = ('~/.local/share/claude/stable/claude', '~/.local/bin/claude')  # the server's Claude Code, and the terminal's


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


e, ih = load('effort-hook'), load('install-hooks')
KIT = os.path.dirname(e.STATE)
PROJECTS = os.path.join(os.environ.get('STTARK_CLAUDE_DIR') or os.path.expanduser('~/.claude'), 'projects')


def log(line):
    e.log('model  ' + line)


# ---------- the list and the prices ----------

def models():
    return e.peek().get('model_list') or []


def find(mid, listed=None):
    """The list's entry of a model id, also with a context suffix (claude-opus-5-5[1m]) or without its date, else None."""
    plain = str(mid or '').split('[', 1)[0]
    listed = models() if listed is None else listed
    return next((m for m in listed if m['id'] == plain), None) or next(
        (m for m in listed if re.sub(r'-\d{8}$', '', m['id']) == plain), None)


def label(mid, listed=None):
    """'Opus 5.6' for a model on the list; else the value as it is."""
    m = find(mid, listed)
    return m['label'] + (' ' + mid[mid.index('['):] if m and '[' in mid else '') if m else str(mid)


def family(listed):
    """The Opus models on the list, newest first."""
    return sorted((m for m in listed if m['line'] == LINE), key=lambda m: m['version'], reverse=True)


def resolve(name):
    """The id of a model named by its id, its name ("Opus 5.6") or its line ("opus": the newest), or None. With no list
    yet, a whole id is taken as it is."""
    want, listed = name.strip().lower(), models()
    if not listed:
        return want if want.startswith('claude-') else None
    line = sorted((m for m in listed if m['line'] == want), key=lambda m: m['version'], reverse=True)
    m = line[0] if line else find(want, listed) or next((m for m in listed if m['label'].lower() == want), None)
    return (m['id'] + want[want.index('['):] if '[' in want else m['id']) if m else None


def prices():
    """{'opus 5.6': [('Base input tokens', 4.0), ...]} from the table on Anthropic's price page: dollars for each
    million tokens. {} when the page can't be read or has no such table."""
    try:
        r = urllib.request.Request(PRICES_URL, headers={'User-Agent': 'Mozilla/5.0'})
        text = urllib.request.urlopen(r, timeout=20).read().decode('utf-8', 'replace')
    except Exception as x:
        log('the price page could not be read: %s' % str(x)[:160])
        return {}
    head, out = None, {}
    for row in text.splitlines():
        if not row.startswith('|'):
            if out:
                break
            head = None
            continue
        cells = [c.strip() for c in row.strip().strip('|').split('|')]
        if head is None:
            words = ' '.join(cells[1:]).lower()
            head = cells if cells[0].lower() == 'model' and 'input' in words and 'output' in words else []
            continue
        if not head or len(cells) != len(head):
            continue
        nums = [re.match(r'\$(\d+(?:\.\d+)?)', c) for c in cells[1:]]
        name = re.sub(r'^claude ', '', re.split(r'[\[(<]', cells[0])[0].strip().lower())
        if all(nums) and name not in out:
            out[name] = [(h, float(n.group(1))) for h, n in zip(head[1:], nums)]
    if not out:
        log('the price page has no table of models that the Kit can read')
    return out


def dearer(new, old):
    """True when one price of the new model is higher than the same price of the old one."""
    was = dict(old)
    return any(p > was[h] for h, p in new if h in was)


def in_out(row):
    """'$4 in, $20 out' of a price row."""
    pick = lambda word: next((p for h, p in row if word in h.lower()), None)
    return '$%g in, $%g out' % (pick('input') or 0, pick('output') or 0)


# ---------- one try ----------

def copies():
    """Each Claude Code of this Mac, once: {path: what tells that it changed}."""
    out, seen = {}, set()
    for p in COPIES:
        real = os.path.realpath(os.path.expanduser(p))
        if os.access(real, os.X_OK) and real not in seen:
            seen.add(real)
            st = os.stat(real)
            out[real] = '%d-%d' % (st.st_size, st.st_mtime)
    return out


def ask(claude, mid):
    """One short prompt to `mid` with this Claude Code: ('ok' | 'refused' | 'unknown', why). Unknown is every failure
    that is not about the model: no network, no sign-in, a limit."""
    env = kit_env.clean_env(drop_prefixes=kit_env.SESSION_PREFIXES)
    env['EFFORT_JUDGE'] = '1'
    try:
        r = subprocess.run([claude, '-p', '--model', mid, '--effort', 'low', '--no-session-persistence', '--strict-mcp-config',
                            '--tools', '', '--settings', '{"disableAllHooks":true}', '--output-format', 'json',
                            'Reply with only: ok'], capture_output=True, text=True, timeout=TRY_TIME, env=env, cwd='/tmp',
                           stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired) as x:
        return 'unknown', type(x).__name__
    d = {}
    for line in reversed(r.stdout.splitlines()):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        if isinstance(d, dict):
            break
    said = ' '.join(str(d.get('result') or r.stderr or r.stdout).split())[:200]
    used = [str(k).split('[', 1)[0] for k in d.get('modelUsage') or {}] if isinstance(d, dict) else []
    plain = mid.split('[', 1)[0]
    if r.returncode == 0 and not d.get('is_error') and used:
        return ('ok', '') if plain in used else ('refused', 'it answered with %s' % ', '.join(used))
    if about_model(d.get('api_error_status'), d.get('api_error_type'), said, plain):
        return 'refused', said
    return 'unknown', said or 'exit %d' % r.returncode


def about_model(status, kind, text, mid):
    """Whether an error says that the model can't be used, and not that a limit, a sign-in or the network failed."""
    if status in (401, 429) or (status or 0) >= 500:
        return False
    return kind in ('not_found_error', 'model_not_found') or 'selected model' in text or (
        status in (400, 403, 404) and mid in text)


def try_model(r, mid):
    """('ok' | 'refused' | 'unknown', why) of each Claude Code of this Mac. An answer counts until a Claude Code
    changes; a refusal for a day at most. `r`: session_model, which keeps the answers."""
    now, have = time.time(), copies()
    if not have:
        return 'unknown', "Claude Code isn't installed"
    old = (r.get('tried') or {}).get(mid) or {}
    if old.get('copies') == have and (old['ok'] or now - old['at'] < DAY):
        return ('ok', '') if old['ok'] else ('refused', old['why'])
    if e.at_limit():
        return 'unknown', 'at the usage limit'
    for path in have:
        got, why = ask(path, mid)
        if got != 'ok':
            log('%s: %s by %s: %s' % (mid, 'refused' if got == 'refused' else 'not tried', path, why))
            break
    if got != 'unknown':
        r.setdefault('tried', {})[mid] = {'ok': got == 'ok', 'at': now, 'copies': have, 'why': why}
    return got, why


# ---------- the choice ----------

def failed(r, mid):
    """Whether a session could not start on this model, and it is not time to try it again."""
    f = (r.get('failed') or {}).get(mid)
    return bool(f) and f['copies'] == copies() and time.time() < f['at'] + DAY * 2 ** (f['times'] - 1)


def newest(r, listed, now_id):
    """(the model for the newest Opus or None, hold): the newest Opus that passes the checks, `now_id` when no newer
    one does. `hold` says why the newest one of all is not it: {why, id, ...}."""
    opus, now_m, hold, table, asked = family(listed), find(now_id, listed), None, None, 0
    now_m = now_m if now_m and now_m['line'] == LINE else None
    for i, m in enumerate(opus):
        if now_m and m['version'] <= now_m['version']:
            return now_id, hold
        why = {'id': m['id']}
        base = now_m or (opus[i + 1] if i + 1 < len(opus) else None)
        if failed(r, m['id']):
            hold = hold or dict(why, why='failed')
            continue
        if base:
            table = prices() if table is None else table
            new, old = table.get(m['label'].lower()), table.get(base['label'].lower())
            if not new or not old:
                return now_id, hold or dict(why, why='no price')
            if dearer(new, old):
                hold = hold or dict(why, why='price', new=in_out(new), old=in_out(old))
                continue
        if asked == TRIES:
            break
        asked += 1
        got, said = try_model(r, m['id'])
        if got == 'ok':
            return m['id'], hold
        hold = hold or dict(why, why='refused' if got == 'refused' else 'not tried', said=said)
        if got != 'refused':
            break
    return now_id if now_m else None, hold


def picked(r, listed, choice, now_id):
    """The same for a model that the person picked: only the try, and the newest Opus when it left the list."""
    if find(choice, listed) is None and listed:
        got, _ = newest(r, listed, now_id)
        return got, {'id': choice, 'why': 'not listed'}
    if choice == now_id:
        return choice, None
    if failed(r, choice):
        return now_id, {'id': choice, 'why': 'failed'}
    got, said = try_model(r, choice)
    if got == 'ok':
        return choice, None
    return now_id, {'id': choice, 'why': 'refused' if got == 'refused' else 'not tried', 'said': said}


def record():
    return dict(e.peek().get('session_model') or {})


def keep(r):
    with e.state() as s:
        s['session_model'] = r


def run(choice=None):
    """settings.json in line with the choice; `choice`: the person's new pick. Returns the news, or None."""
    r, listed = record(), models()
    now_id, whose = ih.model_now()
    if choice:
        r['choice'] = choice
        for k in ('hold', 'again_at', 'seen'):
            r.pop(k, None)
        (r.get('failed') or {}).pop(choice, None)
        log('the person picked %s' % choice)
    if whose == 'damaged' or (whose in THEIRS and not choice):
        if r.get('seen') != [whose, now_id]:
            r['seen'] = [whose, now_id]
            if whose == 'gone':  # set_model() forgets the Kit's value, so the key is nobody's from now on
                ih.set_model(None)
                r['choice'] = LEAVE
                r.pop('seen')
            log({'damaged': 'settings.json is not valid JSON: the Kit does not write to it',
                 'person': '%s in settings.json is the person\'s own: it stays' % now_id,
                 'gone': 'the person took the model out of settings.json: it stays out'}[whose])
        r.pop('hold', None)
        keep(r)
        return None
    r.pop('seen', None)
    want = r.get('choice') or NEWEST
    if want == LEAVE:
        done = ih.set_model(None)
        if done == 'removed':
            log('taken out of settings.json: Claude Code picks the model')
        r.pop('hold', None)
        r.pop('again_at', None)
        keep(r)
        return None
    kits = now_id if whose == 'kit' else None
    target, hold = newest(r, listed, kits) if want == NEWEST else picked(r, listed, want, kits)
    if hold and hold != r.get('hold'):
        log('%s is held: %s%s' % (hold['id'], hold['why'], ' (%s, not %s)' % (hold['new'], hold['old']) if 'new' in hold else ''))
    r['hold'] = hold
    r['again_at'] = time.time() + AGAIN if not listed or (hold or {}).get('why') in ('no price', 'not tried') else 0
    news = None
    if target and (target != kits or whose != 'kit'):
        done = ih.set_model(target, force=bool(choice))
        log('%s for new sessions, was %s: %s' % (target, now_id or 'not set', done))
        if done in ('set', 'unchanged'):
            r['before'] = kits if kits != target else r.get('before')
            r['set_at'] = time.time()
            told = r.setdefault('told', [])
            if target not in told:
                told.append(target)
                news = None if choice else label(target, listed)
        elif done == 'busy':
            r['again_at'] = time.time() + AGAIN
    keep(r)
    return news


# ---------- a session that the model stopped ----------

def refused_in(mid, since, looked):
    """The id of a session that could not go on because Claude refused model `mid` after `since`, and what it said, or
    None: Claude Code writes such a refusal in the session's record as an answer with isApiErrorMessage. Only records
    that changed since `looked` are read."""
    for path in glob.glob(os.path.join(PROJECTS, '*', '*.jsonl')):
        try:
            if os.path.getmtime(path) < looked:
                continue
        except OSError:
            continue
        for line in reversed(e.tail_bytes(path, TAIL).split(b'\n')):
            if b'"isApiErrorMessage":true' not in line or mid.encode() not in line:
                continue
            try:
                d = json.loads(line)
            except ValueError:
                continue
            text = ' '.join(e.text_of((d.get('message') or {}).get('content')).split())
            if (d.get('type') == 'assistant' and (e.iso_time(d.get('timestamp')) or 0) > since and mid in text
                    and about_model(d.get('apiErrorStatus'), d.get('error'), text, mid)):
                return os.path.basename(path)[:-len('.jsonl')], text[:200]
    return None


def fail(r, mid, sid, said):
    """The model before `mid` comes back, or none when there was none: Claude Code's own default, which worked."""
    f = r.setdefault('failed', {})
    f[mid] = {'at': time.time(), 'times': (f.get(mid) or {}).get('times', 0) + 1, 'copies': copies(), 'session': sid}
    (r.get('tried') or {}).pop(mid, None)
    back = r.get('before')
    back = back if back and back != mid and not failed(r, back) else None
    done = ih.set_model(back)
    r.update(before=None, hold={'id': mid, 'why': 'failed'}, again_at=0, set_at=time.time())
    log('%s stopped session %s (%s): new sessions are back on %s: %s' % (
        mid, sid, said, back or "Claude Code's default", done))
    keep(r)


def check(looked):
    """`looked`: when the last check began."""
    r, now = record(), time.time()
    mid, whose = ih.model_now()
    if whose == 'kit':
        hit = refused_in(mid, r.get('set_at') or 0, max(looked, r.get('set_at') or 0) - 5)
        if hit:
            fail(r, mid, *hit)
            return run()
    if r.get('seen') != ([whose, mid] if whose in THEIRS else None):  # the person changed the key, or the file is whole again
        return run()
    if whose in THEIRS or r.get('choice') == LEAVE:
        return None
    listed_at = e.peek().get('models_at') or 0
    if (not models() or now - listed_at > DAY + AGAIN) and now - (r.get('list_at') or 0) > AGAIN:
        r['list_at'] = now
        keep(r)
        try:
            with contextlib.redirect_stdout(sys.stderr):  # list_models() prints the list for the app
                e.list_models()
        except Exception as x:
            log("Anthropic's list could not be read: %s" % str(x)[:160])
            return None
        return run()
    hold = r.get('hold') or {}
    old = ((r.get('tried') or {}).get(hold.get('id')) or (r.get('failed') or {}).get(hold.get('id')) or {}).get('copies')
    changed = hold.get('why') in ('refused', 'failed') and old and old != copies()  # another Claude Code: it may run it
    if changed or 0 < (r.get('again_at') or 0) <= now:
        return run()
    return None


# ---------- what the window shows ----------

def status(news=None):
    s = e.peek()
    r, listed = s.get('session_model') or {}, s.get('model_list') or []
    now_id, whose = ih.model_now()
    choice, hold = r.get('choice') or NEWEST, r.get('hold') or {}
    pick, warn = choice, False
    name = label(now_id, listed) if now_id else ''
    held = label(hold.get('id') or '', listed)
    stay = 'new sessions start on %s' % name if name else "Claude Code's own default stays"
    if whose == 'damaged':
        line, warn = "~/.claude/settings.json is not valid, so the Kit can't set a model. New sessions start on Claude Code's own default.", True
    elif whose == 'person':
        pick = LEAVE if choice == LEAVE else OWN
        line = 'New sessions start on %s, the model in your Claude Code settings.' % name
    elif choice == LEAVE or whose == 'gone':
        pick, line = LEAVE, "New sessions start on Claude Code's own default."
    elif hold.get('why') == 'price':
        line, warn = '%s costs more (%s for each million tokens, not %s), so %s. Pick it here to use it.' % (
            held, hold['new'], hold['old'], stay), True
    elif hold.get('why') == 'refused':
        line, warn = "This Mac's Claude Code can't run %s yet, so %s. The Kit tries again each day." % (held, stay), True
    elif hold.get('why') == 'failed':
        line, warn = 'A session could not start on %s, so %s. The Kit tries it again later.' % (held, stay), True
    elif hold.get('why') == 'not listed':
        line, warn = "%s is not on Anthropic's list any more, so %s." % (held, stay), True
    elif hold:
        line = '%s is new. The Kit has not checked it yet, so %s.' % (held, stay)
    elif name:
        line = 'New sessions start on %s. A session that runs keeps its model.' % name
    else:
        line = "The Kit reads Anthropic's list of models first. New sessions start on Claude Code's own default."
    shown, lines = [], {}
    for m in listed:  # the newest two of each line, and the pick
        lines[m['line']] = lines.get(m['line'], 0) + 1
        if lines[m['line']] <= 2 or m['id'] == choice:
            shown.append({'id': m['id'], 'label': m['label']})
    if pick not in (NEWEST, LEAVE, OWN) and not any(m['id'] == pick for m in shown):
        shown.append({'id': pick, 'label': label(pick, listed)})
    return {'pick': pick, 'line': line, 'warn': warn, 'now': name, 'models': shown,
            'own': name if whose == 'person' else '', 'news': news}


def main(args):
    if args == ['--status']:
        print(json.dumps(status()))
        return 0
    if args[:1] not in (['--run'], ['--check'], ['--choose']) or (args[0] == '--choose') != (len(args) == 2):
        print(__doc__, file=sys.stderr)
        return 2
    os.makedirs(KIT, exist_ok=True)
    with open(os.path.join(KIT, 'session-model.lock'), 'a+') as lock:  # it holds when the last check began
        try:  # a pick waits for the run under way; the minute check leaves it alone
            fcntl.flock(lock, fcntl.LOCK_EX | (0 if args[0] != '--check' else fcntl.LOCK_NB))
        except BlockingIOError:
            print(json.dumps(status()))
            return 0
        if args[0] == '--choose':
            pick = args[1] if args[1] in (NEWEST, LEAVE) else resolve(args[1])
            if not pick:
                print("session-model.py: %s is not on Anthropic's list" % args[1], file=sys.stderr)
                return 1
            news = run(pick)
        elif args[0] == '--run':
            news = run()
        else:
            lock.seek(0)
            last, now = lock.read().strip(), time.time()
            news = check(float(last) if re.match(r'\d+(\.\d+)?$', last) else now)
            lock.seek(0)
            lock.truncate()
            lock.write('%.0f' % now)
    print(json.dumps(status(news)))
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
