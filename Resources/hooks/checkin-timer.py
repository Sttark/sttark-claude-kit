#!/usr/bin/python3
"""Check-ins in the session: a timer that each session keeps itself, with Claude Code's own CronCreate tool, while its
work runs in the background. Every 15 minutes, while the session's turn is idle, Claude Code puts the timer's prompt
("[Sttark Claude Kit] Check-in: ...") into the session's own chat, and the session answers it in one or two lines. The
prompt goes in from inside the session's own Claude Code, so it reaches every session on this Mac: the server's copy,
the Claude desktop app's, a terminal's and the Kit's own. Nothing outside the session types or posts anything.

One hook, at two events (install-hooks.py adds it on every launch; it reads the switch itself on each call):

- PostToolUse, for Agent (Task), Bash, CronCreate and CronDelete. When the session itself (not one of its agents)
  starts an agent in the background (the result says async_launched) or sends a Bash command to the background (the
  result has a backgroundTaskId), and the session has no check-in timer, the hook asks it, as additionalContext, to
  set one now: CronCreate with a recurring cron every 15 minutes, the first one about 15 minutes from now and never
  on the :00 or :30 mark, durable false (the timer ends with the session's Claude Code), and PROMPT word for word.
  It asks one copy of the session once (ASK_AGAIN), so agents started together get one ask, and a session that
  could not set one is not asked at each agent. The CronCreate call itself, with a prompt that starts with MARK,
  records the timer (its job id) for the session; a second one gets a note to delete it; CronDelete of that id
  clears it.
- UserPromptSubmit. When the timer's prompt starts a turn, the hook gives the session what the Kit sees runs in it
  (effort-hook.py running_work(), with no model: each agent with its task, age and last step, each background
  command, and the Kit's own note from the progress check-ins while it is fresh), so the session's line or two tell
  real progress with no tool call. When nothing runs, it tells the session to delete the timer (CronDelete with its
  id) and reply in one line. On any other prompt (the person's, or the notice that an agent ended) while a timer is
  set and nothing runs, it tells the session to delete it in that turn.
- The timer ends itself: its prompt tells the session to delete it when no agent or background command of its own
  still runs, and the ask to set it says so too. CronCreate also ends a recurring job after 7 days, and a job made
  with durable false ends with the Claude Code process.

The whole instruction is in the Kit's own texts, not in the working rules: the ask says to keep one timer, set it,
keep its id and delete it when the work ends; each check-in gets how to answer (REPLY), also when the hook cannot
read what runs. A session needs none of it before the Kit asks.

A timer counts as set while the Claude Code process that set it (CLAUDE_PID, which Claude Code gives its hooks)
still runs as this session (its ~/.claude/sessions/<pid>.json, when there is one, names the same conversation), and
for 7 days at most. So a session that moves to another copy (the server takes it over, the Kit starts it again)
gets a new timer at its next background work.

Kept in checkin-timers.json in the Kit's folder, per conversation id (the hook's session_id): the job, the process,
when it was set, the last ask and the last check-in. Logged as "checkin <session> "<name>" timer ..." lines, which
the Events page shows.

The switch: "checkins_chat" in the state file, false when the person turns Check-ins in the session off in Settings
> Sessions. Off, the hook asks for no timer, and a timer that is still set gets a note to delete it.

Stale agents: an agent of the session with no write to its record for STALE_AGENT_MIN minutes (30), not finished, with
no notice that it ended, and no background task of its own that runs, is stale (stale_agents(), running()['stale']).
It is not counted as running. open-items.py's Stop hook names each one once, and the session stops it with TaskStop; a
check-in says that an agent quiet for that long is stale. A hook cannot stop an agent, only the session can.

No hook here makes a model call. A test points STTARK_KIT_DIR, STTARK_KIT_LOG and STTARK_CLAUDE_DIR at copies
(tools/checkin-timer-test.py); STTARK_TIMER_CRON gives the cron in place of every 15 minutes (a live test: "* * * * *").
"""
import fcntl, importlib.util, json, mmap, os, re, subprocess, sys, time

