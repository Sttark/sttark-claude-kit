#!/usr/bin/python3
"""Claude Code hook (PostToolUse, matcher Write|Edit|MultiEdit): the STE check of a What's new note, on its own.

When a session writes or edits whats-new/<slug>.md in a repo that has tools/whats-new.py (the Kit's own repo), the
note's words (its title, its lead and its points: ste_text() in that repo's tools/whats-new.py, the text
`whats-new.py ste` reads by hand) go to the Kit's own STE check, ask() in working-rules-hook.py: a quick call to
Haiku with hooks off. The answer goes back to the session as PostToolUse additionalContext, so no one runs the
check by hand:
  - findings:  "STE check on whats-new/<slug>.md: <findings> Fix the note."
  - OK:        "STE check on whats-new/<slug>.md: passed." A short line, not nothing, so the session knows the check ran
               (a silent pass and a check that failed would look the same).
  - anything else (a file that is not a note, a note that does not parse yet, a slow or failed call): nothing.

It never blocks an edit, and it never shows an error. It is not async, since its answer goes to the session: the session
waits for it. When the note is not in the cache, the hook takes up to about 35 seconds in all. That is the read of the
usage limit, then the call of up to 30. A note in the cache answers at once. The whole hook plans for BUDGET (35) seconds,
under the 40 that its entry allows. So the call gets 30 seconds or the time that is left, if that is less.
STTARK_STE_TIMEOUT sets the 30 for tests. A slow answer, no time left or no Claude Code logs one line and says nothing.
So does a half-written note, an unreadable answer (not exactly OK, and with no list item) or a Haiku call held at the
usage limit. Those are not cached, so the next edit tries again.

The cache is ste-note-cache.json in the Kit's folder: the sha256 of the exact text that was checked, and the answer
Haiku gave. The same text (an undo, a copy under another name) never calls Haiku twice: it tells the saved answer
again. At most CACHE_MAX answers; the oldest go first.

No key reaches the call: ask() in working-rules-hook.py takes ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN out of the
environment of every call (kit_env.clean_env(), kit_env.py next to it), so the check uses the Claude Code sign-in and
never an API key. This hook does not do it twice.
Always on, with no switch: it is in with the Kit's other hooks, and it acts only on a note in a repo with
tools/whats-new.py. It reads the call and checks the path first, and loads importlib.util, subprocess and contextlib
only after that, so other files cost almost nothing.

Logged to ~/Library/Logs/sttark-claude-kit.log, lines starting "ste-note".
STTARK_KIT_DIR and STTARK_KIT_LOG point it at a test folder and a test log.
"""
import fcntl, hashlib, json, os, re, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')
KIT = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
CACHE = os.path.join(KIT, 'ste-note-cache.json')
CACHE_MAX = 200     # answers the cache keeps
TOOLS = ('Write', 'Edit', 'MultiEdit')
TIMEOUT = 30        # seconds the call may take: the session waits for this hook; the hook entry allows 40
BUDGET = 35         # seconds the whole hook plans for (the usage read comes before the call), under the 40 of the entry
MIN_CALL = 3        # seconds: with less time left than this, the call is not made
MAX_ANSWER = 1200   # characters: a longer answer is not the list the check asks for
MAX_ITEMS = 8


def log(line):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'ste-note ' + line + '\n')
    except OSError:
        pass


def load(path, name):
    import importlib.util   # only a note needs it
    spec = importlib.util.spec_from_file_location(name, path)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


_rules = None


def rules():
    """working-rules-hook.py, the Kit's own check: ask() and at_limit()."""
    global _rules
    if _rules is None:
        _rules = load(os.path.join(HERE, 'working-rules-hook.py'), 'working_rules_hook')
    return _rules


def note_path(data):
    """(the note's path, its repo's folder) when this call wrote a whats-new/<slug>.md in a repo that has
    tools/whats-new.py, else None. Cheap: it reads the call and looks at names."""
    if data.get('tool_name') not in TOOLS:
        return None
    tool_input = data.get('tool_input')
    path = tool_input.get('file_path') if isinstance(tool_input, dict) else None
    if not isinstance(path, str) or not path.endswith('.md'):
        return None
    cwd = data.get('cwd')
    path = os.path.abspath(os.path.join(cwd if isinstance(cwd, str) else '', os.path.expanduser(path)))
    folder = os.path.dirname(path)
    if os.path.basename(folder) != 'whats-new' or os.path.basename(path) == 'README.md':   # note_files() in whats-new.py
        return None
    root = os.path.dirname(folder)
    if not os.path.isfile(path) or not os.path.isfile(os.path.join(root, 'tools', 'whats-new.py')):
        return None
    return path, root


def timeout():
    try:
        seconds = float(os.environ.get('STTARK_STE_TIMEOUT') or TIMEOUT)
    except ValueError:
        return TIMEOUT
    return seconds if seconds > 0 else TIMEOUT


class limited_call:
    """For the call to Haiku: its time limit, and no second look at the usage limit (the hook looked just before).
    Put back after it."""
    def __init__(self, m, seconds):
        self.m, self.seconds = m, seconds

    def __enter__(self):
        self.held = self.m.TIMEOUT, self.m.at_limit
        self.m.TIMEOUT, self.m.at_limit = self.seconds, lambda *a, **k: False

    def __exit__(self, *exc):
        self.m.TIMEOUT, self.m.at_limit = self.held


def cache_read():
    try:
        with open(CACHE) as f:
            saved = json.load(f)
    except (OSError, ValueError):
        return {}
    return saved if isinstance(saved, dict) else {}


