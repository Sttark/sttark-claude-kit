#!/usr/bin/python3
"""Claude Code hook: set each Remote Control session's effort to what the task
needs. Installed and kept up to date by the Sttark Claude Kit app.

UserPromptSubmit: the prompt and the last few messages go to a quick side call
(claude -p, with the model picked in the app's menu, the newest Sonnet by default), which picks low, medium, high, xhigh or max. If that
differs from the session's level, set-session-effort.py sends the change the
same way the Claude app's effort picker does, so the first step of the turn
already runs at the new level.

A prompt that arrives while a turn runs can raise the level at once, but not
lower it: the work under way still needs it (turn_runs()).

PostToolUse (in the background): at 10, 25 and 50 tool calls after the newest
message the side call sees the request, the earlier ones whose work can still
be under way, and the work so far, and raises or lowers the level to match how
the work is actually going (turn_so_far()).

PreToolUse on the Agent tool: the side call picks the level of each agent the
session starts, from its brief, and it goes in the agent's call (on_agent()).
A fork is stopped: it can only run at the session's level, so Claude starts a
new agent with a full brief in its place.
SubagentStart and SubagentStop (in the background) keep the session's list of
its agents in the state file up to date. Not every agent gets a SubagentStop
(one that was stopped or failed, a web-fetch agent), so the session's own
events, and the minute check (--track), also read each end from Claude Code's
records: the agent's meta.json marks it finished, or the session's record says
it was stopped or failed. A call that started no agent leaves the list
(close_ended_agents()).

Hands off when the app's "Auto effort" is off, when a session is set to Manual
in the app, or when the person changes a session's effort themselves. That needs
proof (by_hand()): a change on the server that the Kit did not send, or the
person's own /effort in the session. A level that differs with no proof is not
the person's: the session stays on Auto, and the hook sets its own level again.
A session reopening in a new process starts from its new level.

Only sessions with a claude.ai session id (Remote Control) can be changed.
Every decision is logged to ~/Library/Logs/sttark-claude-kit.log.
STTARK_KIT_DIR and STTARK_KIT_LOG point it at a test folder and log. STTARK_EFFORT_DRY=1 sends no effort change
to any session: --set still writes Manual and the level, and logs.
"""
import calendar, fcntl, functools, glob, importlib.util, json, os, re, shlex, shutil, signal, subprocess, sys, time, unicodedata, uuid
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import kit_env  # no API key or auth token reaches a claude call (kit_env.py)
from collections import namedtuple
from contextlib import contextmanager

LOG = os.environ.get('STTARK_KIT_LOG') or os.path.expanduser('~/Library/Logs/sttark-claude-kit.log')
HERE = os.path.dirname(os.path.realpath(__file__))  # claude-effort-range is a link to this file
STATE = os.path.join(os.environ.get('STTARK_KIT_DIR') or os.path.expanduser('~/Library/Application Support/SttarkClaudeKit'), 'state.json')
CLAUDE_LOG = os.path.join(os.environ.get('STTARK_APP_LOGS') or os.path.expanduser('~/Library/Logs/Claude'), 'main.log')  # the Claude app's log: which session is open in it, and when it quit
FRONT = os.path.join(os.path.dirname(STATE), 'claude-front.json')  # when the Claude app was in front, from the menu bar app
CLAUDE = os.path.expanduser('~/.local/bin/claude')
CLAUDE_JSON = os.environ.get('STTARK_CLAUDE_JSON') or os.path.expanduser('~/.claude.json')  # Claude Code's own settings file
CHAT_CLAUDE = os.environ.get('STTARK_CHAT_CLAUDE', '')  # tests: a stand-in for the Claude Code a chat starts with
DEFAULT_MODEL = 'sonnet'  # Claude Code's alias for the newest Sonnet, the best judge in the model test
PICK_LINES = ('sonnet', 'haiku')  # the aliases that `model` in the state can be, besides an older model's id
LEVELS = ['low', 'medium', 'high', 'xhigh', 'max']
CHECKPOINTS = (10, 25, 50)  # tool calls after the newest message when the level is checked again
SETTLE = 30  # seconds after a send when a different reported level is just the change still arriving
IDS = 20  # change ids kept per session, the kit's own and the ones it saw on the server
DRY = bool(os.environ.get('STTARK_EFFORT_DRY'))  # tests: send nothing
KIT_MARK = '[Sttark Claude Kit]'  # the start of each message that the Kit writes
CHECKIN = KIT_MARK + ' Check-in:'  # the start of the check-in timer's prompt in a session (checkin-timer.py)

RULES = """You set the effort level for a Claude Code agent before it starts on \
the user's latest message. Higher effort means more thinking and more careful \
work, but more time and cost. Pick the lowest level that still gets the work \
done right the first time.

low: quick answers, lookups, confirmations, small talk, a one-line edit.
medium: routine work with a clear path: a small edit, a short draft, a simple \
search or command or two.
high: multi-step work: code changes across a few files, debugging with a \
known cause, research that needs judgment, writing that has to be right.
xhigh: hard or open-ended work: debugging with an unknown cause, designing or \
building a tool or feature end to end, long tasks touching many systems, \
analysis where a mistake is costly.
max: the hardest work, where a wrong answer is costly and hard to undo: a \
problem earlier attempts in this conversation already failed to solve, \
subtle bugs in safety, money or production systems, or deep design work \
across many systems. Use it whenever one of these fits.

Rules:
- Short replies like "yes", "go ahead", "do option 1" take the size of the \
work they approve. Read the recent conversation to see what that work is.
- If the user names an effort level, use it.
- If torn between two levels, pick the higher one.
- UI work people will use (a page, screen, layout, dialog, mockup or visual) is \
at least high, and a new page or a redesign is at least xhigh: how it should \
work for the person using it is a judgment call, not a routine edit.

Answer on one line: the level, then " - " and a reason of under 12 words."""

RECHECK = """You check the effort level of a Claude Code agent partway through \
a task. Higher effort means more thinking and more careful work, but more time \
and cost. The goal is enough effort to finish the task right, no more.

You see the user's request, what the agent has done so far, and its current \
level. Decide what level the REST of the task needs, judging from how the work \
is actually going: errors, retries, dead ends, a cause still unknown, scope \
growing, or many systems involved mean harder than it first looked. If the hard \
part is done (the cause found, the design settled) and what remains is routine \
(repeating a known edit, a build, a commit), the rest needs less. Raise or \
lower to match.

UI work is different: looking at screenshots or renders of the result and \
judging them is where the design gets decided, not a routine check. While UI \
work still has screenshots to look at, judge or fix, keep it at high or above.

Levels: low (trivial), medium (routine), high (multi-step work with judgment), \
xhigh (hard or open-ended: unknown causes, building something end to end, \
costly mistakes), max (the agent is already at xhigh and still stuck: \
repeated failures, going in circles, or no progress toward the goal).

If torn between two levels, pick the higher one. Answer on one line: the \
level, then " - " and a reason of under 12 words."""


BROWSER_RULE = ("Browser rule from Sttark Claude Kit: when you need the person's browser, use only the Chrome window "
                "named Claude, with the claude-window command (claude-window go <url>, url, text, js '<code>', done). "
                "It gives this session, and each agent you start, a Chrome window of its own named Claude (in a "
                "session that asks before commands, agents share the session's window and tab), so other sessions "
                "and agents can't move your page or take its place as the front tab; run claude-window done when "
                "you've finished with the browser, so the window is free for the next one. An agent's window is also "
                "given back when the agent stops. Never open a tab or window any other way and never bring "
                "Chrome to the front: that takes the person's screen while they're typing. If there's no Claude "
                "window, claude-window gets one by itself and goes on. For localhost and public pages, the built-in "
                "browser pane (mcp__Claude_Browser__* tools) is fine. The Kit blocks Claude in Chrome "
                "(mcp__claude-in-chrome__*), Control Chrome (mcp__Control_Chrome__*), open -a Chrome, open <url> and "
                "osascript to Chrome, for this session and its agents. On a sign-in page, sign in yourself with the "
                "password manager's fill; when it does not fill, find out why and fix it. Read a sign-in code from mail "
                "or messages when you can, and ask the person only for a code you cannot read. Tell any agent you start "
                "that needs a browser to use claude-window and to sign in itself too. Only the person can allow Claude "
                "in Chrome for a session: they ask for it by name in a message (for example \"use Claude in Chrome\").")

FILE_RULE = ("Files from Sttark Claude Kit: when you give the person a file on this Mac (a picture, page, PDF, "
             "spreadsheet, anything they'd open), run claude-link <path> and give them the link it prints, as a "
             "clickable link. Never give a bare file path: they read replies in the Claude app, often on their "
             "phone, where a path opens nothing.")


def log(line):
    with open(LOG, 'a') as f:
        f.write(time.strftime('%F %T ') + line + '\n')


@contextmanager
def state():
    """The shared state, read and written under a lock (the app uses it too):
    {"paused": bool, "sessions": {sid: {...}}}."""
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    with open(STATE + '.lock', 'w') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            s = json.load(open(STATE))
        except (OSError, ValueError):
            s = {}
        s.setdefault('sessions', {})
        yield s
        tmp = STATE + '.tmp'
        with open(tmp, 'w') as f:
            json.dump(s, f, indent=1)
        os.replace(tmp, STATE)


def peek():
    try:
        return json.load(open(STATE))
    except (OSError, ValueError):
        return {}


def session_id(transcript=None):
    """The claude.ai id of this session: from `claude --remote-control`'s
    environment, or the --session-id a `claude rc` server starts it with. Else
    the newest `bridge-session` line in its transcript, which Claude Code writes
    when Remote Control connects a session some other way (a desktop app session
    on This computer, `/remote-control`, or remoteControlAtStartup)."""
    b = os.environ.get('CLAUDE_CODE_BRIDGE_SESSION_ID', '')
    if b:
        return 'cse_' + b.split('_', 1)[1] if b.startswith('session_') else b
    pid = os.environ.get('CLAUDE_PID', '')
    if pid:
        args = subprocess.run(['ps', '-ww', '-o', 'args=', '-p', pid],
                              capture_output=True, encoding='utf-8', errors='replace').stdout
        m = re.search(r'--session-id[= ](cse_\w+)', args)
        if m:
            return m.group(1)
    return transcript_bridge_id(transcript)


def own_cse(local_id, transcript=None):
    """This session's claude.ai id, also on its first prompt: session_id(), else Claude Code's own record of the
    process with this local conversation id (~/.claude/sessions/<pid>.json): its bridgeSessionId, or the
    --session-id cse_ its process runs with. A server session's first prompt comes before the bridge-session line
    is in its transcript, so the transcript alone does not name it yet."""
    sid = session_id(transcript)
    if sid or not local_id:
        return sid
    folder = os.path.join(CLAUDE_DIR, 'sessions')
    try:
        names = os.listdir(folder)
    except OSError:
        return None
    for n in names:
        try:
            with open(os.path.join(folder, n)) as f:
                rec = json.load(f)
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict) or rec.get('sessionId') != local_id:
            continue
        b = rec.get('bridgeSessionId') or ''
        if b:
            return 'cse_' + b.split('_', 1)[1] if b.startswith('session_') else b
        args = subprocess.run(['ps', '-ww', '-o', 'args=', '-p', str(rec.get('pid') or '')],
                              capture_output=True, encoding='utf-8', errors='replace').stdout
        m = re.search(r'--session-id[= ](cse_\w+)', args)
        if m:
            return m.group(1)
    return None


def transcript_bridge_id(transcript):
    """The bridgeSessionId of the last `bridge-session` line in the transcript, as cse_."""
    if not transcript:
        return None
    try:
        with open(transcript, 'rb') as f:
            raw = f.read()
    except OSError:
        return None
    end = len(raw)
    while True:
        i = raw.rfind(b'"bridge-session"', 0, end)
        if i < 0:
            return None
        start = raw.rfind(b'\n', 0, i) + 1
        stop = raw.find(b'\n', i)
        try:
            b = json.loads(raw[start:stop if stop >= 0 else len(raw)]).get('bridgeSessionId') or ''
        except ValueError:
            b = ''
        if b:
            return 'cse_' + b.split('_', 1)[1] if b.startswith('session_') else b
        end = start


def session_process():
    """This session's Claude Code process (its pid and start time) and the --effort it was started with."""
    pid = os.environ.get('CLAUDE_PID', '')
    if not pid:
        return '', ''
    out = subprocess.run(['ps', '-ww', '-o', 'lstart=,args=', '-p', pid],
                         capture_output=True, encoding='utf-8', errors='replace').stdout
    if not out.strip():
        return '', ''
    m = re.search(r'--effort[= ](\w+)', out)
    return f'{pid} {out[:24].strip()}', m.group(1) if m else ''


def process_start(proc):
    """When a session_process() started, as a Unix time; 0 when it can't be read."""
    try:
        return time.mktime(time.strptime((proc or '').split(' ', 1)[1], '%a %b %d %H:%M:%S %Y'))
    except (IndexError, ValueError):
        return 0


def level_at_start(sid, x, launched):
    """The level a session that reopened runs at, on its first prompt (a prompt's hook gets no level from Claude Code).
    A copy that this Mac's server starts takes the level in the session's record on the server, whatever its own
    --effort says. Each copy of the session writes its level there with no change id, so after a copy of the Kit's own
    it is that copy's level. A change there that the Kit does not know can be the person's pick: by_hand() decides on
    it, and here the level is the one the copy was `launched` with."""
    if not in_server_copy():
        return launched
    level, rid = server_level(live(sid))
    return level if level in LEVELS and (not rid or rid in known_ids(x)) else launched


def reopened(sid, x, proc, level):
    """Inside the state lock. A session that reopens (after a restart, or when the server brings back an idle
    one) runs in a new process at a level of its own (level_at_start()), not the one last sent. That level becomes
    the starting point."""
    if not proc or x.get('proc') == proc:
        return
    if x.get('proc'):
        if level:
            x['level'] = x['sent'] = level
            x['sent_at'] = 0
        else:
            x.pop('sent', None)
        log(f'reopen {sid} at {level or "?"}; starting from there')
    x['proc'] = proc


NOTE = re.compile(r'<(system-reminder|local-command-[a-z]+|command-[a-z]+)>.*?</\1>', re.S)


def clean(text):
    """What the person wrote, without the notes Claude Code adds around it (system reminders, command output)."""
    return NOTE.sub('', text or '').strip()


def text_of(content):
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return '\n'.join(b.get('text', '') for b in content
                         if isinstance(b, dict) and b.get('type') == 'text')
    return ''


NOTICE = re.compile(r'<(?!!--)')  # a message that starts like this is a notice or a command. An HTML comment is not: the
                                  # Claude app puts one before the person's words in a reply to a part of an answer


def has_result(content):
    """Whether a user entry is a tool's answer."""
    return isinstance(content, list) and any(isinstance(b, dict) and b.get('type') == 'tool_result' for b in content)


def person_text(d):
    """The words of one transcript entry when the person sent it as a prompt, else None: a tool result, Claude Code's
    own notes, a compact summary, an agent's line, a command's output, a task notice and the Kit's own prompts are not
    the person's. A prompt with only a picture is '' (it counts as a prompt)."""
    if d.get('type') != 'user' or d.get('isMeta') or d.get('isSidechain') or d.get('isCompactSummary') \
            or d.get('toolUseResult') is not None:
        return None
    c = (d.get('message') or {}).get('content')
    if has_result(c):
        return None
    t = clean(text_of(c))
    if NOTICE.match(t) or t.startswith(KIT_MARK):
        return None
    if not t and not (isinstance(c, list) and any(isinstance(b, dict) and b.get('type') != 'text' for b in c)):
        return None
    return t


def person_said(d):
    """The words of one conversation entry that the person typed as a prompt, else None (person_text()). A prompt typed
    while a turn runs is an attachment of type queued_command, with the time it was typed; Claude Code saves a
    claude-send and a task's end the same way, with another `origin` or `commandMode`."""
    a = d.get('attachment') if d.get('type') == 'attachment' else None
    if isinstance(a, dict):
        if a.get('type') != 'queued_command' or a.get('commandMode') not in (None, 'prompt'):
            return None
        d = {'type': 'user', 'isMeta': a.get('isMeta'), 'isSidechain': d.get('isSidechain'), 'origin': a.get('origin'),
             'message': {'content': a.get('prompt')}}
    if isinstance(d.get('origin'), dict) and d['origin'].get('kind') not in (None, 'human'):
        return None
    text = person_text(d)
    return None if text is None or text.startswith('[Request interrupted') else text


def message_in(d):
    """One conversation entry as a message that Claude got: (who, its words), or None for each other entry (a step, a
    tool's answer, a skill's text, a command) and for a check-in, which picks no level. Who: 'person', also for a prompt
    that the Kit typed in for them between turns; 'other', another session, the Kit or the end of a background task;
    'summary', Claude Code's own after it compacted the conversation."""
    if d.get('isSidechain'):
        return None
    a = d.get('attachment') if d.get('type') == 'attachment' else None
    if isinstance(a, dict):
        said = person_said(d)
        if said is not None:
            return 'person', said or '(a picture or a file, with no words)'
        # Claude Code runs no prompt hook for a task's end that has no origin, so it changed no level
        if a.get('type') != 'queued_command' or not (a.get('commandMode') in (None, 'prompt') or (
                a.get('commandMode') == 'task-notification' and isinstance(a.get('origin'), dict))):
            return None
        text = clean(text_of(a.get('prompt')))
        return ('other', text) if text and not text.startswith(CHECKIN) else None
    content = (d.get('message') or {}).get('content')
    if d.get('type') != 'user' or has_result(content):
        return None
    text = text_of(content).strip()
    t = clean(text)
    if d.get('isCompactSummary'):
        return 'summary', text
    if not t or t.startswith((CHECKIN, '[Request interrupted')):
        return None
    if not d.get('isMeta') and not NOTICE.match(t):
        return 'person', text
    kind = d['origin'].get('kind') if isinstance(d.get('origin'), dict) else None
    return ('other', t) if kind not in (None, 'human') or t.startswith(KIT_MARK) else None


def recent(path, prompt='', turns=6, each=600, last_reply=4000):
    """Last few user prompts, also those typed while a turn ran, and Claude
    replies. Claude's latest reply is kept nearly whole (start and end), since a
    bare "go" approves whatever it proposed, and plans usually sit at its top."""
    out = []
    try:
        with open(path) as f:
            lines = f.readlines()[-600:]
    except OSError:
        return ''
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('type') == 'attachment':
            t = person_said(e)
        elif e.get('type') in ('user', 'assistant') and not e.get('isMeta'):
            t = clean(text_of((e.get('message') or {}).get('content')))
        else:
            continue
        if not t or NOTICE.match(t):
            continue
        who = 'Claude' if e['type'] == 'assistant' else 'User'
        if out and out[-1][0] == who:
            out[-1][1].append(t)
        else:
            out.append((who, [t]))
    # The prompt being judged may already be saved; it is sent separately.
    if out and out[-1][0] == 'User' and clean(prompt) in out[-1][1]:
        said = out[-1][1]
        del said[len(said) - 1 - said[::-1].index(clean(prompt))]
        if not said:
            out.pop()
    out = [(w, '\n'.join(ts)) for w, ts in out[-turns:]]
    last = max((i for i, (w, _) in enumerate(out) if w == 'Claude'), default=-1)

    def trim(i, t):
        cap = last_reply if i == last else each
        if len(t) <= cap:
            return t
        head = cap * 5 // 8
        return t[:head] + '\n[...]\n' + t[-(cap - head):]
    return '\n\n'.join(f'{w}: {trim(i, t)}' for i, (w, t) in enumerate(out))


def model():
    """The model that picks the level: `model` in the state is a line (PICK_LINES), which follows each new model of it, or
    the id of an older model that the person picked."""
    return peek().get('model') or DEFAULT_MODEL


RANGE_LOGGED = []  # an effort_range that is not a range of levels: logged once in each run of the hook, for each key


def range_value(r):
    """(lo, hi) of an effort_range value {"min", "max"}, or None when it is not a range of levels: a field missing, a
    word that is not a level, or a min over the max."""
    if isinstance(r, dict) and r.get('min') in LEVELS and r.get('max') in LEVELS \
            and LEVELS.index(r['min']) <= LEVELS.index(r['max']):
        return r['min'], r['max']
    return None


OWN_RANGE, LEAD_RANGE, SETTINGS_RANGE = 'session range', "lead's range", 'range'  # whose range moved a pick, in the log


def leads_of(st, sid):
    """The sessions whose range this session has when it has none of its own, the nearest first: the leads above a
    builder (limit-hook.py leads(), the same way up as for the usage limit setting). [] for any other session."""
    return hook('limit-hook').leads(st, '', sid) if sid and st.get('builders') else []


def range_from(st, sid):
    """(lo, hi, where): the levels Auto effort may pick for this session, and the session that has that range: itself,
    a lead above it (leads_of()), or '' for the range in Settings. Looked up each time, so a change on a lead counts
    for its builders at once."""
    leads = leads_of(st, sid)
    for i, c in enumerate([sid] + leads if sid else []):
        r = ((st.get('sessions') or {}).get(c) or {}).get('effort_range')
        v = range_value(r)
        if v:
            return v + (c,)
        if r is not None and c not in RANGE_LOGGED:
            RANGE_LOGGED.append(c)
            log(f'error  {c} Levels Claude can pick: the session\'s effort_range {json.dumps(r)[:120]} is not a range '
                f'of levels, so Auto effort uses the range {"of its lead" if i < len(leads) else "in Settings"}')
    r = st.get('effort_range')
    v = range_value(r)
    if v:
        return v + ('',)
    if r is not None and '' not in RANGE_LOGGED:
        RANGE_LOGGED.append('')
        log(f'error  Levels Claude can pick: effort_range {json.dumps(r)[:120]} is not a range of levels, '
            f'so Auto effort uses every level')
    return LEVELS[0], LEVELS[-1], ''


def range_of(st=None, sid=None):
    """The levels Auto effort may pick for this session, and whose they are: (lo, hi, whose), whose is OWN_RANGE,
    LEAD_RANGE or SETTINGS_RANGE. The session's own range (`effort_range` in its record in the state file, set in the
    window's session detail or with claude-effort-range) replaces the Settings range for the session and for every
    agent it starts. A builder with none has its lead's, and so on up (range_from()). Else the Settings range:
    `effort_range` at the top of the state file (the Settings row "Levels Claude can pick"). No key: the next one; a
    value that is not a range of levels is logged once and the next one is used; at the end every level, low to max.
    It limits only the Kit's own picks (at a prompt, at 10, 25 and 50 steps, for an agent, for a prompt the Kit types
    in); a level the person picks can still be any level, and it is never passed on to a builder."""
    lo, hi, where = range_from(peek() if st is None else st, sid)
    return lo, hi, OWN_RANGE if where and where == sid else LEAD_RANGE if where else SETTINGS_RANGE


def level_range(st=None, sid=None):
    """The levels Auto effort may pick for this session: (lo, hi). See range_of()."""
    return range_of(st, sid)[:2]


def clamp(level, st=None, sid=None):
    """An Auto pick moved into the session's range (level_range()): under it, the lowest level of the range; over
    it, the highest. A word that is not a level stays as it is."""
    if level not in LEVELS:
        return level
    lo, hi = level_range(st, sid)
    return LEVELS[min(max(LEVELS.index(level), LEVELS.index(lo)), LEVELS.index(hi))]


def ranged_rules(system, st=None, sid=None):
    """The model's instructions for an effort pick (RULES, RECHECK): the same text at the full range, so the model
    test still holds; with a narrower range, one more line that names the levels it may pick."""
    lo, hi = level_range(st, sid)
    if (lo, hi) == (LEVELS[0], LEVELS[-1]):
        return system
    allowed = LEVELS[LEVELS.index(lo):LEVELS.index(hi) + 1]
    return system + (f'\n\nThe person lets you pick only these levels: {", ".join(allowed)}. '
                     f'Never answer with a level that is not in this list.')


def ranged(level, answer, st=None, sid=None):
    """The model's pick and its answer, moved into the session's range (clamp()). When the range changed the pick,
    the answer's reason says from which level and whose range it was, e.g. 'medium - Simple lookup [low->medium
    (range medium-xhigh)]', '(session range medium-xhigh)' for the session's own, or '(lead's range medium-xhigh)' for
    a builder that has its lead's, so the stored reason and the log line show both. (level, answer)."""
    to = clamp(level, st, sid)
    if to == level:
        return level, answer
    lo, hi, whose = range_of(st, sid)
    why = answer.split(' - ', 1)[1].strip() if ' - ' in answer else ''
    return to, f'{to} - {why + " " if why else ""}[{level}->{to} ({whose} {lo}-{hi})]'


MODEL_ID = re.compile(r'^claude-([a-z]+)-(\d+)(?:-(\d{1,2}))?(?:-\d{8})?$')


def picked_at(mid):
    """When the person picked this model in the menu, from the last "model set to" line in the log. None when there is no
    such line, or when it names another model."""
    last = None
    try:
        with open(LOG, encoding='utf-8', errors='replace') as f:
            for line in f:
                if ' model set to ' in line:
                    last = re.match(r'(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) app +model set to (\S+)$', line.rstrip()) or last
        return time.mktime(time.strptime(last.group(1), '%Y-%m-%d %H:%M:%S')) if last and last.group(2) == mid else None
    except (OSError, ValueError):
        return None


def follow_line(s, every):
    """Once on each Mac (`model_lines` in the state): the menu saved the exact id of each pick before it had the lines
    (PICK_LINES), so a pick of the newest model did not move to the next one. An id that was the newest of its line when
    the person picked it becomes the line. An id with a newer one on the list at that time was picked on purpose and
    stays. With no time in the log, the newest id now becomes the line, and so does claude-sonnet-5-5, the newest Sonnet
    until days before the lines came. Changes `s`, the state under its lock; returns the log line, or ''."""
    if s.get('model_lines'):
        return ''
    mid = s.get('model') or ''
    m = MODEL_ID.match(mid)
    line = m.group(1) if m else ''
    if line in PICK_LINES and not any(x['line'] == line for x in every):
        return ''  # a list that can't tell: the next one does
    s['model_lines'] = True
    if line not in PICK_LINES:
        return ''
    at = picked_at(mid)
    newer = [x for x in every if x['line'] == line and x['version'] > version_of(m)]
    if at is not None:
        then = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(at))
        newer = [x for x in newer if x['created'] <= then]
    when = 'when it was picked' if at is not None else 'now, and the log has no time of the pick'
    if newer and not (at is None and mid == 'claude-sonnet-5-5'):
        return f'app    model stays {mid}: a newer {line.capitalize()} was on the list {when}'
    s['model'] = line
    why = f'was the newest {line.capitalize()} {when}' if not newer else 'was the newest Sonnet until days before this move, and the log has no time of the pick'
    return f'app    model set to {line}: {mid} {why}'


def version_of(m):
    """[5, 6] from a MODEL_ID match."""
    return [int(m.group(2)), int(m.group(3) or 0)]


def list_models():
    """The models the API offers, newest first, saved to the state: the two newest Haiku and two newest Sonnet for
    "Model that picks the level" (`models`), and every model by its plain name for "Model for new sessions"
    (`model_list`, session-model.py). New ones show up here without an update. Then follow_line(), once."""
    import urllib.request
    h = sse().headers()
    h['anthropic-beta'] = 'oauth-2025-04-20'
    r = urllib.request.Request(sse().BASE + '/v1/models?limit=100', headers=h)
    found, every = {}, []
    for x in json.load(urllib.request.urlopen(r, timeout=15))['data']:
        m = MODEL_ID.match(x['id'])
        if not m:
            continue
        line, version = m.group(1), version_of(m)
        label = '%s %s' % (line.capitalize(), '.'.join(v for v in m.groups()[1:] if v))
        every.append({'id': x['id'], 'line': line, 'version': version, 'created': x.get('created_at') or '', 'label': label})
        if line in ('haiku', 'sonnet'):
            short = 'claude-%s-%s%s' % (line, m.group(2), '-' + m.group(3) if m.group(3) else '')
            found[short] = (line, version, label)
    every.sort(key=lambda x: (x['created'][:10], x['version']), reverse=True)
    out = []
    for fam in ('haiku', 'sonnet'):
        mine = sorted((v[1], k, v[2]) for k, v in found.items() if v[0] == fam)[::-1][:2]
        out += [{'id': k, 'label': label} for _, k, label in mine]
    with state() as s:
        s['models'] = out
        s['model_list'] = every
        s['models_at'] = time.time()
        moved = follow_line(s, every)
    if moved:
        log(moved)
    print(json.dumps(out))


AT_LIMIT = 'NO - skipped at the usage limit'


LIMIT_FOR = {}  # the session the side calls are for: {'sid', 'transcript', 'cse'}; empty for the account


def limit_for(sid=None, transcript=None, c=None):
    """Side calls from here on are for this session, so its own usage setting decides whether they wait."""
    LIMIT_FOR.clear()
    if sid:
        LIMIT_FOR.update(sid=sid, transcript=transcript, cse=c)


def at_limit():
    """True when the session the side call is for must wait under its usage setting, or, with no session, at
    the usage limit when no one chose usage credits (limit-hook.py): the Kit's own side calls to Claude are
    skipped then, so they spend nothing."""
    try:
        spec = importlib.util.spec_from_file_location('limit', os.path.join(HERE, 'limit-hook.py'))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m.held(LIMIT_FOR.get('sid'), LIMIT_FOR.get('transcript'), LIMIT_FOR.get('cse'))
    except Exception:
        return False


def judge(ask, system=RULES):
    if at_limit():
        return None, AT_LIMIT
    env = kit_env.clean_env(drop_prefixes=kit_env.SESSION_PREFIXES)
    env['EFFORT_JUDGE'] = '1'
    r = subprocess.run(
        [CLAUDE, '-p', '--model', model(), '--effort', 'low',
         '--no-session-persistence', '--strict-mcp-config', '--tools', '',
         '--settings', '{"disableAllHooks":true}', '--system-prompt', system, ask],
        capture_output=True, text=True, timeout=25, env=env, cwd='/tmp')
    answer = r.stdout.strip().splitlines()[0] if r.stdout.strip() else ''
    m = re.match(r'\W*(low|medium|high|xhigh|max)\b', answer, re.I)
    return (m.group(1).lower() if m else None), answer


