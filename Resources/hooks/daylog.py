#!/usr/bin/python3
"""The orchestrator's day log and state file: a command (the app links it as `claude-daylog` in ~/.local/bin
while the Orchestrator switch is on) and Claude Code hooks (`daylog.py --hook`, added by install-hooks.py
only while the switch is on). No model calls. Python 3.9, no third-party imports.

KIT is STTARK_KIT_DIR or ~/Library/Application Support/SttarkClaudeKit.

Day log: KIT/daylog/YYYY-MM-DD.md, one file per local day (it ends at local midnight). Format:

    # Day log 2026-11-09
    asana-synced: no

    ## <repo>
    ### Done
    - 14:32 | Fix label count rounding | bug | PASS | evidence: 48 tests, page-check ok | pr: <url> | asana: none
    ### Kicked back
    - 13:10 | Bin search filter | feature | FAIL | gap: empty query returns all bins | retry: yes
    ### Decisions
    - 14:05 | Label counts round down | why: printer feeds whole labels only | by: you
    ### Dropped
    - 11:40 | Dark mode toggle | why: not needed now | by: you
    ### Open
    - Bulk edit for bins | feature | state: grilling round 2

    ## General  (only when it has a line)

One section per repo (the basename of `git rev-parse --show-toplevel` of the working folder, or the main repo's folder name in a worktree; `General` outside
a repo; General is written last). Subsections come in the order above and exist only when they have a line. A
new day's file starts with the Open items of the most recent earlier file, per repo (missing days are skipped).
Every write takes a lock (`<file>.lock`), because two sessions can write the same day.

Commands (exit 0 with one line; errors go to stderr with exit 1; --repo defaults to the working folder's repo):
  claude-daylog add --repo R --kind done|kicked|decision|dropped --text "<fields after the time>"
  claude-daylog open --repo R --item "<item | kind | state: ...>" [--item ...]    (replaces that repo's Open list)
  claude-daylog path [--create]                    today's file (--create makes it, with carried-forward Open items)
  claude-daylog show [--repo R] [--open]           the file, one repo's section, or only that repo's Open items
                                                   (--open without --repo uses the working folder's repo)
  claude-daylog synced YYYY-MM-DD [--repo R ...]   marks the Done work of those repos (none named: every repo with Done
                                                   entries) as in Asana, for that day only (the day's file must exist).
                                                   The line says `yes` (all repos), `no`, or the synced repos.
                                                   A later `add --kind done` in a repo takes only that repo out. OnShape days
                                                   are tracked by the tracker's own run record, not by this flag.
  claude-daylog state-path --repo R                KIT/orchestrator/state/<repo>.md

State file (one per repo, KIT/orchestrator/state/<repo>.md): the orchestrator overwrites it, never appends, with
its Write tool at checkpoints. Template:

    # Orchestrator state: <repo>
    updated: <YYYY-MM-DD HH:MM>
    branch: <branch>
    worktrees: <path (branch), ...  or none>
    running agents: <agent | item | started HH:MM, ...  or none>
    next command: <the next thing to run or start>
    current item: <item | kind | state>

Hooks (`daylog.py --hook`, event from the input; each does nothing while the switch is off):
- SubagentStop (matcher validator): reads the validator's report (last_assistant_message and the
  SubagentHandback message in its transcript) and parses its LAST line
  `VERDICT: PASS|FAIL | <item> | <evidence or gap>`. It adds {item, verdict, evidence, repo, at} to state.json
  daylog_pending[<session>], under the shared lock. No verdict line: logged, nothing else.
- Stop: for this session's pending items, looks in today's file under that repo's Done (PASS) or Kicked back
  (FAIL) for a line whose item field (the first field after the time) matches, ignoring case and spaces. Found:
  dropped from pending. Missing: blocks the turn and gives the claude-daylog command to run. An item blocks at
  most 2 times (stop_hook_active still checks and counts); after that it is logged and dropped. Any error: allow.
  The open items (open-items.py, README item 44) add their own reason to the same block: the last reply asks a
  question that names no open Q ID, or it neither ends with the OPEN.md link nor sent OPEN.md as a file card this turn; never when stop_hook_active is set.
- SessionStart (matcher startup|clear|compact|resume, one entry): the same restore at every start, for the
  session's repo: the state file, today's Open items, the open items of OPEN.md (questions with background and Rec,
  actions for the person, work in progress) and the latest findings (README items 41 and 44). It is capped: the
  state file at STATE_CAP characters, the Open items
  at OPEN_CAP, and the whole text at TOTAL_CAP; what is cut says which file holds the rest. Two hook entries
  that run for one start (the same session, source and text within SEEN_SECS seconds) give the text once.
  With nothing to restore it says nothing. A missing or broken file leaves out only its own part.
- Clean-up (from the SessionStart and Stop hooks, at most once a day, kept as `daylog_cleanup_day` in the kit's
  state.json): moves to the Trash (a move into ~/.Trash with a name that is not taken, Python only, no Finder;
  STTARK_TRASH_DIR names another folder, for tests) the day log files and KIT/orchestrator/state/<repo>/findings/*.md
  files that are more than `daylog_keep_days` days old (state.json, a whole number, default 30). Never the
  current day. When Asana sync is in use (`asana_sync_used` in state.json, saved by `claude-daylog synced` and by
  the clean-up when it sees any day log marked synced, so the sign outlives the synced logs), never a day log with
  Done work that is not marked synced for every repo with Done entries; a day log with no Done entries has nothing
  for Asana and goes. The newest earlier day log is first carried into
  today's file when it holds Open items and today's file does not exist yet. It also trims every
  <repo>.pending.md: all open entries stay, and the last KEEP_ANSWERED answered ones (older go to the archive).

Logged to ~/Library/Logs/sttark-claude-kit.log, with lines starting `daylog`. STTARK_KIT_DIR, STTARK_KIT_LOG and
STTARK_TRASH_DIR point it at a test folder, a test log and a test Trash; STTARK_DAYLOG_DATE (YYYY-MM-DD) sets
today's date (tests use it).
"""
import argparse, datetime, errno, fcntl, hashlib, importlib.util, json, os, re, shlex, shutil, subprocess, sys, time
from contextlib import contextmanager

DIR = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
STATE = os.path.join(DIR, 'state.json')
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')
DAYLOG = os.path.join(DIR, 'daylog')
STATE_FILES = os.path.join(DIR, 'orchestrator', 'state')