def cache_get(key):
    entry = cache_read().get(key)
    answer = entry.get('answer') if isinstance(entry, dict) else None
    return answer if isinstance(answer, str) else None


def cache_put(key, answer):
    """Saves the answer under the key, under a lock (sessions run at the same time); the oldest answers go over
    CACHE_MAX."""
    os.makedirs(KIT, exist_ok=True)
    with open(CACHE + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        saved = cache_read()
        saved.pop(key, None)
        saved[key] = {'answer': answer, 'at': int(time.time())}
        while len(saved) > CACHE_MAX:
            del saved[next(iter(saved))]
        tmp = '%s.%d.tmp' % (CACHE, os.getpid())
        try:
            with open(tmp, 'w') as f:
                json.dump(saved, f)
            os.replace(tmp, CACHE)
        except OSError:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise


BULLET = re.compile(r'^\s*(?:[-*\u2022]+|\d+[.)])\s*')


def findings(answer):
    """The list of breaks in Haiku's answer: empty for OK. None when the answer is not what the check asks for:
    only an answer that is exactly OK, or that has list items, is. An item is a line with a bullet or a number
    ("- utilize: use"). A line of the check's own shape, "word or phrase: what to use", is an item too. A line of only
    dashes is not an item. One line of prose ("The note follows STE.") and error text are not."""
    answer = answer.strip()
    if answer.upper().rstrip('.') == 'OK':
        return []
    if not answer or len(answer) > MAX_ANSWER:
        return None
    items, only_go = [], False
    for line in answer.splitlines():
        text = BULLET.sub('', line).strip(' -*')
        if not text:
            continue
        # "ASKS FOR A GO" is for the end of a reply: it means nothing for a note
        if text.upper().rstrip('.') == 'ASKS FOR A GO':
            only_go = True
        elif text.upper().rstrip('.') != 'OK' and not text.lower().startswith('error') and (
                BULLET.match(line) or re.search(r'\S: \S', text)):
            items.append(text)
    if not items and not only_go:
        return None
    return items[:MAX_ITEMS]


def message(name, items):
    if not items:
        return 'STE check on %s: passed.' % name
    said = '; '.join(items)
    return 'STE check on %s: %s%s Fix the note.' % (name, said, '' if said.endswith('.') else '.')


def check(data):
    """The words for the session, or None. Nothing here raises: a failure is one log line."""
    start = time.time()
    found = note_path(data)
    if not found:
        return None
    import subprocess   # only a note needs it (the call, and its TimeoutExpired)
    path, root = found
    full = data.get('session_id') if isinstance(data.get('session_id'), str) else ''
    name = 'whats-new/' + os.path.basename(path)
    label = '%s %s' % (full[:8], name)
    try:
        try:
            text = load(os.path.join(root, 'tools', 'whats-new.py'), 'whats_new_note').ste_text(path)
        except ValueError as e:   # a note a session is still writing: `whats-new.py check` tells the facts
            log('%s not checked, it does not parse yet: %s' % (label, str(e)[:120]))
            return None
        key = hashlib.sha256(text.encode('utf-8')).hexdigest()
        answer = cache_get(key)
        items = findings(answer) if answer is not None else None
        if items is not None:   # a saved answer that is not a list (the file was changed by hand) is not used
            log('%s cached %s' % (label, 'ok' if not items else 'noted: ' + '; '.join(items)))
            return message(name, items)
        m = rules()
        transcript = data.get('transcript_path') if isinstance(data.get('transcript_path'), str) else None
        if m.at_limit(full or None, transcript):
            log('%s not checked, the session waits at its usage limit' % label)
            return None
        t0 = time.time()
        left = BUDGET - (t0 - start)   # the usage read above may have been slow: the whole hook stays under BUDGET
        if left < MIN_CALL:
            log('%s not checked, no time left after the usage read (%.1fs)' % (label, t0 - start))
            return None
        with limited_call(m, min(timeout(), left)):
            answer = m.ask(text, full or None, transcript)
        secs = time.time() - t0
        if not answer or not answer.strip():
            log('%s error empty answer (%.1fs)' % (label, secs))
            return None
        items = findings(answer)
        if items is None:
            log('%s error unreadable answer %r (%.1fs)' % (label, answer[:80], secs))
            return None
        log('%s %s (%.1fs)' % (label, 'ok' if not items else 'noted: ' + '; '.join(items), secs))
        try:
            cache_put(key, answer.strip())
        except OSError as e:
            log('%s error cache not saved %s: %s' % (label, type(e).__name__, str(e)[:120]))
        return message(name, items)
    except subprocess.TimeoutExpired as e:   # its text holds the whole prompt: say only that it was slow
        log('%s error timed out after %.1fs' % (label, e.timeout))   # the limit can be the time left: not every digit
    except Exception as e:
        log('%s error %s: %s' % (label, type(e).__name__, str(e)[:160]))
    return None


def run(data):
    """The hook's answer for one call, or None. Never raises."""
    try:
        words = check(data) if isinstance(data, dict) else None
    except Exception as e:
        log('error %s: %s' % (type(e).__name__, str(e)[:160]))
        return None
    if not words:
        return None
    return {'hookSpecificOutput': {'hookEventName': 'PostToolUse', 'additionalContext': words}}


def main():
    if os.environ.get('STE_JUDGE') or os.environ.get('EFFORT_JUDGE'):   # a call that is itself a check
        return
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    out = run(data)
    if out:
        print(json.dumps(out))


if __name__ == '__main__':
    main()
