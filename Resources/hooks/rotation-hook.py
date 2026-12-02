#!/usr/bin/python3
"""Claude Code UserPromptSubmit hook, on with the Orchestrator switch ("orchestrator": true in the kit's
state.json). Tells the main agent when it is time to rotate the session: write the state file and the Open
snapshot, then /clear. No model calls.

Two signals:
- Context: the latest main-thread assistant message in the transcript gives the tokens in the window
  (input + cache read + cache creation). The window is 1,000,000 when a model name has [1m] or the usage is
  already over 200,000, else 200,000. The window is the point where Claude Code compacts, so the reminder
  comes first. In order: STTARK_CONTEXT_WINDOW; the auto-compact window the person set (env
  CLAUDE_CODE_AUTO_COMPACT_WINDOW, under 100,000 counts as 100,000; then the same name in a settings `env`; then
  `modelSettings[model].autoCompactWindow` and `autoCompactWindow` in the project's settings.local.json, the
  project's settings.json and the user's settings.json, $CLAUDE_CONFIG_DIR or ~/.claude; the first usable one
  wins; a model's entry of "auto" stops the search and the default is used; `--autocompact` is not read). The set
  value is capped at the model's own window, as Claude Code does: 1,000,000 for native 1M models and [1m] names,
  else 200,000, and 200,000 with CLAUDE_CODE_DISABLE_1M_CONTEXT. So a top-level "autoCompactWindow": 1000000 is
  safe: it gives 200,000 on a 200k model. Else the model's default: native 1M models (Fable, Sonnet 5+, Haiku 5.5,
  Opus 4.7+, found from the transcript's model id, with a date, @date, Bedrock or Vertex forms; Opus 4 and its
  8-digit dates are not native) compact near 400,000, so 400,000 ([1m] changes nothing there); a [1m] name
  (Opus/Sonnet 4.6) in the configured model (hook input `model`, ANTHROPIC_MODEL, then "model" in those settings
  files, the first set) gives 1,000,000; anything else, unknown models too, 200,000. Usage past a default moves it
  up (200,000, 400,000, 1,000,000), so a resumed long session or a wrong guess still gets a reminder. A 4.6 [1m]
  chosen only in the picker is seen as 200k until usage passes it, so it gets an early "Rotation now", never a
  missed one. For 60% at 600,000 on a native model the person runs `/autocompact 1M` (saves for the current
  model only). The thresholds are 60% and 80% of the window; on a 200,000 window 80% is 160,000 and compaction is
  at about 167,000, a narrow margin.
- Topic: the name hook (name-hook.py) renames a session it named when the work moves to another topic. The new
  name arrives as `session_title`; a change from the last name seen here, to a name the name hook chose
  (state.json "auto_names"), is a rename.

Says it at 60% or more (and at each 10 percent step after) and once per rename; "Rotation now" from 80%.
Last-seen name and last step said are kept per session in state.json under "rotation", under the same lock.
Log lines start with `rotate` (STTARK_KIT_DIR and STTARK_KIT_LOG point it at a test folder and log).
Any error is logged and the hook says nothing; it never blocks a prompt.
"""
import fcntl, json, os, re, sys, time
from contextlib import contextmanager

DIR = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
STATE = os.path.join(DIR, 'state.json')
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')
KEEP = 86400
TAIL = 4_000_000   # bytes of the transcript's end that are read


def log(line):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + line + '\n')
    except OSError:
        pass


