#!/usr/bin/python3
"""claude-builder and claude-send: a lead session starts its builder, and two sessions on this Mac talk. Installed and
kept up to date by the Sttark Claude Kit app (install-hooks.py links both commands in ~/.local/bin to this file).

On Linux "this Mac" is this computer: the server is the Kit's `claude rc` in the systemd user unit sttark-claude-rc
(kitd.py), found the same way (server_pid(); its folder from /proc/<pid>/cwd), and kitd's track loop runs the minute
check that learns keep.envs.

claude-builder makes the builder a session on this Mac's Remote Control server, like every other session on it,
through the sessions API with the Claude app's own request shapes (set-session-effort.py create()), in the server's
environment: the one in keep.envs (keep() learns them) whose server runs now. Its title is "<lead title> · <work>",
the lead's title cut to LEAD_CHARS so the work shows on a phone, else "<project> · <work>", where <work> is --work,
SAME_WORK when that is the lead's title (work_in()). With no --work, the work is NEW_WORK until the name hook names it
from the first prompt (name-hook.py). No title is one that another open builder of the same lead has (unique()). A
builder in the same repo is no reason to refuse. When the lead's title changes, by the name hook or by the person in
the Claude app, its open builders take the new start before their work (follow()). A builder's title in that form
set by hand, by its lead or the person, counts as the Kit's (adopt(); realign() once for the records from before).
Then it posts the first prompt (say()): a line that says to work in the repo folder (the server starts each session
in its own folder, so the builder cds there first and reads the repo's CLAUDE.md and AGENTS.md, which do not load by
themselves), then that it is the builder and who its lead is, then the spec. It waits START_WAIT seconds for the server's Claude Code
for it (a child with --sdk-url .../sessions/<cse>), checks that Claude Code did not hold the prompt
(peer_message_hold). It is in `builders` in the state file (kind 'server') from before that first prompt, so the
builder has its lead's usage limit setting and effort levels from its first step (follows() prints them). When no server
runs, the API refuses, the prompt is held or no Claude Code starts, it says why and exits 1, and archives a session
it made, so the lead does the work itself. After a start by the lead itself (by_lead()), the output ends with
MORE_PARTS: can another part of the plan start now? The Kit's effort changes, agent effort, the check-in timer,
same-work and keep() treat the builder as any server session.

claude-builder --done ends a builder whose work is done: one of the two archives the Kit makes (DESIGN-DECISIONS.md:
only the person archives a session, but for these). Only a builder the Kit started, and only when it is idle
(busy(); --force skips that). When the only work is its turn (TURN_RUNS: it sent its last report and has not ended
that turn yet), its record gets `done_pending` {at, by: 'lead'} and the minute check archives it when the turn ends
(pending_done()); new work before then (an agent, a background command, a claude-wait, a new turn, a message to it)
drops `done_pending`. At the archive it gets `done_at` in `builders`, loses its open waits and what the Kit still had to
type into it, and is archived through the API (archive()). A builder from before builders ran on the server (a Kit
copy in keep.alone) also leaves keep.alone
under keep.lock, so keep() never starts it again, and its copy is ended first. claude-send refuses a builder that
is done, and drops the `done_pending` of one that is not. When a lead forgets, the Kit's minute check (effort-hook.py
check_builders(), minute()) does the same for a builder idle AUTO_DONE with nothing left and nothing from its lead
(idle_done()), and its lead hears it once. A builder the person brings back from the Archived page is its lead's
builder again, and the Kit never archives it by itself (unarchived()).

claude-builder --status [<builder>] gives a builder's real state (status()), of each builder of this lead when left
out, so a lead never gives status from memory or the Kit's log: in a turn or idle and since when, and the agents,
background commands and Monitors at work (reading(): Claude Code's own records on this Mac, copy_work()); the last 3
things it said and its last report to its lead (its events, and the lead's own record); the messages to or from it
that wait, and why (message_waits()); its open pull requests (gh); and that it looks done, after LOOKS_DONE idle
with none of those left. The same lines, shorter, go in front of each
prompt of a lead (`builder.py --prompt-hook`, a UserPromptSubmit hook that install-hooks.py adds): only in a session
that leads a builder that is not done, read again after STATUS_FRESH seconds (builder-status.json in the Kit's
folder) and at once when the prompt is that builder's message, each request at most HOOK_TIME seconds. A message that
waits longer than WAIT_LONG goes first, with the reason. A lead whose only open builder is at work (at_work()) and
started ONLY_AFTER or more ago gets ONLY_ONE once for that builder (`only_told` in its record): the Kit can't see the
plan, so it asks whether another part can start now.

claude-send posts a message to another session through the API (say()), as the Claude app does: a session in a
turn gets it in that turn, an idle one starts a turn. Its first line says which session sent it, so the receiver
knows it is a peer session, not the person. Then it reads the session's events for SEND_WAIT seconds: when Claude
Code holds the message (peer_message_hold, with its cause), it tells the caller and the person in one line, and
keeps it in `held` in the state file for the sender's status.

Logged with lines starting "builder". STTARK_KIT_DIR, STTARK_KIT_LOG and STTARK_CLAUDE_DIR point it at copies,
STTARK_SESSIONS_API at a stand-in for the sessions API (set-session-effort.py), STTARK_GH at a stand-in for gh, and
STTARK_BUILDER_WAIT sets the seconds it waits for the builder's Claude Code. tools/builder-test.py uses them.
"""
import fcntl, glob, importlib.util, json, os, re, shlex, subprocess, sys, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import kit_env  # no API key or auth token reaches a claude call (kit_env.py)

HERE = os.path.dirname(os.path.realpath(__file__))


def load(name):
    spec = importlib.util.spec_from_file_location(name.replace('-', '_'), os.path.join(HERE, name + '.py'))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


e = load('effort-hook')
KIT = os.path.dirname(e.STATE)
START_WAIT = int(os.environ.get('STTARK_BUILDER_WAIT') or 150)  # seconds to wait for the builder's Claude Code
SEND_WAIT = 15  # seconds claude-send reads the target's events for a hold
POLL = 2  # seconds between reads while it waits
LEAD_CHARS = e.LEAD_CHARS  # the lead's title in a builder's title is cut to this, so the work name shows on a phone
WORK_CHARS = 40  # the work name in a builder's title is cut to this
NEW_WORK = 'new build'  # the work in the title of a builder started with no --work, until the name hook names it
SAME_WORK = 'Builder'  # the work in a builder's title when its work name is its lead's title (work_in())
WAS_KEEP = 5  # a builder's earlier titles from the Kit, kept in `was` (follow(); effort-hook.py kit_titles())
MARK = '[Sttark Claude Kit]'
HELD_KEEP = 86400  # seconds a message that claude-send saw held stays in `held` in the state file
STATUS_FILE = os.path.join(KIT, 'builder-status.json')  # the lead's prompt hook's cache: each builder's status, by cse
STATUS_FRESH = 30  # seconds the prompt hook gives a builder's status again before it reads it again
PULLS_FRESH = 120  # seconds the prompt hook uses a builder's list of open pull requests again
STATUS_EVENTS = 100  # the builder's newest events that its status reads
HOOK_TIME = 1.5  # seconds for each request the prompt hook makes (the sessions API, gh): the prompt waits on it
STATUS_TIME = 10  # seconds for each request claude-builder --status makes
WAIT_LONG = 300  # a message to or from a builder that waits longer than this goes first in its status
UNREAD_AFTER = 60  # seconds after which a message to a builder with nothing from it after it counts as waiting
DROPPED_SHOW = 7200  # seconds a message that Claude Code held and did not deliver stays in the status
LOOKS_DONE = 1800  # seconds idle with nothing left after which a builder's status says it looks done
AUTO_DONE = 4 * 3600  # seconds idle with nothing left, and nothing from its lead, after which the Kit archives it
TURN_RUNS = 'its turn runs'  # busy() when Claude Code's own record shows the builder in a turn
ONLY_AFTER = 45 * 60  # seconds after its start when a lead's only open builder, still at work, gets ONLY_ONE once
ONLY_ONE = '- Only this builder runs. Can another part start now, or does a part wait for you?'
MORE_PARTS = ('Can another part start now? Start a builder for each part that waits for nothing and shares no files '
              'with a part that runs.')
AUTO_EVERY = 600  # seconds between the minute check's full reads of one builder that may be done (idle_done())
DELIVERED = re.compile(r'releas|deliver|accept|allow|resum|sent', re.I)  # a hold's end state that let the message in
GH = os.environ.get('STTARK_GH') or 'gh'  # tests: a stand-in for gh

BUILDER_USAGE = """usage: claude-builder <folder> <spec-file-or-text> [--work W] [--title T] [--lead <session>]
       claude-builder --list [<folder>]
       claude-builder --done <builder> [--force]
       claude-builder --status [<builder>]

Starts a builder: a new session on this Mac's Remote Control server, which works in <folder>, with the spec
in its first prompt (Sttark Claude Kit). The first prompt tells it that it is the builder and that its lead is
<session>, and to report with claude-send. Prints the new session's id, title and link when its Claude Code
runs.
  <spec-file-or-text>  a file with the spec, or the spec as text
  --work W             what the builder builds, in 2 to 4 words ("Roll count"): its title is
                       "<lead title> · W", or "<project> · W" when the lead has no title. When left out,
                       "Name sessions automatically" names the work from the spec and keeps "<lead title> · "
  --title T            the session's whole title, in place of the one above
  --lead <session>     the lead; this session when left out (same forms as claude-send)
Start one builder for each part that can run alone, all in the same turn. Parts that change the same files share
one. Another builder in the same repository is no reason to wait.
--list prints the builders the Kit started that are not archived, with the work and the lead of each, only
those of the folder's repository when a folder is given, so a lead knows of the other work in it.
--done archives a builder the Kit started, when its work is done. <builder> takes the forms of claude-send.
Run it in the same turn as the builder's last report: when only its turn still runs, the Kit archives it when
that turn ends (new work before then, or a message to it, cancels that). It refuses while the builder has
other work (agents or background commands, a prompt the Kit typed in and not yet answered, an open
claude-wait, a question to the person); --force skips that check and archives it now.
--status prints the builder's real state, from its conversation and the Kit: in a turn or idle and since
when, its agents, background commands and Monitors, the last 3 things it said, its last report to its lead,
the messages that wait and why, and its open pull requests. Without <builder>: each builder of this session.
Use it for status, never the Kit's log or a queue."""

