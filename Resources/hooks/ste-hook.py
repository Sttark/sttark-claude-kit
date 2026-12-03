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

It never holds up or blocks an edit, and it never shows an error. A slow answer (30 seconds; STTARK_STE_TIMEOUT sets
it for tests), no Claude Code, an unreadable answer, a half-written note or a Haiku call held at the usage limit
logs one line and says nothing. Those are not cached, so the next edit tries again.

The cache is ste-note-cache.json in the Kit's folder: the sha256 of the exact text that was checked, and the answer
Haiku gave. The same text (an undo, a copy under another name) never calls Haiku twice: it tells the saved answer
again. At most CACHE_MAX answers; the oldest go first.

No key reaches the call: ANTHROPIC_API_KEY and ANTHROPIC_AUTH_TOKEN are taken out of the environment while ask()
runs (ask() passes the rest of the environment on), so the check uses the Claude Code sign-in and never an API key.
No switch: it is in with the Kit's other hooks, and it acts only on a note in a repo with tools/whats-new.py. Its
first lines read the call and leave, so other files cost almost nothing.

Logged to ~/Library/Logs/sttark-claude-kit.log, lines starting "ste-note".
STTARK_KIT_DIR and STTARK_KIT_LOG point it at a test folder and a test log.
"""
import contextlib, fcntl, hashlib, importlib.util, json, os, subprocess, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')
KIT = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
CACHE = os.path.join(KIT, 'ste-note-cache.json')
CACHE_MAX = 200     # answers the cache keeps
TOOLS = ('Write', 'Edit', 'MultiEdit')
TIMEOUT = 30        # seconds the call may take: the session waits for this hook; the hook entry allows 40
KEYS = ('ANTHROPIC_API_KEY', 'ANTHROPIC_AUTH_TOKEN')   # never passed to the call
MAX_ANSWER = 1200   # characters: a longer answer is not the list the check asks for
MAX_ITEMS = 8


def log(line):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'ste-note ' + line + '\n')
    except OSError:
        pass


def load(path, name):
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


@contextlib.contextmanager
def plain_call(m):
    """For the call to Haiku: no API key or auth token in the environment, this hook's time limit, and no second look
    at the usage limit (the hook looked just before). Put back after it."""
    kept = {k: os.environ.pop(k) for k in KEYS if k in os.environ}
    held_timeout, held_at_limit = m.TIMEOUT, m.at_limit
    m.TIMEOUT, m.at_limit = timeout(), lambda *a, **k: False
    try:
        yield
    finally:
        m.TIMEOUT, m.at_limit = held_timeout, held_at_limit
        os.environ.update(kept)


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


def findings(answer):
    """The list of breaks in Haiku's answer: empty for OK. None when the answer is not what the check asks for."""
    answer = answer.strip()
    if answer.upper().rstrip('.') == 'OK':
        return []
    if not answer or len(answer) > MAX_ANSWER:
        return None
    items = [l.strip(' -*') for l in answer.splitlines() if l.strip()]
    # "ASKS FOR A GO" is for the end of a reply: it means nothing for a note
    return [l for l in items if l.upper().rstrip('.') not in ('ASKS FOR A GO', 'OK')][:MAX_ITEMS]


def message(name, items):
    if not items:
        return 'STE check on %s: passed.' % name
    said = '; '.join(items)
    return 'STE check on %s: %s%s Fix the note.' % (name, said, '' if said.endswith('.') else '.')


def check(data):
    """The words for the session, or None. Nothing here raises: a failure is one log line."""
    found = note_path(data)
    if not found:
        return None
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
        with plain_call(m):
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
        log('%s error timed out after %ss' % (label, e.timeout))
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