# ---- The rules. Change them here. ----
KINDS = {'done': 'Done', 'kicked': 'Kicked back', 'decision': 'Decisions', 'dropped': 'Dropped'}
SUBS = ['Done', 'Kicked back', 'Decisions', 'Dropped', 'Open']   # the order in the file
GENERAL = 'General'
MAX_BLOCKS = 2        # times the Stop hook blocks for one item
KEEP = 172800         # seconds a pending item is kept
KEEP_DAYS = 30        # days a day log and a findings report are kept, when state.json has no daylog_keep_days
SYNC_FLAG = 'asana_sync_used'   # in state.json: Asana sync was used (set by `synced`, and by the clean-up that sees a synced day log)
STATE_CAP = 1500      # characters of the state file in the restore
OPEN_CAP = 1000       # characters of today's Open items in the restore
TOTAL_CAP = 6000      # characters of the whole restore
SEEN_SECS = 10        # two hook entries for one start give the restore once, within this many seconds
VERDICT_RE = re.compile(r'^VERDICT:\s*(PASS|FAIL)\s*\|\s*(.*?)\s*(?:\|\s*(.*?))?\s*$')
DAY_FILE_RE = re.compile(r'^\d{4}-\d\d-\d\d\.md$')


def log(line):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'daylog ' + line + '\n')
    except OSError:
        pass


class Fail(Exception):
    pass


# ---- repo and paths ----

def repo_of(cwd=None):
    try:
        r = subprocess.run(['git', '-C', cwd or os.getcwd(), 'rev-parse', '--show-toplevel'],
                           capture_output=True, text=True, timeout=3)
        top = r.stdout.strip()
        if r.returncode == 0 and top:
            # a worktree uses the main repo's name: its common git folder is <main>/.git
            c = subprocess.run(['git', '-C', cwd or os.getcwd(), 'rev-parse', '--git-common-dir'],
                               capture_output=True, text=True, timeout=3)
            common = os.path.realpath(os.path.join(cwd or os.getcwd(), c.stdout.strip())) if c.returncode == 0 and c.stdout.strip() else ''
            if os.path.basename(common) == '.git':
                return os.path.basename(os.path.dirname(common))
            return os.path.basename(top)
    except Exception:
        pass
    return GENERAL


def today():
    return os.environ.get('STTARK_DAYLOG_DATE') or time.strftime('%Y-%m-%d')


def day_path(day=None):
    return os.path.join(DAYLOG, (day or today()) + '.md')


def state_path(repo):
    safe = re.sub(r'[/\\:\x00]', '_', repo).strip('.') or GENERAL
    return os.path.join(STATE_FILES, safe + '.md')


# ---- the file ----

def parse(text):
    """(asana-synced value, {repo: {subsection: [line text]}}) from a day log file."""
    asana, repos, repo, sub = 'no', {}, None, None
    for ln in text.splitlines():
        if ln.startswith('asana-synced:'):
            asana = ln.split(':', 1)[1].strip() or 'no'
        elif ln.startswith('## '):
            repo, sub = ln[3:].strip(), None
            repos.setdefault(repo, {})
        elif ln.startswith('### ') and repo is not None:
            sub = ln[4:].strip()
        elif ln.startswith('- ') and repo is not None and sub:
            repos[repo].setdefault(sub, []).append(ln[2:])
    return asana, repos


def render(day, asana, repos):
    names = sorted((r for r in repos if any(repos[r].get(s) for s in SUBS)), key=lambda r: (r == GENERAL, ))
    out = ['# Day log ' + day, 'asana-synced: ' + asana]
    for r in names:
        out.append('')
        out.append('## ' + r)
        for s in SUBS:
            if repos[r].get(s):
                out.append('### ' + s)
                out += ['- ' + x for x in repos[r][s]]
    return '\n'.join(out) + '\n'


def done_repos(repos):
    return {r for r in repos if repos[r].get('Done')}


def synced_set(asana, repos):
    """The repos whose Done work is in Asana. `yes` (the old format) means every repo with Done entries."""
    if asana == 'yes':
        return done_repos(repos)
    if asana in ('', 'no'):
        return set()
    return {x.strip() for x in asana.split(',') if x.strip()}


def synced_text(synced, repos):
    """`no`, `yes` (every repo with Done entries is synced) or the synced repos, comma separated."""
    synced = synced & done_repos(repos)
    if not synced:
        return 'no'
    return 'yes' if synced == done_repos(repos) else ', '.join(sorted(synced))


def earlier_open(day):
    """{repo: Open lines} of the most recent day log before `day`."""
    try:
        files = sorted(f for f in os.listdir(DAYLOG) if DAY_FILE_RE.match(f) and f[:-3] < day)
    except OSError:
        return {}
    if not files:
        return {}
    try:
        _, repos = parse(open(os.path.join(DAYLOG, files[-1])).read())
    except OSError:
        return {}
    return {r: {'Open': list(s['Open'])} for r, s in repos.items() if s.get('Open')}


def load(day=None):
    """(asana, repos) for a day: the file, or a new day with the earlier Open items carried forward."""
    day = day or today()
    try:
        return parse(open(day_path(day)).read())
    except OSError:
        return 'no', earlier_open(day)