SEND_USAGE = """usage: claude-send <session> <text-or-file>

Sends a message to another Claude Code session as a new prompt, through Claude (Sttark Claude Kit). Its first
line names this session, so the receiver knows the message is from a session, not from the person. A session
in a turn gets it in that turn; an idle one starts a turn. Exits 1 when it cannot go, or when Claude Code
holds it, with the reason.
  <session>       a session id, a cse_ or session_ id, a unique start of one (6 or more characters), or a
                  session's full name
  <text-or-file>  a file with the message, or the message as text"""


class Bad(Exception):
    pass


def log(line):
    e.log('builder ' + line)


def one_line(s, n=80):
    s = re.sub(r'\s+', ' ', s or '').strip()
    return s if len(s) <= n else s[:n - 1].rstrip() + '…'


def text_arg(x):
    """The text of an argument that is a file's path, or the argument itself."""
    p = os.path.expanduser(x)
    if os.path.isfile(p):
        with open(p, encoding='utf-8', errors='replace') as f:
            return f.read()
    return x


def api():
    """The sessions API (set-session-effort.py)."""
    return e.sse()


# --- sessions ------------------------------------------------------------------------------------------------------

def session(who):
    """{sid, cse, title, transcript} of the session `who` names ('.' or '' for this one), in the forms that
    claude-limit-mode takes (limit-hook.py resolve()). Raises Bad."""
    lh = load('limit-hook')
    s = e.peek()
    try:
        sid, cse = lh.resolve(who or '.', s)
    except lh.Bad as x:
        raise Bad(str(x))
    x = (s.get('sessions') or {}).get(cse) or {} if cse else {}
    if cse and not x.get('title'):  # a builder made moments ago: its record has the title too
        for b in (s.get('builders') or {}).values():
            if b.get('cse') == cse:
                x = dict(x, title=b.get('title'))
    return {'sid': sid or '', 'cse': cse or '', 'title': (x.get('title') or '').strip(),
            'transcript': x.get('transcript') or ''}


def url_of(cse):
    return 'https://claude.ai/code/session_' + cse.split('_', 1)[-1]


def name_of(x):
    return '"%s" (%s)' % (x['title'], x['cse']) if x['title'] else x['cse'] or x['sid']


def hold_of(cse, mid):
    """Claude Code's newest peer_message_hold event for message `mid` in session `cse` (its payload), or None."""
    for ev in api().events(cse, 50):
        p = ev.get('payload') or {}
        if p.get('type') == 'system' and p.get('subtype') == 'peer_message_hold' and p.get('message_uuid') == mid:
            return p
    return None


def held(cse, mid, wait):
    """Read the session's events for up to `wait` seconds: the cause when Claude Code holds message `mid`, else ''.
    Raises when the events can't be read."""
    end = time.time() + wait
    while True:
        h = hold_of(cse, mid)
        if h and h.get('state') == 'held':
            return h.get('cause') or 'no cause given'
        if time.time() >= end:
            return ''
        time.sleep(POLL)


# --- claude-send ---------------------------------------------------------------------------------------------------

def sender_line(me):
    """The first line of a message: which session sent it, and how to answer."""
    if me and me.get('cse'):
        return ('%s A message from the session %s, not from the person. Answer with claude-send %s "<message>".'
                % (MARK, name_of(me), me['cse']))
    return '%s A message from a command on this Mac, not from a session or the person.' % MARK


def send(who, text, me=None, wait=None):
    """Post `text` to session `who` as a new prompt, with the sender's line first: ('sent' | 'held', Claude Code's
    cause of a hold or '', the session). Raises Bad when it can't go."""
    if not text.strip():
        raise Bad('the message is empty')
    t = session(who)
    if not t['cse']:
        raise Bad('%s has no Remote Control link, so Claude cannot take a message for it' % name_of(t))
    if me is None:
        try:
            me = session('.')
        except Bad:
            me = {}
    if me.get('cse') and me['cse'] == t['cse']:
        raise Bad('that is this session')
    rec = record_of(t)[1]
    if rec.get('done_at'):
        raise Bad('%s is a builder whose work is done: %s archived it. Start a new builder with claude-builder'
                  % (name_of(t), 'the Kit' if rec.get('kit_done') else 'its lead'))
    sender = me.get('title') or me.get('cse') or 'a command'
    try:
        code, mid, d = api().say(t['cse'], sender_line(me) + '\n\n' + text.strip() + '\n')
    except Exception as x:
        log(f'send   {t["cse"]} "{t["title"]}" could not get a message from {sender}: {x!r}'[:300])
        raise Bad('Claude could not be reached: %s' % one_line(str(x), 160))
    if not 200 <= code < 300:
        why = 'Claude refused the message (HTTP %d: %s)' % (code, one_line(str(d.get('error') or d), 160))
        log(f'send   {t["cse"]} "{t["title"]}" could not get a message from {sender}: {why}')
        raise Bad(why)
    if rec.get('done_pending'):  # a message is new work: its lead's next --done decides again
        drop_pending(t['cse'], 'it got a message from %s' % sender)
    try:
        cause = held(t['cse'], mid, SEND_WAIT if wait is None else wait)
    except Exception as x:
        log(f'send   {t["cse"]} "{t["title"]}" got a message from {sender}; its events could not be read: {x!r}'[:300])
        return 'sent', '', t
    if not cause:
        log(f'send   {t["cse"]} "{t["title"]}" got a message from {sender}')
        return 'sent', '', t
    line = 'Claude Code holds the message from %s to %s, so it does not get it now. Claude Code\'s reason: %s.' % (
        sender, name_of(t), cause)
    now = time.time()
    with e.state() as s:  # claude-builder --status and the lead's prompt hook name it while it waits
        h = s.setdefault('held', {})
        for k in [k for k, x in h.items() if now - (x or {}).get('at', 0) > HELD_KEEP]:
            h.pop(k)
        h[mid] = {'to': t['cse'], 'to_title': t['title'], 'from': me.get('cse') or '', 'from_title': me.get('title') or '',
                  'cause': cause, 'at': now}
    try:
        e.tell('A message waits: %s' % (t['title'] or t['cse']), line, t['title'] or t['cse'], t['cse'])
        told = 'the Kit told you'
    except Exception as x:
        told = f'the Kit could not tell you: {x!r}'[:160]
    log(f'held   {t["cse"]} "{t["title"]}" Claude Code holds a message from {sender} ({cause}); {told}')
    return 'held', cause, t


def send_main(args):
    if not args or args[0] in ('-h', '--help', 'help'):
        print(SEND_USAGE)
        return 0 if args else 2
    if len(args) < 2:
        print(SEND_USAGE, file=sys.stderr)
        return 2
    try:
        res, cause, t = send(args[0], text_arg(' '.join(args[1:])))
    except Bad as x:
        print('claude-send: %s' % x, file=sys.stderr)
        return 1
    if res == 'held':
        print('claude-send: Claude Code holds the message to %s, so it does not get it now. Claude Code\'s reason: %s. '
              'The Kit told the person.' % (name_of(t), cause), file=sys.stderr)
        return 1
    print('Sent: the message went to %s as a new prompt.' % name_of(t))
    return 0


# --- claude-builder ------------------------------------------------------------------------------------------------

def repo_of(folder):
    """The repository a folder is in (same-work.py repo(): a worktree counts as its main checkout), else ''."""
    try:
        return load('same-work').repo(folder) or ''
    except Exception:
        return ''


def project_of(folder):
    r = repo_of(folder)
    return os.path.basename(r.rstrip('/')) if r else os.path.basename(folder.rstrip('/')) or 'Project'


def title_start(lead, folder):
    """The start of a builder's title: "<lead title> · " (the lead's title cut to LEAD_CHARS, effort-hook.py
    lead_start()), else "<project> · "."""
    return e.lead_start((lead or {}).get('title')) or '%s · ' % project_of(folder)


def work_in(work, lead_title):
    """The work in a builder's title: SAME_WORK when the work name is the lead's title (whole, or as cut in the
    start), so a title is never "<lead title> · <lead title>"."""
    same = {one_line(t, 200).casefold() for t in (lead_title, one_line(lead_title, LEAD_CHARS)) if t}
    return SAME_WORK if one_line(work, 200).casefold() in same else work


def default_title(lead, folder, work=''):
    """"<lead title> · <work>", else "<project> · <work>" (work_in()); NEW_WORK when no work is given."""
    return title_start(lead, folder) + (work_in(one_line(work, WORK_CHARS), (lead or {}).get('title')) or NEW_WORK)


def taken(lead, me='', s=None):
    """The titles of the open builders of the lead `lead` ('' for none), but the builder `me`."""
    s = s if s is not None else e.peek()
    sessions = s.get('sessions') or {}
    out = set()
    for b in (s.get('builders') or {}).values():
        c = b.get('cse')
        x = sessions.get(c) or {}
        if (not c or c == me or b.get('done_at') or (b.get('lead') or '') != (lead or '')
                or (x.get('app') or {}).get('archived')):
            continue
        out.add(x.get('title') or b.get('title') or '')
    return out


def unique(title, taken):
    """`title`, or with " 2", " 3" … after it when another open builder of the same lead has it (taken())."""
    taken = {x.casefold() for x in taken}
    t, n = title, 2
    while t.casefold() in taken:
        t, n = '%s %d' % (title, n), n + 1
    return t