# What turn_so_far() gives: the newest message's `uuid` and the `steps` since it, for the checkpoints; the newest request
# (`prompt`) and the `earlier` ones, newest first; and the work since the newest request (`calls`, `errors`, `work`).
Turn = namedtuple('Turn', 'uuid prompt earlier steps calls errors work')


def work_in(entries):
    """How many tool calls Claude made in these entries, how many failed, and a short account of that work."""
    calls, errors, work = 0, 0, []
    for e in entries:
        m = message_in(e)
        if m and m[0] == 'other':
            work.append('A message arrived, not from the user: ' + re.sub(r'\s+', ' ', m[1])[:300])
            continue
        content = (e.get('message') or {}).get('content')
        if not isinstance(content, list):
            continue
        for b in content:
            if not isinstance(b, dict):
                continue
            if b.get('type') == 'tool_use':
                calls += 1
                arg = json.dumps(b.get('input', {}), ensure_ascii=False)[:160]
                work.append(f'{calls}. {b.get("name")} {arg}')
            elif b.get('type') == 'text' and e.get('type') == 'assistant':
                work.append('Agent: ' + re.sub(r'\s+', ' ', b['text'])[:300])
            elif b.get('type') == 'tool_result' and b.get('is_error'):
                errors += 1
                work.append('   (that step failed)')
    text = '\n'.join(work)
    if len(text) > 6000:
        text = text[:1500] + '\n[...]\n' + text[-4500:]
    return calls, errors, text


def turn_so_far(path):
    """The work under way (a Turn), or None with no request in the conversation.
    The requests are what the person typed, from the newest back to the last one that started a turn: Claude takes a
    message typed while a turn runs in the middle of it, and the work of the earlier ones can still be under way. A
    message that is not the person's (message_in()) never takes the place of a request. With no request of the person,
    as in a builder that works for its lead, the request is the message that started the turn, or the summary of a
    compacted conversation, whichever is newer.
    The steps count from the newest message of any kind, as each one can have changed the level (on_prompt()). The order
    is the file's: a message has the time it was typed, not the time Claude took it."""
    try:
        with open(path) as f:
            lines = f.readlines()[-3000:]
    except OSError:
        return None
    entries = []
    for line in lines:
        try:
            entries.append(json.loads(line))
        except ValueError:
            pass
    newest = first = other = None
    requests = []
    for i in range(len(entries) - 1, -1, -1):
        m = message_in(entries[i])
        if not m:
            continue
        who, text = m
        newest = i if newest is None else newest
        started = entries[i]['type'] == 'user'
        if who == 'person':
            first = i if first is None else first
            requests.append(text)
            if started:
                break
        elif other is None and started and (who == 'summary' or not NOTICE.match(text)):
            other = i, text
    if not requests:
        if other is None:
            return None
        first, requests = other[0], [other[1]]
    calls, errors, work = work_in(entries[first + 1:])
    steps = calls if newest == first else work_in(entries[newest + 1:])[0]
    return Turn(entries[newest].get('uuid', ''), requests[0], requests[1:], steps, calls, errors, work)


ASK_CHARS = 3000  # of request text in a check partway through
EARLIER_CHARS = 1000  # of them, those that a long newest request leaves for the earlier ones


def request_words(turn):
    """The requests of a turn for the check partway through: the newest, then the earlier ones, in ASK_CHARS."""
    if not turn.earlier:
        return f'User request:\n{turn.prompt[:ASK_CHARS]}'
    left = ASK_CHARS - min(EARLIER_CHARS, sum(map(len, turn.earlier)))
    out = [turn.prompt[:left]]
    left = ASK_CHARS - len(out[0])
    for text in turn.earlier:
        if left <= 0:
            break
        out.append('- ' + text[:left])
        left -= len(text)
    return (f'User\'s newest request, sent while the agent worked:\n{out[0]}\n\n'
            'Earlier requests, newest first. Their work can still be under way: judge the rest of all the work, and not '
            'the newest request alone.\n' + '\n'.join(out[1:]))


def turn_runs(path, since=0):
    """Whether a turn runs in this conversation, so that a prompt that arrives now is one that Claude takes in the
    middle of it. Claude takes a queued message only after a step, so the last step decides. No turn runs after an
    answer that ends one, Claude Code's own mark of an end, an error or an interrupt, nor when a prompt has no step after
    it: that prompt starts a turn. A last step from before `since`, when this Claude Code started, is of a copy that
    stopped in the middle of its turn."""
    for raw in reversed(tail_bytes(path, ENDS_TAIL).split(b'\n') if path else []):
        try:
            d = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(d, dict) or d.get('isSidechain'):
            continue
        typ = d.get('type')
        msg = d.get('message') if isinstance(d.get('message'), dict) else {}
        if typ == 'system' and d.get('subtype') in TURN_ENDS:
            return False
        if typ == 'assistant':
            if msg.get('stop_reason') in END_STOPS or d.get('isApiErrorMessage'):
                return False
        elif typ != 'user':
            continue
        elif not has_result(msg.get('content')):
            m = message_in(d)
            if m and m[0] != 'summary' or text_of(msg.get('content')).startswith('[Request interrupted'):
                return False
            continue  # a skill's text, a command or a summary: the step before it decides
        return iso_time(d.get('timestamp')) >= since
    return False


