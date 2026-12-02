#!/usr/bin/python3
"""Claude Code hook: the parallel reminder. Installed by the Sttark Claude Kit app only while the Orchestrator
switch is on ("orchestrator": true in the app's state.json), and it does nothing when the switch is off.

The orchestrator works best with several agents at the same time. When its turn ends while only 1 or 2 agents
run, this hook gives it one more step: "You run N agents. If independent items wait in your plan, start an agent
for each now. If not, say in one line why not." It makes no model calls and never blocks twice in a row.

Events (all with a 10-second limit, no matcher):
- SubagentStart: the agent joins the session's set of running agents (by agent_id, with the time it started).
- SubagentStop: the agent leaves the set.
- Stop, from the main agent only (no agent_id): prints {"decision": "block", "reason": ...} when 1 or 2 agents
  run, the session is not snoozed and stop_hook_active is not true. With 0 agents, or 3 or more, it does nothing.

Snooze: after it fires in a session, the hook stays silent until the running count reaches 0 and, after that,
at least 2 new agents start (in total, not 2 at once). Then it is armed again.

Not every agent gets a SubagentStop: Claude Code sends none for an agent that was stopped (TaskStop) or that
failed, and none reaches the Kit for a web-fetch agent (README, item 34). So an agent that started more than 3
hours ago and has no stop is dropped from the count (STALE), and that counts as a drop to 0 if it was the last.

The set and the snooze are kept for each session in their own small file, `parallel/<session_id>.json` in the
Kit's folder, under a lock for that file (item 34's list is kept only for Remote Control sessions, 50 entries
at most, so it cannot give this count). A file that has not changed for 7 days is removed.
Each fire, arming, stale drop and error is logged to ~/Library/Logs/sttark-claude-kit.log, with lines
starting `parallel`. Bad or empty input, and any error, make the hook print nothing and exit 0.
STTARK_KIT_DIR and STTARK_KIT_LOG point it at a test folder and a test log; STTARK_PARALLEL_NOW sets the clock
(tests use it).
"""
import fcntl, json, math, os, re, sys, time
from contextlib import contextmanager

DIR = os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit')
STATE = os.path.join(DIR, 'state.json')
FOLDER = os.path.join(DIR, 'parallel')
LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')

STALE = 3 * 3600      # seconds: an agent that started this long ago and has no stop is not counted
KEEP = 7 * 86400      # seconds: a session's file that has not changed for this long is removed
FIRE_AT = (1, 2)      # the numbers of running agents that get the reminder
REARM_STARTS = 2      # new agents that must start, after the count reached 0, to arm it again
SESSION = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}')   # a session id that is safe as a file name

REMINDER = ('You run {n} {word}. If independent items wait in your plan, start an agent for each now. '
            'If not, say in one line why not.')


def now():
    try:
        return float(os.environ.get('STTARK_PARALLEL_NOW') or time.time())
    except ValueError:
        return time.time()


def log(line):
    try:
        with open(LOG, 'a') as f:
            f.write(time.strftime('%F %T ') + 'parallel  ' + line + '\n')
    except OSError:
        pass


def switch_on():
    try:
        return json.load(open(STATE)).get('orchestrator') is True
    except Exception:   # unreadable, not JSON, not an object, or nested too deep
        return False


def clean(s):
    """A session's saved state as a dict of the right shape, whatever the file held."""
    s = s if isinstance(s, dict) else {}
    agents = s.get('agents')
    agents = {k: float(v) for k, v in agents.items()
              if isinstance(k, str) and isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)} \
        if isinstance(agents, dict) else {}
    n = s.get('new')
    return {'agents': agents,                     # {agent_id: time it started}
            'snoozed': s.get('snoozed') is True,  # fired, and not armed again yet
            'zero': s.get('zero') is True,        # since it fired, the count has reached 0
            'new': n if isinstance(n, int) and not isinstance(n, bool) and n >= 0 else 0}   # starts since then


@contextmanager
def session(sid):
    """A session's state, under a lock on its own file. Written back only when it changed."""
    os.makedirs(FOLDER, exist_ok=True)
    fd = os.open(os.path.join(FOLDER, sid + '.json'), os.O_RDWR | os.O_CREAT, 0o600)
    with os.fdopen(fd, 'r+') as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            s = clean(json.load(f))
        except ValueError:
            s = clean(None)
        before = json.dumps(s, sort_keys=True)
        yield s
        if json.dumps(s, sort_keys=True) != before:
            f.seek(0)
            f.truncate()
            json.dump(s, f)


def drop_old_files():
    cutoff = time.time() - KEEP    # a file's time is the real clock's
    try:
        names = os.listdir(FOLDER)
    except OSError:
        return
    for n in names:
        p = os.path.join(FOLDER, n)
        try:
            if n.endswith('.json') and os.path.getmtime(p) < cutoff:
                os.remove(p)
        except OSError:
            pass


def prune(sid, s, t):
    """Takes out the agents that started more than STALE ago, with no stop. When that leaves 0 agents, the count
    has reached 0."""
    for a, at in [(a, at) for a, at in s['agents'].items() if t - at > STALE]:
        del s['agents'][a]
        log(f'stale   {sid[:8]} {a[:12]} started {(t - at) / 3600:.1f} hours ago, no stop')
    settle_zero(s)


def settle_zero(s):
    if not s['agents'] and s['snoozed']:
        s['zero'] = True


def on_start(sid, aid):
    t = now()
    with session(sid) as s:
        prune(sid, s, t)
        if aid not in s['agents']:
            s['agents'][aid] = t
            if s['snoozed'] and s['zero']:
                s['new'] += 1
                if s['new'] >= REARM_STARTS:
                    s.update(snoozed=False, zero=False, new=0)
                    log(f'armed   {sid[:8]} after {REARM_STARTS} new agents')
    drop_old_files()


def on_stop(sid, aid):
    t = now()
    with session(sid) as s:
        prune(sid, s, t)
        s['agents'].pop(aid, None)
        settle_zero(s)


def on_turn_end(sid, data):
    """The main agent's Stop. Prints the block when the reminder is due."""
    if data.get('agent_id') or data.get('stop_hook_active'):
        return
    if not os.path.exists(os.path.join(FOLDER, sid + '.json')):
        return    # no agent was ever seen in this session
    t = now()
    with session(sid) as s:
        prune(sid, s, t)
        n = len(s['agents'])
        if n not in FIRE_AT or s['snoozed']:
            return
        s.update(snoozed=True, zero=False, new=0)
        log(f'fire    {sid[:8]} {n} agent{"" if n == 1 else "s"}')
    print(json.dumps({'decision': 'block', 'reason': REMINDER.format(n=n, word='agent' if n == 1 else 'agents')}))


def main():
    try:
        data = json.load(sys.stdin)
    except Exception:   # not JSON, not UTF-8, or nested too deep (RecursionError): nothing to do
        return
    if not isinstance(data, dict):
        return
    sid, aid, event = data.get('session_id'), data.get('agent_id'), data.get('hook_event_name')
    if not isinstance(sid, str) or not SESSION.fullmatch(sid) or not switch_on():
        return
    try:
        if event == 'SubagentStart' and isinstance(aid, str) and aid:
            on_start(sid, aid)
        elif event == 'SubagentStop' and isinstance(aid, str) and aid:
            on_stop(sid, aid)
        elif event == 'Stop':
            on_turn_end(sid, data)
    except Exception as e:   # never stop a session because of this hook
        log(f'error   {type(e).__name__}: {e}')


if __name__ == '__main__':
    main()