def follow(lead, title, why):
    """The lead `lead` (a cse id) has the new title `title` (`why`, for the log: the name hook, or the person in the
    Claude app). Each of its open builders takes "<new lead title> · <its work>" (work_in()), unique among the lead's
    open builders, oldest first: in its record (title, lead_title, start, work; the old title goes in `was`), its
    session and auto_names, and in the Claude app (the sessions API). A title on the server in the Kit's form, "<the
    lead's title, now or before> · <work>" (effort-hook.py builder_form()), counts as the Kit's, also when the lead or
    the person set it by hand: the record takes it first (adopt()). Left alone, but for lead_title: a builder with a
    whole title from --title (no start), and one the person renamed (its title on the server is none that the Kit gave
    it, effort-hook.py kit_titles(), and not in the Kit's form). Each is a line in the log. Returns [(cse, old title,
    new title)]."""
    title = one_line(title, 200)
    if not lead or not title:
        return []
    start, now, out, kept, took = title_start({'title': title}, ''), time.time(), [], [], []
    with e.state() as s:
        sessions = s.setdefault('sessions', {})
        auto = s.setdefault('auto_names', {})
        mine = sorted((b for b in (s.get('builders') or {}).values()
                       if b.get('cse') and (b.get('lead') or '') == lead and not b.get('done_at')
                       and not ((sessions.get(b['cse']) or {}).get('app') or {}).get('archived')),
                      key=lambda b: b.get('at', 0))
        if all(b.get('lead_title') == title for b in mine):
            return []  # its builders have this title already
        go, taken_ = [], set()
        for b in mine:
            x = sessions.get(b['cse']) or {}
            server = x.get('server_title') or ''
            form = e.builder_form(s, b['cse'], server, (title,)) if server not in e.kit_titles(s, b['cse']) else None
            if form:
                took.append((b['cse'], adopt(s, b, form), server))
            b['lead_title'] = title
            if b.get('start') and not (server and server not in e.kit_titles(s, b['cse'])):
                go.append(b)
            else:
                kept.append((b['cse'], server or x.get('title') or b.get('title') or '', bool(b.get('start'))))
                taken_.add(kept[-1][1])
        for b in go:
            old, was = b.get('title') or '', b['start']
            work = old[len(was):] if old.startswith(was) else b.get('work') or NEW_WORK
            new = unique(start + work_in(work, title), taken_)
            taken_.add(new)
            b['start'] = start
            if new == old:
                continue
            if b.get('work'):  # '' until the name hook names the work of a builder with no --work
                b['work'] = new[len(start):]
            b['was'] = ([t for t in b.get('was') or [] if t != old] + [old])[-WAS_KEEP:]
            b['title'] = new
            sessions.setdefault(b['cse'], {}).update(title=new, title_at=now)
            if auto.get(b['cse']) == old:
                auto[b['cse']] = new
            out.append((b['cse'], old, new))
    for cse, old, server in took:
        log(f'follow {cse} takes "{server}" as its title from the Kit, not "{old}": it has the Kit\'s form, set by '
            f'hand')
    for cse, t, has_start in kept:
        log(f'follow {cse} keeps "{t}": ' + ('the person named it' if has_start else 'its whole title is from --title')
            + f'; its lead {lead} is now "{title}" ({why})')
    for cse, old, new in out:
        try:
            api().rename(cse, new)
            log(f'follow {cse} "{old}" -> "{new}": its lead {lead} is now "{title}" ({why})')
        except Exception as x:
            log(f'follow {cse} "{old}" -> "{new}": its lead {lead} is now "{title}" ({why}); the Claude app could not '
                f'be told: {one_line(repr(x), 160)}')
    return out


def adopt(s, b, form):
    """Under the state lock: builder `b` has a title on the server in the Kit's form (`form`, effort-hook.py
    builder_form(): (lead title, start, work)) that is not the one in its record, as its lead or the person set it by
    hand. Its record takes it as the Kit's: title, start, work and lead_title, and its old title goes in `was`, since
    Claude Code on this Mac may still have it. Returns the old title."""
    lead_title, start, work = form
    old = b.get('title') or ''
    if old and old != start + work:
        b['was'] = ([t for t in b.get('was') or [] if t != old] + [old])[-WAS_KEEP:]
    b.update(title=start + work, start=start, work=work, lead_title=lead_title)
    return old


def realign():
    """Once (`builders_realigned` in the state file): each open builder whose title on the server has the Kit's form
    (effort-hook.py builder_form()) but is not the title in its record, as a lead renamed its builders by hand before
    builders followed their lead, takes that title in its record (adopt()), so it follows its lead from now on. Its
    title on the server comes from the sessions API, else from the Kit's last read. When a read fails, it goes again
    at the next minute check. Returns [(cse, old title, new title)]."""
    s = e.peek()
    if s.get('builders_realigned'):
        return []
    read, failed, out = {}, False, []
    for b in (s.get('builders') or {}).values():
        if b.get('cse') and not b.get('done_at'):
            try:
                read[b['cse']] = (api().session(b['cse']).get('title') or '').strip()
            except Exception:
                failed = True
    with e.state() as s:
        for b in (s.get('builders') or {}).values():
            if not b.get('cse') or b.get('done_at'):
                continue
            x = s['sessions'].setdefault(b['cse'], {})
            server = read.get(b['cse']) or x.get('server_title') or ''
            form = e.builder_form(s, b['cse'], server) if server not in e.kit_titles(s, b['cse']) else None
            if form:
                out.append((b['cse'], adopt(s, b, form), server))
                x.update(title=server, server_title=server)
        if not failed:
            s['builders_realigned'] = time.time()
    for cse, old, new in out:
        log(f'follow {cse} takes "{new}" as its title from the Kit, not "{old}": it has the Kit\'s form, set by hand '
            f'before builders followed their lead')
    return out


def where_line(folder, start):
    """The first line of a builder's first prompt: where it works. The server starts it in its own folder."""
    return ('%s Work in %s. This session starts in %s, so run cd %s first, and read the CLAUDE.md and AGENTS.md '
            'there: they do not load by themselves here.' % (MARK, folder, start or 'the server\'s folder',
                                                              shlex.quote(folder)))


def first_prompt(lead, spec):
    head = '%s You are the builder. Load the sttark-lead-and-builder skill. ' % MARK
    if lead and lead.get('cse'):
        head += 'Your lead is the session %s; report to it with claude-send %s "<message>".' % (name_of(lead), lead['cse'])
    else:
        head += 'You have no lead session; report to the person.'
    return head + '\n\n' + spec.strip() + '\n'


SERVER = re.compile(r'(^|\s)claude (rc|remote-control)(\s|$)')


def server_pid(rows=None):
    """The pid of this Mac's Remote Control server (`claude rc`), or 0."""
    for pid, _, command in rows if rows is not None else e.ps_rows():
        if e.is_claude(command) and SERVER.search(' '.join(['claude'] + command.split()[1:])):
            return pid
    return 0


def server_folder(pid):
    """The folder the server runs in, where it starts each session (lsof on macOS, /proc/<pid>/cwd on Linux), or ''."""
    if not e.kp.MAC:
        try:
            return os.readlink('/proc/%d/cwd' % int(pid))
        except (OSError, ValueError):
            return ''
    try:
        out = subprocess.run([e.kp.lsof(), '-a', '-p', str(pid), '-d', 'cwd', '-Fn'], capture_output=True,
                             text=True, timeout=10).stdout
    except Exception:
        return ''
    return next((l[1:] for l in out.splitlines() if l.startswith('n/')), '')


def server():
    """(environment id, the server's folder) of this Mac's Remote Control server: of the envs keep() learned
    (keep.envs), the one whose server runs a session now, else the one with the newest session. Raises Bad."""
    pid = server_pid()
    if not pid:
        raise Bad('no Remote Control server runs on this Mac' if e.kp.MAC else
                  'no Remote Control server runs on this computer (on Linux the Kit runs it as the systemd user unit '
                  'sttark-claude-rc: systemctl --user start sttark-claude-rc)')
    envs = list((e.peek().get('keep') or {}).get('envs') or [])
    if not envs:
        raise Bad('the Kit has not learned this Mac\'s server yet: it does at its next check, in a minute')
    env = envs[0]
    if len(envs) > 1:
        running = e.server_chats(e.processes()) or {}
        try:
            chats = [c for c in e.open_chats() if c.get('environment_id') in envs
                     and c.get('environment_kind') == 'bridge']
        except Exception as x:
            raise Bad('Claude could not be reached: %s' % one_line(repr(x), 160))
        chats.sort(key=lambda c: (c['id'] in running, c.get('last_event_at') or ''), reverse=True)
        env = chats[0].get('environment_id') if chats else env
    return env, server_folder(pid)


def child(cse, rows=None):
    """The pids of the server's Claude Code for session `cse` (--sdk-url .../sessions/<cse>)."""
    return sorted(p for p, kind in e.copies(cse, '', rows).items() if kind == 'server')


def record_of(t):
    """(key, record) of the builder that session `t` (session()) is, or ('', {}) when the Kit did not start it. A
    builder on the server is kept under its cse id; one from before, a Kit copy, under its conversation's id."""
    for k, b in (e.peek().get('builders') or {}).items():
        if (t.get('cse') and b.get('cse') == t['cse']) or (t.get('sid') and k == t['sid']):
            return k, b
    return '', {}


def on_server(b):
    return b.get('kind') == 'server'


def runs(key, b, rows=None):
    """Whether a Claude Code process runs the builder now: the server's child, or an old builder's Kit copy."""
    cid = '' if on_server(b) else key
    return bool(e.copies(b.get('cse') or '', cid, rows)) or bool(cid and e.screen_ids('kit-' + cid[:8]))


def builders(folder=''):
    """The builders the Kit started, not archived and not done, newest first: [(key, record, what runs)]. With
    `folder`, only those in its repository (or in the folder itself when it is in none)."""
    s = e.peek()
    sessions = s.get('sessions') or {}
    want = (repo_of(folder) or os.path.realpath(folder)) if folder else ''
    rows = e.ps_rows()
    out = []
    for k, b in (s.get('builders') or {}).items():
        if b.get('done_at') or not b.get('cse'):  # its lead archived it (--done), or an old one that never connected
            continue
        x = sessions.get(b['cse']) or {}
        if (x.get('app') or {}).get('archived'):
            continue
        if want and (b.get('repo') or b.get('folder')) != want:
            continue
        on = runs(k, b, rows)
        if on_server(b):
            what = 'runs' if on else 'on the server, no Claude Code now'
        else:
            kept = b['cse'] in ((s.get('keep') or {}).get('alone') or {})
            what = 'runs' if on else 'stopped, the Kit starts it again' if kept else 'stopped'
        out.append((k, dict(b, title=x.get('title') or b.get('title') or ''), what))
    return sorted(out, key=lambda r: -r[1].get('at', 0))