def sse():
    spec = importlib.util.spec_from_file_location(
        'sse', os.path.join(HERE, 'set-session-effort.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Me(object):
    """This file as cards.py takes it: a loader can run it with no name in sys.modules."""
    def __getattr__(self, name):
        try:
            return globals()[name]
        except KeyError:
            raise AttributeError(name)


@functools.lru_cache(maxsize=1)
def cards():
    """The question cards on the person's screens (cards.py)."""
    spec = importlib.util.spec_from_file_location('cards', os.path.join(HERE, 'cards.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def send(sid, level):
    """Change the session's effort. Returns (status, text, request id); the id tells the kit's own changes
    apart from the person's on the server."""
    rid = str(uuid.uuid4())
    with state() as s:  # saved first, so a check that reads the server mid-send knows this change is the kit's
        x = s['sessions'].setdefault(sid, {})
        x['sent_id'] = rid
        x['ids'] = ((x.get('ids') or []) + [rid])[-IDS:]
    if DRY:
        return 200, 'dry: nothing sent', rid
    try:
        return (*sse().send(sid, level, rid), rid)
    except Exception as e:
        return 0, repr(e), rid


def live(sid):
    """The session as the server sees it right now, or {} when it can't be read."""
    try:
        return sse().session(sid)
    except Exception:
        return {}


def chat_status(sid):
    """The session's status from a read of that one session: 'active' or 'archived'. '' when the read fails or gives
    neither: the status is not known."""
    st = live(sid).get('status')
    return st if st in ('active', 'archived') else ''


def server_level(d):
    """(level, id of the latest change) in a session as the server sees it (live()); '' for what it does not have."""
    meta = (d or {}).get('external_metadata') or {}
    return meta.get('effort_level') or '', meta.get('effort_request_id') or ''


def known_ids(x):
    """The ids of the changes the Kit sent to a session or saw on the server before."""
    return set(x.get('ids') or []) | {x.get('seen_id'), x.get('sent_id')} - {None, ''}


TYPED_EFFORT = re.compile(r'<local-command-stdout>Set (?:effort level to (\w+)|model to .* with \W?(\w+)\W? effort)')


def typed_effort(path):
    """The last level the person set in the session itself, with /effort or in the picker of /model: (level, when), or
    ('', 0). Claude Code writes its answer to the command in the session's record, as a line of its own: a user line
    in a terminal, a system line (local_command) in the server's copy. /effort auto names no level, so it is none."""
    data = tail_bytes(path, ENDS_TAIL) if path else b''
    end = len(data)
    while True:
        i = data.rfind(b'<local-command-stdout>Set ', 0, end)
        if i < 0:
            return '', 0
        end = data.rfind(b'\n', 0, i) + 1
        stop = data.find(b'\n', i)
        try:
            d = json.loads(data[end:stop if stop >= 0 else len(data)])
        except ValueError:
            continue
        text = (d.get('message') or {}).get('content') if d.get('type') == 'user' else d.get('content')
        m = TYPED_EFFORT.match(text) if isinstance(text, str) else None  # a list: a tool's answer that quotes one
        if m and (m.group(1) or m.group(2)) in LEVELS:
            return m.group(1) or m.group(2), iso_time(d.get('timestamp'))


def by_hand(sid, why, d=None):
    """Whether the person picked this session's level themselves; if so the session goes to Manual and the level is
    returned, else ''. This is the only place that decides it, and it needs one of two proofs, for a level other than
    the one the kit set. A level that only differs proves nothing: a copy of the session can start at another one.
    1. A change on the server with an id the kit has never sent or seen: a pick in the Claude app. The server knows
    the moment they pick it; the session's own steps only show it once the step running then finishes, which can take
    minutes. The first look only notes the id: a change from before then (the kit's own from before it saved ids, or
    a level a reopened session left behind) isn't the person's. Every id is kept, not just the latest: a server read
    taken just before one of the kit's own sends still shows the kit's previous change, and by the time it's compared
    the state already holds the new one.
    2. The person's own /effort in the session (typed_effort()), since the session's process started, the kit's last
    change and the last one seen (`effort_at`). It needs no record on the server.
    `d`: the session as the server sees it, when it was read already."""
    level, rid = server_level(live(sid) if d is None else d)
    typed, typed_at = typed_effort((peek().get('sessions', {}).get(sid) or {}).get('transcript'))
    if not (level and rid) and not typed:
        return ''
    with state() as s:
        x = s['sessions'].setdefault(sid, {})
        pick, how = '', ''
        if level and rid:
            known = known_ids(x)
            if 'seen_id' in x and rid not in known:
                pick, how = level, 'in the Claude app'
            x['seen_id'] = rid
            if rid not in known:
                x['ids'] = ((x.get('ids') or []) + [rid])[-IDS:]
        if typed and typed_at > max(x.get('effort_at', 0), x.get('sent_at', 0), process_start(x.get('proc'))):
            pick, how = typed, 'with /effort'
            x['effort_at'] = typed_at
        hand = pick and pick != (x.get('sent') or x.get('level')) and not x.get('manual')
        if hand:
            x['manual'] = True
            x['level'] = pick
            log(f'manual {sid} set to {pick} by hand, {how}; leaving this session alone | {why}')
    return pick if hand else ''


def fetch_title(sid):
    """The session's name in the Claude app, for the app's menu."""
    try:
        d = sse().session(sid)
    except Exception as e:
        if getattr(e, 'code', 0) == 404:
            # deleted in the Claude app: take it off the menu
            with state() as s:
                s['sessions'].pop(sid, None)
        return
    with state() as s:
        renamed = took_title(s, sid, d.get('title'), d.get('connection_status') == 'connected')
        x = s['sessions'][sid]
        x['url'] = d.get('session_url') or x.get('url', '')
        x['title_at'] = time.time()
        whose = renamed and renamed_by(s, sid)
    if renamed:
        follow_lead(sid, renamed, whose)


def kit_titles(s, sid):
    """The titles the Kit gave session `sid` (state `s`): the name hook's (auto_names), and for a builder the one in its
    record and the earlier ones in `was` (builder.py)."""
    out = {(s.get('auto_names') or {}).get(sid)}
    for b in (s.get('builders') or {}).values():
        if b.get('cse') == sid:
            out |= {b.get('title')} | set(b.get('was') or [])
    return out - {None, ''}


LEAD_CHARS = 40  # a builder's title starts with its lead's title cut to this, so the work shows on a phone (builder.py)


def lead_start(lead_title):
    """"<lead title> · ", the lead's title on one line and cut to LEAD_CHARS: the start of its builders' titles
    (builder.py title_start()). '' with no title."""
    t = re.sub(r'\s+', ' ', lead_title or '').strip()
    if len(t) > LEAD_CHARS:
        t = t[:LEAD_CHARS - 1].rstrip() + '…'
    return t + ' · ' if t else ''


def builder_form(s, sid, title, leads=()):
    """(lead title, start, work) when session `sid` is a builder and `title` has the Kit's form for it, "<its lead's
    title, as lead_start() cuts it> · <work>", with its lead's current title, the one before it (`title_before`), the
    one in the builder's record, or one in `leads`; else None. Such a title counts as the Kit's, also when the lead or
    the person set it by hand (builder.py follow())."""
    title = (title or '').strip()
    for b in (s.get('builders') or {}).values():
        if b.get('cse') != sid or not b.get('lead'):
            continue
        x = (s.get('sessions') or {}).get(b['lead']) or {}
        for t in (*leads, x.get('title'), x.get('server_title'), x.get('title_before'), b.get('lead_title')):
            start = lead_start(t)
            if start and title.startswith(start) and title[len(start):].strip():
                return t, start, title[len(start):].strip()
    return None


def custom_title(transcript):
    """(title, by, when) of the name that Claude Code keeps for a conversation, or ('', '', 0). It writes the name and
    who gave it in custom-title.json, in the conversation's own folder: `remote` (renamed in the Claude app), `command`
    (/rename), `hook` (a hook's sessionTitle, so the name hook's), `model` (the session named itself), `carried` (from
    the conversation or the link before this one). The Claude app's automatic title and a title set through the
    sessions API (--title, the Kit's own renames) never come here. With no such file (an older Claude Code), the last
    custom-title line of the transcript, with `by` ''."""
    if not (transcript or '').endswith('.jsonl'):
        return '', '', 0
    cid, folder = os.path.basename(transcript)[:-len('.jsonl')], os.path.dirname(transcript)
    if os.path.basename(folder) == 'remote-control':  # <project>/<id>/remote-control/<id>.jsonl
        folder = os.path.dirname(os.path.dirname(folder))
    try:
        with open(os.path.join(folder, cid, 'custom-title.json')) as f:
            d = json.load(f)
        if isinstance(d, dict) and str(d.get('customTitle') or '').strip():
            return d['customTitle'].strip(), d.get('by') or '', iso_time(d.get('at')) or 0
    except (OSError, ValueError):
        pass
    last = ''
    try:
        with open(transcript, errors='replace') as f:
            for line in f:
                if '"custom-title"' in line:
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    if d.get('type') == 'custom-title':
                        last = str(d.get('customTitle') or '').strip() or last
    except OSError:
        pass
    return last, '', 0


TYPED_BY = ('remote', 'command')  # custom_title(): the person typed it, in the Claude app or with /rename
NOT_TYPED_BY = ('hook', 'model')  # a hook's name, or the session's own
TITLE_READS = 300  # seconds between two reads of a title, at most, for took_title() to know Claude Code ran all the time
TITLE_NEW = 600  # seconds after the first read of a session's title in which a new title is the app's automatic one


def possible_name(x):
    """The title in the session's record `x` that the person possibly typed, with no word from Claude Code (took_title()),
    while the server still shows it. In a record from before `title_read`, a title that changed once."""
    now = x.get('server_title') or ''
    maybe = x.get('possible_name') or (now if x.get('title_before') and not x.get('title_read') else '')
    return maybe if maybe and maybe == now else ''


def own_name(s, sid, transcript='', passed=''):
    """The name that the person gave session `sid`, or possibly gave it, else '': the only name the Kit never changes.
    This is the only place that decides it. `passed`: the name Claude Code gave the hook (session_title).
    1. The person typed it when Claude Code says so (custom_title(), TYPED_BY). A name typed in the Claude app ends when
    the server shows one of the Kit's at a later read: that one came after it.
    2. A name with no sure source (an older Claude Code, `carried`) counts as the person's, but not when the Kit gave it
    (kit_titles()) or it is the app's automatic title (`app_title`).
    3. A title that changed on the server when Claude Code possibly did not run (possible_name()).
    Never: the app's automatic title, a title from another session (claude-builder --title), and the Kit's own."""
    x = (s.get('sessions') or {}).get(sid) or {}
    kit = kit_titles(s, sid)
    title, by, at = custom_title(transcript or x.get('transcript'))
    title = title or (passed or '').strip()
    server = x.get('server_title') or ''
    if title and by in TYPED_BY:
        later = by == 'remote' and server != title and server in kit and (x.get('title_read') or 0) > at + 60
        return '' if later else title
    if title and by not in NOT_TYPED_BY and title not in kit and title != x.get('app_title'):
        return title
    maybe = possible_name(x)
    return '' if maybe in kit or (by in NOT_TYPED_BY and maybe == title) else maybe


def took_title(s, sid, title, on=False):
    """Under the state lock: `title` is session `sid`'s title on the server now (fetch_title(), track()), and `on` is
    whether its Claude Code is connected. Kept as its title, and as `server_title`, the last one read (the one before
    goes in `title_before`). Returns it when it is not the last one read and not one the Kit gave the session
    (kit_titles(), a builder's title in the Kit's form, builder_form(), or the "(old link)" of move()): a new title, so
    its builders follow. Else ''. A title the Kit set and the server does not show yet reads as no change.
    Who gave it (renamed_by()): Claude Code records a name that the person types while it runs (custom_title()). So a new
    title with no such record is the app's automatic one, which can come or change late (`app_title`), when Claude Code
    was connected at this read and at the one just before, or the session is new (TITLE_NEW). Else the person possibly
    typed it (`possible_name`)."""
    x = s['sessions'].setdefault(sid, {})
    title = (title or '').strip()
    x['title'] = title or x.get('title') or ''
    was = x.get('server_title')
    if not title:
        return ''
    maybe = possible_name(x)  # before `title_read`: a record from before it
    now = time.time()
    if not was:
        x['title_first'] = now
    sure = (on and x.get('title_on') and now - (x.get('title_read') or 0) <= TITLE_READS
            or now - (x.get('title_first') or 0) <= TITLE_NEW)
    x.update(server_title=title, title_read=now, title_on=bool(on))
    if title == was and title in (x.get('app_title'), x.get('possible_name')):
        return ''  # nothing new, as at most reads
    if was and title != was:
        x['title_before'] = was
    kits = title in kit_titles(s, sid) or title.endswith(' (old link)') or bool(builder_form(s, sid, title))
    x.pop('possible_name', None)
    if not kits and custom_title(x.get('transcript'))[0] != title:
        x['possible_name' if was and (maybe if title == was else not sure) else 'app_title'] = title
    return title if was and title != was and not kits else ''


def renamed_by(s, sid):
    """For the log: who gave session `sid` the new title that took_title() returned."""
    x = (s.get('sessions') or {}).get(sid) or {}
    if possible_name(x):
        return 'its title in the Claude app changed; the person possibly renamed it'
    if own_name(s, sid) == x.get('server_title'):
        return 'the person renamed it in the Claude app'
    return 'the Claude app gave it a new automatic title'


def follow_lead(sid, title, why):
    """Session `sid` has the new title `title` (`why`, for the log): when it leads a builder that is not done, each of
    its builders takes the new title before its work (builder.py follow()). The name hook (name-hook.py push()) and a
    new title in the Claude app (took_title()) both come here. Never raises."""
    if not any(b.get('lead') == sid and not b.get('done_at') for b in (peek().get('builders') or {}).values()):
        return
    try:
        builder_module().follow(sid, title, why)
    except Exception as e:
        log(f'builder follow {sid} "{title}": its builders could not take the new title: {e!r}'[:300])


def builder_module():
    spec = importlib.util.spec_from_file_location('builder', os.path.join(HERE, 'builder.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def check_builders():
    """The minute check's builder work (builder.py minute()): once, the records of builders a lead renamed by hand,
    then the small changes that are late, then the archive of each builder idle 4 h with nothing left. Only when the
    Kit started a builder or a small change is open. Never raises."""
    if not (peek().get('builders') or peek().get('small')):
        return
    try:
        builder_module().minute()
    except Exception as e:
        log(f'builder error  the minute check of the builders failed: {e!r}'[:300])


ASKS = """You read the last reply Claude wrote in a work session. Answer YES only when Claude can't go on \
without the person and asks them directly: a question they must answer, a plan waiting for their go-ahead, a \
choice it needs them to make, or a step only they can do (approve, sign in, test). Everything else is NO: a \
finished report or answer; an optional offer ("if you want, I can...", "want me to also...?"); a draft or \
result left for the person to send or use on their own; anything where the work is done whether or not they \
reply. If torn, answer NO. Answer YES or NO, then " - " and a reason of under 10 words."""


def last_reply(path):
    try:
        with open(path) as f:
            lines = f.readlines()[-400:]
    except OSError:
        return ''
    for line in reversed(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if e.get('type') == 'assistant':
            t = clean(text_of((e.get('message') or {}).get('content')))
            if t:
                return t
    return ''


NOTHING_NEEDED = re.compile(r'\b(nothing (is )?needed( from you)?|no action (is )?needed|nothing for you to do|no alert)\b', re.I)


def asks_you(text):
    """Whether the reply needs the person: plain signals first (a step marked needs you, a question at the end,
    "nothing needed"), the model only when they don't say. The caller keeps the answer per reply."""
    if not text:
        return False, 'no reply text'
    if '\U0001F534' in text:  # a status table row marked "needs you"
        return True, 'a step in the reply is marked as needing you'
    last = [l.strip() for l in text.strip().splitlines() if l.strip()][-1:]
    if last and last[0].rstrip('*_ ').endswith('?'):
        return True, 'the reply ends with a question to you'
    if NOTHING_NEEDED.search(text):
        return False, 'the reply says nothing is needed'
    t = text if len(text) <= 3000 else text[:1000] + '\n[...]\n' + text[-2000:]
    _, answer = judge(f'Last reply:\n{t}\n\nDoes it need the person?', ASKS)
    return answer.upper().startswith('YES'), answer.split(' - ', 1)[-1]


def on_screen():
    """When each session was on screen in the Claude app on this Mac: open in the app (its log's
    setFocusedSession lines) while the app was in front with the screen on. {sid: [(start, end), ...]}"""
    now = time.time()
    try:
        front = [(a, b or now) for a, b in json.load(open(FRONT))]
        with open(CLAUDE_LOG, 'rb') as f:
            f.seek(max(0, os.path.getsize(CLAUDE_LOG) - 3_000_000))
            text = f.read().decode('utf-8', 'replace')
    except (OSError, ValueError, TypeError):
        return {}
    marks = []  # (when, session open from then on, or None)
    for m in re.finditer(r'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) .*setFocusedSession: sessionId=(\S+)', text, re.M):
        sid = m.group(2)
        marks.append((time.mktime(time.strptime(m.group(1), '%Y-%m-%d %H:%M:%S')),
                      'cse_' + sid.split('_', 1)[1] if sid.startswith('session_') else None))
    shown = {}
    for (start, sid), (end, _) in zip(marks, marks[1:] + [(now, None)]):
        if sid:
            for a, b in front:
                if min(end, b) > max(start, a):
                    shown.setdefault(sid, []).append((max(start, a), min(end, b)))
    return shown


def seen_since(spans, iso):
    """On screen for a few seconds after the moment `iso` (the session's latest event)."""
    try:
        t = calendar.timegm(time.strptime(iso[:19], '%Y-%m-%dT%H:%M:%S'))  # the API's times are UTC
    except ValueError:
        return False
    return any(b - max(a, t) >= 3 for a, b in spans)


BG_QUIET = 900  # an unfinished agent whose transcript has not changed for this long, with no task of its own still open, died


def open_tasks():
    """The background tasks running now on this Mac, {session id: {task id, ...}}. A running background Bash
    command holds its output file (<tmp>/claude-<uid>/<project>/<session>/tasks/<task>.output) open; one that
    ended, or died with its session, does not. One lsof call, about 0.3 seconds."""
    try:
        out = subprocess.run(['/usr/sbin/lsof', '-nP', '-Fn'], capture_output=True, text=True, timeout=20).stdout
    except (OSError, subprocess.SubprocessError):
        return {}
    found = {}
    for sid, task in re.findall(r'^n/.*/claude-\d+/[^/\n]+/([0-9a-f-]{36})/tasks/(\w+)\.output$', out, re.M):
        found.setdefault(sid, set()).add(task)
    return found


ENDS_TAIL = 4 * 1024 * 1024  # bytes read back from the end of a record for the work that ended or started in it
TASK_END = re.compile(rb'<task-id>(\w+)</task-id>(?:(?!<task-id>).){0,800}?<status>(\w+)</status>')
TASK_STOP = re.compile(rb'"name":"TaskStop","input":\{"(?:task_id|shell_id)":"(\w+)"')
STAMP = re.compile(rb'"timestamp":"([^"]+)"')


def tail_bytes(path, size):
    """The last `size` bytes of a file, from the start of a line; b'' when it can't be read."""
    try:
        with open(path, 'rb') as f:
            f.seek(0, 2)
            end = f.tell()
            f.seek(max(0, end - size))
            data = f.read()
    except OSError:
        return b''
    return data if end <= size else data[data.find(b'\n') + 1:]


def ended_tasks(path, tail=ENDS_TAIL, data=None):
    """The background work a record tells has ended, {agent or task id: when}, from the end of the record (or `data`,
    that end already read). Claude Code tells a session (or the agent that started it) that an agent, a background
    command or a Monitor ended with a <task-notification> that has a <status> (completed, failed, killed), and TaskStop
    stops one. An agent that ends its own work is also marked `finished` in its meta.json; one that was stopped, or
    failed, is not."""
    out = {}
    for raw in (data if data is not None else tail_bytes(path, tail)).split(b'\n'):
        if b'<status>' not in raw and b'"TaskStop"' not in raw:
            continue
        ids = [m.group(1) for m in TASK_END.finditer(raw)] + [m.group(1) for m in TASK_STOP.finditer(raw)]
        if not ids:
            continue
        m = STAMP.search(raw)
        t = iso_time(m.group(1).decode()) if m else 0
        for i in ids:
            out[i.decode()] = max(out.get(i.decode(), 0), t)
    return out


END_STATUS = (b'completed', b'failed', b'killed', b'stopped')  # a <task-notification>'s <status> when its task ended
TOOL_ID = re.compile(rb'<tool-use-id>(\w+)</tool-use-id>')


def whole_lines(path, start, end):
    """The whole lines of a record between byte `start` and byte `end`: from the first line that starts at or after
    `start` to the last line that ends before `end` (the line after it can still be in the writing). (the lines, the
    byte where the next read starts)."""
    begin = max(0, start - 1)  # the byte before `start` shows whether a line starts there
    try:
        with open(path, 'rb') as f:
            f.seek(begin)
            data = f.read(max(0, end - begin))
    except OSError:
        return b'', start
    if start > 0:
        cut = data.find(b'\n')
        if cut < 0:
            return b'', start
        data, begin = data[cut + 1:], begin + cut + 1
    last = data.rfind(b'\n') + 1
    return data[:last], begin + last


def agent_ends(data):
    """When each agent ended, from whole lines `data` of a session's record: {the agent's id, and the tool_use_id of the
    Agent call that started it: the time of the first line that says it ended}. A <task-notification> with an END_STATUS
    says so, with the agent's id and the call's (a `stopped` one, for an agent that did not finish before its session's
    Claude Code ended, has only the agent's id); a TaskStop call says so with the agent's id. A line with no time of its
    own (Claude Code's copy of a request to the API) is left out."""
    out, times = {}, {}
    for rx in (TASK_END, TASK_STOP):
        for m in rx.finditer(data):
            if rx is TASK_END and m.group(2) not in END_STATUS:
                continue
            s = data.rfind(b'\n', 0, m.start()) + 1
            if s not in times:
                e = data.find(b'\n', s)
                t = STAMP.search(data, s, e if e >= 0 else len(data))
                times[s] = iso_time(t.group(1).decode()) if t else 0
            if not times[s]:
                continue
            ids = [m.group(1)]
            if rx is TASK_END:
                u = TOOL_ID.search(data, m.start(), m.end())
                ids += [u.group(1)] if u else []
            for i in ids:
                k = i.decode()
                out[k] = min(out.get(k) or times[s], times[s])
    return out


IS_ERROR = b'"is_error":true'  # a tool result that is an error, in a record's line


def call_errors(data):
    """The tool calls that got an error result, from whole lines `data` of a session's record: {tool_use_id: when}. An
    Agent call has one when its agent never started (another hook, the memory guard or the person refused the call), or
    when its agent started and then failed. A line with no time of its own (Claude Code's copy of a request to the API,
    which can be long) is left out."""
    out, i = {}, data.find(IS_ERROR)
    while i >= 0:
        s, e = data.rfind(b'\n', 0, i) + 1, data.find(b'\n', i)
        e = len(data) if e < 0 else e
        t = STAMP.search(data, s, e)
        try:
            d = json.loads(data[s:e]) if t else {}
        except ValueError:
            d = {}
        m = d.get('message')
        blocks = m.get('content') if isinstance(m, dict) else None
        for b in blocks if isinstance(blocks, list) else []:
            if isinstance(b, dict) and b.get('type') == 'tool_result' and b.get('is_error'):
                out.setdefault(b.get('tool_use_id'), iso_time(t.group(1).decode()))
        i = data.find(IS_ERROR, e)
    return out


def last_time(path, default=0):
    """When a record's newest entry was written, from the entry itself: a new copy of a session can write an agent's
    record again when it starts, which changes the file's time, not its entries'."""
    found = STAMP.findall(tail_bytes(path, 65536))
    return max((iso_time(t.decode()) for t in found), default=0) or default


def running_agents(tp, running, now=None, foreground=False):
    """The agents of a session (any kind, forks too) still at work: Claude Code marks an agent `finished` in its
    agent-<id>.meta.json (in agents_folder()) when it ends its work, and a foreground agent is part of the turn itself
    (counted only with `foreground`). One that was stopped (TaskStop) or failed is never marked finished: the session's record
    says it ended (ended_tasks()), and it is at work again only when its record changed after that (a SendMessage
    continued it). One whose record has not changed for BG_QUIET is alive only while a background task of its own
    still runs (it waits on that); else it died with its session. `running`: this session's open tasks, from
    open_tasks(), or a function that gives them, called only when an agent is quiet that long. [{'id', 'aid' (the
    agent's own id, as SendMessage takes it), 'path' (its record), 'what' (its description), 'start', 'changed'}], the
    oldest first. The window's Claude working group (background()), the progress check-ins (checkin.py) and the
    check before the Kit ends a session's copy (running_work()) all count agents this way."""
    now, out, ended = now or time.time(), [], None
    sub = agents_folder(tp)
    try:
        metas = [n for n in os.listdir(sub) if n.endswith('.meta.json')] if sub else []
    except OSError:
        metas = []
    for n in metas:
        meta = os.path.join(sub, n)
        path = meta[:-len('.meta.json')] + '.jsonl'
        try:
            m = json.load(open(meta))
            st = os.stat(path)
        except (OSError, ValueError):
            continue
        if m.get('finished') or (m.get('requestShape') == 'foreground' and not foreground):
            continue
        if now - st.st_mtime > BG_QUIET:
            if callable(running):
                running = running()
            try:
                text = open(path, 'rb').read() if running else b''
            except OSError:
                text = b''
            if not any(('"backgroundTaskId":"%s"' % t).encode() in text for t in running):
                continue
        aid = n[len('agent-'):-len('.meta.json')] if n.startswith('agent-') else n[:-len('.meta.json')]
        if ended is None:
            ended = ended_tasks(tp)
        if aid in ended and ended[aid] + 5 >= last_time(path, st.st_mtime):
            continue
        out.append({'id': n[:-len('.meta.json')], 'aid': aid, 'path': path, 'what': m.get('description') or '',
                    'start': getattr(st, 'st_birthtime', st.st_mtime), 'changed': st.st_mtime,
                    'fg': m.get('requestShape') == 'foreground'})
    return sorted(out, key=lambda a: a['start'])


def background(tp, running):
    """What a session still runs in the background after its turn: agents (any kind, forks too) that have not
    finished (running_agents()), and Bash commands its main thread sent to the background that still run. `running`:
    this session's open tasks, from open_tasks(). {'agents', 'bash', 'what' (the newest one's description), 'since'
    (the oldest one's start)}, or None. A Kit wait's model check runs outside the session and never counts."""
    if not tp.endswith('.jsonl'):
        return None
    now = time.time()
    items = [(a['start'], a['what']) for a in running_agents(tp, running, now)]  # (start, description)
    agents, bash = len(items), 0
    if running:  # Bash the main thread sent to the background; an agent's own count with the agent
        try:
            text = open(tp, 'rb').read()
        except OSError:
            text = b''
        for t in running:
            s = task_start(text, t)
            if s is None:
                continue
            bash += 1
            items.append((s['start'] or now, s['desc'] or 'Background command'))
    if not items:
        return None
    return {'agents': agents, 'bash': bash, 'what': max(items)[1], 'since': min(items)[0]}


def task_start(text, t):
    """Where a record (`text`, its bytes) started background task `t`, a Bash command sent to the background or a
    Monitor: the tool result names the task. {'start', 'entry' (the copy of the session that wrote it), 'desc' (the
    call's description), 'command', 'until' (when a Monitor stops by itself; 0 for a command)}, or None."""
    i = -1
    for key in ('"backgroundTaskId":"%s"' % t, '"taskId":"%s"' % t):
        i = text.find(key.encode())
        if i >= 0:
            break
    if i < 0:
        return None
    end = text.find(b'\n', i)
    out = {'start': 0, 'entry': '', 'desc': '', 'command': '', 'until': 0}
    try:
        d = json.loads(text[text.rfind(b'\n', 0, i) + 1:end if end >= 0 else len(text)])
        out['start'], out['entry'] = iso_time(d.get('timestamp')), d.get('entrypoint') or ''
        r = d.get('toolUseResult') if isinstance(d.get('toolUseResult'), dict) else {}
        if r.get('taskId') == t:  # a Monitor: it stops at its timeout, unless it was made to last
            out['until'] = float('inf') if r.get('persistent') else out['start'] + (r.get('timeoutMs') or 300000) / 1000
        use = next(b.get('tool_use_id') for b in d['message']['content'] if b.get('type') == 'tool_result')
        j = text.rfind(('"id":"%s"' % use).encode(), 0, i)
        if j >= 0:
            call = json.loads(text[text.rfind(b'\n', 0, j) + 1:text.find(b'\n', j)])
            inp = next(b['input'] for b in call['message']['content'] if b.get('type') == 'tool_use' and b.get('id') == use)
            out['desc'] = inp.get('description') or ''
            out['command'] = re.sub(r'\s+', ' ', inp.get('command') or '')[:160]
    except (ValueError, KeyError, TypeError, AttributeError, StopIteration):
        pass
    return out


# --- what ending a session's copy would end -------------------------------------------------------------------------

MONITOR_START = re.compile(rb'Monitor started \(task (\w+)')
COMMAND_START = re.compile(rb'"backgroundTaskId":"(\w+)"')
CD = re.compile(r'^\s*cd\s+("[^"]+"|\'[^\']+\'|[^\s;&|]+)\s*(?:&&|;)')


def hook(name):
    """Another of the Kit's hook modules, from this folder."""
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def record_facts(path):
    """What the end of a record says: {'time' (its newest entry), 'entry' (the copy of the session that wrote it: 'cli'
    for a copy the Kit starts, 'sdk-cli' for the server's), 'cwd', 'folder' (where its last command ran, from the
    `cd <folder>` it starts with), 'last' (its last step in a few words, as the progress check-ins write it), 'open'
    (that step had no result yet)}."""
    f = {'time': 0, 'entry': '', 'cwd': '', 'folder': '', 'last': '', 'open': False}
    calls, answered = [], set()
    for raw in tail_bytes(path, 1024 * 1024).split(b'\n'):
        if not raw.strip() or b'"api-request' in raw[:200]:
            continue
        try:
            x = json.loads(raw)
        except ValueError:
            continue
        if not isinstance(x, dict):
            continue
        f['time'] = max(f['time'], iso_time(x.get('timestamp')))
        f['entry'] = x.get('entrypoint') or f['entry']
        f['cwd'] = x.get('cwd') or f['cwd']
        content = (x.get('message') or {}).get('content') if isinstance(x.get('message'), dict) else None
        for b in content if isinstance(content, list) else []:
            if isinstance(b, dict) and b.get('type') == 'tool_use':
                calls.append(b)
            elif isinstance(b, dict) and b.get('type') == 'tool_result':
                answered.add(b.get('tool_use_id'))
    if calls:
        b = calls[-1]
        inp = b.get('input') if isinstance(b.get('input'), dict) else {}
        try:
            f['last'] = hook('checkin').step(str(b.get('name') or ''), inp)
        except Exception:
            f['last'] = str(b.get('name') or '')
        f['open'] = b.get('id') not in answered
        # an agent's commands each start in its own folder (an agent's shell does not keep a cd), so the folder its
        # last command named is the one it worked in
        bash = next((c for c in reversed(calls) if c.get('name') == 'Bash' and isinstance(c.get('input'), dict)), None)
        m = CD.match(str(bash['input'].get('command') or '')) if bash else None
        if m:
            f['folder'] = os.path.expanduser(m.group(1).strip('"\''))
    return f


def running_work(tp, now=None, tasks=None, entry=None, since=0):
    """What a session runs that would stop with its Claude Code: its agents still at work (running_agents(), as the
    window's Claude working group and the progress check-ins count them; foreground ones too), the Bash commands sent
    to the background that still run, and its Monitors that still watch. `tasks`: the session's background tasks that
    run now (open_tasks(), read here when None; False: none can be read, so a command counts while no record says it
    ended). Two copies of a session (the Kit's and the server's) write the same records: `entry` counts only what the
    copies of one kind wrote last ('cli' for a copy the Kit starts, 'sdk-cli' for the server's; a set for more than one
    kind), and `since`, the start of the copy, leaves out what an older copy left behind when it ended.
    {'agents': [...], 'commands': [...], 'monitors': [...]}; each item has 'id' (as SendMessage or TaskStop takes it),
    'what', 'start' and 'by' (the agent that started it, '' for the session), and an agent also 'path', 'cwd',
    'folder' and 'last' (record_facts())."""
    now = now or time.time()
    out = {'agents': [], 'commands': [], 'monitors': []}
    if not tp.endswith('.jsonl'):
        return out
    cid = os.path.basename(tp)[:-len('.jsonl')]
    if tasks is None:
        tasks = open_tasks().get(cid, set())
    kinds = {entry} if isinstance(entry, str) else set(entry or ())

    def fits(t, e):  # written by this copy, since it started
        return (not kinds or not e or e in kinds) and (not since or not t or t >= since - 5)
    agents = running_agents(tp, (lambda: tasks) if tasks is not False else set(), now, foreground=True)
    for a in agents:
        f = record_facts(a['path'])
        if fits(f['time'], f['entry']):
            out['agents'].append(dict(a, id=a['aid'], by='', cwd=f['cwd'], folder=f['folder'], last=f['last'], open=f['open']))
    # the records read for background commands and Monitors: the session's own, and those of its agents at work
    records = [('', tp)] + [(a['aid'], a['path']) for a in agents]
    seen = set()
    for by, p in records:
        tail = tail_bytes(p, ENDS_TAIL)
        if not tail:
            continue
        ended = ended_tasks(p, data=tail)
        found = [(m.group(1).decode(), 'monitors', tail) for m in MONITOR_START.finditer(tail)]  # each stops in 30 min
        if tasks is False:
            found += [(m.group(1).decode(), 'commands', tail) for m in COMMAND_START.finditer(tail)]
        elif tasks:  # what runs now (a command's file is open), named in a record as sent to the background: a
            whole = tail  # command in the turn has a file too. The whole record: a command can be older than its end
            if os.path.getsize(p) > len(tail):
                try:
                    whole = open(p, 'rb').read()
                except OSError:
                    pass
            found += [(t, 'commands', whole) for t in sorted(tasks) if ('"backgroundTaskId":"%s"' % t).encode() in whole]
        for t, kind, text in found:
            if t in seen or ((kind == 'monitors' or tasks is False) and t in ended):
                continue
            s = task_start(text, t)
            if s is None or not fits(s['start'], s['entry']):
                continue
            if kind == 'monitors' and now > s['until'] + 60:
                continue  # it stopped by itself at its timeout
            seen.add(t)
            out[kind].append({'id': t, 'what': s['desc'] or s['command'] or ('a Monitor' if kind == 'monitors' else 'a command'),
                              'start': s['start'], 'by': by})
    return out


def work_ids(work):
    return sorted(w['id'] for k in ('agents', 'commands', 'monitors') for w in (work or {}).get(k) or [])


def work_words(work):
    """The work in a log line: '1 agent (a1b2c3d4e5f6a7b8c "Build the order form"), 1 background command (b0c7bgbd8
    "Run the tests")'."""
    parts = []
    for key, one in (('agents', 'agent'), ('commands', 'background command'), ('monitors', 'Monitor')):
        items = (work or {}).get(key) or []
        if items:  # no quote or semicolon of a description: the Events page reads the line by them
            names = ', '.join('%s "%s"' % (w['id'], re.sub(r'\s+', ' ', w['what'])[:60].replace('"', "'").replace(';', ','))
                              for w in items[:6])
            parts.append('%d %s%s (%s%s)' % (len(items), one, '' if len(items) == 1 else 's', names, ', ...' if len(items) > 6 else ''))
    return ', '.join(parts) or 'nothing'


STOP_WHY = {
    'handover': "the server started its own copy of this session, which took the session over, so the Kit ended the "
                "copy it had started",
    'standdown': 'this session was taken over in another place, so the Kit ended the copy it had started',
    'archived': 'this session was archived, so the Kit ended its copy',
    'quit': "the Claude app quit and archived this session, which no longer reached the Kit's copy, so the Kit started "
            'that copy again',
    'halt': 'the Mac shut down, restarted or logged out',
    'bring-back': 'the Kit brought this session back for what it waited on, and its work had run %s, the most the '
                  'Kit waits for it',
}


def stopped_notice(work, why, at, waited=''):
    """What the session is told about work the Kit ended: each agent, background command and Monitor, with its id,
    what it did, where, and its last step, so the session can resume it (SendMessage) or start it again."""
    when = time.strftime('%-I:%M %p', time.localtime(at))
    reason = STOP_WHY.get(why, why)
    if '%s' in reason:
        reason = reason % (waited or '2 hours')
    lines = ['[Sttark Claude Kit] Work of this session stopped at %s: %s. These were still at work, and none of them '
             'runs now:' % (when, reason)]
    for a in work.get('agents') or []:
        line = '- Agent %s, "%s"' % (a['id'], a['what'] or 'an agent')
        where = a.get('folder') or a.get('cwd')
        if where:
            line += ', working in %s' % where
        if a.get('last'):
            line += '. Its last step%s: %s' % (', with no result yet' if a.get('open') else '', a['last'])
        lines.append(line + '. Its record keeps its work: to go on, send it a message with SendMessage (to: %s), or '
                            'start it again.' % a['id'])
    for c in work.get('commands') or []:
        lines.append('- Background command %s, "%s"%s: run it again if you still need it.' % (
            c['id'], c['what'], ' (started by agent %s)' % c['by'] if c.get('by') else ''))
    for m in work.get('monitors') or []:
        lines.append('- Monitor %s, "%s"%s: start it again if you still need the watch.' % (
            m['id'], m['what'], ' (started by agent %s)' % m['by'] if m.get('by') else ''))
    lines.append('Before you go on, look at what each one changed (for example git status in its folder). Then resume '
                 'or start again only what you still need, and say in your reply what stopped and what you did.')
    return '\n'.join(lines)


def note_stopped(cse, title, work, why, in_message=False):
    """The Kit ended a copy of a session while `work` ran in it: a `work kill` line in the log (the Events page shows
    it), and the list kept for the session's next prompt (take_stopped()); `in_message`: the Kit's own message that
    starts the session again says it already (wait.py bring_back())."""
    now = time.time()
    log(f'work   kill {cse} "{title}" {why}: {work_words(work)}; the session is told '
        + ("in the Kit's message" if in_message else 'at its next prompt'))
    if in_message:
        return
    with state() as s:
        x = s['sessions'].setdefault(cse, {})
        x['stopped'] = (x.get('stopped') or [])[-4:] + [{'at': now, 'why': why, 'ids': work_ids(work),
                                                          'text': stopped_notice(work, why, now)}]


STOPPED_DAYS = 14  # days a list of stopped work waits for the session's next prompt


def pending_stopped(cse):
    """What the session has not been told yet about work the Kit ended: the texts, oldest first."""
    x = (peek().get('sessions') or {}).get(cse) or {}
    return [n['text'] for n in x.get('stopped') or [] if time.time() - n.get('at', 0) < STOPPED_DAYS * 86400]


def take_stopped(cse, how, only=None):
    """The session gets the lists now (`how`: with its next prompt, or in the Kit's own message): they go, logged
    once each (`work told`). `only`: the texts it got (pending_stopped() read before), when a list may come meanwhile."""
    with state() as s:
        x = s['sessions'].get(cse) or {}
        every = x.pop('stopped', None) or []
        got = [n for n in every if time.time() - n.get('at', 0) < STOPPED_DAYS * 86400 and (only is None or n['text'] in only)]
        rest = [n for n in every if only is not None and n['text'] not in only]
        if rest:
            x['stopped'] = rest
        title = x.get('title') or ''
    for n in got:
        log(f'work   told {cse} "{title}" what stopped at {time.strftime("%-I:%M %p", time.localtime(n["at"]))} '
            f'({n["why"]}: {len(n.get("ids") or [])} item(s)), {how}')
    return [n['text'] for n in got]


REPLIED_DAYS = 14  # days a note of the person's own reply waits for the session's next prompt


def pending_replied(cse):
    """Notes of the person's own replies where the session watches (watch.py queue_note()) that it has not had yet:
    the texts, oldest first."""
    x = (peek().get('sessions') or {}).get(cse) or {}
    return [n['text'] for n in x.get('replied') or [] if time.time() - n.get('at', 0) < REPLIED_DAYS * 86400]


def take_replied(cse, how, only=None):
    """The session gets the notes now (`how`: with its next prompt, or in the Kit's own message): they go, logged once
    each (`watch  told`). `only`: the texts it got (pending_replied() read before), when a note may come meanwhile."""
    with state() as s:
        x = s['sessions'].get(cse) or {}
        every = x.pop('replied', None) or []
        got = [n for n in every if time.time() - n.get('at', 0) < REPLIED_DAYS * 86400 and (only is None or n['text'] in only)]
        rest = [n for n in every if only is not None and n['text'] not in only]
        if rest:
            x['replied'] = rest
    for n in got:
        log(f'watch  told {cse} "{n.get("title") or ""}" of your reply {n.get("where") or "where it watches"}, {how}')
    return [n['text'] for n in got]


def kit_copy_re(cid):
    """The Kit's own copy of conversation `cid` in a command line: `--resume <cid>` (start_screen()), or
    `--session-id <cid>`, the first copy of a builder from before builders ran on the server (claude-builder started
    it as a Kit copy), which can still run until its next restart."""
    return re.compile(r'--(?:resume|session-id) ' + re.escape(cid or '-') + r'(\s|$)')


def copies(cse, cid, rows=None):
    """The Claude Code processes that run a session now, {pid: kind}: 'server' (the server's child for it, with
    --sdk-url .../sessions/<cse> or --session-id <cse>), 'kit' (the Kit's copy in a kit- screen: kit_copy_re()), or
    'other' (another process that Claude Code's own list of running sessions, ~/.claude/sessions/<pid>.json, names
    for it)."""
    rows = rows if rows is not None else ps_rows()
    srv = re.compile(r'(--sdk-url \S+/v1/code/sessions/|--session-id )' + re.escape(cse or '-') + r'(\s|$)')
    kit = kit_copy_re(cid)
    out = {}
    for pid, _, command in rows:
        if is_claude(command) and cse and srv.search(command):
            out[pid] = 'server'
        elif is_claude(command) and cid and kit.search(command):
            out[pid] = 'kit'
    live = {pid for pid, _, _ in rows}
    for f in glob.glob(os.path.join(CLAUDE_DIR, 'sessions', '*.json')):
        try:
            d = json.load(open(f))
            pid = int(d.get('pid') or 0)
        except (OSError, ValueError, TypeError):
            continue
        if cid and d.get('sessionId') == cid and pid in live and pid not in out:
            out[pid] = 'other'
    return out


def started(pids):
    """When each process started, {pid: Unix time}, from one ps call."""
    if not pids:
        return {}
    out = {}
    text = subprocess.run(['ps', '-o', 'pid=,lstart=', '-p', ','.join(map(str, pids))], capture_output=True,
                          encoding='utf-8', errors='replace').stdout
    for line in text.splitlines():
        parts = line.split(None, 1)
        try:
            out[int(parts[0])] = time.mktime(time.strptime(parts[1].strip(), '%a %b %d %H:%M:%S %Y'))
        except (IndexError, ValueError):
            pass
    return out


COPY_ENTRY = {'kit': 'cli', 'server': 'sdk-cli'}  # what a copy writes in its records' `entrypoint`
APP_ENTRY = ('claude-desktop', 'claude-desktop-3p')  # `entrypoint` in the record of a copy that the Claude app runs


def app_conversations():
    """The conversations that Claude Code's own records (~/.claude/sessions) name for copies that the Claude app runs, or
    ran: a quick look, before app_copies() checks the processes of one."""
    out = set()
    for f in glob.glob(os.path.join(CLAUDE_DIR, 'sessions', '*.json')):
        d = copy_record(os.path.basename(f)[:-len('.json')])
        if d.get('entrypoint') in APP_ENTRY and d.get('sessionId'):
            out.add(d['sessionId'])
    return out


def app_copies(cid, rows=None):
    """The process ids of the copies of conversation `cid` that the Claude app itself runs (a session started under This
    computer, or opened there): 'other' in copies(), with the app's entrypoint in Claude Code's own record. Not a copy
    in a terminal: the person has that one open. A record can outlive its process, and its id can be another program's
    by then: that one is no Claude Code, or started after the record was made."""
    rows = rows if rows is not None else ps_rows()
    cmd = {pid: command for pid, _, command in rows}
    out = [pid for pid, kind in copies('', cid, rows).items() if kind == 'other'
           and copy_record(pid).get('entrypoint') in APP_ENTRY and 'claude' in cmd.get(pid, '').lower()]
    begun = started(out)
    return sorted(pid for pid in out
                  if begun.get(pid, 0) <= float(copy_record(pid).get('startedAt') or 9e15) / 1000 + 5)


def record_link(pid):
    """The link that Claude Code's own record of a copy names (copy_record(): bridgeSessionId), as cse_; '' with none. A
    copy in a screen that lost its link names none after about 15 seconds, and keeps it through a loss of the network.
    A copy in the Claude app keeps the name of a link that it lost."""
    b = str(copy_record(pid).get('bridgeSessionId') or '')
    return 'cse_' + b.split('_', 1)[1] if b.startswith('session_') else b


def app_has(cse, cid, rows, now):
    """Whether the Claude app runs a copy of conversation `cid` (app_copies()) on link `cse`: its record names the link,
    or it started at most APP_LINK seconds ago and can still connect."""
    pids = app_copies(cid, rows)
    return any(record_link(p) == cse for p in pids) or any(now - t < APP_LINK for t in started(pids).values())


def app_took(cse, a, cid, rows, now):
    """Whether the Claude app took link `cse` from the Kit's copy, also when that copy's screen does not show it
    (stood_down()): a question hides the line with /rc failed, and much output moves the message out of the screen. Sure
    from Claude Code's own records: the one of the Kit's copy names no link, LINK_LOST after its start, and the one of a
    copy in the app names `cse`."""
    if now - a.get('at', 0) < LINK_LOST:
        return False
    kits = [p for p, kind in copies('', cid, rows).items() if kind == 'kit']
    return (bool(kits) and all(copy_record(p) and not record_link(p) for p in kits)
            and any(record_link(p) == cse for p in app_copies(cid, rows)))


def app_turn(pids):
    """Whether a turn runs in one of these copies of the Claude app: Claude Code's own record says that it is not idle,
    or that it waits on the person (they can answer it in the app). A record with no status can't say, so it counts as
    a turn: the Kit never ends a copy while one may run."""
    return any(copy_state(p) != ('idle', '') for p in pids)


def end_app_copy(cse, cid, title, pids):
    """End the Claude app's copies `pids` of a session before the Kit starts its own, so the session has one copy: with
    end_copy(), which never archives it. Two copies on one link lose it: when the app quits, its copy ends by itself,
    and Claude Code then archives the session when that copy holds the link. The caller looked first that no turn runs
    in them (app_turn()). False when one still runs."""
    if not pids:
        return True
    ok = gone(end_copy(pids))
    log(f'keep   {cse} "{title}" ' + ('ended its copy in the Claude app' if ok else 'could not end its copy in the Claude app')
        + f' (process {", ".join(map(str, pids))}), so it runs in one copy: the Kit starts its own')
    return ok


def app_lets_go(cse, cid, title, tp, rec, rows, dry=False):
    """keep(), before it starts a copy of its own: True when the Claude app runs no copy of the session any more. An
    idle one is ended (end_app_copy()). While its turn, agents, background commands or Monitors run, the Kit waits and
    starts nothing: logged once, and again when what works changes (`app_waits` in `rec`)."""
    pids = app_copies(cid, rows)
    words = ''
    if pids:
        try:
            work = copy_work(tp, cse, 'other', rows)[0]
            words = 'its turn runs' if app_turn(pids) else work_words(work) if work_ids(work) else ''
        except Exception as e:
            words = f'what runs in it can\'t be read: {e!r}'[:160]
    if dry:
        if pids:
            print(f'would wait for {cse} "{title}" in the Claude app: {words}' if words
                  else f'would end the copy of {cse} "{title}" in the Claude app')
        return not words
    if words:
        if rec.get('app_waits') != words:
            log(f'keep   {cse} "{title}" runs in the Claude app, and its copy there works ({words}); the Kit starts '
                'none of its own until it ends')
            rec['app_waits'] = words
        return False
    rec.pop('app_waits', None)
    return end_app_copy(cse, cid, title, pids)


def copy_work(tp, cse='', which=None, rows=None, tasks=None):
    """What would stop if the Kit ended a session's copy now (running_work()): of the Kit's own copy (`which` 'kit'),
    the server's ('server'), or every copy that runs it (None), from when the oldest of them started, and only what
    the copies that run now wrote (a copy that ended, say at a handover, left records that look busy for a while).
    Nothing when no such copy runs. ({work}, {pid: kind} of those copies)."""
    cid = os.path.basename(tp)[:-len('.jsonl')] if tp.endswith('.jsonl') else ''
    procs = {p: k for p, k in copies(cse, cid, rows).items() if which in (None, k)}
    if not procs:
        return {'agents': [], 'commands': [], 'monitors': []}, procs
    since = min(started(list(procs)).values() or [0])
    kinds = set() if 'other' in procs.values() else {COPY_ENTRY[k] for k in procs.values()}
    return running_work(tp, tasks=tasks, entry=kinds, since=since), procs


class ShortList(Exception):
    """A page of the list of sessions came back with no list in it: the read failed."""


def list_chats(query='', pages=5):
    """The account's Claude Code chats, newest first, as the server lists them, at most `pages` pages of 100:
    (chats, more). `query` selects them, as 'statuses=archived'. `more`: the last page read names a next one, so the
    account has chats that are not in `chats`. A page with no `data` (an error body, or another shape) raises
    ShortList, so no reader takes a part of the list for all of it; an empty `data` is a page with no chats. A chat
    that is not in `chats` is not known: only a `status` in the list says that a chat is archived."""
    out, cursor = [], ''
    for n in range(pages):
        d = api('GET', 'https://api.anthropic.com/v1/code/sessions?' + (query + '&' if query else '') + 'limit=100'
                + (f'&cursor={cursor}' if cursor else ''))
        if not isinstance(d, dict) or 'data' not in d or not isinstance(d['data'] or [], list):
            raise ShortList(f'page {n + 1} has no sessions: {json.dumps(d)[:120]}')
        out += d['data'] or []
        cursor = d.get('next_cursor')
        if not cursor:
            break
    return out, bool(cursor)


def open_chats(pages=3):
    """The account's Claude Code chats that are not archived, newest first: the same short list the Claude app reads
    (statuses active and paused). One small request in most cases, so the Kit can read it every few seconds.
    STTARK_ARCHIVED_TEST: a JSON file {"sessions": [...]} in place of Claude's list, as for --archived."""
    test = os.environ.get('STTARK_ARCHIVED_TEST')
    if test:
        with open(test) as f:
            return [c for c in json.load(f).get('sessions') or [] if c.get('status') in ('active', 'paused')]
    return list_chats('statuses=active&statuses=paused', pages)[0]


LIST_WAIT_MAX = 600  # the longest wait after failed reads of the list, in seconds


def app_list():
    """The sessions the Claude app lists (not archived, and not a run of a scheduled task, which the app shows
    under Scheduled), newest first, for the Kit window. Saved as app_list in the state file; kept as it was when
    the list can't be read. After a failed read (too many requests, no network, or a page with no list of sessions:
    list_chats()) every reader on this Mac waits:
    the wait is in the state file (app_list_wait), honors Retry-After and grows to LIST_WAIT_MAX. Only the first
    failure of a run of them is logged."""
    now = time.time()
    wait = peek().get('app_list_wait') or {}
    if now < wait.get('until', 0):
        return
    try:
        chats = open_chats()
    except Exception as e:
        fails = wait.get('fails', 0) + 1
        after = 0
        try:
            after = int((getattr(e, 'headers', None) or {}).get('Retry-After') or 0)
        except (TypeError, ValueError):
            after = 0
        secs = min(LIST_WAIT_MAX, max(after, 30 * 2 ** (fails - 1)))
        with state() as s:
            s['app_list_wait'] = {'until': now + secs, 'fails': fails}
        if fails == 1:
            log(f'error  app list: {e!r}'[:160] + f'; next read in {secs} s, then less often until it works')
        return
    keep = []
    for c in chats:
        tags = c.get('tags') or []
        if c.get('status') == 'archived' or c.get('trigger_id') or any(t.startswith('routine') for t in tags):
            continue
        keep.append({'id': c['id'], 'title': c.get('title') or '', 'bucket': c.get('status_bucket') or '',
                     'last': c.get('last_event_at') or '', 'unread': bool(c.get('unread')),
                     'level': (c.get('external_metadata') or {}).get('effort_level') or ''})
    old = peek().get('app_list') or {}
    # write only when something changed (or once a minute, to show the list is fresh): every write makes the
    # window and the menu reload
    if not wait and old.get('sessions') == keep and now - old.get('at', 0) < 60:
        return
    with state() as s:
        if wait.get('fails'):
            log(f'app    app list: read works again after {wait["fails"]} failed read(s)')
        s.pop('app_list_wait', None)
        s['app_list'] = {'at': now, 'sessions': keep}


def track():
    """Every minute, from the app: which recent sessions are waiting on you. A session waits on you when it's
    blocked on you (asking a question or a permission), or when its finished reply asks you to answer or
    decide something (judged once per reply). Archived sessions, replies that need nothing, and sessions
    you've opened or had on screen since Claude last wrote don't count.
    Saved as x['app'] for the menu's Waiting on you section and its notices. First, the ends of agents that no event
    of their session told (close_agents()); last, the builders' check (check_builders())."""
    try:
        close_agents()
    except Exception as e:  # never stop the minute check for this
        log(f'error  the ends of agents could not be read: {e!r}')
    cutoff = time.time() - 86400
    app_list()
    sessions = peek().get('sessions', {})
    shown = on_screen()
    running = open_tasks()
    ids = [sid for sid, x in sessions.items() if x.get('at', 0) > cutoff]
    for sid in ids:
        tp = sessions.get(sid, {}).get('transcript', '')
        bg = background(tp, running.get(os.path.basename(tp)[:-len('.jsonl')], set()))
        try:
            d = sse().session(sid)
        except Exception as e:
            if getattr(e, 'code', 0) == 404:
                with state() as s:
                    s['sessions'].pop(sid, None)
            continue
        old = sessions.get(sid, {}).get('app', {})
        bucket, last = d.get('status_bucket'), d.get('last_event_at') or ''
        working = bucket == 'working' or d.get('worker_status') == 'running'
        archived = d.get('status') == 'archived'
        needs, why, judged = False, '', last
        # opened on any device (the Claude app's own record), or seen on this Mac's screen since Claude last wrote
        seen = not d.get('unread') or seen_since(shown.get(sid, []), last)
        # once you open a session it stops waiting on you, even if it's still asking, until Claude writes again
        if not archived and not working and not seen:
            if bucket == 'blocked':
                needs, why = True, 'waiting on your answer or permission'
            elif bg:  # its agents still work: the reply is judged once they finish
                judged = old.get('judged', '')
            else:
                ask = ((d.get('post_turn_summary') or {}).get('needs_action') or '').strip()
                if old.get('judged') == last:  # this reply was already judged
                    needs, why = old.get('needs', False), old.get('why', '')
                elif ask:  # the server's own summary of the turn says what the person must do
                    needs, why = True, ask[:200]
                else:
                    limit_for(os.path.basename(tp)[:-6] if tp.endswith('.jsonl') else None, tp, sid)
                    needs, why = asks_you(last_reply(tp))
                    limit_for()
        # not opened: Claude finished, and you haven't opened it or had it on screen since
        # (a session whose agents still work isn't finished: it shows as Claude working)
        unseen = not seen and not archived and not working and not bg
        info = {'title': d.get('title') or '', 'url': d.get('session_url') or '', 'working': working, 'unseen': unseen,
                'background': bg if bg and not archived else None,
                'archived': archived, 'unread': bool(d.get('unread')), 'seen': seen, 'needs': needs, 'why': why,
                'judged': judged, 'last_event_at': last, 'checked': time.time()}
        with state() as s:
            renamed = took_title(s, sid, info['title'], d.get('connection_status') == 'connected')
            whose = renamed and renamed_by(s, sid)
            s['sessions'][sid]['app'] = info
        if renamed:
            follow_lead(sid, renamed, whose)
        by_hand(sid, 'seen on the server', d)
    check_builders()


KEEP_MAX = 30  # chats kept running at once; a `claude rc` server takes 32 by default
KEEP_RETRY = 180  # seconds before waking the same chat again
ASK_WAIT = 120  # seconds a Kit copy may show a question nobody can answer before the Kit tells the person
ASK_WINDOW = 3600  # seconds after a copy's start in which keep() looks for such a question in its screen
KEEP_MOVE = 2  # wakes that bring no process before the chat is started on its own (an unarchived one goes right away); also the wakes a chat that ran on its own gets after a restart before it is started on its own again
KEEP_PAUSE = 1800  # after a chat can't be started either way, seconds before trying again
KEEP_HALT = 180  # seconds after halt_copies() (the Mac shuts down) in which keep() starts and wakes nothing
KEEP_FEWER = 2  # a read of the list looks incomplete when the last complete read had more than this many times its chats
KEEP_SETTLE = 600  # seconds a count that low must last before it is the count of a complete read (chats were deleted)
KEEP_ASK = 120  # seconds before keep() reads again a session that the list calls archived and its own read does not
KEEP_FORGET = 86400  # seconds a chat's wakes are remembered while the list does not show it
KEEP_EMPTY = 30  # seconds after the server made its own first session before the Kit archives it, so its copy is connected
KEEP_QUITS = 10  # times the Claude app ended that keep() remembers (app_quits())
QUIT_CLOCK = 2  # seconds that this Mac's clock and the one of Claude's server may differ
QUIT_AFTER = 30  # seconds that the Claude app takes at most to quit, from its line in its log until its copies ended
QUIT_GAP = 60  # its process alone says when it quit when two checks of it are at most this many seconds apart
EXIT_MARK = 5  # seconds before its archive in which Claude Code that ends writes its worker_shutting_down event
END_WAIT = 2  # seconds that the tools and MCP servers of a copy get to end after SIGTERM, before SIGKILL (end_copy())
QUIT_WAIT = 600  # seconds the Kit waits at most for the turn and the agents of a copy that lost its link at a quit
LINK_LOST = 30  # seconds after which Claude Code's record of a copy names no link when the copy lost it (about 15)
APP_LINK = 30  # seconds a copy that the Claude app starts may take to connect to its link
TRIGGERS = 'https://api.anthropic.com/v1/code/triggers'


def processes():
    return subprocess.run(['ps', '-axo', 'command'], capture_output=True, encoding='utf-8', errors='replace').stdout


def server_chats(ps):
    """The chats this Mac's Remote Control server is running now: {cse id: True}, or None with no server."""
    if not re.search(r'claude (rc|remote-control)( |$)', ps, re.M):
        return None
    return {m: True for m in re.findall(r'--sdk-url \S+/v1/code/sessions/(cse_\w+)', ps)}


def api(method, url, body=None, beta=None):
    import urllib.request
    h = sse().headers()
    if beta:
        h['anthropic-beta'] = beta
    r = urllib.request.Request(url, data=None if body is None else json.dumps(body).encode(), method=method, headers=h)
    with urllib.request.urlopen(r, timeout=20) as resp:
        return json.load(resp)


def all_chats(pages=5):
    """The account's recent Claude Code chats, newest first, as the server lists them (`GET /v1/code/sessions`), and
    whether the account has more than these: (chats, more), as list_chats()."""
    return list_chats(pages=pages)


def screen_ids(name):
    """Every screen with this exact name, as <pid>.<name>. `screen -S <name>` acts on none of them when two have the
    name ("There are several suitable screens"), so a second copy of a chat could never be quit by its name."""
    try:
        out = subprocess.run(['/usr/bin/screen', '-ls'], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        return []
    return re.findall(r'^\s*(\d+\.' + re.escape(name) + r')\s', out, re.M)


def ps_rows():
    """[(pid, parent pid, command)] of every process."""
    out = subprocess.run(['ps', '-axww', '-o', 'pid=,ppid=,command='], capture_output=True, encoding='utf-8', errors='replace').stdout
    rows = []
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            rows.append((int(parts[0]), int(parts[1]), parts[2] if len(parts) > 2 else ''))
    return rows


def is_claude(command):
    """Whether a process is Claude Code: its program is named claude, or is one of its version files."""
    prog = (command.split() or [''])[0]
    return os.path.basename(prog) == 'claude' or '/claude/versions/' in prog


def end_copy(pids, rows=None):
    """End the Claude Code processes `pids` (and what runs under them) without letting any archive its chat. Claude
    Code archives a Remote Control chat when it ends on its own (a hang-up, SIGTERM, /exit), and only the person
    archives a session. SIGKILL runs none of its exit steps, so the chat stays in the person's list as it is.
    The order keeps each other end away from it, also on a busy Mac where time passes between two steps:
    1. Claude Code itself, SIGKILL. Were the shell or login of its screen first, the system would close the terminal
       and send it a hang-up; were its tools first, it would see them end and could record a step that failed. In a
       screen that has not started it yet, the shell counts as Claude Code: it becomes it, under the same pid, and
       would go on to that when what it runs now ended first.
    2. Once it is gone, what ran under it (its tools and MCP servers), SIGTERM so they end cleanly, and SIGKILL for one
       that still runs after END_WAIT seconds, so none stays behind.
    3. What it ran in (a shell, the screen's login), the deepest first.
    Returns the pids that got SIGKILL in 1 and 3."""
    rows = rows if rows is not None else ps_rows()
    kids, cmd = {}, {}
    for pid, ppid, command in rows:
        kids.setdefault(ppid, []).append(pid)
        cmd[pid] = command

    def tree(tops):  # with all that runs under them, a parent before its children
        out, todo = [], list(tops)
        while todo:
            p = todo.pop(0)
            if p in out or p <= 1 or p == os.getpid():
                continue
            out.append(p)
            todo += kids.get(p, [])
        return out

    def send(group, sig):
        for p in group:
            try:
                os.kill(p, sig)
            except OSError:
                pass

    claude = []
    for top in pids:
        runs = [p for p in tree([top]) if is_claude(cmd.get(p, ''))]
        login = os.path.basename((cmd.get(top, '').split() or [''])[0]) == 'login'
        claude += runs or (kids.get(top, []) if login else [top])
    under = [p for p in tree(claude) if p not in claude]
    around = [p for p in reversed(tree(pids)) if p not in claude and p not in under]
    send(claude, signal.SIGKILL)
    if under:
        gone(claude)
        send(under, signal.SIGTERM)
        if not gone(under, END_WAIT):
            send(under, signal.SIGKILL)
    send(around, signal.SIGKILL)
    return claude + around


def gone(pids, wait=5):
    """Wait up to `wait` seconds for `pids` to end (a zombie counts as ended); True when all did."""
    for _ in range(int(wait * 4) + 1):
        out = subprocess.run(['ps', '-o', 'pid=,stat=', '-p', ','.join(map(str, pids))], capture_output=True,
                             encoding='utf-8', errors='replace').stdout if pids else ''
        if not [l for l in out.splitlines() if l.split()[1:2] and not l.split()[1].startswith('Z')]:
            return True
        time.sleep(0.25)
    return False


def quit_screen(name):
    """Quit every screen with this name: the Kit's copy of a chat, and any second copy of it. The chat's Claude Code
    is ended first with end_copy(), so the chat is never archived: the hang-up a screen sends as it quits would make
    Claude Code archive it."""
    ids = screen_ids(name)
    if not ids:
        return
    rows = ps_rows()
    killed = []
    for sid in ids:
        spid = int(sid.split('.', 1)[0])
        killed += end_copy([pid for pid, ppid, _ in rows if ppid == spid], rows)  # its window's process and below
    gone(killed)
    for sid in ids:
        subprocess.run(['/usr/bin/screen', '-S', sid, '-X', 'quit'], capture_output=True)


def end_kit_copy(cse, a, name):
    """keep(): quit the Kit's own copy of a chat (quit_screen()), and give what was at work in that copy when it
    ended (copy_work(): its agents, background commands and Monitors, only the ones that copy runs), or None."""
    try:
        work = copy_work(a.get('transcript') or '', cse, 'kit')[0]
    except Exception as e:
        work = None
        log(f'error  {cse} could not read what runs in the Kit\'s copy before it ends: {e!r}'[:300])
    quit_screen(name)
    return work if work_ids(work) else None


def end_server_copy(sid, wait=10):
    """End the copy of chat `sid` that this Mac's Remote Control server runs (its child with `--sdk-url
    .../sessions/<sid>`, or `--session-id <sid>`), without archiving the chat: with end_copy(). The server counts
    the copy as failed, not completed, and archives only completed ones. True when none runs now."""
    rows = ps_rows()
    pat = re.compile(r'(--sdk-url \S+/v1/code/sessions/|--session-id )' + re.escape(sid) + r'(\s|$)')
    pids = [pid for pid, _, command in rows if is_claude(command) and pat.search(command)]
    return gone(end_copy(pids, rows), wait) if pids else True


def halt_copies(prefix='kit-'):
    """effort-hook.py --halt-copies: the Mac shuts down, restarts or logs out (the app calls it on its power-off
    notice). The system would end each Kit copy of a chat (screens kit-*) with SIGTERM, and Claude Code would then
    archive the chat; end_copy() ends them first, so each stays in the person's list. keep() starts them again
    after the restart, on the same link. Each one the Kit runs is marked `halted`, so keep() knows an archive
    after this was the person's. `prefix`: the screens' names start with it (a test passes its own)."""
    try:
        out = subprocess.run(['/usr/bin/screen', '-ls'], capture_output=True, text=True, timeout=10).stdout
    except Exception:
        out = ''
    screens = {int(pid): name for pid, name in re.findall(r'^\s*(\d+)\.(' + re.escape(prefix) + r'\S*)\s', out, re.M)}
    halt = os.path.join(os.path.dirname(STATE), 'halt')
    with open(halt, 'w'):  # keep() starts nothing while the Mac shuts down: a copy started now would get its SIGTERM
        pass
    rows = ps_rows()
    # when each copy's Claude Code started, read before they end, for what stopped with them (after: nothing waits)
    kids, cmd = {}, {}
    for pid, ppid, command in rows:
        kids.setdefault(ppid, []).append(pid)
        cmd[pid] = command
    claude = {}
    for spid, name in screens.items():
        todo = list(kids.get(spid, []))
        while todo:
            p = todo.pop()
            todo += kids.get(p, [])
            if is_claude(cmd.get(p, '')):
                claude.setdefault(name, []).append(p)
    begun = started([p for ps in claude.values() for p in ps]) if claude else {}
    killed = end_copy([pid for pid, ppid, _ in rows if ppid in screens], rows) if screens else []
    now, names = time.time(), set(screens.values())
    lock = open(os.path.join(os.path.dirname(STATE), 'keep.lock'), 'w')
    for _ in range(20):  # a keep() that runs now would write its own copy of `alone` over the marks
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            break
        except OSError:
            time.sleep(0.25)
    ended = []
    with state() as s:
        for cse, a in (s.get('keep') or {}).get('alone', {}).items():
            name = 'kit-' + os.path.basename(a.get('transcript') or '')[:8]
            if name in names:
                a['halted'] = now
                ended.append((cse, a.get('transcript') or '', a.get('title') or '', name))
    lock.close()
    log(f'halt   the Mac shuts down: ended {len(killed)} Claude Code process(es) of {len(screens)} chat(s) the Kit '
        'runs, so none is archived')
    for cse, tp, title, name in ended:  # the session hears after the restart what stopped (no lsof: a command counts
        try:                            # until its record says it ended)
            since = min([begun[p] for p in claude.get(name, []) if p in begun] or [0])
            work = running_work(tp, now, tasks=False, entry='cli', since=since)
            if work_ids(work):
                note_stopped(cse, title, work, 'halt')
        except Exception as e:
            log(f'error  {cse} could not read what stopped in its copy: {e!r}'[:200])
    return 0


TRUST_LOCK_WAIT = 2  # seconds to wait for Claude Code's lock on its settings file before writing without it


def trust_folder(cwd):
    """Mark a chat's folder as trusted in Claude Code (projects[<folder>].hasTrustDialogAccepted in ~/.claude.json),
    as a yes to its question "Quick safety check: Is this a project you created or one you trust?" would. Claude Code
    asks it in a folder it has no trust for, and nobody can answer it in the hidden screen a chat starts in, so the
    chat would never connect. Only the chat's own folder, where the person already worked, and never the home
    folder, whose trust Claude Code keeps for one session only. Many Claude processes rewrite the file, so it is
    read, changed and written at once, right before the start: under Claude Code's own lock on it (the folder
    ~/.claude.json.lock, which a Claude process holds for a moment at a time), with every other key as it was,
    through a temp file that replaces it. True when the folder is trusted now. Never raises: a start goes on.
    It also answers Claude Code's question "Allow external CLAUDE.md file imports?" for the folder
    (hasClaudeMdExternalIncludesApproved and hasClaudeMdExternalIncludesWarningShown), as a yes would: a CLAUDE.md
    that imports a file from outside the folder (a repo's AGENTS.md, from a copy started in a subfolder) made a
    restarted copy wait at it unseen, so the Claude app showed "Can't reach your computer"."""
    if not cwd or not os.path.isdir(cwd) or os.path.realpath(cwd) == os.path.realpath(os.path.expanduser('~')):
        return False
    try:  # most starts: trusted already, so no lock and no write
        with open(CLAUDE_JSON) as f:
            p = (json.load(f).get('projects') or {}).get(cwd) or {}
        if all(p.get(k) is True for k in TRUST_KEYS):
            return True
    except Exception:
        pass  # read again below, under the lock, which logs why it fails
    return edit_claude_json(lambda d: _trust(d, cwd),
                            f'trust  {cwd} trusted in Claude Code, so a chat that ran there starts without its safety question',
                            f'trust  {cwd} could not be marked trusted in Claude Code: ')


TRUST_KEYS = ('hasTrustDialogAccepted', 'hasClaudeMdExternalIncludesApproved', 'hasClaudeMdExternalIncludesWarningShown')


def _trust(d, cwd):
    p = d.setdefault('projects', {}).setdefault(cwd, {})
    if all(p.get(k) is True for k in TRUST_KEYS):
        return False
    p.update({k: True for k in TRUST_KEYS})
    return True


def onboard():
    """Mark Claude Code's first-run questions answered in ~/.claude.json (hasCompletedOnboarding, and a text style
    when none is set, which is its first question). A chat the Kit starts runs in a screen nobody can answer, in a
    clean environment: with the key missing Claude Code showed "Choose the text style" there and never read the first
    message, so a session brought back by a wait did nothing (the wake fired, the email came, no work). Like
    trust_folder(): under Claude Code's lock, every other key as it was. Never raises. True when it is set now."""
    def edit(d):
        if d.get('hasCompletedOnboarding') is True and d.get('theme'):
            return False
        d['hasCompletedOnboarding'] = True
        d.setdefault('theme', 'dark')
        return True
    try:  # most starts: set already, so no lock and no write
        with open(CLAUDE_JSON) as f:
            d = json.load(f)
        if d.get('hasCompletedOnboarding') is True and d.get('theme'):
            return True
    except Exception:
        pass
    return edit_claude_json(edit, 'trust  Claude Code\'s first-run questions marked answered, so a chat the Kit starts reads its '
                                  'first message', 'trust  Claude Code\'s first-run questions could not be marked answered: ')


def edit_claude_json(edit, done, failed):
    """`edit(d)` changes ~/.claude.json's content and says whether it did, under Claude Code's own lock, through a
    temp file that replaces the file, never without the lock (False, logged). Keeps a one-time copy of the file
    (.kit-backup). True when the file is right now; logs `done` when it wrote, `failed` + why."""
    lock, held, end = CLAUDE_JSON + '.lock', False, time.time() + TRUST_LOCK_WAIT
    while True:
        try:
            os.mkdir(lock)
            held = True
            break
        except FileExistsError:
            try:  # a Claude process touches its lock every 5 s while it holds it, so an older one was left behind
                stale = time.time() - os.stat(lock).st_mtime > 10
            except OSError:
                stale = False  # let go just now: try again
            if stale or time.time() > end:
                break  # not ours: no write below
            time.sleep(0.05)
        except OSError:
            break
    if not held:  # a file Claude Code may be writing: never written without its lock; the next start tries again
        log((failed + 'Claude Code\'s lock on the file is held or was left behind; the next start tries again')[:300])
        return False
    target = os.path.realpath(CLAUDE_JSON)  # a link to the file stays a link
    tmp = f'{target}.kit-{os.getpid()}.tmp'
    try:
        with open(target) as f:
            d = json.load(f)
        if not edit(d):
            return True
        with open(tmp, 'w') as f:
            json.dump(d, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, os.stat(target).st_mode & 0o777)
        backup = target + '.kit-backup'  # once, from before the Kit's first edit
        if not os.path.exists(backup):
            shutil.copy2(target, backup)
        os.replace(tmp, target)
        log(done)
        return True
    except Exception as e:
        log((failed + repr(e))[:300])
        return False
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
        if held:
            try:
                os.rmdir(lock)
            except OSError:
                pass


CONNECTOR_HOLD = 8  # seconds a chat the Kit starts waits before its first turn, so Claude's connectors are in it


def connector_hold():
    """The --settings a chat the Kit starts gets: a SessionStart hook, for that copy only, that holds its first turn
    CONNECTOR_HOLD seconds. Claude Code reads the person's claude.ai connectors (Workrouter, Google Chat, GitHub ...)
    from the API after it starts, and runs a first message on its command line (or the messages that wait for the
    chat) at once, before that list is in: that turn had no connector tools, and Claude Code told the model they were
    removed and not to search for them, so a chat brought back for new mail said its mail tool was offline. Claude
    Code waits for SessionStart hooks before the first turn and reads the list meanwhile (in about half a second;
    a connector still connecting then shows as connecting, and ToolSearch waits for it). `startup|resume` only, so
    a /compact or /clear later holds nothing."""
    return json.dumps({'hooks': {'SessionStart': [{'matcher': 'startup|resume', 'hooks': [
        {'type': 'command', 'command': f'/bin/sleep {CONNECTOR_HOLD}', 'timeout': CONNECTOR_HOLD + 30}]}]}},
        separators=(',', ':'))


def start_screen(cid, cwd, model='', first='', effort=''):
    """Start saved conversation `cid` with Remote Control in a screen named kit-<first 8 of cid>, so it needs no
    Terminal window: the one way the Kit starts a chat by itself (start_alone() here, migrate.py, and wait.py's
    bring_back()). In its folder `cwd` (the top of its git work tree when it is in one, repo_root(); the home folder
    when it is gone), which trust_folder() marks trusted
    first (and onboard() marks Claude Code's first-run questions answered), and in a clean environment, so nothing from the app or a Claude session leaks in (that turns transcript
    saving off). The shell is a login shell (PATH and the person's setup), so the command unsets ANTHROPIC_API_KEY
    and ANTHROPIC_AUTH_TOKEN (kit_env.NO_KEYS) right before claude: a profile may export them. Its first turn
    waits for Claude's connectors (connector_hold()). A screen of the same name that still runs is quit first, so
    the chat runs in one copy.
    `model`: the model it ran on, for a chat the server never ran. `first`: a file whose text is its first message.
    `effort`: the level its first turn runs at (wait.py bring_back() picks it for the prompt it types in, so the
    effort hook need send no change through the server: see typed_waits()).
    Returns the screen's name."""
    name = 'kit-' + cid[:8]
    home = os.path.expanduser('~')
    folder = repo_root(cwd) if cwd and os.path.isdir(cwd) else home
    stable = os.path.expanduser('~/.local/share/claude/stable/claude')
    claude = CHAT_CLAUDE or (stable if os.access(stable, os.X_OK) else CLAUDE)
    env = {'HOME': home, 'USER': os.environ.get('USER', ''), 'LOGNAME': os.environ.get('USER', ''),
           'SHELL': '/bin/zsh', 'TERM': 'xterm-256color', 'LANG': 'en_US.UTF-8',
           'PATH': f'{home}/.local/bin:/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin'}
    # a login shell reads ~/.zshenv and ~/.zprofile: a key exported there is unset right before claude starts
    cmd = (f'cd {shlex.quote(folder)} && unset {" ".join(kit_env.NO_KEYS)} && exec {shlex.quote(claude)} '
           f'--resume {shlex.quote(cid)} --remote-control '
           f'--permission-mode bypassPermissions --settings {shlex.quote(connector_hold())}'
           + (f' --model {shlex.quote(model)}' if re.fullmatch(r'[\w.\[\]-]+', model or '') else '')
           + (f' --effort {effort}' if effort in LEVELS else '')
           + (f' "$(cat {shlex.quote(first)})"' if first else ''))
    quit_screen(name)  # every copy: `screen -S <name>` acts on none when two have the name
    if folder != home:
        trust_folder(folder)
    onboard()
    subprocess.run(['/usr/bin/screen', '-dmS', name, '/bin/zsh', '-lc', cmd], env=env, stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)  # the app reads its callers' output to the end
    return name


def repo_root(folder):
    """The top of the git work tree `folder` is in, else `folder`. A copy starts there, not in the subfolder the
    session last cd'd into: Claude Code reads the project's CLAUDE.md and its imports from the folder it starts in."""
    try:
        r = subprocess.run(['git', '-C', folder, 'rev-parse', '--show-toplevel'], capture_output=True, text=True,
                           timeout=5)
        top = r.stdout.strip() if r.returncode == 0 else ''
    except Exception:
        top = ''
    return top if top and os.path.isdir(top) and top != os.path.expanduser('~') else folder


def chat_folder(transcript):
    """The folder a saved conversation last ran in (its newest `cwd`); '' when it has none."""
    cwd = ''
    with open(transcript) as f:
        for line in f:
            if '"cwd"' in line:
                try:
                    cwd = json.loads(line).get('cwd') or cwd
                except ValueError:
                    pass
    return cwd


def start_alone(transcript, model=''):
    """Start a saved conversation as a chat of its own with Remote Control (start_screen()), in the folder it last
    ran in. Claude Code reattaches the link in the last bridge-session line of the file it reads (copy_file(); the
    Kit's point_at() writes one there first). With none it makes a new link, and it may make one when it can't
    reattach that link (an archived link, for one): keep() reads which link the copy came up on (copy_link()) and
    the chat follows it (adopt()).
    `model`: the model it ran on, for a session moved from this Mac only (migrate.py), which the server never ran."""
    cid = os.path.basename(transcript)[:-len('.jsonl')]
    start_screen(cid, chat_folder(transcript), model)
    return cid


def screen_text(sid):
    """What screen `sid` (<pid>.<name>, from screen_ids()) shows, with its scrollback; '' when it can't be read."""
    import tempfile
    fd, path = tempfile.mkstemp(prefix='kit-screen-')
    os.close(fd)
    text = ''
    try:
        subprocess.run(['/usr/bin/screen', '-S', sid, '-p', '0', '-X', 'hardcopy', '-h', path], timeout=10)
        for _ in range(25):  # screen writes the copy a moment after the command returns
            time.sleep(0.2)
            with open(path, 'rb') as f:
                text = f.read().decode('utf-8', 'replace')
            if text:
                break
    except Exception:
        pass
    finally:
        os.unlink(path)
    return text


def stood_down(name):
    """Whether the chat in screen `name` (any copy of it) was taken over elsewhere: Claude Code printed code 4090
    and its status line reads /rc failed. It stays open but answers nothing."""
    for sid in screen_ids(name):
        text = screen_text(sid)
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        if 'standing down (code 4090)' in ' '.join(text.split()) and bool(lines) and lines[-1].endswith('/rc failed'):
            return True
    return False


def screen_question(name):
    """The question that the chat in screen `name` (any copy of it) shows with a choice to pick, such as Claude Code's
    "Allow external CLAUDE.md file imports?" or "Quick safety check", '' when it shows none, or None when a screen gave
    no answer (a busy Mac): a menu whose first choice reads "❯ 1." or a line "Enter to confirm", in its last 30 lines.
    Its words are the last line before the menu with a "?", up to it, else "a question"."""
    none = ''
    for sid in screen_ids(name):
        text = screen_text(sid)
        if not text:
            none = None
        tail = [l.strip() for l in text.splitlines() if l.strip()][-30:]
        menu = next((i for i, l in enumerate(tail) if re.match(r'^[❯>]\s*1\.\s', l)), None)
        if menu is None and not any('enter to confirm' in l.lower() for l in tail):
            continue
        q = next((l for l in reversed(tail[:menu] if menu is not None else tail) if '?' in l), '')
        return one_line_text(q[:q.rfind('?') + 1], 160).replace('"', "'") or 'a question'
    return none


def one_line_text(s, n):
    s = re.sub(r'[\s│╭╮╰╯─]+', ' ', s or '').strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def copy_linked(cid, rows=None, cse=''):
    """Whether Claude Code's own record of the Kit's copy of `cid` names its Remote Control link (record_link()), and
    with `cse` that link: then the copy is connected, and a question in it shows in the Claude app too."""
    links_ = [record_link(p) for p, kind in copies('', cid, rows).items() if kind == 'kit']
    return any(b == cse if cse else b for b in links_)


def watch_question(sid, a, cid, name, title, rows, now):
    """keep(), for a Kit copy that runs, in the first ASK_WINDOW after its start: when its screen shows a question
    (screen_question()) and the copy has no Remote Control link yet (copy_linked()), nobody can answer it, and the
    Claude app shows "Can't reach your computer". After ASK_WAIT with the same question, the Kit logs it and tells the
    person once, through Reach me by (notify.py send()). Kept on the session in keep.alone as `ask`. A screen that
    cannot be read says nothing: the time goes on, and the next check reads it again."""
    q = '' if copy_linked(cid, rows) else screen_question(name)
    if q is None:
        return
    ask = a.get('ask') or {}
    if not q:
        if ask.get('told'):
            log(f'keep   {sid} "{title}" the question in {name} is gone: {ask.get("q")}')
        a.pop('ask', None)
        return
    if ask.get('q') != q:
        a['ask'] = ask = {'q': q, 'since': now}
    if ask.get('told') or now - ask['since'] < ASK_WAIT:
        return
    mins = max(1, round((now - ask['since']) / 60))
    body = ('The Kit started “%s” again on this Mac, but it waits at a question in its screen that nobody can answer '
            'there: “%s”. Until it is answered, the Claude app shows that it cannot reach your computer. Answer it in '
            'Terminal with: screen -r %s' % (title or sid, q, name))
    try:
        tell('A session waits at a question: %s' % (title or sid), body, title or sid, sid)
        told = 'the Kit told you'
    except Exception as e:
        told = f'the Kit could not tell you: {e!r}'[:160]
    ask['told'] = now
    log(f'keep   {sid} "{title}" waits at a question in {name} for {mins} min, which nobody can answer there; {told}: {q}')


def tell(subject, body, title, cse):
    """The Kit's own message to the person about session `cse`, through Reach me by (notify.py send(), which keeps it
    in the Kit app on the session when it can't go out)."""
    spec = importlib.util.spec_from_file_location('notify', os.path.join(HERE, 'notify.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.send(subject, body, '', title=title, url='https://claude.ai/code/session_' + cse.split('_', 1)[-1], cse=cse,
           source='kit')


def asks_trust(name):
    """Whether the chat in screen `name` (any copy of it) waits at Claude Code's question whether to trust its
    folder ("Quick safety check: ... Yes, I trust this folder"), which nobody answers in a screen."""
    for sid in screen_ids(name):
        text = ' '.join(screen_text(sid).split()).lower()
        if 'quick safety check' in text or 'trust this folder' in text:
            return True
    return False


def chat_events(sid, pages=5):
    """A chat's events, newest first, back to the last one its Claude Code wrote (or `pages` pages)."""
    out, cursor = [], ''
    for _ in range(pages):
        d = api('GET', f'https://api.anthropic.com/v1/code/sessions/{sid}/events?limit=100' + (f'&cursor={cursor}' if cursor else ''))
        out += d.get('data') or []
        cursor = d.get('next_cursor')
        if not cursor or any(e.get('source') == 'worker' for e in out):
            break
    return out


def waiting_since_reply(events):
    """(the position to pick up from, archived since its last reply). The position is just before the first message
    the person sent since Claude Code last wrote, so those messages are answered and nothing older runs again."""
    seq = lambda e: int(e.get('sequence_num') or 0)
    last = max((seq(e) for e in events if e.get('source') == 'worker'), default=0)
    after = [e for e in events if seq(e) > last and e.get('source') == 'client']
    sent = [seq(e) for e in after if e.get('event_type') == 'user']
    archived = False
    for e in after:
        try:
            p = e['payload'] if isinstance(e['payload'], dict) else json.loads(e['payload'])
        except Exception:
            continue
        r = p.get('request') or {}
        archived |= r.get('subtype') == 'end_session' and r.get('reason') == 'archived'
    return (min(sent) - 1 if sent else max(map(seq, events), default=0)), archived


def copy_file(transcript):
    """The saved conversation that a Kit copy of `transcript` reads and writes. `claude --resume <cid>`
    (start_screen()) uses <project folder>/<cid>.jsonl. A chat that this Mac's server runs writes that file and also
    <project folder>/<cid>/remote-control/<cid>.jsonl, and its hooks give the second one, so the Kit records that path
    for it: a bridge-session line written there reaches no Kit copy. `transcript` itself when it is not a
    remote-control/ file, or when the first file is not there."""
    folder, name = os.path.split(transcript or '')
    if os.path.basename(folder) != 'remote-control':
        return transcript
    conv = os.path.dirname(folder)
    top = conv + '.jsonl'
    return top if os.path.basename(conv) + '.jsonl' == name and os.path.exists(top) else transcript


KIT_POINTER = b'{"type": "bridge-session"'  # how point_at()'s lines start; Claude Code writes its own with no spaces


def point_at(transcript, sid, seq):
    """Tell a saved conversation which link to reconnect to, and from where, in the file a Kit copy reads
    (copy_file()). Claude Code reads the last such line when it's started with --remote-control: it reattaches that
    link, unarchiving it if needed. The line starts with KIT_POINTER, so bridge_lines() knows it is the Kit's."""
    with open(CLAUDE_JSON) as f:
        acct = json.load(f).get('oauthAccount') or {}
    cid = os.path.basename(transcript)[:-len('.jsonl')]
    with open(copy_file(transcript), 'a') as f:
        f.write(json.dumps({'type': 'bridge-session', 'sessionId': cid, 'bridgeSessionId': sid, 'lastSequenceNum': seq,
                            'ownerAccountUuid': acct.get('accountUuid', ''),
                            'ownerOrganizationUuid': acct.get('organizationUuid', '')}, separators=(', ', ': ')) + '\n')


def bridge_lines(path):
    """[(link, by_kit)]: each bridge-session line in the file `path`, oldest first, the link as cse_; by_kit for a line
    point_at() wrote (KIT_POINTER), not Claude Code."""
    out = []
    try:
        with open(path, 'rb') as f:
            for line in f:
                if b'"bridge-session"' not in line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue
                b = d.get('bridgeSessionId') if isinstance(d, dict) and d.get('type') == 'bridge-session' else ''
                if b and isinstance(b, str):
                    out.append(('cse_' + b.split('_', 1)[1] if b.startswith('session_') else b,
                                line.startswith(KIT_POINTER)))
    except OSError:
        pass
    return out


def links(transcript):
    """The links Claude Code recorded in the file a Kit copy of `transcript` writes (copy_file()), oldest first; not
    the Kit's own pointers."""
    return [b for b, kit in bridge_lines(copy_file(transcript)) if not kit]


def copy_link(transcript):
    """(file, link): the file a Kit copy of `transcript` writes (copy_file()), and the link that copy runs on now: the
    last bridge-session line in that file, when Claude Code wrote it. '' while the last one is the Kit's own pointer
    (the copy has not connected since the Kit started it), or when there is none."""
    path = copy_file(transcript)
    lines = bridge_lines(path)
    return path, (lines[-1][0] if lines and not lines[-1][1] else '')


LINK_WAIT = 90  # seconds a chat started on its own has to record its link
LINK_LOOK = 180  # seconds after keep() or bring_back() starts a copy in which keep() reads which link it came up on


def new_link(transcript, wait=None, after=0):
    """The link a chat started with start_alone records in the file its copy writes, once it has one (past the first
    `after` of links())."""
    for _ in range(max(1, (wait or LINK_WAIT) // 3)):
        ids = links(transcript)
        if len(ids) > after:
            return ids[-1]
        time.sleep(3)
    return ''


def move_routines(old, new):
    """Point the Routines that fire into one chat at another. A Routine's chat can't be changed, so each is copied
    with the new chat, then the old one is turned off (not deleted: deleting a Routine deletes chats it started)."""
    old_s, new_s = 'session_' + old.split('_', 1)[1], 'session_' + new.split('_', 1)[1]
    beta, moved = 'ccr-triggers-2026-01-30', 0
    for t in api('GET', TRIGGERS + '?limit=100', beta=beta).get('data') or []:
        if t.get('persistent_session_id') != old_s or not t.get('enabled'):
            continue
        t = api('GET', f"{TRIGGERS}/{t['id']}", beta=beta).get('trigger') or t
        copy = {k: t[k] for k in ('name', 'job_config', 'mcp_connections', 'notifications') if t.get(k) is not None}
        copy.update(enabled=True, persist_session=True, persistent_session_id=new_s)
        copy.update({'cron_expression': t['cron_expression']} if t.get('cron_expression') else {'run_once_at': t['run_once_at']})
        api('POST', TRIGGERS, copy, beta=beta)
        api('POST', f"{TRIGGERS}/{t['id']}", {'enabled': False}, beta=beta)
        moved += 1
    return moved


MOVED_DAYS = 30  # days the state file remembers that a link moved (`moved`), for records that name the old one
SESSION_LINK_KEYS = ('app', 'url', 'proc', 'server_title', 'title_read', 'title_on', 'ids', 'sent_id', 'seen_id', 'checks')  # the old link's own
PER_LINK = ('limit_modes', 'alerts', 'auto_names', 'name_prompts', 'work_wait', 'reach_sent', 'builders', 'cards')


def moved_to(cse, s=None):
    """The link that chat `cse` runs on now: the end of its `moved` chain in the state file (adopt()), else `cse`."""
    m = (s if s is not None else peek()).get('moved') or {}
    seen = {cse}
    while (m.get(cse) or {}).get('to') and m[cse]['to'] not in seen:
        cse = m[cse]['to']
        seen.add(cse)
    return cse


def rekey(s, old, new, tp, alone=None):
    """adopt(), in the state file `s` (and keep()'s `alone`, else s's keep.alone): what the Kit keeps for chat `old`
    is kept for `new`, with `tp` (the file the copy writes) as its transcript. What `new` has already stays."""
    url = 'https://claude.ai/code/session_' + new.split('_', 1)[-1]
    al = alone if alone is not None else s.setdefault('keep', {}).setdefault('alone', {})
    a = al.pop(old, None)
    if a is not None and new not in al:
        al[new] = dict({k: v for k, v in a.items() if k not in ('unsure', 'asked', 'hold', 'quit')}, transcript=tp)
    sessions = s.setdefault('sessions', {})
    x = sessions.pop(old, None)
    if x is not None:
        n = sessions.setdefault(new, {})
        for k, v in x.items():
            if k not in SESSION_LINK_KEYS:
                n.setdefault(k, v)
        n['transcript'] = tp
    typed = s.get('typed') or {}
    if typed.get(old):
        typed[new] = (typed.get(new) or []) + [dict(r, transcript=tp) for r in typed.pop(old)]
    for w in (s.get('waits') or {}).values():
        if w.get('cse') == old:
            w.update(cse=new, transcript=tp, **({'session_url': url} if w.get('session_url') else {}))
    for key in PER_LINK:
        m = s.get(key)
        if isinstance(m, dict) and old in m:
            v = m.pop(old)
            if new not in m:
                m[new] = v
            if isinstance(m[new], dict) and m[new].get('cse') == old:
                m[new]['cse'] = new
    for b in (s.get('builders') or {}).values():
        if isinstance(b, dict) and b.get('lead') == old:
            b['lead'] = new
    for x in (s.get('small') or {}).values():  # the open small changes (builder.py)
        x.update({k: new for k in ('lead', 'builder') if x.get(k) == old})


def adopt(old, new, title, transcript, why, alone=None):
    """A Kit copy of chat `old` runs on a new link, `new`: Claude Code could not reattach `old` and made `new`. What
    the Kit keeps for the chat follows it (rekey(): keep.alone, the session's record, the prompts the Kit typed in,
    open waits, its usage setting, alerts, its name, its builder records), so the copy is never stopped for the old
    link's status. `moved` in the state file names the move for what keeps its own records (moved_to(): wait.py
    bring_back(), watch.py, checkin.py). Once for each move: its Routines follow it (move_routines()), the old entry
    is renamed "<title> (old link)" and leaves the Archived page, and one log line says why (`why`). It is never
    archived: only the person archives a session.
    `alone`: keep()'s own copy of keep.alone, when keep() calls this (it holds keep.lock); else this takes keep.lock.
    Returns the chat's keep.alone entry on the new link ({} when it had none)."""
    tp, now = copy_file(transcript), time.time()
    lock = None
    if alone is None:  # keep() writes keep.alone whole when it ends: one at a time
        lock = open(os.path.join(os.path.dirname(STATE), 'keep.lock'), 'w')
        fcntl.flock(lock, fcntl.LOCK_EX)
    try:
        with state() as s:
            moved = s.setdefault('moved', {})
            first = (moved.get(old) or {}).get('to') != new
            moved[old] = {'to': new, 'at': now}
            for k, v in list(moved.items()):
                if v.get('to') == old:  # an older link that moved to `old` runs on `new` now too
                    v['to'] = new
                if v.get('to') == k or now - (v.get('at') or 0) > MOVED_DAYS * 86400:
                    moved.pop(k)
            rekey(s, old, new, tp, alone)
            entry = dict(((alone if alone is not None else (s.get('keep') or {}).get('alone')) or {}).get(new) or {})
    finally:
        if lock:
            lock.close()
    if not first:
        return entry
    try:  # the Archived page drops the old link at once
        leave_archived(old)
    except Exception as e:
        log(f'error  {old} could not take the old link off the Archived page: {e!r}'[:200])
    try:
        routines = move_routines(old, new)
        sse().rename(old, f'{title} (old link)'[:200])
    except Exception as e:
        log(f'move   {old} "{title}" came back on a new link {new} ({why}), but moving its Routines or renaming the '
            f'old entry failed: {e!r}'[:300])
        return entry
    log(f'move   {old} "{title}" came back on a new link {new} ({why}); {routines} Routine(s) moved, old entry renamed '
        '"(old link)"')
    return entry


def move(c, seq, why='it was archived, then unarchived'):
    """A chat the server won't start (`why`: it was archived, then unarchived, or wakes did not start it) starts as
    a chat of its own with its whole conversation, on the same link, picking up at `seq` so messages sent while it
    was stopped are answered.
    If Claude Code can't reattach the link it makes a new one: adopt() moves the chat's records to it."""
    sid, title = c['id'], c.get('title', '')
    transcript = copy_file(peek().get('sessions', {}).get(sid, {}).get('transcript', ''))
    if not os.path.exists(transcript):
        log(f'keep   {sid} "{title}" won\'t start, and its conversation isn\'t on this Mac')
        return None
    point_at(transcript, sid, seq)
    before = len(links(transcript))
    start_alone(transcript)
    new = new_link(transcript, after=before)
    if new == sid:
        log(f'reattach {sid} "{title}" the server won\'t start it ({why}), so it runs on its own on the same link, from {seq}')
        return {'id': sid, 'transcript': transcript, 'title': title}
    if not new:
        name = 'kit-' + os.path.basename(transcript)[:8]
        why = (f' - it waits in {name} at Claude Code\'s question whether to trust {chat_folder(transcript) or "its folder"}'
               if asks_trust(name) else '')  # after " - ", the Events page shows it as the reason
        log(f'keep   {sid} "{title}" won\'t start, and starting it on a new link didn\'t work either{why}')
        return None
    adopt(sid, new, title, transcript, f'the server won\'t start it: {why}', {})
    return {'id': new, 'transcript': transcript, 'title': title}


ARCHIVED = os.path.join(os.path.dirname(STATE), 'archived.json')  # the window's Archived page, and the phone's
ARCHIVED_LINKS = os.path.join(os.path.dirname(STATE), 'archived-links.json')  # each conversation's links and folder, by file time and size
ARCHIVED_KNOWN = os.path.join(os.path.dirname(STATE), 'archived-known.json')  # every archived session of the account (read_into())
DEEP_EVERY = 600   # seconds between reads of the account's whole list of sessions
DEEP_PAGES = 100   # pages of 100 that such a read takes at most: a safety stop
DEEP_SOON = 60     # seconds between such reads at least, when a session is missing from a short one
ASK_FOR = 60       # seconds that a read may take in all to read the missing sessions one by one
CLAUDE_DIR = os.environ.get('STTARK_CLAUDE_DIR') or os.path.expanduser('~/.claude')
LINKS_EVERY = 600  # seconds between scans of ~/.claude/projects for a conversation the Kit has no record of
LINK_RE = re.compile(rb'"bridgeSessionId": ?"((?:cse|session)_[A-Za-z0-9]+)"')
CWD_RE = re.compile(rb'"cwd": ?"((?:[^"\\]|\\.)*)"')


def scheduled_run(c):
    """A run of a scheduled task: the Claude app shows those under Scheduled, not in its list."""
    return bool(c.get('trigger_id')) or any(t.startswith('routine') for t in c.get('tags') or [])


def iso_time(text):
    """A server time (UTC, ISO) as a Unix time; 0 when there is none."""
    try:
        return calendar.timegm(time.strptime((text or '')[:19], '%Y-%m-%dT%H:%M:%S'))
    except ValueError:
        return 0


def file_facts(path, cache, links=True):
    """[mtime, size, links (oldest first), folder] of one saved conversation, read once per change of the file."""
    try:
        st = os.stat(path)
    except OSError:
        return None
    c = cache.get(path)
    if not c or c[0] != st.st_mtime or c[1] != st.st_size:
        c = cache[path] = [st.st_mtime, st.st_size, None, None]
    if links and c[2] is None:
        r = subprocess.run(['/usr/bin/grep', '-o', '-E', '"bridgeSessionId": ?"(cse|session)_[A-Za-z0-9]+"', path], capture_output=True)
        c[2] = [m.decode() for m in LINK_RE.findall(r.stdout)]
    if c[3] is None:  # the folder it last ran in: its last cwd, from the end of the file, else its start
        c[3] = ''
        try:
            with open(path, 'rb') as f:
                f.seek(max(0, st.st_size - 262144))
                found = CWD_RE.findall(f.read())
                if not found:
                    f.seek(0)
                    found = CWD_RE.findall(f.read(262144))
            if found:
                c[3] = json.loads(b'"' + found[-1] + b'"')
        except (OSError, ValueError):
            pass
    return c


def scan_links(cache, since):
    """Fills in the links of every conversation changed since `since` (grep, 200 files a call); the rest are kept."""
    todo, every = [], glob.glob(os.path.join(CLAUDE_DIR, 'projects', '*', '*.jsonl'))
    for p in set(cache) - set(every):  # deleted conversations; file_facts() also keeps the server's own copies here, a folder down
        if not os.path.exists(p):
            cache.pop(p)
    for p in every:
        try:
            st = os.stat(p)
        except OSError:
            continue
        c = cache.get(p)
        if st.st_mtime >= since and not (c and c[0] == st.st_mtime and c[1] == st.st_size and c[2] is not None):
            cache[p] = [st.st_mtime, st.st_size, [], c[3] if c and c[0] == st.st_mtime and c[1] == st.st_size else None]
            todo.append(p)
    for i in range(0, len(todo), 200):
        r = subprocess.run(['/usr/bin/grep', '-H', '-o', '-E', '"bridgeSessionId": ?"(cse|session)_[A-Za-z0-9]+"'] + todo[i:i + 200],
                           capture_output=True)
        for line in r.stdout.split(b'\n'):
            path, _, m = line.rpartition(b':"bridgeSessionId')
            found = re.search(rb'(?:cse|session)_[A-Za-z0-9]+', m)
            p = path.decode('utf-8', 'replace')
            if found and p in cache:
                cache[p][2].append(found.group(0).decode())


@contextmanager
def archived_lock(wait):
    """One writer at a time of archived-known.json and archived.json. Gives True, or False when another one still holds
    it after `wait` seconds. No read from Claude runs in it."""
    os.makedirs(os.path.dirname(ARCHIVED), exist_ok=True)
    with open(os.path.join(os.path.dirname(ARCHIVED), 'archived.lock'), 'w') as f:
        end, got = time.time() + wait, False
        while not got:
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                got = True
            except OSError:
                if time.time() >= end:
                    break
                time.sleep(0.1)
        yield got


def read_known():
    """archived-known.json: {chats: {cse: {title, last, created, run, doing}}, deep, tried, missing}. `chats`: every
    session of the account that is archived, as the server last showed it, with what the Archived page needs of it. `deep`: when
    the last whole read of the account's list started. `tried`: when keep() last started one. `missing`: {cse: when
    keep() started one because its short read did not have that session}."""
    try:
        with open(ARCHIVED_KNOWN) as f:
            d = json.load(f)
    except (OSError, ValueError):
        d = {}
    d = d if isinstance(d, dict) else {}
    return dict(d, **{k: d[k] if isinstance(d.get(k), dict) else {} for k in ('chats', 'missing')})


def known_chat(c):
    """What the Archived page needs of a session in the server's list."""
    summary = (c.get('external_metadata') or {}).get('post_turn_summary') or {}
    return {'title': (c.get('title') or '').strip(), 'last': iso_time(c.get('last_event_at')), 'created': iso_time(c.get('created_at')),
            'run': scheduled_run(c),
            'doing': re.sub(r'\s+', ' ', summary.get('recent_action') or summary.get('status_detail') or '').strip()[:300]}


def read_into(known, chats, more):
    """Puts a read of the account's list (`chats`, newest first; `more`: the account has more than these) into the
    known archived sessions, and gives the ones it should have shown and did not. A session leaves only when the read
    shows it with another status. One that the read does not show stays: it can be older than the read goes, or have
    moved between two pages, or the read was not whole. It is `missing` when the read goes back past its last event;
    then a read of that one session tells (archived_now())."""
    for c in chats:
        if c.get('id') and c.get('status') == 'archived':
            known[c['id']] = known_chat(c)
        else:
            known.pop(c.get('id'), None)
    back_to = -1  # a whole read goes back to the first session
    if more:
        back_to = (iso_time(chats[-1].get('last_event_at')) if chats else 0) or float('inf')
    there = {c.get('id') for c in chats}
    return [cse for cse, k in known.items() if cse not in there and k.get('last', 0) > back_to]


def archived(chats, more=False, gone=(), deep=0):
    """The archived sessions this Mac can bring back, newest first, for the Kit window's Archived page and the phone:
    archived.json {at, rev, items: [{cse, title, folder, transcript, archived_at, url, doing}]}; folder and transcript
    are full paths and stay on the Mac (the phone gets the folder's own name only), and rev is a hash of the items as
    the phone sees them (phone/DESIGN.md, section 13). `doing` is for the window only. From every archived session of
    the account that the Kit knows (archived-known.json), after this read of its list of sessions goes into it
    (`chats`, `more`: read_into()): keep() passes its short read of every 15 seconds, and archived_now() a whole one
    (`deep`: when it started) and the sessions a read of their own shows are not archived any more (`gone`). So an
    older session than the short read goes back to stays in the list, and a failed or short read takes none off it.
    Listed only when: archived, not a scheduled run, no open Kit wait (those show under Waiting on someone else), and
    its conversation is on this Mac: the transcript the Kit recorded for it (its hooks, a wait, a session it runs on
    its own), else a conversation whose bridge-session line names its link. A conversation that moved to a newer link
    shows once, under that link. archived_at is last_event_at: the server gives no archive time.
    Written when the items change, and once a minute so the page can say how fresh it is. Returns the sessions that
    are missing from the read; after a short one, deep_later() has a whole one look for them."""
    with archived_lock(60 if deep else 0) as mine:
        if not mine:  # the other writer has as new a list; keep() comes again in 15 seconds
            return []
        now, s, store = time.time(), peek(), read_known()
        was, known = json.dumps(store, sort_keys=True), store['chats']
        missing = [] if gone else read_into(known, chats, more)  # with `gone`, this read is in it already
        for cse in gone:
            known.pop(cse, None)
        if deep:
            store['deep'] = deep
        start = not deep and deep_due(store, missing, now)
        if start:
            store['tried'] = now
        if json.dumps(store, sort_keys=True) != was:
            write_json(ARCHIVED_KNOWN, store)
        list_archived(known, chats, s, now, store.get('deep') or 0)
    if start:
        deep_later()
    return missing


def deep_due(store, missing, now):
    """Whether keep() starts a whole read of the account's list now: every DEEP_EVERY seconds, and DEEP_SOON seconds
    after the last one when its short read misses a session (a deleted one, mostly), once in DEEP_EVERY for each."""
    seen = store['missing'] = {cse: at for cse, at in store['missing'].items() if now - at < DEEP_EVERY}
    wait = now - (store.get('tried') or 0)
    new = [cse for cse in missing if cse not in seen]
    if wait >= DEEP_EVERY or (new and wait >= DEEP_SOON):
        seen.update(dict.fromkeys(new, now))
        return True
    return False


def deep_later():
    """Reads the account's whole list in a process of its own (--archived), so keep()'s check takes no longer."""
    subprocess.Popen([sys.executable, os.path.abspath(__file__), '--archived'], stdin=subprocess.DEVNULL,
                     stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def list_archived(known, chats, s, now, deep):
    """Writes archived.json from the known archived sessions (archived())."""
    listed = s.get('app_list') or {}
    shown = {x.get('id') for x in listed.get('sessions') or []}
    there = {c.get('id') for c in chats} | shown | set(known)  # every session the account is known to have
    # one that only an older read had as archived, and the Claude app lists now: it was brought back
    back = shown - {c.get('id') for c in chats} if listed.get('at', 0) > deep else set()
    waits = {w.get('cse') for w in (s.get('waits') or {}).values() if w.get('stage') != 'back'}
    arch = {cse: k for cse, k in known.items() if not k.get('run') and cse not in waits and cse not in back}
    recorded = {}
    for w in (s.get('waits') or {}).values():
        if w.get('cse') and w.get('transcript'):
            recorded[w['cse']] = w['transcript']
    for cse, a in ((s.get('keep') or {}).get('alone') or {}).items():
        if a.get('transcript'):
            recorded[cse] = a['transcript']
    for cse, x in (s.get('sessions') or {}).items():
        if x.get('transcript'):
            recorded[cse] = x['transcript']
    try:
        with open(ARCHIVED_LINKS) as f:
            saved = json.load(f)
    except (OSError, ValueError):
        saved = {}
    cache = saved.get('files') or {}
    before = json.dumps(cache, sort_keys=True)
    found = {cse: recorded[cse] for cse in arch if cse in recorded and os.path.exists(recorded[cse])}
    since = min((k.get('created', 0) for k in arch.values()), default=now) - 86400
    # again at once when it knows an older session than the last scan went back to: that one's conversation was not read
    scanned = any(cse not in found for cse in arch) and (now - saved.get('scanned', 0) > LINKS_EVERY or since < saved.get('since', now))
    if scanned:
        scan_links(cache, since)
        saved.update(scanned=now, since=since)
    newest = {}
    for p, c in cache.items():
        for link in set(c[2] or []):
            if link not in found and (link not in newest or c[0] > cache[newest[link]][0]) and os.path.exists(p):
                newest[link] = p
    items = []
    for cse, k in arch.items():
        tp = found.get(cse) or newest.get(cse)
        f = tp and file_facts(tp, cache)
        if not f:
            continue  # its conversation isn't on this Mac: this Mac can't bring it back
        if f[2] and f[2][-1] != cse and f[2][-1] in there:
            continue  # the conversation runs on a newer link now, which shows in its own place
        cid = cse.split('_', 1)[1]
        items.append({'cse': cse, 'title': k.get('title') or 'Session ' + cid[-6:], 'folder': f[3] or '', 'transcript': tp,
                      'archived_at': k.get('last', 0), 'url': 'https://claude.ai/code/session_' + cid, 'doing': k.get('doing') or ''})
    items.sort(key=lambda x: (x['archived_at'], x['cse']), reverse=True)
    if scanned or json.dumps(cache, sort_keys=True) != before:
        saved['files'] = cache
        write_json(ARCHIVED_LINKS, saved)
    write_archived(items, now)


def write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + '.tmp'
    with open(tmp, 'w') as f:
        json.dump(data, f, indent=1)
    os.replace(tmp, path)  # a new file and a rename: the app's folder watch sees it at once


def archived_rev(items):
    """A hash of the items as the phone sees them: no paths, the folder's own name, the name cut to 160."""
    import hashlib
    seen = [{'cse': x['cse'], 'title': x['title'][:160], 'folder': os.path.basename(x.get('folder') or '')[:80],
             'archived_at': x.get('archived_at'), 'url': x['url']} for x in items]
    return hashlib.sha1(json.dumps(seen, sort_keys=True).encode()).hexdigest()[:16]


def write_archived(items, now=None, force=False):
    """archived.json, when its items changed or it is a minute old (or `force`)."""
    now = now or time.time()
    try:
        with open(ARCHIVED) as f:
            old = json.load(f)
    except (OSError, ValueError):
        old = {}
    if not force and old.get('items') == items and now - old.get('at', 0) < 60:
        return
    write_json(ARCHIVED, {'at': now, 'rev': archived_rev(items), 'items': items})


def leave_archived(cse):
    """Takes one session off the Archived page at once: it was brought back, or runs on a new link. It does so also
    when another writer holds the lock for long: what that one writes is right again at the next read."""
    with archived_lock(10):
        store = read_known()
        if store['chats'].pop(cse, None):
            write_json(ARCHIVED_KNOWN, store)
        try:
            with open(ARCHIVED) as f:
                items = json.load(f).get('items') or []
        except (OSError, ValueError):
            return
        if any(x.get('cse') == cse for x in items):
            write_archived([x for x in items if x.get('cse') != cse], force=True)


def still_archived(cse):
    """Whether a session is archived, from a read of that one session: False when it has another status or the server
    has it no more (404), None when the read fails."""
    import urllib.error
    try:
        st = sse().session(cse).get('status')
    except urllib.error.HTTPError as e:
        return False if e.code == 404 else None
    except Exception:
        return None
    return st == 'archived' if st else None


def archived_now():
    """effort-hook.py --archived: the Archived page's list from a read of the account's whole list of sessions. keep()
    starts it every 10 minutes, and when its short read misses a session (deep_due()). On a Mac with no server the app
    does, every 10 minutes and when the page opens. A known archived session that the whole read does not have is read by
    itself: it leaves the list when it is deleted or not archived now, and stays when that read fails.
    A read of the list that fails (list_chats()) writes nothing: the page's list stays as it was.
    STTARK_ARCHIVED_TEST: a JSON file {"sessions": [...]} in place of Claude's list."""
    test, at, more = os.environ.get('STTARK_ARCHIVED_TEST'), time.time(), False
    try:
        if test:
            with open(test) as f:
                chats = json.load(f).get('sessions') or []
        else:
            chats, more = all_chats(DEEP_PAGES)
    except Exception as e:
        log(f'error  archived sessions: can\'t list sessions: {e!r}'[:200])
        return 1
    missing, gone, end = archived(chats, more, deep=at), [], time.time() + ASK_FOR
    for cse in missing:
        there = False if test else still_archived(cse)
        if there is None or time.time() > end:  # Claude does not answer, or there are many: the next read goes on
            break
        if not there:
            gone.append(cse)
    if gone:
        archived(chats, more, gone, deep=at)
    return 0


# --- prompts the Kit typed into its own copy, until the session answers them ----------------------------------------
# wait.py bring_back() types a prompt into a copy of its own (a wait that ended, new messages, a prompt the person sent
# from another session: same-work.py), and keeps it in `typed` in the state file: {cse: [{id, file, needle, at,
# first_at, tries, source, title, transcript, cwd, level, taken, lost}]}. keep() drops each one the session answered
# (`prompt in`). When the copy ends before that (another copy took the session over, it stopped, it was archived),
# the prompt is `lost`: wait.py redeliver() types it in again, at most TYPED_TRIES times in all, or tells the person
# with its text. The record a copy of the server's reads is the one the server keeps: a prompt only the Kit's copy had
# is not in it.
TYPED_START = 300     # seconds a prompt the Kit typed in may take to start its turn (the copy's connector hold, hooks)
TYPED_TRIES = 3       # times the Kit types a prompt in before it tells the person that it did not go in
TYPED_MAX = 86400     # seconds after it first typed a prompt in that the Kit still types it in again; then it tells
HANDOVER_GRACE = 30   # seconds after the server's copy of a session starts in which a handover waits for the Kit's
                      # copy, if it still works and has not stood down: a server's copy can fail as it starts. After
                      # that the server's copy holds the session (DESIGN-DECISIONS.md)
TYPED_HOLD = 7200     # seconds the effort hook holds its changes at most for a prompt the Kit typed in
END_STOPS = ('end_turn', 'stop_sequence', 'max_tokens', 'refusal')  # an assistant message that ends a turn
TURN_ENDS = ('stop_hook_summary', 'turn_duration')  # Claude Code's own system lines after a turn
RUNS_WHY = ('a turn still runs, and a message that arrives in it can only raise the level. A check at 10, 25 or 50 steps '
            'can lower it')
HOLD_WHY = ("the Kit's copy has not answered the prompt the Kit typed in. A change now makes this Mac's server take "
            "control of the session")  # the effort hook sends no level then (typed_waits())
TYPED_WHY = {  # why the copy that received a prompt ended before it answered, in the words of the log and the person's message
    'handover': "this Mac's server took control of the session",
    'standdown': 'a copy in another place took control of the session',
    'archived': 'the session was archived',
    'quit': 'the Claude app quit and archived the session, so the Kit started its copy again',
    'halt': 'the Mac shut down',
    'stopped': 'its copy stopped',
    'missing': 'its copy did not take the prompt',
}


def hm(t):
    return time.strftime('%-I:%M %p', time.localtime(t))


def plain(text):
    """Text as both sides of a search have it: each run of spaces and line breaks as one space, and no invisible
    characters. Claude Code takes those out of a prompt (a zero-width space in a supplier's mail), so the record of a
    prompt that the Kit typed in can lack characters that the Kit's copy has."""
    return re.sub(r'\s+', ' ', ''.join(c for c in text or '' if c.isspace() or unicodedata.category(c) not in ('Cf', 'Cc')))


def needle_of(text):
    """The words that find a prompt the Kit typed in, in the session's record: its first 160 characters, as plain()
    gives them."""
    return plain(text).strip()[:160]


def typed_list(cse, s=None):
    """The prompts the Kit typed into a session that have no answer yet (see above), oldest first."""
    return [r for r in (((s if s is not None else peek()).get('typed') or {}).get(cse) or []) if isinstance(r, dict)]


def typed_edit(cse, edit):
    """Change one session's prompts under the state lock: edit(list) gives the new list. A prompt that goes loses its
    file too."""
    with state() as s:
        t = s.setdefault('typed', {})
        old = [r for r in t.get(cse) or [] if isinstance(r, dict)]
        new = edit([dict(r) for r in old])
        if new:
            t[cse] = new
        else:
            t.pop(cse, None)
    keep_files = {r.get('file') for r in new}
    for r in old:
        if r.get('file') and r['file'] not in keep_files:
            try:
                os.unlink(r['file'])
            except OSError:
                pass


def typed_in(w, cse, tp, prompt, now, level, reason, again):
    """The Kit typed `prompt` into its own copy of a session (wait.py bring_back(), cards.py type_in()): it goes in
    `typed` in the state file until the session answers it (confirm_typed()), with its text in typed/<id>.txt in the
    Kit's folder. The prompts in `again` (typed in before, and lost: wait.py redeliver()) count one more try each; a
    message that only types those in again (w['again']) adds no new one."""
    url = w.get('session_url') or 'https://claude.ai/code/session_' + cse.split('_', 1)[-1]
    source = w.get('source') or ('a wait' if w.get('kind') else 'the Kit')

    def edit(rs):
        for r in rs:
            if r.get('id') in again:
                r.update(at=now, tries=(r.get('tries') or 1) + 1, level=level, reason=reason)
                for k in ('lost', 'taken', 'seen', 'waits_said', 'fail_said'):
                    r.pop(k, None)
        if not w.get('again'):
            rid = uuid.uuid4().hex[:10]
            folder = os.path.join(os.path.dirname(STATE), 'typed')
            os.makedirs(folder, exist_ok=True)
            path = os.path.join(folder, rid + '.txt')
            with open(path, 'w') as f:
                f.write(prompt)
            rs.append({'id': rid, 'file': path, 'needle': needle_of(prompt), 'at': now, 'first_at': now, 'tries': 1,
                       'source': source, 'title': w.get('title', ''), 'transcript': tp, 'cwd': w.get('cwd') or '',
                       'level': level, 'reason': reason, 'url': url})
        return rs
    typed_edit(cse, edit)


def typed_state(tp, rec, before=None):
    """Where a prompt the Kit typed in stands in the session's record, and when its line was written: ('answered' (its
    turn ended), 'card' (its turn did not end, and it asked the person on a question card: the session did what the
    prompt said, so the prompt never goes again), 'waiting' (it is in the record, or in Claude Code's queue, and its turn
    did not end) or 'missing', that time or None). Only lines from when the Kit typed it count, and with `before` (when another copy took the session
    over) only lines from before then: what the Kit's copy wrote after that reached no one. Once a check saw its line
    (`seen` on the record, confirm_typed()), it counts as in the record, also when its turn wrote more than the last
    ENDS_TAIL read since then."""
    needle = plain(rec.get('needle'))
    if not needle or not tp:
        return 'missing', None
    seen = rec.get('seen')
    found, since = ('waiting', seen) if seen else ('missing', rec.get('at', 0) - 5)
    for raw in tail_bytes(tp, ENDS_TAIL).split(b'\n'):
        if b'"timestamp"' not in raw:
            continue
        try:
            x = json.loads(raw)
        except ValueError:
            continue
        t = iso_time(x.get('timestamp'))
        if t < since or (before and t >= before) or x.get('isSidechain'):
            continue
        typ = x.get('type')
        msg = x.get('message') if isinstance(x.get('message'), dict) else {}
        if typ == 'user' and not x.get('isMeta') and x.get('toolUseResult') is None:
            if needle in plain(text_of(msg.get('content'))):
                found, seen = 'waiting', seen or t
        elif typ == 'queue-operation':
            if found == 'missing' and needle in plain(str(x.get('content') or '')):
                found = 'waiting'
        elif found in ('waiting', 'card') and ((typ == 'assistant' and msg.get('stop_reason') in END_STOPS)
                                               or (typ == 'system' and x.get('subtype') in TURN_ENDS)):
            found = 'answered'
        elif found == 'waiting' and typ == 'assistant' and isinstance(msg.get('content'), list) and any(
                isinstance(b, dict) and b.get('type') == 'tool_use' and b.get('name') in cards().TOOLS for b in msg['content']):
            found = 'card'
    return found, seen


def copy_record(pid):
    """Claude Code's own record of a copy (~/.claude/sessions/<pid>.json: status, statusUpdatedAt in ms, waitingFor,
    sessionId, ...), or {} with none."""
    try:
        with open(os.path.join(CLAUDE_DIR, 'sessions', '%s.json' % pid)) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def copy_state(pid):
    """What Claude Code's own record of a copy says (copy_record()): (its status, such as 'idle' or 'busy', and what it
    waits on from the person, such as a permission), or ('', '') with no record."""
    d = copy_record(pid)
    return str(d.get('status') or ''), str(d.get('waitingFor') or '')


def kit_copy_works(cse, a, cid, rows=None, now=None, only_ends=False):
    """What still works in the Kit's own copy of a session, in words for the log; [] when nothing does: its turn runs
    (Claude Code's own record of the copy, ~/.claude/sessions/<pid>.json, says it is not idle, and it waits on no one:
    a question to the person can't be answered in that copy any more), a prompt the Kit typed in has no answer yet and
    the copy got it moments ago (TYPED_START), or its agents, background commands or Monitors run (copy_work(), as
    before a bring-back). `only_ends`: of those three its agents only, as a command or a Monitor can run for ever."""
    now = now or time.time()
    rows = rows if rows is not None else ps_rows()
    tp = a.get('transcript') or ''
    out = []
    for pid, kind in sorted(copies(cse, cid, rows).items()):
        if kind == 'kit':
            status, waiting = copy_state(pid)
            if status and status != 'idle' and not waiting:
                out.append('its turn runs')
                break
    for rec in typed_list(cse):
        if not rec.get('lost') and now - rec.get('at', 0) < TYPED_START and typed_state(tp, rec)[0] in ('waiting', 'missing'):
            out.append('it has not answered the prompt the Kit typed in at %s' % hm(rec['at']))
            break
    try:
        work = copy_work(tp, cse, 'kit', rows)[0]
    except Exception as e:
        work = None
        log(f'error  {cse} could not read what runs in the Kit\'s copy: {e!r}'[:300])
    if work and only_ends:
        work = {'agents': work['agents']}
    if work_ids(work):
        out.append(work_words(work))
    return out


def confirm_typed(cse, title, tp):
    """keep(), every 15 seconds: each prompt the Kit typed into a session that the session answered goes, with a
    `prompt in` line. The first time it sees a prompt's line, it keeps when (`seen`): a long turn can write more than
    the part of the record typed_state() reads."""
    done, seen = [], {}
    for r in typed_list(cse):
        if r.get('lost'):
            continue
        state_, at = typed_state(tp, r, r.get('taken'))
        if state_ == 'answered':
            done.append(r)
        elif state_ in ('waiting', 'card') and at and not r.get('seen'):
            seen[r['id']] = at
    if seen:
        typed_edit(cse, lambda rs: [dict(r, seen=seen[r['id']]) if r.get('id') in seen else r for r in rs])
    if not done:
        return
    ids = {r['id'] for r in done}
    typed_edit(cse, lambda rs: [r for r in rs if r.get('id') not in ids])
    for r in done:
        log(f'prompt in     {cse} "{title}" answered the prompt the Kit typed in at {hm(r["at"])} ({r.get("source") or "the Kit"})'
            + (f', try {r.get("tries")} of {TYPED_TRIES}' if (r.get('tries') or 1) > 1 else ''))


def mark_taken(cse, when):
    """Another copy took the session over at `when`: what the Kit's copy writes from then on does not count as an
    answer to a prompt the Kit typed in (typed_state())."""
    if any(not r.get('lost') and not r.get('taken') for r in typed_list(cse)):
        typed_edit(cse, lambda rs: [dict(r, taken=when) if not r.get('lost') and not r.get('taken') else r for r in rs])


def settle_typed(cse, title, tp, cid, rows, now=None):
    """keep(): the Kit's copy is idle (Claude Code's own record of it says so, and it waits on no one), and a prompt it
    got TYPED_START ago has no clear end of its turn: a turn that ended another way (an error, a stop) showed as it
    came, so the prompt counts as answered; a prompt that is not in the record at all did not go in, and goes again."""
    now = now or time.time()
    old = [r for r in typed_list(cse) if not r.get('lost') and now - r.get('at', 0) > TYPED_START]
    pids = [p for p, kind in copies(cse, cid, rows).items() if kind == 'kit'] if old else []
    if len(pids) != 1 or copy_state(pids[0]) != ('idle', ''):
        return
    seen = {r['id']: typed_state(tp, r, r.get('taken'))[0] for r in old}
    done = {r['id'] for r in old if seen[r['id']] in ('waiting', 'card')}
    if done:
        typed_edit(cse, lambda rs: [r for r in rs if r.get('id') not in done])
        for r in old:
            if r['id'] in done:
                log(f'prompt in     {cse} "{title}" ended its turn for the prompt the Kit typed in at {hm(r["at"])} '
                    f'({r.get("source") or "the Kit"}) with no mark of an answer, so the Kit counts it as answered')
    missing = {r['id'] for r in old if seen[r['id']] == 'missing'}
    if missing:
        lose_typed(cse, title, tp, 'missing', only=missing)


def lose_typed(cse, title, tp, why, only=None):
    """The Kit's copy of a session ended (`why`, a key of TYPED_WHY): each prompt the Kit typed into it that the
    session did not answer is lost, and wait.py redeliver() types it in again (or tells the person); one it answered
    goes, as in confirm_typed(). So does one whose turn came to a question card: typed in again, it would only ask the
    same card again (cards.py look() asks what is still open). `only`: the ids of the prompts it is about, else all."""
    confirm_typed(cse, title, tp)
    carded = [r for r in typed_list(cse) if not r.get('lost') and (only is None or r.get('id') in only)
              and typed_state(tp, r, r.get('taken'))[0] == 'card']
    if carded:
        gone_ = {r['id'] for r in carded}
        typed_edit(cse, lambda rs: [r for r in rs if r.get('id') not in gone_])
        for r in carded:
            log(f'prompt in     {cse} "{title}" asked you on a question card for the prompt the Kit typed in at '
                f'{hm(r["at"])} ({r.get("source") or "the Kit"}), so it does not go again')
    lost = [r for r in typed_list(cse) if not r.get('lost') and (only is None or r.get('id') in only)]
    if not lost:
        return
    now = time.time()
    ids = {r['id'] for r in lost}
    typed_edit(cse, lambda rs: [dict(r, lost={'at': now, 'why': why}) if r.get('id') in ids else r for r in rs])
    for r in lost:
        last = (r.get('tries') or 1) >= TYPED_TRIES or why == 'archived'
        log(f'prompt lost   {cse} "{title}" the copy that received the prompt the Kit typed in at {hm(r["at"])} '
            f'({r.get("source") or "the Kit"}) ended before it answered: {TYPED_WHY.get(why, why)}; '
            + ('the Kit tells you, with its text' if last else 'the Kit types it in again')
            + f' | {needle_of(r.get("needle"))[:80]}')


def in_server_copy():
    """Whether this hook runs in this Mac's server's copy of a session (its Claude Code has --sdk-url)."""
    pid = os.environ.get('CLAUDE_PID', '')
    if not pid:
        return False
    args = subprocess.run(['ps', '-ww', '-o', 'args=', '-p', pid], capture_output=True, encoding='utf-8', errors='replace').stdout
    return '--sdk-url' in args


def typed_waits(sid):
    """The prompt the Kit typed into its own copy of the session that has no answer yet, or None. While there is one,
    the effort hook sends no level through the server: a change sent there makes this Mac's server start its own copy
    of a session it ran before, which takes the session over. The Kit's copy then stands down (code 4090) before it
    answers, and the server's copy reads the session's record as the server keeps it, without the prompt. So
    bring_back() starts the copy at the level the effort check picks for the prompt (start_screen()), and the next
    prompt sets the level again."""
    s = peek()
    if sid not in ((s.get('keep') or {}).get('alone') or {}):
        return None
    rec = next((r for r in typed_list(sid, s) if not r.get('lost') and time.time() - r.get('at', 0) < TYPED_HOLD), None)
    if rec and in_server_copy():  # the server runs it now: a change there starts nothing new
        return None
    return rec


def list_short(chats, more, seen, now):
    """Whether a read of the list of sessions is not all of it: (kind, words for the log, seen). kind 'more': the
    account has more chats than the pages read, so a chat that is not in the read is not known, and the chats in it
    are as the server lists them. 'fewer': far fewer chats than the last complete read had (`seen`: {n, low}, in
    keep.list in the state file), until that count has lasted KEEP_SETTLE: the read looks incomplete, and keep()
    stops no copy on it. '' when it is complete; its count is then the one to compare the next reads with."""
    if more:
        return 'more', (f'the account has more sessions than the {len(chats)} in the list that the Kit reads: a '
                        'session that is not in the list is not known, and stays as it is'), seen
    n, low = seen.get('n', 0), seen.get('low') or now
    if len(chats) * KEEP_FEWER < n and now - low < KEEP_SETTLE:
        return 'fewer', (f'the list of sessions looks incomplete (it has {len(chats)}, and the last complete read had '
                         f'{n}): the Kit stops no copy as archived on such a read'), {'n': n, 'low': low}
    return '', '', {'n': len(chats)}


def not_sure(sid, a, st, listed, short, now):
    """Why keep() can't tell that the person archived a session it runs on its own; '' when it is archived for sure.
    For sure: the list of sessions gives it the status archived, and a read of the session itself (chat_status())
    says archived too. Not in the list, another status, a list that looks incomplete (`short` is 'fewer':
    list_short()), a read of the session that fails or says active: not known. After a read of the session that did
    not say archived, the next one is KEEP_ASK later (`asked` on the session in keep.alone)."""
    if st != 'archived':
        return f'status {st or "none"} in the list of sessions' if listed else 'not in the list of sessions'
    if short == 'fewer':
        return 'archived in a list of sessions that looks incomplete'
    asked = a.get('asked') or {}
    if now - asked.get('at', 0) < KEEP_ASK:
        return asked.get('why', '')
    own = chat_status(sid)
    if own == 'archived':
        return ''
    why = 'archived in the list of sessions, but ' + ('active in' if own else 'with no status from') + ' a read of the session itself'
    a['asked'] = {'at': now, 'why': why}
    return why


def app_process():
    """The Claude app's own process on this Mac, (its id, when it started), or None when it does not run."""
    out = subprocess.run(['ps', '-xww', '-o', 'pid=,lstart=,command='], capture_output=True, encoding='utf-8',
                         errors='replace').stdout
    for line in out.splitlines():
        p = line.split(None, 6)  # 712 Mon Jan 5 10:00:00 2026 /Applications/Claude.app/Contents/MacOS/Claude
        if len(p) == 7 and re.match(r'/.*/Claude\.app/Contents/MacOS/Claude( -|$)', p[6]):
            try:
                return int(p[0]), time.mktime(time.strptime(' '.join(p[1:6]), '%a %b %d %H:%M:%S %Y'))
            except ValueError:
                pass
    return None


def app_quits(k, now):
    """What keep() remembers of the Claude app between its checks: (app, quits). `app`: {pid, start, seen}, its process
    and when a check last saw it, {} when it does not run. `quits`: the last KEEP_QUITS times it ended, [{seen, gone,
    next}]: a check saw that process for the last time, a check found it gone, and the next one started. The process
    has an end for each way the app ends (a quit, an update, a crash), and a new id and start time when the app quits
    and starts again between two checks."""
    was, quits = k.get('app') or {}, [dict(q) for q in k.get('quits') or []]
    p = app_process()
    if was and not (p and p[0] == was['pid'] and abs(p[1] - was['start']) < 2):
        quits.append({'seen': was['seen'], 'gone': now})
    if p and quits and not was and p[1] < quits[-1]['seen'] - QUIT_CLOCK:
        quits.pop()  # the same process all along: the read before this one failed
    elif p and quits and not quits[-1].get('next') and p[1] >= quits[-1]['seen'] - QUIT_CLOCK:
        quits[-1]['next'] = p[1]
    return ({'pid': p[0], 'start': p[1], 'seen': now} if p else {}), quits[-KEEP_QUITS:]


APP_QUIT = re.compile(rb'^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\S* \[\w+\] (?:beforeQuit: handler fired|\[CCD\] Stopping \d+ active '
                      rb'session)', re.M)


def quit_lines():
    """When the Claude app said in its log (and the one before it) that it quits, as Unix times."""
    out = set()
    for path in (CLAUDE_LOG, CLAUDE_LOG.replace('main.log', 'main1.log')):
        for m in APP_QUIT.finditer(tail_bytes(path, 4_000_000)):
            out.add(time.mktime(time.strptime(m.group(1).decode(), '%Y-%m-%d %H:%M:%S')))
    return sorted(out)


def quit_at(t, quits):
    """Whether the Claude app quit at the time `t` of an archive. Its process says that it ended between two checks
    (app_quits()). The line that it writes in its log as it quits says which second: `t` must be in the QUIT_AFTER
    seconds from that line, so an archive just before the quit is not the quit's, and not after the app started again.
    With no such line (a crash, or other words in the log) the process alone is enough, when the two checks were at
    most QUIT_GAP apart."""
    for q in quits:
        last = min(q['gone'] + QUIT_AFTER, q['next'] + QUIT_CLOCK if q.get('next') else q['gone'] + QUIT_AFTER)
        if not q['seen'] - QUIT_AFTER <= t <= last:
            continue
        said = [x for x in quit_lines() if q['seen'] - QUIT_AFTER <= x <= last]
        if any(x - QUIT_CLOCK <= t <= x + QUIT_AFTER for x in said):
            return True
        if not said and t >= q['seen'] - QUIT_CLOCK and q['gone'] - q['seen'] <= QUIT_GAP:
            return True
    return False


def newest_archive(sid):
    """The session's newest archive event, (when, whether a copy of it that ended made it), or None when its events show
    none. Claude Code that archives its session as it ends first writes a worker_shutting_down event, at most EXIT_MARK
    before; the archive of a person has none. A mark from before another archive belongs to that one. Raises when the
    events can't be read."""
    rows, cursor = [], ''
    for _ in range(5):
        d = api('GET', f'https://api.anthropic.com/v1/code/sessions/{sid}/events?limit=100' + (f'&cursor={cursor}' if cursor else ''))
        if not isinstance(d.get('data'), list):
            raise ValueError('an answer with no list of events')
        for e in d['data']:
            p = e.get('payload')
            try:
                p = p if isinstance(p, dict) else json.loads(p or '{}')
            except ValueError:
                p = {}
            q = p.get('request') if isinstance(p.get('request'), dict) else p
            rows.append((int(e.get('sequence_num') or 0), iso_time(e.get('created_at')), q.get('subtype'), q.get('reason')))
        rows.sort(reverse=True)
        ends = [i for i, r in enumerate(rows) if r[2:] == ('end_session', 'archived')]
        cursor = d.get('next_cursor')
        if not cursor or (ends and rows[-1][1] < rows[ends[0]][1] - EXIT_MARK):
            break
    if not ends:
        return None
    at, older = rows[ends[0]][1], rows[ends[0] + 1:ends[1] if len(ends) > 1 else None]
    return at, any(r[2] == 'worker_shutting_down' and at - r[1] <= EXIT_MARK for r in older)


def quit_archive(sid, title, app, quits):
    """When the Claude app archived a session as it quit (the Unix time of the archive event). 0 when the person archived
    it, or it can't be told. None when it is too early: the archive can show before the app's process is gone.
    Not the person: the newest archive has the mark of a copy that ended (newest_archive()), and the app quit then
    (quit_at()). With no mark, no quit then, or events that can't be read, it counts as the person's archive, which
    always wins. Called only when keep() is about to take a session as archived."""
    if not app and not quits:
        return 0
    try:
        at, ended = newest_archive(sid) or (0, False)
    except Exception as e:
        log(f'keep   {sid} "{title}" what archived it can\'t be read, so the Kit takes it as your archive: {e!r}'[:300])
        return 0
    if not ended:
        return 0
    return at if quit_at(at, quits) else None if time.time() - at < QUIT_AFTER else 0


def put_back(sid, a, title, at):
    """The Claude app's quit archived a session that the Kit runs, or ran until the app took it: put it back in the
    person's list (unarchive() in set-session-effort.py), logged once for each archive, and mark it for quit_back():
    `quit` on it, {at (the archive), since, what}. Each archive counts once (`quit_done`): False when the session still
    shows as archived by the same one after its copy started again, and keep() then stops it as before."""
    if a.get('quit_done') == at:
        return False
    if (a.get('quit') or {}).get('at') != at:
        a['quit'] = {'at': at, 'since': time.time()}
        log(f'keep   {sid} "{title}" the Claude app archived it as it quit at {hm(at)}, not you, so the Kit puts it back '
            'in your list and runs it again in one copy')
    try:
        code, d = sse().unarchive(sid)
    except Exception as e:
        code, d = 0, repr(e)
    if not 200 <= code < 300 and not a['quit'].get('failed'):  # its new copy does it too, as it connects (point_at())
        log(f'keep   {sid} "{title}" could not be unarchived now ({code}: {str(d)[:120]}); its new copy does it when it connects')
        a['quit']['failed'] = True
    return True


def quit_back(sid, a, cid, name, title, up, rows, now):
    """keep(), each check, for a session that the Claude app's quit archived (put_back()), until one copy that answers
    runs it again. Returns 'on' while keep() has nothing more to do for it in this check, 'kept' when the Kit's copy has
    the link again, and 'app' when the Claude app runs it again.
    A Kit copy that is still up proves nothing: the app's copy had the link when it archived the session, so the Kit's
    copy had lost it, and it does not connect again by itself. So that copy ends (end_copy(), which archives nothing)
    and a new one starts on the link. Its turn, its agents and a prompt that the Kit typed in can end first, QUIT_WAIT
    at most. A background command or a Monitor can run for ever, so it ends with the copy. note_stopped() tells the
    session what stopped, and a typed prompt with no answer goes again (lose_typed()). The copy stays only when it has
    the link for sure, LINK_LOST after the unarchive: Claude Code's record of it names the link, and the server says
    that a copy is connected."""
    q, has = a['quit'], app_has(sid, cid, rows, now)
    if up and not has:
        if now - q['since'] > LINK_LOST and copy_linked(cid, rows, sid) and live(sid).get('connection_status') == 'connected':
            log(f'keep   {sid} "{title}" its copy connected to its link again, so it stays')
            return 'kept'
        works = kit_copy_works(sid, a, cid, rows, now, only_ends=True) if now - q['since'] < QUIT_WAIT else []
        if works:
            words = '; '.join(works)
            if q.get('what') != words:
                log(f'keep   {sid} "{title}" its copy lost the link to the app and still works ({words}); the Kit starts '
                    f'it again when that ends, {QUIT_WAIT // 60} minutes at most')
                q['what'] = words
            return 'on'
    if up:
        work = end_kit_copy(sid, a, name)
        if work:
            note_stopped(sid, title, work, 'quit')
    lose_typed(sid, title, a['transcript'], 'quit')
    if has:
        return 'app'
    if app_lets_go(sid, cid, title, a['transcript'], a, rows):  # one session, one copy
        start_again(sid, a, title, 'the Claude app archived it as it quit')
        a['quit_done'] = a.pop('quit')['at']
    return 'on'


def start_again(sid, a, title, why):
    """keep(): start a copy of the Kit's own again for a session in keep.alone, on its link, from where it left off."""
    try:
        point_at(a['transcript'], sid, waiting_since_reply(chat_events(sid))[0])
    except Exception as e:
        log(f'keep   {sid} couldn\'t read where it left off: {e!r}'[:200])
    start_alone(a['transcript'], a.get('model', ''))
    a.update(at=time.time(), tries=0)
    a.pop('halted', None)
    log(f'start  {sid} "{title}" ran on its own, had stopped, and {why}; started it on its own again')


def give_to_app(sid, a, in_app, now):
    """keep(): the Claude app has a session that the Kit's copy ran: remember it in keep.in_app, so that it comes back when
    the app has it no more (from_app())."""
    in_app[sid] = dict({k: a[k] for k in ('transcript', 'title', 'model', 'own', 'quit_done') if a.get(k)}, at=now)


def from_app(sid, g, in_app, alone, status, short, app, quits, rows, now, dry):
    """keep(), each check, for a session that the Claude app took over from the Kit's copy (give_to_app()). While the app
    has a copy of it, the Kit starts nothing. It goes back to keep.alone, where one copy of the Kit's runs it:
    - when the app's quit archived it (quit_archive()), at once;
    - when the app has no copy of it in two checks, and it is not archived: as a session that stopped.
    It is forgotten when the person archived it, and when the list does not show it for KEEP_FORGET."""
    title, st = g.get('title', ''), status.get(sid)
    if st not in ('active', 'archived'):
        if now - g.get('listed', g.get('at', 0)) > KEEP_FORGET:
            in_app.pop(sid)
        return
    g['listed'] = now
    has = app_has(sid, os.path.basename(g['transcript'])[:-len('.jsonl')], rows, now)
    if st == 'archived':
        if not_sure(sid, g, st, True, short, now):
            return
        at = quit_archive(sid, title, app, quits)
        if at is None or (at and has):  # too early to tell, or the app started again and connects it
            return
        if dry:
            print(f'would {"bring back" if at else "leave archived"} {sid} "{title}", which the Claude app had')
            return
        if not at or not put_back(sid, g, title, at):
            log(f'keep   {sid} "{title}" was archived while the Claude app had it; the Kit leaves it so')
            in_app.pop(sid)
            return
        status[sid] = 'active'
    elif has:
        g.pop('gone', None)
        return
    elif now - g.setdefault('gone', now) < 10:  # its archive can still be on its way
        return
    elif dry:
        print(f'would run {sid} "{title}" again: the Claude app has no copy of it any more')
        return
    else:
        log(f'keep   {sid} "{title}" the Claude app has no copy of it any more, so the Kit runs it again')
    alone[sid] = dict({k: v for k, v in g.items() if k not in ('gone', 'listed', 'asked')}, at=0)
    in_app.pop(sid)


def kit_server(pid):
    """Whether process `pid` is the Kit's own Remote Control server: its environment has the mark that the Kit's
    LaunchAgent sets, or the STY of the server's screen (Server.isCopy in Sources/Server.swift). A `claude rc` that a
    person starts has neither."""
    out = subprocess.run(['ps', '-wwE', '-o', 'command=', '-p', str(pid)], capture_output=True, encoding='utf-8',
                         errors='replace').stdout
    return bool(re.search(r' (STTARK_KIT_SERVER=com\.sttark\.claude-rc|STY=\d+\.claude-rc)(\s|$)', out))


def may_be_empty(c, now):
    """Whether the list of sessions allows that `c` is the session that the server makes for itself as it starts, with
    nothing in it: Claude Code made it (not the Claude app, not a builder), no tokens used, no message since."""
    made, cfg = iso_time(c.get('created_at')), c.get('config') or {}
    used = ((c.get('external_metadata') or {}).get('context_usage') or {}).get('used_tokens')
    return (c.get('status') == 'active' and cfg.get('origin') == 'claude_code_cli' and not used
            and 0 < made <= now - KEEP_EMPTY and iso_time(c.get('last_event_at')) - made < 5)


def is_empty(sid):
    """Whether session `sid` has nothing in it and no one has it open, from a read of the session and all its events.
    False when that can't be told, and when it was archived before: then the person put it back in the list."""
    d = live(sid)
    if d.get('status') != 'active' or d.get('worker_status') != 'idle' or d.get('client_presence') or d.get('foreground_active'):
        return False
    cursor = ''
    for _ in range(5):
        r = api('GET', f'https://api.anthropic.com/v1/code/sessions/{sid}/events?limit=100' + (f'&cursor={cursor}' if cursor else ''))
        if not isinstance(r.get('data'), list):
            return False
        for e in r['data']:
            p = e.get('payload')
            p = p if isinstance(p, dict) else json.loads(p or '{}')
            if e.get('event_type') in ('user', 'assistant', 'result') or (p.get('request') or {}).get('subtype') == 'end_session':
                return False
        cursor = r.get('next_cursor')
        if not cursor:
            return True
    return False


def archive_empty(chats, running, envs, tried, now, dry=False):
    """Archive the empty session that the Kit's server makes for itself. `claude rc` makes one session as it starts, "so
    you have somewhere to type", when the one it made before is archived. The Kit starts the server again for each new
    Claude Code, so an empty session named after the Mac came into the person's list each time.
    Not with `--no-create-session-in-dir`: with it Claude Code archives every session of the server when the server
    stops, so each start again would take all the person's sessions out of the list.
    `envs`: the server's environments as saved by an earlier check, so a new Mac learns its own from this session
    before it goes. `tried`: {id: when} of those looked at and left, looked at again after KEEP_RETRY."""
    rows = []
    for c in chats:
        sid, title = c['id'], c.get('title') or ''
        if sid not in running or c.get('environment_id') not in envs or not may_be_empty(c, now) \
                or now - tried.get(sid, 0) < KEEP_RETRY:
            continue
        rows = rows or ps_rows()
        parent = {pid: up for pid, up, _ in rows}
        if not any(kit_server(parent[p]) for p, kind in copies(sid, '', rows).items() if kind == 'server'):
            continue
        tried[sid] = now
        try:
            if not is_empty(sid):
                continue
            if dry:
                print(f'would archive {sid} "{title}": the server made it as it started, and it is empty')
                continue
            code, d = sse().archive(sid)
        except Exception as e:
            log(f'keep   {sid} "{title}" can\'t be read or archived, though it looks empty: {e!r}'[:300])
            continue
        if 200 <= code < 300 or code == 409:
            log(f'keep   {sid} "{title}" the server made it as it started, and it is empty, so the Kit archived it')
        else:
            log(f'keep   {sid} "{title}" is empty, but the Kit could not archive it: HTTP {code} {json.dumps(d)[:120]}')
    for sid in [s for s, at in tried.items() if now - at > KEEP_FORGET]:
        tried.pop(sid)


def keep(dry=False, server_down=False):
    """Every 15 seconds, from the app: keep every chat on this Mac running unless it's archived, in one copy.
    A Mac restart ends every chat, and the server only starts a chat again when something reaches it. Each stopped
    chat gets its own effort level sent to it again, which makes the server start it on the same link with its
    whole conversation, and shows nothing in the chat.
    The server won't start a chat that was archived and then unarchived, so after KEEP_MOVE wakes that bring
    nothing, move() starts it as a chat of its own (`alone`). After a restart those are woken through the server
    first like any other chat; only after KEEP_MOVE wakes that bring nothing are they started on their own again,
    pointed at the same link (point_at()).
    A copy can come up on a new link instead (start_alone()): in the first LINK_LOOK seconds after a start, and
    before its link's archived status stops it, keep() reads the link the copy runs on now (copy_link()). On a new
    link the chat follows it (adopt()), and the copy stays: only a copy whose own link is archived is stopped.
    One chat, one copy: once the server runs a chat that was started on its own, or the copy it runs in was taken
    over elsewhere (code 4090), that copy is quit and the chat is dropped from `alone`. Before keep() starts a copy of
    its own, it ends the one that the Claude app runs, when that one is idle, and waits while it works (app_lets_go());
    when the person opens the chat in the app after that, the app takes it over (stood_down(), app_took()), and the Kit
    leaves it there and remembers it (`in_app`, from_app()) for when the app has it no more. A taken-over copy stays
    open doing nothing, and while it lives, reminders for the chat are sent in a form only it reads, so they're lost.
    When the Claude app quits, each copy it runs ends, and Claude Code archives the chat when that copy has its link.
    That is not the person's archive: before keep() takes a chat it runs, or one in `in_app`, as archived, it reads what
    archived it (quit_archive()). The quit's archive is undone, and one copy that answers runs the chat again
    (put_back(), quit_back()). The person's own archive always wins, also when it can't be told.
    The server's environment (the place the Claude app lists for this Mac) is learned from the chats it runs,
    and remembered for after a restart. The empty chat that the server makes for itself as it starts is archived
    once that is saved (archive_empty()).
    `server_down`: the Kit's own server is not connected (it starts, waits on a question, or fails), which the app
    knows from its screen. A `claude rc` process is there, but a wake can't reach it, and after two wakes every chat
    on it was started on its own, so each ran twice once the server came back. Its chats wait for it instead."""
    import fcntl
    lock = open(os.path.join(os.path.dirname(STATE), 'keep.lock'), 'w')
    try:  # one at a time: starting a chat can take longer than the gap between checks
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return
    try:  # the Mac shuts down (halt_copies()): a copy started or woken now would get the system's SIGTERM
        if time.time() - os.path.getmtime(os.path.join(os.path.dirname(STATE), 'halt')) < KEEP_HALT:
            return
    except OSError:
        pass
    ps = processes()
    running = server_chats(ps)
    if running is None:
        return
    k = peek().get('keep') or {}
    app, quits = app_quits(k, time.time())
    try:
        chats, more = all_chats()
    except Exception as e:
        log(f'keep   can\'t list chats: {e!r}'[:300])
        if not dry and (app, quits) != (k.get('app') or {}, k.get('quits') or []):
            with state() as s:  # a quit of the Claude app is remembered also when the list can't be read
                s.setdefault('keep', {}).update(app=app, quits=quits)
        return
    k = peek().get('keep', {})
    envs = set(k.get('envs', [])) | {c.get('environment_id') for c in chats if c['id'] in running}
    envs.discard(None)
    envs.discard('')
    now, woke, alone, in_app = time.time(), k.get('woke', {}), k.get('alone', {}), k.get('in_app') or {}
    status = {c['id']: c.get('status') for c in chats}
    # A read that is not all of the list is logged once for each run of such reads (list_short()).
    short, words, listed = list_short(chats, more, k.get('list') or {}, now)
    if short and short != k.get('short') and not dry:
        log(f'keep   {words}')

    # chats running on their own. The Kit ends a copy with end_copy(), which never archives the chat, and before
    # the Mac shuts down it ends them all that way (halt_copies(), which marks them `halted`). Only the person
    # archives: archived while it's still running, or while it was halted, means the person archived it, so it's
    # stopped and forgotten. A copy that ended any other way (a forced shutdown, a crash) may have archived the
    # chat as it ended, so that one is started again even when it shows as archived, pointed at the same link.
    # A copy started again is pointed at its link, which Claude Code may not reattach: then it runs on a new link,
    # which the chat follows (below). Archived means archived for sure (not_sure()). A chat that the list does not
    # show, or shows with another
    # status, is not known: its copy and the prompts the Kit typed in stay, nothing is started, and it is logged
    # once (`unsure` on it), until the list shows it again.
    by_id = {c['id']: c for c in chats}
    rows = []  # every process, read once, when a copy's work is looked at
    for sid, g in list(in_app.items()):  # the ones that the Claude app took over
        if sid in alone or sid in running:  # a copy of the Kit's or of the server's runs it again
            in_app.pop(sid)
            continue
        rows = rows or ps_rows()
        from_app(sid, g, in_app, alone, status, short, app, quits, rows, now, dry)
    apps = app_conversations() if alone else set()
    for sid, a in list(alone.items()):
        a['transcript'] = copy_file(a['transcript'])  # the file the Kit's copy writes (an older record names the server's)
        cid = os.path.basename(a['transcript'])[:-len('.jsonl')]
        name, title = 'kit-' + cid[:8], a.get('title', '')
        up = bool(kit_copy_re(cid).search(ps))
        typed = [r for r in typed_list(sid) if not r.get('lost')]  # prompts the Kit typed in, with no answer yet
        if typed and not dry:
            confirm_typed(sid, title, a['transcript'])
        # Another copy has the session: the server runs it now (handover), or the Kit's copy was taken over elsewhere
        # and stood down (code 4090): its own copy goes, so reminders reach the other copy. A server's copy can fail as
        # it starts, so for HANDOVER_GRACE after its start, while the Kit's copy has not stood down and still works (its
        # turn runs, a prompt the Kit typed in has no answer yet, or its agents, background commands or Monitors run:
        # kit_copy_works()), the Kit waits. After that the server's copy holds the session: the Kit's copy reaches no
        # one, a message the person sends runs in both copies, and both write into the same record. So the Kit ends its
        # copy, note_stopped() keeps the list of work that stopped for the session's next prompt, and a prompt the Kit
        # typed in with no answer goes again (lose_typed()): the server's copy reads the record the server keeps.
        # When the Claude app took it over, the Kit remembers that (give_to_app()). The app's quit can have archived it by
        # now: that one comes back at once (below).
        st, taken = status.get(sid), 'handover' if sid in running else ''
        if a.get('quit') and st == 'archived' and chat_status(sid) == 'active':
            st = 'active'  # the list is from before put_back()
        if up and not taken and not a.get('quit'):
            if cid in apps:
                rows = rows or ps_rows()
            if stood_down(name) or (cid in apps and app_took(sid, a, cid, rows, now)):
                taken = 'standdown'
        if taken == 'standdown' and st == 'archived' and not not_sure(sid, a, st, True, short, now):
            at = quit_archive(sid, title, app, quits)
            if at is None:
                continue
            if dry and at:
                print(f'would bring back {sid} "{title}", which the Claude app archived as it quit')
                continue
            if at and put_back(sid, a, title, at):
                st, taken = 'active', ''
        if taken:
            works, hold = [], a.get('hold') or {}
            since = hold.get('since') or now
            if up:
                rows = rows or ps_rows()
                srv = [p for p, kind in copies(sid, cid, rows).items() if kind == 'server']
                start = min(started(srv).values() or [since])  # when the server's copy started, else first seen
                if not dry:
                    mark_taken(sid, start)
                if taken == 'handover' and now - start < HANDOVER_GRACE and not stood_down(name):
                    works = kit_copy_works(sid, a, cid, rows, now)
            to_app = taken == 'standdown' and st != 'archived' and (
                app_has(sid, cid, rows, now) or bool(quits) and now - quits[-1]['gone'] < QUIT_GAP)
            where = ('the server runs it now' if taken == 'handover'
                     else 'its own copy was taken over elsewhere (code 4090)' + (', by the Claude app' if to_app else ''))
            if works:
                words = '; '.join(works)
                if dry:
                    print(f'would wait to hand over {sid} "{title}": {words}')
                elif hold.get('what') != words:  # once, and again when what works changes
                    log(f'{taken} {sid} "{title}" waits: {where}, but the Kit\'s copy still works ({words}); the Kit '
                        f'waits while the server\'s copy may still fail, {HANDOVER_GRACE} seconds at most')
                a['hold'] = {'since': since, 'what': words, 'why': taken}
                continue
            if dry:
                print(f'would hand over {sid} "{title}"' + (f' and quit {name}' if up else ''))
            else:
                if up:
                    cards().copy_ends(Me(), sid, a['transcript'], start)
                work = end_kit_copy(sid, a, name) if up else None
                waited = f' after it waited {max(1, round(now - since))} seconds' if hold else ''
                log(f'{taken} {sid} "{title}" {where}' + (f'; quit its own copy ({name}){waited}' if up else ''))
                if work:
                    note_stopped(sid, title, work, taken)
                lose_typed(sid, title, a['transcript'], taken)
                if to_app:
                    give_to_app(sid, a, in_app, now)
            alone.pop(sid)
            continue
        if a.pop('hold', None):  # the other copy is gone before the Kit's copy ended: the Kit's copy keeps the session
            log(f'keep   {sid} "{title}" the other copy ended, so the Kit\'s copy runs it on its own again')
            if not dry and typed:  # and what it writes from now on counts again
                typed_edit(sid, lambda rs: [{k: v for k, v in r.items() if k != 'taken'} for r in rs])
        if up and (now - a.get('at', 0) < LINK_LOOK or st == 'archived'):
            # the link the copy runs on now: one that Claude Code made because it could not reattach `sid` (after an
            # archive) is the chat's link from now on, and an archived `sid` does not stop the copy that serves it
            link = copy_link(a['transcript'])[1]
            if link and link != sid and status.get(link) != 'archived':
                if dry:
                    print(f'would follow {sid} "{title}" to the new link its copy runs on, {link}')
                else:
                    adopt(sid, link, title, a['transcript'], 'the Kit\'s copy came up on it', alone)
                continue
        stop = st == 'archived' and ((up and now - a.get('at', 0) > 120) or (not up and a.get('halted')) or bool(a.get('quit')))
        why = not_sure(sid, a, st, sid in status, short, now) if stop or st not in ('active', 'archived') else ''
        if why:
            if dry:
                print(f'would leave {sid} "{title}" as it is: {why}')
            elif a.get('unsure') != why:
                log(f'keep   {sid} "{title}" {why}, so the Kit can\'t tell that it is archived; left its copy and '
                    'the prompts typed into it as they are')
                a['unsure'] = why
            continue
        a.pop('unsure', None)
        a.pop('asked', None)
        if stop:
            at = quit_archive(sid, title, app, quits)
            if at is None:  # too early to tell: the next check does
                continue
            if at and dry:
                print(f'would bring back {sid} "{title}", which the Claude app archived as it quit')
                continue
            stop = not (at and put_back(sid, a, title, at))
        if a.get('quit') and not stop and not dry:  # until one copy that answers runs it again
            rows = rows or ps_rows()
            how = quit_back(sid, a, cid, name, title, up, rows, now)
            if how == 'app':
                log(f'keep   {sid} "{title}" the Claude app runs it again, so the Kit starts no copy of it')
                give_to_app(sid, a, in_app, now)
                alone.pop(sid)
            if how != 'kept':
                continue
            a.pop('quit')
        if stop:
            if dry:
                print(f'would stop {sid} "{title}": archived in the Claude app')
            else:
                work = None
                if up:
                    work = end_kit_copy(sid, a, name)
                else:
                    quit_screen(name)
                log(f'keep   {sid} "{title}" archived in the Claude app'
                    + ('; stopped it' if up else ' while it was stopped; left it so'))
                if work:  # it may come back (a wait, the Archived page)
                    note_stopped(sid, title, work, 'archived')
                lose_typed(sid, title, a['transcript'], 'archived')
            alone.pop(sid)
            continue
        if typed and up and not dry:  # an idle copy, and a prompt with no clear answer: answered another way, or not in
            rows = rows or ps_rows()
            settle_typed(sid, title, a['transcript'], cid, rows, now)
        if up and not dry and now - a.get('at', 0) < ASK_WINDOW:  # a question at its start that nobody can answer
            rows = rows or ps_rows()
            watch_question(sid, a, cid, name, title, rows, now)
        elif a.get('ask') and not dry:
            a.pop('ask')
        if not up and not dry and now - a.get('at', 0) > 120:  # a question card that showed in the copy that stopped
            cards().copy_ends(Me(), sid, a['transcript'])
        if not up and typed and not dry and now - min(r.get('at', 0) for r in typed) > 120:
            # its copy stopped (the Mac shut down, or it ended by itself) before it answered: the prompt goes again
            lose_typed(sid, title, a['transcript'], 'halt' if a.get('halted') else 'stopped')
        if up or now - a.get('at', 0) < KEEP_RETRY:
            continue
        tries = a.get('tries', 0)
        c = by_id[sid]  # in the list: one that is not was left as it is above
        if tries < KEEP_MOVE and not a.get('own') and c.get('environment_id') in envs:
            # stopped (a restart): the server first, like any other chat. Not for one the server can't run: `own`
            # (moved here from this Mac only with migrate.py) or a chat with no environment of this Mac's server (a
            # builder from before builders ran on the server): it starts on its own at once
            meta, cfg = c.get('external_metadata') or {}, c.get('config') or {}
            level = meta.get('effort_level') or cfg.get('effort_level') or 'high'
            if dry:
                print(f'would wake {sid} "{title}" at {level} (ran on its own; the server first)')
                continue
            code, text, _ = send(sid, level)
            a.update(at=now, tries=tries + 1)
            log(f'wake   {sid} "{title}" ran on its own and had stopped; sent {level} so the server starts it'
                + ('' if 200 <= code < 300 else f' (failed {code}: {text[:120]})'))
            continue
        rows = rows or ps_rows()
        if not app_lets_go(sid, cid, title, a['transcript'], a, rows, dry):  # one session, one copy
            continue
        if dry:
            print(f'would start {sid} "{title}" again on its own')
            continue
        start_again(sid, a, title, 'it was moved from this Mac only, so the server doesn\'t run it' if a.get('own')
                    else 'it is not on this Mac\'s server, so the server doesn\'t run it' if c.get('environment_id') not in envs
                    else f'{KEEP_MOVE} wakes didn\'t start it')

    mine = [c for c in chats if c.get('environment_id') in envs and c.get('environment_kind') == 'bridge']
    stopped = [c for c in mine if c.get('status') == 'active' and c['id'] not in running and c['id'] not in alone
               and c['id'] not in in_app]
    held = bool(k.get('held')) and server_down  # logged once for each time the server is down
    if server_down:  # they wait for the server: no wake (it can't reach it) and no start on its own (a second copy)
        if dry and stopped:
            print(f'would wait for the server: {len(stopped)} session(s) on it')
        elif stopped and not held:
            log(f'keep   the server is not connected: {len(stopped)} session(s) on it wait until it connects, and none starts on its own')
            held = True
        stopped = []
    room = KEEP_MAX - sum(1 for c in mine if c['id'] in running) - len(alone)
    for c in sorted(stopped, key=lambda c: c.get('last_event_at') or '', reverse=True)[:max(room, 0)]:
        sid, w = c['id'], woke.get(c['id'], {})
        if now - w.get('at', 0) < (KEEP_PAUSE if w.get('failed') else KEEP_RETRY):
            continue
        try:
            seq, was_archived = waiting_since_reply(chat_events(sid))
        except Exception as e:
            log(f'keep   {sid} can\'t read its events: {e!r}'[:200])
            continue
        if (was_archived or w.get('tries', 0) >= KEEP_MOVE) and not w.get('failed'):
            tp = copy_file(peek().get('sessions', {}).get(sid, {}).get('transcript', ''))
            if tp.endswith('.jsonl'):  # one session, one copy
                rows = rows or ps_rows()
                clear = app_lets_go(sid, os.path.basename(tp)[:-len('.jsonl')], c.get('title', ''), tp, w, rows, dry)
                if not clear:
                    if w:
                        woke[sid] = w
                    continue
            if dry:
                print(f'would start {sid} "{c.get("title", "")}" on its own, from {seq}')
                continue
            a = move(c, seq, 'it was archived, then unarchived' if was_archived else f'{KEEP_MOVE} wakes did not start it')
            if a:
                new = a.pop('id')
                alone[new] = dict(a, at=now)
                woke.pop(sid, None)
            else:
                woke[sid] = {'at': now, 'tries': w.get('tries', 0), 'failed': True}
            continue
        meta, cfg = c.get('external_metadata') or {}, c.get('config') or {}
        level = meta.get('effort_level') or cfg.get('effort_level') or 'high'
        if dry:
            print(f'would wake {sid} "{c.get("title", "")}" at {level}')
            continue
        code, text, _ = send(sid, level)
        woke[sid] = {'at': now, 'tries': 1 if w.get('failed') else w.get('tries', 0) + 1}
        log(f'wake   {sid} "{c.get("title", "")}" stopped, not archived; sent {level} to start it'
            + ('' if 200 <= code < 300 else f' (failed {code}: {text[:120]})'))
    for sid, w in list(woke.items()):  # running again, or archived: start counting from zero next time
        # one that the list does not show keeps its count for KEEP_FORGET: a short read says nothing about it
        if sid in running or status.get(sid) == 'archived' or (
                status.get(sid) != 'active' and now - w.get('at', 0) > KEEP_FORGET):
            woke.pop(sid)
    empty = k.get('empty') or {}
    if not server_down:
        archive_empty(chats, running, k.get('envs') or [], empty, now, dry)
    if not dry:
        with state() as s:
            s['keep'] = {'envs': sorted(envs), 'woke': woke, 'alone': alone, 'list': listed, 'app': app, 'quits': quits,
                         **({'in_app': in_app} if in_app else {}), **({'empty': empty} if empty else {}),
                         **({'held': True} if held else {}), **({'short': short} if short else {})}
        lock.close()  # the Archived page's list, from the same read, after keep.lock is free: its first scan can take a while
        try:  # one live question card for each session, and each answer reaches it (cards.py)
            cards().look(Me(), chats, alone)
        except Exception as e:
            log(f'error  question cards: {e!r}'[:300])
        if short == 'fewer':  # a list with chats missing would take archived sessions off the page: it stays as it was
            return
        try:
            archived(chats, more)
        except Exception as e:
            log(f'error  archived sessions: {e!r}'[:200])


def title_later(sid, x):
    if time.time() - x.get('title_at', 0) > 60:
        subprocess.Popen([sys.executable, os.path.abspath(__file__), '--title', sid],
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, start_new_session=True)


def remember(sid, **kv):
    with state() as s:
        x = s['sessions'].setdefault(sid, {})
        x.update(kv)
        x['at'] = time.time()
        return dict(x)


def on_prompt(data, sid):
    prompt = (data.get('prompt') or '').strip()
    if not prompt:
        return
    snippet = re.sub(r'\s+', ' ', prompt)[:80]
    with state() as s:  # when this turn started: the Kit window's "Working for"
        x0 = s['sessions'].setdefault(sid, {})
        x0['turn_at'] = time.time()
        # when the person last wrote in it, not an agent's or a command's notice or the Kit: the progress check-ins
        # (checkin.py) count from there
        if not prompt.startswith(('<task-notification>', '[Sttark Claude Kit]')):
            x0['asked_at'] = x0['turn_at']
    st = peek()
    x = st.get('sessions', {}).get(sid, {})
    proc, launched = session_process()
    if proc and x.get('proc') != proc:
        start = level_at_start(sid, x, launched)
        with state() as s:
            reopened(sid, s['sessions'].setdefault(sid, {}), proc, start)
            st = s
        x = dict(st['sessions'][sid])
    title_later(sid, x)
    if prompt.startswith(CHECKIN):  # the session's own check-in timer (checkin-timer.py): it answers in a line or
        remember(sid)               # two at the level it has, so no model call picks one
        log(f'keep   {sid} {x.get("level", "?")} - a check-in from the Kit, which needs no new level | {snippet}')
        return
    if st.get('paused') or x.get('manual'):
        remember(sid)
        log(f'{"paused" if st.get("paused") else "manual"} {sid} left at {x.get("level", "?")} | {snippet}')
        return
    if by_hand(sid, snippet):
        return
    current = x.get('level', '')
    typed = typed_waits(sid)  # a prompt the Kit typed into its own copy has no answer yet: no change goes out now
    if typed and typed.get('level') and plain(typed.get('needle') or '-') in plain(prompt) \
            and launched == typed['level']:
        remember(sid, level=typed['level'], reason=typed.get('reason') or '')
        log(f'keep   {sid} {typed["level"]} - the level the Kit selected when it typed this prompt in | {snippet}')
        return
    t0 = time.time()
    try:
        runs = turn_runs(data.get('transcript_path', ''), process_start(proc))
        context = recent(data.get('transcript_path', ''), prompt)
        level, answer = judge(f'Recent conversation:\n{context or "(none)"}\n\n'
                              f'Current effort: {current or "unknown"}\n\n'
                              f'Latest user message:\n{prompt[:4000]}\n\nEffort level?', ranged_rules(RULES, st, sid))
    except Exception as e:  # never block the prompt
        log(f'error  {sid} judge failed: {e!r} | {snippet}')
        return
    secs = time.time() - t0
    if answer == AT_LIMIT:
        log(f'skip   {sid} at the usage limit, level left as it is')
        return
    if not level:
        log(f'error  {sid} unreadable answer {answer!r} | {snippet}')
        return
    level, answer = ranged(level, answer, st, sid)  # into the session's range before the compare, so a session out of it moves in
    reason = answer.split(' - ', 1)[-1]
    least = clamp(current, st, sid) if runs else ''  # the level of the turn that runs, in the session's range
    if least in LEVELS and LEVELS.index(level) < LEVELS.index(least):
        if least == current:
            remember(sid)
            log(f'keep   {sid} {current} ({secs:.1f}s) {level} - not set now: {RUNS_WHY}. Why {level}: {reason} | {snippet}')
            return
        answer = f'{least} - {reason} [{level}->{least}, as a turn still runs]'
        level, reason = least, answer.split(' - ', 1)[-1]
    if level == current:
        remember(sid, level=level, reason=reason)
        log(f'keep   {sid} {current} ({secs:.1f}s) {answer} | {snippet}')
        return
    if by_hand(sid, snippet):  # picked while the judge was thinking
        return
    if typed:
        remember(sid, reason=reason)
        log(f'keep   {sid} {current or "?"} ({secs:.1f}s) {level} - not set now: {HOLD_WHY} | {snippet}')
        return
    status, text, rid = send(sid, level)
    if 200 <= status < 300:
        remember(sid, level=level, sent=level, sent_at=time.time(), sent_id=rid, seen_id=rid, reason=reason)
        time.sleep(1.5)  # let the change reach the session before the turn starts
        log(f'change {sid} {current}->{level} ({secs:.1f}s) {answer} | {snippet}')
    else:
        log(f'error  {sid} send {level} failed {status} {text[:120]} | {snippet}')


def not_its_level(sid, x, level_now):
    """A step ran at `level_now`, not at the level the hook set (`x`: the session's record). When the person picked it,
    by_hand() sets Manual. With no proof of that the session stays on Auto, and the hook's level goes out again: one
    time for each such difference in a process, as a level that stays (a model that does not have the one sent, a
    skill with a level of its own) would get a change at each step. While the server can't be read, or no change can
    go out (typed_waits()), nothing is decided: the next step looks again. True when this step is done: Manual now, or
    a change went out."""
    want = x['sent']
    mark = [level_now, want, x.get('proc')]
    if x.get('put_back') == mark or typed_waits(sid):
        return False
    d = live(sid)
    if by_hand(sid, 'seen at a step', d):
        return True
    if not d:
        return False
    with state() as s:  # steps run in parallel: one of them sends it
        x = s['sessions'].setdefault(sid, {})
        if s.get('paused') or x.get('manual') or x.get('sent') != want or x.get('put_back') == mark:
            return True
        x['put_back'] = mark
    status, text, rid = send(sid, want)
    if 200 <= status < 300:
        remember(sid, level=want, sent=want, sent_at=time.time(), sent_id=rid, seen_id=rid)
        log(f'change {sid} {level_now}->{want} - nobody set {level_now} by hand, so it is back at the level the Kit selected')
    else:
        log(f'error  {sid} send {want} failed {status} {text[:120]}')
    return True


def on_tool(data, sid):
    if data.get('agent_id'):  # a subagent's own steps: a running subagent keeps its level, so its pick is at start
        return
    level_now = (data.get('effort') or {}).get('level', '')
    proc, launched = session_process()
    with state() as s:
        x = s['sessions'].setdefault(sid, {})
        x['at'] = time.time()
        reopened(sid, x, proc, level_now or launched)
        # not the level the hook set, and its last send had the time to arrive
        differs = bool(level_now and x.get('sent') and level_now != x['sent']
                       and time.time() - x.get('sent_at', 0) > SETTLE)
        if level_now:
            x['level'] = level_now
            if level_now == x.get('sent'):
                x.pop('put_back', None)
        seen = dict(x)
        if s.get('paused') or x.get('manual'):
            title_later(sid, seen)
            return
    title_later(sid, seen)
    if differs and not_its_level(sid, seen, level_now):
        return
    turn = turn_so_far(data.get('transcript_path', ''))
    if not turn:
        return
    due = [c for c in CHECKPOINTS if turn.steps >= c]
    if not due:
        return
    with state() as s:  # one check per checkpoint per message, even when steps run in parallel
        x = s['sessions'].setdefault(sid, {})
        ck = x.get('checks') or {}
        if ck.get('turn') != turn.uuid:
            ck = {'turn': turn.uuid, 'done': []}
        point = due[-1]
        if point in ck['done']:
            return
        ck['done'] = [c for c in CHECKPOINTS if c <= point]
        x['checks'] = ck
    current = level_now or x.get('level', '')
    snippet = re.sub(r'\s+', ' ', turn.prompt)[:60]
    if typed_waits(sid):  # no change can go out now, so no check
        log(f'steady {sid} {current or "?"} at {turn.steps} steps - not checked now: {HOLD_WHY} | {snippet}')
        return
    st = peek()  # the session's range (level_range())
    t0 = time.time()
    try:
        level, answer = judge(f'{request_words(turn)}\n\n'
                              f'Work so far ({turn.calls} tool calls, {turn.errors} failed):\n{turn.work}\n\n'
                              f'Current effort: {current or "unknown"}\n\nEffort level for the rest?',
                              ranged_rules(RECHECK, st, sid))
    except Exception as e:
        log(f'error  {sid} recheck at {turn.steps} failed: {e!r} | {snippet}')
        return
    secs = time.time() - t0
    if answer == AT_LIMIT:
        return
    if not level:
        log(f'error  {sid} recheck unreadable {answer!r} | {snippet}')
        return
    level, answer = ranged(level, answer, st, sid)  # into the session's range before the compare, so a session out of it moves in
    reason = answer.split(' - ', 1)[-1]
    if level == current:
        remember(sid, reason=reason)
        log(f'steady {sid} {current} at {turn.steps} steps ({secs:.1f}s) {answer} | {snippet}')
        return
    if by_hand(sid, snippet):  # picked during the step that's still running
        return
    status, text, rid = send(sid, level)
    if 200 <= status < 300:
        remember(sid, level=level, sent=level, sent_at=time.time(), sent_id=rid, seen_id=rid, reason=reason)
        up = current not in LEVELS or LEVELS.index(level) > LEVELS.index(current)
        log(f'{"raise " if up else "lower "} {sid} {current}->{level} at {turn.steps} steps ({secs:.1f}s) {answer} | {snippet}')
    else:
        log(f'error  {sid} send {level} failed {status} {text[:120]} | {snippet}')


AGENT_ASK = ('A Claude Code session is starting a subagent. The subagent sees only its brief below, not the '
             'conversation, and works on it alone until it reports back.\n\nAgent type: {typ}\nDescription: {desc}\n\n'
             'Brief:\n{brief}\n\nEffort level for this subagent?')


def agent_def_effort(typ, cwd):
    """The effort an agent definition sets for itself (`effort:` in the front matter of a user or project agent
    file), or ''. The Kit's level replaces it; the log says which level it replaced."""
    for d in (os.path.join(cwd or '', '.claude', 'agents'), os.path.expanduser('~/.claude/agents')):
        try:
            with open(os.path.join(d, f'{typ}.md')) as f:
                head = f.read(4000)
        except OSError:
            continue
        m = re.match(r'---\s*\n(.*?)\n---', head, re.S)
        e = m and re.search(r'^effort:\s*["\']?(\w+)', m.group(1), re.M)
        if e:
            return e.group(1).lower()
    return ''


AGENTS_KEEP = 50  # entries kept in a session's list of its agents (`agents` in its record in the state file)
AGENTS_DAYS = 7   # days the list keeps an agent that ended, or one that started and never showed an end
AGENTS_LATE = 10  # entries kept in `agents_late`: they left the list because no agent started in START_WAIT
START_WAIT = 600  # seconds an entry stays in the list while no agent starts for it


def start_level(own, current):
    """The level an agent starts at when the Kit sets none: its own (from the call or its definition; `lower` and
    `higher` are one step from the session's), else the session's."""
    if own in LEVELS:
        return own
    if own in ('lower', 'higher') and current in LEVELS:
        i = LEVELS.index(current) + (1 if own == 'higher' else -1)
        return LEVELS[min(max(i, 0), len(LEVELS) - 1)]
    return current


def agent_rows(x, now=None, key='agents'):
    """The session's list of its agents, less the ones that ended more than AGENTS_DAYS ago (or started that long
    ago and never showed an end), at most AGENTS_KEEP, oldest first. With `key` 'agents_late': the entries that left
    the list because no agent started in START_WAIT, for as many days, at most AGENTS_LATE."""
    old = (now or time.time()) - AGENTS_DAYS * 86400
    rows = [a for a in (x.get(key) or []) if isinstance(a, dict)
            and (a.get('done_at') or a.get('started_at') or 0) > old]
    return rows[-(AGENTS_KEEP if key == 'agents' else AGENTS_LATE):]


def agent_entry(sid, data, typ, desc, level, set_by, reason):
    """A new entry in the session's list of its agents (`agents` in its record in the state file):
    {tool_use_id, agent_id, type, desc, level, set_by, reason, started_at, done_at, pos}. on_agent() writes it just
    before the Agent tool starts the agent; SubagentStart (or the Agent tool's answer) gives it the agent's id, and
    SubagentStop, or the answer of an agent in the foreground, the time the agent ended (on_subagent(),
    on_agent_answer()). An agent with no SubagentStop gets its end from Claude Code's records (close_ended_agents()):
    its meta.json marks it finished, or the session's record, read from `pos` (the record's size now, since the end
    comes after it), says it was stopped or failed. A call can also start no agent: another hook, the memory guard or
    the person refuses it. close_ended_agents() takes such an entry out of the list, so an entry with no agent id is a
    call that waits, not an agent at work. `level` is the level the agent starts at; `set_by` is 'kit' when
    the Kit picked that level, else 'session' (Auto effort off, Manual, or no pick; a fork gets an entry only then, at
    the session's level). Only for a Remote Control session, which has a record in the state file."""
    if not sid or level not in LEVELS:
        return
    now = time.time()
    try:
        pos = os.path.getsize(data.get('transcript_path') or '')
    except OSError:
        pos = 0
    with state() as s:
        x = s['sessions'].setdefault(sid, {})
        rows = agent_rows(x, now)
        rows.append({'tool_use_id': data.get('tool_use_id') or '', 'agent_id': None, 'type': typ, 'desc': desc,
                     'level': level, 'set_by': set_by, 'reason': reason, 'started_at': now, 'done_at': None,
                     'pos': pos})
        x['agents'] = rows
        for y in s['sessions'].values():  # old entries also leave the lists of sessions that start no agent now
            for key in ('agents', 'agents_late'):
                if isinstance(y, dict) and y.get(key):
                    y[key] = agent_rows(y, now, key)
                    if not y[key]:
                        del y[key]


def set_agent_id(x, rows, e, aid):
    """Gives entry `e` of session `x`, whose list is `rows`, the agent's id. Another entry that has the id got it by
    type and order, so it was wrong. An entry from `agents_late` goes back in the list: its agent started after all."""
    for a in rows:
        if a is not e and a.get('agent_id') == aid:
            a['agent_id'] = None
    e['agent_id'] = aid
    if not any(a is e for a in rows):
        rows.append(e)
        x['agents_late'] = [a for a in x['agents_late'] if a is not e]


AGENT_ID = re.compile(r'\w+')


def agents_folder(tp):
    """Where Claude Code keeps an agent-<id>.meta.json for each agent of the session whose record is `tp`, and the
    agent's own record: `<session>/subagents`. A chat that this Mac's server runs has a second record,
    `<session>/remote-control/<cid>.jsonl` (copy_file()), which its hooks name: the folder beside that one has copies
    of the agents' records, but no meta.json. '' when `tp` is no record."""
    if not (tp or '').endswith('.jsonl'):
        return ''
    folder = os.path.dirname(tp)
    session = os.path.dirname(folder) if os.path.basename(folder) == 'remote-control' else tp[:-len('.jsonl')]
    return os.path.join(session, 'subagents')


def agent_meta(tp, aid):
    """(Claude Code's record of agent `aid`, agent-<id>.meta.json in agents_folder(); its path). ({}, '') when there is
    none. Claude Code writes it as the agent starts, so it can be missing at SubagentStart; at SubagentStop it is
    there. `toolUseId` is the Agent call that started the agent."""
    folder = agents_folder(tp)
    if not folder or not AGENT_ID.fullmatch(aid or ''):
        return {}, ''
    path = os.path.join(folder, f'agent-{aid}.meta.json')
    try:
        with open(path) as f:
            m = json.load(f)
    except (OSError, ValueError):
        return {}, ''
    return (m, path) if isinstance(m, dict) else ({}, '')


def agent_finished(tp, aid):
    """When agent `aid` of the session whose record is `tp` ended its work, from Claude Code's record of the agent
    (`<session>/subagents/agent-<id>.meta.json`): Claude Code writes `"finished": true` there when the agent ends its
    work, in the foreground or in the background, for each type of agent, also one that gets no SubagentStop (a
    web-fetch agent, for one). running_agents() counts an agent as at work by the same mark, so the list and the
    Claude working group agree. The time: that of the newest entry in the agent's own record (last_time()), or the
    meta file's time when that is earlier or the record has no time. 0 while it is not marked finished."""
    m, meta = agent_meta(tp, aid)
    if not m.get('finished'):
        return 0
    try:
        when = os.path.getmtime(meta)
    except OSError:
        return 0
    t = last_time(meta[:-len('.meta.json')] + '.jsonl')
    return min(t, when) if t else when


def agent_by_call(tp, tool, since=0):
    """The id of the agent that the Agent call `tool` started, from Claude Code's records of the session's agents
    (`toolUseId` in each `subagents/agent-<id>.meta.json`), or ''. For an entry that has no agent id: SubagentStart and
    the Agent tool's answer did not give it one. Claude Code writes the file as the agent starts, so only files changed
    since `since` (when the entry was made, less a minute) are read."""
    sub = agents_folder(tp)
    if not sub or not tool:
        return ''
    try:
        names = [n for n in os.listdir(sub) if n.startswith('agent-') and n.endswith('.meta.json')]
    except OSError:
        return ''
    for n in names:
        p = os.path.join(sub, n)
        try:
            if os.path.getmtime(p) < since - 60:
                continue
            with open(p) as f:
                m = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(m, dict) and m.get('toolUseId') == tool:
            return n[len('agent-'):-len('.meta.json')]
    return ''


def on_subagent(data, sid, event):
    """SubagentStart and SubagentStop, in the background: the agent's id, and the time it ended, in its entry in the
    session's list. The hook names the agent's id and type, not the Agent call. So the entry is the one that Claude
    Code's record of the agent names (agent_meta()), also one in `agents_late`, else the one with this id. While that
    record is not there yet, it is the oldest one of this type with no id, else the newest one of this type in
    `agents_late` (the person allowed the call after START_WAIT). That last choice can be wrong when two calls of one
    type wait; the Agent tool's answer, or the next read once the record is there, puts it right.
    main() runs close_ended_agents() before this, so an entry whose call was refused is gone and cannot take the id of
    the call that Claude sent again: the error is in the session's record before that call. Only a call that an agent
    made has its error in that agent's record, which is not read: its entry leaves the list after START_WAIT, and an id
    it took goes to the right entry at the next read."""
    aid = data.get('agent_id') or ''
    x = peek().get('sessions', {}).get(sid) or {}
    if not aid or not (x.get('agents') or x.get('agents_late')):
        return
    tool = agent_meta(data.get('transcript_path'), aid)[0].get('toolUseId')
    typ, now = (data.get('agent_type') or '').lower(), time.time()

    def waits(rows):
        return [a for a in rows if not a.get('agent_id') and not a.get('done_at') and (a.get('type') or '').lower() == typ]

    with state() as s:
        x = s['sessions'].get(sid)
        if not x:
            return
        rows, late = agent_rows(x, now), agent_rows(x, now, 'agents_late')
        e = (next((a for a in rows + late if tool and a.get('tool_use_id') == tool), None)
             or next((a for a in rows if a.get('agent_id') == aid), None))
        if e is None and not tool:
            e = next(iter(waits(rows) or waits(late)[::-1]), None)
        if e is not None:
            set_agent_id(x, rows, e, aid)
            if event == 'SubagentStop' and not e.get('done_at'):
                e['done_at'] = now
        x['agents'] = rows


def close_ended_agents(sid, tp):
    """The end of each agent in the session's list that has no end yet, and the entries whose call started no agent.
    SubagentStop does not come for each agent: Claude Code sends none for an agent that was stopped (TaskStop, for one)
    or that failed, and none reaches the Kit for a web-fetch agent. No event at all comes for a call that was refused.
    So an entry would show its agent at work for good. Two records tell:
    - Claude Code's record of the agent marks it `finished` when it ends its work, for each type of agent, in the
      foreground or the background (agent_finished()). It also names the agent's call: an entry with no agent id gets
      it from there (agent_by_call()), and an entry with the id of another call's agent loses it.
    - The session's record (`tp`) says when an agent was stopped or failed (agent_ends()), and which calls got an error
      (call_errors()). An agent that started ends at its error. An entry with an error and no agent never started, so
      it leaves the list. Each entry with no end is read for from its `pos`: where the last read stopped, or the
      record's size when the entry was made. An entry from before `pos` was kept reads from the start of the record,
      once. So a call reads only what the record gained, and nothing while every entry has its end. An agent that
      another agent started gets its notice, and its call its error, in that agent's record, not the session's.
    An entry for which no agent started in START_WAIT leaves the list too: its error can be in an agent's record, or
    gone. It goes to `agents_late` in the session's record in the state file (at most AGENTS_LATE, for AGENTS_DAYS),
    since a permission prompt can stay open longer. No read looks for its agent there: SubagentStart, SubagentStop or
    the Agent tool's answer puts it back in the list, with its level, who set it and the reason.
    The hook runs it on the session's own events (each prompt, and a <task-notification> comes as one; each step of the
    session itself, not of its agents; SubagentStart and SubagentStop, before on_subagent()), and track() runs it each
    minute for each session with an entry that has no end (close_agents()), also when the session sends no event after
    its agent ends."""
    try:
        read_agent_ends(sid, tp)
    except Exception as e:  # never stop the prompt, the step or the effort check for this
        log(f'error  {sid} the ends of its agents could not be read: {e!r}')


def read_agent_ends(sid, tp):
    """close_ended_agents() without its guard. Writes the state only when an entry gets or loses an id, gets an end or a
    new `pos`, or leaves the list."""
    if not sid or not tp:
        return
    now = time.time()
    open_ = [a for a in agent_rows((peek().get('sessions') or {}).get(sid) or {}, now) if not a.get('done_at')]
    if not open_:
        return
    overdue = lambda a: not a.get('agent_id') and (a.get('started_at') or 0) < now - START_WAIT
    ids, wrong = {}, set()  # {tool_use_id: the agent id its call started}, {(tool_use_id, an agent id that is not its)}
    ends, errors = {}, {}   # {agent id or tool_use_id: when it ended}, {tool_use_id: when its call got an error}
    rest = []               # the entries whose end is not in their agent's own record
    for a in open_:
        tool, aid = a.get('tool_use_id') or '', a.get('agent_id') or ''
        if aid and tool and agent_meta(tp, aid)[0].get('toolUseId', tool) != tool:
            wrong.add((tool, aid))
            aid = ''
        if not aid:
            aid = agent_by_call(tp, tool, a.get('started_at') or 0)
            if aid:
                ids[tool] = aid
        t = agent_finished(tp, aid)
        if t:
            ends[aid] = t
        else:
            rest.append(a)
    end = size = None
    if rest:
        try:
            size = os.path.getsize(tp)
        except OSError:
            size = None
    if size is not None:
        # a `pos` past the end is not this record's (it was written again, or the session has a new one): read it all
        start = min(p if p <= size else 0 for p in (a.get('pos') or 0 for a in rest))
        if start < size:
            data, e = whole_lines(tp, start, size)
            if e > start:
                end = e
                for k, t in agent_ends(data).items():
                    ends.setdefault(k, t)
                errors = call_errors(data)
    if not ids and not wrong and not ends and end is None and not any(map(overdue, rest)):
        return
    seen = {a.get('tool_use_id') for a in open_}
    with state() as s:
        x = s['sessions'].get(sid)
        if not x:
            return
        rows, kept = agent_rows(x, now), []
        for a in rows:
            tool = a.get('tool_use_id')
            if a.get('done_at') or tool not in seen:  # an entry made after the look above: the next read is for it
                kept.append(a)
                continue
            if (tool, a.get('agent_id')) in wrong:
                a['agent_id'] = None
            if not a.get('agent_id') and ids.get(tool):
                set_agent_id(x, rows, a, ids[tool])
            aid = a.get('agent_id')
            t = ends.get(aid or '') or ends.get(tool or '') or (errors.get(tool) if aid else 0)
            if t:
                a['done_at'] = t
            elif not aid and tool in errors:  # refused: its agent never started
                continue
            elif overdue(a):
                x['agents_late'] = ((x.get('agents_late') or []) + [a])[-AGENTS_LATE:]
                continue
            elif end is not None and ((a.get('pos') or 0) <= end or (a.get('pos') or 0) > size):
                a['pos'] = end  # read up to here
            kept.append(a)
        x['agents'] = kept


def close_agents():
    """Each minute, from track(): close_ended_agents() for each session in the state file that has an entry with no
    end in its list of its agents. The hook reads ends only on the session's own events, and a session can send none
    after its agent ends: a foreground agent's end is often the last step of a turn, and a session can stop with an
    agent stopped in it. So an agent that ended shows as done on the Sessions page within a minute, and a call that
    started no agent leaves it. It reads only for entries with no end: their agents' meta.json files, and what the
    session's record gained since the last read. An entry with no agent id is looked for at most START_WAIT."""
    now = time.time()
    for sid, x in list((peek().get('sessions') or {}).items()):
        if (isinstance(x, dict) and isinstance(x.get('transcript'), str) and x['transcript']
                and any(not a.get('done_at') for a in agent_rows(x, now))):
            close_ended_agents(sid, x['transcript'])


def on_agent_answer(data, sid):
    """After the Agent tool, in the background: its answer names the agent's id, at once for an agent in the
    background and at its end for one in the foreground. The entry of this call gets that id, also when
    SubagentStart gave it the id of another agent of the same type that started at the same time, or when the entry
    is in `agents_late` (it left the list while a permission prompt was open). An answer with the
    status `completed` comes when the agent ended in the foreground (an agent in the background answers
    `async_launched`, and one sent to the background while it ran answers `backgrounded`). So the entry also gets its
    end, for each type of agent, with no SubagentStop: the time Claude Code's record of the agent gives
    (agent_finished()), else now."""
    res = data.get('tool_response')
    res = res if isinstance(res, dict) else {}
    aid, tool = res.get('agentId') or '', data.get('tool_use_id') or ''
    ended = res.get('status') == 'completed'
    x = peek().get('sessions', {}).get(sid) or {}
    if not (aid and tool) or not any(a.get('tool_use_id') == tool and (a.get('agent_id') != aid
                                                                       or (ended and not a.get('done_at')))
                                     for a in agent_rows(x) + agent_rows(x, key='agents_late')):
        return
    t = (agent_finished(data.get('transcript_path') or '', aid) or time.time()) if ended else 0
    with state() as s:
        x = s['sessions'].get(sid) or {}
        rows = agent_rows(x)
        e = next((a for a in rows + agent_rows(x, key='agents_late') if a.get('tool_use_id') == tool), None)
        if e is not None:
            set_agent_id(x, rows, e, aid)
            if t and not e.get('done_at'):
                e['done_at'] = t
            x['agents'] = rows


FORK_STOP = ("Sttark Claude Kit stopped this fork before it started. A fork runs at the session's effort level, so "
             "it cannot get a level for its own work. Start this agent again as a general-purpose agent (or the agent "
             "type that fits the work), with a full brief that holds the facts it needs from this chat. The Kit then "
             "sets its level.")


def on_agent(data, sid):
    """Before the Agent tool starts a subagent: the Kit picks its level from the agent's brief, the way it picks a
    prompt's, and it goes in the agent's own call (`effort` in the tool input, which Claude Code honors from a hook's
    updatedInput), also when the call or the agent's definition sets a level: the Kit's level replaces it, and the
    log says which. An agent with a level of its own keeps it until it ends: a later change to the session's level
    does not reach it, and no hook or interface changes one agent's level.
    A fork is stopped, with no model call: the deny (FORK_STOP) tells Claude to start a new agent with a full brief
    in its place, and that agent gets its own level here. A fork has no level of its own. It ignores `effort` in its
    call and runs at the session's level for its whole life: each of its steps reads the session's level at that
    moment (Claude Code's records show a fork's level change with the session's). So no level can be given to a fork
    alone, and a raise of the session for it would put the session off the level for its own work. The session's
    level follows only its own work (on_prompt(), on_tool()).
    While Auto effort is off or the session is on Manual, the Kit picks nothing, lets forks run, and only logs.
    Every agent that starts in a Remote Control session gets an entry in the session's list of its agents
    (agent_entry()); a stopped fork never starts, so it gets none."""
    ti = data.get('tool_input') or {}
    typ = ti.get('subagent_type') or 'general-purpose'
    desc = re.sub(r'\s+', ' ', ti.get('description') or '')[:80]
    st = peek()
    x = st.get('sessions', {}).get(sid, {}) if sid else {}
    who = sid or (data.get('session_id') or '')[:8]
    fork = typ.lower() == 'fork'
    current = (data.get('effort') or {}).get('level') or x.get('level', '')
    own, src = '', ''  # a level the call or the agent's definition sets (a fork ignores both)
    if not fork and ti.get('effort'):
        own, src = str(ti['effort']), 'set in the call'
    elif not fork:
        own = agent_def_effort(typ, data.get('cwd'))
        src = 'set by its definition' if own else ''
    start = start_level(own, current)  # the level it starts at when the Kit sets none

    def entry(level, set_by, reason):
        agent_entry(sid, data, typ, desc, level, set_by, reason)

    if st.get('paused') or x.get('manual'):
        why = 'Auto effort is off' if st.get('paused') else 'the session is on Manual'
        log(f'agent  {who} {typ} left at {start or "?"}{f" ({src})" if own else ""} - {why} | {desc}')
        entry(start, 'session', f'{why[0].upper()}{why[1:]}.')
        return None
    if fork:
        log(f'agent  {who} fork stopped - start a briefed agent instead | {desc}')
        return {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'permissionDecision': 'deny',
                                       'permissionDecisionReason': FORK_STOP}}
    t0 = time.time()
    try:
        level, answer = judge(AGENT_ASK.format(typ=typ, desc=desc or '(none)', brief=(ti.get('prompt') or '')[:4000]),
                              ranged_rules(RULES, st, sid))
    except Exception as e:  # never block the agent
        log(f'error  {who} agent judge failed: {e!r} | {desc}')
        entry(start, 'session', 'The check of the Kit failed.')
        return None
    secs = time.time() - t0
    if answer == AT_LIMIT or not level:
        if answer != AT_LIMIT:
            log(f'error  {who} agent answer unreadable {answer!r} | {desc}')
        entry(start, 'session', 'Not checked at the usage limit.' if answer == AT_LIMIT
              else 'The Kit could not read the answer of its check.')
        return None
    level, answer = ranged(level, answer, st, sid)  # into the range of the session that starts it
    reason = answer.split(' - ', 1)[-1]
    if own:
        log(f'agent  {who} {typ} replaced {own} ({src}) with {level} ({secs:.1f}s) {level} - {reason} | {desc}')
    else:
        log(f'agent  {who} {typ} ->{level} ({secs:.1f}s) {level} - {reason} | {desc}')
    entry(level, 'kit', reason)
    return {'hookSpecificOutput': {'hookEventName': 'PreToolUse', 'updatedInput': dict(ti, effort=level)}}


def set_level(sid, level, by='window'):
    """An effort pick in the Kit window, or from the phone (`by`, for the log; KitActions in the app runs it): the
    person sets this session's level, so it goes to Manual, and the level goes out the way the hook sends its own (the
    change id is kept, so the check never reads it as a pick in the app). Exit codes: 0 ok, 1 the send failed, 2 not a
    level."""
    if level not in LEVELS:
        print('Not a level: %s. One of %s.' % (level, ', '.join(LEVELS)), file=sys.stderr)
        return 2
    with state() as s:
        s['sessions'].setdefault(sid, {})['manual'] = True
    status, text, rid = send(sid, level)
    if 200 <= status < 300:
        with state() as s:
            x = s['sessions'].setdefault(sid, {})
            x.update(level=level, sent=level, sent_at=time.time(), sent_id=rid, seen_id=rid, manual=True)
        log(f'manual {sid} set to {level} ({by}){" (dry: nothing sent)" if DRY else ""}; leaving this session alone')
        return 0
    log(f'error  {sid} send {level} ({by}) failed {status} {text[:120]}')
    return 1


# ---- claude-effort-range -------------------------------------------------------------------------------------------

RANGE_USAGE = """usage: claude-effort-range [<session>] [<lowest> <highest> | follow]
       claude-effort-range --list

Sets the levels Auto effort can pick for one Claude Code session and for each agent it starts (Sttark Claude Kit):
  <lowest> <highest>   its own range, for example medium xhigh (levels: low, medium, high, xhigh or extra, max)
  follow               the range in Settings, "Levels Claude can pick" (the default); a builder follows its lead
With no range, prints the session's range. Its own range replaces the range in Settings for this session. A lead's
range also counts for each of its builders that has none of its own. A level
that you pick yourself can still be any level. <session>: left out or "." for this session, a session id, a cse_ or
session_ id, a unique start of one (6 or more characters), or a session's full name."""

RANGE_WORDS = {'extra': 'xhigh'}  # the window's name for xhigh


def set_range(sid, lo=None, hi=None, by='command'):
    """A session's own range (lo, hi), or none again (no lo): effort_range in its record. Logged as
    'range  <cse> medium-xhigh, its own (command)', 'range  <cse> same as Settings (window)' or, for a builder, 'range
    <cse> same as its lead (window)'. True when it changed."""
    with state() as s:
        x = s['sessions'].setdefault(sid, {})
        before = range_value(x.get('effort_range'))
        if lo is None:
            x.pop('effort_range', None)
        else:
            x['effort_range'] = {'min': lo, 'max': hi, 'by': by, 'set_at': time.time()}
        follows = 'its lead' if leads_of(s, sid) else 'Settings'
    after = (lo, hi) if lo is not None else None
    if after == before:
        return False
    log(f'range  {sid} {f"{lo}-{hi}, its own" if after else f"same as {follows}"} ({by})')
    return True


def range_main(args):
    """claude-effort-range: read or change a session's own range. Returns the exit code: 0, or 2 for a session this
    Mac does not know, a session with no Remote Control id, or a bad range."""
    if args and args[0] in ('-h', '--help', 'help'):
        print(RANGE_USAGE)
        return 0
    lim = hook('limit-hook')  # the same ways to name a session as claude-limit-mode
    s = peek()
    sessions = s.get('sessions') or {}
    settings = range_value(s.get('effort_range')) or (LEVELS[0], LEVELS[-1])

    def also(c):  # the builders that its range also counts for
        n = lim.followers(s, c, lambda st, x: range_value(((st.get('sessions') or {}).get(x) or {}).get('effort_range')))
        return f', for {lim.and_builders(n)}' if n else ''
    if args[:1] == ['--list']:
        rows = sorted(((x['effort_range'].get('set_at') or 0, k, x) for k, x in sessions.items()
                       if isinstance(x, dict) and range_value(x.get('effort_range'))), key=lambda r: r[0])
        if not rows:
            print(f'No session has its own range: every session uses the range in Settings '
                  f'({settings[0]} to {settings[1]}).')
        for at, k, x in rows:
            r = x['effort_range']
            when = time.strftime('%b %d %I:%M %p', time.localtime(at)) if at else '?'
            print(f'{(x.get("title") or "Session").strip()} ({lim.short("", k)}): {r["min"]} to {r["max"]}, '
                  f'its own range{also(k)} (set by {r.get("by") or "?"}, {when})')
        return 0
    words = [RANGE_WORDS.get(a.lower(), a.lower()) for a in args]
    if words and (words[0] == 'follow' or words[0] in LEVELS):
        who_, rest = '.', words
    elif args:
        who_, rest = args[0], words[1:]
    else:
        who_, rest = '.', []
    try:
        sid, c = lim.resolve(who_, s)
        if not c:
            raise lim.Bad(f'session {lim.short(sid, c)} has no Remote Control id: Auto effort sets levels only in '
                          f'Remote Control sessions')
        new = None
        if rest == ['follow']:
            new = ()
        elif rest:
            if len(rest) != 2:
                raise lim.Bad('give two levels, the lowest and the highest (for example medium xhigh), or follow')
            for w in rest:
                if w not in LEVELS:
                    raise lim.Bad(f'unknown level "{w}": use {", ".join(LEVELS)}')
            if LEVELS.index(rest[0]) > LEVELS.index(rest[1]):
                raise lim.Bad(f'the lowest level ({rest[0]}) is above the highest ({rest[1]})')
            new = tuple(rest)
    except lim.Bad as e:
        print(f'claude-effort-range: {e}', file=sys.stderr)
        return 2
    if new is not None:
        set_range(c, *(new or (None, None)), by='command')
        s = peek()
        sessions = s.get('sessions') or {}
    x = sessions.get(c) or {}
    own = range_value(x.get('effort_range'))
    name = (x.get('title') or lim.name_of(s, sid, c)).strip()
    up = leads_of(s, c)
    lo, hi, where = range_from(s, c)
    print(f'{name} ({lim.short(sid, c)}): ' + (
        f'{lo} to {hi}, its own range' if own else f'same as Settings ({lo} to {hi})' if not up
        else f'same as its lead {lim.title_of(s, up[0])} ({lo} to {hi}'
        + (', from Settings)' if not where else f', from {lim.title_of(s, where)})' if where != up[0] else ')')) + also(c))
    return 0


def main():
    if os.path.basename(sys.argv[0]) == 'claude-effort-range':  # the link in ~/.local/bin
        sys.exit(range_main(sys.argv[1:]))
    if sys.argv[1:2] == ['--range']:  # effort-hook.py --range [<session>] [<lowest> <highest> | follow] | --list
        sys.exit(range_main(sys.argv[2:]))
    if sys.argv[1:2] == ['--set']:  # effort-hook.py --set <cse_id> <level> [--by window|phone]
        rest, by = sys.argv[2:], 'window'
        if '--by' in rest:
            i = rest.index('--by')
            by = rest[i + 1] if i + 1 < len(rest) else ''
            del rest[i:i + 2]
        if len(rest) != 2 or by not in ('window', 'phone'):
            print('Usage: effort-hook.py --set <cse_id> <level> [--by window|phone]', file=sys.stderr)
            sys.exit(2)
        sys.exit(set_level(rest[0], rest[1], by))
    if sys.argv[1:] == ['--models']:
        list_models()
        return
    if sys.argv[1:] == ['--track']:
        track()
        return
    if sys.argv[1:] == ['--list']:  # the short list only, every 10 seconds while the Kit window or menu is open
        app_list()
        return
    if sys.argv[1:] == ['--archived']:  # the Archived page's list, from the account's whole list of sessions
        sys.exit(archived_now())
    if sys.argv[1:] == ['--halt-copies']:  # the Mac shuts down, restarts or logs out
        sys.exit(halt_copies())
    if sys.argv[1:2] == ['--keep']:
        keep(dry='--dry' in sys.argv, server_down='--server-down' in sys.argv)
        return
    if len(sys.argv) == 3 and sys.argv[1] == '--title':
        fetch_title(sys.argv[2])
        return
    if os.environ.get('EFFORT_JUDGE'):
        return
    data = json.load(sys.stdin)
    event = data.get('hook_event_name', 'UserPromptSubmit')
    sid = session_id(data.get('transcript_path'))
    if event == 'UserPromptSubmit':
        # "Claude window in Chrome" and "Links to files" are on: tell Claude, so no one has to add this to their instructions
        rules = [r for key, r in (('claude_window', BROWSER_RULE), ('file_links', FILE_RULE)) if peek().get(key)]
        if sid and pending_stopped(sid):  # work the Kit ended in this session: it hears once which, to resume it
            rules += take_stopped(sid, 'with its next prompt')
        if sid and pending_replied(sid):  # the person replied themselves where it watches: it hears once, no alert
            rules += take_replied(sid, 'with its next prompt')
        if sid and ((peek().get('cards') or {}).get(sid) or {}).get('why'):  # the Kit closed its card for this prompt
            rules += cards().take_why(Me(), sid)
        if rules:
            print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': '\n\n'.join(rules)}}))
    if event == 'PreToolUse':  # a subagent is about to start; any session, Remote Control or not
        limit_for(data.get('session_id'), data.get('transcript_path'), sid)
        out = on_agent(data, sid)
        if out:
            print(json.dumps(out))
        return
    if event in ('SubagentStart', 'SubagentStop'):  # an agent started or ended: its entry in the session's list
        if sid:
            close_ended_agents(sid, data.get('transcript_path'))  # first: a refused call's entry must not take the id
            on_subagent(data, sid, event)
        return
    if not sid:
        if event == 'UserPromptSubmit':
            log(f'skip   {data.get("session_id", "")[:8]} not a Remote Control session')
        return
    tp = data.get('transcript_path')
    limit_for(data.get('session_id'), tp, sid)
    if tp and peek().get('sessions', {}).get(sid, {}).get('transcript') != tp:
        with state() as s:  # the tracker reads the last reply from here
            s['sessions'].setdefault(sid, {})['transcript'] = tp
    if event == 'PostToolUse' and data.get('tool_name') in ('Agent', 'Task'):  # its answer names the agent's id
        on_agent_answer(data, sid)
    if not data.get('agent_id'):  # the session's own prompt or step, not an agent's: agents that ended with no SubagentStop
        close_ended_agents(sid, tp)
    if event == 'PostToolUse':
        on_tool(data, sid)
    else:
        on_prompt(data, sid)


if __name__ == '__main__':
    main()