HERE = os.path.dirname(os.path.realpath(__file__))
KIT = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
STATE = os.path.join(KIT, 'state.json')
FILE = os.path.join(KIT, 'checkin-timers.json')
CHECKINS = os.path.join(KIT, 'checkins.json')
INDEX = os.path.join(KIT, 'ended-tasks.json')   # what each session's record already told about ended tasks (Index)
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')
CLAUDE_DIR = os.environ.get('STTARK_CLAUDE_DIR') or os.path.expanduser('~/.claude')

MARK = '[Sttark Claude Kit] Check-in:'  # the start of the timer's prompt
EVERY = 15             # minutes between two check-ins
ASK_AGAIN = 7200       # seconds before the Kit asks the same copy of a session again, when it set no timer
LIFE = 7 * 86400       # a recurring CronCreate job ends itself after 7 days
KEEP = 8 * 86400       # seconds a record with no timer stays in the file
NOTE_FRESH = 1200      # seconds the Kit's own progress note on the work counts as news for the session
AGENT_TOOLS = ('Agent', 'Task')
LIST_MAX = 6           # pieces of work named at most in the context
STUCK = 20 * 60        # seconds an agent may run with no file changed in its folder before the check-in names it
# Minutes with no write to its record, and no notice that it ended, after which a background agent is stale. A
# foreground Bash call lasts 10 minutes at most, so 30 minutes with no write means stuck or dead. A test sets
# STTARK_STALE_AGENT_MIN to change it.
try:
    STALE_AGENT_MIN = max(0.05, float(os.environ.get('STTARK_STALE_AGENT_MIN') or 30))
except ValueError:
    STALE_AGENT_MIN = 30.0

PROMPT = (MARK + ' Tell me in one or two lines how your work in the background goes. Use no tool but CronDelete, and '
          'start no new work. When none of it still runs, delete this timer with CronDelete.')  # short: the person sees it each time
REPLY = ('Reply with only one or two short lines on the progress, in the person\'s terms, with no status table. Use no '
         'tools but CronDelete, send no claude-notify, ask nothing, and start no new work.')


# --- small helpers ----------------------------------------------------------------------------------------------

def log(line):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'checkin ' + line + '\n')
    except OSError:
        pass