def list_main(args):
    folder = os.path.realpath(os.path.expanduser(args[0])) if args else ''
    found = builders(folder)
    if not found:
        print('No builder' + (' for %s' % folder if folder else '') + '. Start one with claude-builder.')
        return 0
    sessions = e.peek().get('sessions') or {}
    for k, b, on in found:
        work = b.get('work') or ''  # --work, or the name hook's name for it
        lead = b.get('lead') or ''
        lt = (sessions.get(lead) or {}).get('title') or b.get('lead_title') or ''
        print('%s  %s  %s  %s\n    work %s, lead %s, folder %s, started %s' % (
            b['cse'], b['title'], on, url_of(b['cse']), '"%s"' % work if work else 'not named yet',
            ('"%s" (%s)' % (lt, lead) if lt else lead) or 'none', b.get('folder') or '',
            time.strftime('%a %-d %b %-I:%M %p', time.localtime(b.get('at', 0)))))
    return 0


def reading(key, b, tp, rows=None):
    """What the Kit reads of a builder on this Mac now, with no request: {'pids': the Claude Code processes that run
    it (copies()), 'status': Claude Code's own status of the copy (~/.claude/sessions/<pid>.json: 'idle', 'busy', ...;
    '' with no record), 'since': when that status began (its statusUpdatedAt), 'waiting': what it waits on from the
    person, 'work': its agents, background commands and Monitors (copy_work(); None when they can't be read), 'typed':
    the time of a prompt the Kit typed into it with no answer (when a wait brought it back), 'waits': its open
    claude-waits}."""
    cse = b.get('cse') or ''
    cid = '' if on_server(b) else key
    rows = rows if rows is not None else e.ps_rows()
    out = {'pids': sorted(e.copies(cse, cid, rows)), 'status': '', 'since': 0, 'waiting': '', 'work': None,
           'typed': 0, 'waits': []}
    for pid in out['pids']:
        r = e.copy_record(pid)
        status, waiting = str(r.get('status') or ''), str(r.get('waitingFor') or '')
        if status or waiting:
            out.update(status=status, waiting=waiting, since=(r.get('statusUpdatedAt') or 0) / 1000.0)
        if waiting or (status and status != 'idle'):
            break
    try:
        out['work'] = e.copy_work(tp, cse, None, rows)[0] if tp else None
    except Exception as x:
        log(f'error  {cse} could not read what runs in it: {x!r}'[:300])
    s = e.peek()
    for r in e.typed_list(cse, s) if cse else []:
        if not r.get('lost') and (not tp or e.typed_state(tp, r)[0] != 'answered'):
            out['typed'] = r.get('at', 0)
            break
    out['waits'] = [x for x in (s.get('waits') or {}).values() if cse and x.get('cse') == cse and x.get('stage') != 'back']
    return out


def busy(key, b, tp, rows=None):
    """Why the builder is not idle, in words, or []: its turn runs (TURN_RUNS) or it waits on the person, its agents,
    background commands or Monitors run, a prompt the Kit typed into it has no answer, or it has an open claude-wait
    (reading(), busy_of())."""
    return busy_of(reading(key, b, tp, rows))


def busy_of(r):
    """busy() of a reading() already made."""
    out = []
    if r['waiting']:
        out.append('it waits on the person (%s)' % r['waiting'])
    elif r['status'] and r['status'] != 'idle':
        out.append(TURN_RUNS)
    if e.work_ids(r['work']):
        out.append(e.work_words(r['work']))
    if r['typed']:
        out.append('it has not answered the prompt the Kit typed in at %s' % e.hm(r['typed']))
    if r['waits']:
        out.append('it has %d open claude-wait%s' % (len(r['waits']), '' if len(r['waits']) == 1 else 's'))
    return out


def archive(cse):
    """Archive the session through the API: (True, '') when it is archived (409: it was already), else (False or
    None when Claude could not be reached, why)."""
    try:
        code, d = api().archive(cse)
    except Exception as x:
        return None, one_line(repr(x), 160)
    if 200 <= code < 300 or code == 409:
        return True, ''
    return False, 'HTTP %d: %s' % (code, one_line(str(d.get('error') or d), 160))


def done(who, force=False, kit='', pending=False):
    """--done: archive a builder whose work is done. Returns (title, cse, archived: True, False, None when Claude
    could not be reached, or 'pending', why). Raises Bad. When the only work is its turn (TURN_RUNS), as when the lead
    runs it in the same turn as the builder's last report, it is not archived now: its record gets `done_pending`
    {at, by: 'lead'}, and the minute check archives it when the turn ends (pending_done()); 'pending'. `kit`: why the
    Kit does it itself (idle_done()), not the lead: then the record gets `kit_done` too, for the lead's next status.
    `pending`: the minute check ends a lead's --done that waited for the turn's end. With `kit` or `pending`, an
    archive that fails leaves it open, to go again."""
    t = session(who)
    key, b = record_of(t)
    if not key:
        raise Bad('%s is not a builder that claude-builder started' % name_of(t))
    cse = b.get('cse') or t.get('cse') or ''
    title = t.get('title') or b.get('title') or ''
    try:
        me = session('.')
    except Bad:
        me = {}
    if (me.get('cse') and me['cse'] == cse) or (me.get('sid') and me['sid'] == key):
        raise Bad('that is this session: its lead archives a builder')
    if b.get('done_at'):
        raise Bad('"%s" is done already: %s archived it' % (title, 'the Kit' if b.get('kit_done') else 'its lead'))
    rows = e.ps_rows()
    tp = transcript_of(b, t, sorted(e.copies(cse, '' if on_server(b) else key, rows)))
    why = busy(key, b, tp, rows)
    now = time.time()
    if why == [TURN_RUNS] and not force and not kit and not pending:
        with e.state() as s:
            rec = (s.get('builders') or {}).get(key)
            if rec is None or rec.get('done_at'):
                raise Bad('"%s" is done already' % title)
            rec['done_pending'] = {'at': now, 'by': 'lead'}
        cache = read_cache()  # the lead's next prompt reads its status again, with the pending archive
        if cse in cache:
            cache[cse] = {'prs': cache[cse].get('prs'), 'prs_at': cache[cse].get('prs_at', 0)}
            write_cache(cache)
        log(f'pend   {cse or key[:8]} "{title}" its lead ended it while its turn runs: the Kit archives it when the '
            f'turn ends')
        return title, cse, 'pending', ''
    if why and not force:
        raise Bad('"%s" still works: %s. Wait until it reports, or give --force' % (title, '; '.join(why)))
    with open(os.path.join(KIT, 'keep.lock'), 'w') as lock:  # keep() writes `keep` whole when it's done; wait for it
        fcntl.flock(lock, fcntl.LOCK_EX)
        with e.state() as s:
            # keep() never starts it again: an old builder, or one on the server that runs in a Kit copy now (after
            # claude-wait, or two wakes that brought nothing)
            alone = ((s.get('keep') or {}).get('alone') or {}).pop(cse, None) or {}
            s.setdefault('builders', {}).setdefault(key, b)['done_at'] = now
            asked = s['builders'][key].pop('done_pending', None)
            if kit:
                s['builders'][key]['kit_done'] = {'at': now, 'why': kit}
            waits = [k for k, x in (s.get('waits') or {}).items() if cse and x.get('cse') == cse]
            for k in waits:  # an open wait would bring it back
                s['waits'].pop(k)
    if cse:
        e.typed_edit(cse, lambda rs: [])  # nothing for it to answer: no "the session was archived" notice
        sw = load('same-work')
        with sw.record() as d:  # a message queued for it before would bring it back
            for k in [k for k, q in d['queue'].items() if (q.get('target') or {}).get('cse') == cse]:
                d['queue'].pop(k)
    # A Kit copy ends first (SIGKILL, which never archives), then the archive: an old builder's, or a server builder's
    # copy in a kit- screen (its conversation's id); the server ends its own child at the archive
    ctp = alone.get('transcript') or tp
    cid = key if not on_server(b) else os.path.basename(ctp)[:-len('.jsonl')] if ctp.endswith('.jsonl') else ''
    ended = []
    if cid:
        ended = e.end_copy(sorted(p for p, kind in e.copies(cse, cid, rows).items() if kind in ('kit', 'other')), rows)
        e.quit_screen('kit-' + cid[:8])
    archived, err = archive(cse) if cse else (False, 'it has no Remote Control link')
    again = bool(kit or pending) and not archived
    if again:  # the Kit's own archive, or a lead's that waited for the turn's end: open again, to go at a later check
        with e.state() as s:
            for k in ('done_at', 'kit_done'):
                s['builders'][key].pop(k, None)
            if pending and asked:
                s['builders'][key]['done_pending'] = asked
    log(f'done   {cse or key[:8]} "{title}" ' + (f'the Kit ended it: {kit}' if kit else 'its lead ended it')
        + (' at %s, when its turn ended' % e.hm(asked['at']) if pending and asked else '')
        + (f' with --force ({"; ".join(why)})' if why else '')
        + (f'; ended its Kit copy ({len(ended)} process{"es" if len(ended) != 1 else ""})' if ended else '')
        + ('; archived through the API' if archived else f'; not archived: {err}')
        + ('; it tries again at a later check' if again else '')
        + (f'; dropped {len(waits)} open wait(s)' if waits else ''))
    return title, cse, archived, err


def done_main(args):
    args = list(args)
    force = '--force' in args
    args = [a for a in args if a != '--force']
    if len(args) != 1:
        print(BUILDER_USAGE, file=sys.stderr)
        return 2
    try:
        title, cse, archived, err = done(args[0], force)
    except Bad as x:
        print('claude-builder: %s' % x, file=sys.stderr)
        return 1
    if archived == 'pending':
        print('"%s" ends its turn now; the Kit archives it when the turn ends.' % title)
        return 0
    if archived:
        print('Archived: "%s" (%s). The Kit does not start it again.' % (title, cse))
        return 0
    print('claude-builder: "%s" (%s) is done, and the Kit does not start it again, but Claude did not archive it: %s.'
          % (title, cse, err), file=sys.stderr)
    return 1


# --- claude-builder --status, and the lead's prompt hook ----------------------------------------------------------