@contextmanager
def locked_day(day=None):
    """The day's (asana, repos) under the file lock; written back on exit."""
    day = day or today()
    os.makedirs(DAYLOG, exist_ok=True)
    path = day_path(day)
    with open(path + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        model = list(load(day))
        yield model
        tmp = '%s.tmp%d' % (path, os.getpid())
        with open(tmp, 'w') as f:
            f.write(render(day, model[0], model[1]))
        os.replace(tmp, path)


def one_line(s):
    return ' '.join(str(s).split())


def item_field(line):
    """The item of a Done or Kicked back line: the first field after the time."""
    parts = [p.strip() for p in line.split('|')]
    return parts[1] if len(parts) > 1 else ''


# ---- commands ----

def cmd_add(a):
    text = one_line(a.text)
    if not text:
        raise Fail('--text is empty')
    repo = a.repo or repo_of()
    with locked_day() as (m):
        was = synced_set(m[0], m[1])
        m[1].setdefault(repo, {}).setdefault(KINDS[a.kind], []).append('%s | %s' % (time.strftime('%H:%M'), text))
        if a.kind == 'done':
            was.discard(repo)   # new work after a sync: that repo is not synced any more, the others stay
        m[0] = synced_text(was, m[1])
    log('add %s %s: %s' % (repo, a.kind, text[:80]))
    print('Added to %s, %s: %s' % (repo, KINDS[a.kind], day_path()))


def cmd_open(a):
    repo = a.repo or repo_of()
    items = [one_line(i) for i in a.item or [] if one_line(i)]
    with locked_day() as m:
        m[1].setdefault(repo, {})['Open'] = items
    log('open %s: %d items' % (repo, len(items)))
    print('Open list for %s replaced, %d items: %s' % (repo, len(items), day_path()))


def cmd_path(a):
    if a.create:
        with locked_day():
            pass
    print(day_path())


def section(day, repos, repo, only_open):
    if only_open:
        return ''.join('- %s\n' % x for x in repos.get(repo, {}).get('Open', []))
    if repo is None:
        return render(day, 'no', repos)
    one = {repo: repos.get(repo, {})}
    return render(day, 'no', one).split('\n', 2)[2].lstrip('\n')


def cmd_show(a):
    day = today()
    asana, repos = load(day)
    if a.open:
        out = section(day, repos, a.repo or repo_of(), True)
        print(out.rstrip('\n') or 'No open items.')
    elif a.repo:
        out = section(day, repos, a.repo, False)
        print(out.rstrip('\n') or 'Nothing logged for %s today.' % a.repo)
    else:
        print(render(day, asana, repos).rstrip('\n'))


def cmd_synced(a):
    try:
        datetime.datetime.strptime(a.day, '%Y-%m-%d')
    except ValueError:
        raise Fail('the day must look like YYYY-MM-DD')
    if not os.path.exists(day_path(a.day)):
        raise Fail('no day log for %s' % a.day)
    with locked_day(a.day) as m:
        have = done_repos(m[1])
        for r in (a.repo or []):
            if ',' in r or r.strip().lower() in ('yes', 'no'):
                raise Fail('the repo name %r cannot be used with synced (no comma, not yes or no)' % r)
        pick = set(a.repo) if a.repo else have
        bad = sorted(pick - have)
        if bad or not pick:
            raise Fail('no Done entries on %s for: %s' % (a.day, ', '.join(bad) or 'any repo'))
        m[0] = synced_text(synced_set(m[0], m[1]) | pick, m[1])
    mark_sync_used()
    log('synced %s %s' % (a.day, ', '.join(sorted(pick)) or 'no repos'))
    print('Marked %s as synced to Asana (%s): %s' % (a.day, ', '.join(sorted(pick)) or 'no repos with Done entries', day_path(a.day)))


def mark_sync_used():
    """Saves `asana_sync_used: true` in the kit state file, so the clean-up keeps guarding unsynced days after the
    synced day logs are gone. A state file that cannot be read is left as it is (and logged)."""
    try:
        try:
            ok = isinstance(json.load(open(STATE)), dict)
        except FileNotFoundError:
            ok = True
        except (OSError, ValueError):
            ok = False
        if not ok:
            return log('error sync flag: the kit state file cannot be read, not saved')
        with kit_state() as st:
            st[SYNC_FLAG] = True
    except OSError as e:
        log('error sync flag: %s' % e)


def cmd_state_path(a):
    os.makedirs(STATE_FILES, exist_ok=True)
    print(state_path(a.repo or repo_of()))


class Parser(argparse.ArgumentParser):
    def error(self, message):
        sys.stderr.write('claude-daylog: %s\n' % message)
        sys.exit(1)


def cli(argv):
    p = Parser(prog='claude-daylog', description="The orchestrator's day log.")
    sub = p.add_subparsers(dest='cmd')
    sub.required = True
    s = sub.add_parser('add')
    s.add_argument('--repo')
    s.add_argument('--kind', required=True, choices=sorted(KINDS))
    s.add_argument('--text', required=True)
    s.set_defaults(fn=cmd_add)
    s = sub.add_parser('open')
    s.add_argument('--repo')
    s.add_argument('--item', action='append')
    s.set_defaults(fn=cmd_open)
    s = sub.add_parser('path')
    s.add_argument('--create', action='store_true')
    s.set_defaults(fn=cmd_path)
    s = sub.add_parser('show')
    s.add_argument('--repo')
    s.add_argument('--open', action='store_true')
    s.set_defaults(fn=cmd_show)
    s = sub.add_parser('synced')
    s.add_argument('day')
    s.add_argument('--repo', action='append')
    s.set_defaults(fn=cmd_synced)
    s = sub.add_parser('state-path')
    s.add_argument('--repo')
    s.set_defaults(fn=cmd_state_path)
    a = p.parse_args(argv)
    try:
        a.fn(a)
    except Fail as e:
        sys.stderr.write('claude-daylog: %s\n' % e)
        return 1
    except OSError as e:
        sys.stderr.write('claude-daylog: %s\n' % e)
        return 1
    return 0


# ---- hooks ----

@contextmanager
def kit_state():
    """The app's shared state file, under the same lock the app and the other hooks use."""
    os.makedirs(DIR, exist_ok=True)
    with open(STATE + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            s = json.load(open(STATE))
        except (OSError, ValueError):
            s = {}
        if not isinstance(s, dict):
            s = {}
        yield s
        tmp = STATE + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(s, f, indent=1)
        os.replace(tmp, STATE)


def switch_on():
    try:
        return json.load(open(STATE)).get('orchestrator') is True
    except (OSError, ValueError, AttributeError):
        return False


def report_texts(data):
    """The report candidates, best first: a SubagentHandback message (latest first), last_assistant_message,
    the last assistant text of the transcript."""
    handbacks, last_text = [], ''
    tp = data.get('agent_transcript_path')
    if tp:
        try:
            for line in open(os.path.expanduser(tp)):
                try:
                    msg = json.loads(line).get('message') or {}
                except ValueError:
                    continue
                content = msg.get('content')
                if msg.get('role') != 'assistant' or not isinstance(content, list):
                    continue
                for b in content:
                    if not isinstance(b, dict):
                        continue
                    if b.get('type') == 'tool_use' and b.get('name') == 'SubagentHandback' \
                            and (b.get('input') or {}).get('message'):
                        handbacks.append(str((b['input'])['message']))
                    elif b.get('type') == 'text' and b.get('text'):
                        last_text = b['text']
        except OSError:
            pass
    out = handbacks[::-1]
    if isinstance(data.get('last_assistant_message'), str):
        out.append(data['last_assistant_message'])
    if last_text:
        out.append(last_text)
    return out


def parse_verdict(texts):
    """(verdict, item, evidence) from the last non-empty line of the first report that ends in one, or None."""
    for t in texts:
        lines = [l.strip().strip('`*').strip() for l in t.splitlines() if l.strip()]
        m = VERDICT_RE.match(lines[-1]) if lines else None
        if m and m.group(2):
            return m.group(1), one_line(m.group(2)), one_line(m.group(3) or '')
    return None


def on_subagent_stop(data):
    if not data.get('agent_type'):
        return   # internal agents (prompt suggestions, /btw) have no type
    texts = report_texts(data)
    v = parse_verdict(texts) if data.get('agent_type') == 'validator' else None
    try:
        report = next((t for t in texts if t.strip()), '')
        if report:
            save_finding(data, report, v)
    except Exception as e:
        log('error capture finding %s: %s' % (type(e).__name__, str(e)[:160]))
    if data.get('agent_type') != 'validator':
        return
    sid = data.get('session_id', '')
    if not v:
        return log('verdict %s: no VERDICT line in the validator report, nothing recorded' % sid[:8])
    verdict, item, evidence = v
    repo = repo_of(data.get('cwd'))
    now = time.time()
    with kit_state() as s:
        pend = {k: [e for e in v2 if isinstance(e, dict) and now - e.get('at', 0) < KEEP]
                for k, v2 in (s.get('daylog_pending') or {}).items() if isinstance(v2, list)}
        mine = [e for e in pend.get(sid, []) if not (e.get('item', '').strip().lower() == item.lower()
                                                     and e.get('repo') == repo)]
        mine.append({'item': item, 'verdict': verdict, 'evidence': evidence, 'repo': repo, 'at': now})
        pend[sid] = mine
        s['daylog_pending'] = {k: v2 for k, v2 in pend.items() if v2}
    log('verdict %s: %s %s (%s)' % (sid[:8], verdict, item[:60], repo))


def written(entry):
    """True when today's file has the entry's item under its repo's Done (PASS) or Kicked back (FAIL)."""
    _, repos = load()
    lines = (repos.get(entry.get('repo'), {}).get('Done' if entry.get('verdict') == 'PASS' else 'Kicked back')) or []
    want = str(entry.get('item', '')).strip().lower()
    return any(item_field(l).lower() == want for l in lines)


def command_for(e):
    item, ev = e['item'], (e.get('evidence') or '...')[:200]
    pass_ = e['verdict'] == 'PASS'
    label = 'evidence' if pass_ else 'gap'
    if not ev.lower().startswith(label + ':'):
        ev = '%s: %s' % (label, ev)
    text = '%s | task | %s | %s' % (item, 'PASS' if pass_ else 'FAIL', ev)
    return 'Write the day log entry for %s: claude-daylog add --repo %s --kind %s --text %s' % (
        item, shlex.quote(e['repo']), 'done' if pass_ else 'kicked', shlex.quote(text))


def on_stop(data):
    """The reasons to block this Stop for the day log, as one text ('' for none); hook() prints the block."""
    sid = data.get('session_id', '')
    reasons = []
    with kit_state() as s:
        pend = s.get('daylog_pending') or {}
        if not isinstance(pend.get(sid), list) or not pend[sid]:
            return ''
        keep = []
        for e in pend[sid]:
            if written(e):
                log('stop %s: %s is in the day log' % (sid[:8], e.get('item', '')[:60]))
            elif e.get('blocks', 0) >= MAX_BLOCKS:
                log('stop %s: gave up on %s after %d blocks' % (sid[:8], e.get('item', '')[:60], MAX_BLOCKS))
            else:
                e['blocks'] = e.get('blocks', 0) + 1
                keep.append(e)
                reasons.append(command_for(e))
        if keep:
            pend[sid] = keep
        else:
            pend.pop(sid, None)
        if pend:
            s['daylog_pending'] = pend
        else:
            s.pop('daylog_pending', None)
    if reasons:
        log('block %s: %d items' % (sid[:8], len(reasons)))
    return '\n'.join(reasons)


def cut_lines(text, cap, tail):
    """The text, or when it is longer than cap its first lines and then `tail` (which says where the rest is)."""
    if len(text) <= cap:
        return text
    room = max(0, cap - len(tail) - 1)
    out, used = [], 0
    for ln in text.splitlines():
        if used + len(ln) + 1 > room:
            break
        out.append(ln)
        used += len(ln) + 1
    return '\n'.join(out or [text[:room].rstrip()]) + '\n' + tail


def restored_state(repo):
    """The repo's state file, at most STATE_CAP characters ('' when there is none)."""
    path = state_path(repo)
    try:
        text = open(path, encoding='utf-8', errors='replace').read().replace('\x00', '').strip()
    except OSError:
        return ''
    if not text:
        return ''
    return 'State file (%s):\n%s' % (path, cut_lines(text, STATE_CAP, '(cut here; the rest is in %s)' % path))


def restored_open(repo):
    """Today's Open items of the repo, at most OPEN_CAP characters ('' when there are none)."""
    opens = load()[1].get(repo, {}).get('Open', [])
    if not opens:
        return ''
    head = "Today's open items (%s):" % repo

    def more(n):
        return '(%d more open items: claude-daylog show --open --repo %s, or %s)' % (n, shlex.quote(repo), day_path())

    room = OPEN_CAP - len(head) - len(more(len(opens))) - 2
    out, used = [], 0
    for i, x in enumerate(opens):
        line = '- ' + (x if len(x) <= 400 else x[:400].rstrip() + ' ...')
        if used + len(line) + 1 > room:
            out.append(more(len(opens) - i))
            break
        out.append(line)
        used += len(line) + 1
    return head + '\n' + '\n'.join(out)


def part(what, fn, *args):
    """One part of the restore; a missing or broken file leaves out this part only."""
    try:
        return fn(*args)
    except Exception as e:
        log('error restore %s: %s %s' % (what, type(e).__name__, str(e)[:160]))
        return ''


SEEN = os.path.join(DIR, 'orchestrator', 'restore-seen.json')


def already_given(sid, source, text):
    """True when this session just got the same restore for the same source (two hook entries ran for one start).
    Records the restore when not. Without a session id two starts cannot be told apart: False."""
    if not sid:
        return False
    key = hashlib.sha1(('%s|%s|%s' % (sid, source, text)).encode('utf-8', 'replace')).hexdigest()
    now = time.time()
    try:
        os.makedirs(os.path.dirname(SEEN), exist_ok=True)
        with open(SEEN + '.lock', 'w') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                seen = json.load(open(SEEN))
            except (OSError, ValueError):
                seen = {}
            seen = {k: t for k, t in seen.items() if isinstance(t, (int, float)) and now - t < SEEN_SECS} \
                if isinstance(seen, dict) else {}
            if key in seen:
                return True
            seen[key] = now
            tmp = '%s.tmp%d' % (SEEN, os.getpid())
            with open(tmp, 'w') as f:
                json.dump(seen, f)
            os.replace(tmp, SEEN)
    except Exception:
        pass
    return False


def on_session_start(data):
    """Every start (startup, clear, compact, resume): the repo's state file, today's Open items, the open items of
    OPEN.md and the latest findings, at most TOTAL_CAP characters in all."""
    repo = repo_of(data.get('cwd'))
    source = data.get('source') or 'start'
    state = part('state file', restored_state, repo)
    opens = part('open items', restored_open, repo)
    lead = 'Restored at session start (%s) (Sttark orchestrator):\n' % source
    room = TOTAL_CAP - len(lead) - 6 - len(state) - len(opens)   # what the OPEN.md items and findings may use
    block = part('open questions and findings', restore_block, data.get('cwd'), repo, max(0, min(INJECT_CAP, room)))
    parts = [x for x in (block, state, opens) if x]
    if not parts:
        return log('restore %s: nothing to restore' % repo)
    text = (lead + '\n\n'.join(parts))[:TOTAL_CAP]
    if already_given(data.get('session_id'), source, text):
        return log('restore %s: the same text was just given for this start, not repeated' % repo)
    print(json.dumps({'hookSpecificOutput': {'hookEventName': 'SessionStart', 'additionalContext': text}}))
    log('restore %s (%s): state %s, open items %s, OPEN.md items and findings %s, %d characters' % (
        repo, source, 'yes' if state else 'no', 'yes' if opens else 'no', 'yes' if block else 'no', len(text)))


# ---- capture: findings saved by hooks, restored at every start ----
# Kept in KIT/orchestrator/state/<repo>.pending.md (next to the state file, which the orchestrator overwrites
# with its Write tool and so would wipe a section kept inside it). Older entries go to <repo>.archive.md.
# Questions are not kept here any more: they are open items (open-items.py, README item 44). The Pending part of an
# old file is trimmed as before and no longer restored.
PENDING, FINDINGS = 'Pending with Cole', 'Findings'
SECTIONS = (PENDING, FINDINGS)
KEEP_ENTRIES = 20     # Findings entries kept; older ones move to the archive file
KEEP_ANSWERED = 50    # answered Pending entries kept (all open ones stay); older ones move to the archive file
INJECT_CAP = 4000     # characters of the OPEN.md items and findings at SessionStart, when the state file and Open items leave room
EXCERPT_LINES = 15
NEED_RE = re.compile(r'what i need from you', re.I)
NOTHING_RE = re.compile(r'^(nothing|none|no action|n/a)\b', re.I)
KEEP_FINDINGS = 50    # files kept in findings/
KEEP_ARCHIVE = 500    # entries kept in the archive file
# A prompt that contains one of these did not come from the person typing (or is a slash command): it resolves nothing.
NOT_TYPED = ['<task-notification>', '<agent-message', 'Another Claude session sent a message', '[SYSTEM NOTIFICATION',
             '<side-sessions-event>', '<ci-monitor-event>', '<scheduled-task', '<command-name>']


def typed(prompt):
    """True when the prompt is something the person typed: not empty, not a slash command, no machine marker."""
    t = str(prompt or '').strip()
    return bool(t) and not t.startswith('/') and not any(m in t for m in NOT_TYPED)


def pending_path(repo):
    return state_path(repo)[:-3] + '.pending.md'


def archive_path(repo):
    return state_path(repo)[:-3] + '.archive.md'


def stamp():
    return '%s %s' % (today(), time.strftime('%H:%M'))


def read_sections(path):
    secs, sec = {s: [] for s in SECTIONS}, None
    try:
        text = open(path, encoding='utf-8', errors='replace').read()
    except OSError:
        return secs
    for ln in text.splitlines():
        if ln.startswith('## ') and ln[3:].strip() in secs:
            sec = ln[3:].strip()
        elif sec and ln.startswith('- ['):
            secs[sec].append(ln)
        elif sec and secs[sec] and ln.startswith('  '):
            secs[sec][-1] += '\n' + ln
    return secs


def trim_archive(path, new):
    """Append entries to the archive file and keep the newest KEEP_ARCHIVE."""
    try:
        text = open(path).read()
    except OSError:
        text = ''
    blocks, cur = [], None
    for ln in (text + ('\n'.join(new) + '\n')).splitlines():
        if re.match(r'^\((%s)\)$' % '|'.join(map(re.escape, SECTIONS)), ln):
            cur = [ln]
            blocks.append(cur)
        elif cur is not None:
            cur.append(ln)
    with open(path, 'w') as f:
        f.write(''.join('\n'.join(b) + '\n' for b in blocks[-KEEP_ARCHIVE:]))


def too_long(secs):
    return sum(1 for e in secs[PENDING] if not is_open(e)) > KEEP_ANSWERED or len(secs[FINDINGS]) > KEEP_ENTRIES


def trim_sections(secs):
    """Keeps every open Pending entry and the last KEEP_ANSWERED answered ones, and the last KEEP_ENTRIES Findings.
    Returns the removed entries, as archive text."""
    old = []
    answered = [i for i, e in enumerate(secs[PENDING]) if not is_open(e)]
    drop = set(answered[:-KEEP_ANSWERED]) if len(answered) > KEEP_ANSWERED else set()
    if drop:
        old += ['(%s)\n%s' % (PENDING, e) for i, e in enumerate(secs[PENDING]) if i in drop]
        secs[PENDING] = [e for i, e in enumerate(secs[PENDING]) if i not in drop]
    if len(secs[FINDINGS]) > KEEP_ENTRIES:
        old += ['(%s)\n%s' % (FINDINGS, e) for e in secs[FINDINGS][:-KEEP_ENTRIES]]
        secs[FINDINGS] = secs[FINDINGS][-KEEP_ENTRIES:]
    return old


@contextmanager
def locked_pending(repo):
    """The repo's sections ({section: [entry text]}) under a lock; trimmed and written back on exit."""
    path = pending_path(repo)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        secs = read_sections(path)
        yield secs
        old = trim_sections(secs)
        if old:
            trim_archive(archive_path(repo), old)
        out = ['# Pending with Cole and findings: ' + repo]
        for k in SECTIONS:
            out += ['', '## ' + k] + secs[k]
        tmp = '%s.tmp%d' % (path, os.getpid())
        with open(tmp, 'w') as f:
            f.write('\n'.join(out) + '\n')
        os.replace(tmp, path)


def entry(head, *body):
    """One entry: a head line, then indented lines (any line of `body` may hold several lines)."""
    lines = []
    for b in body:
        lines += str(b).splitlines() or ['']
    return '- [%s] %s' % (stamp(), head) + ''.join('\n  ' + l for l in lines)


def is_open(e):
    return 'status: unanswered' in e.split('\n', 1)[0]


def string_answers(resp, qtexts):
    """{question: answer} from text like `The user answered: "Q1"="A1", "Q2"="A2". Read the answers ...`. Each known
    question is found as `"<question>"="`; its answer runs to the start of the next question's `", "<q>"="`, or for the
    last one to the final `". ` (or the closing `"` / `".` at the end), so commas and quotes in an answer stay."""
    marks = []
    for q in qtexts:
        i = resp.find('"%s"="' % q)
        if q and i >= 0:
            marks.append((i, q, i + len(q) + 4))
    marks.sort()
    out = {}
    for n, (i, q, start) in enumerate(marks):
        if n + 1 < len(marks):
            end = marks[n + 1][0]
            a = resp[start:end].rstrip()
            a = re.sub(r'",?\s*$', '', a) if a.endswith(('",', '"')) else a
        else:
            rest = resp[start:]
            j = rest.rfind('". ')
            if j < 0:
                j = rest.rfind('"', 0, len(rest) - (1 if rest.endswith('.') else 0)) if rest.rstrip().endswith(('"', '".')) else len(rest)
            a = rest[:j] if j >= 0 else rest
        a = a.strip()
        if a:
            out[q] = a
    return out


def answers_of(resp, questions):
    """{question: answer} from an AskUserQuestion tool_response. The shape is not documented: a dict with
    `answers` ({question: answer}) is read first, then text with "question"="answer" pairs."""
    out = {}
    if isinstance(resp, dict):
        a = resp.get('answers')
        if isinstance(a, dict):
            out = {str(k): (', '.join(map(str, v)) if isinstance(v, list) else str(v)) for k, v in a.items() if v not in ('', None, [])}
        elif isinstance(a, list):
            for i, v in enumerate(a):
                if v not in ('', None) and i < len(questions):
                    out[questions[i].get('question', '')] = str(v)
    elif isinstance(resp, str):
        out = string_answers(resp, [str(q.get('question', '')) for q in questions])
    return out


def open_items():
    """open-items.py (the claude-open command), loaded when a hook needs it."""
    spec = importlib.util.spec_from_file_location('open_items', os.path.join(os.path.dirname(os.path.realpath(__file__)), 'open-items.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def on_ask(data):
    """AskUserQuestion questions go into the open items as Q items; an answered one is closed at once (history)."""
    ti = data.get('tool_input')
    qs = [q for q in (ti.get('questions') if isinstance(ti, dict) else None) or [] if isinstance(q, dict)]
    if not qs:
        return
    # PostToolUseFailure (rejected, Esc) has no answer
    ans = {} if data.get('hook_event_name') == 'PostToolUseFailure' else answers_of(data.get('tool_response'), qs)
    made = open_items().hook_ask(data, qs, ans)
    log('capture %s: %d questions, %d answered' % (repo_of(data.get('cwd')), made, len(ans)))


def on_prompt(data):
    """A typed prompt with a line that starts with the ID of an open Q or A item closes it; the session gets one context
    line for each item closed."""
    prompt = data.get('prompt')
    if not typed(prompt) or not re.search(r'(?<![A-Za-z0-9_])[QAqa]\d', str(prompt)):
        return   # no machine message, and no ID in it: nothing to load, nothing to lock
    text = open_items().hook_prompt(data)
    if text:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': text}}))


def open_items_stop(data):
    """The reason to block this Stop for the open items ('' for none): main agent only, never when stop_hook_active."""
    if data.get('agent_id') or data.get('stop_hook_active'):
        return ''
    reply = last_assistant_text(data)
    if not reply.strip():
        return ''
    return open_items().hook_stop(data, reply, question_text(reply))


def safe_name(s):
    return re.sub(r'[^A-Za-z0-9._-]', '_', str(s)) or 'agent'


def excerpt(report, verdict):
    lines = [l.rstrip() for l in report.splitlines() if l.strip()]
    if verdict:
        items = [l for l in lines if re.match(r'\s*([-*]|\d+[.)])\s', l)]
        vl = [l for l in lines if l.strip().strip('`*').startswith('VERDICT:')]
        return (vl[-1:] + items)[:EXCERPT_LINES]
    return lines[:EXCERPT_LINES]


def save_finding(data, report, verdict):
    repo = repo_of(data.get('cwd'))
    agent = data.get('agent_type') or 'agent'
    item = verdict[1] if verdict else str(data.get('description') or '').strip() or \
        next((l.strip() for l in report.splitlines() if l.strip()), '')[:80]
    d = os.path.join(STATE_FILES, safe_name(repo if repo != GENERAL else GENERAL), 'findings')
    os.makedirs(d, exist_ok=True)
    base = '%s-%s' % (time.strftime('%Y%m%d-%H%M%S'), safe_name(agent))
    path, n = os.path.join(d, base + '.md'), 1
    while os.path.exists(path):
        n += 1
        path = os.path.join(d, '%s-%d.md' % (base, n))
    with open(path, 'w') as f:
        f.write('# %s | %s | %s\n\n%s\n' % (agent, item, stamp(), report))
    for old in sorted(os.listdir(d))[:-KEEP_FINDINGS]:
        try:
            os.remove(os.path.join(d, old))
        except OSError:
            pass
    with locked_pending(repo) as secs:
        secs[FINDINGS].append(entry('%s | item: %s | full report: %s' % (agent, one_line(item), path),
                                    *(excerpt(report, verdict) or ['(empty report)'])))
    log('capture %s: finding from %s saved to %s' % (repo, agent, path))


def question_text(msg):
    """The part of an assistant message that asks the person something, or ''. Ignored: fenced code, headings,
    table rows, blockquotes, inline-code-only lines, and a "What I need from you" that says nothing is needed."""
    lines, fence, keep = msg.rstrip().splitlines(), False, []
    for l in lines:
        st = l.strip()
        if st.startswith('```') or st.startswith('~~~'):
            fence = not fence
            continue
        if fence:
            continue
        keep.append(l)
    for i, l in enumerate(keep):
        if NEED_RE.search(l) and not l.strip().startswith(('|', '>')):
            rest = NEED_RE.split(l, 1)[1].strip(' :-*#\t')
            j = i + 1
            while not rest and j < len(keep):
                rest = keep[j].strip(' :-*#\t•')
                j += 1
            if NOTHING_RE.match(rest):
                continue
            return '\n'.join(keep[i:])[:1500]
    qs = []
    for l in keep:
        st = l.strip()
        if st.startswith(('#', '|', '>')) or re.fullmatch(r'`[^`]*`[*_.]*', st):
            continue
        if st.rstrip('*_`)"\'').endswith('?'):
            qs.append(st)
    return '\n'.join(qs)[:1500]


def user_text(msg):
    """The typed text of a transcript user message, or None for tool results and machine messages."""
    c = msg.get('content')
    if isinstance(c, list):
        c = '\n'.join(b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text')
    return c if isinstance(c, str) and typed(c) else None


def last_assistant_text(data):
    """The last assistant text of this turn: last_assistant_message, else the assistant text after the last typed
    user message in the transcript ('' when the turn has none)."""
    m = data.get('last_assistant_message')
    if isinstance(m, str) and m.strip():
        return m
    last = ''
    try:
        for line in open(os.path.expanduser(data.get('transcript_path'))):
            try:
                e = json.loads(line)
            except ValueError:
                continue
            msg = e.get('message') if isinstance(e, dict) else None
            if not isinstance(msg, dict) or e.get('isSidechain'):
                continue
            if msg.get('role') == 'user':
                if user_text(msg) is not None:
                    last = ''
                continue
            if msg.get('role') != 'assistant':
                continue
            c = msg.get('content')
            texts = [b.get('text', '') for b in c if isinstance(b, dict) and b.get('type') == 'text'] \
                if isinstance(c, list) else ([c] if isinstance(c, str) else [])
            if any(t.strip() for t in texts):
                last = '\n'.join(t for t in texts if t.strip())
    except (OSError, TypeError):
        pass
    return last


def restore_block(cwd, repo, cap=INJECT_CAP):
    """The open items of OPEN.md (questions with background and Rec, actions for the person, work in progress) and the
    last 5 findings pointers, capped at `cap` characters. The open items give way first: the findings keep the room they
    need, and the open items part says where the rest is when it is cut."""
    finds = [e.split('\n', 1)[0][:260] for e in read_sections(pending_path(repo))[FINDINGS][-5:]][::-1]
    tail = ['Latest findings (full reports are files):'] + finds if finds else []
    room = cap - (len('\n'.join(tail)) + 1 if tail else 0)
    try:
        items = open_items().hook_restore(cwd, max(0, room))
    except Exception as e:
        log('error restore open items %s: %s' % (type(e).__name__, str(e)[:160]))
        items = ''
    if not items and not finds:
        return ''
    return '\n'.join(([items] if items else []) + tail)[:cap]


# ---- clean-up: old day logs and findings go to the Trash, once a day ----

def keep_days(st):
    """daylog_keep_days from the kit state file: a whole number of days, 0 or more (also as text); else KEEP_DAYS."""
    v = st.get('daylog_keep_days')
    if isinstance(v, str) and v.strip().isdigit():
        v = int(v)
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else KEEP_DAYS


def trash_dir():
    return os.environ.get('STTARK_TRASH_DIR') or os.path.expanduser('~/.Trash')


def to_trash(path):
    """Moves a file into the Trash folder under a name that is not taken. Python only, never Finder."""
    d = trash_dir()
    os.makedirs(d, exist_ok=True)
    stem, ext = os.path.splitext(os.path.basename(path))
    dest, n = os.path.join(d, stem + ext), 1
    while os.path.lexists(dest):
        n += 1
        dest = os.path.join(d, '%s %s%s%s' % (stem, time.strftime('%H.%M.%S'), '' if n == 2 else '-%d' % (n - 1), ext))
    try:
        os.rename(path, dest)
    except OSError as e:
        if e.errno != errno.EXDEV:
            raise
        shutil.copy2(path, dest)   # another disk: copy, then remove the original
        try:
            os.unlink(path)
        except OSError:
            os.unlink(dest)
            raise


def days_old(day_text, today_text):
    a, b = (datetime.date(*map(int, t.split('-'))) for t in (today_text, day_text))
    return (a - b).days


def day_fully_synced(asana, repos):
    """Marked synced to Asana, with every repo that has Done entries in it."""
    return asana != 'no' and done_repos(repos) <= synced_set(asana, repos)


def sync_used_flag():
    try:
        return json.load(open(STATE)).get(SYNC_FLAG) is True
    except (OSError, ValueError, AttributeError):
        return False


def clean_day_logs(day, keep):
    """Day logs more than `keep` days old to the Trash. Never today's. When Asana sync is in use (the saved flag, or
    any day log marked synced, which also saves the flag before anything moves), only the ones that are fully synced,
    or have no Done entries in any repo (nothing for Asana). Returns how many."""
    try:
        names = sorted(f for f in os.listdir(DAYLOG) if DAY_FILE_RE.match(f))
    except OSError:
        return 0
    info = {}
    for f in names:
        path = os.path.join(DAYLOG, f)
        try:
            if not os.path.isfile(path):
                continue
            asana, repos = parse(open(path, encoding='utf-8', errors='replace').read())
            info[f] = (days_old(f[:-3], day), asana, repos)
        except (OSError, ValueError):
            continue   # unreadable, or not a date: left alone
    saved = sync_used_flag()
    seen_synced = any(a not in ('', 'no') for _, a, _ in info.values())
    if seen_synced and not saved:
        mark_sync_used()   # the sign must outlive the synced day logs, which this run moves
    sync_in_use = saved or seen_synced
    move = [f for f, (age, a, r) in sorted(info.items())
            if f != day + '.md' and age > keep
            and (not sync_in_use or not done_repos(r) or day_fully_synced(a, r))]
    earlier = [f for f in names if f[:-3] < day]
    if move and earlier and earlier[-1] in move and not os.path.exists(day_path(day)) \
            and info[earlier[-1]][2] and any(x.get('Open') for x in info[earlier[-1]][2].values()):
        try:
            with locked_day(day):   # today's file takes over the Open items before their day log goes
                pass
        except OSError as e:
            log('error cleanup: could not carry the Open items to %s, keeping %s: %s' % (day, earlier[-1], e))
            move.remove(earlier[-1])
    n = 0
    for f in move:
        try:
            to_trash(os.path.join(DAYLOG, f))
        except OSError as e:
            log('error cleanup: could not move %s to the Trash: %s' % (f, e))
            break
        n += 1
        try:
            os.remove(os.path.join(DAYLOG, f + '.lock'))   # the empty lock file of that day
        except OSError:
            pass
    return n


def finding_age(name, path, day):
    """Days since the report was made: the older of the date in its name (YYYYMMDD-HHMMSS-...) and its file date."""
    ages = []
    m = re.match(r'^(\d{4})(\d\d)(\d\d)-\d{6}', name)
    if m:
        try:
            ages.append(days_old('%s-%s-%s' % m.groups(), day))
        except ValueError:
            pass
    ages.append(days_old(datetime.date.fromtimestamp(os.stat(path).st_mtime).isoformat(), day))
    return max(ages)


def clean_findings(day, keep):
    """findings/*.md reports of every repo that are more than `keep` days old to the Trash. Returns how many."""
    n = 0
    try:
        repos = sorted(os.listdir(STATE_FILES))
    except OSError:
        return 0
    for r in repos:
        fd = os.path.join(STATE_FILES, r, 'findings')
        try:
            names = sorted(f for f in os.listdir(fd) if f.endswith('.md'))
        except OSError:
            continue
        for f in names:
            path = os.path.join(fd, f)
            try:
                if not os.path.isfile(path) or finding_age(f, path, day) <= keep:
                    continue
            except OSError:
                continue   # cannot be read: left alone
            try:
                to_trash(path)
            except OSError as e:
                log('error cleanup: could not move %s to the Trash: %s' % (path, e))
                return n
            n += 1
    return n


def trim_pending_files():
    """Every <repo>.pending.md that holds more than the limits: older answered entries go to the archive."""
    n = 0
    try:
        names = sorted(f for f in os.listdir(STATE_FILES) if f.endswith('.pending.md'))
    except OSError:
        return 0
    for f in names:
        try:
            if too_long(read_sections(os.path.join(STATE_FILES, f))):
                with locked_pending(f[:-len('.pending.md')]):
                    pass
                n += 1
        except Exception as e:
            log('error cleanup: could not trim %s: %s %s' % (f, type(e).__name__, str(e)[:120]))
    return n


def cleanup():
    """At most once a day: old day logs and findings to the Trash, and the pending files trimmed."""
    try:
        if json.load(open(STATE)).get('daylog_cleanup_day') == today():
            return   # done today: no lock, no write
    except (OSError, ValueError, AttributeError):
        return
    day = today()
    with kit_state() as st:
        if st.get('daylog_cleanup_day') == day:
            return
        st['daylog_cleanup_day'] = day
        keep = keep_days(st)
    counts = []
    for what, fn in (('day logs', lambda: clean_day_logs(day, keep)), ('findings reports', lambda: clean_findings(day, keep)),
                     ('pending files trimmed', trim_pending_files)):
        try:
            counts.append('%d %s' % (fn(), what))
        except Exception as e:
            log('error cleanup %s: %s %s' % (what, type(e).__name__, str(e)[:160]))
    log('cleanup (keep %d days): %s' % (keep, ', '.join(counts)))


MADE_QUICK = ('.md', '.html', '.pdf', '.png', '.svg', '.csv', '.xlsx', '.docx', '.pptx')   # open-items.py MADE_EXT


def nothing_made(data):
    """True for a PostToolUse call of Bash or Write that cannot add a Made for you entry, so the hook leaves at once: no state
    read, no import of open-items.py. A Bash command with no `claude-link` in it; a Write by a subagent or of a file whose type
    is not one of MADE_QUICK."""
    ti = data.get('tool_input')
    if not isinstance(ti, dict):
        return False
    if data.get('tool_name') == 'Bash':
        return 'claude-link' not in str(ti.get('command'))
    if data.get('tool_name') == 'Write':
        return bool(data.get('agent_id')) or not str(ti.get('file_path')).lower().endswith(MADE_QUICK)
    return False


def hook():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return
    if not isinstance(data, dict) or (data.get('hook_event_name') == 'PostToolUse' and nothing_made(data)) or not switch_on():
        return
    try:
        event = data.get('hook_event_name')
        if event == 'SubagentStop':
            on_subagent_stop(data)
        elif event == 'Stop':
            reasons = [on_stop(data)]   # the day log and the open items give one answer, not two blocks
            try:
                reasons.append(open_items_stop(data))
            except Exception as e:
                log('error open items stop %s: %s' % (type(e).__name__, str(e)[:160]))
            reasons = [r for r in reasons if r]
            if reasons:
                print(json.dumps({'decision': 'block', 'reason': '\n'.join(reasons)}))
        elif event in ('PostToolUse', 'PostToolUseFailure'):
            if data.get('tool_name') == 'AskUserQuestion':
                on_ask(data)
            elif event == 'PostToolUse' and str(data.get('tool_name')).startswith(('SendUserFile', 'Bash', 'Write', 'mcp__claude-artifacts__')):
                # what the session made for the person goes in OPEN.md (Made for you)
                open_items().hook_made(data)
        elif event == 'UserPromptSubmit':
            on_prompt(data)
        elif event == 'SessionStart':
            on_session_start(data)
    except Exception as e:   # never stop a session because of this hook
        log('error %s: %s, allowed' % (type(e).__name__, str(e)[:160]))
    if data.get('hook_event_name') in ('SessionStart', 'Stop'):
        try:
            cleanup()
        except Exception as e:
            log('error cleanup %s: %s' % (type(e).__name__, str(e)[:160]))


if __name__ == '__main__':
    if len(sys.argv) > 1 and sys.argv[1] == '--hook':
        hook()
    else:
        sys.exit(cli(sys.argv[1:]))