def read_json(path):
    try:
        with open(path) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def one_line(s, n):
    s = re.sub(r'\s+', ' ', str(s or '')).strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def words(secs):
    """45 min, 1 hr, 1 hr 30 min."""
    m = max(1, int(round(secs / 60.0)))
    if m < 60:
        return '%d min' % m
    return '%d hr' % (m // 60) + (' %d min' % (m % 60) if m % 60 else '')


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def chat_on(st):
    return st.get('checkins_chat', True) is not False


class Timers(object):
    """checkin-timers.json, read and written under a lock: hooks of agents started together run at the same time."""

    def __enter__(self):
        os.makedirs(KIT, exist_ok=True)
        self.lock = open(FILE + '.lock', 'w')
        fcntl.flock(self.lock, fcntl.LOCK_EX)
        self.data = read_json(FILE)
        self.before = json.dumps(self.data, sort_keys=True)
        return self.data

    def __exit__(self, *exc):
        try:
            if exc[0] is None and json.dumps(self.data, sort_keys=True) != self.before:
                tmp = FILE + '.tmp'
                with open(tmp, 'w') as f:
                    json.dump(self.data, f)
                os.replace(tmp, FILE)
        finally:
            self.lock.close()
        return False


def prune(T, now):
    """Records with no timer that set, asked or saw nothing for KEEP go."""
    for sid in list(T):
        r = T[sid] if isinstance(T[sid], dict) else {}
        if not r.get('job') and now - max(r.get('asked_at') or 0, r.get('ended_at') or 0, r.get('fired_at') or 0) > KEEP:
            T.pop(sid)


def claude_pid():
    try:
        return int(os.environ.get('CLAUDE_PID') or os.getppid())
    except ValueError:
        return os.getppid()


def alive(pid, sid):
    """The Claude Code process `pid` still runs as conversation `sid`."""
    if not pid:
        return False
    try:
        os.kill(int(pid), 0)
    except (OSError, ValueError):
        return False
    rec = read_json(os.path.join(CLAUDE_DIR, 'sessions', '%d.json' % int(pid)))
    return not rec.get('sessionId') or rec.get('sessionId') == sid


def live(r, sid, now):
    """The record's timer is still set: its process runs as this session, and it is not past CronCreate's 7 days."""
    return bool(r.get('job')) and now - (r.get('set_at') or 0) < LIFE and alive(r.get('pid'), sid)


def one_shot(pid):
    """Claude Code runs for one prompt and ends (claude -p, not a server's copy or an app's): a timer never comes."""
    try:
        args = subprocess.run(['/bin/ps', '-ww', '-o', 'args=', '-p', str(pid)], capture_output=True, encoding='utf-8', errors='replace',
                              timeout=5).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    a = ' ' + args.strip() + ' '
    return bool(re.search(r' (-p|--print) ', a)) and '--sdk-url' not in a and 'stream-json' not in a


def session_of(sid):
    """(cse or the conversation id, the session's name) for log lines, from the Kit's state file."""
    st = read_json(STATE)
    for cse, x in (st.get('sessions') or {}).items():
        if isinstance(x, dict) and sid and os.path.basename(x.get('transcript') or '').startswith(sid):
            title = (x.get('title') or (x.get('app') or {}).get('title') or 'Session ' + cse[-6:]).strip()
            return cse, title.replace('"', "'")
    return sid or 'unknown', 'Session ' + (sid or '')[:8]


def say(sid, what, detail=''):
    cse, title = session_of(sid)
    log('%s "%s" timer %s%s' % (cse, title, what, ' | ' + one_line(detail, 300).replace(' | ', ' / ') if detail else ''))


def cron_for(now):
    """Every 15 minutes, the first one about 15 minutes from now: a match of minute m only comes again 15 minutes
    later. Never minute 0 or 30, which every scheduled job on the fleet picks."""
    if os.environ.get('STTARK_TIMER_CRON'):
        return os.environ['STTARK_TIMER_CRON']
    m = (time.localtime(now).tm_min - 1) % EVERY
    if m == 0:
        m = 1
    return '%d,%d,%d,%d * * * *' % (m, m + 15, m + 30, m + 45)


def out(event, text):
    print(json.dumps({'hookSpecificOutput': {'hookEventName': event, 'additionalContext': text}}))


# --- PostToolUse ----------------------------------------------------------------------------------------------------

def started_background(data):
    """What the session's own tool call sent to the background, in a few words, or ''."""
    tool = data.get('tool_name') or ''
    inp = data.get('tool_input') if isinstance(data.get('tool_input'), dict) else {}
    res = data.get('tool_response')
    if tool in AGENT_TOOLS:
        if inp.get('run_in_background') is False:
            return ''
        if isinstance(res, dict) and res.get('status') == 'async_launched':
            return 'agent "%s"' % one_line(inp.get('description') or res.get('description') or 'unnamed', 60)
        return ''
    if tool == 'Bash':
        if isinstance(res, dict) and res.get('backgroundTaskId'):
            return 'background command "%s"' % one_line(inp.get('description') or inp.get('command') or 'unnamed', 60)
    return ''


def job_id(res):
    if isinstance(res, dict):
        for k in ('id', 'jobId', 'job_id'):
            if res.get(k):
                return str(res[k])
        res = json.dumps(res)
    m = re.search(r'(?:job|task) (\S+?)[ .(]', str(res or ''))
    return m.group(1) if m else ''


def ask_text(cron):
    return ('[Sttark Claude Kit] Work of this session now runs in the background, and the session has no check-in '
            'timer. Before this turn ends, set one: call CronCreate one time (if it is not loaded, load it first with '
            'ToolSearch "select:CronCreate,CronDelete"), with cron "%s", recurring true, durable false, and this '
            'prompt, word for word:\n%s\nKeep the job id that it gives. Set no second timer. While your turn is idle, '
            'the timer puts that prompt in this chat every %d minutes, and the person reads your short answer. When '
            'no agent or background command of yours still runs, call CronDelete with that id. If this work is only a '
            'server or a watch that does not stop by itself, set no timer. Say nothing about the timer in your reply.'
            % (cron, PROMPT, EVERY))


def on_tool(data, now):
    if data.get('agent_id'):
        return  # an agent's own step: the session keeps the timer, and an agent has no CronCreate
    sid = data.get('session_id') or ''
    tool = data.get('tool_name') or ''
    inp = data.get('tool_input') if isinstance(data.get('tool_input'), dict) else {}
    if not sid:
        return
    if tool == 'CronCreate':
        if not str(inp.get('prompt') or '').startswith(MARK):
            return
        job = job_id(data.get('tool_response'))
        if not job:
            return
        pid = claude_pid()
        with Timers() as T:
            r = T.setdefault(sid, {})
            if live(r, sid, now) and r.get('job') != job:
                old = r['job']
                second = True
            else:
                second = False
                r.update(job=job, pid=pid, set_at=now, cron=str(inp.get('cron') or ''))
                r.pop('ended_at', None)
        if second:
            say(sid, 'second %s' % job, 'asked to delete it, as timer %s is set' % old)
            out('PostToolUse', '[Sttark Claude Kit] This session already has a check-in timer, job %s. Call CronDelete '
                               'with id "%s" now, so only one timer runs.' % (old, job))
        else:
            say(sid, 'set %s' % job, 'every %d min (%s)' % (EVERY, inp.get('cron') or ''))
        return
    if tool == 'CronDelete':
        job = str(inp.get('id') or '')
        with Timers() as T:
            r = T.get(sid) or {}
            if not job or r.get('job') != job:
                return
            r.update(job='', ended_at=now)
        say(sid, 'ended %s' % job)
        return
    what = started_background(data)
    if not what:
        return
    if not chat_on(read_json(STATE)):
        return
    pid = claude_pid()
    with Timers() as T:
        prune(T, now)
        r = T.setdefault(sid, {})
        if live(r, sid, now):
            return
        if r.get('asked_pid') == pid and now - (r.get('asked_at') or 0) < ASK_AGAIN \
                and (r.get('asked_at') or 0) > (r.get('ended_at') or 0):
            return  # asked this copy already, and it set no timer since: agents started together, or it could not
        if one_shot(pid):
            return
        cron = cron_for(now)
        r.update(asked_at=now, asked_pid=pid, job='')
    say(sid, 'asked', '%s started, every %d min (%s)' % (what, EVERY, cron))
    out('PostToolUse', ask_text(cron))


# --- UserPromptSubmit -----------------------------------------------------------------------------------------------

def running(tp, now):
    """What runs in the session now, as the Kit counts it (effort-hook.py running_work()): its agents and its
    background commands. A Monitor only watches, and tells the session itself. 'quiet': the agents the count leaves
    out though Claude Code never marked them finished and no notice says they ended (quiet for 15 minutes with no
    background task of their own: dead, or in a long command), so the Kit is not sure that nothing runs. 'stale': of
    those, the agents with no write for STALE_AGENT_MIN minutes. A stale agent is not in 'quiet' and does not count as
    running, so work that only a stale agent holds shows as work that nothing runs (open-items.py, W24)."""
    e = effort()
    w = e.running_work(tp, now)
    out = {'agents': w.get('agents') or [], 'commands': w.get('commands') or [], 'quiet': 0, 'stale': []}
    counted = {a.get('id') for a in out['agents']}
    idx = Index(tp)
    cands = {}
    for aid, meta, rec in agent_metas(tp):
        if aid in counted:
            continue
        m = idx.open_agent(aid, meta)
        if m is not None:
            cands[aid] = (m, rec)
    ended = idx.ended_agents({a: c[1] for a, c in cands.items()}) if cands else set()
    for aid, (m, rec) in cands.items():
        if aid in ended:
            continue
        q = quiet_for(rec, now)
        if q >= STALE_AGENT_MIN * 60:
            out['stale'].append({'id': aid, 'what': m.get('description') or '', 'quiet': q})
        else:
            out['quiet'] += 1
    idx.save()
    out['stale'].sort(key=lambda a: -a['quiet'])
    return out


def agent_metas(tp):
    """[(agent id, its meta.json path, its record's path)] for the agents of the session's record `tp`."""
    sub = os.path.join(tp[:-len('.jsonl')], 'subagents') if tp.endswith('.jsonl') else ''
    try:
        names = [n for n in os.listdir(sub) if n.endswith('.meta.json')] if sub else []
    except OSError:
        names = []
    return [((n[len('agent-'):-len('.meta.json')] if n.startswith('agent-') else n[:-len('.meta.json')]),
             os.path.join(sub, n), os.path.join(sub, n[:-len('.meta.json')] + '.jsonl')) for n in names]


def quiet_for(record, now):
    """Seconds since the agent's record was written (its file's time, as running_agents() reads it); 0 when it cannot
    be read."""
    try:
        return max(0.0, now - os.stat(record).st_mtime)
    except OSError:
        return 0.0


_EFFORT = []


def effort():
    """effort-hook.py, loaded once in a run."""
    if not _EFFORT:
        _EFFORT.append(load('effort-hook'))
    return _EFFORT[0]


class Index(object):
    """What is already known of a session's record (ended-tasks.json in the Kit's folder, for each record):
    'ended' {the id of an agent or task that a <task-notification> with a status, or a TaskStop call, says ended: when}
    from the whole record, found in one pass and then only in the bytes written since ('size', the end of the last whole
    line read; 'head', the record's first bytes, to see that it is the same file); 'done' {agents that are marked
    finished or are foreground: the time of their meta.json then}. A long session writes records of 100 MB, and the end notice of an
    agent can be anywhere in it, so each Stop reads only what is new. The file is written when something changed."""
    HEAD = 256
    KEEP = 8 * 86400

    def __init__(self, tp):
        self.tp = tp
        self.all = read_json(INDEX)
        e = self.all.get(tp)
        self.e = e if isinstance(e, dict) else {}
        self.e.setdefault('ended', {})
        done = self.e.get('done')
        self.done = done if isinstance(done, dict) else {}   # {agent id: the time of its meta.json}
        self.dirty = False

    def is_done(self, aid, meta):
        """True when the agent was marked finished or foreground when its meta.json was last written (known from before)."""
        try:
            return self.done.get(aid) == os.stat(meta).st_mtime
        except OSError:
            return False

    def open_agent(self, aid, meta):
        """The agent's meta.json as a dict when it can still be at work; None when it is finished or foreground."""
        if self.is_done(aid, meta):
            return None
        m = read_json(meta)
        if m.get('finished') or m.get('requestShape') == 'foreground':
            try:
                self.done[aid] = os.stat(meta).st_mtime
                self.dirty = True
            except OSError:
                pass
            return None
        return m

    def head(self):
        try:
            with open(self.tp, 'rb') as f:
                return f.read(self.HEAD).decode('latin-1')
        except OSError:
            return ''

    def scan(self):
        """Read the whole lines of the record that were written since the last read, for the notices that tasks ended."""
        try:
            size = os.path.getsize(self.tp)
        except OSError:
            return
        head = self.head()
        if self.e.get('head') != head or self.e.get('size', 0) > size:   # another file, or one that was written again
            self.e.update(ended={}, size=0, head=head)
            self.dirty = True
        start = self.e.get('size', 0)
        if size <= start:
            return
        e = effort()
        try:
            with open(self.tp, 'rb') as f, mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as mm:
                end = mm.rfind(b'\n', start, size) + 1
                if end <= start:
                    return
                lines = set()
                for pat in (b'<status>', b'"TaskStop"'):   # the only lines that ended_tasks() reads
                    pos = mm.find(pat, start, end)
                    while pos >= 0:
                        a = max(mm.rfind(b'\n', start, pos) + 1, start)
                        b = mm.find(b'\n', pos, end)
                        lines.add((a, b))
                        pos = mm.find(pat, b, end)
                for a, b in sorted(lines):
                    for k, t in e.ended_tasks(self.tp, data=mm[a:b]).items():
                        self.e['ended'][k] = max(self.e['ended'].get(k, 0), t)
                self.e['size'] = end
                self.dirty = True
        except (OSError, ValueError):
            pass

    def ended_agents(self, recs):
        """The agents among `recs` ({agent id: its record's path}) that the session's record says ended, anywhere in it.
        One that wrote again more than 5 seconds after its notice (a SendMessage continued it) did not end, as
        running_agents() counts it."""
        self.scan()
        found = set()
        e = effort()
        for aid, rec in recs.items():
            t = self.e['ended'].get(aid)
            if t is None:
                continue
            if not t:   # the notice has no time that can be read: it counts as an end
                found.add(aid)
                continue
            try:
                mtime = os.stat(rec).st_mtime
            except OSError:
                found.add(aid)
                continue
            if mtime <= t + 5 or e.last_time(rec, mtime) <= t + 5:
                found.add(aid)
        return found

    def save(self):
        if not self.dirty:
            return
        now = time.time()
        self.e['done'] = self.done
        self.e['used'] = now
        self.all[self.tp] = self.e
        self.all = {p: v for p, v in self.all.items() if isinstance(v, dict) and now - v.get('used', 0) < self.KEEP
                    and os.path.exists(p)}
        try:
            os.makedirs(KIT, exist_ok=True)
            tmp = '%s.%d.tmp' % (INDEX, os.getpid())
            with open(tmp, 'w') as f:
                json.dump(self.all, f)
            os.replace(tmp, INDEX)
        except OSError:
            pass


def stale_agents(tp, now, skip=()):
    """The background agents of the session's record `tp` that are stale: not marked finished, not foreground, no write
    to the record for STALE_AGENT_MIN minutes, no notice (<task-notification> or TaskStop) that it ended, and no
    background task of its own that still runs (it waits on that). The cheap check for the Stop hook: it reads a
    record's time first, and runs nothing more (no lsof, no read of the session's record) when no agent is that quiet.
    `skip`: agent ids to leave out first (the Stop hook has named them), so they cost no more than their time.
    [{'id' (as TaskStop takes it), 'what', 'quiet' (seconds)}], the quietest first."""
    idx = Index(tp)
    cands = {}
    for aid, meta, rec in agent_metas(tp):
        if aid in skip or idx.is_done(aid, meta):
            continue
        q = quiet_for(rec, now)
        if q < STALE_AGENT_MIN * 60:
            continue
        m = idx.open_agent(aid, meta)
        if m is not None:
            cands[aid] = (m, rec, q)
    try:
        if not cands:
            return []
        ended = idx.ended_agents({a: c[1] for a, c in cands.items()})
        cands = {a: c for a, c in cands.items() if a not in ended}
        if not cands:
            return []
        tasks = effort().open_tasks().get(os.path.basename(tp)[:-len('.jsonl')], set())
        out = []
        for aid, (m, rec, q) in cands.items():
            try:
                text = open(rec, 'rb').read() if tasks else b''
            except OSError:
                text = b''
            if not any(('"backgroundTaskId":"%s"' % t).encode() in text for t in tasks):
                out.append({'id': aid, 'what': m.get('description') or '', 'quiet': q})
        return sorted(out, key=lambda a: -a['quiet'])
    finally:
        idx.save()


def unsure(work):
    """How firm the note to delete the timer is: the records say every agent ended, or some went quiet."""
    n = work['quiet'] + len(work['stale'])
    if n:
        return ('%d agent%s went quiet for 15 minutes, with no notice that %s ended. If none of your agents or '
                'background commands still runs,' % (n, '' if n == 1 else 's', 'it' if n == 1 else 'they'))
    return 'Each agent and background command you started has ended, so'


def changes(cwd, start):
    """(files, lines) changed in the git folder an agent works in since it started, committed or not, read from git
    itself and not from the agent's record; None when the folder is no git work tree or git fails."""
    if not cwd or not start:
        return None
    def git(*args):
        r = subprocess.run(['git', '-C', cwd] + list(args), capture_output=True, text=True, timeout=5)
        if r.returncode:
            raise OSError(r.stderr.strip())
        return r.stdout
    try:
        base = git('rev-list', '-1', '--before=%d' % int(start), 'HEAD').strip() or 'HEAD'
        files = lines = 0
        for row in git('diff', '--numstat', base).splitlines():
            parts = row.split('\t')
            if len(parts) == 3:
                files += 1
                lines += sum(int(n) for n in parts[:2] if n.isdigit())
        new = [f for f in git('ls-files', '--others', '--exclude-standard').splitlines() if f]
        return files + len(new), lines
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def stale_line(work):
    """The sentence for agents that are quiet: one quiet for STALE_AGENT_MIN minutes is stale, and the session stops it
    with TaskStop. '' when no agent is quiet. It names the agents that are past that now, and says the Stop hook names
    them again. TaskStop is the one tool besides CronDelete that the check-in allows."""
    if not work['quiet'] and not work['stale']:
        return ''
    line = ('An agent quiet for %g minutes is stale: stop it with TaskStop (the one tool that you may use besides '
            'CronDelete).' % STALE_AGENT_MIN)
    if work['stale']:
        line += ' Past that now: %s. The Kit names them again when your turn ends.' % ', '.join(
            '"%s" (%s)' % (one_line(a['what'] or 'unnamed', 60), a['id']) for a in work['stale'][:LIST_MAX])
    return line


def work_lines(work, now):
    lines = []
    stuck = []
    for a in work['agents'][:LIST_MAX]:
        age = now - (a.get('start') or now)
        line = '- Agent "%s" (%s), %s' % (one_line(a.get('what') or 'unnamed', 80), a.get('id'), words(age))
        ch = changes(a.get('cwd'), a.get('start'))
        if ch is not None:
            line += '; %d file%s, %d line%s changed in its folder (from git)' % (
                ch[0], '' if ch[0] == 1 else 's', ch[1], '' if ch[1] == 1 else 's')
            if not ch[0] and age >= STUCK:
                stuck.append(a.get('id'))
        if a.get('last'):
            line += '; its last step: %s' % one_line(a['last'], 120)
        lines.append(line)
    for c in work['commands'][:LIST_MAX]:
        lines.append('- Background command "%s" (%s), %s%s' % (
            one_line(c.get('what') or 'unnamed', 80), c.get('id'), words(now - (c.get('start') or now)),
            ', started by agent %s' % c['by'] if c.get('by') else ''))
    more = len(work['agents']) + len(work['commands']) - len(lines)
    if more > 0:
        lines.append('- and %d more' % more)
    if stuck:
        lines.append('%s %s ran %d minutes or more and changed no file. If %s job is to change files, you may stop %s '
                     'with TaskStop and start a new agent with a tighter brief (the exact files, lines and values). That '
                     'is the one exception to "no tools and no new work" in a check-in. Say in your line that you did.' % (
                         'Agent' if len(stuck) == 1 else 'Agents', ', '.join(stuck),
                         STUCK // 60, 'its' if len(stuck) == 1 else 'their', 'it' if len(stuck) == 1 else 'them'))
    return lines


def kit_note(sid, now):
    """The Kit's own progress note on the session's work (checkin.py), while it is fresh: (the note, its age) or None."""
    cse, _ = session_of(sid)
    c = (read_json(CHECKINS).get('sessions') or {}).get(cse) or {}
    if c.get('note') and now - (c.get('note_at') or 0) < NOTE_FRESH:
        return one_line(c['note'], 600), now - c['note_at']
    return None


def counts(work):
    a, c = len(work['agents']), len(work['commands'])
    parts = (['%d agent%s' % (a, '' if a == 1 else 's')] if a else []) + \
            (['%d background command%s' % (c, '' if c == 1 else 's')] if c else [])
    return ', '.join(parts) or 'nothing'


def on_prompt(data, now):
    sid = data.get('session_id') or ''
    prompt = (data.get('prompt') or '').lstrip()
    checkin = prompt.startswith(MARK)
    T = read_json(FILE)
    r = T.get(sid) if isinstance(T.get(sid), dict) else {}
    set_now = live(r, sid, now)
    if not checkin and not set_now:
        return
    job = r.get('job') if set_now else ''
    pid = claude_pid()
    if checkin:
        with Timers() as T2:
            x = T2.setdefault(sid, {})
            x['fired_at'] = now
            if x.get('job') and x.get('pid') != pid:
                x['job'] = ''  # an older copy's timer: this check-in came from one the Kit did not see set
            job = x.get('job') if live(x, sid, now) else ''
    the_id = ('id "%s"' % job) if job else 'the id of your check-in timer (CronList shows it)'
    if not chat_on(read_json(STATE)):
        say(sid, 'check-in %s' % (job or '?') if checkin else 'reminder %s' % job, 'check-ins in the session are off: asked to delete it')
        out('UserPromptSubmit', '[Sttark Claude Kit] Check-ins in the session are off in the Kit\'s Settings. Call '
                                'CronDelete with %s in this turn%s.' % (
                                    the_id, ', and reply only: Check-ins stopped.' if checkin else
                                    ', and say nothing about it in your reply'))
        return
    tp = data.get('transcript_path') or ''
    try:
        work = running(tp, now)
    except Exception as w:  # the session answers from what it knows, still told how to answer a check-in
        say(sid, 'check-in %s' % (job or '?') if checkin else 'reminder %s' % job,
            'could not read its work: %s: %s' % (type(w).__name__, one_line(str(w), 120)))
        if checkin:
            out('UserPromptSubmit', '[Sttark Claude Kit] This is your check-in timer. %s When no agent or background '
                                    'command of yours still runs, call CronDelete with %s, then reply in one line that '
                                    'the work is done.' % (REPLY, the_id))
        return
    busy = work['agents'] or work['commands']
    if not checkin:
        if busy:
            return
        say(sid, 'reminder %s' % job, 'no work runs: asked to delete it')
        out('UserPromptSubmit', '[Sttark Claude Kit] Your check-in timer (job %s) is still set, but no agent or '
                                'background command of this session runs now, as the Kit reads the records. %s call '
                                'CronDelete with id "%s" in this turn. Say nothing about it in your reply.%s'
                                % (job, unsure(work), job, (' ' + stale_line(work)) if stale_line(work) else ''))
        return
    if not busy:
        say(sid, 'check-in %s' % (job or '?'), 'no work runs: asked to delete it')
        out('UserPromptSubmit', '[Sttark Claude Kit] This is your check-in timer. No agent or background command of '
                                'this session runs now, as the Kit reads the records. %s call CronDelete with %s now, '
                                'then reply in one line that the work is done. Use no other tool. %s%s'
                                % (unsure(work), the_id, '' if not (work['quiet'] or work['stale']) else 'Else: ' + REPLY,
                                   (' ' + stale_line(work)) if stale_line(work) else ''))
        return
    lines = ['[Sttark Claude Kit] This is your check-in timer. ' + REPLY + ' What runs in this session now, as the Kit '
             'sees it, for your answer with no tool call:'] + work_lines(work, now)
    note = kit_note(sid, now)
    if note:
        lines.append('The Kit\'s own note on this work, %s ago: %s' % (words(note[1]), note[0]))
    if job:
        lines.append('Your check-in timer is job %s.' % job)
    if stale_line(work):
        lines.append(stale_line(work))
    say(sid, 'check-in %s' % (job or '?'), counts(work))
    out('UserPromptSubmit', '\n'.join(lines))


def main():
    try:
        data = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(data, dict):
        return 0
    now = time.time()
    try:
        if data.get('hook_event_name') == 'PostToolUse':
            on_tool(data, now)
        elif data.get('hook_event_name') == 'UserPromptSubmit':
            on_prompt(data, now)
    except Exception as x:  # never stops a tool call or a prompt
        log('timer error: %s: %s' % (type(x).__name__, one_line(str(x), 200)))
    return 0


if __name__ == '__main__':
    sys.exit(main())