def ago(t, now):
    """'under 1 min', '12 min', '2 h 5 min'."""
    m = int(max(0, now - t) // 60)
    if m < 1:
        return 'under 1 min'
    if m < 60:
        return '%d min' % m
    return '%d h %d min' % (m // 60, m % 60) if m % 60 else '%d h' % (m // 60)


def when(t, now):
    return '%s (%s ago)' % (e.hm(t), ago(t, now))


def at_of(ev):
    """An event's time as a Unix time: the API's created_at (ISO, UTC), or a number as it is."""
    v = ev.get('created_at')
    if isinstance(v, (int, float)):
        return float(v)
    return float(e.iso_time(v)) if isinstance(v, str) else 0.0


def blocks(p):
    """The content blocks of a user or assistant event's message; plain text is one text block."""
    c = (p.get('message') or {}).get('content')
    if isinstance(c, str):
        return [{'type': 'text', 'text': c}]
    return [x for x in c if isinstance(x, dict)] if isinstance(c, list) else []


def text_of(bl):
    return '\n'.join(x.get('text') or '' for x in bl if x.get('type') == 'text').strip()


def is_message(p):
    """A user event that is a message (a prompt, a claude-send), not a tool's result."""
    bl = blocks(p)
    return bool(text_of(bl)) and not any(x.get('type') == 'tool_result' for x in bl)


def to_names(to, x):
    """Whether `to`, a claude-send target, names session x ({cse, title}), in the forms claude-send takes."""
    to = to.strip()
    c = 'cse_' + to[len('session_'):] if to.startswith('session_') else to
    return bool(to and x.get('cse')) and (c == x['cse'] or (len(c) >= 6 and x['cse'].startswith(c))
                                          or to.lower() == (x.get('title') or '').strip().lower())


SEND_CALL = re.compile(r'(?:^|[\s;&|(])claude-send\s+')


def sent_by(command, to=None):
    """The message of a claude-send in a Bash command, when it goes to session `to` ({cse, title}; any session when
    None), else None: the text, a heredoc's text, or the text of the file it names."""
    m = SEND_CALL.search(command or '')
    if not m:
        return None
    rest = command[m.end():]
    try:
        words = shlex.split(rest)
    except ValueError:
        words = rest.split()
    if len(words) < 2 or (to is not None and not to_names(words[0], to)):
        return None
    msg = []
    for w in words[1:]:
        if w in ('&&', '||', ';', '|', '&') or re.match(r'\d?>', w):
            break
        msg.append(w)
    text = ' '.join(msg).strip()
    h = re.search(r'<<-?\s*[\'"]?(\w+)[\'"]?[^\n]*\n(.*?)\n\s*\1\b', text, re.S)
    if h:
        return h.group(2).strip()
    f = re.fullmatch(r'\$\(cat\s+([^)\s]+)\)', text)
    p = os.path.expanduser(f.group(1) if f else text)
    if p and '\n' not in p and os.path.isfile(p):
        try:
            return text_arg(p)[:2000].strip()
        except OSError:
            pass
    return text


def facts(evs, lead=None):
    """What a session's events (newest first, events()) tell, with no model: 'said', the last 3 texts it wrote,
    [(time, text)] newest first; 'report', (time, text) of its newest claude-send (a Bash call) to `lead` ({cse,
    title}; to any session when None); 'ended', when its newest turn ended (a result event); 'began', when the turn
    after that end began (its first message); 'unread', (time, text, uuid) of the oldest message to it with nothing
    from it after; 'holds', {message uuid: [time of its first hold, its newest state, cause]} from peer_message_hold;
    'messages', {uuid: (time, text)} of the messages to it."""
    f = {'said': [], 'report': None, 'ended': 0, 'began': 0, 'unread': None, 'holds': {}, 'messages': {}}
    answered = False
    for ev in evs:
        p = ev.get('payload') or {}
        t, kind = at_of(ev), p.get('type')
        if kind == 'assistant':
            answered = True
            for x in reversed(blocks(p)):
                if x.get('type') == 'text' and (x.get('text') or '').strip() and len(f['said']) < 3:
                    f['said'].append((t, x['text'].strip()))
                elif x.get('type') == 'tool_use' and x.get('name') == 'Bash' and not f['report']:
                    m = sent_by(str((x.get('input') or {}).get('command') or ''), lead)
                    if m:
                        f['report'] = (t, m)
        elif kind == 'result':
            answered = True
            f['ended'] = f['ended'] or t
        elif kind == 'user' and is_message(p):
            text = text_of(blocks(p))
            f['messages'][p.get('uuid') or ''] = (t, text)
            if not f['ended']:
                f['began'] = t
            if not answered and not text.startswith('<'):  # not Claude Code's own note, such as a task's end
                f['unread'] = (t, text, p.get('uuid') or '')
        elif kind == 'system' and p.get('subtype') == 'peer_message_hold' and p.get('message_uuid'):
            h = f['holds'].setdefault(p['message_uuid'], [t, p.get('state') or '', p.get('cause') or ''])
            if p.get('state') == 'held':
                h[0] = t
    return f


def report_in(tp, cse):
    """(time, text) of the newest message from session `cse` in a conversation's record (a claude-send it got: its
    first line names the sender), or None."""
    needle = ('(%s), not from the person' % cse).encode()
    for line in reversed(e.tail_bytes(tp, 4 * 1024 * 1024).split(b'\n') if tp and cse else []):
        if needle not in line:
            continue
        try:
            d = json.loads(line)
        except ValueError:
            continue
        text = text_of(blocks(d)) if d.get('type') == 'user' else ''
        if text.startswith(MARK + ' A message from the session') and needle.decode() in text.split('\n', 1)[0]:
            return e.iso_time(d.get('timestamp')) or 0, (text.split('\n', 1) + [''])[1].strip()
    return None


def sender_of(text):
    """Who sent a message, from its first line: '"<title>"', 'a session', or 'the person or the app'."""
    m = re.match(re.escape(MARK) + r' A message from the session "([^"]*)"', text or '')
    return '"%s"' % m.group(1) if m else 'a session' if (text or '').startswith(MARK + ' A message from') \
        else 'the person or the app'


def message_waits(cse, f, r, s, now, events_of):
    """The messages to or from builder `cse` that wait, [(since, words)], oldest first: one to it that Claude Code holds
    or held and did not deliver (peer_message_hold in its events, `f`), one it has not read UNREAD_AFTER on (and why),
    one from it that claude-send saw held (`held` in the state file) and that its target's events (`events_of(cse)`,
    None when they can't be read) still show held, and a prompt the Kit typed into it with no answer."""
    out, seen = [], set()

    def hold(t0, state, cause, words):
        if state == 'held':
            out.append((t0, '%s: Claude Code holds it (%s)' % (words, cause or 'no cause given')))
        elif not DELIVERED.search(state) and now - t0 < DROPPED_SHOW:
            out.append((t0, '%s did not arrive: its hold ended as "%s" (%s)' % (words, state, cause or 'no cause given')))
    for mid, (t0, state, cause) in f['holds'].items():
        seen.add(mid)
        hold(t0, state, cause, 'a message from %s to it' % sender_of(f['messages'].get(mid, (0, ''))[1]))
    u = f['unread']
    if u and u[2] not in seen and now - u[0] > UNREAD_AFTER:
        why = ('no Claude Code runs it now' if not r['pids'] else 'it waits on the person (%s)' % r['waiting']
               if r['waiting'] else 'its turn runs a step and has not read it yet' if r['status'] not in ('', 'idle')
               else 'Claude Code started no turn for it')
        out.append((u[0], 'a message from %s to it has no answer: %s' % (sender_of(u[1]), why)))
    for mid, x in sorted((s.get('held') or {}).items(), key=lambda kv: (kv[1] or {}).get('at', 0)):
        if mid in seen or (x or {}).get('from') != cse or now - x.get('at', 0) > HELD_KEEP:
            continue
        evs = events_of(x.get('to') or '')
        words = 'its message to "%s"' % (x.get('to_title') or x.get('to'))
        if evs is None:
            out.append((x['at'], '%s: Claude Code held it (%s); its state could not be read now' % (words, x.get('cause'))))
            continue
        h = facts(evs)['holds'].get(mid)
        if h:
            hold(h[0], h[1], h[2], words)
    if r['typed']:
        out.append((r['typed'], 'the prompt the Kit typed into it has no answer'))
    return sorted(out)


def pulls(b, tp, timeout):
    """Its open pull requests, [(number, title)]: those of this Mac's GitHub user in its repository (gh pr list in its
    folder) that its conversation names (a /pull/<n> link, or the branch after -b, -c or origin); all of them when its
    conversation can't be read. None when gh fails or takes longer than `timeout` seconds."""
    try:
        r = subprocess.run([GH, 'pr', 'list', '--state', 'open', '--author', '@me', '--limit', '30', '--json',
                            'number,title,headRefName'], cwd=b.get('folder') or b.get('repo') or None,
                           capture_output=True, text=True, timeout=timeout)
        prs = json.loads(r.stdout) if r.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    if not isinstance(prs, list):
        return None
    known = bool(tp) and os.path.isfile(tp)
    data = e.tail_bytes(tp, 16 * 1024 * 1024) if known else b''
    nums = {int(n) for n in re.findall(rb'/pull/(\d+)', data)}

    def its(p):
        br = (p.get('headRefName') or '').encode()
        return not known or p.get('number') in nums or bool(br and re.search(
            rb'(?:-[bcB]|origin)\s+' + re.escape(br) + rb'(?![\w/.-])', data))
    return [(p.get('number'), p.get('title') or '') for p in prs if isinstance(p, dict) and its(p)]


def transcript_of(b, x, pids):
    """The builder's conversation record on this Mac: from the Kit's state, else the one Claude Code's own record of
    the copy that runs it names (~/.claude/projects/*/<sessionId>.jsonl); '' when there is none."""
    tp = b.get('transcript') or x.get('transcript') or ''
    if tp or not pids:
        return tp
    sid = str(e.copy_record(pids[0]).get('sessionId') or '')
    found = glob.glob(os.path.join(e.CLAUDE_DIR, 'projects', '*', sid + '.jsonl')) if sid else []
    return found[0] if found else ''


def in_turn(r, f):
    """Whether the builder's turn runs: Claude Code's own record of its copy (reading()), else its events (`f`)."""
    return bool(r['pids'] and (r['status'] not in ('', 'idle') or (not r['status'] and f['began'])))


def at_work(r, f):
    """Whether the builder works now: its turn runs, or an agent, background command or Monitor runs in it. Not while
    it waits on the person."""
    return not r['waiting'] and (in_turn(r, f) or bool(r['pids'] and e.work_ids(r['work'])))


def turn_words(r, f, now):
    """In a turn or idle, and since when: Claude Code's own record of its copy (reading()), with the times from its
    events (`f`), else from that record."""
    if not r['pids']:
        return 'No Claude Code runs it now; the server starts it at its next message.' + (
            ' Its last turn ended at %s.' % when(f['ended'], now) if f['ended'] else '')
    if r['waiting']:
        return 'It waits on the person (%s)%s.' % (r['waiting'], ' since %s' % when(r['since'], now) if r['since'] else '')
    busy_ = in_turn(r, f)
    since = (f['began'] or r['since']) if busy_ else (f['ended'] or r['since'])
    return ('In a turn' if busy_ else 'Idle') + (' since %s' % when(since, now) if since else '') + '.'


def idle_since(r, f):
    """When the builder's last turn ended, while it is idle now (no turn, no question to the person, no message after
    its last turn), else 0: from its events (`f`, facts()), else Claude Code's own record of its copy (reading())."""
    if r['waiting'] or f['began'] or (r['pids'] and r['status'] not in ('', 'idle')):
        return 0
    return f['ended'] or (r['since'] if r['pids'] else 0)


def left_in(r, waits, prs):
    """What keeps an idle builder from done, in words, [] when nothing does: an agent, background command or Monitor
    at work, an open claude-wait, a message that waits (message_waits()), an open pull request, or one of those that
    could not be read."""
    out = []
    if r['work'] is None:
        out.append('what runs in it could not be read')
    elif e.work_ids(r['work']):
        out.append(e.work_words(r['work']))
    if r['waits']:
        out.append('an open claude-wait')
    if waits:
        out.append('a message that waits')
    if prs is None:
        out.append('its pull requests could not be read')
    elif prs:
        out.append('an open pull request')
    return out


def lead_sent(cse, lead, f, s):
    """When the lead `lead` last sent builder `cse` a message, as far as its events (`f`, facts()) and the state file's
    `held` show; 0 for none. A message Claude Code held, with no sender known, counts too."""
    needle = '(%s), not from the person' % lead
    times = [t for t, text in f['messages'].values() if lead and needle in text.split('\n', 1)[0]]
    times += [h[0] for mid, h in f['holds'].items() if mid not in f['messages']]
    times += [x.get('at', 0) for x in (s.get('held') or {}).values() if x.get('to') == cse and x.get('from') == lead]
    return max(times, default=0)


def work_line(work, now, cut):
    """Its agents, background commands and Monitors at work, with their names and ages (copy_work())."""
    if work is None:
        return 'What runs in it could not be read.'
    parts = []
    for key, one in (('agents', 'agent'), ('commands', 'background command'), ('monitors', 'Monitor')):
        items = work.get(key) or []
        if items:
            names = ', '.join('"%s"%s' % (one_line(w.get('what') or w.get('id') or '', cut).replace('"', "'"),
                                          ' (%s)' % ago(w['start'], now) if w.get('start') else '') for w in items[:4])
            parts.append('%d %s%s: %s%s' % (len(items), one, '' if len(items) == 1 else 's', names,
                                            ', ...' if len(items) > 4 else ''))
    return ('At work: %s.' % '; '.join(parts)) if parts else 'No agent, background command or Monitor runs in it.'


def status(key, b, full=True, timeout=STATUS_TIME, prs=False, lead_tp='', now=None):
    """The builder's real state: {'lines': its status, the first line names it; 'prs': its open pull requests, or None
    when gh failed; 'waits': [(since, words)] of its messages that wait; 'idle': since when it is idle (idle_since(),
    0 when it is not or its events could not be read); 'works': it is at work (at_work()); 'left': what keeps it from
    done (left_in()); 'lead_sent': when its lead last sent it a message (lead_sent())}. The lines: the messages that
    waited longer than WAIT_LONG first, with the reason; in a turn or idle, and since when, and the agents, background
    commands and Monitors at work; the last 3 things it said, with times; its last report to its lead; the other
    messages that wait; its open pull requests; and, when it is idle LOOKS_DONE or more with nothing left, that it looks
    done, unless the person brought it back from the archive (`unarchived_at`). From its events (one request), Claude Code's records on this Mac
    (reading()), the state file, its lead's record (`lead_tp`, else the Kit's), and gh at the same time (`prs`, a list already read,
    skips it); each request takes at most `timeout` seconds. `full`: whole lines for the command; else short ones for
    the prompt hook."""
    now = now or time.time()
    s = e.peek()
    cse = b.get('cse') or ''
    x = (s.get('sessions') or {}).get(cse) or {}
    title = x.get('title') or b.get('title') or ''
    lines = ['Builder "%s" (%s), in %s:' % (title, cse, os.path.basename((b.get('repo') or b.get('folder') or '').rstrip('/')))]
    if b.get('done_at'):
        kit = b.get('kit_done') or {}
        return {'lines': lines + ['- Done: %s at %s%s.' % ('the Kit archived it' if kit else 'its lead archived it',
                                                            when(b['done_at'], now), ': ' + kit['why'] if kit else '')],
                'prs': [], 'waits': [], 'idle': 0, 'works': False, 'left': [], 'lead_sent': 0}
    rows = e.ps_rows()
    tp = transcript_of(b, x, sorted(e.copies(cse, '' if on_server(b) else key, rows)))
    lead = {'cse': b.get('lead') or '', 'title': b.get('lead_title') or ''} if b.get('lead') else None
    pool = ThreadPoolExecutor(3)
    asked = pool.submit(api().events, cse, STATUS_EVENTS, timeout) if cse else None
    pr_job = pool.submit(pulls, b, tp, timeout) if prs is False else None
    r = reading(key, b, tp, rows)
    try:
        evs, err = (asked.result() if asked else []), ''
    except Exception as y:
        evs, err = [], one_line(str(y) or type(y).__name__, 120)
    f = facts(evs, lead)
    other = {}

    def events_of(c):
        if c not in other:
            try:
                other[c] = api().events(c, 50, timeout) if c else None
            except Exception:
                other[c] = None
        return other[c]
    waits = message_waits(cse, f, r, s, now, events_of)
    got = report_in(lead_tp or ((s.get('sessions') or {}).get(b.get('lead') or '') or {}).get('transcript') or '', cse)
    report = max([y for y in (f['report'], got) if y], key=lambda y: y[0], default=None)
    prs = pr_job.result() if pr_job else prs
    pool.shutdown(wait=False)
    cut = 400 if full else 110
    for t0, words in waits:
        if now - t0 > WAIT_LONG:
            lines.append('- A message waits %s, more than %d min: %s; since %s.' % (
                ago(t0, now), WAIT_LONG // 60, words, e.hm(t0)))
    open_waits = len(r['waits'])
    lines.append('- %s %s%s' % (turn_words(r, f, now), work_line(r['work'], now, 200 if full else 50),
                                ' It has %d open claude-wait%s.' % (open_waits, '' if open_waits == 1 else 's')
                                if open_waits else ''))
    if b.get('done_pending'):
        lines.append('- Archives when its turn ends: its lead ran claude-builder --done at %s.'
                     % e.hm(b['done_pending'].get('at') or now))
    if err:
        lines.append('- Its conversation could not be read now (%s), so what it said and its messages are not here.' % err)
    elif f['said'] and full:
        lines.append('- What it said last, newest last:')
        lines += ['    %s: %s' % (e.hm(t), one_line(text, cut)) for t, text in reversed(f['said'])]
    elif f['said']:
        lines.append('- It said: ' + '; '.join('%s "%s"' % (e.hm(t), one_line(text, cut).replace('"', "'"))
                                               for t, text in reversed(f['said'])))
    if report:
        lines.append('- Its last report to its lead, %s: %s' % (when(report[0], now) if report[0] else 'time not known',
                                                                 one_line(report[1], 600 if full else 200)))
    elif not err:
        lines.append('- No report to its lead in its newest events.')
    for t0, words in waits:
        if now - t0 <= WAIT_LONG:
            lines.append('- A message waits, since %s: %s.' % (when(t0, now), words))
    if prs is not None:
        lines.append('- Open pull requests: ' + (', '.join('#%s "%s"' % (n, one_line(t, 60 if not full else 120))
                                                           for n, t in prs[:6]) or 'none') + '.')
    idle, left, sent = 0 if err else idle_since(r, f), left_in(r, waits, prs), lead_sent(cse, b.get('lead'), f, s)
    if idle and now - idle >= LOOKS_DONE and not left and not b.get('unarchived_at') and not b.get('done_pending'):
        lines.append('- Looks done: run claude-builder --done %s, unless you have more work for it now. If it stays so '
                     'and you send it nothing, the Kit archives it at %s.' % (cse, e.hm(max(idle, sent) + AUTO_DONE)))
    return {'lines': lines, 'prs': prs, 'waits': waits, 'idle': idle, 'works': at_work(r, f), 'left': left,
            'lead_sent': sent}


def statuses(found, full, timeout, cache=None, lead_tp='', fresh=()):
    """status() of each builder in `found` [(key, record)] at the same time, in their order. `cache` ({cse: {at,
    lines, prs, prs_at}}, the prompt hook's): a status read less than STATUS_FRESH ago is given again, unless its cse
    is in `fresh`, and a list of pull requests less than PULLS_FRESH old is used again; each new status goes in it."""
    now = time.time()
    cache = cache if cache is not None else {}

    def one(kb):
        key, b = kb
        c = cache.get(b.get('cse') or '') or {}
        if c.get('lines') and now - c.get('at', 0) < STATUS_FRESH and b.get('cse') not in fresh:
            return c
        prs = c.get('prs') if c.get('prs') is not None and now - c.get('prs_at', 0) < PULLS_FRESH else False
        got = status(key, b, full, timeout, prs, lead_tp, now)
        entry = dict(got, at=now, prs_at=now if prs is False and got['prs'] is not None else c.get('prs_at', 0))
        cache[b.get('cse') or ''] = entry
        return entry
    with ThreadPoolExecutor(max(1, min(4, len(found)))) as pool:
        return list(pool.map(one, found))


def read_cache():
    try:
        with open(STATUS_FILE) as f:
            d = json.load(f)
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write_cache(d):
    try:
        e.write_json(STATUS_FILE, d)
    except OSError:
        pass


def status_main(args):
    try:
        if args:
            t = session(args[0])
            key, b = record_of(t)
            if not key:
                raise Bad('%s is not a builder that claude-builder started' % name_of(t))
            found = [(key, b)]
        else:
            try:
                me = session('.')
            except Bad:
                me = {}
            found = [(k, b) for k, b, _ in builders() if not me.get('cse') or b.get('lead') == me['cse']]
            if not found:
                print('No builder of this session' if me.get('cse') else 'No builder', end='')
                print('. claude-builder --list shows every builder.')
                return 0
    except Bad as x:
        print('claude-builder: %s' % x, file=sys.stderr)
        return 1
    cache = read_cache()
    got = statuses(found, True, STATUS_TIME, cache, fresh={b.get('cse') for _, b in found})
    print('\n\n'.join('\n'.join(g['lines']) for g in got))
    for c in list(cache):  # the hook's own short lines go there: the command's long ones are not for a prompt
        if c in {b.get('cse') for _, b in found}:
            cache[c] = {'prs': cache[c].get('prs'), 'prs_at': cache[c].get('prs_at', 0)}
    write_cache(cache)
    return 0


HOOK_HEAD = ('%s Your builders now, as the Kit read them from each builder\'s conversation and from Claude Code on '
             'this Mac. Give status from this, never from memory, the Kit\'s log or a queue. claude-builder --status '
             '<builder> gives more.' % MARK)


def me_of(data, s):
    """The cse of the session a hook runs in: from the state file's record of its conversation, else
    effort-hook.py session_id()."""
    tp, sid = data.get('transcript_path') or '', data.get('session_id') or ''
    for c, x in (s.get('sessions') or {}).items():
        t = (x.get('transcript') or '') if isinstance(x, dict) else ''
        if t and (t == tp or (sid and os.path.basename(t) == sid + '.jsonl')):
            return c
    return e.session_id(tp) or ''


def only_one(found, got, me):
    """[ONLY_ONE] once for a lead's only open builder, when it is at work, its lead has not ended it (`done_pending`)
    and it started ONLY_AFTER or more ago; else []. `only_told` in its record keeps that the lead `me` was told."""
    if len(found) != 1:
        return []
    (k, b), g = found[0], got[0]
    if (not g.get('works') or b.get('done_pending') or b.get('only_told')
            or time.time() - b.get('at', 0) < ONLY_AFTER):
        return []
    with e.state() as s:
        rec = (s.get('builders') or {}).get(k)
        if not rec or rec.get('only_told'):
            return []
        rec['only_told'] = time.time()
    log(f'status {b.get("cse")} "{b.get("title") or ""}" its lead {me} was told: only this builder runs')
    return [ONLY_ONE]


def prompt_hook(data):
    """The lead's prompt hook: the status of each builder that this session leads and that is not done, for the
    prompt's context; '' in any other session, with no request and no ps. A status is read again after
    STATUS_FRESH seconds, and at once for a builder whose message this prompt is. A builder that the Kit archived
    itself (idle_done()) is a line once, at the lead's next prompt, and so is ONLY_ONE (only_one())."""
    s = e.peek()
    bs = s.get('builders') or {}
    archived = {k: b for k, b in bs.items() if b.get('lead') and b.get('done_at')
                and (b.get('kit_done') or {}).get('at') and not b['kit_done'].get('told')}
    leads = {b.get('lead') for b in bs.values() if b.get('lead') and not b.get('done_at')}
    leads |= {b['lead'] for b in archived.values()}
    me = me_of(data, s) if leads else ''
    if not me or me not in leads:
        return ''
    found = [(k, b) for k, b, _ in builders() if b.get('lead') == me]
    archived = {k: b for k, b in archived.items() if b['lead'] == me}
    notes = ['The Kit archived builder "%s" (%s) at %s: %s. Tell the person in one line.' % (
        (s.get('sessions') or {}).get(b.get('cse') or '', {}).get('title') or b.get('title') or '', b.get('cse') or k,
        e.hm(b['kit_done']['at']), b['kit_done'].get('why') or 'its work was done') for k, b in archived.items()]
    if archived:
        with e.state() as st:
            for k in archived:
                ((st.get('builders') or {}).get(k) or {}).get('kit_done', {})['told'] = time.time()
        for k, b in archived.items():
            log(f'status {b.get("cse") or k} "{b.get("title") or ""}" its lead {me} was told: the Kit archived it')
    if not found:
        return '\n'.join([HOOK_HEAD] + notes) if notes else ''
    first = (data.get('prompt') or '').lstrip().split('\n', 1)[0]
    fresh = {b.get('cse') for _, b in found if first.startswith(MARK + ' A message from the session')
             and '(%s)' % b.get('cse') in first}
    cache = read_cache()
    got = statuses(found, False, HOOK_TIME, cache, data.get('transcript_path') or '', fresh)
    told = cache.setdefault('told', [])
    for (_, b), g in zip(found, got):
        for t0, words in g.get('waits') or []:
            k = '%s %d %s' % (b.get('cse'), t0, words[:60])
            if time.time() - t0 > WAIT_LONG and k not in told:
                told.append(k)
                log(f'status {b.get("cse")} "{b.get("title") or ""}" its lead {me} was told: a message waits '
                    f'{ago(t0, time.time())}: {words}'[:400])
    cache['told'] = told[-50:]
    write_cache(cache)
    return '\n'.join([HOOK_HEAD] + notes + ['\n'.join(g['lines']) for g in got] + only_one(found, got, me))


def hook_main():
    """UserPromptSubmit: never stops a prompt."""
    try:
        data = json.load(sys.stdin)
        text = prompt_hook(data) if isinstance(data, dict) else ''
    except Exception as x:
        log(f'error  status for a lead\'s prompt: {x!r}'[:300])
        text = ''
    if text:
        print(json.dumps({'hookSpecificOutput': {'hookEventName': 'UserPromptSubmit', 'additionalContext': text}}))
    return 0


# --- the minute check: a builder whose work is done is archived when its lead forgets -----------------------------

def drop_pending(cse, why):
    """Take `done_pending` off builder `cse` because it has new work (`why`), and log it: it stays open, and its
    lead's next --done decides again. Returns whether it had one."""
    hit = []
    with e.state() as s:
        for b in (s.get('builders') or {}).values():
            if cse and b.get('cse') == cse and b.pop('done_pending', None):
                hit.append(b.get('title') or '')
    for title in hit:
        log(f'pend   {cse} "{title}" not archived at its turn\'s end: {why}; its lead\'s next --done decides again')
    return bool(hit)


def pending_done():
    """The minute check ends what a lead's --done began while the builder's turn ran (`done_pending`, done()): it
    archives the builder with done() as soon as busy() is empty, with no AUTO_DONE wait. When busy() shows new work
    (an agent, a background command or Monitor, a claude-wait, a prompt the Kit typed in, a question to the person, or
    a turn that began after the --done), `done_pending` goes (drop_pending()). Reads only this Mac, no request but the
    archive. Returns [(cse, title)] of those it archived."""
    found = [(k, b) for k, b, _ in builders() if b.get('done_pending')]
    if not found:
        return []
    sessions = e.peek().get('sessions') or {}
    rows = e.ps_rows()
    out = []
    for k, b in found:
        asked = b['done_pending'].get('at') or 0
        pids = sorted(e.copies(b['cse'], '' if on_server(b) else k, rows))
        r = reading(k, b, transcript_of(b, sessions.get(b['cse']) or {}, pids), rows)
        why = busy_of(r)
        new = [w for w in why if w != TURN_RUNS]
        if TURN_RUNS in why and r['since'] and r['since'] > asked:
            new.append('a new turn since %s' % e.hm(r['since']))
        if new:
            drop_pending(b['cse'], 'new work: ' + '; '.join(new))
            continue
        if why:  # its turn still runs: the next check looks again
            continue
        try:
            title, cse, archived, err = done(b['cse'], pending=True)
        except Bad as x:
            log(f'pend   {b["cse"]} "{b.get("title") or ""}" not archived at its turn\'s end: {x}')
            continue
        if archived:
            out.append((cse, title))
    return out


def idle_done(now=None):
    """The Kit archives each builder that is idle AUTO_DONE or more with nothing left (left_in(): no agent, background
    command or Monitor at work, no open claude-wait, message that waits or open pull request), and that its lead sent
    nothing in that time, with done(), as claude-builder --done does. Not a builder that the person brought back from
    the archive (`unarchived_at`, unarchived()). A builder that Claude Code's own record shows at work, or idle for
    less than AUTO_DONE, costs no request; one that may be done is read in full (status()) at most every AUTO_EVERY
    seconds (`idle_check` in its record). Returns [(cse, title)] of those it archived."""
    now = now or time.time()
    sessions = e.peek().get('sessions') or {}
    rows = e.ps_rows()
    maybe = []
    for k, b, _ in builders():
        if b.get('unarchived_at') or now - b.get('idle_check', 0) < AUTO_EVERY or now - b.get('at', 0) < AUTO_DONE:
            continue
        pids = sorted(e.copies(b['cse'], '' if on_server(b) else k, rows))
        r = reading(k, b, transcript_of(b, sessions.get(b['cse']) or {}, pids), rows)
        if (r['waiting'] or r['status'] not in ('', 'idle') or r['typed'] or r['waits'] or r['work'] is None
                or e.work_ids(r['work']) or (r['pids'] and r['since'] and now - r['since'] < AUTO_DONE)):
            continue
        maybe.append((k, b))
    if not maybe:
        return []
    with e.state() as s:
        for k, _ in maybe:
            s['builders'][k]['idle_check'] = now
    out = []
    for (k, b), g in zip(maybe, statuses(maybe, False, STATUS_TIME, {}, '', {b['cse'] for _, b in maybe})):
        idle = g.get('idle') or 0
        if not idle or now - idle < AUTO_DONE or g.get('left') or now - (g.get('lead_sent') or 0) < AUTO_DONE:
            continue
        why = 'idle %s with nothing left, and its lead sent it nothing in %d h' % (ago(idle, now), AUTO_DONE // 3600)
        try:
            title, cse, archived, err = done(b['cse'], kit=why)
        except Bad as x:
            log(f'done   {b["cse"]} "{b.get("title") or ""}" the Kit did not archive it: {x}')
            continue
        if archived:
            out.append((cse, title))
    return out


def unarchived(cse, by='window'):
    """The person brought session `cse` back from the Archived page (wait.py unarchive(); `by`: window or phone). When
    it is a builder that is done, it is its lead's builder again (no `done_at`), and `unarchived_at` records that the
    person wants it: neither the looks-done line nor the Kit's own archive (idle_done()) touches it again. Its lead can
    still archive it with --done. Returns whether it is a builder."""
    hit = []
    with e.state() as s:
        for b in (s.get('builders') or {}).values():
            if cse and b.get('cse') == cse:
                b.pop('done_at', None)
                b.pop('kit_done', None)
                b.pop('done_pending', None)
                b['unarchived_at'] = time.time()
                hit.append(b.get('title') or '')
    for title in hit:
        log(f'back   {cse} "{title}" the person brought it back from the archive ({by}): it is its lead\'s builder '
            f'again, and the Kit does not archive it by itself')
    return bool(hit)


def minute():
    """The minute check's builder work (effort-hook.py track(), check_builders()): once, realign(); then
    pending_done(), then idle_done()."""
    try:
        realign()
    except Exception as x:
        log(f'error  the records of builders a lead renamed by hand could not be set: {x!r}'[:300])
    try:
        pending_done()
    except Exception as x:
        log(f'error  the builders whose lead ran --done in their turn could not be checked: {x!r}'[:300])
    idle_done()


def opt(args, name):
    if name in args:
        i = args.index(name)
        if i + 1 >= len(args):
            raise Bad('%s needs a value' % name)
        v = args[i + 1]
        del args[i:i + 2]
        return v
    return None


def path_in(folder, base, depth=3):
    """`folder` (a real path) as a path inside the server's folder `base`, where a builder can stay: `folder` itself
    when it is in `base`, else through a symlink in `base` (at most `depth` levels down) that points at `folder` or at a
    folder above it, as /home/griffin/src/projects for /home/sttark/projects. '' when there is none."""
    real = os.path.realpath(base)
    if folder == real or folder.startswith(real.rstrip('/') + '/'):
        return folder if real == base else os.path.join(base, os.path.relpath(folder, real))
    level = [base]
    for _ in range(depth):
        nxt = []
        for d in level:
            try:
                names = sorted(os.listdir(d))
            except OSError:
                continue
            for n in names:
                p = os.path.join(d, n)
                if os.path.islink(p):
                    t = os.path.realpath(p)
                    if folder == t or folder.startswith(t.rstrip('/') + '/'):
                        return os.path.normpath(os.path.join(p, os.path.relpath(folder, t)))
                elif os.path.isdir(p) and not n.startswith('.'):
                    nxt.append(p)
        level = nxt
    return ''


def abandon(cse, title, why):
    """The builder did not start: drop its record, archive the session made for it, so it never starts later beside
    the lead's own work, and log why."""
    with e.state() as s:
        (s.get('builders') or {}).pop(cse, None)
    archived, err = archive(cse)
    log(f'nostart {cse} "{title}" {why}; ' + ('archived it' if archived else f'could not archive it: {err}'))


def start(folder, spec, title='', lead='.', work=''):
    """Start the builder on this Mac's server. Returns (cse, title). Raises Bad with why it did not start. Its title
    is `title`, else "<start><work>" (default_title()) made unique among the lead's open builders."""
    folder = os.path.realpath(os.path.expanduser(folder))
    if not os.path.isdir(folder):
        raise Bad('no folder %s' % folder)
    if folder == os.path.realpath(os.path.expanduser('~')):
        raise Bad('not the home folder: give the repository folder')
    if not spec.strip():
        raise Bad('the spec is empty')
    try:
        boss = session(lead)
    except Bad as x:
        if lead not in ('.', ''):
            raise
        boss = {}
        log(f'start  with no lead session: {x}')
    work = one_line(work, WORK_CHARS)
    start_ = '' if title.strip() else title_start(boss, folder)  # the name hook keeps this start when it names the work
    title = title.strip() or unique(default_title(boss, folder, work), taken(boss.get('cse') or ''))
    env, base = server()
    if base:
        inside = path_in(folder, base)
        if not inside:
            raise Bad('the server starts each session in %s, and %s is not in it, so the builder could not stay there. '
                      'Link it into the server\'s folder once: ln -s %s %s'
                      % (base, folder, shlex.quote(folder), shlex.quote(os.path.join(base, os.path.basename(folder)))))
        folder = inside
    try:
        code, cse, d = api().create(env, title)
    except Exception as x:
        raise Bad('Claude could not be reached: %s' % one_line(repr(x), 160))
    if not cse:
        log(f'nostart "{title}" Claude refused the session (HTTP {code}): {one_line(str(d), 200)}')
        raise Bad('Claude refused the session (HTTP %d: %s)' % (code, one_line(str(d.get('error') or d), 160)))
    # recorded before its first prompt goes out: from its first step it has its lead's usage limit setting and effort
    # levels (limit-hook.py leads()), so it never spends usage credits that its lead may not
    rec = {'cse': cse, 'title': title, 'folder': folder, 'repo': repo_of(folder) or folder, 'lead': boss.get('cse') or '',
           'lead_title': boss.get('title') or '', 'at': time.time(), 'kind': 'server', 'env': env,
           'start': start_, 'work': (title[len(start_):] if start_ else work) if work else '',
           'auto': bool(start_ and not work)}  # auto: the name hook names its work (name-hook.py)
    with e.state() as s:
        s.setdefault('builders', {})[cse] = rec
    prompt = where_line(folder, base) + '\n' + first_prompt(boss, spec)
    log(f'start  {cse} "{title}" on the server ({env}) for {folder}, lead {boss.get("cse") or "none"} '
        f'"{boss.get("title") or ""}"')
    try:
        code, mid, d = api().say(cse, prompt)
    except Exception as x:
        abandon(cse, title, f'its first prompt could not be posted: {x!r}'[:200])
        raise Bad('Claude could not be reached: %s' % one_line(repr(x), 160))
    if not 200 <= code < 300:
        abandon(cse, title, f'Claude refused its first prompt (HTTP {code})')
        raise Bad('Claude refused the first prompt (HTTP %d: %s)' % (code, one_line(str(d.get('error') or d), 160)))
    t0, end, pids, cause = time.time(), time.time() + START_WAIT, [], ''
    while True:
        pids = child(cse)
        try:
            h = hold_of(cse, mid)
        except Exception:
            h = None
        cause = (h or {}).get('cause') or 'no cause given' if (h or {}).get('state') == 'held' else ''
        if pids or cause or time.time() >= end:
            break
        time.sleep(POLL)
    if cause:
        abandon(cse, title, f'Claude Code holds its first prompt ({cause})')
        raise Bad('Claude Code holds the first prompt, so the builder did not start. Claude Code\'s reason: %s' % cause)
    if not pids:
        abandon(cse, title, f'the server started no Claude Code for it in {START_WAIT} s')
        raise Bad('the server started no Claude Code for the builder in %d s' % START_WAIT)
    now = time.time()
    with e.state() as s:
        s.setdefault('builders', {}).setdefault(cse, rec).update(at=now, message=mid)
        x = s.setdefault('sessions', {}).setdefault(cse, {})
        if not x.get('title'):
            x.update(title=title, title_at=now)
    log(f'up     {cse} "{title}" runs on the server, {round(now - t0)} s after its first prompt')
    return cse, title


def follows(cse):
    """One line for the output of a start: what the new builder does at the usage limit and the levels Claude can pick
    for it, and from where it has each: its lead, or Settings (limit-hook.py mode_from(), effort-hook.py range_from())."""
    s, lh = e.peek(), load('limit-hook')
    mode, n, by = lh.mode_from(s, '', cse)
    lo, hi, where = e.range_from(s, cse)
    if mode == 'follow':
        limit = 'use credits' if s.get('limit_credits_all') else 'hold at the limit'
    else:
        limit = lh.describe(mode, n)
    return '%s At the usage limit: %s (from %s). Levels Claude can pick: %s to %s (from %s).' % (
        'It follows its lead for two settings.' if lh.leads(s, '', cse) else 'It has no lead, so it follows Settings.',
        limit, 'its lead' if by else 'Settings', lo, hi, 'its lead' if where else 'Settings')


def by_lead(cse):
    """Whether this session is the lead of builder `cse`: False outside a session, and when --lead named another."""
    try:
        me = session('.')['cse']
    except Bad:
        return False
    return bool(me) and ((e.peek().get('builders') or {}).get(cse) or {}).get('lead') == me


def builder_main(args):
    if not args or args[0] in ('-h', '--help', 'help'):
        print(BUILDER_USAGE)
        return 0 if args else 2
    if args[0] == '--list':
        return list_main(args[1:])
    if args[0] == '--done':
        return done_main(args[1:])
    if args[0] == '--status':
        return status_main(args[1:])
    args = list(args)
    try:
        title = opt(args, '--title') or ''
        work = opt(args, '--work') or ''
        lead = opt(args, '--lead') or '.'
        if opt(args, '--model'):  # the server starts the builder on its own model: the sessions API takes none for it
            print('claude-builder: --model is not used: the builder runs on the model of the server.', file=sys.stderr)
        if len(args) < 2:
            print(BUILDER_USAGE, file=sys.stderr)
            return 2
        cse, title = start(args[0], text_arg(' '.join(args[1:])), title, lead, work)
    except Bad as x:
        print('claude-builder: %s. Do the work in this session.' % x, file=sys.stderr)
        return 1
    print('Builder started: %s\n  session: %s\n  link: %s' % (title, cse, url_of(cse)))
    print(follows(cse))
    if by_lead(cse):
        print(MORE_PARTS)
    return 0


def main():
    me = os.path.basename(sys.argv[0])
    args = sys.argv[1:]
    if args[:1] == ['--prompt-hook']:  # the lead's prompt hook (install-hooks.py)
        return hook_main()
    if me == 'claude-send' or (args[:1] == ['send']):
        return send_main(args[1:] if me != 'claude-send' else args)
    if me == 'claude-builder' or (args[:1] == ['builder']):
        return builder_main(args[1:] if me != 'claude-builder' else args)
    print(BUILDER_USAGE + '\n\n' + SEND_USAGE)
    return 2


if __name__ == '__main__':
    sys.exit(main())