@contextmanager
def state():
    os.makedirs(DIR, exist_ok=True)
    with open(STATE + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            s = json.load(open(STATE))
        except (OSError, ValueError):
            s = {}
        yield s
        tmp = STATE + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(s, f, indent=1)
        os.replace(tmp, STATE)


def usage(path):
    """(tokens in the window, model) from the latest main-thread assistant message, or None."""
    with open(path, 'rb') as f:
        f.seek(max(0, os.path.getsize(path) - TAIL))
        lines = f.read().decode('utf-8', 'replace').splitlines()
    for line in reversed(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        m = e.get('message') if isinstance(e, dict) else None
        if (e.get('type') != 'assistant' or e.get('isSidechain') or not isinstance(m, dict)
                or not isinstance(m.get('usage'), dict) or m.get('model') == '<synthetic>'):
            continue
        u = m['usage']
        n = sum(int(u.get(k) or 0) for k in ('input_tokens', 'cache_read_input_tokens', 'cache_creation_input_tokens'))
        return n, str(m.get('model') or '')
    return None


_END = r'(?=$|-\d{8}|@|\[|-v|:)'            # what may follow a version: the end, a date, @date, [1m], -v1:0, :0
_MINOR = r'(?:[5-9]|[1-9]\d)'
NATIVE_1M = re.compile(
    r'fable'
    r'|claude-(?:sonnet|opus)-(?:[5-9]|[1-9]\d)(?:-\d{1,2})?' + _END +      # Sonnet 5+ and Opus 5+, with a minor or none
    r'|claude-opus-4-(?:[7-9]|[1-9]\d)' + _END +                                    # Opus 4.7 and later
    r'|claude-haiku-5-' + _MINOR + _END + r'|claude-haiku-(?:[6-9]|[1-9]\d)')   # Haiku 5.5 and later
STEPS = (200_000, 400_000, 1_000_000)   # the windows a session can compact at, smallest first
MAX_WINDOW = 1_000_000


def settings_files(cwd):
    cfg = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.expanduser('~/.claude')
    paths = [os.path.join(cwd, '.claude', n) for n in ('settings.local.json', 'settings.json')] if cwd else []
    out = []
    for p in paths + [os.path.join(cfg, 'settings.json')]:
        try:
            d = json.load(open(p))
        except (OSError, ValueError):
            continue
        if isinstance(d, dict):
            out.append(d)
    return out


def configured_model(cwd, files=None):
    """The one model the person configured, by Claude Code's order (docs: model-config, "Setting your model"):
    ANTHROPIC_MODEL, then "model" in the project's settings.local.json, the project's settings.json, and the
    user's settings.json ($CLAUDE_CONFIG_DIR or ~/.claude). The first one set wins; '' if none."""
    if os.environ.get('ANTHROPIC_MODEL'):
        return os.environ['ANTHROPIC_MODEL']
    for d in settings_files(cwd) if files is None else files:
        m = d.get('model')
        if isinstance(m, str) and m:
            return m
    return ''


def parse_tokens(v, env=False):
    """A window size as tokens, or None. Numbers and strings like 500000, 500k, 1M; a bare number from 100 to
    1000 means thousands, except in the env variable, where a bare number is tokens. 'auto' and bad values: None."""
    if isinstance(v, bool):
        return None
    try:
        if isinstance(v, (int, float)):
            n = float(v)
        elif isinstance(v, str):
            t = v.strip().lower()
            mult = 1000 if t.endswith('k') else 1_000_000 if t.endswith('m') else 1
            n = float(t[:-1] if mult > 1 else t) * mult
            if mult == 1 and not env and 100 <= n <= 1000:
                n *= 1000
        else:
            return None
        if n != n or n <= 0 or (n < 100_000 and not env):
            return None
        return int(min(max(n, 100_000), MAX_WINDOW))   # the variable under 100k counts as 100k, as in Claude Code
    except (ValueError, OverflowError):
        return None


def key_matches(key, model):
    """A modelSettings key names the model: the model id is the key, or the key with a date, @date, [1m], -v1:0 or
    :0 after it, or with a provider prefix (us.anthropic.<key>-v1:0). A key that is a prefix of another version
    (claude-opus-5 for claude-opus-5-5) does not match."""
    if not key:
        return False
    return re.search(r'(?:^|[./])' + re.escape(key.lower()) + _END, str(model).lower()) is not None


def autocompact_window(model, files):
    """The auto-compact window the person set, in tokens, or None for the model's default ('auto' counts as
    unset). Order (docs: model-config, "Set the auto-compact window"): CLAUDE_CODE_AUTO_COMPACT_WINDOW in the
    environment, then in a settings file's `env`; then, file by file (project local, project, user), the
    model's entry in `modelSettings`, then the top-level `autoCompactWindow`. The first usable value wins."""
    n = parse_tokens(os.environ.get('CLAUDE_CODE_AUTO_COMPACT_WINDOW'), env=True)
    if n:
        return n
    for d in files:
        e = d.get('env')
        n = parse_tokens(e.get('CLAUDE_CODE_AUTO_COMPACT_WINDOW'), env=True) if isinstance(e, dict) else None
        if n:
            return n
    for d in files:
        ms = d.get('modelSettings')
        if isinstance(ms, dict):
            keys = [k for k, v in ms.items() if isinstance(k, str) and key_matches(k, model)
                    and isinstance(v, dict) and 'autoCompactWindow' in v]
            if keys:   # a model's own entry ("auto" too: it stops the search) beats the top-level key in its file
                return parse_tokens(ms[max(keys, key=len)]['autoCompactWindow'])
        n = parse_tokens(d.get('autoCompactWindow'))
        if n:
            return n
    return None


def disable_1m(files):
    vals = [os.environ.get('CLAUDE_CODE_DISABLE_1M_CONTEXT')]
    for d in files:
        e = d.get('env')
        vals.append(e.get('CLAUDE_CODE_DISABLE_1M_CONTEXT') if isinstance(e, dict) else None)
    v = next((str(x) for x in vals if x not in (None, '')), '')
    return v.strip().lower() in ('1', 'true', 'yes', 'on')


def window(tokens, model, chosen='', cwd=''):
    """The size the percentages are of: the point where Claude Code compacts, so the reminder comes first.
    STTARK_CONTEXT_WINDOW wins. Else the auto-compact window the person set (see autocompact_window). Else the
    model's default: native 1M models (Fable, Sonnet 5+, Haiku 5.5, Opus 4.7+) compact near 400,000 (about 367,000),
    200,000 with CLAUDE_CODE_DISABLE_1M_CONTEXT; a [1m] name (4.6) gives 1,000,000; other and unknown models
    give 200,000. Usage already past a default moves it up (200,000, 400,000, 1,000,000), because a session
    resumed past 400,000 runs to 1M and an unknown model may not compact where we think."""
    try:
        return int(os.environ['STTARK_CONTEXT_WINDOW'])
    except (KeyError, ValueError):
        pass
    files = settings_files(cwd)
    names = f'{model} {chosen or configured_model(cwd, files)}'.lower()
    native = NATIVE_1M.search(str(model).lower()) is not None
    cap = 200_000 if disable_1m(files) else MAX_WINDOW if native or '[1m]' in names else 200_000
    n = autocompact_window(model, files)
    if n:
        return min(n, cap)   # Claude Code caps the window at the model's own
    base = 400_000 if native and cap > 200_000 else 1_000_000 if cap > 200_000 else 200_000   # [1m] changes nothing on native
    return next((w for w in STEPS if w >= base and tokens <= w), MAX_WINDOW)


def chosen_model(data):
    m = data.get('model')
    return m if isinstance(m, str) else ''


def saved_note(cwd):
    """Says that questions and findings are saved automatically, and where the state file is."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import daylog
        sp = daylog.state_path(daylog.repo_of(cwd or None))
    except Exception:
        sp = os.path.join(DIR, 'orchestrator', 'state', '<repo>.md')
    return (f' Questions you asked the person and agent findings are saved automatically (next to the state file, '
            f'in {sp[:-3]}.pending.md, full agent reports in {sp[:-3]}/findings/); the state file is {sp}.')


def message(pct, moved, cwd=None):
    now = pct >= 80
    text = (f'{"Rotation now" if now else "Rotation"} (Sttark orchestrator): context {pct}% used'
            f'{", and the session moved to a new topic" if moved else ""}. '
            'At the next clean stopping point (no running agents, no validator verdict without a day log entry), '
            "write this repo's state file and the Open snapshot (`claude-daylog open --repo <repo> --item ...`), "
            'then tell the person to run /clear. After /clear the state and Open items are restored.')
    text += saved_note(cwd)
    if now:
        text += ' Do it at the first clean stopping point; do not start new work first.'
    return text


def main():
    data = json.load(sys.stdin)
    try:
        if json.load(open(STATE)).get('orchestrator') is not True:
            return
    except (OSError, ValueError):
        return
    sid = data.get('session_id') or ''
    if not sid:
        return
    title = (data.get('session_title') or '').strip()
    try:
        u = usage(data.get('transcript_path') or '')
    except FileNotFoundError:
        u = None   # first prompt of a session: no transcript yet
    pct = 0
    if u:
        pct = int(u[0] * 100 / window(u[0], u[1], chosen_model(data), data['cwd'] if isinstance(data.get('cwd'), str) else ''))
    step = pct // 10 * 10 if pct >= 60 else 0
    fire = False
    moved = False
    with state() as s:
        r = s.setdefault('rotation', {})
        for k in [k for k, v in r.items() if time.time() - (v or {}).get('at', 0) > KEEP]:
            del r[k]
        x = r.setdefault(sid, {})
        old = x.get('name', '')
        if old and title and title != old and title in (s.get('auto_names') or {}).values():
            moved = True
        if title:
            x['name'] = title
        said = x.get('said', 0)
        if step > said:
            fire = True
        x['said'] = step if step < said or fire else said   # context shrank (compaction): count again from there
        fire = fire or moved
        x['at'] = time.time()
    if fire:
        log(f'rotate {sid[:8]} context {pct}%{", renamed" if moved else ""}: told the agent')
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit',
                                                 'additionalContext': message(pct, moved, data.get('cwd'))}}))


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        log(f'rotate error: {e!r}')
